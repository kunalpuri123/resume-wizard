# Resume Wizard v2

Paste a job description and get a one-page resume built from your profile and the projects your group shares. A FastAPI server runs the agents and serves the interface. Data lives in Supabase, or in a local SQLite file if no database is set. It is made for a small private group.

Taking this over? [handover_changes.md](handover_changes.md) lists what changed from the first version and why.

## Start

Open **Start Resume Wizard.command**, then visit [Resume Wizard](http://127.0.0.1:8765). Press Control-C in that window to stop it.

1. **Switch profile → Create profile.** Add your contact details, jobs, skills and education.
2. **Project Hub.** Add projects, or import them from GitHub. Say what each one does and what came of it, with a number if you have one. That is what the app can match and write about.
3. **New resume.** Paste a job description and use the switch at the top to say who decides:
   - **Ultra-instant, AI decides.** The agents choose the skills and projects, write three drafts, keep the best and give you the finished page.
   - **HITL, you decide.** The agents suggest and then wait. You approve the skills, then the projects, before anything is written.

You can flip the switch at any time:

- **While the agents work.** Switch to HITL and they stop at the next decision. Switch to Ultra-instant and they carry on to the end.
- **While they wait for you.** Switch to Ultra-instant and press **Let the agents finish**. They keep what you ticked and chose, and decide the rest.

In a resume the agents decided on, **What the agents decided** in the editor lists their choices. Click any step at the top to go back. Changing an earlier step only redoes what depends on it, and the old draft stays under **Earlier versions**.

## How it works

| Agent | Job | How code checks it |
| --- | --- | --- |
| Reader | Reads the ad twice and lists what a recruiter or hiring software would look for, including people skills | Every phrase must be in the ad, word for word |
| Matcher | Reads every project in the hub and finds which one shows which need | Every match needs a quote that is really in the project |
| Selector | Picks the projects that make the best case together, with a reason for each | Up to 3 work and 2 personal projects, with a minimum fit. If the answer breaks a rule, code chooses instead |
| Planner | Decides which of the employer's words you can prove and where they belong | Only proven needs get through |
| Writer | Writes every line from scratch for this job | Numbers and tools must be in that project's facts |
| Reviewer | Splits each line into claims and quotes proof for every one | A different model from the writer. A claim without a real quote fails the line |
| Second check | Another model reviews the finished text | Runs on every resume |

A line that fails is rewritten up to twice. If it still fails, the app uses the reviewer's corrected version once that passes too, then the project's own sentence, and otherwise leaves the line out. **Checks** in the editor shows what changed and why. No AI is perfect, so read the page before you send it.

Code, not AI, fills in names, employers, job titles, dates, education, links and the layout.

**Writing.** The summary is one sentence: the role, in the ad's own title when it fits, the years of experience counted from the dates of the jobs on the page, and what the person builds. It repeats nothing from the bullets. Work projects get most of the page, with full bullets of one and a half to two lines. Each project opens with its result: what changed, by how much, then how. When a fact matches one of the employer's words, that exact word is used, because hiring software searches for it. A project's result may be credited to the project as a whole, but not to one part or tool unless the project says so. Lines that repeat each other or only list tools are rewritten or left out. Skills are grouped where a recruiter would look for them. School years, such as 10th or 12th, stay on the profile but come off the page once there is a degree.

**Scores.** A project's fit is how much of the job it shows, compared with the most one project could, counting required skills most. The selector sees these scores and covers the main duties of the job first. If nothing fits, the app says so instead of padding the resume. The same ad always gets the same projects. **Try other projects** sets the current ones aside, and **Back to best match** brings them back.

**ATS match.** The **ATS** tab in the editor shows how much of the ad's wording is on the page, with required words counting most, and whether the job title, a location and a good length (500 to 700 words) are there. Grey words have no proof yet. Tick them under **Review skills** if they are true, or add them to a project. Other scanners keep their own lists, so their numbers differ.

**Prompts.** Every instruction the agents get is in [backend/prompts.py](backend/prompts.py), in the order they run. Restart the app after changing one.

**Better bullets need more facts.** The writer never adds anything a project doesn't say, so a project of 40 words gives short bullets. Around 100 words work well: what it does, how it was tested and released, who uses it, who you worked with, and the numbers. **Select projects** points out the short ones and lets you add detail on the spot.

**Speed.** Only the agents take time. Reading happens from a copy in memory, and changes are saved to the database a moment after the click. After an edit the app draws the page itself, and LibreOffice's page takes its place within about a second. If the database can't be reached for a while, a note says so and the app keeps trying. Another computer's changes to the hub show up when you open or reload the page, or within about two minutes while it stays open.

**Files.** LibreOffice turns the Word file into the PDF, so both match. The page is fitted by adjusting the spacing. If it still doesn't fit, the lines that bring the least for this job are left out and stay one click away. Both files are read back to confirm that names, dates, headings and every sentence are there. Without LibreOffice a built-in PDF maker is used, and Word may break lines differently.

## Sharing projects

- Everyone can open and use every project in the hub, whoever added it, in both modes and without extra steps. Only the person who added a project can change or delete it. A project without an owner can be changed by anyone.
- A work project goes under your most recent job. **Change job** puts it under another one. A teammate's employer never appears on your resume, and the app keeps showing whose project it is.
- While your profile has no jobs, work projects are listed under Projects.
- A personal project shows your own link. The link of the person who added it stays in the hub and on their own resume. Click **Add as my project** in the hub, or open **My project links** in your profile, then paste your link or pick one of your GitHub repositories. Without a link of your own, the resume shows none. Saved resumes follow a link you add or change later.
- When a teammate adds a personal project, a note in the app asks for your link. **I don't have one** ends it for that project, and **Later** hides it until you open the app again. You can use the project either way.
- The app warns you when a link is on someone else's GitHub or doesn't open, and lets you save it anyway.
- Profiles can have a password. Deleting a profile also deletes its resumes. There is no password recovery.

## Settings

Copy the server settings once from the project root. The example contains no credentials.

```sh
cp -n .env.example .env
chmod 600 .env
```

Edit `.env` and restart the server. Keep the file private. Git and Docker exclude it.
The Mac launcher prefers this file over the earlier installation's separate settings files.
Existing shell variables take precedence. For an existing split configuration, set
`WIZARD_ENV` to the main settings file and `WIZARD_DATABASE_ENV` to the database settings file.

For an existing Supabase workspace, check that `wizard_data.resume_template.jobs`,
`projects.owner_id`, `tailoring_sessions.title` and `tailoring_sessions.state` exist.
Run `supabase/schema.sql` if those columns are missing. Skip the sample seed on a populated database.
Open **Workspace details** after starting to confirm the storage provider.
Profiles live in `wizard_data.resume_template`. The app manages profile passwords separately from Supabase Auth.
The direct connection uses the three database settings below. API keys and the JWKS URL are optional.
A partial Supabase configuration stops startup to prevent profiles from being saved to SQLite by mistake.
For local SQLite, leave every Supabase setting blank.

```sh
OPENROUTER_API_KEY=        # strong models from several companies, used first when set
GEMINI_API_KEY=            # Google's models. Without either key the app uses simple rules instead of AI
SUPABASE_DB_HOST=          # set all three, or none to use a local SQLite file
SUPABASE_DB_USER=
SUPABASE_DB_PASSWORD=

# Optional
READER_MODEL=                      # reads the ad, matches and chooses projects
WRITER_MODEL=                      # plans, writes and does the second check
REVIEWER_MODEL=                    # checks every line, best kept different from the writer
STYLE_MODEL=                       # points out lines that sound machine-written
BACKUP_MODELS=                     # comma-separated lighter models, used only when you agree to go on without the strong ones
MODEL=gemini-3.1-flash-lite        # Google model of last resort
GITHUB_TOKEN=                      # raises GitHub's import limit
APP_PASSWORD=                      # required for access from other devices, user name "wizard"
SOFFICE=                           # path to LibreOffice if it isn't found, or "off"
```

**Models and cost.** A name with a slash, such as `anthropic/claude-opus-5.6`, goes through OpenRouter. Other names go straight to Google.

- **With an OpenRouter key** the reader and selector are Claude Sonnet 5.6, the writer is Claude Opus 5.6 and the reviewer is GPT-6.3 Astra, so writer and reviewer come from different companies. In tests a resume cost about $0.70 and took three minutes, or $1.30 and four minutes with Ultra-instant. Requests only go to providers that don't use the data for training.
- **With only a Google key** the app uses Gemini Helium and Gemini 4 Hydrogen. The free plan allows about 20 requests a day for each model, and a resume takes about 10, or 13 with Ultra-instant, so expect around 4 a day at full quality. With [billing turned on](https://aistudio.google.com/docs/rate-limits) the limits are higher and `gemini-4-carbon` and `gemini-4-neon` become available. Google may use what you send to improve its products on the free plan, but [not on the paid one](https://aistudio.google.com/docs/pricing).

When a model is busy, the app waits, retries and then asks the other strong models. If none of them answers, it stops, says why, and lets you try again or continue with lighter models. It never switches to a weaker one by itself. Your name, contact details and education are never sent.

To use another provider, set `CHAT_URL` to an OpenAI-compatible chat completions address, plus `CHAT_KEY`, `MODEL` and, for cost estimates, `INPUT_RATE`, `CACHED_RATE` and `OUTPUT_RATE`.

**Supabase.** Run `supabase/schema.sql` in the SQL editor, and again after an update. It can be repeated safely. `supabase/seed.sql` adds sample data. The tables sit in the private `wizard_data` schema, which the public web API can't reach. The direct host needs IPv6. On an IPv4-only network use the session pooler host and user from Supabase's Connect dialog.

## Logs

`.data/logs/app.log` records every start, step, AI call (model, seconds, tokens, cost), failure with its reason, download, import and unexpected error. Read it in the app under **Workspace details** at the bottom left, or click **What happened?** when a resume stops. Problems also show in the terminal. The file is limited to 1 MB with five older copies, stays on this machine, and holds no resume text, job descriptions, names, contact details or keys.

## Install from source

Python 3.12 or newer, Node 24 and LibreOffice.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci && npm run build)
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

Or with Docker, which includes LibreOffice. Leave out the quotes around values in `.env`, because Docker keeps them.

```sh
docker build -t resume-wizard .
docker run --rm -p 127.0.0.1:8765:8000 --env-file .env -v wizard-data:/data resume-wizard
```

Run one copy of the server. To reach it from other devices, set a strong `APP_PASSWORD` and put it behind an HTTPS proxy that keeps the original Host header.

## Tests

```sh
.venv/bin/python -m unittest                 # everything, with a scripted AI that lies on purpose
WIZARD_TEST_SUPABASE=1 .venv/bin/python -m unittest tests.test_supabase   # the real database, rolled back
.venv/bin/python -m tests.scorecard          # rates real AI output, uses your daily requests
```
