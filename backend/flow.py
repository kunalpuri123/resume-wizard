"""The workflow. LangGraph runs the agents; people review between runs. Every step is saved as it
finishes, so a run that fails or is interrupted continues from the step that stopped."""

import copy, hashlib, json, threading, time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from langgraph.graph import StateGraph, START, END
from fastapi import HTTPException
from . import agents, evidence, llm, log, profiles, prompts, render, store
from .models import Approval, Edit, JobText, Selection
from .text import digits, includes, numbers, quoted, same, tokens, unique

SAYS = dict(
    read="Reading the job description",
    match="Matching your projects",
    pick="Choosing the best projects",
    plan="Planning keywords",
    write="Writing",
    check="Checking every line",
    revise="Fixing lines",
    settle="Settling open points",
    second="Second fact check",
    fit="Fitting the page and reading the files back",
)
STATUS = dict(read="analyzing", match="analyzing", pick="extracting")
ROUNDS = 2


# ---- What we know at any point


def pool(s):
    """Every project in the hub, whoever added it, as it would stand on this person's resume."""
    demo = s["profile_id"] == profiles.DEMO
    shared = [
        p for p in agents.project_pool() if demo or p["id"] not in agents.sample_ids
    ]
    own = [p for p in s.get("manual", []) if p["id"] not in {x["id"] for x in shared}]
    found = [profiles.as_mine(s["template"], p) for p in shared]
    return found + [p | {"part": "", "location": "", "guessed": False} for p in own]


def profile_text(t):
    return "\n".join(
        [t["base_summary"]]
        + [v for g in t["base_skills"].values() for v in g]
        + [v for g in (t.get("other_sections") or {}).values() for v in g]
        + [c["name"] for c in t["certifications"]]
    )


def strengths(s, sources):
    """How well each need is backed: by these projects, the profile, or the person's own word."""
    out = {}
    for proofs in [s.get("profile_proofs", {}), *sources]:
        for need, p in proofs.items():
            out[need] = max(out.get(need, 0), evidence.STRENGTH[p["strength"]])
    return out | {n: 1 for n in [*s.get("own", []), *s.get("confirmed", [])]}


def mark(p):
    return hashlib.sha1(evidence.source(p).encode()).hexdigest()[:12]


FILLER = set(
    "the and for with that this from into work works working project projects focus more most our use using used please prefer about show shows any all not anything".split()
)


def rate(s, projects, quick=False, passes=1):
    """Score projects for this job, asking the matcher only about what it hasn't seen.
    'quick' skips the AI: new projects then count only what they name outright."""
    known, seen, needs = s["proofs"], s["seen"], s["needs"]
    new = [p for p in projects if seen.get(p["id"]) != mark(p)]
    if quick:
        live = evidence.countable(needs)
        for p in new:
            # Someone just added detail: keep what was proven, as long as its words are still there.
            source = evidence.source(p)
            still = {
                n: x
                for n, x in known.get(p["id"], {}).items()
                if quoted(x["quote"], source)
            }
            known[p["id"]] = evidence.merge(still, evidence.literal(live, source))
    else:
        fresh = [n for n in needs if n["id"] not in s["matched"]]
        old = [p for p in projects if seen.get(p["id"]) == mark(p)]
        if new:
            known.update(agents.match(s, new, needs, passes))
        if fresh and old:
            for pid, proofs in agents.match(s, old, fresh).items():
                known[pid] = evidence.merge(known.get(pid, {}), proofs)
        seen.update({p["id"]: mark(p) for p in projects})
        s["matched"] = [n["id"] for n in needs]
    guide = [
        w
        for w in unique(
            s.get("steering", "").split() + s["optional_projects_input"].split()
        )
        if len(w) > 2 and w.casefold() not in FILLER
    ]
    out = []
    for p in projects:
        proofs = known.get(p["id"], {})
        score = evidence.fit(proofs, needs)
        if score and guide:
            hits = sum(includes(evidence.source(p), w) for w in guide)
            score = min(100, score + min(5 * hits, 20))
        out.append(
            dict(
                id=p["id"],
                kind=p["project_type"],
                fit=score,
                proofs=proofs,
                result=bool(evidence.result(p) or s.get("results", {}).get(p["id"])),
            )
        )
    return out


def note_options(s, options):
    s["options"] = [
        dict(id=o["id"], fit=o["fit"], covers=list(o["proofs"])) for o in options
    ]


def snapshot(s, project, option):
    return project | dict(
        fit=option["fit"],
        proofs=option["proofs"],
        result=s.get("results", {}).get(project["id"], ""),
        reason=(s.get("choice") or {}).get("reasons", {}).get(project["id"], ""),
    )


# ---- The steps


def twin(s):
    """An earlier resume for the same ad. Reusing its reading and matches means the same ad
    always gets the same projects, and saves requests."""
    same_ad = store.rows(
        "tailoring_sessions", profile_id=s["profile_id"], raw_jd_text=s["raw_jd_text"]
    )
    for old in sorted(same_ad, key=lambda r: r["updated_at"], reverse=True):
        state = old.get("state") or {}
        if (
            old["id"] != s["id"]
            and state.get("matched")
            and state.get("by_ai") == bool(llm.key)
            and state.get("reading") == agents.READING
            and state["optional_skills_input"] == s["optional_skills_input"]
        ):
            return state
    return None


def read(s):
    for k in ("proofs", "seen", "results"):
        s[k] = {}
    for k in ("matched", "confirmed", "answers", "excluded", "manual", "picks"):
        s[k] = []
    old = twin(s)
    s["by_ai"], s["reading"] = bool(llm.key), agents.READING
    if old:
        s["job"] = old["job"]
        s["needs"] = [n | {"on": True} for n in old["needs"] if n["id"][0] == "N"]
        ids = {n["id"] for n in s["needs"]}
        s["matched"] = [n for n in old["matched"] if n in ids]
        s["seen"], s["choices"] = old["seen"], old.get("choices", {})
        s["proofs"] = {
            pid: {n: p for n, p in found.items() if n in ids}
            for pid, found in old["proofs"].items()
        }
    else:
        s |= agents.read_ad(s)
    s["steering"] = ""
    s["title"] = s["job"]["title"]
    log.note(
        s["id"],
        f"{len(s['needs'])} needs found{', reusing an earlier reading of the same ad' if old else ''}",
    )
    return s, "match"


def goes_on(s):
    """Do the agents decide the next step too? People can switch while they are working."""
    run = running.get(s["id"])
    return run.auto if run else s["auto"]


def match(s):
    store.refresh()  # A teammate may have added a project a moment ago.
    live = evidence.countable(s["needs"])
    s["profile_proofs"] = evidence.literal(live, profile_text(s["template"]))
    s["status"] = "hitl_1"
    if not live:
        s["notice"] = (
            "I couldn't find any skills or requirements in this text. Check that it's a job description, or add the requirements yourself."
        )
        return s, None
    projects = pool(s)
    options = rate(s, projects, passes=2 if goes_on(s) else 1)
    note_options(s, options)
    shared = sum(p.get("owner_id") not in (None, s["profile_id"]) for p in projects)
    log.note(
        s["id"],
        f"{len(projects)} projects compared, {shared} of them from other people, {sum(o['fit'] >= evidence.FLOOR for o in options)} fit",
    )
    return s, "pick" if goes_on(s) else None


def pick(s):
    projects = {p["id"]: p for p in pool(s)}
    for known in ("proofs", "seen"):
        # Forget projects that have left the hub.
        s[known] = {i: v for i, v in s[known].items() if i in projects}
    options = rate(s, list(projects.values()))
    usable = [o for o in options if o["id"] not in s["excluded"]]
    keep = [k for k in s.get("keep", []) if k in projects]
    by_id = {o["id"]: o for o in options}
    # The same candidates always lead to the same choice, so going back brings back the same list.
    case = json.dumps(
        [prompts.SELECT, keep, sorted((o["id"], o["fit"]) for o in usable)]
    )
    case = hashlib.sha1(case.encode()).hexdigest()[:12]
    choices = s.setdefault("choices", {})
    if case not in choices:
        ids, reasons = agents.select(s, usable, projects, keep)
        choices[case] = dict(ids=ids, reasons=reasons)
    s["choice"] = choices[case]
    s["picks"] = [snapshot(s, projects[i], by_id[i]) for i in s["choice"]["ids"]]
    note_options(s, options)
    count = lambda kind: sum(p["project_type"] == kind for p in s["picks"])
    where = "left in the hub" if s["excluded"] else "in the hub"
    s["warnings"] = [
        f"Only {n} {word} project{'s' if n > 1 else ''} {where} {'have' if n > 1 else 'has'} a real link to this job. Add others yourself if you want them."
        if (n := count(kind))
        else f"No {word} project {where} shows what this job asks for."
        for kind, word in (("professional", "work"), ("personal", "personal"))
        if count(kind) < evidence.LIMITS[kind]
    ]
    s["status"] = "hitl_2"
    log.note(
        s["id"],
        f"{len(s['picks'])} projects chosen, fit {', '.join(str(p['fit']) for p in s['picks']) or 'none'}, {len(s['excluded'])} set aside",
    )
    if goes_on(s) and not s["picks"]:
        s["notice"] = (
            "I stopped here because no project in the hub shows what this job asks for, and I won't pad the resume. Choose projects yourself or add one."
        )
        return s, None
    return s, "plan" if goes_on(s) else None


def bullets(s, planned):
    """How many bullets to write per project: what its facts support, within what the page holds.
    Work projects get the larger share, and one to spare so the best can be kept."""
    share = {"professional": 3, "personal": 2}
    parts = sum(share[p["project_type"]] for p in s["picks"]) or 1
    room = render.room(s) / 1.8  # Most bullets take two lines, some one.
    out = {}
    for i, p in enumerate(s["picks"], 1):
        kind = p["project_type"]
        fair = round(room * share[kind] / parts) + (kind == "professional")
        out[f"P{i}"] = max(2, min(fair, planned.get(f"P{i}", 3), 6))
    return out


def plan(s):
    chosen = {
        o["id"]: o
        for o in rate(
            s, [p for p in pool(s) if p["id"] in {x["id"] for x in s["picks"]}]
        )
    }
    s["picks"] = [
        p | {k: chosen[p["id"]][k] for k in ("fit", "proofs")}
        if p["id"] in chosen
        else p
        for p in s["picks"]
    ]
    # What this person's other projects plainly show is theirs to list too.
    s["own"] = sorted(
        {
            need
            for p in pool(s)
            if p.get("owner_id") == s["profile_id"]
            for need, x in s["proofs"].get(p["id"], {}).items()
            if x["strength"] == "direct"
        }
    )
    s["plan"] = agents.plan(s)
    counts = bullets(s, {p["project"]: p["bullets"] for p in s["plan"]["projects"]})
    for p in s["plan"]["projects"]:
        p["bullets"] = counts.get(p["project"], 3)
    s["round"] = 0
    return s, "write"


def write(s):
    """One draft when the person decides. When the agents do, three drafts compete."""
    if s["mode"] == "guided" or not llm.key:
        s["drafts"] = [agents.write(s)]
        return s, "check"

    def attempt(twist):
        try:
            return agents.write(s, twist)
        except HTTPException as e:
            return e

    with ThreadPoolExecutor(3) as run:
        tries = list(run.map(attempt, prompts.TWISTS))
    s["drafts"] = [t for t in tries if isinstance(t, dict)]
    if not s["drafts"]:
        raise tries[0]
    return s, "check"


def inspect(s, lines, job="check"):
    """Code checks and the reviewer. Notes on each line what is wrong with it."""
    vocab = evidence.vocabulary(s["picks"], s["needs"], agents.allowed_skills(s))
    failed = agents.review(s, lines, job)
    for x in lines:
        facts = agents.fact_text(s, x["project"])
        # A project that plainly shows generative AI may say so, even if its text never does.
        shown = agents.shown_words(s, x["project"])
        wrong = evidence.untrue(x["text"], f"{facts}\n{shown}", vocab)
        x["proof"] = [q for q in x["proof"] if quoted(q, facts)]
        x.update(idea="", soft="")
        if x["id"] in failed:
            problem, fix = failed[x["id"]]
            wrong.append(f"not backed by the facts: {problem}")
            x["idea"] = fix.strip()
        x["bad"] = "; ".join(wrong)
    return lines


def flaws(s, lines):
    """What code can tell is weak about a draft, by line id."""
    # The ad's own title may hold a dash, which is no fault of the writer.
    title = agents.ad_title(s)
    text = lambda x: x["text"].replace(title, "", 1) if title else x["text"]
    out = evidence.stiff([(x["id"], text(x)) for x in lines])
    work = {
        f"P{i}"
        for i, p in enumerate(s["picks"], 1)
        if p["project_type"] == "professional"
    }
    tools = evidence.vocabulary(s["picks"], s["needs"], agents.allowed_skills(s))

    def add(x, why):
        out[x["id"]] = "; ".join(filter(None, [out.get(x["id"]), why]))

    for n, x in enumerate(lines):
        if x["id"] == "S":
            years = evidence.experience(s["picks"])
            if numbers(years) - numbers(x["text"]):
                add(x, f"say the {years} of experience")
            if numbers(text(x)) - numbers(years):
                add(
                    x,
                    "leave results and numbers to the bullets, which give them already",
                )
            continue
        if x["project"] in work and len(x["text"].split()) < 14:
            add(
                x,
                "it is thin. Add how, with what or for whom, from facts no other line uses",
            )
        if evidence.only_tools(x["text"], tools):
            add(x, "it only lists tools. Say what was done with them")
        for y in lines[:n]:
            if y["project"] == x["project"] and evidence.alike(x["text"], y["text"]):
                add(x, f'it repeats "{y["text"]}". Give a fact that line leaves out')
                break
    for i, p in enumerate(s["picks"], 1):
        mine = [x for x in lines if x["project"] == f"P{i}"]
        amounts = digits(evidence.result(p))
        if mine and amounts and not any(amounts & digits(x["text"]) for x in mine):
            add(mine[0], "open with this project's result and its number")
    return out


def polish(s, lines):
    """Note what a good editor would still change in the chosen draft."""
    if llm.key:
        weak = flaws(s, lines)
        notes = agents.style_check(s, [x for x in lines if not x["bad"]])
        for x in lines:
            note = notes.get(x["id"])
            says = f"reads as {note.reads}" if note else ""
            x["soft"] = "; ".join(filter(None, [says, weak.get(x["id"])]))
            if note and not x["idea"]:
                x["idea"] = note.better.strip()


def missing_words(s, lines):
    """Provable core keywords that no sentence uses yet."""
    text = "\n".join(x["text"] for x in lines)
    needs = {n["id"]: n for n in s["needs"]}
    return [
        w
        for w in s["plan"]["core"]
        if not any(
            includes(text, f) for f in [w["say"], *evidence.forms(needs[w["need"]])]
        )
    ]


def check(s):
    if s.get("drafts"):
        drafts = s.pop("drafts")
        # Competing drafts go to the reviewer together, which saves requests.
        every = [
            x | {"id": f"{n}:{x['id']}"}
            for n, d in enumerate(drafts)
            for x in d["lines"]
        ]
        inspect(s, every)
        for n, d in enumerate(drafts):
            d["lines"] = [
                x | {"id": x["id"].split(":")[1]}
                for x in every
                if x["id"].startswith(f"{n}:")
            ]

        def worth(d):
            lines = d["lines"]
            clean = sum(not x["bad"] for x in lines) / len(lines)
            easy = 1 - len(flaws(s, lines)) / len(lines)
            core = len(s["plan"]["core"]) or 1
            return 3 * clean + easy + 1.5 * (1 - len(missing_words(s, lines)) / core)

        best = max(drafts, key=worth)
        s["lines"], s["skills"] = best["lines"], best["skills"]
        polish(s, s["lines"])
    else:
        inspect(s, [x for x in s["lines"] if x.pop("changed", False)])
    if not llm.key:
        return s, "settle"
    if s["round"] == 0:
        # Give a provable keyword one chance to find a natural home.
        for w in missing_words(s, s["lines"])[:3]:
            home = [
                x
                for x in s["lines"]
                if x["project"] == w["project"] and not x["bad"] and not x["soft"]
            ]
            if home:
                home[-1]["soft"] = (
                    f'say "{w["say"]}" in this line if it is true and reads naturally, otherwise return the line unchanged'
                )
    broken = sum(bool(x["bad"]) for x in s["lines"])
    log.note(s["id"], f"{len(s['lines'])} lines checked, {broken} not backed up yet")
    rough = any(x["soft"] for x in s["lines"]) and s["round"] == 0
    return s, "revise" if (broken or rough) and s["round"] < ROUNDS else "settle"


def revise(s):
    broken = [
        x | {"problem": "; ".join(filter(None, [x["bad"], x["soft"]]))}
        for x in s["lines"]
        if x["bad"] or (x["soft"] and s["round"] == 0)
    ]
    fixed = agents.rewrite(s, broken, s["lines"])
    for x in s["lines"]:
        if x["id"] in fixed:
            new = agents.clean(fixed[x["id"]].text)
            if x["bad"]:
                x.setdefault("was", x["text"])
                x["why"] = x["bad"]
            x["changed"] = new != x["text"]
            x["text"], x["proof"] = new, fixed[x["id"]].proof
            if not x["changed"]:
                x["soft"] = ""
    s["round"] += 1
    return s, "check"


def plain_summary(s):
    """A summary made only of facts, for when no written one survives review."""
    held = [p["role_title"] for p in s["picks"] if evidence.has_job(p)]
    title = next((t.split("·")[0].strip() for t in held if t), "Engineer")
    years = evidence.experience(s["picks"])
    tools = unique([t for p in s["picks"] for t in p["tech_stack"]])
    asked = [t for t in tools if any(same(t, f) for f in wanted(s))]
    tools = unique(asked + tools)[:5]
    if not tools:
        return s["template"]["base_summary"]
    listed = " and ".join(filter(None, [", ".join(tools[:-1]), tools[-1]]))
    return (
        f"{title} with {years} of experience. Works with {listed}."
        if years
        else f"{title} working with {listed}."
    )


def wanted(s):
    return [f for n in evidence.countable(s["needs"]) for f in evidence.forms(n)]


def settle(s):
    """Lines the writer couldn't get right. Use the reviewer's own wording if it checks out,
    otherwise the project's original sentence, otherwise nothing."""
    lines = s["lines"]
    if not llm.key:
        if not lines[0]["text"].strip():
            lines[0]["text"] = plain_summary(s)
        return s, "fit"
    bad = [x for x in lines if x["bad"]]
    for x in bad:
        x.setdefault("was", x["text"])
        x["why"] = x["bad"]
    tools = evidence.vocabulary(s["picks"], s["needs"], agents.allowed_skills(s))
    empty = lambda x: x["id"] != "S" and evidence.only_tools(x["text"], tools)
    tried = [
        x | {"text": agents.clean(x["idea"]), "proof": []}
        for x in bad
        if len(x["idea"].split()) > 4 and not empty(x | {"text": x["idea"]})
    ]
    passed = {x["id"]: x for x in inspect(s, tried) if not x["bad"]} if tried else {}
    s.setdefault("removed", [])
    for x in bad:
        if x["id"] in passed:
            x.update(text=passed[x["id"]]["text"], bad="", how="corrected")
            continue
        if x["id"] == "S":
            x.update(text=plain_summary(s), bad="", how="replaced")
            continue
        p = s["picks"][int(x["project"][1:]) - 1]
        others = [
            y["text"]
            for y in lines
            if y is not x and y["project"] == x["project"] and not y["bad"]
        ]
        words = set(tokens(x["text"]))
        plain = sorted(
            (
                t
                for t in (evidence.result(p), p["description"])
                if t and len(t) < 260 and not any(evidence.alike(t, y) for y in others)
            ),
            key=lambda t: -len(words & set(tokens(t))),
        )
        if plain:
            x.update(text=plain[0], proof=[plain[0]], bad="", how="replaced")
        else:
            x["how"] = "removed"
            s["removed"].append(dict(text=x["was"], why=x["why"]))
    kept = {y["project"] for y in lines if y.get("how") != "removed"}
    for x in lines:
        if x.get("how") == "removed" and x["project"] not in kept:
            # Never leave a project empty: its own description is always true.
            p = s["picks"][int(x["project"][1:]) - 1]
            x.update(
                text=p["description"], proof=[p["description"]], how="replaced", bad=""
            )
            kept.add(x["project"])
    lines = [x for x in lines if x.get("how") != "removed"]
    telling, kept = {x["project"] for x in lines if not empty(x)}, []
    for x in lines:
        mine = [y for y in kept if y["project"] == x["project"]]
        if any(evidence.alike(x["text"], y["text"]) for y in mine):
            why = "it repeats another line in this project"
        elif empty(x) and x["project"] in telling:
            why = "it only lists tools"
        else:
            kept.append(x)
            continue
        s["removed"].append(dict(text=x["text"], why=why))
    s["lines"] = kept
    how = [x.get("how") for x in kept]
    log.note(
        s["id"],
        f"{how.count('corrected')} lines corrected, {how.count('replaced')} replaced by the project's own words, {len(s['removed'])} left out",
    )
    return s, "fit" if s.get("doubled") else "second"


def second(s):
    """Another model checks the finished text, so one model's blind spot isn't the last word."""
    inspect(s, s["lines"], job="second check")
    s["doubled"] = True
    return s, "settle" if any(x["bad"] for x in s["lines"]) else "fit"


def worth(s):
    """How much a bullet matters when the page is full: the project's fit, work before personal
    projects, earlier bullets before later ones, and what only this line shows of the ad."""
    needs, seen = evidence.countable(s["needs"]), {}

    def shows(i, text, n):
        """It uses the ad's words, or tells the fact that proves them: 'Mentored two engineers'."""
        if (i, text, n["id"]) not in seen:
            proofs = s["picks"][i].get("proofs") or {}
            quote = {
                t
                for t in tokens(proofs.get(n["id"], {}).get("quote", ""))
                if len(t) > 3
            }
            told = len(quote) > 1 and len(quote & set(tokens(text))) >= 0.6 * len(quote)
            named = any(includes(text, f) for f in evidence.forms(n))
            seen[i, text, n["id"]] = named or told
        return seen[i, text, n["id"]]

    def score(d, i, n):
        line, p = d["entries"][i]["bullets"][n], s["picks"][i]
        others = [
            (k, b)
            for k, e in enumerate(d["entries"])
            for j, b in enumerate(e["bullets"])
            if (k, j) != (i, n)
        ]
        brings = sum(
            evidence.WEIGHT[x["weight"]]
            for x in needs
            if shows(i, line, x) and not any(shows(k, b, x) for k, b in others)
        )
        work = p["project_type"] == "professional"
        return p["fit"] / 100 + 0.2 * work - 0.2 * n + 0.15 * brings

    return score


def drafted(s):
    """The resume with the projects its draft was written from. People may already be choosing
    others for the next draft."""
    return s | {"picks": s.get("made") or s["picks"]}


def keep_version(s, label):
    if s.get("draft"):
        page = drafted(s)
        old = dict(
            id=uuid4().hex[:8],
            at=s.get("drafted") or s["updated_at"],
            label=label,
            **{
                k: copy.deepcopy(page[k])
                for k in ("draft", "picks", "report", "level", "spare")
                if k in page
            },
        )
        s["versions"] = [old, *s.get("versions", [])][:6]


def fit(s):
    keep_version(s, "Before the last rewrite")
    lines = {x["text"]: x for x in s["lines"]}
    by_project = lambda i: [x["text"] for x in s["lines"] if x["project"] == f"P{i}"]
    draft = dict(
        summary=s["lines"][0]["text"],
        skills=s["skills"],
        entries=[
            dict(id=p["id"], title=p["project_name"], bullets=by_project(i))
            for i, p in enumerate(s["picks"], 1)
        ],
    )
    draft, level, gone = render.trim(s, draft, worth(s))
    # Lines that passed review but didn't fit stay within reach.
    s["spare"] = [
        dict(id=s["picks"][int(lines[t]["project"][1:]) - 1]["id"], text=t)
        for t in gone
        if t in lines
    ]
    s["draft"], s["level"], s["drafted"] = draft, level, store.now()
    s["made"], s["rev"] = copy.deepcopy(s["picks"]), s.get("rev", 0) + 1
    s["report"] = dict(
        lines=[
            dict(
                text=x["text"],
                how=x.get("how") or ("corrected" if x.get("was") else "checked"),
                proof=x["proof"],
                was=x.get("was", ""),
                why=x.get("why", ""),
            )
            for x in s["lines"]
        ],
        removed=s.pop("removed", []),
        writer=llm.used.get(s["id"], {}).get("write", ""),
        reviewers=[
            m
            for j in ("check", "second check")
            if (m := llm.used.get(s["id"], {}).get(j))
        ],
        backups=llm.swaps(s["id"]),
    )
    finish(s)
    log.note(
        s["id"],
        f"{s['page_count']} page, {len(gone)} lines didn't fit, files read back {'fine' if all(f['ok'] for f in s['report']['files']) else 'with gaps'}",
    )
    for k in ("lines", "skills", "plan", "round", "doubled"):
        s.pop(k, None)
    s["status"], s["auto"] = "hitl_3", False
    return s, None


def finish(s):
    """Build the files, read them back and note what was found."""
    level = s["level"] if s["level"] is not None else render.TIGHTEST
    docx, pdf, pages, *_ = render.build(s, s["draft"], level)
    s["page_count"] = pages
    s["report"]["files"] = render.read_back(s, s["draft"], docx, pdf)


def step(name, work):
    def node(s):
        began, run = time.monotonic(), running.get(s["id"])
        s, then = work(copy.deepcopy(s))
        s["todo"] = then
        if run:
            s["mode"], s["auto"] = run.mode, bool(then) and run.auto
        s.update(updated_at=store.now(), problem="")
        store.save_resume(s)
        log.note(s["id"], f"{SAYS[name]}: done in {time.monotonic() - began:.0f} s")
        return s

    return node


NEXT = dict(
    read=["match"],
    match=["pick", END],
    pick=["plan", END],
    plan=["write"],
    write=["check"],
    check=["revise", "settle"],
    revise=["check"],
    settle=["second", "fit"],
    second=["settle", "fit"],
    fit=[END],
)
goto = lambda s: s["todo"] or END
builder = StateGraph(dict)
for name, then in NEXT.items():
    builder.add_node(name, step(name, globals()[name]))
    builder.add_conditional_edges(name, goto, then)
builder.add_conditional_edges(START, goto, list(NEXT))
graph = builder.compile()


# ---- Running in the background

running = {}
starting = threading.Lock()
QUICK = 0.3  # Seconds to wait before answering "still working".


NAMES = {"instant": "Ultra-instant", "guided": "HITL"}
PATH = ["read", "match", "pick", "plan", "write", "check", "second", "fit"]


class Run:
    def __init__(self, first, s):
        self.first = self.now = first
        self.mode, self.auto, self.started = s["mode"], s["auto"], time.time()

    @property
    def path(self):
        """The steps this run goes through, as things stand."""
        if not self.auto:
            if self.now in PATH[:2]:
                return PATH[:2]
            if self.now == "pick":
                return PATH[2 if self.first == "pick" else 0 : 3]
        return PATH[0 if self.first in PATH[:3] else 3 :]


def launch(s, todo, light=False):
    """Start working from a step. Quick runs answer with the result, long ones carry on alone.
    A run that stops keeps its work and says why; nothing is lost."""
    id = s["id"]
    with starting:
        idle(id)
        run = running[id] = Run(todo, s)
    (llm.light.add if light else llm.light.discard)(id)
    try:
        s.update(
            todo=todo,
            status=STATUS.get(todo, "drafting"),
            problem="",
            lighter=False,
            notice="",
            updated_at=store.now(),
        )
        store.save_resume(s)
    except Exception:
        running.pop(id, None)
        raise
    log.note(
        id,
        f"started from '{SAYS[todo]}', {NAMES[s['mode']]}{', lighter models allowed' if light else ''}",
    )

    def stopped(e):
        at = f"stopped at '{SAYS.get(run.now, run.now)}' after {time.time() - run.started:.0f} s"
        if isinstance(e, HTTPException):
            log.warn(id, f"{at}: {e.detail}")
            return e.detail
        log.crash(id, at, e)
        return "This step failed. Your work is saved. Try again."

    def work():
        try:
            for update in graph.stream(s, stream_mode="updates"):
                for state in update.values():
                    run.now = state["todo"] or run.now
            log.note(id, f"finished in {time.time() - run.started:.0f} s")
        except Exception as e:
            try:
                why = dict(problem=stopped(e), lighter=getattr(e, "lighter", False))
                if saved := store.load_resume(id):
                    store.save_resume(saved | why)
            except Exception as worse:
                log.crash(id, "could not save why it stopped", worse)
        finally:
            running.pop(id, None)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(QUICK)
    return load(id)


def idle(id):
    if id in running:
        raise HTTPException(409, "Still working on this resume. Give it a moment.")


def load(id):
    s = store.load_resume(id)
    if not s:
        raise HTTPException(404, "Resume not found.")
    if "mode" not in s:
        s.update(
            mode="guided",
            auto=False,
            versions=[],
            optional_skills_input="",
            optional_projects_input="",
        )
        s["notice"] = (
            "This resume was made with an earlier version. Analyze the job description again to continue."
        )
        return s
    return relink(s)


def relink(s):
    """Links follow the profile, so one added or changed later shows on saved resumes as well."""
    me = store.rows("resume_template", id=s["profile_id"])
    typed = {p["id"] for p in s.get("manual", [])}  # Written for this resume only.
    old = [v.get("picks") for v in s.get("versions", [])]
    for p in [p for some in (s.get("picks"), s.get("made"), *old) for p in some or []]:
        if me and p.get("project_type") == "personal":
            hub = store.rows("projects", id=p["id"])
            if hub or p["id"] not in typed:
                p["repo_url"] = profiles.my_link(me[0], (hub or [p])[0])
    return s


_held = {}


def hold(id):
    """Two quick clicks on the same resume take turns, so neither overwrites the other."""
    return _held.setdefault(id, threading.RLock())


# ---- What people can do


def switch(id, mode):
    """Hand the decisions to the agents or take them back, also while they are working. They stop
    at the next decision, or carry on to the end."""
    with starting:
        run = running.get(id)
        if run:
            run.mode, run.auto = mode, mode == "instant"
    if not run:
        s = load(id) | {"mode": mode}
        store.save_resume(s)
    log.note(id, f"switched to {NAMES[mode]}{' while working' if run else ''}")
    return load(id)


def begin(p):
    template = profiles.load(p.profile_id)
    id = str(uuid4())
    s = dict(
        id=id,
        thread_id=id,
        profile_id=p.profile_id,
        created_at=store.now(),
        page_count=1,
        title="New resume",
        versions=[],
    )
    return reread(s, p, template)


def reread(s, p: JobText, template=None):
    """Start from the job description, also when someone goes back and changes it."""
    keep_version(s, "Before the job description changed")
    for k in "draft report spare drafted level keep job needs proofs profile_proofs picks options warnings choice choices own made".split():
        s.pop(k, None)
    s.update(
        template=template or profiles.load(s["profile_id"]),
        mode=p.mode,
        auto=p.mode == "instant",
        raw_jd_text=p.raw_jd_text,
        optional_skills_input=p.optional_skills_input,
        optional_projects_input=p.optional_projects_input,
    )
    return launch(s, "read")


def resume(s, light=False):
    """Continue a stopped run from the step that failed, with the latest profile details.
    'light' is the person's choice to go on with lighter models if no strong one answers."""
    if not s.get("todo"):
        return s
    s["template"] = profiles.load(s["profile_id"])
    mine = {p["id"]: p for p in pool(s)}
    s["picks"] = [current(p, mine) for p in s.get("picks", [])]
    return launch(s, s["todo"], light)


def current(p, mine):
    """A chosen project with this person's latest job details."""
    if p["id"] not in mine:
        return p
    return p | {
        k: mine[p["id"]][k] for k in (*profiles.ROLE, "location", "part", "guessed")
    }


def reached(s, step):
    if "needs" not in s or (step == 3 and not s.get("draft")):
        raise HTTPException(409, "Finish the earlier steps first.")


def approve(s, a: Approval):
    reached(s, 1)
    s["mode"] = a.mode or s["mode"]
    known = {n["id"]: n for n in s["needs"]}
    needs = []
    for i, n in enumerate(a.needs):
        old = known.get(n.id)
        if old and old["phrase"] == n.phrase:
            needs.append(old | {"weight": n.weight, "on": n.on})
        else:
            needs.append(
                dict(
                    id=n.id if n.id not in known else f"U{uuid4().hex[:6]}",
                    phrase=n.phrase,
                    also=[],
                    kind="skill",
                    weight=n.weight,
                    on=n.on,
                    by="you",
                )
            )
    if len({n["id"] for n in needs}) != len(needs):
        raise HTTPException(422, "Each requirement needs its own id.")
    ids = {n["id"] for n in needs}
    if not set(a.confirmed) <= ids:
        raise HTTPException(422, "Only confirm listed requirements.")
    s["job"] |= {"title": a.job_title or s["job"]["title"], "sure": True}
    s.update(
        title=s["job"]["title"],
        needs=needs,
        matched=[n for n in s["matched"] if n in ids],
        confirmed=a.confirmed,
        answers=[x.model_dump() for x in a.answers if x.answer.strip()],
        template=profiles.load(s["profile_id"]),
        auto=s["mode"] == "instant",
        keep=[],
    )
    s["profile_proofs"] = evidence.literal(
        evidence.countable(needs), profile_text(s["template"])
    )
    return launch(s, "pick")


def choose(s, c: Selection):
    reached(s, 2)
    s["mode"] = c.mode or s["mode"]
    s["template"] = profiles.load(s["profile_id"])
    for p in c.manual:
        s["manual"] = [m for m in s["manual"] if m["id"] != p.id] + [p.model_dump()]
    projects = {p["id"]: p for p in pool(s)}
    keep = [i for i in dict.fromkeys(c.keep) if i in projects]
    if len(keep) != len(c.keep) or not set(c.excluded) <= set(projects) | set(
        s["excluded"]
    ):
        raise HTTPException(
            422,
            "One of these projects is no longer available. Refresh and choose again.",
        )
    for kind, cap in evidence.LIMITS.items():
        if sum(projects[i]["project_type"] == kind for i in keep) > cap:
            raise HTTPException(422, "Choose up to 3 work and 2 personal projects.")
    s.update(
        steering=c.steering,
        results={k: v for k, v in (s["results"] | c.results).items() if v.strip()},
        auto=False,
    )
    current = [p["id"] for p in s["picks"]]
    if c.action == "reset":
        s.update(excluded=[], keep=[])
        return launch(s, "pick")
    if c.action in ("replace", "repick"):
        held = keep if c.action == "replace" else []
        out = [i for i in (*s["excluded"], *c.excluded, *current) if i not in held]
        s.update(excluded=list(dict.fromkeys(out)), keep=held)
        log.note(s["id"], f"asked for other projects, {len(held)} kept")
        return launch(s, "pick")
    options = {o["id"]: o for o in rate(s, list(projects.values()), quick=True)}
    s["picks"] = [snapshot(s, projects[i], options[i]) for i in keep]
    note_options(s, options.values())
    s["excluded"] = [
        i for i in dict.fromkeys((*s["excluded"], *c.excluded)) if i not in keep
    ]
    if c.action == "save":
        s["updated_at"] = store.now()
        store.save_resume(s)
        return s
    if not keep:
        raise HTTPException(422, "Choose at least one project.")
    return launch(s, "plan")


def edit(s, e: Edit):
    """A change to the page. It is laid out here, which takes no time. confirm() makes sure with
    the real files afterwards."""
    reached(s, 3)
    d, chosen = e.draft.model_dump(), s["picks"]
    s = drafted(s)
    if [x["id"] for x in d["entries"]] != [p["id"] for p in s["picks"]]:
        raise HTTPException(
            422, "Go back to 'Select projects' to change which projects are used."
        )
    if e.action == "ask":
        return agents.suggest(s, d, e.request)

    before = s["draft"]

    def keep(status, **more):
        # A new number means a new page. Downloading an unchanged one isn't a change.
        new = e.action == "refresh" or s["draft"] != before
        s.update(status=status, updated_at=store.now(), rev=s.get("rev", 0) + new)
        s.update(more)
        s.update(made=s["picks"], picks=chosen)
        store.save_resume(s)
        return s

    if e.action in ("pdf", "docx"):
        s["draft"], s["level"] = d, render.respace(s, d)
        file = render.export(
            s, d, s["level"] if s["level"] is not None else render.TIGHTEST, e.action
        )
        finish(s)
        keep("exported")
        log.note(s["id"], f"downloaded as {e.action}")
        return file
    if e.action == "fit":
        s["draft"], s["level"], dropped = render.trim(s, d, worth(s))
        finish(s)
        return keep("hitl_3", dropped=dropped)
    if e.action == "skill" and e.request.strip():
        name = e.request.strip()
        if not any(
            name.casefold() == x.casefold() for g in d["skills"] for x in g["items"]
        ):
            agents.shelve(d["skills"], name)
    if e.action == "refresh":
        s["template"] = profiles.load(s["profile_id"])
        mine = {p["id"]: p for p in pool(s)}
        s["picks"], chosen = (
            [current(p, mine) for p in some] for some in (s["picks"], chosen)
        )
    s["draft"] = d
    if e.action == "check":
        recheck(s)
    lay_out(s)
    return keep("hitl_3", dropped=[])


def lay_out(s):
    """Spacing and length of the page by our own measure."""
    s["level"] = render.guess(s, s["draft"])
    s["page_count"] = 1 if s["level"] is not None else 2


def confirm(id, rev):
    """The page from LibreOffice for the version with this number, with both files read back.
    Runs while people go on working, so a version that has been replaced is left alone."""
    s = load(id)
    if s.get("rev", 0) == rev and s.get("draft") and id not in running:
        page = drafted(s)
        level = render.respace(page, page["draft"])
        with hold(id):
            s = load(id)
            sure = s.get("rev", 0) == rev and id not in running
            if sure:
                page = drafted(s) | {"level": level}
                finish(page)
                s.update({k: page[k] for k in ("level", "page_count", "report")})
                store.save_resume(s)
        if sure:
            shown = level if level is not None else render.TIGHTEST
            return dict(
                rev=rev,
                behind=store.behind(),
                proof=render.page(page, page["draft"], shown),
                files=page["report"]["files"],
            )
    return dict(rev=s.get("rev", 0))


def recheck(s):
    """Run the reviewer over lines a person changed."""
    known = {x["text"] for x in s["report"]["lines"] if x["how"] != "flagged"}
    todo = [x for x in current_lines(s) if x["text"] not in known]
    if not todo:
        return
    if not llm.key:
        raise HTTPException(422, "Add an AI key to check lines you wrote yourself.")
    for x in inspect(s, todo):
        s["report"]["lines"].append(
            dict(
                text=x["text"],
                how="flagged" if x["bad"] else "checked",
                proof=[],
                was="",
                why=x["bad"],
                idea=x["idea"],
            )
        )


def current_lines(s):
    d = s["draft"]
    out = [dict(id="S", project="ALL", text=d["summary"], proof=[])]
    for i, e in enumerate(d["entries"], 1):
        out += [
            dict(id=f"P{i}.{n}", project=f"P{i}", text=b, proof=[])
            for n, b in enumerate(e["bullets"], 1)
        ]
    return out


def restore(s, version):
    old = next((v for v in s.get("versions", []) if v["id"] == version), None)
    if not old:
        raise HTTPException(404, "That version is no longer available.")
    keep_version(s, "Before going back")
    s["versions"] = [v for v in s["versions"] if v["id"] != version]
    s.update(
        {k: old[k] for k in ("draft", "picks", "report", "level", "spare") if k in old}
    )
    s["made"], s["rev"] = copy.deepcopy(s["picks"]), s.get("rev", 0) + 1
    lay_out(s)
    s.update(status="hitl_3", drafted=old["at"], updated_at=store.now())
    store.save_resume(s)
    return s


# ---- What the browser sees


def progress(s):
    run = running.get(s["id"])
    if not run:
        return None
    shown = run.now if run.now in run.path else "check"
    at = run.path.index(shown) if shown in run.path else 0
    return dict(
        now=SAYS[run.now],
        steps=[
            dict(name=SAYS[p], state="done" if i < at else "now" if i == at else "next")
            for i, p in enumerate(run.path)
        ],
        seconds=round(time.time() - run.started),
        note=llm.waiting.get(s["id"], ""),
    )


def view(s):
    out = {
        k: s.get(k)
        for k in (
            "id",
            "mode",
            "status",
            "problem",
            "lighter",
            "notice",
            "raw_jd_text",
            "optional_skills_input",
            "optional_projects_input",
            "job",
            "profile_id",
            "confirmed",
            "answers",
            "steering",
            "warnings",
            "options",
            "excluded",
            "results",
            "drafted",
            "spare",
            "dropped",
            "report",
        )
    }
    busy = progress(s)
    out.update(
        rev=s.get("rev", 0),
        behind=store.behind(),
        running=bool(busy),
        progress=busy,
        usage=store.usage(s["id"]),
        updated=s["updated_at"],
    )
    if s.get("todo") and not busy and not s.get("problem"):
        out["problem"] = "This was interrupted before it finished."
    out["versions"] = [
        {k: v[k] for k in ("id", "at", "label")} for v in s.get("versions", [])
    ]
    if s["id"] in running:
        out["mode"] = running[s["id"]].mode
    out["step"] = (
        0
        if "needs" not in s or "profile_proofs" not in s
        else 3
        if s.get("draft")
        else 2
        if s.get("picks") or s["status"] in ("hitl_2", "drafting")
        else 1
    )
    if out["step"] == 0:
        return out
    proofs = s["proofs"]
    out["needs"] = [
        n
        | dict(
            on_profile=s["profile_proofs"].get(n["id"], {}).get("quote", ""),
            shown=[
                dict(project=pid, **p[n["id"]])
                for pid, p in proofs.items()
                if n["id"] in p
            ],
        )
        for n in s["needs"]
    ]
    out["match"] = evidence.share(s["needs"], strengths(s, list(proofs.values())))
    out["degrees"] = [e["degree"] for e in s["template"]["education"]]
    out["picks"] = [
        {k: v for k, v in p.items() if k != "proofs"} | {"covers": list(p["proofs"])}
        for p in s.get("picks", [])
    ]
    if s.get("draft") and not busy:
        s = drafted(s)
        backed = strengths(s, [p["proofs"] for p in s["picks"]])
        level = s["level"] if s["level"] is not None else render.TIGHTEST
        found = evidence.coverage(s["needs"], s["draft"], s["picks"], backed)
        page = render.page_text(s, s["draft"])
        out.update(
            draft=s["draft"],
            proof=render.page(s, s["draft"], level),
            coverage=found,
            # What hiring software looks at. 'title' is empty when the ad doesn't state one.
            ats=dict(
                score=evidence.ats(found),
                title=agents.ad_title(s),
                titled=includes(page, s["job"]["title"]),
                located=bool(s["template"]["personal_info"].get("location")),
                words=len(page.split()),
            ),
            allowed=agents.allowed_skills(s),
            name=s["template"]["personal_info"]["full_name"],
        )
    return out
