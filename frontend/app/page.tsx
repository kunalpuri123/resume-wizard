"use client";
import { useState, useEffect, useRef } from "react";
import {
  Sparkles,
  FilePlus2,
  Files,
  Database,
  PanelLeft,
  ChevronRight,
  ChevronDown,
  Plus,
  ArrowRight,
  FileText,
  Upload,
  FileInput,
  Layers,
  Check,
  LoaderCircle,
  X,
  Zap,
  History as Clock,
  ArrowUpRight,
  ChartNoAxesColumn,
  UserRound,
  CircleHelp,
  LockKeyhole,
  LogOut,
  ChevronsUpDown,
  WandSparkles,
  Trash2,
} from "lucide-react";
import {
  api,
  Obj,
  Usage,
  History,
  Log,
  Modal,
  ModeSwitch,
  Progress,
  Steps,
  useKept,
} from "./common";
import { Skills, Projects } from "./reviews";
import { Library, ProfileForm } from "./library";
import { LinkForm, LinkNotice, unlinked } from "./links";
import { Editor } from "./editor";

const sample = `Backend Engineer
Remote · United States

Build reliable search APIs and data pipelines for our commerce platform. Work with product teams on performance, monitoring and service delivery.

Required skills: Python, FastAPI, PostgreSQL, Redis and Docker.
Preferred: Kubernetes, Kafka, and AWS.`;
function Art() {
  return (
    <div className="art" aria-hidden>
      <div className="sheet back" />
      <div className="sheet paper">
        <div className="avatar">
          <UserRound />
        </div>
        <b />
        <b />
        <hr />
        <i />
        <i />
        <i />
        <hr />
        <i />
        <i />
      </div>
      <span>✦</span>
      <span>✦</span>
      <span>✦</span>
    </div>
  );
}
function Input({ data, s, run, start, next, go, switcher, mode }: Obj) {
  const name = s?.id || "new",
    [jd, set, forget] = useKept("jd-" + name, s?.raw_jd_text || ""),
    [skills, S, forgetSkills] = useKept(
      "extra-" + name,
      s?.optional_skills_input || "",
    ),
    [notes, N, forgetNotes] = useKept(
      "notes-" + name,
      s?.optional_projects_input || "",
    ),
    [toggle, T] = useState([!!skills, !!notes]),
    [drag, D] = useState(false);
  const changed =
    !s ||
    jd !== s.raw_jd_text ||
    (toggle[0] ? skills : "") !== (s.optional_skills_input || "") ||
    (toggle[1] ? notes : "") !== (s.optional_projects_input || "");
  const instant = mode === "instant";
  const begin = () =>
    start({
      raw_jd_text: jd,
      optional_skills_input: toggle[0] ? skills : "",
      optional_projects_input: toggle[1] ? notes : "",
      mode,
    }).then((ok: boolean) => {
      if (ok) [forget, forgetSkills, forgetNotes].forEach((f) => f());
    });
  const upload = useRef<HTMLInputElement>(null);
  const selected = data.templates[0];
  const parse = (file?: File) => {
    if (!file) return;
    run("Reading file", async () => {
      let f = new FormData();
      f.append("file", file);
      const res = await api("parse", f);
      set(res.text);
    });
  };
  return (
    <>
      <div className="hero">
        <div>
          <h1>{s ? "Job description" : "Tailor your resume"}</h1>
          <p>
            {s
              ? "Change it and analyze again. Your current draft is kept as an earlier version."
              : "Start with a job description to match your skills and projects to the role."}
          </p>
        </div>
        <Art />
      </div>
      <section className="panel composer">
        <div className="between">
          <label htmlFor="jd" className="title">
            Job description <em>*</em>
          </label>
          <div className="row actions">
            <button className="link" onClick={() => set(sample)}>
              <FileInput />
              Use sample
            </button>
            <button className="btn" onClick={() => upload.current?.click()}>
              <Upload />
              Upload file
            </button>
          </div>
        </div>
        <input
          hidden
          type="file"
          ref={upload}
          accept=".docx,.txt,.pdf"
          onChange={(e) => {
            parse(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <div
          className={"drop " + (drag ? "drag" : "")}
          onDragOver={(e) => {
            e.preventDefault();
            D(true);
          }}
          onDragLeave={() => D(false)}
          onDrop={(e) => {
            e.preventDefault();
            D(false);
            parse(e.dataTransfer.files[0]);
          }}
        >
          <textarea
            id="jd"
            maxLength={30000}
            value={jd}
            onChange={(e) => set(e.target.value)}
            placeholder="Paste the job description here, or drop a file…"
          />
          <div className="between">
            <small>PDF, DOCX or TXT · Up to 5 MB</small>
            <small>{jd.length.toLocaleString()} / 30,000</small>
          </div>
        </div>
        <div className="row supplements">
          <span>Optional details</span>
          {["Skills", "Project notes"].map((v, i) => (
            <button
              key={v}
              className={"chip " + (toggle[i] ? "on" : "")}
              onClick={() => T(toggle.map((b, n) => (n === i ? !b : b)))}
            >
              {toggle[i] ? <X /> : <Plus />}
              {v}
            </button>
          ))}
        </div>
        {toggle[0] && (
          <label className="mt-4">
            Skills to consider
            <textarea
              className="field"
              maxLength={2000}
              placeholder="Python, SQL, stakeholder management…"
              value={skills}
              onChange={(e) => S(e.target.value)}
            />
          </label>
        )}
        {toggle[1] && (
          <label className="mt-4">
            Project notes
            <textarea
              className="field"
              maxLength={3000}
              placeholder="Prioritize projects involving real-time data…"
              value={notes}
              onChange={(e) => N(e.target.value)}
            />
          </label>
        )}
        <footer className="between flex-wrap">
          {selected ? (
            <button
              className="profile text-left"
              onClick={switcher}
              aria-label="Switch resume profile"
            >
              <span className="tile">
                <UserRound />
              </span>
              <div>
                <small>Resume profile</small>
                <strong>
                  {selected.personal_info.full_name}
                  {data.active?.sample ? " (sample)" : ""}
                </strong>
              </div>
              <ChevronsUpDown />
            </button>
          ) : (
            <button className="link" onClick={switcher}>
              Choose a profile
            </button>
          )}
          <div className="row flex-wrap justify-end">
            {s && !changed && s.step > 0 && !instant ? (
              <button className="btn primary" onClick={next}>
                Next: skills
                <ArrowRight />
              </button>
            ) : (
              <button
                className="btn primary"
                disabled={!selected || jd.trim().length < 10}
                title={
                  s
                    ? "Starts over from the job description. Your current draft stays under Earlier versions"
                    : ""
                }
                onClick={begin}
              >
                {instant ? <Zap /> : <Sparkles />}
                {instant
                  ? s
                    ? "Build it again"
                    : "Build my resume"
                  : s
                    ? "Analyze again"
                    : "Analyze job description"}
                <ArrowRight />
              </button>
            )}
          </div>
        </footer>
      </section>
      <div className="below between">
        <div className="row">
          <Layers />
          Every project in the hub is considered, whoever added it
        </div>
        <button onClick={() => go("library")} className="link">
          Manage profile <ArrowUpRight />
        </button>
      </div>
    </>
  );
}

export default function App() {
  const [data, set] = useState<Obj>({
      sessions: [],
      projects: [],
      templates: [],
      profiles: [],
      models: [],
      sample_ids: [],
    }),
    [s, session] = useState<Obj | null>(null),
    [at, go2] = useState(0),
    [page, nav] = useState("new"),
    [busy, B] = useState(""),
    [saving, setSaving] = useState(false),
    [err, E] = useState(""),
    [menu, M] = useState(false),
    [dialog, show] = useState(""),
    [doomed, doom] = useState<Obj | null>(null),
    [ready, setReady] = useState(false),
    [notice, F] = useState(""),
    [linking, link] = useState<Obj | null>(null),
    [preferred, prefer] = useState("guided");
  const viewing = useRef("");
  const asked = useRef(0);
  /** 'fresh' asks the database, to see what someone else has added. */
  async function refresh(fresh = false, path = "home") {
    const turn = ++asked.current;
    const home = await api(path + (fresh ? "?fresh=true" : ""));
    if (turn !== asked.current) return; // A newer answer is on its way.
    home.active = home.profiles.find((v: Obj) => v.id === home.active_id);
    set(home);
  }
  function flash(msg: string) {
    F(msg);
    setTimeout(() => F(""), 3600);
  }
  async function run(label: string, fn: () => Promise<any>) {
    if (busy) return;
    B(label);
    E("");
    try {
      return await fn();
    } catch (ex: any) {
      E(ex.message);
      refresh().catch(() => {});
      if (s)
        await api("sessions/" + s.id)
          .then((r) => receive(r, true))
          .catch(() => {});
    } finally {
      B("");
    }
  }
  const [target, choose] = useState<Obj | null>(null);
  const [password, setPassword] = useState("");
  function switcher() {
    choose(null);
    setPassword("");
    show("Switch profile");
    refresh().catch((e) => E(e.message));
  }
  function activate(result: Obj) {
    if (result.token) sessionStorage.setItem("wizard-session", result.token);
    else sessionStorage.removeItem("wizard-session");
  }
  function loadProfile(v: Obj, pass = "") {
    run("Opening profile", async () => {
      const answer = await api("profiles/open", {
        profile_id: v.id,
        password: pass,
      });
      activate(answer);
      setPassword("");
      choose(null);
      go("new");
      await refresh();
      flash("Switched to " + (v.sample ? "sample profile" : v.profile_name));
    });
  }
  function signOut() {
    run("Closing profile", async () => {
      await api("profiles/close", {});
      activate({});
      go("new");
      await refresh();
    });
  }
  function createProfile(body: Obj) {
    run("Creating profile", async () => {
      activate(await api("templates", body));
      go("new");
      await refresh();
      flash("Profile created");
    });
  }
  function go(to: string) {
    E("");
    M(false);
    nav(to);
    viewing.current = "";
    session(null);
    go2(0);
    show("");
    window.history.replaceState(null, "", "#" + to);
    if (to === "hub" || to === "library") refresh(true).catch(() => {});
  }
  const mode = s?.mode || preferred;
  /** Hand the decisions to the agents or take them back, also while they are working. */
  function decide(to: string) {
    prefer(to);
    localStorage.setItem("wizard-mode", to);
    if (!s) return;
    session({ ...s, mode: to });
    api(`sessions/${s.id}/mode`, { mode: to })
      .then((r) => viewing.current === r.id && receive(r, true))
      .catch((e) => E(e.message));
  }
  function receive(r: Obj, stay = false) {
    viewing.current = r.id;
    session(r);
    if (!stay) go2(r.step);
    nav("session");
    M(false);
    window.history.replaceState(null, "", "#" + r.id);
  }
  function open(id: string) {
    run("Opening resume", async () => receive(await api("sessions/" + id)));
  }
  useEffect(() => {
    setReady(true);
    prefer(localStorage.getItem("wizard-mode") || "guided");
    refresh(true).catch((e) => E(e.message));
    const route = window.location.hash.substring(1);
    if (["new", "history", "library", "hub"].includes(route)) nav(route);
    else if (route) open(route);
  }, []);
  // While the agents work, ask how far they are and show the result when they finish.
  useEffect(() => {
    if (!s?.running) return;
    const id = s.id;
    let live = true;
    const t = setInterval(async () => {
      const p = await api(`sessions/${id}/progress`).catch(() => null);
      if (!live || !p) return;
      if (p.running)
        session((old) => (old?.id === id ? { ...old, ...p } : old));
      else {
        clearInterval(t);
        const r = await api("sessions/" + id).catch(() => null);
        if (!r || viewing.current !== id) return;
        receive(r);
        window.scrollTo(0, 0);
        refresh().catch(() => {});
      }
    }, 800);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [s?.id, s?.running]);
  // A change shows at once. A moment later the page from the real files takes its place.
  useEffect(() => {
    if (!s?.proof?.quick) return;
    const { id, rev } = s;
    let live = true;
    const t = setTimeout(async () => {
      const p = await api(`sessions/${id}/page?rev=${rev}`).catch(() => null);
      if (live && p?.proof)
        session((old) =>
          old && old.id === id && old.rev === p.rev
            ? {
                ...old,
                behind: p.behind,
                proof: p.proof,
                report: { ...old.report, files: p.files },
              }
            : old,
        );
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [s?.id, s?.rev, s?.proof?.quick]);
  // Look for projects teammates have added while this page is open. "home?" keeps a sign-in that
  // ran out from reloading the page under someone's hands. The next click takes care of it.
  const idle = useRef(true);
  idle.current = !busy && !saving;
  useEffect(() => {
    const t = setInterval(() => {
      if (idle.current && document.visibilityState === "visible")
        refresh(false, "home?").catch(() => {});
    }, 45000);
    return () => clearInterval(t);
  }, []);
  /** Save my own link to a project. Answers with the reason when the link looks doubtful. */
  async function saveLink(body: Obj) {
    let doubt = "";
    await run("Saving", async () => {
      doubt = (await api("links", body)).doubt;
      if (doubt) return;
      link(null);
      if (s) receive(await api("sessions/" + s.id), true);
      await refresh();
      flash(body.none ? "Noted. You won't be asked again" : "Link saved");
    });
    return doubt;
  }
  /** Send a step to the server. Resolves to true when it was accepted. */
  function advance(label: string, path: string, body: Obj) {
    return run(label, async () => {
      receive(await api("sessions" + (s ? `/${s.id}/${path}` : ""), body));
      window.scrollTo(0, 0);
      refresh().catch(() => {});
      return true;
    });
  }
  /** Save a small change without covering the page. */
  async function quiet(path: string, body: Obj) {
    setSaving(true);
    try {
      receive(await api(`sessions/${s!.id}/${path}`, body), true);
    } catch (ex: any) {
      E(ex.message);
    } finally {
      setSaving(false);
    }
  }
  function forget(v: Obj) {
    doom(null);
    if (s?.id === v.id) go("new");
    set((old) => ({
      ...old,
      sessions: old.sessions.filter((x: Obj) => x.id !== v.id),
    }));
    api("sessions/" + v.id, undefined, "DELETE")
      .then(() => flash("Resume deleted"))
      .catch((e) => {
        E(e.message);
        refresh(true).catch(() => {});
      });
  }
  const context = {
    s,
    mode,
    fail: async (message: string) => {
      E(message);
      if (s)
        await api("sessions/" + s.id)
          .then((r) => receive(r, true))
          .catch(() => {});
    },
    advance,
    quiet,
    run,
    data,
    refresh,
    receive,
    flash,
    open,
    switcher,
    activate,
    go,
    next: () => {
      go2(at + 1);
      window.scrollTo(0, 0);
    },
    step: (n: number) => {
      go2(n);
      window.scrollTo(0, 0);
    },
    create: () => show("Create profile"),
    link,
  };
  const titles: Obj = {
    new: "New resume",
    library: "My profile",
    hub: "Project Hub",
    history: "My resumes",
    session: s?.job?.title || "Resume",
  };
  return (
    <div className={"shell " + (menu ? "toggle" : "")}>
      <div className="scrim" onClick={() => M(false)} />
      <aside>
        <button className="brand" onClick={() => go("new")}>
          <span>
            <WandSparkles />
          </span>
          Resume Wizard
        </button>
        <button
          aria-label="Switch profile"
          className="member"
          onClick={switcher}
        >
          <span className="initial">
            {data.active?.sample ? (
              <UserRound />
            ) : (
              data.templates[0]?.personal_info.full_name[0] || "·"
            )}
          </span>
          <div className="min-w-0 flex-1">
            <strong className="block truncate">
              {data.active?.sample
                ? "Sample profile"
                : data.active?.profile_name || "Choose profile"}
            </strong>
            <small>Switch profile</small>
          </div>
          <ChevronsUpDown />
        </button>
        <nav>
          {[
            ["new", FilePlus2],
            ["history", Files],
            ["library", UserRound],
            ["hub", Database],
          ].map(([key, Icon]: any) => (
            <button
              key={key}
              className={
                page === key || (key === "history" && s) ? "chosen" : ""
              }
              onClick={() => go(key)}
            >
              <Icon />
              {titles[key]}
              {key === "history" && data.sessions.length > 0 && (
                <small>{data.sessions.length}</small>
              )}
              {key === "library" && unlinked(data).length > 0 && (
                <small
                  className="count"
                  title="Projects without your GitHub link"
                >
                  {unlinked(data).length}
                </small>
              )}
            </button>
          ))}
        </nav>
        <div className="recent">
          <div className="between">
            <strong>Recent resumes</strong>
            <Clock />
          </div>
          {data.sessions.length ? (
            data.sessions.slice(0, 6).map((v: Obj) => (
              <div key={v.id} className="recentItem">
                <button
                  className={v.id === s?.id ? "chosen" : ""}
                  onClick={() => open(v.id)}
                >
                  <FileText />
                  <span className="truncate">{v.title}</span>
                </button>
                <button
                  className="remove"
                  title="Delete resume"
                  aria-label={"Delete resume " + v.title}
                  onClick={() => doom(v)}
                >
                  <Trash2 />
                </button>
              </div>
            ))
          ) : (
            <p>Your recently edited resumes will appear here.</p>
          )}
        </div>
        <div className="bottom">
          {data.active && !data.active.sample && (
            <button onClick={signOut}>
              <LogOut />
              Sign out
            </button>
          )}
          <button onClick={() => show("How it works")}>
            <CircleHelp />
            How it works
          </button>
          <button
            className="connection"
            onClick={() => show("Workspace details")}
          >
            <span className="gem">✦</span>
            <div>
              <b>
                {!data.storage
                  ? "Connecting…"
                  : data.models.length
                    ? "AI is on"
                    : "No AI key"}
              </b>
              <small>
                <i />
                {data.storage || "Workspace"}
              </small>
            </div>
            <ChevronRight />
          </button>
        </div>
      </aside>
      <main>
        <header>
          <div className="row min-w-0">
            <button
              className="icon"
              aria-label="Toggle sidebar"
              onClick={() => M(!menu)}
            >
              <PanelLeft />
            </button>
            <i />
            <span>Workspace</span>
            <ChevronRight />
            <strong className="truncate">{titles[page]}</strong>
            {saving && <small className="soon">Saving…</small>}
          </div>
          <button className="usageButton" onClick={() => show("Resume usage")}>
            <ChartNoAxesColumn />
            <b>Usage</b>
            <Usage u={s?.usage} />
            <ChevronDown />
          </button>
        </header>
        <div
          className={
            "content " +
            (page === "session" && at === 3 && !s?.running ? "wide" : "")
          }
        >
          {data.storage && data.stale !== false && (
            <p className="warn mb-6">
              The app was updated while it was running. Restart it to finish the
              update: press Control-C in its terminal window, then start it
              again.
            </p>
          )}
          {ready && page !== "library" && (
            <LinkNotice
              key={"links-" + data.active_id}
              data={data}
              link={link}
              go={go}
              none={(some: Obj[]) =>
                saveLink({ project_ids: some.map((p) => p.id), none: true })
              }
            />
          )}
          {["new", "session"].includes(page) && (
            <Steps
              step={page === "new" || s?.running ? (s?.step ?? 0) : at}
              reached={s && !s.running ? s.step : -1}
              open={go2}
            />
          )}
          {ready &&
            (page === "new" || (page === "session" && s)) &&
            (at !== 3 || s?.running) && (
              <ModeSwitch
                mode={mode}
                set={decide}
                note={
                  s?.running
                    ? mode === "instant"
                      ? "The agents decide everything. Switch to HITL and they stop at the next decision."
                      : "They stop when it's your turn. Switch to Ultra-instant and they finish on their own."
                    : mode === "guided"
                      ? "The agents suggest. You decide on the skills and projects before anything is written."
                      : at > 0
                        ? "The agents take it from here. They keep what you ticked and chose, and decide the rest."
                        : "The agents decide everything: which skills count, which projects suit the job best, and every line. You get the finished page."
                }
              />
            )}
          {s?.behind > 8 && (
            <p className="warn mt-4">
              The database can't be reached right now. Your latest changes are
              safe in the running app, and it keeps trying to save them. Don't
              close it yet.
            </p>
          )}
          {ready && page === "new" && (
            <Input
              key={data.active_id || "none"}
              {...context}
              s={null}
              start={(p: Obj) =>
                advance("Starting", "", {
                  ...p,
                  profile_id: data.active_id,
                })
              }
            />
          )}
          {s && s.running && s.progress && (
            <Progress progress={s.progress} instant={mode === "instant"} />
          )}
          {s && !s.running && s.problem && (
            <div className="warn mt-4">
              {s.problem}
              {s.lighter &&
                " You can try again in a bit, or go on with lighter models, which write and check less well."}
              <div className="row flex-wrap mt-3">
                <button
                  className="btn"
                  onClick={() => advance("Trying again", "retry", {})}
                >
                  Try again
                </button>
                {s.lighter && (
                  <button
                    className="btn"
                    onClick={() =>
                      advance("Continuing", "retry", { light: true })
                    }
                  >
                    Continue with lighter models
                  </button>
                )}
                <button className="link" onClick={() => show("What happened")}>
                  What happened?
                </button>
              </div>
            </div>
          )}
          {s && !s.running && s.notice && (
            <p className="warn mt-4">{s.notice}</p>
          )}
          {s && !s.running && at === 0 && (
            <Input
              key={s.id}
              {...context}
              start={(p: Obj) => advance("Starting", "job", p)}
            />
          )}
          {page === "history" && (
            <>
              <div className="between mb-7">
                <h1>My resumes</h1>
                <button className="btn primary" onClick={() => go("new")}>
                  <Plus />
                  New resume
                </button>
              </div>
              <History {...context} sessions={data.sessions} forget={doom} />
            </>
          )}
          {(page === "library" || page === "hub") && (
            <Library
              key={page + (data.active_id || "")}
              {...context}
              hub={page === "hub"}
            />
          )}
          {s && !s.running && at === 1 && s.step > 0 && (
            <Skills key={s.id + s.updated} {...context} />
          )}
          {s && !s.running && at === 2 && s.step > 1 && (
            <Projects key={s.id} {...context} />
          )}
          {s && !s.running && at === 3 && s.draft && (
            <Editor key={s.id + s.drafted} {...context} />
          )}
        </div>
      </main>
      {doomed && (
        <Modal title="Delete this resume?" close={() => doom(null)}>
          <p>
            “{doomed.title}” and all its drafts will be deleted for good. Your
            profile and projects stay.
          </p>
          <div className="row mt-5 justify-end">
            <button className="btn" onClick={() => doom(null)}>
              Keep it
            </button>
            <button className="btn danger" onClick={() => forget(doomed)}>
              <Trash2 />
              Delete resume
            </button>
          </div>
        </Modal>
      )}
      {linking && (
        <Modal
          title={
            linking.owner_id === data.active_id
              ? "My project link"
              : "Add as my project"
          }
          close={() => link(null)}
        >
          <LinkForm
            key={linking.id}
            project={linking}
            data={data}
            save={saveLink}
          />
        </Modal>
      )}
      {dialog && (
        <Modal
          title={dialog}
          close={() => show("")}
          wide={["What happened", "Workspace details"].includes(dialog)}
        >
          {dialog === "Create profile" ? (
            <ProfileForm submit={createProfile} />
          ) : dialog === "Switch profile" ? (
            <>
              <p className="mb-4">
                Each profile has its own resumes and personal details. Everyone
                shares the Project Hub.
              </p>
              {target ? (
                <form
                  className="stack"
                  onSubmit={(e) => {
                    e.preventDefault();
                    loadProfile(target, password);
                  }}
                >
                  <label>
                    Password for {target.profile_name}
                    <input
                      autoFocus
                      type="password"
                      autoComplete="current-password"
                      className="field"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                    />
                  </label>
                  <div className="between">
                    <button
                      type="button"
                      className="link"
                      onClick={() => choose(null)}
                    >
                      Back
                    </button>
                    <button className="btn primary">Open profile</button>
                  </div>
                </form>
              ) : (
                <>
                  {data.profiles.map((v: Obj) => (
                    <button
                      className="item row w-full text-left"
                      key={v.id}
                      onClick={() => {
                        if (v.id === data.active_id) show("");
                        else if (v.locked) choose(v);
                        else loadProfile(v);
                      }}
                    >
                      <span className="tile">
                        {v.locked ? <LockKeyhole /> : <UserRound />}
                      </span>
                      <div className="flex-1">
                        <strong>
                          {v.sample ? "Sample profile" : v.profile_name}
                        </strong>
                        <p className="text-xs">
                          {v.sample
                            ? "For testing only"
                            : v.locked
                              ? "Password protected"
                              : "Open profile"}
                        </p>
                      </div>
                      {v.id === data.active_id ? <Check /> : <ChevronRight />}
                    </button>
                  ))}
                  <button
                    className="btn primary mt-4"
                    onClick={() => show("Create profile")}
                  >
                    <Plus />
                    Create profile
                  </button>
                </>
              )}
            </>
          ) : dialog === "Resume usage" ? (
            <>
              <Usage u={s?.usage} expanded />
              {data.models.map((m: Obj) => (
                <p key={m.name} className="text-xs">
                  {m.name}
                  {m.rates &&
                    ` · $${m.rates[0]} input, $${m.rates[2]} output per million tokens`}
                </p>
              ))}
            </>
          ) : dialog === "Workspace details" ? (
            <>
              <p>
                AI models ·{" "}
                {data.models.map((m: Obj) => m.name).join(", ") ||
                  "none, using simple rules"}
              </p>
              <p>Storage · {data.storage}</p>
              <p>PDF maker · {data.engine}</p>
              <h3 className="mt-5">Log</h3>
              <Log />
            </>
          ) : dialog === "What happened" ? (
            <Log id={s?.id} />
          ) : (
            <ol className="list-decimal pl-5 space-y-4">
              <li>
                Paste a job description. One agent lists what the employer
                screens for, another matches it to your projects with quotes as
                proof.
              </li>
              <li>
                Review the skills. Tick the gaps you really have, or add them
                all.
              </li>
              <li>
                Check the suggested projects. They come from everyone in the
                Project Hub. A work project goes under your most recent job
                unless you change it. A personal one shows your own GitHub link,
                which you add under My profile.
              </li>
              <li>
                A writer drafts the page and two reviewers compare every line
                with your projects. Edit it, then download the PDF or Word file.
              </li>
              <li>
                The switch at the top says who decides. With HITL you approve
                the skills and projects. With Ultra-instant the agents decide
                everything. You can flip it at any time, also while they work.
              </li>
            </ol>
          )}
        </Modal>
      )}
      {busy && (
        <div className="shade busy">
          <div className="btn">
            <LoaderCircle className="animate-spin" />
            {busy}…
          </div>
        </div>
      )}
      {(err || notice) && (
        <div
          role="alert"
          className={"toast " + (err ? "error" : "")}
          onClick={() => {
            E("");
            F("");
          }}
        >
          {!err && <Check />}
          {err || notice}
          <X />
        </div>
      )}
    </div>
  );
}
