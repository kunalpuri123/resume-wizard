import hmac, os, base64, signal, threading, time, uuid, re, zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager
from io import BytesIO
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Request, UploadFile, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from docx import Document
from pypdf import PdfReader
import httpx
from . import agents, flow, log, store, render, llm, profiles
from .models import (
    Approval,
    Edit,
    JobText,
    Project,
    Repos,
    Retry,
    Selection,
    Start,
    Switch,
)


@asynccontextmanager
async def running(app):
    """Get the slow things out of the way before the first click, and leave nothing unsaved."""
    if threading.current_thread() is threading.main_thread() and os.name != "nt":
        # Closing the terminal window ends the app the way Control-C does, with everything saved.
        signal.signal(signal.SIGHUP, signal.getsignal(signal.SIGTERM))
    for work in (render.warm_up, store.refresh):
        threading.Thread(target=work, daemon=True).start()
    yield
    if not store.flush():
        log.warn("", "some changes could not be saved before closing")


app = FastAPI(
    version="2.0.0", docs_url=None, redoc_url=None, openapi_url=None, lifespan=running
)
password = os.getenv("APP_PASSWORD")
newest = lambda: max(f.stat().st_mtime for f in (store.ROOT / "backend").glob("*.py"))
running_code = newest()
log.note(
    "",
    f"started. Storage: {'Supabase' if store.remote else 'local SQLite'}. PDF maker: {'LibreOffice' if render.office() else 'built-in'}. Models: {', '.join(map(llm.nice, llm.in_use())) or 'none, using simple rules'}",
)


@app.middleware("http")
async def security(request: Request, call_next):
    if password:
        token = "Basic " + base64.b64encode(("wizard:" + password).encode()).decode()
        if not hmac.compare_digest(
            request.headers.get("authorization", "").encode(), token.encode()
        ):
            return Response(
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Resume Wizard"'},
            )
    elif request.url.hostname not in ["localhost", "127.0.0.1", "::1", "testserver"]:
        return Response("Configure APP_PASSWORD for non-local use.", 403)
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return Response(status_code=403)
        if int(request.headers.get("content-length") or "0") > 5_100_000:
            return Response(status_code=413)
    began, request.state.why = time.monotonic(), ""
    response = await call_next(request)
    path, code = request.url.path, response.status_code
    if path.startswith("/api/") and (
        code >= 400 or request.method not in ("GET", "HEAD")
    ):
        id = m[1] if (m := re.search(r"/sessions/([\w-]{36})", path)) else ""
        log.note(
            id,
            f"{request.method} {path.replace(id, '…') if id else path} {code} in {time.monotonic() - began:.1f} s {request.state.why}".strip(),
        )
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
        }
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/_next/static/"):
        # These files get a new name whenever they change.
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        # Browsers must check for a newer page, or an update stays hidden behind their copy.
        response.headers["Cache-Control"] = "no-cache"
    return response


def explain(request, why, status, headers=None):
    request.state.why = log.safe(why)
    return JSONResponse({"detail": why}, status, headers)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    issue = exc.errors()[0]
    where = " / ".join(map(str, issue["loc"][1:]))
    return explain(request, f"{where} — {issue['msg']}", 422)


@app.exception_handler(HTTPException)
async def refused(request, exc):
    return explain(request, exc.detail, exc.status_code, exc.headers)


@app.exception_handler(Exception)
async def broken(request, exc):
    log.crash("", f"{request.method} {request.url.path} failed", exc)
    return JSONResponse(
        {"detail": "Something went wrong. Your work is saved. Try again."}, 500
    )


def read_file(name, raw):
    try:
        if name.endswith(".pdf") and raw.startswith(b"%PDF"):
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted or len(reader.pages) > 30:
                raise ValueError
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif name.endswith(".docx"):
            with zipfile.ZipFile(BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > 20_000_000 or any(
                    "vbaproject" in i.filename.lower() for i in z.infolist()
                ):
                    raise ValueError
                if any(
                    b"<!DOCTYPE" in z.read(n)
                    for n in z.namelist()
                    if n.endswith(".xml")
                ):
                    raise ValueError
            doc = Document(BytesIO(raw))
            text = "\n".join(
                [p.text for p in doc.paragraphs]
                + [
                    cell.text
                    for t in doc.tables
                    for row in t.rows
                    for cell in row.cells
                ]
            )
        elif name.endswith(".txt") and b"\x00" not in raw:
            text = raw.decode("utf-8-sig")
        else:
            raise ValueError
    except Exception:
        raise HTTPException(
            422, "Use a readable TXT, DOCX or unencrypted text PDF up to 30 pages."
        ) from None
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", text).strip()
    if not 10 <= len(text) <= 30000:
        raise HTTPException(
            422, "Provide 10–30,000 readable characters. Scans need OCR first."
        )
    return {"text": text}


@app.post("/api/parse")
async def parse(file: UploadFile):
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "Maximum file size is 5 MB.")
    return await run_in_threadpool(read_file, (file.filename or "").lower(), raw)


@app.get("/api/home")
def home(request: Request, fresh: bool = False):
    pid = profiles.current(request)
    found = store.home(pid, fresh)
    active = found["active"]
    shared = [Project.row(p).model_dump() for p in found["projects"]]
    mine = [profiles.as_mine(active, p) for p in shared if active]
    return dict(
        sample_ids=agents.sample_ids,
        sessions=found["sessions"] if active else [],
        templates=[active] if active else [],
        profiles=[p | {"sample": p["id"] == profiles.DEMO} for p in found["profiles"]],
        active_id=pid if active else None,
        projects=shared,
        # Where each work project goes on this person's resume.
        places={
            p["id"]: {k: p[k] for k in (*profiles.ROLE, "guessed")}
            for p in mine
            if p["project_type"] == "professional"
        },
        models=[dict(name=m, rates=llm.rates(m)) for m in llm.in_use()],
        storage="Supabase" if store.remote else "Local SQLite",
        engine="LibreOffice" if render.office() else "Built-in",
        # The page is read from disk but this code isn't, so after an update both must match.
        stale=newest() > running_code,
    )


@app.get("/api/log")
def show_log(request: Request, id: str = ""):
    """The latest log lines, for everything or for one resume. They hold no private details."""
    profiles.current(request)
    return {"lines": log.tail(300, id), "file": "logs/app.log" if log.path else ""}


# ---- Shared projects


def mine_to_change(pid, id):
    """Everyone can read and use every project. Only the person who added one can change it, and
    unclaimed ones can be changed by anyone."""
    found = store.rows("projects", id=str(id))
    if found and found[0].get("owner_id") not in (None, pid):
        raise HTTPException(
            403, "Only the person who added this project can change it."
        )
    return found[0] if found else None


@app.post("/api/projects")
def save_project(request: Request, p: Project):
    pid = profiles.person(request)
    old = mine_to_change(pid, p.id)
    row = p.model_dump() | dict(
        owner_id=(old or {}).get("owner_id") or pid,
        created_at=(old or {}).get("created_at") or store.now(),
    )
    store.put("projects", row)
    if p.project_type == "professional":
        profiles.place(pid, row)
    return row


app.post("/api/templates")(profiles.save)
app.post("/api/profiles/open")(profiles.login)
app.post("/api/profiles/close")(profiles.logout)
app.post("/api/roles")(profiles.set_role)


@app.delete("/api/library/{kind}/{id}")
def delete(request: Request, kind: str, id: uuid.UUID):
    if kind == "projects":
        mine_to_change(profiles.person(request), id)
        store.remove("projects", str(id))
    elif kind == "resume_template":
        profiles.check(request, str(id))
        for s in store.home(str(id))["sessions"]:
            store.forget_resume(s["id"])
        store.remove("resume_template", str(id))
        profiles.revoke(str(id))
    else:
        raise HTTPException(404)
    return {"ok": True}


def github(path, **kw):
    headers = {"Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    try:
        r = httpx.get(
            "https://api.github.com/" + path, headers=headers, timeout=20, **kw
        )
    except httpx.HTTPError:
        raise HTTPException(502, "GitHub could not be reached. Try again.") from None
    if r.status_code in (403, 429):
        raise HTTPException(
            502,
            "GitHub's hourly limit is used up. Try again later or set GITHUB_TOKEN.",
        )
    if r.status_code == 404:
        raise HTTPException(404, "Not found on GitHub.")
    if r.status_code != 200:
        raise HTTPException(502, "GitHub could not be reached. Try again.")
    return r


@app.get("/api/repos/{name}")
def repos(request: Request, name: str):
    """Public repositories to choose from. Nothing is imported yet."""
    profiles.person(request)
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", name):
        raise HTTPException(422, "Enter your GitHub username.")
    found = github(f"users/{name}/repos", params={"sort": "updated", "per_page": 100})
    known = {p["repo_url"] for p in agents.project_pool()}
    return [
        dict(
            name=r["full_name"],
            title=r["name"],
            about=r["description"] or "",
            language=r["language"] or "",
            added=r["html_url"] in known,
        )
        for r in found.json()
        if not r["fork"]
    ]


@app.post("/api/repos")
def import_repos(request: Request, body: Repos):
    """Read each README so the project says enough to be matched and written about."""
    pid = profiles.person(request)
    known = {p["repo_url"] for p in agents.project_pool()}

    def one(name):
        repo = github("repos/" + name).json()
        if repo["html_url"] in known:
            return None
        languages = [
            k
            for k, _ in sorted(
                github(f"repos/{name}/languages").json().items(), key=lambda x: -x[1]
            )
        ][:6]
        try:
            readme = github(f"repos/{name}/readme").json()
            text = base64.b64decode(readme.get("content", "")).decode(
                "utf-8", "replace"
            )
        except HTTPException:
            text = ""
        said = agents.describe_repo(repo, text, languages)
        if not said["description"]:
            return repo["name"]
        store.put(
            "projects",
            Project(
                project_name=repo["name"],
                project_type="personal",
                repo_url=repo["html_url"],
                owner_id=pid,
                created_at=store.now(),
                **said,
            ).model_dump(),
        )
        return True

    with ThreadPoolExecutor(3) as run:
        results = list(run.map(one, body.names))
    return dict(
        added=results.count(True), empty=[r for r in results if isinstance(r, str)]
    )


# ---- Resumes


def owned(request, id):
    s = flow.load(str(id))
    profiles.check(request, s["profile_id"])
    return s


@contextmanager
def mine(request, id):
    """A resume that is mine and not being worked on. Held until the change is made."""
    with flow.hold(str(id)):
        s = owned(request, id)
        flow.idle(str(id))
        yield s


@app.post("/api/sessions")
def start(request: Request, p: Start):
    profiles.check(request, p.profile_id)
    return flow.view(flow.begin(p))


@app.get("/api/sessions/{id}")
def fetch(request: Request, id: uuid.UUID):
    return flow.view(owned(request, id))


@app.get("/api/sessions/{id}/progress")
def watch(request: Request, id: uuid.UUID):
    """A light answer for the page to poll while the agents work."""
    if str(id) not in flow.running:
        return {"running": False}
    owned(request, id)
    return {"running": True, "progress": flow.progress({"id": str(id)})}


@app.delete("/api/sessions/{id}")
def forget(request: Request, id: uuid.UUID):
    with mine(request, id):
        store.forget_resume(str(id))
    return {"ok": True}


@app.post("/api/sessions/{id}/job")
def reread(request: Request, id: uuid.UUID, p: JobText):
    with mine(request, id) as s:
        return flow.view(flow.reread(s, p))


@app.post("/api/sessions/{id}/skills")
def approve(request: Request, id: uuid.UUID, a: Approval):
    with mine(request, id) as s:
        return flow.view(flow.approve(s, a))


@app.post("/api/sessions/{id}/projects")
def shortlist(request: Request, id: uuid.UUID, c: Selection):
    with mine(request, id) as s:
        return flow.view(flow.choose(s, c))


@app.post("/api/sessions/{id}/retry")
def retry(request: Request, id: uuid.UUID, body: Retry):
    with mine(request, id) as s:
        return flow.view(flow.resume(s, body.light))


@app.post("/api/sessions/{id}/mode")
def switch(request: Request, id: uuid.UUID, body: Switch):
    """Who decides from here. Works while the agents are busy, too."""
    with flow.hold(str(id)):
        owned(request, id)
        return flow.view(flow.switch(str(id), body.mode))


@app.get("/api/sessions/{id}/page")
def final_page(request: Request, id: uuid.UUID, rev: int):
    """The page from the real files, once a quick one has been shown."""
    owned(request, id)
    return flow.confirm(str(id), rev)


@app.post("/api/sessions/{id}/restore/{version}")
def restore(request: Request, id: uuid.UUID, version: str):
    with mine(request, id) as s:
        return flow.view(flow.restore(s, version))


@app.post("/api/sessions/{id}/edit")
def edit(request: Request, id: uuid.UUID, e: Edit):
    if e.action == "ask":
        # The copilot changes nothing, so editing can go on while it thinks.
        s = owned(request, id)
        flow.idle(str(id))
        return dict(flow.edit(s, e), usage=store.usage(str(id)))
    with mine(request, id) as s:
        result = flow.edit(s, e)
    if e.action in ("pdf", "docx"):
        mime = (
            "application/pdf"
            if e.action == "pdf"
            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        return Response(
            result,
            media_type=mime,
            headers={
                "Content-Disposition": f'attachment; filename="Resume.{e.action}"'
            },
        )
    return flow.view(result)


web = store.ROOT / "frontend/out"
if web.exists():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
