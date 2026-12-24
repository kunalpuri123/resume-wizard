"""The agents and the checks around them. A scripted AI lies on purpose, so these tests prove that
false claims don't reach the page, whatever a model returns."""

import ast, json, threading, unittest, uuid
from unittest.mock import patch
from .setup import WORK, call, choice, client, done, member, skills, start, store
import httpx
from fastapi import HTTPException
from backend import agents, evidence, flow, llm, log, models, prompts, text
from backend.models import Claim, Rewrites

need = lambda phrase, weight="must", kind="skill", also=(): dict(
    phrase=phrase, also=list(also), kind=kind, weight=weight
)
LIES = {
    "number": "Cut search latency by 83% with a cache.",
    "tool": "Moved the service to Kubernetes and Kafka for scale.",
    "team": "Led a team of senior engineers through the whole rebuild.",
    "sly": "Shipped it to enterprise clients around the world.",
}


class Liar:
    """Answers every agent. Knows the truth, but doesn't always tell it."""

    def __init__(self, stubborn=True):
        self.stubborn, self.asked = stubborn, []

    def __call__(
        self, tid, stage, job, role, instruction, data, schema, validate=lambda x: x
    ):
        self.asked.append(job if schema is not Rewrites else "rewrite")
        answer = getattr(self, schema.__name__)(data, job)
        try:
            return validate(schema.model_validate_json(json.dumps(answer), strict=True))
        except ValueError as e:
            # The real one asks again and gives up after three bad answers.
            raise HTTPException(422, str(e)) from None

    def JobAd(self, data, job):
        return dict(
            job_title="Chief Wizard",
            role="Backend Engineer",
            seniority="",
            location="",
            needs=[need(x) for x in ("Python", "FastAPI", "Docker", "Redis")]
            + [need("Kafka", "nice"), need("Blockchain")],
        )

    def Matches(self, data, job):
        return dict(
            projects=[
                dict(
                    project=p["id"],
                    proofs=[
                        dict(
                            need="N5",
                            strength="direct",
                            quote="streams every event through Kafka",
                        )
                    ],
                )
                for p in data["projects"]
            ]
        )

    def Selected(self, data, job):
        # Picks badly on purpose: too many work projects.
        work = [p["id"] for p in data["projects"] if p["kind"] == "work"]
        return dict(chosen=[dict(id=i, reason="Because.") for i in work[:4]])

    def Plan(self, data, job):
        return dict(
            keywords=[dict(need="N1", project="P1", say="Python", use="core")],
            projects=[
                dict(project=k, angle="", bullets=3) for k in data["facts"] if k != "ME"
            ],
        )

    def Written(self, data, job):
        lies = list(LIES.values())
        return dict(
            summary=dict(
                text="AI engineer who builds Python and FastAPI services.",
                proof=["Python"],
            ),
            projects=[
                dict(
                    project=k,
                    bullets=[
                        dict(text=f["what"], proof=[f["what"]]),
                        dict(text=lies[i % 4], proof=["made up"]),
                    ],
                )
                for i, (k, f) in enumerate(
                    x for x in data["facts"].items() if x[0] != "ME"
                )
            ],
            skills=[
                dict(name="Main", items=["Python", "FastAPI", "Quantum computing"])
            ],
        )

    def Review(self, data, job):
        def judge(t):
            bad = "Led a team" in t or (
                job == "second check" and "enterprise clients" in t
            )
            # Every other lie in the scripted draft is for the code checks to catch.
            return dict(
                claims=[dict(says=t.split()[0], quote="")],
                verdict="unsupported" if bad else "ok",
                problem=t if bad else "",
                fix="",
            )

        return dict(lines=[dict(id=x["id"]) | judge(x["text"]) for x in data["lines"]])

    def Style(self, data, job):
        return dict(
            lines=[dict(id=x["id"], reads="ok", better="") for x in data["lines"]]
        )

    def Rewrites(self, data, job):
        facts = data["facts"]
        truth = lambda x: (
            f"Engineer with {facts['ME']['experience'].split(' of ')[0]} of experience."
            if x["id"] == "S"
            else facts[x["project"]]["result"]
        )
        return dict(
            lines=[
                dict(
                    id=x["id"], text=x["text"] if self.stubborn else truth(x), proof=[]
                )
                for x in data["fix_these"]
            ]
        )

    def Suggestions(self, data, job):
        return dict(
            patches=[
                dict(
                    path="/summary", value="Python engineer who builds search services."
                ),
                dict(path="/entries/0/bullets/0", value=LIES["number"]),
                dict(path="/entries/1/bullets/0", value=LIES["team"]),
                dict(path="/nowhere", value="x"),
            ],
            message="Done.",
        )


class OneByOne:
    """Stands in for a thread pool when the order of the answers matters."""

    __init__ = lambda self, *_: None
    __enter__ = lambda self: self
    __exit__ = lambda self, *_: None
    map = staticmethod(lambda work, items: [work(x) for x in items])


def with_ai(ai):
    return patch.multiple(llm, key="test", ask=ai)


class LyingAI(unittest.TestCase):
    def build(self, ai, mode="guided"):
        with with_ai(ai):
            c = client()
            root, s = start(c, mode=mode)
            if mode == "guided":
                s = done(c, call(c, root + "/skills", skills(s)))
                s = done(c, call(c, root + "/projects", choice("draft", s["picks"])))
        self.assertFalse(s["problem"])
        return c, root, s

    def test_no_lie_reaches_the_page(self):
        for mode in ("guided", "instant"):
            for stubborn in (True, False):
                with self.subTest(mode=mode, stubborn=stubborn):
                    ai = Liar(stubborn)
                    _, _, s = self.build(ai, mode)
                    page = json.dumps([s["draft"], s["spare"]])
                    for lie in LIES.values():
                        self.assertNotIn(lie, page)
                    self.assertNotIn("Quantum", page)
                    self.assertEqual(s["proof"]["count"], 1)
                    self.assertTrue(all(e["bullets"] for e in s["draft"]["entries"]))
                    self.assertIn("second check", ai.asked)
                    fixed = [x for x in s["report"]["lines"] if x["how"] != "checked"]
                    self.assertTrue(all(x["was"] and x["why"] for x in fixed))
                    self.assertTrue(fixed or s["report"]["removed"])

    def test_a_reviewer_that_says_ok_without_proof_is_overruled(self):
        facts = "Cut search time from 900 ms to 200 ms with Redis."
        for says, quote, fine in (
            ("Cut search time to 200 ms", "from 900 ms to 200 ms", True),
            ("search time with Redis", "Cut search time ... with Redis", True),
            ("for high-traffic shops", "", False),
            ("for high-traffic shops", "serves high-traffic shops", False),
            ("saved 200 hours", "Cut search time", False),
        ):
            claim = Claim(says=says, quote=quote)
            self.assertEqual(agents.proves(claim, facts), fine, says)

        class Lazy(Liar):
            def Review(self, data, job):
                says = "shipped to enterprise clients"
                return dict(
                    lines=[
                        dict(
                            id=x["id"],
                            claims=[
                                dict(
                                    says=says,
                                    quote="" if "enterprise" in x["text"] else "Python",
                                )
                            ],
                            verdict="ok",
                            problem="",
                            fix="",
                        )
                        for x in data["lines"]
                    ]
                )

        _, _, s = self.build(Lazy())
        self.assertNotIn(LIES["sly"], json.dumps([s["draft"], s["spare"]]))

    def test_no_project_says_the_same_thing_twice(self):
        class Echo(Liar):
            def Written(self, data, job):
                w = super().Written(data, job)
                for p in w["projects"]:
                    what = data["facts"][p["project"]]["what"]
                    p["bullets"][1] = dict(text="Also " + what.lower(), proof=[])
                return w

        _, _, s = self.build(Echo())
        for e in s["draft"]["entries"]:
            self.assertEqual(len(e["bullets"]), 1)
        self.assertIn("repeats", s["report"]["removed"][0]["why"])

    def test_the_selector_decides_within_the_rules(self):
        class Picky(Liar):
            def Selected(self, data, job):
                self.seen = data["projects"]
                last = [p for p in data["projects"] if p["kind"] == "work"][-1]
                return dict(chosen=[dict(id=last["id"], reason="Shows Docker.")])

        with with_ai(Liar()):
            _, s = start(client(), mode="instant")
        # An answer that breaks the rules is ignored and code chooses instead.
        self.assertEqual(
            [p["project_type"] for p in s["picks"]].count("professional"), 3
        )
        ai = Picky()
        with with_ai(ai):
            c = client()
            root, s = start(c)
            s = done(c, call(c, root + "/skills", skills(s)))
            self.assertEqual([p["reason"] for p in s["picks"]], ["Shows Docker."])
            s = done(c, call(c, root + "/projects", choice("draft", s["picks"])))
        self.assertEqual([p["reason"] for p in s["picks"]], ["Shows Docker."])
        self.assertTrue(all("@" not in json.dumps(p) for p in ai.seen))

    def test_setting_projects_aside_can_be_undone(self):
        ai = Liar()
        with with_ai(ai):
            c = client()
            root, s = start(c)
            best = done(c, call(c, root + "/skills", skills(s)))
            ids = lambda s: [p["id"] for p in s["picks"]]
            others = done(
                c, call(c, root + "/projects", choice("repick", best["picks"]))
            )
            self.assertFalse(set(ids(others)) & set(ids(best)))
            self.assertEqual(set(others["excluded"]), set(ids(best)))
            asked = ai.asked.count("select")
            again = done(c, call(c, root + "/projects", choice("reset", [])))
        self.assertEqual((ids(again), again["excluded"]), (ids(best), []))
        self.assertEqual(ai.asked.count("select"), asked)

    def test_the_result_comes_first_and_every_bullet_says_something(self):
        class Upside(Liar):
            def Written(self, data, job):
                w = super().Written(data, job)
                for p in w["projects"]:
                    f = data["facts"][p["project"]]
                    tools = "Used " + ", ".join(f["tools"].split(", ")[:3]) + "."
                    p["bullets"] = [
                        dict(text=t, proof=[t])
                        for t in (f["what"], tools, f["result"])
                        if t
                    ]
                return w

        class Empty(Liar):
            def Written(self, data, job):
                w = super().Written(data, job)
                for p in w["projects"]:
                    p["bullets"] = [
                        dict(text=f"{verb} Python, FastAPI and Docker.", proof=[])
                        for verb in ("Used", "Worked with")
                    ]
                return w

        # Even a draft of nothing but tool lists never leaves a project without a line.
        _, _, s = self.build(Empty())
        self.assertTrue(all(e["bullets"] for e in s["draft"]["entries"]))
        _, _, s = self.build(Upside())
        numbered = 0
        for p, e in zip(s["picks"], s["draft"]["entries"]):
            amounts = text.numbers(p["impact"] or "")
            if amounts:
                numbered += 1
                self.assertTrue(amounts & text.numbers(e["bullets"][0]), e["bullets"])
            self.assertFalse([b for b in e["bullets"] if b.startswith("Used ")])
        self.assertTrue(numbered)
        whys = [x["why"] for x in s["report"]["removed"]]
        self.assertIn("it only lists tools", whys)

    def test_the_same_ad_gives_the_same_projects(self):
        ad = "Backend Engineer\nRequired skills: Python, FastAPI, Docker, Redis, Kafka and nothing else."
        ai = Liar()
        with with_ai(ai):
            c = client()
            picks = []
            for _ in range(2):
                root, s = start(c, jd=ad)
                s = done(c, call(c, root + "/skills", skills(s)))
                picks.append([p["id"] for p in s["picks"]])
        self.assertEqual(picks[0], picks[1])
        # An ad is read twice, so less is missed, but only the first time.
        self.assertEqual([ai.asked.count(j) for j in ("read", "match")], [2, 1])
        # What simple rules made of an ad is not good enough once there is an AI.
        start(client(), jd=ad + " Really.")
        with with_ai(ai):
            start(client(), jd=ad + " Really.")
        self.assertEqual(ai.asked.count("read"), 4)
        # When the reader itself improves, old readings are done again.
        with with_ai(ai), patch.object(agents, "READING", "changed"):
            start(client(), jd=ad)
        self.assertEqual(ai.asked.count("read"), 6)

    def test_a_good_summary_survives_the_word_ai(self):
        _, _, s = self.build(Liar())
        self.assertEqual(
            s["draft"]["summary"], "AI engineer who builds Python and FastAPI services."
        )

    def test_project_names_are_accepted_in_place_of_codes(self):
        class Named(Liar):
            def Written(self, data, job):
                w = super().Written(data, job)
                for p in w["projects"]:
                    p["project"] = data["facts"][p["project"]]["name"]
                return w

        _, _, s = self.build(Named())
        self.assertEqual(s["step"], 3)

    def test_the_summary_is_never_blank(self):
        class Bad(Liar):
            def Written(self, data, job):
                return super().Written(data, job) | dict(
                    summary=dict(text=LIES["team"], proof=[])
                )

        _, _, s = self.build(Bad())
        self.assertNotIn("Led a team", s["draft"]["summary"])
        # Facts only: the job title, the years from the job dates and the tools. No results:
        # the bullets give those.
        self.assertRegex(
            s["draft"]["summary"], r"^\w+ Engineer with \d\+? years of experience\."
        )
        self.assertEqual(len(text.numbers(s["draft"]["summary"])), 1)

    def test_requirements_and_proof_must_be_real(self):
        with with_ai(Liar()):
            c = client()
            root, s = start(c)
        self.assertNotIn("Blockchain", [n["phrase"] for n in s["needs"]])
        self.assertEqual(
            (s["job"]["title"], s["job"]["sure"]), ("Backend Engineer", False)
        )
        kafka = next(n for n in s["needs"] if n["phrase"] == "Kafka")
        self.assertEqual(kafka["shown"], [])

    def test_two_readings_become_one_list(self):
        class Forgets(Liar):
            def JobAd(self, data, job):
                # Each reading misses something, and words the same thing differently.
                self.turn = getattr(self, "turn", 0) + 1
                own = [need("secure coding", also=["unit testing"]), need("React")]
                more = ("secure coding practices", "React Native", "unit testing")
                rest = own if self.turn == 1 else [need(x) for x in more]
                return super().JobAd(data, job) | dict(needs=[need("Python"), *rest])

        ad = "Engineer\nPython, React, React Native, secure coding practices, unit testing."
        with with_ai(Forgets()), patch.object(agents, "ThreadPoolExecutor", OneByOne):
            _, s = start(client(), jd=ad)
        self.assertEqual(
            {n["phrase"] for n in s["needs"]},
            {"Python", "React", "React Native", "secure coding", "unit testing"},
        )

    def test_people_skills_are_shown_not_named_in_sentences(self):
        class Names(Liar):
            def Plan(self, data, job):
                words = [
                    dict(need=x["need"], project="P1", say=x["phrase"], use="core")
                    for x in data["provable"]
                ]
                return super().Plan(data, job) | dict(keywords=words)

        needs = [need("Redis"), need("mentoring", kind="people")]
        needs = [n | dict(id=n["phrase"], on=True) for n in needs]
        proofs = {n["id"]: dict(strength="direct", quote="x") for n in needs}
        pick = agents.seed["projects"][0] | dict(proofs=proofs, fit=50)
        s = dict(
            thread_id="t",
            job=dict(title="Lead"),
            needs=needs,
            confirmed=[],
            picks=[pick],
            template=agents.seed["template"],
        )
        with with_ai(Names()):
            plan = agents.plan(s)
        self.assertEqual([w["say"] for w in plan["core"]], ["Redis"])
        self.assertEqual([w["say"] for w in plan["background"]], ["mentoring"])

    def test_people_skills_in_the_ad_are_kept(self):
        class Leads(Liar):
            def JobAd(self, data, job):
                people = [
                    need(x, kind="people") for x in ("communication", "mentoring")
                ]
                rest = [need(x) for x in ("Python", "software engineering", "AI tool")]
                return super().JobAd(data, job) | dict(needs=rest + people)

        ad = "Team Lead\nPython, software engineering, an AI tool, mentoring and communication."
        with with_ai(Leads()):
            _, s = start(client(), jd=ad)
        # "software engineering" says nothing, but a people skill the ad names counts.
        self.assertEqual(
            {n["phrase"]: n["kind"] for n in s["needs"]},
            {"Python": "skill", "communication": "people", "mentoring": "people"},
        )

    def test_the_editor_shows_what_hiring_software_sees(self):
        _, _, s = self.build(Liar(False))
        ats = s["ats"]
        self.assertEqual((ats["title"], ats["titled"]), ("Backend Engineer", True))
        self.assertTrue(ats["located"])
        self.assertGreater(ats["words"], 150)
        # A title we only suggested isn't something the ad asks for.
        s = flow.store.load_resume(s["id"])
        s["job"]["title"] = "Cloud wizard"
        self.assertEqual(flow.view(s)["ats"]["title"], "")
        self.assertGreater(ats["score"], 0)

    def test_copilot_holds_back_what_it_cannot_prove(self):
        c, root, s = self.build(Liar(False))
        with with_ai(Liar(False)):
            r = call(
                c,
                root + "/edit",
                dict(draft=s["draft"], action="ask", request="Make it better"),
            )
        self.assertEqual([p["path"] for p in r["patches"]], ["/summary"])
        self.assertIn("held back 2", r["message"])

    def test_lines_you_write_can_be_checked(self):
        c, root, s = self.build(Liar(False))
        d = s["draft"]
        d["entries"][0]["bullets"][0] = LIES["team"]
        with with_ai(Liar()):
            s = call(c, root + "/edit", dict(draft=d, action="check"))
        mine = next(x for x in s["report"]["lines"] if x["text"] == LIES["team"])
        self.assertEqual(mine["how"], "flagged")
        self.assertIn(LIES["team"], str(s["draft"]))

    def test_a_stopped_run_waits_for_the_person(self):
        class Tired(Liar):
            down = True

            def __call__(self, tid, stage, job, *rest, **more):
                if self.down and job == "write" and tid not in llm.light:
                    why = {"anthropic/claude-opus-5.6": "too many requests at once"}
                    raise llm.Unavailable(why, True)
                return super().__call__(tid, stage, job, *rest, **more)

        ai = Tired(False)
        with with_ai(ai), patch.object(flow, "QUICK", 5):
            c = client()
            root, s = start(c)
            s = done(c, call(c, root + "/skills", skills(s)))
            s = done(c, call(c, root + "/projects", choice("draft", s["picks"])))
            self.assertIn("Claude Opus 5.6", s["problem"])
            self.assertIn("too many requests", s["problem"])
            self.assertTrue(s["lighter"])
            planned = ai.asked.count("plan")
            # Trying again doesn't quietly lower the bar.
            s = done(c, call(c, root + "/retry", {}))
            self.assertTrue(s["problem"] and "draft" not in s)
            s = done(c, call(c, root + "/retry", {"light": True}))
            self.assertEqual((s["step"], s["problem"], s["lighter"]), (3, "", False))
            self.assertEqual(ai.asked.count("plan"), planned)
            # The choice holds for one run only.
            s = done(c, call(c, root + "/projects", choice("draft", s["picks"])))
            self.assertTrue(s["problem"])
            ai.down = False
            s = done(c, call(c, root + "/retry", {}))
        self.assertEqual((s["step"], s["problem"]), (3, ""))

    def test_a_restart_in_the_middle_can_be_continued(self):
        c, root, s = self.build(Liar(False))
        saved = flow.store.load_resume(s["id"])
        flow.store.save_resume(saved | {"todo": "plan", "status": "drafting"})
        self.assertIn("interrupted", call(c, root)["problem"])
        with with_ai(Liar(False)):
            s = done(c, call(c, root + "/retry", {}))
        self.assertEqual((s["status"], s["problem"]), ("hitl_3", ""))


class WhoDecides(unittest.TestCase):
    """Ultra-instant: the agents decide everything. HITL: the person does. It can change midway."""

    class Waits(Liar):
        """Stops at one job until it is let go, so there is time to flip the switch."""

        def __init__(self, at):
            super().__init__(False)
            self.at, self.there, self.go = at, threading.Event(), threading.Event()

        def __call__(self, tid, stage, job, *rest, **more):
            if job == self.at:
                self.there.set()
                self.go.wait(10)
            return super().__call__(tid, stage, job, *rest, **more)

    def flip(self, at, begin, to):
        ai, c = self.Waits(at), client()
        with with_ai(ai), patch.object(flow, "QUICK", 0.02):
            jd = f"Backend Engineer\nRequired skills: Python, FastAPI, Docker, Redis. Preferred: Kubernetes, Kafka.\nRef {uuid.uuid4().hex[:8]}"
            body = dict(
                profile_id=agents.seed["template"]["id"], raw_jd_text=jd, mode=begin
            )
            s = call(c, "sessions", body)
            root = "sessions/" + s["id"]
            self.assertTrue(ai.there.wait(10))
            s = call(c, root + "/mode", {"mode": to})
            self.assertEqual((s["running"], s["mode"]), (True, to))
            ai.go.set()
            s = done(c, call(c, root))
        self.assertFalse(s["problem"])
        self.assertEqual(s["mode"], to)
        return s, ai

    def test_taking_over_while_the_agents_work(self):
        for at, step in (("read", 1), ("match", 1), ("select", 2)):
            with self.subTest(at):
                s, ai = self.flip(at, "instant", "guided")
                self.assertEqual((s["step"], "write" in ai.asked), (step, False))

    def test_letting_the_agents_carry_on(self):
        for at in ("read", "match"):
            with self.subTest(at):
                s, ai = self.flip(at, "guided", "instant")
                self.assertEqual((s["step"], s["status"]), (3, "hitl_3"))
                # When the agents decide, three drafts compete.
                self.assertEqual(ai.asked.count("write"), 3)

    def test_handing_over_keeps_what_the_person_decided(self):
        with with_ai(Liar(False)):
            c = client()
            root, s = start(c)
            body = skills(
                s, ["Kubernetes"], mode="instant", job_title="Platform Engineer"
            )
            asked = next((n for n in s["needs"] if n["phrase"] == "Docker"), None)
            body["needs"] = [n | {"on": n["id"] != asked["id"]} for n in body["needs"]]
            s = done(c, call(c, root + "/skills", body))
        self.assertEqual((s["step"], s["mode"]), (3, "instant"))
        self.assertEqual(s["job"]["title"], "Platform Engineer")
        self.assertFalse(next(n for n in s["needs"] if n["id"] == asked["id"])["on"])

    def test_asking_for_other_projects_always_stops_there(self):
        with with_ai(Liar(False)):
            c = client()
            root, s = start(c, mode="instant")
            s = done(
                c,
                call(
                    c, root + "/projects", choice("repick", s["picks"], mode="instant")
                ),
            )
            self.assertEqual(s["status"], "hitl_2")
            # The finished page keeps its own projects while others are being chosen.
            made = [e["id"] for e in s["draft"]["entries"]]
            self.assertNotEqual(made, [p["id"] for p in s["picks"]])
            titles = {f["value"] for f in s["proof"]["pages"][0]["fields"]}
            self.assertTrue(
                {e["title"] for e in s["draft"]["entries"] if e["title"] in titles}
            )
            s = call(
                c,
                root + "/edit",
                dict(draft=s["draft"] | {"summary": "Still editable."}),
            )
            self.assertEqual([e["id"] for e in s["draft"]["entries"]], made)
            self.assertNotEqual(made, [p["id"] for p in s["picks"]])

    def test_the_switch_alone_starts_nothing(self):
        ai = Liar(False)
        with with_ai(ai):
            c = client()
            root, s = start(c)
            asked = len(ai.asked)
            s = call(c, root + "/mode", {"mode": "instant"})
            self.assertEqual(
                (s["mode"], s["step"], s["running"]), ("instant", 1, False)
            )
            self.assertEqual(call(c, root)["mode"], "instant")
        self.assertEqual(len(ai.asked), asked)
        call(c, root + "/mode", {"mode": "nonsense"}, 422)


class Prompts(unittest.TestCase):
    def test_every_prompt_is_in_one_file(self):
        source = ast.parse((agents.store.ROOT / "backend/agents.py").read_text())
        asked = [
            c
            for c in ast.walk(source)
            if isinstance(c, ast.Call) and ast.unparse(c.func) == "llm.ask"
        ]
        self.assertGreater(len(asked), 8)
        for c in asked:
            for part in c.args[3:5]:
                self.assertIn("prompts.", ast.unparse(part))
        self.assertIn("{summary}", prompts.FIX)
        texts = {
            k: v for k, v in vars(prompts).items() if k.isupper() and k != "TWISTS"
        }
        self.assertFalse([k for k, v in texts.items() if len(v) < 40])

    def test_a_changed_prompt_reads_the_ad_again(self):
        code = (agents.store.ROOT / "backend/agents.py").read_text()
        self.assertIn('READING = hashlib.sha1(f"{prompts.READ}{prompts.MATCH}"', code)


class Rules(unittest.TestCase):
    def test_same_thing_different_words(self):
        for a, b in (
            ("Built LLMs", "LLM"),
            ("large language models", "LLMs"),
            ("Node.js", "Node"),
            ("k8s", "Kubernetes"),
            ("role-based permissions", "RBAC"),
            ("cloud technologies", "cloud technology"),
            ("Services in Go", "Go"),
            ("Runs unit tests", "unit testing"),
            ("test automation", "automated testing"),
        ):
            self.assertTrue(text.includes(a, b), (a, b))
        for a, b in (
            ("JavaScript", "Java"),
            ("go to market", "Go"),
            ("the rest", "REST"),
            ("C++", "C"),
        ):
            self.assertFalse(text.includes(a, b), (a, b))

    def test_code_catches_numbers_and_tools(self):
        facts = "Cut latency from 900 ms to 200 ms for 40,000 users with Redis and planning steps."
        vocab = ["Redis", "Kubernetes", "Planning", "AWS Lambda"]
        for line in (
            "Cut latency to 200 ms",
            "Served 40K users with Redis",
            "Used planning to cut latency",
        ):
            self.assertFalse(evidence.untrue(line, facts, vocab), line)
        for line in (
            "Cut latency by 90%",
            "Runs on Kubernetes",
            "Deployed on AWS Lambda",
            "See https://x.y",
        ):
            self.assertTrue(evidence.untrue(line, facts, vocab), line)

    def test_score_is_out_of_100_and_required_skills_count_most(self):
        needs = [
            need(f"T{i}", w) | dict(id=f"N{i}", on=True)
            for i, w in enumerate(["must"] * 6 + ["nice"] * 9)
        ]
        yes = lambda *ids: {i: dict(strength="direct", quote="x") for i in ids}
        self.assertEqual(evidence.fit(yes(*(f"N{i}" for i in range(6))), needs), 100)
        self.assertEqual(evidence.fit(yes("N0", "N1", "N2"), needs), 50)
        self.assertGreater(
            evidence.fit(yes("N0"), needs), evidence.fit(yes("N8", "N9"), needs)
        )
        self.assertEqual(evidence.fit({}, needs), 0)

    def test_the_team_covers_the_job_not_the_same_skill_three_times(self):
        needs = [
            need(x) | dict(id=x, on=True) for x in ("agents", "rag", "python", "docker")
        ]
        option = lambda id, *shows, kind="professional": dict(
            id=id,
            kind=kind,
            proofs={n: dict(strength="direct", quote="x") for n in shows},
            fit=evidence.fit({n: dict(strength="direct") for n in shows}, needs),
            result=True,
        )
        options = [
            option("a", "agents", "python", "docker"),
            option("b", "agents", "python", "docker"),
            option("c", "agents", "python", "docker"),
            option("d", "agents", "python", "docker"),
            option("rag", "rag"),
        ]
        self.assertIn("rag", evidence.team(options, needs))
        self.assertEqual(evidence.team([option("z")], needs), [])

    def test_skills_are_cut_to_size_with_required_ones_kept(self):
        needs = [
            need(f"Skill {i}", "must" if i > 60 else "nice")
            | dict(id=f"N{i}", on=True, also=[])
            for i in range(70)
        ]
        s = dict(
            needs=needs,
            confirmed=[n["id"] for n in needs],
            picks=[],
            template=dict(base_skills={"Old": ["Solidity"]}),
        )
        groups = agents.tidy_skills(
            s,
            [
                dict(
                    name="All",
                    items=[n["phrase"] for n in needs] + ["Skill 3", "Made up"],
                )
            ],
        )
        items = [x for g in groups for x in g["items"]]
        self.assertLess(len(", ".join(items)), 780)
        self.assertEqual(len(items), len(set(items)))
        self.assertTrue({f"Skill {i}" for i in range(61, 70)} <= set(items))
        self.assertNotIn("Made up", items)

    def test_stiff_writing_is_noticed(self):
        found = evidence.stiff(
            [
                ("1", "Leveraged Redis to go fast"),
                ("2", "Built a cache"),
                ("3", "Built a queue — quickly"),
                ("4", "Moved jobs to a queue"),
                ("5", "Added caching, in a project that uses Redis"),
                ("6", "Saved time by building a tool"),
                ("7", "Saved money by building a bot"),
                ("8", "Saved both by building an app"),
            ]
        )
        self.assertEqual(set(found), {"1", "3", "5", "7", "8"})
        self.assertIn("by building", found["8"])
        long = "Moved " + "one more thing to another place " * 7
        self.assertIn("split it", evidence.stiff([("1", long)])["1"])

    def test_what_code_sees_as_weak(self):
        pick = lambda kind, result: dict(
            project_name="Search",
            project_type=kind,
            tech_stack=["Redis"],
            description="d",
            impact=result,
            company_name="A",
            role_title="B",
            start_date="Jan 2020",
            end_date="Dec 2022",
        )
        s = dict(
            job=dict(title="Software Engineer - AI", sure=True),
            raw_jd_text="Join us as a Software Engineer - AI in Pune.",
            needs=[],
            picks=[pick("professional", "Cut time by 40%."), pick("personal", None)],
            template=dict(base_skills={}),
        )
        line = lambda id, words: dict(id=id, project=id.split(".")[0], text=words)
        good = "Software Engineer - AI with 3 years of experience who builds search."
        found = lambda *lines: flow.flaws(s, list(lines))
        full = line(
            "P1.1", "Cut time by 40% " + "with a cache that people use daily " * 2
        )
        # The dash in the ad's own title is fine, and a short line is fine in a personal project.
        short = line("P2.1", "Wrote a small tool.")
        self.assertEqual(found(line("S", good), full, short), {})
        repeated = found(line("S", good + " Cut time by 40%."), full)
        self.assertIn("leave results", repeated["S"])
        self.assertIn("3 years", found(line("S", "Engineer who builds."), full)["S"])
        self.assertIn("thin", found(line("P1.1", "Cut time by 40%."))["P1.1"])

    def test_one_everyday_word_is_not_proof_of_a_practice(self):
        needs = [
            need("budgets", kind="practice") | dict(id="b", on=True),
            need("code reviews", kind="practice") | dict(id="c", on=True),
            need("Redis") | dict(id="r", on=True),
        ]
        words = "A token budget stops runaway loops. Does code reviews. Redis cache."
        found = {k: v["strength"] for k, v in evidence.literal(needs, words).items()}
        self.assertEqual(found, {"b": "related", "c": "direct", "r": "direct"})
        # On the page the word itself is what counts, as it does for a scanner.
        page = dict(summary="Mentoring two engineers.", skills=[], entries=[])
        asked = [need("mentoring", kind="people") | dict(id="m", on=True)]
        self.assertEqual(evidence.coverage(asked, page, [], {})[0]["place"], "sentence")

    def test_generic_endings_do_not_hide_a_match(self):
        phrases = [
            "LLM evaluation frameworks",
            "RAG architectures",
            "vector stores",
            "observability platforms",
        ]
        needs = [need(p) | dict(id=p, on=True) for p in phrases]
        text = "LLM evaluation suite with RAG and vector search"
        found = {k: v["strength"] for k, v in evidence.literal(needs, text).items()}
        self.assertEqual(found, dict(zip(phrases[:3], ("direct", "direct", "related"))))

    def test_repeated_points(self):
        one = "Designed a coding agent that plans repository edits and revises patches from test failures."
        two = "Built a coding agent that plans a fix, edits the repository, runs tests in Docker and revises its patch from the failures."
        self.assertTrue(evidence.alike(one, two))
        self.assertFalse(
            evidence.alike(one, "Solved 34 of 50 benchmark issues with step limits.")
        )

    def test_a_result_belongs_to_the_whole_project(self):
        suite = "Created an evaluation suite that scores runs with calibrated judges and traces every run. Caught 31 regressions before release by gating pull requests on scores, and halved average debugging time."
        team = "Added a verification agent that rejects claims without a source, bringing accuracy to 95% on 80 questions."
        for facts, line, fine in (
            (
                suite,
                "Halved average debugging time by building an evaluation suite that traces every run.",
                True,
            ),
            (
                suite,
                "Caught 31 regressions before release by gating pull requests on scores.",
                True,
            ),
            (suite, "Caught 31 regressions and halved average debugging time.", True),
            (
                suite,
                "Caught 31 regressions by gating pull requests on scores, which halved average debugging time.",
                False,
            ),
            (suite, "Halved average debugging time by tracing every run.", False),
            (suite, "Traced every run, halving average debugging time.", False),
            (
                team,
                "Raised accuracy to 95% by adding a verification agent that rejects bad claims.",
                True,
            ),
            (team, "Raised accuracy to 95% by asking three models at once.", False),
        ):
            self.assertEqual(not evidence.untrue(line, facts, []), fine, line)

    def test_a_list_of_tools_is_not_a_bullet(self):
        tools = "Python FastAPI PostgreSQL Redis Langfuse LangGraph".split()
        for line, empty in (
            ("Used FastAPI, PostgreSQL, and Redis.", True),
            ("Built the service in Python with FastAPI and Redis.", True),
            ("Stored checkpoints in PostgreSQL so refunds survive restarts.", False),
            ("Traced every run with Langfuse and LangGraph.", False),
        ):
            self.assertEqual(evidence.only_tools(line, tools), empty, line)

    def test_years_come_from_the_job_dates(self):
        job = lambda a, b, **more: (
            dict(
                project_type="professional",
                company_name="A",
                role_title="B",
                start_date=a,
                end_date=b,
            )
            | more
        )
        for picks, years in (
            ([job("Jan 2020", "Dec 2021"), job("Jan 2022", "Dec 2022")], "3 years"),
            # Two projects in the same months count once.
            ([job("Jan 2020", "Mar 2022"), job("Jan 2021", "Dec 2021")], "2+ years"),
            ([job("2019", "2021")], "2 years"),
            ([job("Jan 2020", "Jun 2020")], ""),
            ([job("", "")], ""),
            ([job("Jan 2020", "Dec 2021", company_name="", role_title="")], ""),
        ):
            self.assertEqual(evidence.experience(picks), years)
        self.assertIn("year", evidence.experience([job("Jan 2015", "Present")]))

    def test_a_project_proves_the_skills_it_plainly_shows(self):
        needs = [
            need(x) | dict(id=x, on=True)
            for x in ("Generative AI", "NoSQL", "Kubernetes")
        ]
        proof = lambda how: dict(strength=how, quote="x")
        pick = dict(
            project_name="Bot",
            tech_stack=["MongoDB"],
            proofs={"Generative AI": proof("direct"), "Kubernetes": proof("related")},
        )
        s = dict(needs=needs, picks=[pick], template=dict(base_skills={}))
        self.assertEqual(agents.allowed_skills(s), ["Generative AI", "MongoDB"])
        # So does another project of their own that isn't on this resume.
        own = agents.allowed_skills(s | {"own": ["NoSQL"]})
        self.assertEqual(own, ["Generative AI", "NoSQL", "MongoDB"])
        self.assertEqual(agents.shown_words(s, "P1"), "Generative AI")
        self.assertEqual(agents.shown_words(s, "P2"), "")

    def test_people_skills_get_their_own_group(self):
        asked = "mentoring|stakeholder management|solution design|unit testing".split(
            "|"
        )
        needs = [
            need(x, kind="people" if i < 2 else "practice") | dict(id=f"N{i}", on=True)
            for i, x in enumerate(asked)
        ]
        s = dict(
            needs=needs,
            confirmed=[n["id"] for n in needs],
            picks=[],
            template=dict(base_skills={"Languages": ["Python"]}),
        )
        found = agents.tidy_skills(s, [dict(name="Languages", items=["Python"])])
        self.assertEqual(
            {g["name"]: g["items"] for g in found},
            {
                "Languages": ["Python"],
                "Engineering Practices": ["Solution design", "Unit testing"],
                "Leadership and Teamwork": ["Mentoring", "Stakeholder management"],
            },
        )
        self.assertEqual(found[-1]["name"], "Leadership and Teamwork")
        # Both ways: a practice doesn't stay with the people skills, but an unusual people skill does.
        s["template"]["base_skills"]["People"] = ["Knowledge sharing"]
        names = ["Unit testing", "Knowledge sharing", "Mentoring"]
        mixed = [dict(name="Leadership and Teamwork", items=names)]
        found = {g["name"]: g["items"] for g in agents.tidy_skills(s, mixed)}
        self.assertEqual(
            set(found["Leadership and Teamwork"]),
            {"Knowledge sharing", "Mentoring", "Stakeholder management"},
        )
        self.assertIn("Unit testing", found["Engineering Practices"])

    def test_numbers_in_words_and_digits_agree(self):
        facts = "Trained three teams. Cut time by 40% for 40,000 users. One gateway."
        for line in ("Trained 3 teams", "Trained three teams", "Served 40K users"):
            self.assertFalse(evidence.untrue(line, facts, []), line)
        for line in ("Trained 4 teams", "Trained five teams", "Cut time by 30%"):
            self.assertTrue(evidence.untrue(line, facts, []), line)

    def test_a_full_page_keeps_the_lines_with_the_employers_words(self):
        line = "Did a useful thing for the people who use the product every single day"
        pick = lambda kind: dict(
            project_name="P",
            project_type=kind,
            fit=50,
            company_name="A",
            role_title="B",
        )
        s = dict(
            needs=[need("Kafka") | dict(id="k", on=True)],
            picks=[pick("professional"), pick("personal")],
        )
        entry = lambda last: dict(bullets=[line, line + " again", last])
        draft = dict(entries=[entry("Moved events to Kafka"), entry("Wrote docs")])
        score = flow.worth(s)
        spare = {(i, n): score(draft, i, n) for i in (0, 1) for n in (1, 2)}
        # Kafka is only in the last work bullet, so that one outlives the one before it.
        self.assertGreater(spare[0, 2], spare[0, 1])
        self.assertEqual(min(spare, key=spare.get), (1, 2))
        # A people skill is told, not named, and the line that tells it stays as well.
        s["needs"] = [need("mentoring", kind="people") | dict(id="m", on=True)]
        proof = dict(strength="direct", quote="Mentored two junior engineers")
        s["picks"][0]["proofs"] = {"m": proof}
        told = "Mentored 2 junior engineers who now run the service"
        draft = dict(entries=[entry(told), entry("Wrote docs")])
        score = flow.worth(s)
        self.assertGreater(score(draft, 0, 2), score(draft, 0, 1))

    def test_skills_from_the_ad_share_one_style(self):
        s = dict(
            needs=[
                need("Stakeholder Management", kind="people"),
                need("engineering KPIs", kind="practice"),
                need("cloud technologies"),
                need("Spring Boot"),
            ],
            picks=[dict(tech_stack=["pgvector"])],
            template=dict(base_skills={"A": ["dbt"]}),
        )
        for given, shown in (
            ("Stakeholder Management", "Stakeholder management"),
            ("engineering KPIs", "Engineering KPIs"),
            ("cloud technologies", "Cloud technologies"),
            ("Spring Boot", "Spring Boot"),
            ("pgvector", "pgvector"),
            ("dbt", "dbt"),
        ):
            self.assertEqual(agents.capital(s, given), shown)

    def test_ats_match_counts_required_words_most(self):
        word = lambda weight, place="", kind="skill": dict(
            weight=weight, place=place, kind=kind
        )
        self.assertEqual(evidence.ats([word("must", "list"), word("nice")]), 75)
        self.assertEqual(evidence.ats([word("must", "list"), word("must")]), 50)
        # People skills count half, as they do in most scanners.
        people = [word("must", "sentence"), word("must", kind="people")]
        self.assertEqual(evidence.ats(people), 67)
        self.assertEqual(evidence.ats([]), 0)

    def test_skills_go_where_a_recruiter_looks(self):
        asked = ["consulting", "technical pre-sales", "MySQL", "TPUs", "Kubernetes"]
        needs = [need(x) | dict(id=f"N{i}", on=True) for i, x in enumerate(asked)]
        tools = "Python, Planning, Reflection, Multi-agent orchestration, Multi-agent systems, Langfuse, Pytest"
        s = dict(
            needs=needs,
            confirmed=[n["id"] for n in needs],
            picks=[dict(tech_stack=tools.split(", "))],
            template=dict(base_skills={}),
        )
        written = [
            dict(name="AI and Agents", items=tools.split(", ")[:5]),
            dict(
                name="Evaluation and Developer Tools",
                items=["Langfuse", "Pytest", "consulting"],
            ),
        ]
        found = {g["name"]: g["items"] for g in agents.tidy_skills(s, written)}
        self.assertEqual(
            found["Consulting and Domain"], ["Consulting", "Technical pre-sales"]
        )
        self.assertEqual(
            found["Evaluation and Developer Tools"], ["Langfuse", "Pytest"]
        )
        self.assertEqual(
            set(found["AI and Agents"]), {"TPUs", "Python", "Multi-agent orchestration"}
        )
        self.assertEqual(
            (found["Data"], found["Cloud and DevOps"]), (["MySQL"], ["Kubernetes"])
        )


class Log(unittest.TestCase):
    def test_it_tells_what_happened_and_nothing_private(self):
        class Broken(Liar):
            def Plan(self, data, job):
                raise RuntimeError("no such thing\nDETAIL: Ann Log, ann@example.org")

        ann, ann_id = member("Ann Log")
        p = call(ann, "projects", WORK)
        self.addCleanup(store.remove, "projects", p["id"])
        with with_ai(Broken()):
            root, s = start(ann, ann_id)
            s = done(ann, call(ann, root + "/skills", skills(s)))
            s = done(ann, call(ann, root + "/projects", choice("draft", s["picks"])))
        self.assertIn("failed", s["problem"])
        lines = call(ann, "log?id=" + s["id"])["lines"]
        whole = "\n".join(lines)
        for part in ("started from", "needs found", "stopped at", "RuntimeError"):
            self.assertIn(part, whole)
        every = "\n".join(call(client(), "log")["lines"])
        for secret in ("Ann Log", "ann@example.org", "Order search", "DETAIL"):
            self.assertNotIn(secret, every)
        self.assertEqual(
            log.safe("Bearer abc sk-or-v1-0123456789abcdef a@b.co done"),
            "[hidden] [hidden] [hidden] done",
        )


class Models(unittest.TestCase):
    """What happens when a model is busy, silent or out of quota."""

    def setUp(self):
        for memory in (llm._resting, llm._silences):
            memory.clear()
            self.addCleanup(memory.clear)

    def reply(self, status, **extra):
        if status != 200:
            return status, dict(error=extra)
        counts = dict(
            promptTokenCount=120,
            cachedContentTokenCount=20,
            candidatesTokenCount=30,
            thoughtsTokenCount=10,
        )
        return 200, dict(text=extra.get("text", '{"lines": []}'), usage=counts)

    def ask(self, *replies):
        self.models = []

        def post(url, *_):
            self.models.append(url.split("models/")[1].split(":")[0])
            r = replies[min(len(self.models), len(replies)) - 1]
            if isinstance(r, Exception):
                raise r
            return r

        with (
            patch.object(llm, "_call", post),
            patch.multiple(llm, key="k", GEMINI="k"),
            patch.object(llm.time, "sleep"),
        ):
            return llm.ask(self.tid, "Test", "write", "", "", {}, Rewrites)

    tid = ""

    def test_busy_then_fine(self):
        self.ask(self.reply(503), self.reply(200))
        self.assertEqual(self.models, [llm.WRITER, llm.WRITER])

    def test_a_silent_model_is_not_waited_for_twice(self):
        self.ask(httpx.ReadTimeout("slow"), self.reply(200))
        self.assertNotEqual(self.models[0], self.models[1])

    FULL = dict(
        details=[
            dict(
                violations=[
                    dict(quotaId="GenerateRequestsPerDayPerProjectPerModel-FreeTier")
                ]
            ),
            dict(retryDelay="60000s"),
        ]
    )

    def test_a_used_up_day_moves_on_and_is_remembered(self):
        self.ask(self.reply(429, **self.FULL), self.reply(200))
        self.ask(self.reply(200))
        self.assertNotEqual(self.models[0], llm.WRITER)

    def test_a_weaker_model_is_never_used_unasked(self):
        self.tid = str(uuid.uuid4())
        self.addCleanup(llm.light.discard, self.tid)
        full = self.reply(429, **self.FULL)
        with self.assertRaises(llm.Unavailable) as e:
            self.ask(full)
        self.assertEqual(set(self.models), set(llm.TRUSTED))
        self.assertIn("free requests are used up", e.exception.detail)
        self.assertTrue(e.exception.lighter)
        self.assertIn(self.tid[:8], "\n".join(log.tail(20, self.tid)))
        # Only once the person agrees, and then the report says who did the work.
        llm.light.add(self.tid)
        with patch.object(llm, "meter"):
            self.ask(self.reply(200))
        self.assertEqual(self.models, llm.LIGHTER[:1])
        self.assertEqual(llm.swaps(self.tid), llm.LIGHTER[:1])

    def test_a_bad_answer_is_asked_again(self):
        self.ask(self.reply(200, text="not json"), self.reply(200))
        self.assertEqual(len(self.models), 2)
        with self.assertRaises(HTTPException) as e:
            self.ask(self.reply(200, text="{}"))
        self.assertEqual((e.exception.status_code, len(self.models)), (422, 3))

    def test_streamed_answers_are_joined(self):
        lines = [
            'data: {"candidates": [{"content": {"parts": [{"text": "secret", "thought": true}]}}]}',
            "",
            'data: {"candidates": [{"content": {"parts": [{"text": "{\\"lines\\""}]}}]}',
            'data: {"candidates": [{"content": {"parts": [{"text": ": []}"}]}}], "usageMetadata": {"promptTokenCount": 7}}',
        ]
        transport = httpx.MockTransport(
            lambda r: httpx.Response(200, text="\n".join(lines))
        )
        with (
            patch.object(llm, "client", httpx.Client(transport=transport)),
            patch.multiple(llm, key="k", GEMINI="k"),
        ):
            self.assertEqual(
                llm.ask(None, "Test", "write", "", "", {}, Rewrites).lines, []
            )

    def router(self, *answers):
        """Ask through OpenRouter, with scripted replies."""
        self.sent = []

        def reply(request):
            self.sent.append(json.loads(request.content))
            status, body, *head = answers[min(len(self.sent), len(answers)) - 1]
            return httpx.Response(status, text=body, headers=head[0] if head else {})

        jobs = {"write": ("lab/first", "low")}
        with (
            patch.object(
                llm, "client", httpx.Client(transport=httpx.MockTransport(reply))
            ),
            patch.multiple(
                llm,
                key="k",
                ROUTER="k",
                GEMINI=None,
                JOBS=jobs,
                TRUSTED=["lab/first", "lab/second"],
                LIGHTER=[],
            ),
            patch.object(llm.time, "sleep"),
        ):
            return llm.ask(None, "Test", "write", "", "", {}, Rewrites)

    def stream(self, text):
        half = len(text) // 2
        parts = [
            dict(choices=[dict(delta=dict(content=t))])
            for t in (text[:half], text[half:])
        ]
        parts.append(
            dict(
                choices=[], usage=dict(prompt_tokens=5, completion_tokens=6, cost=0.01)
            )
        )
        lines = [": OPENROUTER PROCESSING"] + ["data: " + json.dumps(p) for p in parts]
        return 200, "\n\n".join([*lines, "data: [DONE]"])

    def test_openrouter(self):
        self.assertEqual(self.router(self.stream('{"lines": []}')).lines, [])
        sent = self.sent[0]
        self.assertEqual(
            (sent["model"], sent["provider"]["data_collection"]), ("lab/first", "deny")
        )
        shape = sent["response_format"]["json_schema"]["schema"]
        item = shape["properties"]["lines"]["items"]
        self.assertNotIn("$defs", shape)
        self.assertEqual(
            (item["required"], item["additionalProperties"]),
            (["id", "text", "proof"], False),
        )

    def test_every_answer_format_is_accepted_by_strict_providers(self):
        def closed(part):
            if isinstance(part, dict):
                if "properties" in part:
                    self.assertEqual(part["required"], list(part["properties"]))
                    self.assertFalse(part["additionalProperties"])
                self.assertNotIn("$ref", part)
                for x in part.values():
                    closed(x)

        for name in "JobAd Matches Selected Plan Written Review Style Rewrites Suggestions Imported".split():
            with self.subTest(name):
                shape = getattr(models, name).model_json_schema()
                closed(llm._strict(llm._shape(shape)))

    def test_odd_refusals_are_understood(self):
        for body in ("nope", {}, {"error": "x"}, {"error": {"details": "x"}}):
            no = llm._refusal("lab/first", 500, body)
            self.assertEqual(no.why, "the service is having trouble")

    def test_a_blocked_openrouter_model_is_replaced(self):
        blocked = (
            403,
            json.dumps({"error": {"code": 403, "message": "Model is banned"}}),
        )
        self.router(blocked, self.stream('{"lines": []}'))
        self.assertEqual([x["model"] for x in self.sent], ["lab/first", "lab/second"])

    def test_an_empty_openrouter_budget_stops_all_its_models(self):
        empty = (
            402,
            json.dumps({"error": {"code": 402, "message": "Insufficient credits"}}),
        )
        with self.assertRaises(llm.Unavailable) as e:
            self.router(empty)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("budget", e.exception.detail)
        self.assertFalse(e.exception.lighter)

    def test_a_short_budget_hold_is_waited_out(self):
        hold = (
            402,
            json.dumps({"error": {"code": 402, "message": "in flight"}}),
            {"Retry-After": "3"},
        )
        self.router(hold, self.stream('{"lines": []}'))
        self.assertEqual([x["model"] for x in self.sent], ["lab/first"] * 2)

    def test_a_cut_off_answer_gets_more_room(self):
        part = dict(choices=[dict(delta=dict(content='{"li'), finish_reason="length")])
        cut = 200, "data: " + json.dumps(part) + "\n\ndata: [DONE]"
        self.router(cut, self.stream('{"lines": []}'))
        first, second = (x["max_tokens"] for x in self.sent)
        self.assertEqual(second, 2 * first)

    def test_an_error_in_the_middle_of_a_stream_moves_on(self):
        broken = (
            200,
            'data: {"error": {"code": 502, "message": "down"}, "choices": []}',
        )
        self.router(broken, broken, self.stream('{"lines": []}'))
        self.assertEqual(self.sent[-1]["model"], "lab/second")

    def test_schema_keeps_fields_named_like_keywords(self):
        self.assertEqual(
            llm._shape({"properties": {"title": {"type": "string", "title": "T"}}}),
            {"properties": {"title": {"type": "string"}}},
        )


if __name__ == "__main__":
    unittest.main()
