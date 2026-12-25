"""Shared by every test file: a throwaway database, no AI key and no LibreOffice unless asked for."""

import logging, os, tempfile, time, uuid

if "WIZARD_TEST_DIR" not in os.environ:
    folder = tempfile.TemporaryDirectory()
    os.environ.update(
        WIZARD_TEST_DIR=folder.name,
        DATA_DIR=folder.name,
        WIZARD_ENV="/dev/null",
        WIZARD_DATABASE_ENV="",
        SUPABASE_MODE="",
        SUPABASE_URL="",
        SUPABASE_SERVICE_ROLE_KEY="",
        SUPABASE_SECRET_KEY="",
        SUPABASE_PUBLISHABLE_KEY="",
        SUPABASE_JWKS_URL="",
        SOFFICE="off",
        **dict.fromkeys(
            "GEMINI_API_KEY OPENROUTER_API_KEY CHAT_URL CHAT_KEY SUPABASE_DB_HOST SUPABASE_DB_USER SUPABASE_DB_PASSWORD APP_PASSWORD GITHUB_TOKEN".split(),
            "",
        ),
    )
from fastapi.testclient import TestClient
from backend import agents, log, store
from backend.main import app

assert not store.remote, "Tests must never touch a real database"
# Problems are staged here, so they stay in the log file and off the screen.
for handler in [h for h in log.log.handlers if type(h) is logging.StreamHandler]:
    log.log.removeHandler(handler)
JD = "Backend Engineer\nRequired skills: Python, FastAPI, Docker, Redis. Preferred: Kubernetes, Kafka."
DEMO = agents.seed["template"]["id"]
WORK = dict(
    project_name="Order search",
    description="Built a search service for orders with Python and FastAPI.",
    impact="Cut median search time from 900 ms to 200 ms.",
    tech_stack=["Python", "FastAPI", "Redis"],
    project_type="professional",
    company_name="Acme",
    role_title="Backend Engineer",
    start_date="Jan 2024",
    end_date="Mar 2025",
)


def client():
    return TestClient(app)


def call(c, path, body=None, status=200, method=None):
    r = c.request(
        method or ("POST" if body is not None else "GET"), "/api/" + path, json=body
    )
    assert r.status_code == status, f"{path}: {r.status_code} {r.text[:300]}"
    return r.json() if "json" in r.headers.get("content-type", "") else r


def done(c, s):
    """Wait for the agents to finish."""
    for _ in range(600):
        if not s["running"]:
            return s
        time.sleep(0.05)
        s = call(c, "sessions/" + s["id"])
    raise AssertionError("still running")


def start(c, profile=DEMO, jd="", mode="guided"):
    # The app remembers how it read an ad, so each test gets its own.
    jd = jd or f"{JD}\nRef {uuid.uuid4().hex[:8]}"
    s = done(
        c, call(c, "sessions", dict(profile_id=profile, raw_jd_text=jd, mode=mode))
    )
    return "sessions/" + s["id"], s


def skills(s, confirm=(), **changes):
    return (
        dict(
            job_title=s["job"]["title"],
            needs=[
                {k: n[k] for k in ("id", "phrase", "weight", "on")} for n in s["needs"]
            ],
            confirmed=[n["id"] for n in s["needs"] if n["phrase"] in confirm],
            answers=[],
        )
        | changes
    )


def choice(action, items, **changes):
    return (
        dict(action=action, keep=[p["id"] for p in items], excluded=[], steering="")
        | changes
    )


def draft(c, profile=DEMO, confirm=()):
    root, s = start(c, profile)
    s = done(c, call(c, root + "/skills", skills(s, confirm)))
    return root, done(c, call(c, root + "/projects", choice("draft", s["picks"])))


def member(name, password=None, **changes):
    """A signed-in person with their own profile."""
    c = client()
    t = {k: v for k, v in agents.seed["template"].items() if k != "id"}
    t |= dict(profile_name=name, password=password) | changes
    t["personal_info"] = t["personal_info"] | dict(
        full_name=name, email=name.split()[0].lower() + "@example.org"
    )
    login = call(c, "templates", t)
    c.headers["x-wizard-session"] = login["token"]
    return c, login["id"]
