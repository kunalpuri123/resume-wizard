"""People: who is signed in, what is theirs, and which of their jobs a project goes under.
Profile selection is per tab. The Project Hub and profile labels are shared by everyone."""

import hashlib
import hmac
import secrets
import time
from collections import deque
from threading import RLock
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, SecretStr
from . import store
from .models import Job, Role, Template
from .text import when

DEMO = "ac4fdd15-55af-48af-a74e-1bfced092564"
sessions = {}
failures = {}
lock = RLock()


class Login(BaseModel):
    profile_id: str
    password: SecretStr = SecretStr("")


class ProfileWrite(Template):
    password: SecretStr | None = None


def public(row):
    return {k: v for k, v in row.items() if k != "password_hash"}


def digest(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), 600000
    ).hex()


def current(request: Request):
    token = request.headers.get("x-wizard-session", "")
    if not token:
        return DEMO
    with lock:
        member, until = sessions.get(token, (None, 0))
        if until <= time.monotonic():
            sessions.pop(token, None)
            raise HTTPException(401, "Please reopen your profile.")
        return member


def person(request):
    """The signed-in profile. Shared projects can only be changed by someone we can name."""
    pid = current(request)
    if pid == DEMO:
        raise HTTPException(
            403, "Open your own profile first. The sample profile can't change this."
        )
    return pid


def check(request, profile_id):
    if current(request) != profile_id:
        raise HTTPException(403, "Switch to the correct profile first.")


def logout(request: Request):
    with lock:
        sessions.pop(request.headers.get("x-wizard-session", ""), None)
    return {"ok": True}


def revoke(pid):
    with lock:
        for token, (member, _) in list(sessions.items()):
            if member == pid:
                sessions.pop(token, None)


def issue(request, row):
    with lock:
        logout(request)
        now = time.monotonic()
        for key, (_, expiry) in list(sessions.items()):
            if expiry <= now:
                sessions.pop(key, None)
        token = secrets.token_urlsafe(32)
        sessions[token] = (row["id"], now + 12 * 3600)
    return dict(id=row["id"], token=token)


def login(request: Request, body: Login):
    rows = store.rows("resume_template", fresh=True, id=body.profile_id)
    if not rows:
        raise HTTPException(404, "Profile no longer available.")
    row = rows[0]
    saved = row.get("password_hash")
    if saved:
        with lock:
            now = time.monotonic()
            attempts = failures.setdefault(
                (body.profile_id, request.client.host if request.client else ""),
                deque(),
            )
            while attempts and attempts[0] < now - 60:
                attempts.popleft()
            if len(attempts) >= 6:
                raise HTTPException(429, "Please wait a minute before trying again.")
            salt, expected = saved.split(":")
            password = body.password.get_secret_value()
            if len(password) > 256 or not hmac.compare_digest(
                digest(password, salt), expected
            ):
                attempts.append(now)
                raise HTTPException(403, "Incorrect profile password.")
            attempts.clear()
    return issue(request, row)


def save(request: Request, p: ProfileWrite):
    with lock:
        profiles = store.rows("resume_template")
        existing = next((r for r in profiles if r["id"] == p.id), None)
        if existing:
            check(request, p.id)
        if any(
            r["profile_name"].casefold() == p.profile_name.casefold()
            and r["id"] != p.id
            for r in profiles
        ):
            raise HTTPException(409, "Choose a unique profile label.")
        row = p.model_dump(exclude={"password"})
        if not existing:
            row["id"] = str(uuid4())
        row["updated_at"] = store.now()
        row["password_hash"] = (existing or {}).get("password_hash")
        if p.password:
            if p.id == DEMO:
                raise HTTPException(422, "Create a personal profile to set a password.")
            password = p.password.get_secret_value()
            if len(password) < 8 or len(password) > 256:
                raise HTTPException(422, "Use 8–256 characters for your password.")
            salt = secrets.token_hex(16)
            row["password_hash"] = salt + ":" + digest(password, salt)
        store.put("resume_template", row)
        if p.password:
            revoke(row["id"])
        return issue(request, row)


def load(pid):
    rows = store.rows("resume_template", id=pid)
    if not rows:
        raise HTTPException(404, "Profile unavailable.")
    return Template.row(public(rows[0])).model_dump()


def set_role(request: Request, body: Role):
    """Choose which of my jobs a work project goes under, and what my part was. Optional: without
    it the project goes under my most recent job."""
    pid = person(request)
    with lock:
        row = store.rows("resume_template", id=pid)[0]
        profile = Template.row(public(row))
        job_id = body.job_id
        if body.job:
            profile.jobs.append(body.job)
            job_id = body.job.id
        elif job_id and job_id not in {j.id for j in profile.jobs}:
            raise HTTPException(422, "Choose one of your own jobs.")
        return note_own(row, profile, [body.project_id], job_id=job_id, part=body.part)


OWN_LINK = ("repo_url", "no_link")


def note_own(row, profile, ids, **own):
    """Save what is this person's own about these projects. A job and a link don't touch each other."""
    notes = {k: v.model_dump() for k, v in profile.employment.items()}
    for id in ids:
        old = notes.pop(id, {})
        # Choosing a job replaces the details that older entries kept in its place.
        kept = {k: v for k, v in old.items() if (k in OWN_LINK) == ("job_id" in own)}
        if any((kept | own).values()):
            notes[id] = kept | own
    saved = Template.model_validate(
        profile.model_dump() | {"employment": notes, "updated_at": store.now()}
    ).model_dump()
    store.put("resume_template", saved | {"password_hash": row.get("password_hash")})
    return saved


def set_link(pid, projects, link="", none=False):
    """Save this person's own link to shared projects. The person who added a project keeps the
    link on the project itself."""
    with lock:
        row = store.rows("resume_template", id=pid)[0]
        for p in projects:
            if p.get("owner_id") == pid and (p.get("repo_url") or "") != link:
                store.put("projects", p | {"repo_url": link or None})
        shared = link if any(p.get("owner_id") != pid for p in projects) else ""
        note_own(
            row,
            Template.row(public(row)),
            [p["id"] for p in projects],
            repo_url=shared,
            no_link=none,
        )


def my_link(profile, project):
    """This person's own link to a project. Never the link of whoever added it."""
    if profile["id"] in (project.get("owner_id"), DEMO):
        return project.get("repo_url")
    own = (profile.get("employment") or {}).get(project["id"]) or {}
    return own.get("repo_url") or None


def place(pid, project):
    """Put a person's own work project under the matching job, adding the job if it's new.
    Stretches of the same role that touch become one job."""
    if not (project.get("company_name") and project.get("role_title")):
        return
    month = lambda text: (lambda d: d[0] * 12 + d[1])(when(text))
    start, end = project.get("start_date") or "", project.get("end_date") or ""
    with lock:
        row = store.rows("resume_template", id=pid)[0]
        profile = Template.row(public(row)).model_dump()
        links, jobs = profile["employment"], profile["jobs"]
        alike = [
            j
            for j in jobs
            if all(
                j[k].strip().casefold() == project[k].strip().casefold()
                for k in ("company_name", "role_title")
            )
        ]
        if start or end:
            alike = [
                j
                for j in alike
                if not (j["start_date"] or j["end_date"])
                or month(start or end) <= month(j["end_date"] or j["start_date"]) + 1
                and month(end or start) >= month(j["start_date"] or j["end_date"]) - 1
            ]
        else:
            alike = sorted(alike, key=lambda j: when(j["end_date"]))[-1:]
        if alike:
            home = alike[0]
            spans = [*alike, dict(start_date=start, end_date=end)]
            starts = [x["start_date"] for x in spans if x["start_date"]]
            ends = [x["end_date"] for x in spans if x["end_date"]]
            home["start_date"] = min(starts, key=when, default="")
            home["end_date"] = max(ends, key=when, default="")
            merged = {j["id"] for j in alike[1:]}
            for link in links.values():
                if link["job_id"] in merged:
                    link["job_id"] = home["id"]
            profile["jobs"] = [j for j in jobs if j["id"] not in merged]
        else:
            home = Job(
                company_name=project["company_name"],
                role_title=project["role_title"],
                start_date=start,
                end_date=end,
            ).model_dump()
            jobs.append(home)
        links[project["id"]] = links.get(project["id"], {}) | dict(job_id=home["id"])
        saved = Template.model_validate(profile).model_dump()
        if saved != Template.row(public(row)).model_dump():
            saved["updated_at"] = store.now()
            store.put(
                "resume_template", saved | {"password_hash": row.get("password_hash")}
            )


ROLE = ("company_name", "role_title", "start_date", "end_date")


def latest_job(profile):
    return max(
        profile.get("jobs") or [],
        key=lambda j: (when(j["end_date"]), when(j["start_date"])),
        default=None,
    )


def as_mine(profile, project):
    """The project as it stands on this person's resume. Everyone can use every project. A work
    project goes under the job they chose for it, their own entry, or their most recent job;
    'guessed' marks the last case, so the app can offer to change it."""
    p = project | {"part": "", "location": "", "guessed": False}
    if project["project_type"] != "professional":
        return p | {"repo_url": my_link(profile, project)}
    link = (profile.get("employment") or {}).get(project["id"]) or {}
    p["part"] = link.get("part", "")
    jobs = {j["id"]: j for j in profile.get("jobs") or []}
    older = {k: link[k] for k in ROLE if link.get(k)}
    if link.get("job_id") in jobs:
        return p | {k: jobs[link["job_id"]][k] for k in (*ROLE, "location")}
    if older:
        return p | older
    if profile["id"] in (project.get("owner_id"), DEMO):
        return p
    # Never someone else's employer: without a job of their own it is listed under Projects.
    job = latest_job(profile) or dict.fromkeys((*ROLE, "location"), "")
    return p | {k: job[k] for k in (*ROLE, "location")} | {"guessed": True}
