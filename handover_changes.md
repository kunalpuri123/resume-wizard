# Handover: what changed and why

This compares the project with its first commit (`d5f5c84`). The [README](README.md) explains how to use and set up the app. This file explains what is different and the reason for each change.

## In short

The app does the same job as before: paste a job description, review the skills and projects, get a one-page resume in the same template. These are the big differences:

- **Every resume is written from scratch for its job**, with strong AI models, and every line is checked against the projects twice before it reaches the page.
- **The Project Hub is shared for real.** Every profile can open and use every project, and the AI reads all of them for every resume.
- **Nothing is swapped quietly.** If the good AI models can't be reached, the app stops, says why and asks what to do.
- **One switch says who decides**: the agents (Ultra-instant) or the person (HITL). It can be flipped at any time.
- **Clicks and small edits are instant.** Only the agents take time.
- **Everything is kept in Supabase**, including unfinished resumes, so work survives a restart.
- **There is a log** of what the app did and why something failed.

## Before you run it

1. Put the settings in `.env`. Some names changed, see [Settings](#settings).
2. Run `supabase/schema.sql` in the Supabase SQL editor. It can be repeated safely.
3. Install LibreOffice and run `.venv/bin/python -m pip install -r requirements.txt`.
4. Build the interface with `cd frontend && npm ci && npm run build`. The build isn't in git.
5. Start with **Start Resume Wizard.command** and check with `.venv/bin/python -m unittest`.

## What changed and why

### Storage

| Before | Now | Why |
| --- | --- | --- |
| Supabase web API with a service key, plus a second database address | One direct login to the private `wizard_data` schema | The app looked for its tables in the wrong schema and couldn't start. One login is simpler, and the public web API can't reach the data |
| Resume steps kept in separate LangGraph checkpoint tables or a SQLite file | One row per resume, saved after every step | One place to look, list and delete. A stopped resume continues from the step that failed |
| Every click waited for the database, about 0.15 s for each trip | The app reads from a copy in memory and saves right behind the click, newest version only | The database is far away, and most clicks needed several trips |

SQLite is still used for tests, and when the three database settings are blank.

### How a resume is made

| Before | Now | Why |
| --- | --- | --- |
| One AI call read the ad and compared it with the profile | A reader goes through the ad twice and lists what hiring software would look for, word for word, including people skills. A matcher finds the project that shows each point and must quote it | Skills were missed, and matches came without proof |
| Project score = 65% AI opinion + 35% exact words. The highest scores won | The score counts only what is proven, with required skills weighing most. A selector then picks the best combination and gives a reason for each | It chose similar projects and missed main duties of the job. It also filled every place even when nothing fitted |
| Exactly two bullets of 14 to 20 words per project. If a check failed, the project's description was pasted in | A planner decides how much each project has to say, and a writer writes every line for this job | Every resume looked the same and half the page stayed empty |
| Code looked for unknown numbers and names | The same, plus a reviewer from a different AI company that splits each line into claims and must quote proof for each one. Failed lines are rewritten up to twice, and another model checks the finished text | Invented scale, causes and benefits passed the old check |
| Each step could be answered once | Any step can be reopened. Only what depends on it is redone, and old drafts stay under **Earlier versions** | People change their minds |
| The browser waited for each AI step | Work runs in the background with live progress | Long steps looked frozen or timed out |
| The person had to approve every step | A switch: with **Ultra-instant** the agents decide everything, write three drafts and keep the best. With **HITL** the person approves the skills and projects. The checks are the same | Sometimes people want control, sometimes just the result |
| | The switch can be flipped midway, also while the agents work. Handing over keeps what the person ticked. Taking over stops the agents at the next decision | People change their minds about that, too |

### Writing style

The rules follow a guide to resumes for the big tech companies. The template and layout are unchanged.

- **Summary:** one sentence with the role, the years of experience and what the person builds. The years are counted from the dates of the jobs on the page, never guessed by AI. It has no results, because the bullets give them and saying them twice wastes the page. It opens with the ad's own job title when that fits the person, since hiring software looks for it.
- **Bullets:** each project opens with its result, then the number, then how it was done. The next bullets explain how it works, how it was tested and released, and who it was done with. Work projects get one and a half to two lines per bullet and most of the page.
- **The employer's exact words** are used wherever a fact supports them. An online scanner gave an early resume 14%: the job title and most of the ad's words were missing, and the projects said too little to fill the gap.
- **A result belongs to the whole project.** "Cut costs by 58% by building the gateway" is fine. "Added caching, which cut costs by 58%" is blocked unless the project says so.
- **No filler:** lines that repeat each other or only list tools are rewritten or left out.
- **Skills** are grouped where a recruiter looks for them, with groups of their own for ways of working and for people skills. Vague ones such as "Planning" are left out. Consulting and sales skills get their own group. They used to land under developer tools.
- **Education:** 10th and 12th come off the page once there is a degree. They stay on the profile.

### Shared projects

| Before | Now | Why |
| --- | --- | --- |
| Anyone could change or delete any project, and nobody knew who added it | Each project has an owner. Everyone can open and use it, only the owner can change it | Work can be shared without being damaged, and the app can show whose it is |
| Another person's project showed the original employer unless you edited your role | It goes under your own most recent job, with a **Change job** link | A resume must never show a teammate's employer |
| The hub showed a project's name, company and tools | Click a project to read it in full, and filter by person | People couldn't see each other's work |
| A personal project showed the GitHub link of whoever added it, also on a teammate's resume | Each person has their own link to each project, or none. A note asks for it when a teammate adds a project. The link is read when a resume is opened, so saved resumes follow a change | A resume must never send a recruiter to someone else's GitHub |
| GitHub import used the one-line repository description | It reads the README and says what the project does and what came of it | One line isn't enough to match or write about |

For a while during this work, a teammate's work project had to be confirmed before it could be used. That went against the purpose of the hub, so it was removed.

### AI models

| Before | Now | Why |
| --- | --- | --- |
| Gemini Flash-Lite for everything | With an OpenRouter key: Claude Sonnet reads and chooses, Claude Opus writes, GPT Astra reviews. With only a Google key: Gemini Helium and Hydrogen | Quality matters more than cost here. Writer and reviewer from different companies don't share blind spots |
| An error stopped the step | Short problems are waited out, then another strong model takes over | Most outages last seconds |
| No choice when a model was down | The app stops, says which model failed and why, and offers **Try again** or **Continue with lighter models** | An earlier version of these changes switched to weaker models quietly and produced a poor resume |
| No rule on how providers may use the text | OpenRouter requests only go to providers that don't train on it | It describes people's own work |

### Page and files

| Before | Now | Why |
| --- | --- | --- |
| The PDF was placed inside a copy of the template PDF | LibreOffice's PDF is used as it is | Text inside that copy was invisible to some hiring systems |
| Every edit ran LibreOffice several times, about 2 s | The app draws the page itself by the same rules, in under 0.1 s. LibreOffice's page replaces it a moment later, and downloads still come from LibreOffice | Small edits felt slow |
| Three fixed layouts, then AI was asked to shorten the text | Nine spacing steps, then the lines that bring the least for this job are left out and offered back | The page is used fully, and fitting costs nothing |
| Only the page count was checked | The PDF and Word file are read back, and names, dates and every sentence must be there | It proves a hiring system can read them |

### Interface

- Resumes can be deleted, from the sidebar and from **My resumes**.
- **Add all** ticks every missing skill at once. A skill removed from the list can be brought back.
- **Try other projects** sets the current ones aside. **Back to best match** brings them back, and a note appears when better ones were set aside.
- The editor shows what the reviewer changed and why, and lines that didn't fit. After Ultra-instant it also shows what the agents decided.
- The **ATS** tab works like the online scanners: how much of the ad's wording is on the page, and whether the job title, a location and a good length are there.
- **Select projects** points out projects that say too little for full bullets and lets you add detail on the spot.
- Profiles have a list of jobs, so several projects can sit under one job.
- **My project links** in the profile lists every personal project in the hub with your own link to it. A number next to **My profile** counts the ones still missing.
- An open page looks for new projects from teammates every 45 seconds.
- After an update the page always loads fresh, and it says so when the server still needs a restart. Before, an old page could stay on screen.

### Logs and tests

- `.data/logs/app.log` records every step, AI call, cost, failure and download. It is also under **Workspace details** in the app, and **What happened?** shows it for one resume. It holds no resume text, personal details or keys.
- There were 7 tests, now there are 110. They run without the internet, with a scripted AI that lies on purpose to prove that false claims don't reach the page.

## Where things are

| File | What it does |
| --- | --- |
| `backend/flow.py` | The steps of a resume, what people can do at each one, and what the browser sees |
| `backend/prompts.py` (new) | Every instruction the AI gets, in the order the agents run |
| `backend/agents.py` | The AI agents: what each one is given, and what is done with its answer. Also the skills list |
| `backend/evidence.py` (new) | Facts, proof and scores. Code only, no AI |
| `backend/text.py` (new) | When two terms mean the same thing, and whether a quote is real |
| `backend/llm.py` | The only door to the AI models: choosing, retrying, stopping, recording cost |
| `backend/log.py` (new) | The log |
| `backend/profiles.py` | Sign-in, passwords, which job a project goes under, and whose link it shows |
| `backend/render.py` | Layout, Word, PDF, fitting to one page, reading files back |
| `backend/store.py` | Supabase or SQLite, the copy in memory, and saving behind the click |
| `backend/main.py` | The web addresses the interface calls |
| `frontend/app/` | `page` (main screen), `reviews` (skills and projects), `editor`, `library` (hub and profile), `links` (each person's own project links), `common`, `ui.css` |
| `tests/` | `test_wizard` (what a person can do), `test_agents` (AI and its checks), `test_store` (saving), `test_supabase` (real database, rolled back), `scorecard` (rates real AI output, costs money) |

`backend/templates/overleaf.pdf` is no longer used. The Word template next to it is.

### Web addresses

- **New:** `/api/roles`, `/api/links`, `/api/repos`, `/api/log`, and for a resume `/job`, `/mode`, `/page`, `/progress`, `/restore/{version}` and `DELETE`.
- **Changed:** `/retry` takes `{"light": true}` to go on with lighter models. Saving a project needs a signed-in profile.
- **Gone:** `/api/sync/{name}`, replaced by `/api/repos`.

## Database

New columns in `wizard_data`, all added by `supabase/schema.sql`:

| Table | Column | Holds |
| --- | --- | --- |
| `projects` | `owner_id` | Who added the project |
| `resume_template` | `jobs` | The person's jobs |
| `tailoring_sessions` | `title`, `state` | The name in the list, and everything about the resume |

Each person's own project links are in the existing `employment` column of `resume_template`, next to the job they chose for a project (`repo_url`, and `no_link` for "I don't have one"). They needed no change to the database. The person who added a project keeps their link in `projects.repo_url`.

Older columns are still there but no longer used. Resumes made with the first version still open, but need **Analyze** once more.

Data changed in the current database, which is for development and will be emptied before going live:

- The main profile was set as owner of its projects, and its job list was built from them.
- Ten realistic test projects about agentic AI were added, each with about 100 words of detail.
- Four projects that had gone missing from the hub were restored from old resumes. The two that came from GitHub got proper descriptions, written from their public code.

## Settings

| Setting | Change |
| --- | --- |
| `SUPABASE_DB_HOST`, `SUPABASE_DB_USER`, `SUPABASE_DB_PASSWORD` | Replace `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` and `DATABASE_URL` |
| `OPENROUTER_API_KEY` | New. Used first when set |
| `READER_MODEL`, `WRITER_MODEL`, `REVIEWER_MODEL`, `STYLE_MODEL` | New, optional. One model for each kind of work |
| `BACKUP_MODELS` | New, optional. Lighter models, used only when someone agrees |
| `INPUT_RATE`, `CACHED_RATE`, `OUTPUT_RATE` | Only needed for another provider, set with `CHAT_URL` |

`.env.example` is gone. The README lists every setting. Keys belong only in `.env`, which git ignores.

## Good to know

- **Cost:** about $0.70 for a step-by-step resume and $1.30 for Ultra-instant with OpenRouter. The current key has a daily limit that resets at midnight UTC.
- **Google's free plan** allows about 20 requests a day for each model, which is about four resumes.
- **No AI is perfect.** The checks catch invented tools, numbers and causes very well, but the person should still read the page before sending it.
- **Better projects make better resumes.** The writer never adds anything a project doesn't say, so 40 words give short bullets and about 100 give full ones. The hub marks the thin ones with "Needs detail".
- **Changing a prompt:** edit `backend/prompts.py` and restart the app. If the reading or matching prompt changes, ads are read again.
- **Run one copy of the server** for each database. Work in progress and the copy of the data are kept in memory. A second copy sees the other's changes to the hub when the page is opened, but not its running work, and the last save wins if both change the same resume.
- **Stop the app** with Control-C or by closing its window. Both save the last changes first. After a crash or power cut the last second can be missing.
- **Still open:** three old resumes belong to a sample profile that no longer exists. They are harmless.
