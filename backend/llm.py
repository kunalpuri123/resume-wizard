"""The only door to the AI models. It picks the model for each job, waits and retries when one is
busy, checks the shape of every answer, and records usage and every problem in the log.
When no strong model answers it stops and says so. It never slips in a weaker one unasked."""

import json, os, random, threading, time
from typing import NamedTuple
import httpx
from fastapi import HTTPException
from . import log, prompts
from .store import meter

client = httpx.Client(http2=True)
chat = os.getenv("CHAT_URL")
GEMINI = os.getenv("GEMINI_API_KEY")
ROUTER = os.getenv("OPENROUTER_API_KEY")
key = os.getenv("CHAT_KEY") if chat else ROUTER or GEMINI

# USD per million tokens: input, cached input, output. Google's prices from January 2027.
PRICES = {
    "gemini-4-carbon": (4, 0.2, 20),
    "gemini-4-neon": (3, 0.15, 15),
    "gemini-helium": (1.5, 0.075, 7.5),
    "gemini-4-hydrogen": (1.5, 0.075, 7.5),
    "gemini-3.8-flash": (1.5, 0.15, 7.5),
    "gemini-3.6-flash": (1.5, 0.15, 7.5),
    "gemini-3-flash-preview": (0.5, 0.05, 3),
    "gemini-3.5-flash-lite": (0.3, 0.03, 2.5),
    "gemini-3.1-flash-lite": (0.25, 0.025, 1.5),
}
own = tuple(os.getenv(k) for k in ("INPUT_RATE", "CACHED_RATE", "OUTPUT_RATE"))
LAST = os.getenv("MODEL") or "gemini-3.1-flash-lite"
# Models named "company/model" go through OpenRouter, the others straight to Google.
GOOGLE = "gemini-helium gemini-4-hydrogen gemini-3.8-flash gemini-3.6-flash gemini-3-flash-preview gemini-3.5-flash-lite".split()
if ROUTER:
    READER, WRITER, REVIEWER, STYLE = (
        "anthropic/claude-sonnet-5.6",
        "anthropic/claude-opus-5.6",
        "openai/gpt-6.3-astra",
        "anthropic/claude-sonnet-5.6",
    )
    LIGHTER = GOOGLE if GEMINI else []
else:
    READER, WRITER, REVIEWER, STYLE = (
        "gemini-4-hydrogen",
        "gemini-helium",
        "gemini-4-hydrogen",
        "gemini-3.5-flash-lite",
    )
    LIGHTER = GOOGLE[2:]
READER = os.getenv("READER_MODEL") or READER
WRITER = os.getenv("WRITER_MODEL") or WRITER
REVIEWER = os.getenv("REVIEWER_MODEL") or REVIEWER
STYLE = os.getenv("STYLE_MODEL") or STYLE
# The reviewer runs on a different model from the writer, so they don't share blind spots.
JOBS = {
    "read": (READER, "low"),
    "match": (READER, "low"),
    "select": (READER, "medium"),
    "plan": (WRITER, "low"),
    "write": (WRITER, "medium"),
    "check": (REVIEWER, "medium"),
    "second check": (WRITER, "medium"),
    "style": (STYLE, "low"),
}
# Good enough to write or check a resume. They stand in for each other.
TRUSTED = list(dict.fromkeys([WRITER, REVIEWER, READER]))
# Used only when the person chooses to go on without a trusted model.
if os.getenv("BACKUP_MODELS"):
    LIGHTER = [m.strip() for m in os.getenv("BACKUP_MODELS").split(",") if m.strip()]
if GEMINI:
    LIGHTER = [*LIGHTER, LAST]
# Seconds of silence before giving up on a model. Answers are streamed, so long ones can take longer.
PATIENCE = {"low": 40, "medium": 60, "high": 90}
# Room for the answer and the thinking before it. Providers reserve money for all of it up front.
ROOM = {"low": 8000, "medium": 16000, "high": 24000}
waiting = {}
used = {}
light = set()  # Resumes whose owner chose to go on with lighter models.
_resting = {}  # model: (until when, why)
_silences = {}
_lock = threading.Lock()


def in_use():
    names = [LAST] if chat else [READER, WRITER, REVIEWER]
    return list(dict.fromkeys(names)) if key else []


def rates(model):
    if model in PRICES:
        return PRICES[model]
    return tuple(map(float, own)) if all(own) else None


def _usable(names):
    return [m for m in dict.fromkeys(names) if (ROUTER if "/" in m else GEMINI)]


def _chain(job, tid):
    if chat:
        return [LAST]
    # A line is best checked by someone who didn't write it, so the writer stands in last there.
    names = [JOBS[job][0], *(reversed(TRUSTED) if job == "check" else TRUSTED)]
    # Judging style and describing a repository don't need a strong model.
    if not tid or tid in light or job == "style":
        names += LIGHTER
    return _usable(names)


def nice(model):
    """'anthropic/claude-opus-5.6' as 'Claude Opus 5.6'."""
    words = model.split("/")[-1].split("-")
    return " ".join("GPT" if w == "gpt" else w[:1].upper() + w[1:] for w in words)


def _rest(model, seconds, why):
    with _lock:
        until = max(_resting.get(model, (0, ""))[0], time.monotonic() + seconds)
        _resting[model] = (until, why)


def _shape(schema):
    """Gemini limits schema complexity, so size limits are enforced here instead."""
    if isinstance(schema, list):
        return [_shape(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    skip = "maxItems minItems minimum maximum minLength maxLength title default additionalProperties".split()
    return {
        k: {n: _shape(x) for n, x in v.items()}
        if k in ("properties", "$defs")
        else _shape(v)
        for k, v in schema.items()
        if k not in skip
    }


def _strict(schema, parts=None):
    """The same shape with nothing optional and no references, which every provider accepts."""
    if parts is None:
        parts = schema.get("$defs", {})
    if isinstance(schema, list):
        return [_strict(x, parts) for x in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        return _strict(parts[schema["$ref"].split("/")[-1]], parts)
    out = {
        k: {n: _strict(x, parts) for n, x in v.items()}
        if k == "properties"
        else _strict(v, parts)
        for k, v in schema.items()
        if k != "$defs"
    }
    if "properties" in out:
        out |= {"required": list(out["properties"]), "additionalProperties": False}
    return out


def _request(model, level, role, prompt, spec, room=1):
    if "/" in model and not chat:
        return (
            "https://openrouter.ai/api/v1/chat/completions",
            {"Authorization": "Bearer " + ROUTER},
            {
                "model": model,
                "stream": True,
                "max_tokens": ROOM[level] * room,
                "reasoning": {"effort": level},
                "messages": [
                    {"role": "system", "content": f"{role} {prompts.SYSTEM}"},
                    {"role": "user", "content": prompt},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "answer",
                        "strict": True,
                        "schema": _strict(spec),
                    },
                },
                # Only providers that follow the schema and don't keep data for training.
                "provider": {"require_parameters": True, "data_collection": "deny"},
            },
        )
    if chat:
        return (
            chat,
            {"Authorization": "Bearer " + key},
            {
                "model": model,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": f"{role} {prompts.SYSTEM}\nSCHEMA\n{json.dumps(spec)}",
                    },
                    {"role": "user", "content": prompt},
                ],
            },
        )
    return (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse",
        {"x-goog-api-key": GEMINI or key},
        {
            "systemInstruction": {"parts": [{"text": f"{role} {prompts.SYSTEM}"}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": spec,
                "thinkingConfig": {"thinkingLevel": level},
            },
        },
    )


def _call(url, headers, body, patience):
    """Send one request and return its status and answer."""
    limit = httpx.Timeout(patience, connect=10)
    if chat:
        r = client.post(url, headers=headers, json=body, timeout=limit)
        return r.status_code, r.json()
    text, usage, cut, stop = "", {}, False, time.monotonic() + 240
    with client.stream("POST", url, headers=headers, json=body, timeout=limit) as r:
        if r.status_code != 200:
            r.read()
            answer = r.json()
            return r.status_code, answer | {"wait": r.headers.get("retry-after")}
        heard = time.monotonic()
        for line in r.iter_lines():
            now = time.monotonic()
            # OpenRouter sends ": PROCESSING" lines while it waits, so silence is timed here too.
            if now > stop or now - heard > 2 * patience:
                raise httpx.ReadTimeout("The answer never ended")
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            heard, part = now, json.loads(line[5:])
            if "error" in part:
                return int(part["error"].get("code") or 502), part
            usage = part.get("usageMetadata") or part.get("usage") or usage
            for c in part.get("candidates", [])[:1]:
                text += "".join(
                    p.get("text", "")
                    for p in c.get("content", {}).get("parts", [])
                    if not p.get("thought")
                )
            for c in part.get("choices", [])[:1]:
                text += (c.get("delta") or {}).get("content") or ""
                cut = cut or c.get("finish_reason") == "length"
    return 200, {"text": text, "usage": usage, "cut": cut}


class Unavailable(HTTPException):
    """No model we trust is answering. 'lighter' says whether going on without one is possible."""

    def __init__(self, reasons, lighter):
        by_reason = {}
        for model, why in reasons.items():
            by_reason.setdefault(why, []).append(nice(model))
        why = "; ".join(f"{w} ({', '.join(names)})" for w, names in by_reason.items())
        super().__init__(
            503,
            f"The AI models that write your resume aren't available: {why}. Your work is saved.",
        )
        self.lighter = lighter


class Refusal(NamedTuple):
    why: str
    wait: float | None  # Seconds before asking the same model again. None means don't.
    rest: float  # Seconds to leave the model alone.
    everyone: bool = False  # It goes for every model behind the same key.
    said: str = ""  # The provider's own words, for the log.


def _refusal(model, status, answer):
    known = lambda x: x if isinstance(x, dict) else {}
    error = known(known(answer).get("error"))
    about, details = known(error.get("metadata")), error.get("details")
    details = [d for d in details if known(d)] if isinstance(details, list) else []
    delay = next((d["retryDelay"] for d in details if "retryDelay" in d), "")
    try:
        asked = float(known(answer).get("wait") or str(delay).rstrip("s"))
    except ValueError:
        asked = None
    daily = any(
        "PerDay" in (v.get("quotaId") or "")
        for d in details
        for v in d.get("violations", [])
    )
    shared = "/" in model
    if daily:
        return Refusal("today's free requests are used up", None, asked or 3600)
    if status == 402 and asked is not None:
        # The key's money is briefly tied up in other requests.
        why = "the budget is on hold for a moment"
        return Refusal(why, min(asked, 20) + 1, 30, shared)
    if status == 402 or (status == 403 and about.get("limit_source")):
        return Refusal("the budget for this key is used up", None, 600, shared)
    if status == 401:
        return Refusal("the key was not accepted", None, 600, shared)
    if status == 403:
        return Refusal("this key may not use it", None, 3600)
    if status in (400, 404, 422):
        return Refusal("the request was not accepted", None, 600)
    if status in (408, 429):
        wait = 4 if asked is None else asked
        return Refusal("too many requests at once", wait if wait <= 20 else None, wait)
    return Refusal("the service is having trouble", 3, 30)


def _attempt(model, level, *question):
    """One request. Returns the answer, or why there is none."""
    request = _request(model, level, *question)
    try:
        status, answer = _call(*request, PATIENCE[level])
        if status == 200:
            return answer, None
        said = answer.get("error", answer) if isinstance(answer, dict) else answer
        no = _refusal(model, status, answer)
        return None, no._replace(said=f"HTTP {status}: {log.safe(said)}")
    except httpx.TimeoutException as e:
        # The longer a model stays silent, the longer it is left alone.
        count = _silences[model] = min(_silences.get(model, 0) + 1, 5)
        why = "no answer in time"
        return None, Refusal(why, None, 30 * 2**count, said=type(e).__name__)
    except (httpx.HTTPError, ValueError, AttributeError, TypeError) as e:
        broken = isinstance(e, httpx.HTTPError)
        why = "the connection failed" if broken else "an answer that can't be read"
        return None, Refusal(why, 3, 0, said=f"{type(e).__name__}: {log.safe(e)}")


def _send(tid, job, *question):
    """Ask the models in turn. Two rounds, because most outages last seconds."""
    level, names = JOBS[job][1], _chain(job, tid)
    if not names:
        raise HTTPException(502, "No AI key fits the models in the server settings.")
    reasons, out, stop = {}, set(), time.monotonic() + 420
    for turn in range(2):
        for model in names:
            until, why = _resting.get(model, (0, ""))
            if model in out or (turn == 0 and until > time.monotonic()):
                reasons.setdefault(model, why)
                continue
            for again in (True, False):
                if time.monotonic() > stop:
                    break
                began = time.monotonic()
                answer, no = _attempt(model, level, *question)
                seconds = time.monotonic() - began
                if answer:
                    for memory in (waiting, _resting, _silences):
                        memory.pop(tid if memory is waiting else model, None)
                    used.setdefault(tid, {})[job] = model
                    return answer, model, seconds
                retry = again and no.wait is not None
                then = f"trying again in {no.wait:.0f} s" if retry else "moving on"
                log.warn(
                    tid,
                    f"{job}: no answer from {nice(model)} after {seconds:.0f} s, {no.why}, {then}. {no.said}",
                )
                reasons[model] = no.why
                if retry:
                    waiting[tid] = f"{nice(model)}: {no.why}. Trying again."
                    time.sleep(no.wait + random.random())
                    continue
                for m in [x for x in names if "/" in x] if no.everyone else [model]:
                    _rest(m, no.rest, no.why)
                    reasons[m] = no.why
                    if no.wait is None:
                        out.add(m)
                break
        if turn == 0 and not out.issuperset(names):
            waiting[tid] = "The AI models aren't answering. Trying once more."
            time.sleep(6)
    waiting.pop(tid, None)
    log.warn(tid, f"{job}: stopped, no model answered")
    raise Unavailable(reasons, not chat and bool(set(_usable(LIGHTER)) - set(names)))


def swaps(tid):
    """Models outside the trusted ones that did part of the work, so people know."""
    return sorted(
        {
            m
            for job, m in used.get(tid, {}).items()
            if not chat and job != "style" and m not in TRUSTED
        }
    )


def _read(body):
    """The answer text and token counts, for either API style."""
    if chat:
        u = body.get("usage") or {}
        counts = (
            u.get("prompt_tokens"),
            (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            u.get("completion_tokens"),
            (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
        )
        return lambda: body["choices"][0]["message"]["content"], counts
    u = body["usage"]
    if "prompt_tokens" in u:
        counts = (
            u["prompt_tokens"],
            (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
            u.get("completion_tokens"),
            (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
        )
        return lambda: body["text"], counts
    thinking = u.get("thoughtsTokenCount", 0)
    counts = (
        u.get("promptTokenCount"),
        u.get("cachedContentTokenCount", 0),
        u.get("candidatesTokenCount", 0) + thinking if u else None,
        thinking,
    )
    return lambda: body["text"], counts


def ask(tid, stage, job, role, instruction, data, schema, validate=lambda obj: obj):
    """One question to one agent. 'validate' may raise ValueError with advice for the next attempt."""
    spec = _shape(schema.model_json_schema())
    prompt = instruction + "\nDATA\n" + json.dumps(data, ensure_ascii=False)
    room = 1
    for attempt in range(3):
        body, model, seconds = _send(tid, job, role, prompt, spec, room)
        answer, counts = _read(body)
        paid = (body.get("usage") or {}).get("cost") if "/" in model else None
        meter(tid, stage, model, counts, rates(model), paid)
        money = f", ${paid:.3f}" if paid is not None else ""
        log.note(
            tid,
            f"{stage}: {nice(model)} answered in {seconds:.0f} s, {counts[0] or 0:,} tokens in, {counts[2] or 0:,} out{money}",
        )
        try:
            return validate(schema.model_validate_json(answer(), strict=True))
        except (ValueError, TypeError, KeyError, IndexError) as e:
            hint = (
                str(e)[:300]
                if type(e) is ValueError
                else "Follow the schema and include every required item."
            )
            if body.get("cut"):
                hint, room = "It was cut off. Be brief.", 2
            log.note(tid, f"{stage}: answer {attempt + 1} was sent back. {hint[:160]}")
            prompt += "\nCorrect this problem in your last answer: " + hint
    raise HTTPException(
        422, "The AI could not give a usable answer after three attempts. Try again."
    )
