"""Where everything is saved. Supabase when its login is set, otherwise a local SQLite file.
The database is far away (a trip takes about 0.15 s), so reading happens from a copy in memory and
resumes are saved right behind the click."""

import atexit, copy, json, os, sqlite3, threading, time, weakref
from collections import OrderedDict
from datetime import datetime, timezone
from functools import lru_cache
from uuid import uuid4
from pathlib import Path
from dotenv import load_dotenv
from . import log

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(os.getenv("WIZARD_ENV", ROOT / ".env"))
DATA = Path(os.getenv("DATA_DIR", ROOT / ".data")).resolve()
now = lambda: datetime.now(timezone.utc).isoformat()
login = {
    k: os.getenv(v)
    for k, v in dict(
        host="SUPABASE_DB_HOST",
        user="SUPABASE_DB_USER",
        password="SUPABASE_DB_PASSWORD",
    ).items()
}
if any(login.values()) and not all(login.values()):
    raise RuntimeError(
        "Set SUPABASE_DB_HOST, SUPABASE_DB_USER and SUPABASE_DB_PASSWORD together, or leave all three blank."
    )
remote = all(login.values())
lock = threading.RLock()
log.setup(DATA / "logs")
if remote:
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from psycopg_pool import ConnectionPool

    used = weakref.WeakKeyDictionary()

    def awake(conn):
        """Test a connection only after it has sat idle, so normal queries stay fast."""
        if time.monotonic() - used.get(conn, 0) > 30:
            ConnectionPool.check_connection(conn)

    pool = ConnectionPool(
        kwargs=dict(
            login,
            dbname="postgres",
            sslmode="require",
            connect_timeout=12,
            autocommit=True,
            prepare_threshold=None,
            row_factory=dict_row,
            keepalives_idle=20,
            keepalives_interval=5,
            keepalives_count=3,
        ),
        min_size=1,
        max_size=6,
        check=awake,
        open=True,
    )
    atexit.register(pool.close)
    pool.wait(timeout=20)

    def query(text, params=(), **names):
        """Run SQL with quoted identifiers. Tables live in the private wizard_data schema."""
        names = {
            k: v if isinstance(v, sql.Composable) else sql.Identifier(v)
            for k, v in names.items()
        }
        statement = sql.SQL(text).format(**names)
        for attempt in range(2):
            try:
                with pool.connection() as conn:
                    cur = conn.execute(statement, params)
                    used[conn] = time.monotonic()
                    return cur.fetchall() if cur.description else []
            except psycopg.OperationalError:
                # Every statement here can safely run twice.
                if attempt:
                    raise

else:
    DATA.mkdir(exist_ok=True, parents=True, mode=0o700)
    db = sqlite3.connect(DATA / "library.sqlite", check_same_thread=False)
    db.execute(
        "create table if not exists records(kind text,id text,body text, primary key(kind,id))"
    )


# ---- The database itself


def _read(kind, **where):
    if remote:
        # to_jsonb gives ids, timestamps and numbers the same JSON types as SQLite rows.
        match = sql.SQL("").join(
            sql.SQL(" and {} = %s").format(sql.Identifier(k)) for k in where
        )
        found = query(
            "select to_jsonb(t) as body from wizard_data.{kind} t where true{match} order by id",
            list(where.values()),
            kind=kind,
            match=match,
        )
        return [r["body"] for r in found]
    with lock:
        data = [
            json.loads(r[0])
            for r in db.execute(
                "select body from records where kind=? order by id", (kind,)
            )
        ]
    return [r for r in data if all(r.get(k) == v for k, v in where.items())]


def _write(kind, row):
    if remote:
        query(
            "insert into wizard_data.{kind} ({cols}) select {cols} from jsonb_populate_record(null::wizard_data.{kind}, %s) on conflict (id) do update set {changes}",
            (Jsonb(row),),
            kind=kind,
            cols=sql.SQL(", ").join(map(sql.Identifier, row)),
            changes=sql.SQL(", ").join(
                sql.SQL("{0} = excluded.{0}").format(sql.Identifier(k)) for k in row
            ),
        )
    else:
        with lock, db:
            db.execute(
                "insert or replace into records values(?,?,?)",
                (kind, row["id"], json.dumps(row)),
            )


def _everything():
    """Every profile, project and resume title with its usage, in one round trip."""
    if remote:
        return query(
            """select json_build_object(
              'resume_template', (select coalesce(json_agg(t order by t.id), '[]') from wizard_data.resume_template t),
              'projects', (select coalesce(json_agg(p order by p.id), '[]') from wizard_data.projects p),
              'sessions', (select coalesce(json_agg(r), '[]') from (
                 select s.id, s.profile_id, s.title, s.status, s.updated_at, json_build_object(
                    'input_tokens', coalesce(sum(u.input_tokens), 0), 'output_tokens', coalesce(sum(u.output_tokens), 0),
                    'cached_tokens', coalesce(sum(u.cached_tokens), 0), 'thinking_tokens', coalesce(sum(u.thinking_tokens), 0),
                    'cost_usd', coalesce(sum(u.cost_usd), 0), 'incomplete', coalesce(bool_or(u.cost_usd is null and u.id is not null), false)) as usage
                 from wizard_data.tailoring_sessions s left join wizard_data.usage_events u on u.thread_id = s.thread_id
                 group by s.id) r)
            ) as found"""
        )[0]["found"]
    calls = {}
    for c in _read("usage_events"):
        calls.setdefault(c["thread_id"], []).append(c)
    return dict(
        resume_template=_read("resume_template"),
        projects=_read("projects"),
        sessions=[
            {k: s.get(k) for k in ("id", "profile_id", "title", "status", "updated_at")}
            | dict(usage=total(calls.get(s["id"], [])))
            for s in _read("tailoring_sessions")
        ],
    )


# ---- A copy in memory, so a click doesn't wait for the database. Every change goes to both.

FRESH = 20  # Seconds before the copy is compared with the database again, in the background.
_copy = dict(at=0.0, resume_template=None, projects=None, sessions=None)
_resumes = OrderedDict()  # id: the resume as text, for the ones opened lately
_calls = {}  # resume id: its AI calls
_syncing = threading.Lock()


def sync():
    """Take in what is in the database now, also what someone else changed there."""
    with _syncing:
        flush()
        began, found = _changes[0], _everything()
        with lock:
            if _changes[0] != began:
                return  # Something was saved meanwhile. The copy is newer than this answer.
            seen = {s["id"]: s["updated_at"] for s in found["sessions"]}
            old = {s["id"]: s["updated_at"] for s in (_copy["sessions"] or {}).values()}
            for id in [i for i in _resumes if seen.get(i) != old.get(i)]:
                _resumes.pop(id)
                _calls.pop(id, None)
            for kind, rows in found.items():
                _copy[kind] = {r["id"]: r for r in rows}
            _copy["at"] = time.monotonic()


def _table(kind, fresh=False):
    if _copy[kind] is None:
        sync()
        if _copy[kind] is None:
            sync()
    elif fresh:
        refresh()
    elif time.monotonic() - _copy["at"] > FRESH and not _syncing.locked():
        threading.Thread(target=refresh, daemon=True).start()
    return _copy[kind]


def refresh():
    """Take in changes from the database if it can be reached. If not, the copy is good enough."""
    try:
        sync()
    except Exception as e:
        log.crash("", "could not compare with the database", e)


_changes = [0]


def rows(kind, fresh=False, **where):
    """Rows of a table. Profiles and projects come from memory unless 'fresh' is asked for."""
    if kind not in ("projects", "resume_template"):
        flush()
        return _read(kind, **where)
    table = _table(kind, fresh)
    with lock:
        found = [
            r for r in table.values() if all(r.get(k) == v for k, v in where.items())
        ]
        return copy.deepcopy(sorted(found, key=lambda r: r["id"]))


def put(kind, row):
    _write(kind, row)
    with lock:
        _changes[0] += 1
        if kind == "tailoring_sessions":
            _resumes.pop(row["id"], None)
            _copy["sessions"] = None
        elif _copy.get(kind) is not None:
            _copy[kind][row["id"]] = _copy[kind].get(row["id"], {}) | copy.deepcopy(row)
    return row


def remove(kind, id):
    if remote:
        query("delete from wizard_data.{kind} where id = %s", (id,), kind=kind)
    else:
        with lock, db:
            db.execute("delete from records where kind=? and id=?", (kind, id))
    with lock:
        _changes[0] += 1
        if _copy.get(kind):
            _copy[kind].pop(id, None)


if not remote and not _read("meta"):
    seed = json.loads((ROOT / "backend/seed.json").read_text())
    for p in seed["projects"]:
        _write("projects", p)
    _write("resume_template", seed["template"])
    _write("meta", {"id": "initialized"})


# ---- Saving behind the click

_late = OrderedDict()  # (table, id): a row on its way to the database
_due = threading.Condition(lock)
_saving = threading.Lock()
_since = [0.0]


def _later(kind, row):
    """Save soon. A newer version of the same row replaces one that is still waiting."""
    with _due:
        _changes[0] += 1
        _since[0] = _since[0] or time.monotonic()
        _late[kind, row["id"]] = row
        _due.notify_all()


def _save_next():
    """Save the oldest waiting row. Returns False when there is none."""
    with _saving:
        with lock:
            if not _late:
                return False
            key, row = next(iter(_late.items()))
        _write(key[0], row)
        with _due:
            if _late.get(key) is row:
                del _late[key]
            if not _late:
                _since[0] = 0.0
            _due.notify_all()
    return True


def _saver():
    wait = 1
    while True:
        with _due:
            while not _late:
                _due.wait()
        try:
            _save_next()
            wait = 1
        except Exception as e:
            log.crash("", f"could not save, trying again in {wait} s", e)
            time.sleep(wait)
            wait = min(wait * 2, 30)


def flush(limit=15):
    """Wait until everything is in the database."""
    end = time.monotonic() + limit
    with _due:
        while _late and _due.wait(max(end - time.monotonic(), 0)):
            pass
        return not _late


def behind():
    """Seconds the oldest change has been waiting, so people can be told when saving fails."""
    return round(time.monotonic() - _since[0]) if _since[0] else 0


threading.Thread(target=_saver, daemon=True).start()
atexit.register(flush)


# ---- Resumes

LISTED = (
    "id",
    "thread_id",
    "profile_id",
    "title",
    "status",
    "raw_jd_text",
    "page_count",
    "created_at",
    "updated_at",
)


SHOWN = ("id", "profile_id", "title", "status", "updated_at")
KEPT = 40  # Resumes kept in memory.


def _keep(id, text):
    _resumes[id] = text
    _resumes.move_to_end(id)
    while len(_resumes) > KEPT:
        _resumes.popitem(last=False)


def save_resume(s):
    """One row per resume. The columns are for listing; 'state' holds the rest. The change counts
    at once and is in the database a moment later."""
    text = json.dumps(s)
    row = json.loads(text)
    row = {k: row.pop(k) for k in LISTED if k in row} | {"state": row}
    with lock:
        _keep(s["id"], text)
        listed = _copy["sessions"]
        if listed is not None:
            old = listed.get(s["id"]) or {"usage": total([])}
            listed[s["id"]] = old | {k: s.get(k) for k in SHOWN}
        _later("tailoring_sessions", row)


def load_resume(id):
    with lock:
        text = _resumes.get(id)
    if not text:
        found = rows("tailoring_sessions", id=id)
        if not found:
            return None
        row = found[0]
        state = (row.get("state") or {}) | {k: row.get(k) for k in LISTED}
        with lock:
            text = _resumes.get(id) or json.dumps(state)
    with lock:
        _keep(id, text)
    return json.loads(text)


@lru_cache
def _old_graph():
    """The first version kept its steps in tables of their own. Are they there?"""
    return bool(query("select to_regclass('wizard_graph.checkpoints') as t")[0]["t"])


def forget_resume(id):
    """Delete a resume with its usage and anything an earlier version saved for it."""
    with _saving, lock:
        for key, row in list(_late.items()):
            if id in (row["id"], row.get("thread_id")):
                del _late[key]
        _changes[0] += 1
        _resumes.pop(id, None)
        _calls.pop(id, None)
        (_copy["sessions"] or {}).pop(id, None)
    if remote:
        old = "checkpoints checkpoint_blobs checkpoint_writes".split() * _old_graph()
        steps = ", ".join(
            f"t{n} as (delete from wizard_graph.{t} where thread_id = %s::text)"
            for n, t in enumerate(old)
        )
        query(
            f"{'with ' + steps if steps else ''} delete from wizard_data.tailoring_sessions where id = %s::uuid",
            [id] * (len(old) + 1),
        )
    else:
        for e in _read("usage_events", thread_id=id):
            remove("usage_events", e["id"])
        remove("tailoring_sessions", id)


TOTALS = (
    "input_tokens",
    "output_tokens",
    "cached_tokens",
    "thinking_tokens",
    "cost_usd",
)


def total(calls):
    result = {k: sum(c[k] or 0 for c in calls) for k in TOTALS}
    result["cost_usd"] = round(result["cost_usd"], 10)
    result["incomplete"] = any(c["cost_usd"] is None for c in calls)
    return result


def usage(tid):
    with lock:
        calls = _calls.get(tid)
    for _ in range(5):
        if calls is not None:
            break
        began = _changes[0]
        found = sorted(
            rows("usage_events", thread_id=tid), key=lambda c: c["created_at"]
        )
        with lock:
            # Another call may have come in while we were reading.
            calls = _calls[tid] = found if _changes[0] == began else None
        if calls is None:
            _calls.pop(tid, None)
    calls = list(found if calls is None else calls)
    return total(calls) | {"calls": calls}


def meter(tid, stage, model, counts, rates, paid=None):
    i, c, o, t = counts
    cost = (
        paid
        if paid is not None
        else None
        if i is None or o is None or not rates
        else round(((i - c) * rates[0] + c * rates[1] + o * rates[2]) / 1_000_000, 10)
    )
    event = dict(
        id=str(uuid4()),
        thread_id=tid,
        stage=stage,
        model=model,
        input_tokens=i,
        cached_tokens=c,
        output_tokens=o,
        thinking_tokens=t,
        cost_usd=cost,
        created_at=now(),
    )
    if tid:
        with lock:
            if tid in _calls:
                _calls[tid].append(event)
            listed = (_copy["sessions"] or {}).get(tid)
            if listed:
                listed["usage"] = {
                    k: (listed["usage"][k] or 0) + (event[k] or 0) for k in TOTALS
                } | {"incomplete": listed["usage"]["incomplete"] or cost is None}
            _later("usage_events", event)


def home(pid, fresh=False):
    """Everything the start screen needs. 'fresh' looks in the database first."""
    _table("sessions", fresh)
    people = sorted(rows("resume_template"), key=lambda p: p["profile_name"].casefold())
    active = next((p for p in people if p["id"] == pid), None)
    with lock:
        listed = copy.deepcopy(list(_copy["sessions"].values()))
    return dict(
        profiles=[
            dict(
                id=p["id"],
                profile_name=p["profile_name"],
                locked=bool(p.get("password_hash")),
            )
            for p in people
        ],
        active=active and {k: v for k, v in active.items() if k != "password_hash"},
        projects=sorted(rows("projects"), key=lambda p: p["project_name"].casefold()),
        sessions=[
            {k: r[k] for k in ("id", "title", "status", "usage")}
            | {"updated": r["updated_at"]}
            for r in sorted(listed, key=lambda r: r["updated_at"], reverse=True)
            if r["profile_id"] == pid
        ],
    )
