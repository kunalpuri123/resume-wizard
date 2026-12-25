import { useState } from "react";
import {
  Plus,
  Pencil,
  Trash2,
  Download,
  UserRound,
  Folder,
  Link as LinkIcon,
  X,
} from "lucide-react";
import { api, Obj, Modal, same, split } from "./common";
import { LinkList } from "./links";
const captions: Obj = {
  project_name: "Project name",
  description: "Description",
  impact: "Result",
  tech_stack: "Tech stack",
  company_name: "Company",
  role_title: "Role",
  start_date: "Start date",
  end_date: "End date",
  repo_url: "Repository URL",
  profile_name: "Profile label",
  full_name: "Full name",
  email: "Email",
  phone: "Phone",
  location: "Location",
  linkedin: "LinkedIn",
  github: "GitHub",
  portfolio: "Portfolio",
  x: "X",
  base_summary: "Summary",
  school: "School",
  degree: "Degree",
  date: "Date",
  name: "Certification",
  category: "Category",
  values: "Items",
};
function field(
  k: string,
  value: any,
  update: (v: string) => void,
  required = false,
) {
  const props = {
    className: "field",
    maxLength: k === "base_summary" ? 1000 : undefined,
    required,
    value: value || "",
    onChange: (e: any) => update(e.target.value),
    placeholder: (
      {
        tech_stack: "Comma-separated",
        description:
          "What it does and how it works, how you tested and released it, who uses it and who you worked with",
        impact: "What came of it, with a number if you have one",
        company_name: "Acme",
        role_title: "Backend Engineer",
        start_date: "Jan 2023",
        end_date: "Present",
        values: "Comma-separated items",
      } as Obj
    )[k],
  };
  return (
    <label key={k}>
      {captions[k]}
      {required ? " *" : ""}
      {["description", "base_summary", "impact", "values"].includes(k) ? (
        <textarea {...props} rows={k === "description" ? 7 : undefined} />
      ) : (
        <input
          {...props}
          type={
            ["linkedin", "github", "portfolio", "repo_url", "x"].includes(k)
              ? "url"
              : k === "email"
                ? "email"
                : "text"
          }
        />
      )}
    </label>
  );
}
const facts = ["company_name", "role_title", "start_date", "end_date"];
/** Words a project gives the writer to work with. Below 60 its bullets come out short. */
export const said = (p: Obj) =>
  `${p.description || ""} ${p.impact || ""}`.split(/\s+/).filter(Boolean)
    .length;
export const jobLine = (j: Obj) =>
  [
    [j.role_title, j.company_name].filter(Boolean).join(" at "),
    [j.start_date, j.end_date].filter(Boolean).join(" – "),
  ]
    .filter(Boolean)
    .join(" · ");
/** Pick one of my jobs, or describe a new one. 'fallback' names what happens without a choice. */
function JobPicker({
  jobs,
  value,
  set,
  isNew,
  setNew,
  draft,
  setDraft,
  fallback,
}: Obj) {
  return (
    <>
      <label>
        {fallback
          ? "Which job should it go under?"
          : "Which of your jobs was this in? *"}
        <select
          className="field"
          required={!fallback}
          value={isNew ? "new" : value}
          onChange={(e) => {
            setNew(e.target.value === "new");
            set(e.target.value === "new" ? "" : e.target.value);
          }}
        >
          <option value="" disabled={!fallback}>
            {fallback || "Choose a job"}
          </option>
          {jobs.map((j: Obj) => (
            <option key={j.id} value={j.id}>
              {jobLine(j)}
            </option>
          ))}
          <option value="new">Another job…</option>
        </select>
      </label>
      {isNew && (
        <div className="grid sm:grid-cols-2 gap-3">
          {facts.map((k) =>
            field(
              k,
              draft[k],
              (v) => setDraft({ ...draft, [k]: v }),
              !k.endsWith("date"),
            ),
          )}
        </div>
      )}
    </>
  );
}
/** Which of my jobs a shared work project goes under. Optional: the default is my latest job. */
export function JobForm({ project, owner, profile, submit }: Obj) {
  const link = profile.employment?.[project.id] || {},
    jobs = profile.jobs || [];
  const [job, setJob] = useState(link.job_id || ""),
    [isNew, setNew] = useState(!jobs.length),
    [draft, setDraft] = useState<Obj>({}),
    [part, setPart] = useState(link.part || "");
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        submit({
          project_id: project.id,
          part,
          ...(isNew ? { job: draft } : { job_id: job }),
        });
      }}
    >
      <p>
        On your resume it goes under one of your own jobs
        {owner && `, never under ${owner}'s employer`}.
        {owner && ` The app keeps showing that it came from ${owner}.`}
      </p>
      <JobPicker
        jobs={jobs}
        value={job}
        set={setJob}
        isNew={isNew}
        setNew={setNew}
        draft={draft}
        setDraft={setDraft}
        fallback="My most recent job (default)"
      />
      <label>
        What did you do on it? (optional)
        <textarea
          className="field"
          maxLength={600}
          placeholder="I built the retrieval part and wrote its tests"
          value={part}
          onChange={(e) => setPart(e.target.value)}
        />
        <small>
          If you fill this in, the writer sticks to it. Leave it empty to use
          everything the project says.
        </small>
      </label>
      <button className="btn primary">Save</button>
    </form>
  );
}
export function ProjectForm({
  project,
  type,
  jobs = [],
  submit,
  children,
}: Obj) {
  const mine = jobs.find(
    (j: Obj) =>
      same(j.company_name, project?.company_name || "") &&
      same(j.role_title, project?.role_title || ""),
  );
  const [job, setJob] = useState(mine?.id || ""),
    [isNew, setNew] = useState(!jobs.length || (!!project && !mine)),
    [draft, setDraft] = useState<Obj>(project || {});
  const [p, P] = useState<Obj>(
    project || {
      id: crypto.randomUUID(),
      project_type: type || "professional",
    },
  );
  const [stack, T] = useState(p.tech_stack?.join(", ") || "");
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        const work = p.project_type === "professional",
          chosen = isNew ? draft : jobs.find((j: Obj) => j.id === job) || {};
        submit({
          ...p,
          ...Object.fromEntries(
            facts.map((k) => [k, work ? chosen[k] || null : null]),
          ),
          tech_stack: split(stack),
          impact: p.impact || null,
          repo_url: work ? null : p.repo_url || null,
        });
      }}
    >
      {!type && (
        <label>
          Type
          <select
            className="field"
            value={p.project_type}
            onChange={(e) => P({ ...p, project_type: e.target.value })}
          >
            <option value="professional">Professional</option>
            <option value="personal">Personal</option>
          </select>
        </label>
      )}
      {["project_name", "description", "impact"].map((k) =>
        field(k, p[k], (v) => P({ ...p, [k]: v }), k !== "impact"),
      )}
      <small>
        {said(p)} words. Around 100 gives the writer enough for full bullets,
        because it never adds anything you didn't write here.
      </small>
      {field("tech_stack", stack, T)}
      {p.project_type === "professional" ? (
        <JobPicker
          jobs={jobs}
          value={job}
          set={setJob}
          isNew={isNew}
          setNew={setNew}
          draft={draft}
          setDraft={setDraft}
        />
      ) : (
        field("repo_url", p.repo_url, (v) => P({ ...p, repo_url: v }))
      )}
      {children}
      <button className="btn primary">Save project</button>
    </form>
  );
}
export function ProfileForm({ profile, submit, locked = false }: Obj) {
  const [protect, setProtect] = useState(!profile);
  const [password, setPassword] = useState("");
  const [p, P] = useState<Obj>(
    profile || {
      personal_info: {},
      education: [],
      certifications: [],
      base_summary: "",
    },
  );
  const convert = (obj: Obj) =>
    Object.entries(obj || {}).map(([category, values]) => ({
      category,
      values: values.join(", "),
    }));
  const [groups, G] = useState<Obj>({
    jobs: p.jobs || [],
    base_skills: convert(p.base_skills),
    education: p.education,
    certifications: p.certifications,
    other_sections: convert(p.other_sections),
  });
  const dict = (key: string) =>
    Object.fromEntries(
      groups[key].map((r: Obj) => [r.category, split(r.values)]),
    );
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        submit({
          ...p,
          ...(protect ? { password } : {}),
          jobs: groups.jobs,
          education: groups.education,
          certifications: groups.certifications,
          base_skills: dict("base_skills"),
          other_sections: dict("other_sections"),
        });
      }}
    >
      <div className="grid sm:grid-cols-2 gap-3">
        {field(
          "profile_name",
          p.profile_name,
          (v) => P({ ...p, profile_name: v }),
          true,
        )}
        {[
          "full_name",
          "email",
          "location",
          "phone",
          "linkedin",
          "github",
          "portfolio",
          "x",
        ].map((k) =>
          field(
            k,
            p.personal_info[k],
            (v) => P({ ...p, personal_info: { ...p.personal_info, [k]: v } }),
            ["email", "full_name"].includes(k),
          ),
        )}
      </div>
      {field("base_summary", p.base_summary, (v) =>
        P({ ...p, base_summary: v }),
      )}
      {Object.entries({
        jobs: "Jobs",
        base_skills: "Skills",
        education: "Education",
        certifications: "Certifications",
        other_sections: "Additional sections",
      }).map(([k, title]) => (
        <section key={k}>
          <div className="between">
            <h3>{title}</h3>
            <button
              type="button"
              className="link"
              onClick={() =>
                G({
                  ...groups,
                  [k]: [
                    ...groups[k],
                    k === "jobs" ? { id: crypto.randomUUID() } : {},
                  ],
                })
              }
            >
              <Plus />
              Add
            </button>
          </div>
          {k === "education" && (
            <p className="text-xs mt-1">
              School years, such as 10th or 12th, are left off the resume once
              there's a degree here.
            </p>
          )}
          {groups[k].map((r: Obj, i: number) => (
            <div key={r.id || i} className="item flex gap-2">
              <div className="grid sm:grid-cols-2 gap-2 flex-1">
                {(k === "jobs"
                  ? [...facts, "location"]
                  : k === "education"
                    ? ["school", "degree", "location", "date"]
                    : k === "certifications"
                      ? ["name", "date"]
                      : ["category", "values"]
                ).map((x) =>
                  field(
                    x,
                    r[x],
                    (v) =>
                      G({
                        ...groups,
                        [k]: groups[k].map((a: Obj, n: number) =>
                          n === i ? { ...a, [x]: v } : a,
                        ),
                      }),
                    !["location", "date", "start_date", "end_date"].includes(x),
                  ),
                )}
              </div>
              <button
                type="button"
                aria-label="Remove entry"
                className="icon"
                onClick={() =>
                  G({
                    ...groups,
                    [k]: groups[k].filter((_: any, n: number) => i !== n),
                  })
                }
              >
                <X />
              </button>
            </div>
          ))}
        </section>
      ))}
      <section>
        <label className="row">
          <input
            type="checkbox"
            checked={protect}
            onChange={(e) => setProtect(e.target.checked)}
          />
          {locked
            ? "Change profile password"
            : "Protect this profile with a password"}
        </label>
        {protect ? (
          <label className="block mt-3">
            New password
            <input
              type="password"
              className="field"
              autoComplete="new-password"
              required
              minLength={8}
              maxLength={256}
              placeholder="At least 8 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
        ) : (
          !locked && (
            <p className="mt-2">
              Anyone in this workspace can open an unprotected profile.
            </p>
          )
        )}
        <p className="text-xs mt-3">
          Your profile label is visible to everyone in this workspace.
        </p>
      </section>
      <button className="btn primary">Save profile</button>
    </form>
  );
}
export function Library({
  data,
  run,
  refresh,
  flash,
  activate,
  go,
  hub,
  create,
  switcher,
  link,
}: Obj) {
  const [modal, M] = useState<Obj | null>(null),
    [user, U] = useState(""),
    [repos, setRepos] = useState<Obj[] | null>(null),
    [picked, setPicked] = useState<string[]>([]),
    [whose, W] = useState("all"),
    [q, Q] = useState("");
  const profile = data.templates[0];
  const sample = data.active?.sample;
  const projects = data.projects.filter(
    (p: Obj) => !data.sample_ids.includes(p.id),
  );
  const mine = (p: Obj) => !p.owner_id || p.owner_id === data.active_id,
    owner = (p: Obj) =>
      data.profiles.find((x: Obj) => x.id === p.owner_id)?.profile_name || "",
    thin = (p: Obj) => said(p) < 60 || !p.impact;
  const work = projects.filter((p: Obj) => p.project_type === "professional");
  const people: Obj[] = [
      { id: "all", name: "Everyone" },
      ...data.profiles
        .filter((x: Obj) => !x.sample)
        .map((x: Obj) => ({ id: x.id, name: x.profile_name })),
      { id: "", name: "No owner" },
    ]
      .map((x) => ({
        ...x,
        count: projects.filter(
          (p: Obj) => x.id === "all" || (p.owner_id || "") === x.id,
        ).length,
      }))
      .filter((x) => x.id || x.count),
    shown = projects.filter(
      (v: Obj) =>
        (whose === "all" || (v.owner_id || "") === whose) &&
        JSON.stringify(v).toLowerCase().includes(q.toLowerCase()),
    );
  /** Where a work project goes on my resume. The server decides, so every screen agrees. */
  const place = (p: Obj) => {
    const at = data.places?.[p.id];
    return at && jobLine(at)
      ? `Goes under ${jobLine(at)}${at.guessed ? ", your most recent job" : ""}`
      : "Goes under Projects, until your profile has a job";
  };
  /** My own link to a personal project. Editing one opens with it, never with someone else's. */
  const own = (p: Obj) => data.links?.[p.id],
    added = (p: Obj) => p.owner_id === data.active_id,
    toEdit = (p: Obj) => (own(p) ? { ...p, repo_url: own(p).url } : p),
    linkTo = (p: Obj) => {
      M(null);
      link(p);
    };
  async function finish(msg: string) {
    await refresh();
    M(null);
    flash(msg);
  }
  function saveProfile(body: Obj) {
    run("Saving your profile", async () => {
      activate(await api("templates", body));
      await finish("Your profile was updated");
    });
  }
  return (
    <>
      <div className="between mb-2">
        <h1>{hub ? "Project Hub" : "My profile"}</h1>
        {hub ? (
          <div className="row">
            <button
              className="btn"
              disabled={!profile || sample}
              onClick={() => {
                setRepos(null);
                setPicked([]);
                M({ sync: true });
              }}
            >
              <Download />
              Import from GitHub
            </button>
            <button
              className="btn primary"
              disabled={!profile || sample}
              onClick={() => M({})}
            >
              <Plus />
              Add project
            </button>
          </div>
        ) : (
          <button className="btn" onClick={switcher}>
            <UserRound />
            Switch profile
          </button>
        )}
      </div>
      <p className="mb-7">
        {hub
          ? "Everyone's projects, in one place. Every profile can open and use all of them. Only the person who added one can change it."
          : "Your details, jobs and skills. Saved resumes keep the details they were made with."}
      </p>
      {hub ? (
        <section className="panel">
          <div className="between mb-4">
            <h2>
              Shared projects <small>({projects.length})</small>
            </h2>
            <button className="link" onClick={() => run("Refreshing", refresh)}>
              Refresh
            </button>
          </div>
          <div className="people" role="group" aria-label="Show projects from">
            {people.map((x) => (
              <button
                key={x.id}
                className={"chip " + (whose === x.id ? "on" : "")}
                aria-pressed={whose === x.id}
                onClick={() => W(x.id)}
              >
                {x.name} <small>{x.count}</small>
              </button>
            ))}
          </div>
          <input
            className="field mb-3"
            placeholder="Search projects, companies or skills"
            value={q}
            onChange={(e) => Q(e.target.value)}
          />
          {!shown.length && (
            <div className="blank">
              {q
                ? "No matches found."
                : whose !== "all"
                  ? "No projects added yet."
                  : "Add your first shared project or import from GitHub."}
            </div>
          )}
          {shown.map((v: Obj) => (
            <div key={v.id} className="item row max-sm:flex-wrap">
              <span className="tile">
                <Folder />
              </span>
              <div className="flex-1 min-w-0 !whitespace-normal">
                <strong className="row flex-wrap !gap-2">
                  <button className="open" onClick={() => M({ view: v })}>
                    {v.project_name}
                  </button>
                  {owner(v) && !mine(v) && (
                    <span className="owner">From {owner(v)}</span>
                  )}
                  {!added(v) && own(v)?.url && (
                    <span className="score mini" title={own(v).url}>
                      Your link is added
                    </span>
                  )}
                  {thin(v) && (
                    <span
                      className="score mini low"
                      title="Say what it does and what came of it, so it can be matched and written about"
                    >
                      Needs detail
                    </span>
                  )}
                </strong>
                <p>
                  {[
                    v.project_type === "professional" ? "Work" : "Personal",
                    v.tech_stack.slice(0, 8).join(", "),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
              {!added(v) && !sample && own(v) && !own(v).url && (
                <button
                  className="btn max-sm:w-full"
                  aria-label={`Add ${v.project_name} as my project`}
                  onClick={() => linkTo(v)}
                >
                  <LinkIcon />
                  Add as my project
                </button>
              )}
              {profile && mine(v) && !sample && (
                <>
                  <button
                    className="icon"
                    aria-label={"Edit " + v.project_name}
                    onClick={() => M({ item: toEdit(v) })}
                  >
                    <Pencil />
                  </button>
                  <button
                    className="icon"
                    aria-label={"Delete " + v.project_name}
                    onClick={() => M({ item: v, delete: true })}
                  >
                    <Trash2 />
                  </button>
                </>
              )}
            </div>
          ))}
          {sample && (
            <p className="mt-4 text-xs">
              Fictional projects are available only during sample runs. They are
              excluded from this shared list.
            </p>
          )}
        </section>
      ) : (
        <>
          {sample || !profile ? (
            <section className="panel">
              <h2>
                {sample
                  ? "You’re using the sample profile"
                  : "Choose your profile"}
              </h2>
              <p className="my-3">
                Create a personal profile for your own resumes, or switch to an
                existing one.
              </p>
              <button className="btn primary" onClick={create}>
                <Plus />
                Create profile
              </button>
            </section>
          ) : (
            <>
              <section className="panel mb-5">
                <div className="between">
                  <div className="row">
                    <span className="tile">
                      <UserRound />
                    </span>
                    <div>
                      <h2>{profile.personal_info.full_name}</h2>
                      <p>{profile.personal_info.email}</p>
                    </div>
                  </div>
                  <button className="btn" onClick={() => M({ profile: true })}>
                    <Pencil />
                    Edit profile
                  </button>
                </div>
                {!data.active.locked && (
                  <p className="warn mt-4">
                    This profile is open. Set a password under Edit profile to
                    restrict access.
                  </p>
                )}
                {profile.base_summary && (
                  <p className="mt-4">{profile.base_summary}</p>
                )}
                {Object.entries(profile.base_skills).map(([k, v]: any) => (
                  <div key={k} className="mt-3">
                    <strong>{k}</strong>
                    <p>{v.join(", ")}</p>
                  </div>
                ))}
              </section>
              <section className="panel">
                <h2>My jobs</h2>
                <p className="mt-2 mb-4">
                  Your work projects appear under these, newest first.
                </p>
                {(profile.jobs || []).map((j: Obj) => (
                  <div key={j.id} className="item">
                    <strong>{jobLine(j)}</strong>
                    <p>
                      {work
                        .filter(
                          (p: Obj) =>
                            profile.employment?.[p.id]?.job_id === j.id,
                        )
                        .map((p: Obj) => p.project_name)
                        .join(", ") || "No projects yet"}
                    </p>
                  </div>
                ))}
                <button
                  className="btn mt-3"
                  onClick={() => M({ profile: true })}
                >
                  <Plus />
                  Add or edit jobs
                </button>
              </section>
              {work.length > 0 && (
                <section className="panel mt-5">
                  <h2>Where work projects go</h2>
                  <p className="mt-2 mb-4">
                    Any work project in the hub can go on your resume. It's
                    listed under your most recent job unless you choose another
                    one here.
                  </p>
                  {work.map((p: Obj) => (
                    <div key={p.id} className="item between">
                      <div>
                        <strong className="row flex-wrap !gap-2">
                          <button
                            className="open"
                            onClick={() => M({ view: p })}
                          >
                            {p.project_name}
                          </button>
                          {!mine(p) && (
                            <span className="owner">From {owner(p)}</span>
                          )}
                        </strong>
                        <p>{place(p)}</p>
                      </div>
                      <button
                        className="btn"
                        onClick={() => M({ role: true, item: p })}
                      >
                        Change job
                      </button>
                    </div>
                  ))}
                </section>
              )}
              <LinkList
                data={data}
                link={linkTo}
                open={(p: Obj) => M({ view: p })}
              />
              <div className="between mt-5">
                <button className="link" onClick={create}>
                  <Plus />
                  Create another profile
                </button>
                <button
                  className="link"
                  onClick={() =>
                    M({ delete: true, profile: true, item: profile })
                  }
                >
                  Delete profile
                </button>
              </div>
            </>
          )}
        </>
      )}
      {modal && (
        <Modal
          close={() => M(null)}
          title={
            modal.view
              ? modal.view.project_name
              : modal.delete
                ? modal.profile
                  ? "Delete this profile?"
                  : "Delete for everyone?"
                : modal.profile
                  ? "Edit my profile"
                  : modal.role
                    ? "Where " + modal.item.project_name + " goes"
                    : modal.sync
                      ? "Import from GitHub"
                      : modal.item
                        ? "Edit project"
                        : "Add a project"
          }
        >
          {modal.view ? (
            <div className="stack !gap-4">
              <p>
                {modal.view.project_type === "professional"
                  ? "Work project"
                  : "Personal project"}
                {" · "}
                {owner(modal.view)
                  ? `Added by ${owner(modal.view)}`
                  : "No owner, so anyone can edit it"}
                {jobLine(modal.view) && ` · ${jobLine(modal.view)}`}
              </p>
              <div>
                <h4>What it does</h4>
                <p className="!text-inherit">{modal.view.description}</p>
              </div>
              <div>
                <h4>What came of it</h4>
                <p className={modal.view.impact ? "!text-inherit" : ""}>
                  {modal.view.impact || "Nothing added yet."}
                </p>
              </div>
              <div>
                <h4>Built with</h4>
                <div className="needs">
                  {modal.view.tech_stack.map((t: string) => (
                    <span key={t}>{t}</span>
                  ))}
                </div>
              </div>
              {modal.view.repo_url && (
                <a
                  className="link"
                  href={modal.view.repo_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {mine(modal.view) || !owner(modal.view)
                    ? "Repository"
                    : `${owner(modal.view)}'s repository`}{" "}
                  ↗
                </a>
              )}
              {!sample && own(modal.view) && !added(modal.view) && (
                <div>
                  <h4>On your resume</h4>
                  {own(modal.view).url ? (
                    <a
                      className="link"
                      href={own(modal.view).url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Your link ↗
                    </a>
                  ) : (
                    <p>Shown without a link, until you add your own.</p>
                  )}
                </div>
              )}
              {profile &&
                !sample &&
                modal.view.project_type === "professional" && (
                  <div>
                    <h4>On your resume</h4>
                    <p>{place(modal.view)}.</p>
                  </div>
                )}
              {!sample && profile && (
                <div className="row">
                  {modal.view.project_type === "professional" && (
                    <button
                      className="btn"
                      onClick={() => M({ role: true, item: modal.view })}
                    >
                      Change job
                    </button>
                  )}
                  {own(modal.view) && !added(modal.view) && (
                    <button
                      className="btn"
                      onClick={() => linkTo(modal.view)}
                    >
                      <LinkIcon />
                      {own(modal.view).url
                        ? "Change your link"
                        : "Add as my project"}
                    </button>
                  )}
                  {mine(modal.view) && (
                    <button
                      className="btn"
                      onClick={() => M({ item: toEdit(modal.view) })}
                    >
                      <Pencil />
                      Edit project
                    </button>
                  )}
                </div>
              )}
            </div>
          ) : modal.sync ? (
            <>
              <form
                className="row"
                onSubmit={(e) => {
                  e.preventDefault();
                  run("Looking on GitHub", async () =>
                    setRepos(await api("repos/" + encodeURIComponent(user))),
                  );
                }}
              >
                <input
                  className="field !mt-0"
                  placeholder="GitHub username"
                  aria-label="GitHub username"
                  value={user}
                  onChange={(e) => U(e.target.value.trim())}
                />
                <button className="btn" disabled={!user}>
                  Find
                </button>
              </form>
              <p className="mt-3">
                Choose up to 10. The app reads each README to describe what the
                project does and what came of it. Check the result afterwards.
              </p>
              {repos?.map((r) => (
                <label key={r.name} className="item row">
                  <input
                    type="checkbox"
                    disabled={
                      r.added ||
                      (picked.length >= 10 && !picked.includes(r.name))
                    }
                    checked={r.added || picked.includes(r.name)}
                    onChange={(e) =>
                      setPicked(
                        e.target.checked
                          ? [...picked, r.name]
                          : picked.filter((x) => x !== r.name),
                      )
                    }
                  />
                  <span className="min-w-0 !whitespace-normal">
                    <strong>{r.title}</strong>{" "}
                    <small>
                      {r.added
                        ? "Already imported"
                        : [r.language, r.about].filter(Boolean).join(" · ")}
                    </small>
                  </span>
                </label>
              ))}
              {repos && !repos.length && (
                <p className="mt-3">No public repositories found.</p>
              )}
              {repos && repos.length > 0 && (
                <button
                  className="btn primary mt-4"
                  disabled={!picked.length}
                  onClick={() =>
                    run("Reading the READMEs", async () => {
                      const r = await api("repos", { names: picked });
                      await finish(
                        `${r.added} imported` +
                          (r.empty.length
                            ? `. Nothing to read in ${r.empty.join(", ")}`
                            : ""),
                      );
                    })
                  }
                >
                  Import {picked.length || ""}
                </button>
              )}
            </>
          ) : modal.delete ? (
            <>
              <p>
                {modal.profile
                  ? `This also deletes your ${data.sessions.length} saved resume${data.sessions.length === 1 ? "" : "s"}. Projects you added stay in the Project Hub. This can't be undone.`
                  : modal.item.project_name +
                    " will be removed for everyone. Resumes that already use it keep it."}
              </p>
              <button
                className="btn mt-4"
                onClick={() =>
                  run("Deleting", async () => {
                    await api(
                      "library/" +
                        (modal.profile ? "resume_template" : "projects") +
                        "/" +
                        modal.item.id,
                      undefined,
                      "DELETE",
                    );
                    if (modal.profile) {
                      activate({});
                      go("new");
                    }
                    await finish("Deleted");
                  })
                }
              >
                Delete
              </button>
            </>
          ) : modal.role ? (
            <JobForm
              project={modal.item}
              owner={mine(modal.item) ? "" : owner(modal.item)}
              profile={profile}
              submit={(body: Obj) =>
                run("Saving", async () => {
                  await api("roles", body);
                  await finish("Saved");
                })
              }
            />
          ) : modal.profile ? (
            <ProfileForm
              profile={profile}
              locked={data.active.locked}
              submit={saveProfile}
            />
          ) : (
            <>
              <p className="mb-4">
                Everyone can use this project. The more it says about what was
                built and what came of it, the better it matches and reads.
              </p>
              <ProjectForm
                project={modal.item}
                jobs={profile?.jobs}
                submit={(v: Obj) =>
                  run("Saving project", async () => {
                    await api("projects", v);
                    await finish("Project saved");
                  })
                }
              />
            </>
          )}
        </Modal>
      )}
    </>
  );
}
