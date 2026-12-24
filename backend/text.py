"""When do two terms mean the same thing, and is a claim really in the source?
Every step uses these rules, so matching, checking and the keyword count always agree."""

import re
from functools import lru_cache

# Each row lists ways of writing one thing.
SAME = """
llm | large language model
rag | retrieval augmented generation
genai | generative ai | gen ai
ai | artificial intelligence
ml | machine learning
nlp | natural language processing
mcp | model context protocol
a2a | agent2agent | agent to agent
hitl | human in the loop
rbac | role based access control | role based permission
kubernetes | k8s
postgresql | postgres
mongodb | mongo
javascript | js
typescript | ts
node | node js | nodejs
react | react js | reactjs
nextjs | next js
vue | vue js | vuejs
express | express js | expressjs
go | golang
aws | amazon web services
gcp | google cloud platform | google cloud
scikit learn | sklearn
rest | restful
ci cd | cicd
power bi | powerbi
unit testing | unit test
automated testing | automated test | test automation
load testing | load test
"""
# Tool names that are also everyday words count only when written like the tool.
EVERYDAY = set(
    "go c r rest rust swift spark express next flow dash chef access make".split()
)


def _singular(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and re.search(r"(?:ch|sh|x)es$", word):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _words(text):
    return [_singular(w) for w in re.findall(r"[^\W_]+[+#]*", text.casefold())]


_FORMS = {}
for _row in SAME.strip().splitlines():
    _names = [tuple(_words(x)) for x in _row.split("|")]
    _FORMS.update({n: _names[0] for n in _names})
_LONGEST = max(map(len, _FORMS))


@lru_cache(maxsize=20000)
def tokens(text):
    """Words in one standard form: 'LLMs' and 'large language models' come out equal."""
    words, out, i = _words(text), [], 0
    while i < len(words):
        for n in range(min(_LONGEST, len(words) - i), 0, -1):
            found = _FORMS.get(tuple(words[i : i + n]))
            if found:
                out += found
                i += n
                break
        else:
            out.append(words[i])
            i += 1
    return tuple(out)


def includes(text, term):
    want = tokens(term)
    if not want:
        return False
    if len(want) == 1 and want[0] in EVERYDAY:
        names = "Go|Golang|golang" if want[0] == "go" else re.escape(term.strip())
        return bool(re.search(rf"(?<![\w.+#-])(?:{names})(?![\w+#])", text))
    have = tokens(text)
    n = len(want)
    return any(have[i : i + n] == want for i in range(len(have) - n + 1))


def same(a, b):
    return tokens(a) == tokens(b)


def unique(terms):
    """Drop blanks and repeats, keeping the first spelling."""
    seen, out = set(), []
    for t in terms:
        key = tuple(tokens(t)) or t.strip()
        if key and key not in seen:
            seen.add(key)
            out.append(t.strip())
    return out


def digits(text):
    """Numbers written in digits, so that 40,000 equals 40K. Skips digits inside names such as S3."""
    out = set()
    for figure, unit in re.findall(
        r"(?<![A-Za-z\d.])(\d[\d,]*(?:\.\d+)?)\s?([kKmM](?![A-Za-z]))?", text
    ):
        value = float(figure.replace(",", "")) * {"k": 1e3, "m": 1e6}.get(
            unit.lower(), 1
        )
        out.add(f"{value:g}" if value < 1e6 else f"{value:.0f}")
    return out


SPELLED = "two three four five six seven eight nine ten eleven twelve".split()


def numbers(text):
    """Numbers in digits or words, so that "three teams" equals "3 teams". "One" rarely counts."""
    words = set(re.findall(r"[a-z]+", text.casefold()))
    return digits(text) | {str(i) for i, w in enumerate(SPELLED, 2) if w in words}


def _plain(text):
    return " ".join(re.findall(r"[^\W_]+|[%+#]", text.casefold()))


def quoted(quote, source):
    """True when every part of the quote appears word for word in the source."""
    whole = f" {_plain(source)} "
    parts = [p for p in map(_plain, re.split(r"\.{3}|…", quote)) if p]
    return bool(parts) and all(f" {p} " in whole for p in parts)


def named(text, term):
    """Is this tool written as a name in the text? 'planning' is not the tool 'Planning'."""
    pattern = rf"(?<![\w.+#-]){re.escape(term)}(?![\w+#])"
    for m in re.finditer(pattern, text):
        first = m.start() == 0 or re.search(r"[.!?]\s*$", text[: m.start()])
        if not first or re.search(r"[A-Z].*[A-Z\d]|\d", term):
            return True
    return False


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def when(text):
    """A sortable date from 'Mar 2026', '03/2026', '2026-03', '2026' or 'Present'."""
    t = (text or "").casefold()
    if re.search(r"present|current|now|today|ongoing", t):
        return (9999, 12)
    year = re.search(r"(?:19|20)\d\d", t)
    if not year:
        return (0, 0)
    month = next((i for i, m in enumerate(MONTHS, 1) if m in t), 0)
    if not month:
        digits = re.search(r"\b(0?[1-9]|1[0-2])\b", t.replace(year.group(), " "))
        month = int(digits.group()) if digits else 0
    return (int(year.group()), month)
