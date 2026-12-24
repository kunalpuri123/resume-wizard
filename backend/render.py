"""Turns a draft into one page: lays it out, writes the Word file, converts it to PDF,
fits it to the page and reads both files back the way a hiring system would."""

import atexit, base64, copy, itertools, json, os, re, shutil, subprocess, sys, tempfile, threading
from collections import OrderedDict
from io import BytesIO
from functools import lru_cache
from pathlib import Path
import pymupdf
from pypdf import PdfReader
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.text.paragraph import Paragraph
from fastapi import HTTPException
from .evidence import has_job
from .text import when

cfg = json.loads(Path(__file__).with_name("template_config.json").read_text())
W, H = cfg["width"], cfg["height"]
TEMPLATE = Path(__file__).with_name("templates") / "overleaf.docx"


def _layout(t):
    """A spacing between roomy (0) and tight (1). Word only takes half-point font sizes."""
    a, b = cfg["roomy"], cfg["tight"]
    l = {k: a[k] + (b[k] - a[k]) * t for k in a}
    return {k: round(v * 2) / 2 if k == "body" else round(v, 3) for k, v in l.items()}


LAYOUTS = [_layout(i / (cfg["steps"] - 1)) for i in range(cfg["steps"])]
TIGHTEST = len(LAYOUTS) - 1
SNUG = 7  # Beyond this, dropping the weakest line reads better than squeezing more.


def office():
    exe = os.getenv("SOFFICE", "")
    if exe:
        return None if exe == "off" else exe
    if sys.platform == "darwin":
        binary = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
        if Path(binary).is_file():
            return binary
        path = shutil.which("soffice")
        if path and Path(path).resolve().name.endswith(".sh"):
            return None
    return shutil.which("soffice") or shutil.which("libreoffice")


def clean(v):
    return re.sub(
        r"\s+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\ufffe\uffff]", " ", v or "")
    ).strip()


# ---- What goes on the page, in order


def _month(date, step=0):
    year, month = date
    return year * 12 + month + step


SCHOOL = re.compile(
    r"\b(?:10|12|x|xii)\s*th\b|\b(?:class|std)\.?\s*(?:10|12|x|xii)\b|\b10\s*\+\s*2\b|\b(?:xii|ssc|hsc|sslc|puc|cbse|icse|gcse)\b|matric|high school|secondary|\bintermediate\b",
    re.I,
)
DEGREE = re.compile(
    r"\bb\.?\s?-?(?:tech|e|sc|a|com|s)\b|\bbca\b|\bbba\b|bachelor|\bm\.?\s?-?(?:tech|sc|s|a)\b|\bmca\b|\bmba\b|master|ph\.?\s?d|doctor",
    re.I,
)


def education(t):
    """What goes on the page. School years come off once there is a degree. The profile keeps them."""
    entries = t["education"]
    if not any(DEGREE.search(e["degree"]) for e in entries):
        return entries
    return [
        e
        for e in entries
        if DEGREE.search(e["degree"]) or not SCHOOL.search(e["degree"])
    ]


def jobs(picks):
    """Work projects grouped into the jobs they were part of, newest first. Projects done back to
    back in the same role become one job."""
    groups = []
    work = [(i, p) for i, p in enumerate(picks) if has_job(p)]
    for i, p in sorted(work, key=lambda x: when(x[1].get("start_date"))):
        who = tuple(clean(p.get(k)).casefold() for k in ("company_name", "role_title"))
        start, end = when(p.get("start_date")), when(p.get("end_date"))
        last = next((g for g in reversed(groups) if any(who) and g["who"] == who), None)
        together = last and (
            (last["from"], last["to"]) == (start, end)
            or (start[1] and last["to"][1] and _month(start) <= _month(last["to"], 1))
        )
        if not together:
            last = dict(
                who=who,
                company=clean(p.get("company_name")),
                role=clean(p.get("role_title")),
                location=clean(p.get("location")),
                start=clean(p.get("start_date")),
                end=clean(p.get("end_date")),
                to=end,
                items=[],
            )
            last["from"] = start
            groups.append(last)
        elif end > last["to"]:
            last["to"], last["end"] = end, clean(p.get("end_date"))
        last["items"].append((i, p))
    for g in groups:
        g["items"].sort(key=lambda x: (when(x[1].get("end_date")), -x[0]), reverse=True)
    return sorted(groups, key=lambda g: (g["to"], g["from"]), reverse=True)


def page_rows(t, picks, d):
    rows = []

    def add(text="", kind="body", **opts):
        if clean(text) or opts.get("parts"):
            rows.append(dict(text=clean(text), kind=kind, **opts))

    def section(text):
        add(text.upper(), "heading", bold=True)

    def bullets(i):
        for n, b in enumerate(d["entries"][i]["bullets"]):
            add(b, "bullet", path=f"/entries/{i}/bullets/{n}")

    info = t["personal_info"]
    add(info["full_name"], "name", bold=True, center=True)
    links = dict(github="GitHub", linkedin="LinkedIn", x="X", portfolio="Portfolio")
    parts = [(info["email"], "mailto:" + info["email"])]
    parts += [(clean(info[k]), "") for k in ("phone", "location") if info.get(k)]
    parts += [(label, info[k]) for k, label in links.items() if info.get(k)]
    add(kind="contact", parts=parts, center=True)
    add(d["summary"], path="/summary")
    work = jobs(picks)
    if work:
        section("Work Experience")
    for n, job in enumerate(work):
        dates = " – ".join(filter(None, [job["start"], job["end"]]))
        single = len(job["items"]) == 1
        first = job["items"][0][0]
        name = d["entries"][first]["title"]
        own = f"/entries/{first}/title"
        add(
            (job["company"] or name).upper(),
            "title",
            bold=True,
            space=n > 0,
            right=job["location"],
            path=None if job["company"] else own,
        )
        add(
            job["role"] or (name if job["company"] else ""),
            "subtitle",
            italic=True,
            right=dates,
            path=own if job["company"] and not job["role"] else None,
        )
        for i, _ in job["items"]:
            if not single:
                add(
                    d["entries"][i]["title"],
                    "subtitle",
                    bold=True,
                    path=f"/entries/{i}/title",
                )
            bullets(i)
    personal = [(i, p) for i, p in enumerate(picks) if not has_job(p)]
    if personal:
        section("Projects")
    for n, (i, p) in enumerate(personal):
        add(
            d["entries"][i]["title"],
            "title",
            bold=True,
            space=n > 0,
            right="GitHub"
            if "github.com" in (p.get("repo_url") or "")
            else "Link"
            if p.get("repo_url")
            else "",
            link=p.get("repo_url"),
            path=f"/entries/{i}/title",
        )
        add(", ".join(p["tech_stack"][:8]), "subtitle", italic=True)
        bullets(i)
    studies = education(t)
    if studies:
        section("Education")
    for i, e in enumerate(studies):
        add(e["school"].upper(), "title", bold=True, space=i > 0, right=e["location"])
        add(e["degree"], "subtitle", italic=True, right=e["date"])
    if d["skills"]:
        section("Skills")
    for i, g in enumerate(d["skills"]):
        add(
            ", ".join(g["items"]),
            "skills",
            prefix=g["name"] + ": ",
            path=f"/skills/{i}",
        )
    if t["certifications"]:
        section("Certifications")
    for e in t["certifications"]:
        add(e["name"], right=e["date"])
    for label, items in (t["other_sections"] or {}).items():
        if items:
            section(label)
        for v in items:
            add(v, "bullet")
    return rows


def spacing(r, l):
    return (
        l["section"] if r["kind"] == "heading" else l["entry"] if r.get("space") else 0
    )


def fontsize(r, l):
    if r["kind"] == "title":
        return max(cfg["title"], l["body"])
    return cfg.get(r["kind"], l["body"])


# ---- Word


def word(rows, l):
    doc = Document(TEMPLATE)
    slots = {p.text.strip("{}"): p for p in doc.paragraphs}
    for slot in slots.values():
        slot._p.getparent().remove(slot._p)
    body = doc._element.body
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Pt(W), Pt(H)
    sec.top_margin = sec.bottom_margin = Pt(l["vertical"])
    sec.left_margin = sec.right_margin = Pt(l["margin"])
    normal = doc.styles["Normal"]
    normal.font.name = cfg["font"]
    normal.font.size = Pt(l["body"])
    doc.core_properties.author = rows[0]["text"]
    doc.core_properties.title = rows[0]["text"] + " Resume"
    for row in rows:
        node = copy.deepcopy(slots[row["kind"]]._p)
        body.insert(len(body) - 1, node)
        p = Paragraph(node, doc)
        p.clear()
        fmt = p.paragraph_format
        kind = row["kind"]
        fmt.keep_with_next = kind in ("heading", "title", "subtitle", "name")
        fmt.keep_together = True
        fmt.line_spacing = l["line"]
        fmt.space_after = Pt(l["gap"] + (1 if kind == "heading" else 0))
        fmt.space_before = Pt(spacing(row, l))
        if row.get("center"):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if row.get("right"):
            fmt.tab_stops.add_tab_stop(
                Pt(W - 2 * l["margin"] - 0.3), WD_TAB_ALIGNMENT.RIGHT
            )

        def run(text, bold=False, italic=False, url=""):
            token = p.add_run(
                clean(text) if not text.endswith(" ") else clean(text) + " "
            )
            token.bold = bold
            token.italic = italic
            token.font.size = Pt(fontsize(row, l))
            token.font.name = cfg["font"]
            token.font.color.rgb = RGBColor.from_string(cfg["color"])
            if url:
                token.underline = True
                link = OxmlElement("w:hyperlink")
                link.set(
                    qn("r:id"), p.part.relate_to(url, RT.HYPERLINK, is_external=True)
                )
                link.append(token._r)
                p._p.append(link)

        if kind == "contact":
            for j, (label, url) in enumerate(row["parts"]):
                if j:
                    p.add_run("  |  ")
                run(label, url=url)
            continue
        if kind == "bullet":
            run("•")
            p.add_run("\t")
        if row.get("prefix"):
            run(row["prefix"], True)
        run(row["text"], row.get("bold", False), row.get("italic", False))
        if row.get("right"):
            p.add_run("\t")
            run(
                row["right"],
                row.get("bold", False) and not row.get("link"),
                row.get("italic", False),
                row.get("link"),
            )
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# ---- Measuring and drawing without LibreOffice

FONTS = {k: pymupdf.Font(k) for k in ("tiro", "tibo", "tiit")}
# LibreOffice hangs letters this far above the bottom of their line, and a ruled heading is this
# much taller. With both, a page drawn here matches its page to within half a point.
DESCENT, RULED = 0.216, 1.9


@lru_cache
def screen_fonts():
    """The font LibreOffice uses, so the quick page and the final one look the same."""
    for stem, ends in (
        (
            "/System/Library/Fonts/Supplemental/Times New Roman",
            (".ttf", " Bold.ttf", " Italic.ttf"),
        ),
        (
            "/usr/share/fonts/truetype/liberation2/LiberationSerif",
            ("-Regular.ttf", "-Bold.ttf", "-Italic.ttf"),
        ),
        ("C:/Windows/Fonts/times", (".ttf", "bd.ttf", "i.ttf")),
    ):
        if all(Path(stem + end).is_file() for end in ends):
            return {k: pymupdf.Font(fontfile=stem + end) for k, end in zip(FONTS, ends)}
    return FONTS


@lru_cache(maxsize=20000)
def _width(text, font, size):
    return FONTS[font].text_length(text, size)


def _wrap(words, widths, font, size):
    """Break words into lines. 'widths' gives the room on the first line and on the rest."""
    out = [""]
    for w in words:
        room = widths[min(len(out) - 1, 1)]
        longer = f"{out[-1]} {w}".strip()
        if _width(longer, font, size) <= room or not out[-1]:
            out[-1] = longer
        else:
            out.append(w)
        while _width(out[-1], font, size) > (room := widths[min(len(out) - 1, 1)]):
            n = len(out[-1])
            while n > 1 and _width(out[-1][:n], font, size) > room:
                n -= 1
            out[-1:] = [out[-1][:n], out[-1][n:]]
    return out


def _set(rows, l):
    """Every line of text with its height, in reading order."""
    m = l["margin"]
    for r in rows:
        size = fontsize(r, l)
        font = "tibo" if r.get("bold") else "tiit" if r.get("italic") else "tiro"
        right = r.get("right") or ""
        side = "tiro" if r.get("link") else font
        start = m + (11 if r["kind"] == "bullet" else 0)
        room = W - m - start
        first = room - (_width(right, side, size) + 8 if right else 0)
        prefix = r.get("prefix", "")
        if prefix:
            first -= _width(prefix, "tibo", size)
        if r.get("parts"):
            lines, now = [[]], 0
            for part in r["parts"]:
                w = _width(part[0], font, size) + _width("  |  ", font, size)
                if lines[-1] and now + w > room:
                    lines.append([])
                    now = 0
                lines[-1].append(part)
                now += w
        else:
            lines = _wrap(r["text"].split(), (max(first, 45), room), font, size)
        yield (
            r,
            dict(
                size=size,
                font=font,
                side=side,
                right=right,
                start=start,
                prefix=prefix,
                lines=lines,
                height=size * l["line"] * 1.15,
            ),
        )


def room(s):
    """About how many lines of bullets fit beside everything else, at a spacing that reads well."""
    l = LAYOUTS[SNUG]
    rest = dict(
        summary="word " * 28,
        skills=[dict(name="Skills", items=["x" * 100])] * 7,
        entries=[
            dict(id=p["id"], title=p["project_name"], bullets=[]) for p in s["picks"]
        ],
    )
    used = measure(page_rows(s["template"], s["picks"], rest), l)
    free = (0.97 - used) * (H - 2 * l["vertical"])
    return max(int(free / (l["body"] * l["line"] * 1.15 + l["gap"] / 2)), 0)


def page_text(s, d):
    """Everything on the page as plain text, the way hiring software sees it."""
    return "\n".join(
        " ".join(
            [r.get("prefix", ""), r["text"], r.get("right") or ""]
            + [label for label, _ in r.get("parts", [])]
        )
        for r in page_rows(s["template"], s["picks"], d)
    )


def _flow(rows, l, pages=True):
    """Where every line goes, by LibreOffice's rules. Yields the row, its setting, the number of
    the line, its page and the top and bottom of its space."""
    top, bottom = l["vertical"], H - l["vertical"]
    page, y, after = 0, top, 0
    for r, x in _set(rows, l):
        # Between two paragraphs the larger of the two gaps counts, not both.
        y += max(after, spacing(r, l)) if y > top else 0
        for n, _ in enumerate(x["lines"]):
            if pages and y + x["height"] > bottom + 0.5:
                page, y = page + 1, top
            # The first line of a page isn't stretched.
            height = x["height"] if y > top else x["size"] * 1.15
            yield r, x, n, page, y, y + height
            y += height
        after = l["gap"]
        if r["kind"] == "heading":
            y, after = y + RULED, after + 1


def measure(rows, l):
    """How much of one page this content needs. Above 1 it doesn't fit."""
    *_, end = max(_flow(rows, l, pages=False), key=lambda x: x[-1])
    return (end - l["vertical"]) / (H - 2 * l["vertical"])


def draw(rows, l, fonts=None):
    """The page drawn here. Returns the document and where each editable text ended up."""
    fonts, ink = (
        fonts or FONTS,
        tuple(int(cfg["color"][i : i + 2], 16) / 255 for i in (0, 2, 4)),
    )
    doc, m, spots, pens = pymupdf.open(), l["margin"], {}, []

    def put(x, text, font, size, url=""):
        pens[-1].append((x, base), text, fonts[font], size)
        end = x + _width(text, font, size)
        if url:
            sheet.draw_line((x, base + 1), (end, base + 1), color=ink, width=0.45)
            box = pymupdf.Rect(x, base - size, end, base + 2)
            sheet.insert_link({"kind": pymupdf.LINK_URI, "from": box, "uri": url})
        return end

    for r, x, n, page, _, bottom in _flow(rows, l):
        if page == len(pens):
            sheet = doc.new_page(width=W, height=H)
            pens.append(pymupdf.TextWriter(sheet.rect))
        size, font, line = x["size"], x["font"], x["lines"][n]
        base = bottom - DESCENT * size
        if r.get("parts"):
            bar = "  |  "
            wide = sum(_width(t, font, size) for t, _ in line)
            at = (W - wide - _width(bar, font, size) * (len(line) - 1)) / 2
            for j, (text, url) in enumerate(line):
                at = put(at, bar, font, size) if j else at
                at = put(at, text, font, size, url)
            continue
        at = (W - _width(line, font, size)) / 2 if r.get("center") else x["start"]
        if not n and r["kind"] == "bullet":
            put(m, "•", "tiro", size)
        if not n and x["prefix"]:
            at = put(at, x["prefix"], "tibo", size)
        end = put(at, line, font, size)
        if r.get("path"):
            box = pymupdf.Rect(at, bottom - 1.15 * size, end, bottom)
            spots.setdefault((page, r["path"]), [r["text"], box])[1] |= box
        if not n and x["right"]:
            edge = W - m - _width(x["right"], x["side"], size)
            put(edge, x["right"], x["side"], size, r.get("link") or "")
        if r["kind"] == "heading":
            under = bottom + 1.2
            sheet.draw_line(
                (m, under), (W - m, under), color=ink, width=cfg["rule"] + 0.3
            )
    for sheet, pen in zip(doc, pens):
        pen.write_text(sheet, color=ink)
    doc.set_metadata({"title": rows[0]["text"] + " Resume", "author": rows[0]["text"]})
    return doc, spots


# ---- Building the files


_one_at_a_time = threading.Lock()
_settings = []  # LibreOffice's settings folder. Making it anew for every file takes twice as long.


def convert(docx, exe):
    with _one_at_a_time:
        for attempt in range(2):
            if not _settings:
                _settings.append(tempfile.mkdtemp(prefix="wizard-office-"))
                atexit.register(shutil.rmtree, _settings[0], ignore_errors=True)
            pdf = _convert(docx, exe, _settings[0])
            if pdf:
                return pdf
            # A damaged folder is the usual reason, so start once more with a new one.
            shutil.rmtree(_settings.pop(), ignore_errors=True)
    return None


def _convert(docx, exe, settings):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        (path / "resume.docx").write_bytes(docx)
        try:
            subprocess.run(
                [
                    exe,
                    "-env:UserInstallation=" + Path(settings).as_uri(),
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    temp,
                    str(path / "resume.docx"),
                ],
                timeout=45,
                capture_output=True,
                check=True,
            )
            return (path / "resume.pdf").read_bytes()
        except (OSError, subprocess.SubprocessError):
            return None


def warm_up():
    """Lets LibreOffice set itself up before the first resume needs it."""
    if office():
        convert(TEMPLATE.read_bytes(), office())


_built = OrderedDict()  # The last files made, by content, spacing and program.


def _key(s, d, level):
    rows = page_rows(s["template"], s["picks"], d)
    return json.dumps(rows, ensure_ascii=False), level, office()


def ready(s, d, level):
    """Are the final files for exactly this content here already?"""
    return _key(s, d, level) in _built


def build(s, d, level):
    """Word bytes, PDF bytes, page count, percent filled, engine."""
    key = _key(s, d, level)
    if key not in _built:
        rows, l = json.loads(key[0]), LAYOUTS[level]
        docx = word(rows, l)
        pdf = convert(docx, key[2]) if key[2] else None
        engine = "LibreOffice" if pdf else "Built-in"
        pdf = pdf or draw(rows, l)[0].tobytes(garbage=3, deflate=True)
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            low = max([w[3] for w in doc[0].get_text("words")] + [0])
            pages = len(doc)
        _built[key] = docx, pdf, pages, _filled(pages, low, l), engine
        while len(_built) > 24:
            _built.popitem(last=False)
    return _built[key]


def _filled(pages, low, l):
    """How full the first page is, in percent, from its lowest point."""
    room = l["vertical"]
    return 100 if pages > 1 else min(round((low - room) / (H - 2 * room) * 100), 100)


def _roomiest(s, d, limit=TIGHTEST):
    """The most open spacing that fits, by our own measure. It takes no time and is nearly always
    right; respace() makes sure with the real file."""
    rows = page_rows(s["template"], s["picks"], d)
    return next(
        (n for n in range(limit + 1) if measure(rows, LAYOUTS[n]) <= 0.99), None
    )


def respace(s, d):
    """Fit by spacing alone. Returns the level, or None when even the tightest is too long."""
    level = _roomiest(s, d)
    level = TIGHTEST if level is None else level
    while build(s, d, level)[2] > 1:
        if level == TIGHTEST:
            return None
        level += 1
    return level


def guess(s, d):
    """The same without making any file, for an answer right away."""
    return _roomiest(s, d)


def trim(s, d, worth):
    """Drop the least useful lines until the page reads comfortably. 'worth' scores a bullet by its
    entry and position. A project's first bullet always stays. Returns the draft, the level and
    what went."""
    d, gone = copy.deepcopy(d), []

    def weakest(keep):
        spare = [
            (worth(d, i, n), i, n)
            for i, e in enumerate(d["entries"])
            for n in range(1, len(e["bullets"]))
            if len(e["bullets"]) > keep
        ]
        return min(spare)[1:] if spare else None

    def drop(found):
        gone.append(d["entries"][found[0]]["bullets"].pop(found[1]))

    for keep, limit in ((2, SNUG), (2, TIGHTEST), (1, TIGHTEST)):
        while _roomiest(s, d, limit) is None:
            found = weakest(keep)
            if found is None:
                break
            drop(found)
        else:
            break
    while True:
        level = respace(s, d)
        if level is not None:
            return d, level, gone
        found = weakest(1)
        if found is not None:
            drop(found)
        elif any(len(g["items"]) > 3 for g in d["skills"]):
            g = max(d["skills"], key=lambda g: len(", ".join(g["items"])))
            gone.append(g["items"].pop())
        else:
            return d, TIGHTEST, gone


# ---- Reading the files back


def read_back(s, d, docx, pdf):
    """Extract the text again and make sure nothing a hiring system needs went missing."""
    t = s["template"]
    flat = lambda x: re.sub(r"\s+", "", x).casefold()
    wanted = {
        "name and email": [
            t["personal_info"]["full_name"],
            t["personal_info"]["email"],
        ],
        "headings": [
            r["text"] for r in page_rows(t, s["picks"], d) if r["kind"] == "heading"
        ],
        "companies, titles and dates": [
            x
            for j in jobs(s["picks"])
            for x in (j["company"], j["role"], j["start"], j["end"])
            if x
        ]
        + [e["school"] for e in education(t)],
        "sentences": [d["summary"], *(b for e in d["entries"] for b in e["bullets"])],
        "skills": [x for g in d["skills"] for x in g["items"]],
    }
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        fitz_text = "\n".join(p.get_text() for p in doc)
    reader = PdfReader(BytesIO(pdf))
    # Some readers skip text that is wrapped in a form object, so there must be none.
    wrapped = any(
        x.get_object().get("/Subtype") == "/Form"
        for p in reader.pages
        for x in (p.get("/Resources", {}).get("/XObject") or {}).values()
    )
    word_doc = Document(BytesIO(docx))
    texts = {
        "PDF": [fitz_text, "\n".join(p.extract_text() or "" for p in reader.pages)],
        "Word": ["\n".join(p.text for p in word_doc.paragraphs)],
    }
    out = []
    for name, versions in texts.items():
        missing = [
            f"{x[:60]}"
            for text in map(flat, versions)
            for group in wanted.values()
            for x in group
            if x and flat(x) not in text
        ]
        if name == "PDF" and wrapped:
            missing.append("text some readers can't see")
        out.append(
            dict(name=name, ok=not missing, missing=list(dict.fromkeys(missing))[:5])
        )
    return out


def _share(box):
    return [
        100 * box.x0 / W,
        100 * box.y0 / H,
        100 * box.width / W,
        100 * box.height / H,
    ]


def _picture(page, fields):
    links = [
        dict(url=a["uri"], rect=_share(a["from"]))
        for a in page.get_links()
        if a.get("uri", "").startswith(("mailto:", "http://", "https://"))
    ]
    # Black and white is enough for a page of text, and three times lighter.
    image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csGRAY)
    data = base64.b64encode(image.tobytes("png")).decode()
    return dict(image=data, fields=fields, links=links)


_shown = OrderedDict()  # The last pages shown, so an unchanged one isn't drawn again.


def page(s, d, level):
    """The page to look at: the final one if its files are ready, otherwise one drawn right away,
    marked 'quick'."""
    final = not office() or ready(s, d, level)
    key = _key(s, d, level), final
    if key not in _shown:
        _shown[key] = (proof if final else quick)(s, d, level)
        while len(_shown) > 12:
            _shown.popitem(last=False)
    return _shown[key]


def quick(s, d, level):
    """The page right away, drawn here. LibreOffice confirms it a moment later."""
    rows, l = page_rows(s["template"], s["picks"], d), LAYOUTS[level]
    doc, spots = draw(rows, l, screen_fonts())
    pages = [
        _picture(
            page,
            [
                dict(path=path, value=text, rect=_share(box))
                for (n, path), (text, box) in spots.items()
                if n == page.number
            ],
        )
        for page in itertools.islice(doc, 5)
    ]
    last = [(n, bottom) for *_, n, _, bottom in _flow(rows, l)]
    low = max(b for n, b in last if n == 0)
    over = sum(n > 0 for n, _ in last)
    filled = _filled(len(doc), low, l)
    return dict(pages=pages, count=len(doc), overflow=over, filled=filled, quick=True)


def proof(s, d, level):
    """The final page as an image, with the spots that can be edited."""
    docx, pdf, count, filled, engine = build(s, d, level)
    rows = page_rows(s["template"], s["picks"], d)
    pages = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        over, seen = 0, set()
        for page in itertools.islice(doc, 5):
            fields = []
            for row in rows:
                if not row.get("path"):
                    continue
                txt = row["text"]
                hits = page.search_for(txt) or page.search_for(
                    " ".join(txt.split()[:5])
                )
                hit = next((h for h in hits if tuple(h) not in seen), None)
                if hit is None:
                    continue
                seen.add(tuple(hit))
                for extra in hits[hits.index(hit) + 1 :]:
                    if extra.y0 < hit.y1 - 3 or extra.y0 > hit.y1 + 6:
                        break
                    seen.add(tuple(extra))
                    hit = hit | extra
                fields.append(dict(path=row["path"], value=txt, rect=_share(hit)))
            if page.number:
                over += len({round(w[1]) for w in page.get_text("words")})
            pages.append(_picture(page, fields))
    return dict(pages=pages, count=count, overflow=over, filled=filled, engine=engine)


def export(s, d, level, kind):
    docx, pdf, count, *_ = build(s, d, level)
    if count != 1:
        raise HTTPException(
            409, "This runs onto a second page. Use Auto-fit or shorten it first."
        )
    return pdf if kind == "pdf" else docx
