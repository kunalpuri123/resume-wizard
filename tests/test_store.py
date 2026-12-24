"""The copy in memory and saving behind the click. The database is slowed down or broken on purpose."""

import os, signal, sqlite3, subprocess, sys, tempfile, threading, unittest, uuid
from unittest.mock import patch
from .setup import WORK, call, client, draft, member, start, store


def resume(**more):
    id = str(uuid.uuid4())
    return (
        dict(
            id=id,
            thread_id=id,
            profile_id="p",
            title="A",
            status="hitl_1",
            raw_jd_text="ad",
            page_count=1,
            created_at=store.now(),
            updated_at=store.now(),
        )
        | more
    )


class Slow:
    """A database that doesn't answer until it is let go."""

    def __enter__(self):
        self.gate, self.busy = threading.Event(), threading.Event()
        self.written, real = [], store._write

        def write(kind, row):
            self.busy.set()
            self.gate.wait(10)
            self.written.append((kind, row.get("title")))
            real(kind, row)

        store.flush()
        self.patch = patch.object(store, "_write", write)
        self.patch.__enter__()
        return self

    def __exit__(self, *_):
        self.gate.set()
        store.flush()
        self.patch.__exit__(None, None, None)


class Behind(unittest.TestCase):
    def saved(self, id):
        return store._read("tailoring_sessions", id=id)

    def test_a_change_counts_at_once_and_is_saved_right_after(self):
        s = resume()
        with Slow() as db:
            store.save_resume(s)
            s["title"] = "Changed later, not part of what was saved"
            self.assertEqual(store.load_resume(s["id"])["title"], "A")
            self.assertFalse(self.saved(s["id"]))
            db.gate.set()
            self.assertTrue(store.flush())
        self.assertEqual(self.saved(s["id"])[0]["title"], "A")
        self.assertEqual(store.behind(), 0)

    def test_only_the_newest_version_goes_out(self):
        s = resume()
        with Slow() as db:
            for n in range(8):
                store.save_resume(s | {"title": f"Version {n}"})
                # The first one is already on its way when the others come in.
                self.assertTrue(db.busy.wait(10))
            db.gate.set()
            store.flush()
        self.assertEqual([title for _, title in db.written], ["Version 0", "Version 7"])
        self.assertEqual(self.saved(s["id"])[0]["title"], "Version 7")

    def test_a_deleted_resume_never_comes_back(self):
        s = resume()
        with Slow() as db:
            store.save_resume(resume())  # Keeps the saver busy.
            store.save_resume(s)
            store.meter(s["id"], "Test", "demo", (1, 0, 1, 0), (1, 1, 1))
            gone = threading.Thread(target=store.forget_resume, args=(s["id"],))
            gone.start()
            db.gate.set()
            gone.join(10)
        self.assertIsNone(store.load_resume(s["id"]))
        self.assertFalse(self.saved(s["id"]))
        self.assertFalse(store._read("usage_events", thread_id=s["id"]))

    def test_a_failed_save_is_tried_until_it_works(self):
        s, real, tries = resume(), store._write, []

        def write(kind, row):
            tries.append(kind)
            if len(tries) < 3:
                raise OSError("no connection")
            real(kind, row)

        with patch.object(store, "_write", write), patch.object(store.time, "sleep"):
            store.save_resume(s)
            self.assertTrue(store.flush())
        self.assertEqual(len(tries), 3)
        self.assertTrue(self.saved(s["id"]))

    def test_someone_elses_project_shows_up(self):
        c = client()
        names = lambda path: [p["project_name"] for p in call(c, path)["projects"]]
        names("home")
        row = WORK | dict(id=str(uuid.uuid4()), project_name="From another computer")
        store._write("projects", row)
        self.addCleanup(store.remove, "projects", row["id"])
        self.assertIn(row["project_name"], names("home?fresh=true"))
        self.assertIn(row["project_name"], names("home"))

    def test_without_the_database_reading_goes_on(self):
        ann, _ = member("Ann Offline")
        with patch.object(store, "_everything", side_effect=OSError("no connection")):
            self.assertTrue(call(ann, "home?fresh=true")["profiles"])

    def test_usage_is_the_same_in_memory_and_in_the_database(self):
        c = client()
        root, s = start(c)
        for n in (100, 50):
            store.meter(s["id"], "Test", "demo", (n, 0, 10, 0), (1, 0, 2))
        fast = store.usage(s["id"])
        self.assertEqual((fast["input_tokens"], fast["output_tokens"]), (150, 20))
        store.flush()
        self.assertEqual(
            store.total(store._read("usage_events", thread_id=s["id"])),
            {k: fast[k] for k in (*store.TOTALS, "incomplete")},
        )
        listed = next(x for x in call(c, "home")["sessions"] if x["id"] == s["id"])
        self.assertEqual(listed["usage"]["input_tokens"], 150)
        self.assertAlmostEqual(listed["usage"]["cost_usd"], fast["cost_usd"])

    def test_edits_survive_a_restart(self):
        c = client()
        root, s = draft(c)
        d = s["draft"] | {"summary": "Edited just before closing."}
        call(c, root + "/edit", dict(draft=d))
        store.flush()
        with store.lock:
            store._resumes.clear()  # What a restart does.
        self.assertEqual(call(c, root)["draft"]["summary"], d["summary"])

    @unittest.skipIf(os.name == "nt", "Windows has no such signal")
    def test_closing_the_app_saves_the_last_change(self):
        """Control-C, a normal stop and closing the terminal window, right after a change."""
        ways = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        apps = []
        for way in ways:
            data = f"{folder.name}/{int(way)}"
            code = CLOSING.format(s=resume(title="Last change"), way=int(way))
            env = os.environ | {"DATA_DIR": data}
            apps.append(
                (
                    data,
                    subprocess.Popen(
                        [sys.executable, "-c", code], env=env, stderr=subprocess.DEVNULL
                    ),
                )
            )
        for way, (data, app) in zip(ways, apps):
            app.wait(30)
            with self.subTest(way.name):
                db = sqlite3.connect(data + "/library.sqlite")
                self.addCleanup(db.close)
                saved = db.execute("select body from records").fetchall()
                self.assertIn("Last change", str(saved))


# A real server with a slow database that is told to stop while a change is still on its way.
CLOSING = """
import os, threading, time, uvicorn
from backend import store
from backend.main import app
real = store._write
store._write = lambda *a: (time.sleep(0.5), real(*a))
server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="critical"))
def change():
    while not server.started:
        time.sleep(0.02)
    store.save_resume({s!r})
    os.kill(os.getpid(), {way})
threading.Thread(target=change, daemon=True).start()
server.run()
"""

if __name__ == "__main__":
    unittest.main()
