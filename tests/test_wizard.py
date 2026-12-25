"""The app from the outside: what a person can do, without AI."""

import copy, io, unittest, uuid, zipfile
from .setup import (
    JD,
    WORK,
    agents,
    call,
    choice,
    client,
    done,
    draft,
    member,
    skills,
    start,
    store,
)
from unittest.mock import patch
import httpx
from docx import Document
from pypdf import PdfReader
from pydantic import ValidationError
from backend import render
from backend.models import Project


class Library(unittest.TestCase):
    def test_project_links(self):
        for p, url in ((0, "https://example.com"), (-1, "javascript:alert(1)")):
            with self.assertRaises(ValidationError):
                Project(**(agents.seed["projects"][p] | {"repo_url": url}))

    def test_uploads(self):
        d = Document()
        d.add_paragraph(JD)
        word = io.BytesIO()
        d.save(word)
        pdf = render.pymupdf.open()
        pdf.new_page().insert_text((40, 60), JD)
        c = client()
        for name, body in (
            ("a.docx", word.getvalue()),
            ("a.txt", JD.encode()),
            ("a.pdf", pdf.tobytes()),
        ):
            r = c.post("/api/parse", files={"file": (name, body)})
            self.assertIn("Backend Engineer", r.json()["text"])
        self.assertEqual(
            c.post("/api/parse", files={"file": ("a.docx", b"no")}).status_code, 422
        )

    def test_only_the_owner_changes_a_shared_project(self):
        call(client(), "projects", WORK, 403)
        ann, ann_id = member("Ann Lee")
        bob, _ = member("Bob Ray")
        p = call(ann, "projects", WORK)
        self.addCleanup(store.remove, "projects", p["id"])
        self.assertEqual(p["owner_id"], ann_id)
        call(bob, "projects", p | {"project_name": "Mine now"}, 403)
        call(bob, "library/projects/" + p["id"], status=403, method="DELETE")
        call(client(), "library/projects/" + p["id"], status=403, method="DELETE")
        self.assertIn(
            "Order search", [x["project_name"] for x in call(bob, "home")["projects"]]
        )
        call(ann, "projects", p | {"project_name": "Order finder"})
        self.assertEqual(
            call(ann, "library/projects/" + p["id"], method="DELETE"), {"ok": True}
        )

    def test_work_projects_file_themselves_under_a_job(self):
        # The third project closes the gap between the first two, so they become one job.
        ann, _ = member("Ann Jobs")
        spans = [
            ("Apr 2024", "Present"),
            ("Jan 2023", "Jun 2023"),
            ("Jul 2023", "Mar 2024"),
            ("Jan 2019", "Feb 2019"),
        ]
        ids = []
        for a, b in spans:
            p = WORK | {"id": str(uuid.uuid4()), "start_date": a, "end_date": b}
            ids.append(call(ann, "projects", p)["id"])
            self.addCleanup(store.remove, "projects", ids[-1])
        me = call(ann, "home")["templates"][0]
        self.assertEqual(
            [(j["start_date"], j["end_date"]) for j in me["jobs"]],
            [("Jan 2023", "Present"), ("Jan 2019", "Feb 2019")],
        )
        links = [me["employment"][i]["job_id"] for i in ids]
        self.assertEqual(links, [me["jobs"][0]["id"]] * 3 + [me["jobs"][1]["id"]])

    def test_github_import_reads_the_readme(self):
        ann, _ = member("Ann Git")
        call(client(), "repos/someone", status=403)
        repo = dict(
            name="tool",
            full_name="a/tool",
            html_url="https://github.com/a/tool",
            description="cli",
            fork=False,
            language="Go",
            topics=["cli"],
        )
        readme = "# Tool\n\n[![x](y)](z)\n\nA command line tool that copies large folders between machines and resumes after a dropped connection.\n"
        import base64

        class R:
            status_code = 200

            def __init__(self, data):
                self.data = data

            def json(self):
                return self.data

        def get(url, **_):
            if url.endswith("/readme"):
                return R({"content": base64.b64encode(readme.encode()).decode()})
            return R(
                [repo]
                if "users/" in url
                else {"Go": 9}
                if url.endswith("languages")
                else repo
            )

        with patch("backend.main.httpx.get", get):
            self.assertEqual(call(ann, "repos/someone")[0]["name"], "a/tool")
            self.assertEqual(
                call(ann, "repos", {"names": ["a/tool"]}), {"added": 1, "empty": []}
            )
        p = next(
            p
            for p in call(ann, "home")["projects"]
            if p["repo_url"] == repo["html_url"]
        )
        self.addCleanup(store.remove, "projects", p["id"])
        self.assertIn("resumes after a dropped connection", p["description"])


class Updates(unittest.TestCase):
    def test_browsers_check_for_a_newer_page(self):
        c = client()
        self.assertEqual(c.get("/").headers["cache-control"], "no-cache")
        self.assertEqual(c.get("/api/home").headers["cache-control"], "no-store")
        script = c.get("/_next/static/any.js").headers["cache-control"]
        self.assertIn("immutable", script)

    def test_an_update_asks_for_a_restart(self):
        self.assertFalse(call(client(), "home")["stale"])
        with patch("backend.main.running_code", 0):
            self.assertTrue(call(client(), "home")["stale"])


def job(company, role, start, end):
    return dict(company_name=company, role_title=role, start_date=start, end_date=end)


class Teammates(unittest.TestCase):
    """The hub is shared: everyone can read and use every project, with no extra steps."""

    JOBS = [
        job("Core Labs", "Junior Engineer", "Jan 2020", "Apr 2023"),
        job("Bolt", "API Engineer", "May 2023", "Present"),
    ]

    def page(self, c, root, s):
        r = call(c, root + "/edit", dict(draft=s["draft"], action="pdf"))
        return PdfReader(io.BytesIO(r.content)).pages[0].extract_text()

    def shared(self):
        ann, ann_id = member("Ann " + uuid.uuid4().hex[:6])
        p = call(ann, "projects", WORK)
        self.addCleanup(store.remove, "projects", p["id"])
        return p, ann_id

    def test_a_teammates_work_project_goes_under_my_latest_job(self):
        p, ann_id = self.shared()
        bob, bob_id = member("Bob User", jobs=self.JOBS)
        seen = next(x for x in call(bob, "home")["projects"] if x["id"] == p["id"])
        self.assertEqual(
            (seen["description"], seen["impact"], seen["owner_id"]),
            (WORK["description"], WORK["impact"], ann_id),
        )
        for mode in ("guided", "instant"):
            with self.subTest(mode=mode):
                root, s = start(bob, bob_id, mode=mode)
                if mode == "guided":
                    self.assertTrue(
                        [n for n in s["needs"] if n["shown"]], "counts as proof"
                    )
                    s = done(bob, call(bob, root + "/skills", skills(s)))
                    s = done(
                        bob, call(bob, root + "/projects", choice("draft", s["picks"]))
                    )
                pick = next(x for x in s["picks"] if x["id"] == p["id"])
                self.assertEqual(
                    (
                        s["step"],
                        pick["company_name"],
                        pick["guessed"],
                        pick["owner_id"],
                    ),
                    (3, "Bolt", True, ann_id),
                )
                text = self.page(bob, root, s)
                self.assertIn("BOLT", text)
                self.assertNotIn("ACME", text)

    def test_skills_of_my_own_projects_count_even_when_not_chosen(self):
        p, _ = self.shared()
        dan, dan_id = member("Dan Own", jobs=self.JOBS, base_skills={"A": ["Excel"]})
        mine = call(
            dan,
            "projects",
            WORK
            | dict(project_name="Queue", tech_stack=["Kafka", "Docker"], impact=None),
        )
        self.addCleanup(store.remove, "projects", mine["id"])
        root, s = start(dan, dan_id)
        s = done(dan, call(dan, root + "/skills", skills(s)))
        # Only the teammate's project goes on the page. Its tools count, and so do mine.
        only = [x for x in s["picks"] if x["id"] == p["id"]]
        s = done(dan, call(dan, root + "/projects", choice("draft", only)))
        self.assertTrue({"Python", "Kafka", "Docker"} <= set(s["allowed"]))
        self.assertNotIn("Kubernetes", s["allowed"])

    def test_the_job_can_be_changed(self):
        p, _ = self.shared()
        bob, bob_id = member("Bob Change", jobs=self.JOBS)
        old = call(bob, "home")["templates"][0]["jobs"][0]["id"]
        root, s = start(bob, bob_id)
        s = done(bob, call(bob, root + "/skills", skills(s)))
        call(bob, "roles", dict(project_id=p["id"], job_id=str(uuid.uuid4())), 422)
        call(bob, "roles", dict(project_id=p["id"], job_id=old, part="I did ranking."))
        s = call(bob, root + "/projects", choice("save", s["picks"]))
        pick = next(x for x in s["picks"] if x["id"] == p["id"])
        self.assertEqual(
            (pick["company_name"], pick["guessed"], pick["part"]),
            ("Core Labs", False, "I did ranking."),
        )

    def test_without_a_job_it_is_listed_under_projects(self):
        p, _ = self.shared()
        cat, cat_id = member("Cat New")
        root, s = start(cat, cat_id, mode="instant")
        self.assertIn(p["id"], [x["id"] for x in s["picks"]])
        text = self.page(cat, root, s)
        self.assertNotIn("ACME", text)
        self.assertNotIn("WORK EXPERIENCE", text)
        self.assertLess(text.index("PROJECTS"), text.index("Order search"))

    def test_profiles_are_private(self):
        ann, ann_id = member("Ann Private", "a-long-password")
        bob, _ = member("Bob Private")
        root, s = start(ann, ann_id)
        self.assertNotIn("password_hash", str(call(ann, "home")) + str(s))
        call(bob, root, status=403)
        call(bob, root, status=403, method="DELETE")
        call(bob, root + "/skills", skills(s), 403)
        call(bob, "sessions", dict(profile_id=ann_id, raw_jd_text=JD), 403)
        call(bob, "library/resume_template/" + ann_id, status=403, method="DELETE")
        call(bob, "profiles/open", dict(profile_id=ann_id, password="wrong"), 403)
        self.assertNotIn("ann@example.org", str(call(bob, "home")))
        call(ann, "profiles/close", {})
        call(ann, root, status=401)
        again = call(
            ann, "profiles/open", dict(profile_id=ann_id, password="a-long-password")
        )
        ann.headers["x-wizard-session"] = again["token"]
        call(ann, root)


def git(name):
    return f"https://github.com/{name}"


class OwnLinks(unittest.TestCase):
    """A shared personal project shows each person's own link, never someone else's."""

    def setUp(self):
        self.asked = []

        def head(url, **_):
            self.asked.append(url)
            if "offline" in url:
                raise httpx.ConnectError("no internet")
            return httpx.Response(404 if "private" in url else 200)

        fake = patch("backend.main.httpx.head", head)
        fake.start()
        self.addCleanup(fake.stop)

    def person(self, name, github):
        info = agents.seed["template"]["personal_info"] | {"github": github}
        return member(f"{name} {uuid.uuid4().hex[:6]}", personal_info=info)

    def shared(self, owner, **changes):
        p = WORK | dict(
            id=str(uuid.uuid4()), project_type="personal", repo_url=git("ann/search")
        )
        p |= dict.fromkeys(("company_name", "role_title", "start_date", "end_date"))
        p = call(owner, "projects", p | changes)
        self.addCleanup(store.remove, "projects", p["id"])
        return p

    def links_in(self, c, root, s):
        """Every address that can be clicked in the two files."""
        out = []
        for kind in ("pdf", "docx"):
            r = call(c, root + "/edit", dict(draft=s["draft"], action=kind)).content
            if kind == "pdf":
                pages = render.pymupdf.open(stream=r)
                out.append({x.get("uri", "") for page in pages for x in page.links()})
            else:
                rels = Document(io.BytesIO(r)).part.rels.values()
                out.append({x.target_ref for x in rels if x.is_external})
        return [{x for x in found if "/search" in x} for found in out]

    def test_a_resume_shows_only_my_own_link(self):
        ann, ann_id = self.person("Ann", git("ann"))
        bob, bob_id = self.person("Bob", git("bob"))
        p = self.shared(ann)
        for c, pid, expected in (
            (ann, ann_id, {git("ann/search")}),
            (bob, bob_id, set()),
        ):
            root, s = start(c, pid, mode="instant")
            self.assertIn(p["id"], [x["id"] for x in s["picks"]])
            self.assertEqual(self.links_in(c, root, s), [expected] * 2)
        # Bob adds his link later: the resume he already has shows it, Ann's stays as it is.
        body = dict(project_ids=[p["id"]], repo_url=git("bob/search"))
        self.assertEqual(call(bob, "links", body), {"doubt": ""})
        s = call(bob, root)
        self.assertEqual(s["picks"][0]["repo_url"], git("bob/search"))
        self.assertEqual(self.links_in(bob, root, s), [{git("bob/search")}] * 2)
        hub = next(x for x in call(bob, "home")["projects"] if x["id"] == p["id"])
        self.assertEqual(hub["repo_url"], git("ann/search"))
        self.assertEqual(call(ann, "home")["links"][p["id"]]["url"], git("ann/search"))
        # It stays Bob's after the project leaves the hub, and in the versions he goes back to.
        call(ann, "library/projects/" + p["id"], method="DELETE")
        self.assertEqual(call(bob, root)["picks"][0]["repo_url"], git("bob/search"))

    def test_going_back_to_an_old_version_keeps_my_link(self):
        ann, _ = self.person("Ann", git("ann"))
        bob, bob_id = self.person("Bob", git("bob"))
        p = self.shared(ann)
        root, s = start(bob, bob_id, mode="instant")
        s = done(bob, call(bob, root + "/projects", choice("draft", s["picks"])))
        call(bob, "links", dict(project_ids=[p["id"]], repo_url=git("bob/search")))
        s = call(bob, f"{root}/restore/{s['versions'][0]['id']}", {})
        self.assertEqual(self.links_in(bob, root, s), [{git("bob/search")}] * 2)

    def test_the_app_knows_whose_link_is_missing(self):
        ann, _ = self.person("Ann", git("ann"))
        bob, _ = self.person("Bob", git("bob"))
        p, work = self.shared(ann), self.shared(ann, **WORK, repo_url=None)
        state = lambda c: call(c, "home")["links"].get(p["id"])
        self.assertEqual(state(bob), dict(url="", none=False))
        self.assertNotIn(work["id"], call(bob, "home")["links"])
        call(bob, "links", dict(project_ids=[p["id"]], none=True))
        self.assertEqual(state(bob), dict(url="", none=True))
        call(bob, "links", dict(project_ids=[p["id"]], repo_url="github.com/bob/x.git"))
        self.assertEqual(state(bob), dict(url=git("bob/x"), none=False))
        call(bob, "links", dict(project_ids=[p["id"]]))
        self.assertEqual(state(bob), dict(url="", none=False))
        # The person who added it keeps the link on the project itself.
        call(ann, "links", dict(project_ids=[p["id"]], repo_url=git("ann/new")))
        self.assertEqual(state(ann)["url"], git("ann/new"))
        self.assertEqual(
            store.rows("projects", id=p["id"])[0]["repo_url"], git("ann/new")
        )

    def test_doubtful_links_need_a_yes(self):
        ann, _ = self.person("Ann", git("ann"))
        bob, _ = self.person("Bob", git("bob"))
        p = self.shared(ann, repo_url=git("ann-other/search"))
        link = lambda url, status=200, **more: call(
            bob, "links", dict(project_ids=[p["id"]], repo_url=url, **more), status
        )
        for url in (git("ann/search"), git("Ann-Other/Search")):
            self.assertRegex(link(url)["doubt"], "on Ann .*'s GitHub, not yours")
        self.assertIn("doesn't open", link(git("bob/private"))["doubt"])
        self.assertEqual(call(bob, "home")["links"][p["id"]]["url"], "")
        self.assertEqual(link(git("bob/private"), sure=True)["doubt"], "")
        self.assertEqual(link(git("bob/offline"))["doubt"], "")
        # Only GitHub is ever asked, whatever address someone types.
        self.asked.clear()
        self.assertEqual(link("http://127.0.0.1/github.com/a/b")["doubt"], "")
        self.assertEqual(link("https://gitlab.com/bob/search")["doubt"], "")
        self.assertEqual(self.asked, [])
        for bad in ("search", "javascript:alert(1)", git("bob"), "https://u:p@x.com/a"):
            link(bad, 422)
        self.assertEqual(
            call(bob, "home")["links"][p["id"]]["url"], "https://gitlab.com/bob/search"
        )

    def test_who_can_add_a_link_to_what(self):
        ann, _ = self.person("Ann", git("ann"))
        p, work = self.shared(ann), self.shared(ann, **WORK, repo_url=None)
        body = dict(project_ids=[p["id"]], repo_url=git("x/y"))
        call(client(), "links", body, 403)
        call(ann, "links", body | dict(project_ids=[str(uuid.uuid4())]), 404)
        call(ann, "links", body | dict(project_ids=[work["id"]]), 422)
        call(ann, "links", body | dict(project_ids=[p["id"], work["id"]]), 422)
        call(ann, "links", body | dict(none=True), 422)

    def test_a_job_and_a_link_keep_out_of_each_others_way(self):
        ann, _ = self.person("Ann", git("ann"))
        bob, _ = self.person("Bob", git("bob"))
        p = self.shared(ann)
        call(bob, "links", dict(project_ids=[p["id"]], repo_url=git("bob/search")))
        for part in ("I did ranking.", ""):
            call(bob, "roles", dict(project_id=p["id"], part=part))
            self.assertEqual(
                call(bob, "home")["links"][p["id"]]["url"], git("bob/search")
            )
        call(bob, "roles", dict(project_id=p["id"], part="I did ranking."))
        call(bob, "links", dict(project_ids=[p["id"]]))
        me = call(bob, "home")["templates"][0]
        self.assertEqual(me["employment"][p["id"]]["part"], "I did ranking.")

    def test_choosing_a_repository_includes_copies(self):
        bob, _ = self.person("Bob", git("bob"))
        repo = dict(description="", language="Go")
        found = [
            repo | dict(name=n, full_name="bob/" + n, html_url=git("bob/" + n), fork=f)
            for n, f in (("own", False), ("copy", True))
        ]
        get = lambda *_, **__: httpx.Response(200, json=found)
        with patch("backend.main.httpx.get", get):
            names = lambda path: [r["title"] for r in call(bob, path)]
            self.assertEqual(names("repos/bob"), ["own"])
            self.assertEqual(names("repos/bob?forks=true"), ["own", "copy"])


class Flow(unittest.TestCase):
    def test_every_step_can_be_reopened(self):
        c = client()
        root, s = draft(c, confirm=["Kubernetes"])
        self.assertEqual((s["step"], s["status"]), (3, "hitl_3"))
        first = s["draft"]["summary"]
        s = done(
            c,
            call(
                c, root + "/skills", skills(s, ["Kafka"], job_title="Platform Engineer")
            ),
        )
        self.assertEqual((s["step"], s["job"]["title"]), (3, "Platform Engineer"))
        s = done(c, call(c, root + "/projects", choice("draft", s["picks"][1:])))
        self.assertEqual(len(s["draft"]["entries"]), 4)
        self.assertIn("Kafka", str(s["draft"]["skills"]))
        s = call(c, f"{root}/restore/{s['versions'][-1]['id']}", {})
        self.assertEqual(
            (len(s["draft"]["entries"]), s["draft"]["summary"]), (5, first)
        )
        s = done(
            c,
            call(
                c,
                root + "/job",
                dict(raw_jd_text="Data Engineer\nRequired: SQL, Python"),
            ),
        )
        self.assertEqual(
            (s["step"], [n["phrase"] for n in s["needs"]]), (1, ["Python", "SQL"])
        )
        self.assertTrue(s["versions"])

    def test_delete(self):
        c = client()
        root, _ = draft(c)
        id = root.split("/")[1]
        store.meter(id, "Test", "demo", (100, 0, 25, 0), (0.25, 0.025, 1.5))
        call(c, root, method="DELETE")
        call(c, root, status=404)
        self.assertFalse(store.rows("usage_events", thread_id=id))
        self.assertNotIn(id, str(call(c, "home")["sessions"]))

    def test_deleting_a_profile_deletes_its_resumes(self):
        ann, ann_id = member("Ann Leaves")
        root, _ = start(ann, ann_id)
        call(ann, "library/resume_template/" + ann_id, method="DELETE")
        self.assertFalse(store.rows("tailoring_sessions", id=root.split("/")[1]))

    def test_choosing_projects(self):
        c = client()
        root, s = start(c)
        s = done(c, call(c, root + "/skills", skills(s)))
        first = s["picks"]
        self.assertEqual(
            [p["project_type"] for p in first], ["professional"] * 3 + ["personal"] * 2
        )
        s = done(
            c,
            call(
                c,
                root + "/projects",
                choice("replace", first[1:], excluded=[first[0]["id"]]),
            ),
        )
        self.assertTrue({p["id"] for p in first[1:]} <= {p["id"] for p in s["picks"]})
        self.assertNotIn(first[0]["id"], [p["id"] for p in s["picks"]])
        s = done(c, call(c, root + "/projects", choice("reset", [])))
        self.assertEqual([p["id"] for p in s["picks"]], [p["id"] for p in first])
        own = agents.seed["projects"][-1] | {
            "id": str(uuid.uuid4()),
            "project_name": "Just for this resume",
        }
        s = call(c, root + "/projects", choice("save", first[:4] + [own], manual=[own]))
        self.assertIn("Just for this resume", [p["project_name"] for p in s["picks"]])
        self.assertFalse(store.rows("projects", id=own["id"]))

    def test_guidance_moves_matching_projects_up(self):
        c = client()
        root, s = start(c)
        s = done(c, call(c, root + "/skills", skills(s)))
        fits = lambda s: {o["id"]: o["fit"] for o in s["options"]}
        before = fits(s)
        s = done(
            c,
            call(
                c,
                root + "/projects",
                choice("reset", [], steering="focus on the projects with Grafana"),
            ),
        )
        grafana = next(
            p["id"] for p in agents.seed["projects"] if "Grafana" in p["tech_stack"]
        )
        changed = {i for i, f in fits(s).items() if f != before[i]}
        self.assertTrue(changed <= {grafana})

    def test_no_padding_when_nothing_fits(self):
        c = client()
        root, s = start(c, jd="Pastry Chef\nRequired: Excel, Tableau")
        s = done(c, call(c, root + "/skills", skills(s)))
        self.assertEqual(s["picks"], [])
        self.assertIn("No work project in the hub", s["warnings"][0])

    def test_old_resumes_still_open(self):
        c = client()
        id = str(uuid.uuid4())
        store.put(
            "tailoring_sessions",
            dict(
                id=id,
                thread_id=id,
                profile_id=agents.seed["template"]["id"],
                raw_jd_text=JD,
                status="hitl_3",
                title="Old",
                created_at=store.now(),
                updated_at=store.now(),
            ),
        )
        s = call(c, "sessions/" + id)
        self.assertEqual((s["step"], s["raw_jd_text"]), (0, JD))
        self.assertIn("earlier version", s["notice"])
        self.assertEqual(
            done(c, call(c, f"sessions/{id}/job", dict(raw_jd_text=JD)))["step"], 1
        )

    def test_contact_line_never_blocks(self):
        ann, ann_id = member("Ann Long")
        t = call(ann, "home")["templates"][0]
        t["personal_info"] |= dict(
            location="Pune, Maharashtra, India, open to relocation anywhere in India or abroad",
            portfolio="https://example.com",
            x="https://x.com/a",
            linkedin="https://linkedin.com/in/a",
        )
        ann.headers["x-wizard-session"] = call(ann, "templates", t)["token"]
        p = call(ann, "projects", WORK)
        self.addCleanup(store.remove, "projects", p["id"])
        _, s = draft(ann, ann_id)
        self.assertEqual((s["step"], s["proof"]["count"]), (3, 1))


class Page(unittest.TestCase):
    def export(self, c, root, d, kind):
        return call(c, root + "/edit", dict(draft=d, action=kind)).content

    def test_exports(self):
        c = client()
        root, s = draft(c, confirm=["Kubernetes"])
        d = s["draft"]
        self.assertTrue(
            all(f["ok"] for f in s["report"]["files"]), s["report"]["files"]
        )
        pdf = PdfReader(io.BytesIO(self.export(c, root, d, "pdf")))
        self.assertEqual(len(pdf.pages), 1)
        page = pdf.pages[0]
        text = page.extract_text()
        for want in ("Alex Morgan", "WORK EXPERIENCE", "Kubernetes", "–"):
            self.assertIn(want, text)
        self.assertNotIn("Kafka", text)
        # Text inside a form object is invisible to some hiring systems.
        self.assertFalse(page["/Resources"].get("/XObject"))
        links = [a.get_object()["/A"]["/URI"] for a in page["/Annots"]]
        self.assertEqual(sum("github.com/example/" in u for u in links), 2)
        with zipfile.ZipFile(io.BytesIO(self.export(c, root, d, "docx"))) as z:
            self.assertEqual(
                z.read("word/_rels/document.xml.rels").count(b"github.com/example/"), 2
            )
            self.assertNotIn(b"{{", z.read("word/document.xml"))

    def test_work_history_reads_newest_first(self):
        jobs = render.jobs(
            [
                dict(x, project_type="professional")
                for x in (
                    job("Acme", "Engineer", "Jan 2024", "Jul 2024"),
                    job("Bolt", "Lead", "Mar 2026", "Present"),
                    job("Acme", "Engineer", "Aug 2024", "Mar 2025"),
                    job("Acme", "Engineer", "Jan 2019", "Mar 2020"),
                )
            ]
        )
        self.assertEqual(
            [(j["company"], j["start"], j["end"], len(j["items"])) for j in jobs],
            [
                ("Bolt", "Mar 2026", "Present", 1),
                ("Acme", "Jan 2024", "Mar 2025", 2),
                ("Acme", "Jan 2019", "Mar 2020", 1),
            ],
        )

    def test_school_years_come_off_once_there_is_a_degree(self):
        school = lambda degree: dict(school="S " + degree, degree=degree)
        entries = [
            school(x)
            for x in (
                "B-Tech in Information Technology (9.9 GPA)",
                "Diploma in Information Technology with 90%",
                "Passed 10th with 76.7%",
                "12th, Science",
                "Class X, CBSE",
                "Intermediate (10+2)",
            )
        ]
        left = lambda e: [x["degree"][:6] for x in render.education({"education": e})]
        self.assertEqual(left(entries), ["B-Tech", "Diplom"])
        me = agents.seed["template"] | {
            "education": [e | {"location": "", "date": ""} for e in entries]
        }
        rows = render.page_rows(me, [], dict(summary="x", entries=[], skills=[]))
        page = str([r["text"] for r in rows])
        self.assertIn("B-Tech", page)
        self.assertNotIn("10th", page)
        self.assertEqual(len(left(entries[1:])), 5)
        for degree in ("Bachelor of Science", "M.Sc. Physics", "MBA", "PhD", "B.E."):
            self.assertEqual(len(left([school(degree), entries[2]])), 1, degree)

    def test_an_added_skill_lands_in_a_fitting_group(self):
        c = client()
        root, s = draft(c)
        for skill in ("Consulting", "consulting"):
            s = call(
                c,
                root + "/edit",
                dict(draft=s["draft"], action="skill", request=skill),
            )
        groups = {g["name"]: g["items"] for g in s["draft"]["skills"]}
        self.assertEqual(groups["Consulting and Domain"], ["Consulting"])

    def test_edits_stay_on_one_page(self):
        c = client()
        root, s = draft(c)
        d = copy.deepcopy(s["draft"])
        d["skills"][0]["items"] += [f"Tool number {i}" for i in range(30)]
        s = call(c, root + "/edit", dict(draft=d))
        self.assertEqual(s["proof"]["count"], 1)
        # A base skill can be left off this resume.
        d["skills"] = [dict(name="Languages", items=["Python"])]
        s = call(c, root + "/edit", dict(draft=d))
        self.assertEqual(s["draft"]["skills"], d["skills"])
        self.assertGreater(s["proof"]["filled"], 85)

    def test_the_fast_page_can_be_used_like_the_final_one(self):
        c = client()
        _, s = draft(c)
        s = store.load_resume(s["id"])
        fast, final = (
            f(s, s["draft"], s["level"]) for f in (render.quick, render.proof)
        )
        self.assertTrue(fast["quick"])
        self.assertEqual((fast["count"], final["count"]), (1, 1))
        spots = [
            {f["path"]: f["value"] for f in x["pages"][0]["fields"]}
            for x in (fast, final)
        ]
        self.assertEqual(*spots)
        links = [[a["url"] for a in x["pages"][0]["links"]] for x in (fast, final)]
        self.assertEqual(*links)
        self.assertLessEqual(abs(fast["filled"] - final["filled"]), 1)

    def test_an_edit_is_confirmed_only_while_it_is_the_newest(self):
        c = client()
        root, s = draft(c)
        first = call(c, root + "/edit", dict(draft=s["draft"] | {"summary": "One."}))
        second = call(c, root + "/edit", dict(draft=s["draft"] | {"summary": "Two."}))
        self.assertGreater(second["rev"], first["rev"])
        self.assertEqual(
            call(c, f"{root}/page?rev={first['rev']}"), {"rev": second["rev"]}
        )
        sure = call(c, f"{root}/page?rev={second['rev']}")
        self.assertTrue(all(f["ok"] for f in sure["files"]), sure["files"])
        self.assertIn("Two.", [f["value"] for f in sure["proof"]["pages"][0]["fields"]])
        # Downloading what is on the page already isn't a change.
        self.export(c, root, second["draft"], "pdf")
        self.assertEqual(call(c, root)["rev"], second["rev"])

    def test_an_edit_during_the_confirmation_wins(self):
        c = client()
        root, s = draft(c)
        first = call(c, root + "/edit", dict(draft=s["draft"] | {"summary": "One."}))
        real = render.respace

        def meanwhile(*args):
            # LibreOffice is still busy with "One." when the next change comes in.
            with patch.object(render, "respace", real):
                call(c, root + "/edit", dict(draft=s["draft"] | {"summary": "Two."}))
            return real(*args)

        with patch.object(render, "respace", meanwhile):
            late = call(c, f"{root}/page?rev={first['rev']}")
        self.assertEqual(set(late), {"rev"})
        now = call(c, root)
        self.assertEqual((now["draft"]["summary"], now["rev"]), ("Two.", late["rev"]))

    def test_overflow_is_explained_and_fixed(self):
        c = client()
        root, s = draft(c)
        d = copy.deepcopy(s["draft"])
        for e in d["entries"]:
            e["bullets"] = [
                f"Bullet {i}: "
                + "detailed technical work with databases and backend services " * 3
                for i in range(8)
            ]
        s = call(c, root + "/edit", dict(draft=d))
        self.assertGreater(s["proof"]["count"], 1)
        for kind in ("pdf", "docx"):
            call(c, root + "/edit", dict(draft=d, action=kind), 409)
        s = call(c, root + "/edit", dict(draft=d, action="fit"))
        self.assertEqual(s["proof"]["count"], 1)
        self.assertTrue(s["dropped"])
        self.assertTrue(all(e["bullets"] for e in s["draft"]["entries"]))

    def test_characters_survive(self):
        c = client()
        root, s = draft(c)
        d = s["draft"] | {
            "summary": "Saved 12% – measured across two years • cut cost → by half"
        }
        text = (
            PdfReader(io.BytesIO(self.export(c, root, d, "pdf")))
            .pages[0]
            .extract_text()
        )
        self.assertIn("12% – measured", text)

    @unittest.skipUnless(
        __import__("os").path.exists("/Applications/LibreOffice.app")
        or __import__("shutil").which("soffice"),
        "needs LibreOffice",
    )
    def test_word_and_pdf_agree(self):
        c = client()
        with patch.dict("os.environ", SOFFICE=""):
            root, s = draft(c)
            self.assertEqual(s["proof"]["engine"], "LibreOffice")
            self.assertEqual(s["proof"]["count"], 1)
            self.assertTrue(
                all(f["ok"] for f in s["report"]["files"]), s["report"]["files"]
            )
            # An edit shows at once, on a page that LibreOffice then confirms.
            d = s["draft"] | {"summary": "Changed, and " * 9 + "seen right away."}
            fast = call(c, root + "/edit", dict(draft=d))
            self.assertTrue(fast["proof"]["quick"])
            sure = call(c, f"{root}/page?rev={fast['rev']}")["proof"]
            self.assertEqual(sure["engine"], "LibreOffice")
            self.assertEqual(sure["count"], fast["proof"]["count"])
            self.assertLessEqual(abs(sure["filled"] - fast["proof"]["filled"]), 1)
            place = lambda p: {
                f["path"]: f["rect"][:2] for f in p["pages"][0]["fields"]
            }
            for path, at in place(sure).items():
                for a, b in zip(at, place(fast["proof"])[path]):
                    self.assertLess(abs(a - b), 0.4, path)


if __name__ == "__main__":
    unittest.main()
