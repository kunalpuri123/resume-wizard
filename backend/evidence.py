"""Facts, proof and scores. There is no AI in this file: code decides what counts as proven."""

import itertools
import re
from datetime import date
from .text import digits, includes, named, numbers, quoted, tokens, unique, when

WEIGHT = {"must": 3, "important": 2, "nice": 1}
STRENGTH = {"direct": 1, "related": 0.5}
LIMITS = {"professional": 3, "personal": 2}
FLOOR = 8  # A project scoring less than this has no real link to the job.
TOOLS = """Python|Java|JavaScript|TypeScript|Go|Rust|C++|C#|Ruby|PHP|Swift|Kotlin|Scala|SQL|NoSQL|PostgreSQL|MySQL|MongoDB|Redis|SQLite|Cassandra|DynamoDB|Elasticsearch|Neo4j|Snowflake|BigQuery|Databricks|Spark|Hadoop|Airflow|Kafka|RabbitMQ|Docker|Kubernetes|OpenShift|Helm|Terraform|Ansible|Jenkins|GitHub Actions|CI/CD|AWS|AWS Lambda|Azure|GCP|Linux|Git|React|Next.js|Angular|Vue|Svelte|Node.js|Express|NestJS|Django|Flask|FastAPI|Spring Boot|.NET|GraphQL|REST APIs|gRPC|WebSockets|Tailwind|HTML|CSS|Figma|PyTorch|TensorFlow|Keras|Scikit-learn|Pandas|NumPy|Hugging Face|LangChain|LangGraph|LlamaIndex|CrewAI|AutoGen|OpenAI|RAG|LLMs|Generative AI|Machine learning|Deep learning|NLP|Computer vision|MLOps|LLMOps|MCP|pgvector|Pinecone|Weaviate|Vector databases|Prompt engineering|Fine-tuning|vLLM|Prometheus|Grafana|OpenTelemetry|Langfuse|Solidity|Ethereum|Web3.js|Hardhat|Smart contracts|Agile|Scrum|Jira|Tableau|Power BI|Excel|Salesforce|Microservices|System design|Data analysis|A/B testing|Selenium|Cypress|Playwright|Jest|Pytest""".split(
    "|"
)
# Written like names, but they are not tools anyone would have to prove.
PLAIN = "AI API APIs UI UX IT ML LLM LLMs REST HTTP JSON PDF".split()


def result(p):
    return p.get("impact") or p.get("result") or ""


def source(p):
    """Everything a project says about itself. Nothing outside this can be claimed for it."""
    return "\n".join(
        filter(
            None,
            [
                p["project_name"],
                p["description"],
                p.get("impact"),
                p.get("result"),
                p.get("part"),
                ", ".join(p["tech_stack"]),
            ],
        )
    )


def forms(need):
    return [need["phrase"], *need["also"]]


def countable(needs):
    """Needs a project or skill can show. Degrees, years and locations are checked by the person."""
    return [n for n in needs if n["on"] and n["kind"] != "qualification"]


TAILS = set(
    "framework platform tool system solution application app architecture pipeline technology store database library service development experience skill concept principle method technique practice".split()
)


def core(phrase):
    """'LLM evaluation frameworks' without its generic ending: 'LLM evaluation'."""
    words = phrase.split()
    while len(words) > 1 and set(tokens(words[-1])) <= TAILS:
        words.pop()
    return " ".join(words)


def literal(needs, text):
    """Needs the text names outright. A shorter form of the name counts as close, unless it is
    a tool in its own right."""
    found = {}
    for n in needs:
        form = next((f for f in forms(n) if includes(text, f)), None)
        if form:
            # "budgets" also turns up in "token budget", so one everyday word is only a hint.
            hint = n["kind"] != "skill" and len(tokens(form)) == 1
            found[n["id"]] = {
                "strength": "related" if hint else "direct",
                "quote": form,
            }
            continue
        short = core(n["phrase"])
        if short != n["phrase"] and includes(text, short):
            named_tool = any(tokens(short) == tokens(t) for t in TOOLS)
            sure = named_tool or len(tokens(short)) > 1
            found[n["id"]] = {
                "strength": "direct" if sure else "related",
                "quote": short,
            }
    return found


def accept(needs, project, proofs):
    """Keep an agent's proof only if its quote really is in the project."""
    ids, text, kept = {n["id"] for n in needs}, source(project), {}
    for p in proofs:
        if p.need in ids and quoted(p.quote, text):
            old = kept.get(p.need)
            if not old or STRENGTH[p.strength] > STRENGTH[old["strength"]]:
                kept[p.need] = {"strength": p.strength, "quote": p.quote.strip()}
    return kept


def merge(*found):
    """Combine several passes, keeping the strongest proof for each need."""
    out = {}
    for proofs in found:
        for need, p in proofs.items():
            if (
                need not in out
                or STRENGTH[p["strength"]] > STRENGTH[out[need]["strength"]]
            ):
                out[need] = p
    return out


def fit(proofs, needs):
    """0 to 100: how much one project shows, against the most one project can reasonably show."""
    live = countable(needs)
    # The more an ad asks for, the more of it a good project can show.
    most = min(12, max(6, len(live) // 3))
    top = sum(sorted((WEIGHT[n["weight"]] for n in live), reverse=True)[:most])
    got = sum(
        WEIGHT[n["weight"]] * STRENGTH[proofs[n["id"]]["strength"]]
        for n in live
        if n["id"] in proofs
    )
    return min(100, round(100 * got / top)) if top else 0


def share(needs, proven):
    """Percent of the job's needs that are proven, counting required ones most."""
    live = countable(needs)
    total = sum(WEIGHT[n["weight"]] for n in live)
    got = sum(WEIGHT[n["weight"]] * proven.get(n["id"], 0) for n in live)
    return round(100 * got / total) if total else 0


def team(options, needs, kept=()):
    """Choose the projects that show the most between them, not the highest single scores.
    'options' are dicts with id, kind, fit, proofs, result and end."""
    live = {n["id"]: WEIGHT[n["weight"]] for n in countable(needs)}
    chosen = [o for o in options if o["id"] in kept]

    def value(group):
        best = {}
        for o in group:
            for need, p in o["proofs"].items():
                best[need] = max(best.get(need, 0), STRENGTH[p["strength"]])
        together = sum(live.get(n, 0) * s for n, s in best.items())
        return together + sum(o["fit"] / 25 + bool(o["result"]) / 2 for o in group)

    pools = []
    for kind, cap in LIMITS.items():
        room = cap - sum(o["kind"] == kind for o in chosen)
        pool = sorted(
            (
                o
                for o in options
                if o["kind"] == kind and o["id"] not in kept and o["fit"] >= FLOOR
            ),
            key=lambda o: (-o["fit"], o["id"]),
        )[:10]
        pools.append(list(itertools.combinations(pool, min(max(room, 0), len(pool)))))
    best = max(
        (a + b for a in pools[0] for b in pools[1]),
        key=lambda group: value([*chosen, *group]),
    )
    order = list(LIMITS)
    return [
        o["id"]
        for o in sorted(
            [*chosen, *best], key=lambda o: (order.index(o["kind"]), -o["fit"])
        )
    ]


def prose(draft):
    return "\n".join(
        [draft["summary"], *(b for e in draft["entries"] for b in e["bullets"])]
    )


def coverage(needs, draft, picks, proven):
    """Where each of the employer's words shows up on the page."""
    sentences = prose(draft)
    lists = "\n".join(
        [", ".join(g["items"]) for g in draft["skills"]]
        + [e["title"] for e in draft["entries"]]
        + [
            f"{p.get('role_title') or ''}\n{', '.join(p['tech_stack']) if p['project_type'] == 'personal' else ''}"
            for p in picks
        ]
    )
    out = []
    names = lambda n, text: (
        any(includes(text, f) for f in forms(n))
        or literal([n], text).get(n["id"], {}).get("strength") == "direct"
    )
    for n in countable(needs):
        inside = names(n, sentences)
        listed = inside or names(n, lists)
        out.append(
            dict(
                id=n["id"],
                phrase=n["phrase"],
                kind=n["kind"],
                weight=n["weight"],
                place="sentence" if inside else "list" if listed else "",
                proven=proven.get(n["id"], 0) > 0,
            )
        )
    return out


def ats(found):
    """How much of the ad's wording is on the page, required words counting most. Scanners give
    people skills little weight, so they count half here."""
    worth = lambda c: WEIGHT[c["weight"]] / (2 if c["kind"] == "people" else 1)
    total = sum(map(worth, found))
    return (
        round(100 * sum(worth(c) for c in found if c["place"]) / total) if total else 0
    )


def vocabulary(projects, needs, skills=()):
    """Tool names worth checking when they turn up in a sentence."""
    names = [t for p in projects for t in p["tech_stack"]] + list(skills)
    names += [n["phrase"] for n in needs if n["kind"] == "skill"]
    return [t for t in unique(names + TOOLS) if t not in PLAIN and len(t) > 1]


def untrue(line, facts, vocab):
    """What code alone can prove wrong: numbers and tools that are not in the facts."""
    out = [
        f"{n} is not a number in the facts"
        for n in sorted(numbers(line) - numbers(facts))
    ]
    out += [
        f"the facts do not mention {t}"
        for t in vocab
        if named(line, t) and not includes(facts, t)
    ]
    if re.search(r"https?://|www\.|[<>][a-z]+[ >]", line, re.I):
        out.append("it contains a link or markup")
    if miscredited(line, facts):
        out.append("the facts do not say that one caused the other")
    return out


# "Cut costs by 40% by adding a cache" and "Added a cache, which cut costs by 40%".
BY = re.compile(r"\b(?:by|through|via)\s+(?:\w+ly\s+)?(\w{2,}ing)\b", re.I)
LED_TO = re.compile(
    r",\s+(?:bringing|cutting|raising|reducing|lowering|improving|increasing|saving|making|letting|dropping|lifting|halving|doubling|tripling|boosting|speeding)\b"
    r"|\bso that\b|\b(?:which|that)\s+(?:\w+ly\s+)?(?:halved|doubled|tripled|cut|raised|reduced|lowered|improved|increased|saved|brought|made|let|dropped|lifted|boosted|sped)\b",
    re.I,
)
BUILDING = "building creating developing designing writing deploying launching shipping".split()
BUILT = "built created developed designed wrote deployed launched shipped".split()
MEASURED = re.compile(
    r"\b(?:halv|doubl|tripl|cut|reduc|lower|rais|improv|increas|sav|boost|speed)", re.I
)


def credits(text):
    """Every (step, result) pair a text connects, with the verb that opens the step."""
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        for m in BY.finditer(sentence):
            out.append((sentence[m.end() :], sentence[: m.start()], m[1]))
        for m in LED_TO.finditer(sentence):
            step = sentence[: m.start()].strip()
            if step:
                out.append((step, sentence[m.start() :], step.split()[0]))
    return out


def miscredited(line, facts):
    """Is a result put down to one step although the facts only say that both are true?
    A project's result comes from the whole project, so 'by building ...' is fine here. Whether
    it really describes the project is for the reviewer."""
    stems = lambda t: {w[:5] for w in tokens(t) if len(w) > 3 and w not in SMALL}
    for step, result, verb in credits(line):
        amounts = digits(result)
        if verb.casefold() in BUILDING + BUILT or not (
            amounts or MEASURED.search(result)
        ):
            continue
        if not any(
            stems(step) & stems(known_step)
            and (
                amounts & digits(known)
                if amounts
                else len(stems(result) & stems(known)) >= 2
            )
            for known_step, known, _ in credits(facts)
        ):
            return True
    return False


SMALL = set(
    "the and with for from that its into each which when then than every using use used while against across per between".split()
)
DULL = SMALL | set(
    "built build building developed created wrote worked working implemented service system backend application app project tool technology stack various".split()
)


def only_tools(line, names):
    """'Used FastAPI, PostgreSQL and Redis.' says nothing about the work."""
    left, found = f" {' '.join(tokens(line))} ", 0
    for n in sorted((" ".join(tokens(n)) for n in names), key=len, reverse=True):
        if n and f" {n} " in left:
            left, found = left.replace(f" {n} ", "  "), found + 1
    rest = {t for t in left.split() if len(t) > 2 and t not in DULL}
    return found > 1 and len(rest) < 2


def alike(a, b):
    """Do two lines make the same point?"""
    x, y = ({t for t in tokens(v) if len(t) > 2 and t not in SMALL} for v in (a, b))
    return len(x & y) > 0.5 * (min(len(x), len(y)) or 1)


def has_job(p):
    """A work project someone can place in a job. Without one it is listed under Projects."""
    return p["project_type"] == "professional" and bool(
        p.get("company_name") or p.get("role_title")
    )


def experience(picks):
    """Years spent in the jobs on the page, counting overlaps once: '3 years', '2+ years'.
    Empty below one year, or when the dates don't say."""
    today, months = date.today(), set()
    for p in filter(has_job, picks):
        (y1, m1), (y2, m2) = when(p.get("start_date")), when(p.get("end_date"))
        if not y1 or not y2:
            continue
        if y2 == 9999:
            y2, m2 = today.year, today.month
        # A bare year counts from its start, so 2023 to 2025 is two years.
        months |= set(range(y1 * 12 + (m1 or 1), y2 * 12 + m2 + 1))
    years, rest = divmod(len(months), 12)
    if not years:
        return ""
    return f"{years}+ years" if rest else f"{years} year{'s' if years > 1 else ''}"


CLICHES = """leverag|utiliz|utilis|spearhead|architected|engineered|orchestrated|robust|seamless|cutting-edge|state-of-the-art|innovative|comprehensive|extensive|proven track|results-driven|passionate|dynamic|holistic|pivotal|successfully|effectively|efficiently|significantly|streamlin|enterprise-grade|production-grade|high-performance|world-class|resulting in|ensuring|thereby|while maintaining|while ensuring|harness|empower|delve|showcas""".split(
    "|"
)


# "Added caching, in a project that uses Redis": writing around a tool instead of saying what it did.
AROUND = re.compile(
    r"\b(?:in|on|for|with) an? (?:[\w-]+ )?(?:project|platform|pipeline|system|app|service|stack) (?:that uses|using|built (?:with|on|in))\b",
    re.I,
)


def stiff(lines):
    """Habits that make text sound machine-written, by line id."""
    out, openers, building = {}, set(), 0
    for i, text in lines:
        low = text.casefold()
        why = [f'remove "{w}"' for w in CLICHES if re.search(rf"\b{re.escape(w)}", low)]
        words = text.split()
        if i != "S":
            opener = tokens(words[0])[:1] if words else []
            if tuple(opener) in openers:
                why.append(f'another bullet already opens with "{words[0]}"')
            openers.add(tuple(opener))
            if len(words) > 38:
                why.append("cut it to 32 words or fewer, or split it")
        if re.search(r"\s[—–-]\s|—", text):
            why.append("do not use a dash as punctuation")
        if AROUND.search(text):
            why.append("say what the tool did there, or leave the tool out")
        building += "by building" in low
        if building > 2 and "by building" in low:
            why.append('two lines already say "by building", so say how another way')
        if why:
            out[i] = "; ".join(why)
    return out


def newest_first(items, start="start_date", end="end_date"):
    return sorted(
        items, key=lambda x: (when(x.get(end)), when(x.get(start))), reverse=True
    )
