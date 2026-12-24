"""Rates real AI output on sample data. It makes real requests, about 10 per resume (13 with --instant),
which cost money or count towards a daily allowance:
.venv/bin/python -m tests.scorecard [--instant] [job number]"""

import os, sys, tempfile, time

if __name__ == "__main__":
    from dotenv import dotenv_values
    from pathlib import Path

    env = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    folder = tempfile.TemporaryDirectory()
    os.environ.update(
        {
            k: v
            for k, v in env.items()
            if v
            and (
                "MODEL" in k
                or k in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "CHAT_URL", "CHAT_KEY")
            )
        }
    )
    os.environ.update(
        WIZARD_ENV="/dev/null",
        DATA_DIR=folder.name,
        SUPABASE_DB_HOST="",
        SUPABASE_DB_USER="",
        SUPABASE_DB_PASSWORD="",
    )
    from backend import agents, evidence, flow, llm, store
    from backend.models import Approval, Selection, Start

    ADS = [
        "Backend Engineer\nBuild search APIs and data pipelines for our store.\nRequired: 2+ years with Python, FastAPI, PostgreSQL, Redis, Docker and REST APIs.\nPreferred: Kubernetes, Kafka, AWS, CI/CD.",
        "Data Engineer\nOwn event pipelines and reporting.\nRequired: SQL, Python, AWS, Airflow, data modelling. Preferred: Spark, dbt, Terraform.",
        "Frontend Developer\nBuild dashboards for operations teams.\nRequired: React, TypeScript, CSS, accessibility, testing. Preferred: Next.js, GraphQL, D3.",
    ]
    assert llm.key and not store.remote, "Needs an AI key in .env"
    mode = "instant" if "--instant" in sys.argv else "guided"
    chosen = [int(a) - 1 for a in sys.argv[1:] if a.isdigit()] or range(len(ADS))

    def wait(s):
        while s["id"] in flow.running:
            time.sleep(0.3)
        s = store.load_resume(s["id"])
        if s.get("problem"):
            sys.exit(f"Stopped: {s['problem']}")
        return s

    for n in chosen:
        began = time.time()
        s = wait(
            flow.begin(
                Start(
                    raw_jd_text=ADS[n],
                    profile_id=agents.seed["template"]["id"],
                    mode=mode,
                )
            )
        )
        if mode == "guided":
            needs = [
                {k: x[k] for k in ("id", "phrase", "weight", "on")} for x in s["needs"]
            ]
            s = wait(
                flow.approve(
                    s, Approval(job_title=s["job"]["title"], needs=needs, confirmed=[])
                )
            )
            s = wait(
                flow.choose(
                    s,
                    Selection(
                        action="draft",
                        keep=[p["id"] for p in s["picks"]],
                        excluded=[],
                        steering="",
                    ),
                )
            )
        v = flow.view(s)
        lines = [(str(i), x["text"]) for i, x in enumerate(s["report"]["lines"])]
        provable = [c for c in v["coverage"] if c["proven"]]
        how = [x["how"] for x in s["report"]["lines"]]
        print(
            f"\n{s['title']} · {round(time.time() - began)}s · ${v['usage']['cost_usd']:.2f} at paid prices"
        )
        print(
            f"  provable keywords on the page  {sum(bool(c['place']) for c in provable)}/{len(provable)}, {sum(c['place'] == 'sentence' for c in provable)} in sentences"
        )
        print(
            f"  lines passed / corrected / replaced / removed  {how.count('checked')} / {how.count('corrected')} / {how.count('replaced')} / {len(s['report']['removed'])}"
        )
        print(
            f"  stiff lines  {len(evidence.stiff(lines))} · page {v['proof']['filled']}% full · files read back {all(f['ok'] for f in s['report']['files'])}"
        )
        print(
            f"  models  {', '.join(sorted({c['model'] for c in v['usage']['calls']}))}"
        )
        for _, t in lines:
            print("   -", t)
