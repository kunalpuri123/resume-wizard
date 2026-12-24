"""Storage against the real Supabase database. Everything runs in one transaction that is rolled
back, so nothing is kept. Run it on its own:
WIZARD_TEST_SUPABASE=1 .venv/bin/python -m unittest tests.test_supabase"""

import contextlib, os, unittest, uuid


@unittest.skipUnless(
    os.getenv("WIZARD_TEST_SUPABASE"), "set WIZARD_TEST_SUPABASE=1 to run"
)
class Supabase(unittest.TestCase):
    def setUp(self):
        from backend import store

        self.assertTrue(store.remote, "Set the SUPABASE_DB_ values in .env")
        self.store, real = store, store.pool.connection
        manager = real()
        conn = manager.__enter__()
        block = conn.transaction(force_rollback=True)
        block.__enter__()
        store.pool.connection = lambda *a, **k: contextlib.nullcontext(conn)

        def undo():
            store.flush()
            store.pool.connection = real
            block.__exit__(None, None, None)
            manager.__exit__(None, None, None)

        self.addCleanup(undo)
        text = (store.ROOT / "supabase/schema.sql").read_text()
        for _ in range(2):
            conn.execute(text.replace("begin;\n", "", 1).replace("\ncommit;", ""))

    def test_everything_the_app_saves(self):
        store, pid, tid = self.store, str(uuid.uuid4()), str(uuid.uuid4())
        person = dict(
            id=pid,
            profile_name="Rollback " + pid,
            personal_info={"full_name": "R"},
            base_summary="",
            base_skills={"A": ["B"]},
            education=[],
            certifications=[],
            other_sections=None,
            updated_at=store.now(),
            password_hash=None,
            employment={"x": {"job_id": "1"}},
            jobs=[{"id": "1", "company_name": "Acme"}],
        )
        store.put("resume_template", person)
        project = dict(
            id=str(uuid.uuid4()),
            project_name='Odd "name" {ok} 100%',
            description="d",
            impact=None,
            tech_stack=["a,b", 'c"d'],
            project_type="personal",
            repo_url=None,
            company_name=None,
            role_title=None,
            start_date=None,
            end_date=None,
            created_at=store.now(),
            owner_id=pid,
        )
        store.put("projects", project)
        self.assertEqual(
            store._read("projects", id=project["id"])[0]["tech_stack"],
            project["tech_stack"],
        )
        s = dict(
            id=tid,
            thread_id=tid,
            profile_id=pid,
            title="T",
            status="hitl_1",
            raw_jd_text="job",
            page_count=1,
            created_at=store.now(),
            updated_at=store.now(),
            mode="guided",
            needs=[{"phrase": "ṛ ₹ – ok"}],
            draft={"skills": [{"name": "z"}, {"name": "a"}]},
        )
        store.save_resume(s)
        store.save_resume(s | {"title": "T2"})
        self.assertTrue(store.flush())
        store._resumes.clear()  # Read it from the database, not from memory.
        back = store.load_resume(tid)
        self.assertEqual(
            (back["title"], back["needs"], back["draft"]),
            ("T2", s["needs"], s["draft"]),
        )
        store.meter(tid, "Test", "demo", (100, 0, 50, 0), (1, 0.1, 2))
        store.flush()
        store._calls.clear()
        self.assertAlmostEqual(store.usage(tid)["cost_usd"], 0.0002)
        home = store.home(pid, fresh=True)
        self.assertEqual(home["active"]["jobs"], person["jobs"])
        self.assertNotIn("password_hash", home["active"])
        self.assertEqual(
            [
                (x["id"], x["title"], x["usage"]["input_tokens"])
                for x in home["sessions"]
            ],
            [(tid, "T2", 100)],
        )
        self.assertIn(project["id"], [p["id"] for p in home["projects"]])
        store.forget_resume(tid)
        self.assertIsNone(store.load_resume(tid))
        self.assertFalse(store.rows("usage_events", thread_id=tid))
        store.remove("resume_template", pid)
        self.assertIsNone(store._read("projects", id=project["id"])[0]["owner_id"])


if __name__ == "__main__":
    unittest.main()
