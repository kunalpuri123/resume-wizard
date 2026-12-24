"""The agents. Each one does a single job, must point to its proof, and is checked by code
before the next one sees its answer. What they are told is in prompts.py. Without an API key,
simple rules stand in for them."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
from . import evidence, llm, prompts, store
from .models import (
    Imported,
    JobAd,
    Matches,
    Plan,
    Project,
    Review,
    Rewrites,
    Selected,
    Style,
    Suggestions,
    Written,
)
from .text import digits, includes, numbers, quoted, same, tokens, unique

seed = json.loads((store.ROOT / "backend/seed.json").read_text())
sample_ids = {p["id"] for p in seed["projects"]}


def project_pool():
    return [Project.row(x).model_dump() for x in store.rows("projects")]


# ---- Agent 1: reads the job description

# An ad that was read before isn't read again, unless these instructions have changed since.
READING = hashlib.sha1(f"{prompts.READ}{prompts.MATCH}".encode()).hexdigest()[:8]

# Things any engineer could claim. They crowd out what the job is really about.
VAGUE = {
    " ".join(tokens(x))
    for x in "software engineering|software development|documentation|testing|test coverage|clean code|clean architecture|best practices|engineering standards|performance|performance optimization|scalability|scalable|production|production-ready|user experience|user interfaces|prototypes|prototyping|proof of concept|proofs of concept|cost|quality|communication|teamwork|problem solving|enterprise|enterprise environments|data models|applications|AI|AI tool|technology|tools|platforms|systems|solutions|processes|policies|controls|budgets|priorities|strategies|engineering strategies|business objectives".split(
        "|"
    )
}
BROAD = "ai ml data cloud software engineering development testing security agent platform api system design tool model".split()


def ad_title(s):
    """The job title if the ad itself states it. Otherwise it is only our suggestion."""
    title = s["job"]["title"]
    return title if quoted(title, s["raw_jd_text"]) else ""


def overlap(a, b):
    """Do both readings mean the same words of the ad? 'secure coding' and 'secure coding
    practices' do, 'React' and 'React Native' don't. Other names don't count: an ad that asks for
    automated testing and shift-left testing wants to see both."""
    short, long = sorted((a.phrase, b.phrase), key=lambda t: len(tokens(t)))
    return same(short, long) or len(tokens(short)) > 1 and includes(long, short)


def read_ad(s):
    """What the employer screens for, in the employer's own words."""
    ad = s["raw_jd_text"]
    extra = [
        x.strip()
        for x in re.split(r"[,\n]", s.get("optional_skills_input", ""))
        if x.strip()
    ]

    def check(found):
        kept = [n for n in found.needs if quoted(n.phrase, ad)]
        if len(kept) < 0.7 * len(found.needs):
            raise ValueError("Copy every phrase word for word from the ad.")
        found.needs = kept
        return found

    if llm.key:
        ask = lambda _: llm.ask(
            s["thread_id"],
            "Reading the job description",
            "read",
            prompts.READER,
            prompts.READ,
            {"ad": ad},
            JobAd,
            check,
        )
        # Two readings miss less than one.
        with ThreadPoolExecutor(2) as run:
            job, again = run.map(ask, range(2))
        for n in again.needs:
            if not any(overlap(n, known) for known in job.needs):
                job.needs.append(n)
        needs = [
            n.model_dump()
            | {
                "also": [
                    a
                    for a in n.also[:3]
                    if tokens(a)
                    and tokens(a) != tokens(n.phrase)
                    and not (len(tokens(a)) == 1 and tokens(a)[0] in BROAD)
                ]
            }
            for n in job.needs
        ]
        title, sure = job.job_title.strip(), quoted(job.job_title, ad)
        if not sure or len(title) > 100 or title.endswith(":"):
            title, sure = job.role.strip()[:100], False
        about = dict(
            title=title, sure=sure, seniority=job.seniority, location=job.location
        )
    else:
        liked = [
            line
            for line in re.split(r"[\n.]", ad)
            if re.search(r"preferred|bonus|nice.to.have", line, re.I)
        ]
        names = unique(
            [v for g in s["template"]["base_skills"].values() for v in g]
            + [t for p in project_pool() for t in p["tech_stack"]]
            + evidence.TOOLS
        )
        needs = [
            dict(
                phrase=t,
                also=[],
                kind="skill",
                weight="nice" if any(includes(x, t) for x in liked) else "must",
            )
            for t in names
            if includes(ad, t)
        ]
        first = next((x.strip() for x in ad.splitlines() if x.strip()), "")
        sure = len(first) <= 80 and not first.endswith(":")
        find = lambda pattern: m.group(0) if (m := re.search(pattern, ad, re.I)) else ""
        about = dict(
            title=first if sure else "Untitled role",
            sure=sure,
            seniority=find(r"\d+\+? years?[^.\n]{0,32}|senior|junior|lead"),
            location=find(r"(?:remote|hybrid|on.site|location)[^\n.]{0,65}"),
        )
    known = [n["phrase"] for n in needs]
    needs += [
        dict(phrase=x, also=[], kind="skill", weight="nice")
        for x in extra
        if not any(same(x, k) for k in known)
    ]
    seen, out = set(), []
    for n in sorted(needs, key=lambda n: -evidence.WEIGHT[n["weight"]]):
        name = tuple(tokens(n["phrase"]))
        vague = " ".join(name) in VAGUE and n["kind"] != "people"
        if name and name not in seen and not vague:
            seen.add(name)
            n.update(
                id=f"N{len(out) + 1}",
                on=True,
                by="you" if any(same(n["phrase"], x) for x in extra) else "ad",
            )
            out.append(n)
    return dict(job=about, needs=out[:50])


# ---- Agent 2: matches projects to the job


def match(s, projects, needs, passes=1):
    """Which project shows which need. Extra passes are merged, so one missed match doesn't matter."""
    live = evidence.countable(needs)
    found = {p["id"]: evidence.literal(live, evidence.source(p)) for p in projects}
    if not llm.key or not live:
        return found
    # Every project in the hub is read, whoever added it.
    parts = [projects[i : i + 10] for i in range(0, len(projects), 10)]

    def one(group):
        codes = {f"X{i}": p for i, p in enumerate(group, 1)}
        answer = llm.ask(
            s["thread_id"],
            "Matching projects",
            "match",
            prompts.MATCHER,
            prompts.MATCH,
            dict(
                needs=[{k: n[k] for k in ("id", "phrase", "also")} for n in live],
                projects=[
                    dict(
                        id=c,
                        name=p["project_name"],
                        what=p["description"],
                        result=evidence.result(p),
                        tools=p["tech_stack"],
                    )
                    for c, p in codes.items()
                ],
            ),
            Matches,
        )
        return {
            codes[x.project]["id"]: evidence.accept(live, codes[x.project], x.proofs)
            for x in answer.projects
            if x.project in codes
        }

    with ThreadPoolExecutor(4) as pool:
        for answer in pool.map(one, [g for g in parts for _ in range(passes)]):
            for pid, proofs in answer.items():
                found[pid] = evidence.merge(found[pid], proofs)
    return found


# ---- What the writer may use


def facts(s):
    """Everything this resume may claim, by project. ME holds what the person said about themselves
    and the years counted from their job dates."""
    out = {}
    for i, p in enumerate(s["picks"], 1):
        out[f"P{i}"] = dict(
            name=p["project_name"],
            what=p["description"],
            result=evidence.result(p),
            tools=", ".join(p["tech_stack"]),
        )
        if p.get("part"):
            out[f"P{i}"]["my_part"] = p["part"]
    t = s["template"]
    years = evidence.experience(s["picks"])
    held = {
        p[
            "role_title"
        ]: f"{p['role_title']} ({p.get('start_date') or '?'} to {p.get('end_date') or '?'})"
        for p in s["picks"]
        if evidence.has_job(p) and p.get("role_title")
    }
    out["ME"] = dict(
        job_titles=unique(list(held)),
        experience=f"{years} of experience: {', '.join(held.values())}"
        if years
        else "",
        skills=allowed_skills(s),
        achievements=[x for g in (t.get("other_sections") or {}).values() for x in g]
        + [c["name"] for c in t["certifications"]],
        about=t["base_summary"] if len(t["base_summary"].split()) > 3 else "",
        answers=[a for a in s.get("answers", []) if a["answer"].strip()],
    )
    return out


def fact_text(s, name):
    """The same facts as plain text, for checking. A summary may draw on all of them."""
    all_facts = facts(s)
    if name in all_facts:
        chosen = [all_facts[name]]
        # An answer that names the project counts for that project too.
        title = all_facts[name].get("name", "")
        chosen += [
            a
            for a in all_facts["ME"]["answers"]
            if title and includes(a["question"] + " " + a["answer"], title)
        ]
    else:
        chosen = list(all_facts.values())
    return "\n".join(
        json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
        for f in chosen
        for v in f.values()
    )


def shown_words(s, name):
    """The employer's words this project plainly shows, with a quote the matcher had to give."""
    picks = [p for i, p in enumerate(s["picks"], 1) if name in (f"P{i}", "ALL")]
    return ", ".join(
        n["phrase"]
        for n in s["needs"]
        for p in picks
        if (p.get("proofs") or {}).get(n["id"], {}).get("strength") == "direct"
    )


def select(s, options, projects, kept):
    """The final choice, with a reason for each project. Code supplies the scores and proof, and
    falls back to its own choice if the answer doesn't hold up."""
    backup = evidence.team(options, s["needs"], kept)
    fits = [o for o in options if o["id"] in kept or o["fit"] >= evidence.FLOOR]
    room = {
        kind: cap - sum(o["kind"] == kind and o["id"] in kept for o in options)
        for kind, cap in evidence.LIMITS.items()
    }
    open_choice = any(
        sum(o["kind"] == kind and o["id"] not in kept for o in fits) > n > 0
        for kind, n in room.items()
    )
    if not llm.key or not open_choice:
        return backup, {}
    phrases = {n["id"]: f"{n['phrase']} ({n['weight']})" for n in s["needs"]}
    needs = {n["id"]: n for n in evidence.countable(s["needs"])}
    direct = [
        n for o in fits for n, x in o["proofs"].items() if x["strength"] == "direct"
    ]
    # Required skills that would vanish from the resume without this one project.
    rare = {n for n in needs if needs[n]["weight"] == "must" and direct.count(n) == 1}
    codes, listed = {}, []
    for kind in evidence.LIMITS:
        best = sorted(
            (o for o in fits if o["kind"] == kind),
            key=lambda o: (o["id"] not in kept, -o["fit"]),
        )[:15]
        for o in best:
            code, p = f"C{len(codes) + 1}", projects[o["id"]]
            codes[code] = o
            listed.append(
                dict(
                    id=code,
                    name=p["project_name"],
                    kind="work" if kind == "professional" else "personal",
                    already_chosen=o["id"] in kept,
                    what=p["description"],
                    result=evidence.result(p),
                    fit=o["fit"],
                    shows=[
                        phrases[n] + ("" if x["strength"] == "direct" else ", loosely")
                        for n, x in o["proofs"].items()
                        if n in phrases
                    ],
                    only_project_that_shows=[
                        needs[n]["phrase"]
                        for n, x in o["proofs"].items()
                        if n in rare and x["strength"] == "direct"
                    ],
                )
            )

    def check(r):
        found = [c.id for c in r.chosen]
        if len(set(found)) != len(found) or not set(found) <= set(codes):
            raise ValueError("Choose each project once, by its id.")
        for kind, cap in evidence.LIMITS.items():
            if sum(codes[i]["kind"] == kind for i in found) > cap:
                raise ValueError("Choose at most 3 work and 2 personal projects.")
        if not set(kept) <= {codes[i]["id"] for i in found}:
            raise ValueError("Keep every project marked already_chosen.")
        return r

    try:
        answer = llm.ask(
            s["thread_id"],
            "Choosing projects",
            "select",
            prompts.SELECTOR,
            prompts.SELECT,
            dict(job=s["job"]["title"], ad=s["raw_jd_text"][:9000], projects=listed),
            Selected,
            check,
        )
    except HTTPException:
        return backup, {}
    order = list(evidence.LIMITS)
    chosen = sorted(answer.chosen, key=lambda c: order.index(codes[c.id]["kind"]))
    return (
        [codes[c.id]["id"] for c in chosen],
        {codes[c.id]["id"]: c.reason for c in chosen},
    )


def by_code(s, found):
    """Models sometimes answer with a project's name instead of its code."""
    names = {
        tuple(tokens(p["project_name"])): f"P{i}" for i, p in enumerate(s["picks"], 1)
    }
    for x in found:
        x.project = names.get(tuple(tokens(x.project)), x.project.strip())
    return {x.project for x in found}


def allowed_skills(s):
    """Skills this person can list: confirmed by them, on their profile, used or plainly shown in
    a chosen project, or plainly shown in another project of their own."""
    shown = set(s.get("own", [])) | {
        need
        for p in s["picks"]
        for need, x in (p.get("proofs") or {}).items()
        if x["strength"] == "direct"
    }
    confirmed = [
        n["phrase"]
        for n in s["needs"]
        if n["id"] in shown | set(s.get("confirmed", []))
        and n["kind"] in ("skill", "practice", "people")
        and n["on"]
    ]
    base = [v for g in s["template"]["base_skills"].values() for v in g]
    used = [t for p in s["picks"] for t in p["tech_stack"]]
    return unique(confirmed + base + used)


# ---- Agent 3: plans the keywords


def plan(s):
    """Which of the employer's words this person can prove, and where each one belongs."""
    all_facts = facts(s)
    provable = [
        dict(
            need=n["id"],
            phrase=n["phrase"],
            kind=n["kind"],
            weight=n["weight"],
            shown_in=shown,
        )
        for n in evidence.countable(s["needs"])
        if (
            shown := {
                f"P{i}": p["proofs"][n["id"]]["quote"]
                for i, p in enumerate(s["picks"], 1)
                if n["id"] in p["proofs"]
            }
        )
        or n["id"] in s.get("confirmed", [])
    ]
    size = len(s["picks"])
    if not llm.key or not provable:
        return dict(
            core=[],
            background=[],
            projects=[
                dict(project=f"P{i}", angle="", bullets=3) for i in range(1, size + 1)
            ],
        )

    def check(p):
        by_code(s, p.keywords)
        if by_code(s, p.projects) != {f"P{i}" for i in range(1, size + 1)}:
            raise ValueError("Plan every project exactly once.")
        return p

    ids = {x["need"]: x for x in provable}
    answer = llm.ask(
        s["thread_id"],
        "Planning keywords",
        "plan",
        prompts.PLANNER,
        prompts.PLAN,
        dict(job=s["job"]["title"], provable=provable, facts=all_facts),
        Plan,
        check,
    )
    words = [
        k.model_dump()
        for k in answer.keywords
        if k.need in ids
        and (k.project in ids[k.need]["shown_in"] or not ids[k.need]["shown_in"])
    ]
    named = lambda w: w["use"] == "core" and ids[w["need"]]["kind"] != "people"
    core = [w for w in words if named(w)]
    return dict(
        core=core[:14],
        background=[w for w in words if w not in core],
        projects=[p.model_dump() for p in answer.projects],
    )


# ---- Agent 4: writes


def write(s, twist=""):
    """A complete first draft. Returns lines with their proof, and grouped skills."""
    all_facts, p = facts(s), s["plan"]
    names = [f"P{i}" for i in range(1, len(s["picks"]) + 1)]
    if not llm.key:
        lines = [
            dict(id="S", project="ALL", text=s["template"]["base_summary"], proof=[])
        ]
        for name, pick in zip(names, s["picks"]):
            texts = [evidence.result(pick), pick["description"]]
            lines += [
                dict(id=f"{name}.{i}", project=name, text=t, proof=[t])
                for i, t in enumerate(filter(None, texts), 1)
            ]
        return dict(lines=lines, skills=plain_skills(s))

    def check(w):
        if by_code(s, w.projects) != set(names):
            raise ValueError(f"Return exactly these projects: {', '.join(names)}.")
        if any(not x.bullets for x in w.projects):
            raise ValueError("Give every project at least one bullet.")
        return w

    w = llm.ask(
        s["thread_id"],
        "Writing",
        "write",
        prompts.WRITER,
        f"{prompts.WRITE}\n{twist}",
        dict(
            job=s["job"]["title"],
            job_title=ad_title(s),
            keyword_plan=dict(
                work_into_sentences=[
                    {k: x[k] for k in ("say", "project")} for x in p["core"]
                ],
                skills_list_is_enough=[x["say"] for x in p["background"]],
                projects=p["projects"],
            ),
            must_be_listed=[x for x, _ in wanted_skills(s)],
            facts=all_facts,
        ),
        Written,
        check,
    )
    lines = [dict(id="S", project="ALL", text=w.summary.text, proof=w.summary.proof)]
    for name in names:
        done = next(x for x in w.projects if x.project == name)
        # The result goes first, wherever the writer put it.
        amounts = digits(all_facts[name]["result"])
        bullets = sorted(done.bullets[:6], key=lambda b: not amounts & digits(b.text))
        lines += [
            dict(id=f"{name}.{i}", project=name, text=clean(b.text), proof=b.proof)
            for i, b in enumerate(bullets, 1)
        ]
    return dict(lines=lines, skills=tidy_skills(s, [g.model_dump() for g in w.skills]))


def clean(text):
    return re.sub(r"^[\s•·*–-]+", "", text).strip()


def plain_skills(s):
    groups = [
        dict(name=k, items=list(v)) for k, v in s["template"]["base_skills"].items()
    ]
    asked = [f for n in evidence.countable(s["needs"]) for f in evidence.forms(n)]
    extra = [
        x
        for x in allowed_skills(s)
        if not any(same(x, y) for g in groups for y in g["items"])
        and any(same(x, a) for a in asked)
    ]
    return tidy_skills(
        s, groups + ([dict(name="Additional", items=extra)] if extra else [])
    )


# Where a skill belongs: the group's name, how writers tend to call that group, what goes in it.
SHELVES = [
    (
        "Languages",
        r"language|programming",
        r"^(?:python|java|javascript|typescript|go|golang|rust|c|c\+\+|c#|ruby|php|swift|kotlin|scala|r|bash|html|css|solidity)$",
    ),
    (
        "Consulting and Domain",
        r"consult|domain|business|industry",
        r"consult|sales|solutions?\b(?! design)|\bclients?\b|customer|advis|workshop|training delivery|product management|finance|banking|health|retail|commerce",
    ),
    (
        "Leadership and Teamwork",
        r"leader|team|people|collab|communicat",
        r"leader|mentor|coach|people manag|\bteam|stakeholder|communicat|influenc|negotiat|collaborat|strateg|technical direction|delivery manag|problem.solving|change manag|cross.functional|analytical",
    ),
    (
        "Engineering Practices",
        r"practice|quality|testing|method",
        r"testing|\btests?\b|code review|secure coding|agile|scrum|continuous improvement|solution design|architectur\w* decision|software architecture|\bkpis?\b|\bdora\b|\bspace\b|metrics|risk|controls|code generation|tooling|open.source",
    ),
    (
        "Data",
        r"data|storage",
        r"sql|data|\betl\b|\belt\b|warehous|analytic|spark|hadoop|kafka|streaming|snowflake|airflow|\bdbt\b|mongo|postgres|redis|neo4j|elastic|tableau|power bi|excel|pandas|numpy|statistic|pgvector",
    ),
    (
        "AI and ML",
        r"\bai\b|\bml\b|llm|machine|model|agent",
        r"\bai\b|\bml\b|llm|\brag\b|\bnlp\b|language|learning|model|diffusion|tensorflow|torch|keras|scikit|\bjax\b|\bsax\b|\btpus?\b|\bgpus?\b|agent|prompt|embedding|vision|neural|hugging|lang(?:chain|graph|fuse)|llama|openai|gemini|inference|tuning|speech|transformer|rerank|guardrail|\bmcp\b|\ba2a\b|search|retriev|knowledge|computer use",
    ),
    (
        "Cloud and DevOps",
        r"cloud|devops|infra|platform",
        r"cloud|\baws\b|azure|\bgcp\b|docker|kubernetes|terraform|helm|ansible|jenkins|\bci\b|github actions|linux|devops|serverless|microservice|distributed|monitor|observab|telemetry|prometheus|grafana|architect|deploy|infrastructure|legacy|scal",
    ),
    (
        "Backend and Tools",
        r"back.?end|web|tool|framework|software",
        r"api|backend|frontend|web|react|node|django|flask|spring|express|git\b|test|o ?auth|security",
    ),
]
# Too vague for a recruiter to search for or test.
EMPTY = {
    " ".join(tokens(x))
    for x in "planning|reflection|web search|teamwork|leadership|time management|debugging|critical thinking|analytical skills|programming|coding|computer science".split(
        "|"
    )
} | VAGUE


def capital(s, skill):
    """Words from the ad in one style for a list: 'Stakeholder management', 'Engineering KPIs'.
    Names this person wrote stay as they are, because some are small on purpose, like dbt."""
    own = [v for g in s["template"]["base_skills"].values() for v in g]
    own += [t for p in s["picks"] for t in p["tech_stack"]]
    if skill in own:
        return skill
    ways = any(same(skill, n["phrase"]) and n["kind"] != "skill" for n in s["needs"])
    if ways:
        # Title Case becomes plain, but acronyms such as DORA and KPIs stay.
        skill = " ".join(
            w if w[1:] != w[1:].lower() else w.lower() for w in skill.split()
        )
    return skill[0].upper() + skill[1:] if skill.split()[0].islower() else skill


def shelve(groups, skill):
    """Put a skill in the group where a recruiter would look for it, making the group if needed."""
    name, usual, _ = next(
        (x for x in SHELVES if re.search(x[2], skill, re.I)),
        ("Additional", r"additional|other", ""),
    )
    # A lone "API design" is better off next to the cloud skills than in a group of its own.
    near = "cloud|platform|infra" if name == "Backend and Tools" else usual
    home = next(
        (g for p in (usual, near) for g in groups if re.search(p, g["name"], re.I)),
        None,
    )
    if home:
        home["items"].append(skill)
    else:
        groups.append(dict(name=name, items=[skill]))
    return groups


def wanted_skills(s):
    """What the job asks for and this person can list, as (skill, every way to write it)."""
    allowed, out = allowed_skills(s), []
    for n in evidence.countable(s["needs"]):
        names = [tuple(tokens(f)) for f in evidence.forms(n)]
        found = next((a for a in allowed if tuple(tokens(a)) in names), None)
        if found:
            out.append((found, names))
    return out


def tidy_skills(s, groups, limit=760):
    """Only skills this person can list, no repeats, the employer's wants first, every skill in a
    fitting group, and short enough to read."""
    allowed = allowed_skills(s)
    asked = {
        tuple(tokens(f)): (
            evidence.WEIGHT[n["weight"]],
            n["phrase"] if len(tokens(n["phrase"])) <= len(tokens(f)) else f,
        )
        for n in reversed(evidence.countable(s["needs"]))
        for f in evidence.forms(n)
    }
    apart, practices = SHELVES[1:3], SHELVES[3]
    seen, short, out, moved = set(), set(), [], []
    for g in groups:
        items = []
        for x in g["items"]:
            name = tuple(tokens(x))
            # "Multi-agent systems" adds nothing next to "Multi-agent orchestration".
            root = tuple(tokens(re.sub(r"\s+orchestration$", "", evidence.core(x))))
            if (
                name in seen
                or (len(root) > 1 and root in short)
                or (" ".join(name) in EMPTY and name not in asked)
                or not any(same(x, a) for a in allowed)
            ):
                continue
            seen.add(name)
            short.add(root)
            x = asked[name][1] if name in asked and same(asked[name][1], x) else x
            # People skills away from the tools, and practices away from the people skills.
            fits = [bool(re.search(inside, x, re.I)) for _, _, inside in apart]
            here = [bool(re.search(usual, g["name"], re.I)) for _, usual, _ in apart]
            misplaced = any(f and not h for f, h in zip(fits, here)) or (
                any(here) and not any(fits) and re.search(practices[2], x, re.I)
            )
            (moved if misplaced else items).append(x)
        if items:
            out.append(dict(name=g["name"], items=items))
    # A confirmed or proven must-have never goes missing. One name per need is enough.
    for skill, names in wanted_skills(s):
        if not seen & set(names):
            seen.add(tuple(tokens(skill)))
            moved.append(skill)
    for skill in moved:
        shelve(out, skill)
    weight = lambda x: asked.get(tuple(tokens(x)), (0,))[0]
    for g in out:
        g["items"] = [
            capital(s, x) for x in sorted(g["items"], key=lambda x: -weight(x))
        ]
    while sum(len(g["name"]) + 2 + len(", ".join(g["items"])) for g in out) > limit:
        g = min(out, key=lambda g: (weight(g["items"][-1]), -len(g["items"])))
        g["items"].pop()
        out = [g for g in out if g["items"]]
    # Technical skills first.
    return sorted(
        out, key=lambda g: any(re.search(x[1], g["name"], re.I) for x in apart)
    )


# ---- Agent 5: reviews


def review(s, lines, job="check"):
    """Compare each line with its source, claim by claim. The reviewer never sees who wrote it.
    It must quote proof for every claim, and code checks that the quotes are real.
    Returns {line id: (what is wrong, a corrected line)} for the lines that fail."""
    if not llm.key or not lines:
        return {}
    ids = [x["id"] for x in lines]

    def check(r):
        if sorted(v.id for v in r.lines) != sorted(ids):
            raise ValueError("Give exactly one verdict for every line id.")
        if any(not v.claims for v in r.lines):
            raise ValueError("List the claims of every line.")
        return r

    answer = llm.ask(
        s["thread_id"],
        "Second fact check" if job == "second check" else "Fact check",
        job,
        prompts.REVIEWER,
        prompts.REVIEW,
        dict(
            job_title=s["job"]["title"],
            facts=facts(s),
            lines=[{k: x[k] for k in ("id", "project", "text")} for x in lines],
        ),
        Review,
        check,
    )
    failed = {}
    for x in lines:
        v = next(v for v in answer.lines if v.id == x["id"])
        known = fact_text(s, x["project"])
        loose = [
            c.says for c in v.claims if len(tokens(c.says)) > 1 and not proves(c, known)
        ]
        if v.verdict != "ok":
            failed[x["id"]] = (v.problem or ", ".join(loose), v.fix)
        elif loose:
            failed[x["id"]] = (", ".join(loose), v.fix)
    return failed


def proves(claim, known):
    """A quote counts when it is really in the facts and holds the claim's numbers."""
    if not claim.quote.strip() or numbers(claim.says) - numbers(claim.quote):
        return False
    have = set(tokens(known))
    words = tokens(claim.quote)
    # Reviewers sometimes join two pieces of the facts, which is fine if the words are all there.
    return quoted(claim.quote, known) or sum(w in have for w in words) >= 0.9 * len(
        words
    )


def style_check(s, lines):
    """Lines a person wouldn't write. A light model is enough for this."""
    if not llm.key or not lines:
        return {}
    known = {x["id"] for x in lines}
    try:
        answer = llm.ask(
            s["thread_id"],
            "Style check",
            "style",
            prompts.STYLIST,
            prompts.STYLE,
            dict(lines=[{k: x[k] for k in ("id", "text")} for x in lines]),
            Style,
        )
    except HTTPException:
        # Nice to have. The facts are checked separately.
        return {}
    return {n.id: n for n in answer.lines if n.reads != "ok" and n.id in known}


def rewrite(s, broken, lines):
    """The writer repairs only the lines that failed, knowing why."""
    ids = {x["id"] for x in broken}
    words = [w["say"] for w in s["plan"]["core"]]

    def check(r):
        if {x.id for x in r.lines} != ids:
            raise ValueError(f"Return exactly these lines: {', '.join(sorted(ids))}.")
        return r

    answer = llm.ask(
        s["thread_id"],
        "Fixing lines",
        "write",
        prompts.WRITER,
        prompts.FIX.replace("{summary}", prompts.SUMMARY if "S" in ids else ""),
        dict(
            job=s["job"]["title"],
            job_title=ad_title(s),
            fix_these=[
                {k: x[k] for k in ("id", "project", "text", "problem", "idea")}
                | {"keep": [w for w in words if includes(x["text"], w)]}
                for x in broken
            ],
            other_lines=[x["text"] for x in lines if x["id"] not in ids],
            facts=facts(s),
        ),
        Rewrites,
        check,
    )
    return {x.id: x for x in answer.lines}


# ---- Editing help and GitHub import


def suggest(s, d, request):
    """Edits the person asked for. Anything the facts don't back up is held back, and we say so."""
    targets = {"/summary": ("ALL", d["summary"])}
    names = {p["id"]: f"P{i}" for i, p in enumerate(s["picks"], 1)}
    for i, e in enumerate(d["entries"]):
        for j, b in enumerate(e["bullets"]):
            targets[f"/entries/{i}/bullets/{j}"] = (names[e["id"]], b)
    if not llm.key:
        patches = []
        for path, (_, text) in targets.items():
            if "summary" in request.lower() and path != "/summary":
                continue
            new = re.sub(
                r"\b(?:successfully |effectively |actively |significantly |in order |various |a variety of )",
                "",
                text,
                flags=re.I,
            )
            if new != text:
                patches.append(
                    dict(path=path, value=new[:1].upper() + new[1:], before=text)
                )
        return dict(
            patches=patches,
            message="Without an AI key I can only remove filler words.",
        )
    answer = llm.ask(
        s["thread_id"],
        "Copilot",
        "write",
        prompts.WRITER,
        prompts.COPILOT,
        dict(
            request=request,
            job=s["job"]["title"],
            lines=[dict(path=k, project=v[0], text=v[1]) for k, v in targets.items()],
            facts=facts(s),
        ),
        Suggestions,
    )
    vocab = evidence.vocabulary(s["picks"], s["needs"], allowed_skills(s))
    lines = [
        dict(
            id=p.path,
            project=targets[p.path][0],
            text=clean(p.value),
            before=targets[p.path][1],
        )
        for p in answer.patches
        if p.path in targets and clean(p.value) != targets[p.path][1]
    ]
    bad = {
        x["id"]
        for x in lines
        if evidence.untrue(
            x["text"], fact_text(s, x["project"]) + "\n" + x["before"], vocab
        )
    }
    bad |= set(review(s, [x for x in lines if x["id"] not in bad]))
    held = len(bad)
    note = (
        f" I held back {held} suggestion{'s' if held > 1 else ''} your projects don't back up."
        if held
        else ""
    )
    return dict(
        patches=[
            dict(path=x["id"], value=x["text"], before=x["before"])
            for x in lines
            if x["id"] not in bad
        ],
        message=answer.message + note,
    )


def describe_repo(repo, readme, languages):
    """A project entry from what a repository says about itself."""
    about = repo.get("description") or ""
    tags = [*languages, *(repo.get("topics") or [])]
    paragraphs = [
        re.sub(r"[*_`>#]|\[([^\]]*)\]\([^)]*\)", r"\1", p).strip()
        for p in re.split(r"\n\s*\n", readme)
        if not re.match(r"\s*(?:#|!\[|\[!\[|<|```|[-*|])", p)
    ]
    first = next((p for p in paragraphs if len(p.split()) > 8), "")
    plain = dict(
        description=(first or about)[:1200], impact=None, tech_stack=unique(tags)[:12]
    )
    if not llm.key or len(readme) < 200:
        return plain
    text = "\n".join([about, readme[:14000], ", ".join(tags)])

    def check(r):
        if not quoted(r.quote, text):
            raise ValueError("Copy the quote word for word from the README.")
        if numbers(r.description + " " + r.impact) - numbers(text):
            raise ValueError("Use only numbers that are in the README.")
        return r

    try:
        r = llm.ask(
            None,
            "Reading a repository",
            "read",
            prompts.ARCHIVIST,
            prompts.REPOSITORY,
            dict(name=repo["name"], about=about, languages=tags, readme=readme[:14000]),
            Imported,
            check,
        )
    except Exception:
        return plain
    return dict(
        description=r.description,
        impact=r.impact or None,
        tech_stack=[t for t in unique(r.tech_stack) if includes(text, t)][:10]
        or plain["tech_stack"],
    )
