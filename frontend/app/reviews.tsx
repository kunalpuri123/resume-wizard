import { useState } from "react";
import {
  ArrowRight,
  Plus,
  X,
  RefreshCw,
  ArrowLeftRight,
  BriefcaseBusiness,
  Folder,
  Check,
  Undo2,
  UserRound,
  Sparkles,
} from "lucide-react";
import {
  Obj,
  Modal,
  api,
  fitClass,
  groups,
  same,
  split,
  useKept,
  weights,
} from "./common";
import { JobForm, ProjectForm, jobLine, said } from "./library";

const real = ["skill", "practice", "people"];
/** Where the proof for a requirement comes from, in a few words. */
function proofOf(n: Obj, names: Obj) {
  if (n.on_profile) return "On your profile";
  const direct = n.shown.filter((x: Obj) => x.strength === "direct"),
    best = direct.length ? direct : n.shown;
  if (!best.length) return "";
  const where = names[best[0].project] || "a project",
    more = best.length - 1;
  return `${direct.length ? "Shown in" : "Close match in"} ${where}${more ? ` and ${more} more` : ""}`;
}

export function Skills({ s, data, advance, next, mode }: Obj) {
  const agents = mode === "instant";
  const first: {
    title: string;
    needs: Obj[];
    confirmed: string[];
    notes: Obj;
  } = {
    title: s.job.title,
    needs: s.needs.map((n: Obj) => ({
      id: n.id,
      phrase: n.phrase,
      weight: n.weight,
      on: n.on,
    })),
    confirmed: s.confirmed,
    notes: Object.fromEntries(
      s.answers.map((a: Obj) => [a.question, a.answer]),
    ),
  };
  const [a, set, forget] = useKept(`skills-${s.id}-${s.updated}`, first);
  const [text, T] = useState("");
  const known: Obj = Object.fromEntries(s.needs.map((n: Obj) => [n.id, n])),
    names = Object.fromEntries(
      data.projects.map((p: Obj) => [p.id, p.project_name]),
    ),
    full = a.needs.map((n) => ({
      kind: "skill",
      on_profile: "",
      shown: [],
      ...known[n.id],
      ...n,
    })) as Obj[],
    live = full.filter((n) => n.on && n.kind !== "qualification"),
    gaps = live.filter((n) => !n.on_profile && !n.shown.length),
    addable = gaps.filter((n) => real.includes(n.kind)),
    all =
      addable.length > 0 && addable.every((n) => a.confirmed.includes(n.id)),
    checks = full.filter((n) => n.on && n.kind === "qualification");
  const ask = (n: Obj) => `Where did you use ${n.phrase}, and for what?`;
  const change = (id: string, v: Obj) =>
    set({
      ...a,
      needs: a.needs.map((n) => (n.id === id ? { ...n, ...v } : n)),
    });
  const tick = (id: string, on: boolean) =>
    set({
      ...a,
      confirmed: on
        ? [...a.confirmed, id]
        : a.confirmed.filter((x) => x !== id),
    });
  function add() {
    const fresh = split(text).filter(
      (t) => !a.needs.some((n) => same(n.phrase, t)),
    );
    if (fresh.length)
      set({
        ...a,
        needs: [
          ...a.needs,
          ...fresh.map((phrase) => ({
            id: "U" + crypto.randomUUID().slice(0, 8),
            phrase,
            weight: "important",
            on: true,
          })),
        ],
      });
    T("");
  }
  const changed = JSON.stringify(a) !== JSON.stringify(first);
  function submit() {
    if (!changed && s.step > 1 && !agents) return next();
    const ids = gaps.map((n) => n.id),
      confirmed = a.confirmed.filter((id) => ids.includes(id));
    advance(agents ? "Handing over" : "Choosing projects", "skills", {
      mode,
      job_title: a.title,
      needs: a.needs,
      confirmed,
      answers: gaps
        .filter((n) => confirmed.includes(n.id) && a.notes[ask(n)]?.trim())
        .map((n) => ({ question: ask(n), answer: a.notes[ask(n)] })),
    }).then((ok: boolean) => ok && forget());
  }
  return (
    <>
      <div className="heading between">
        <div>
          <h1>Review skills</h1>
          <p>
            {[s.job.seniority, s.job.location].filter(Boolean).join(" · ") ||
              "Check what this job asks for against what you can show."}
          </p>
        </div>
        <span
          className="score"
          title="How much of what this job asks for your profile and projects already show, counting required skills most"
        >
          {s.match}% match
        </span>
      </div>
      <div className="panel stack">
        <label>
          Job title
          <input
            className="field"
            maxLength={160}
            value={a.title}
            onChange={(e) => set({ ...a, title: e.target.value })}
          />
          {!s.job.sure && (
            <small>
              The ad doesn't state a title, so this is a suggestion.
            </small>
          )}
        </label>
        <div>
          <h3>What this job asks for</h3>
          <p className="text-xs mt-1">
            Point at an item to see your proof. Remove anything the ad doesn't
            really need.
          </p>
        </div>
        {groups(live).map((g) => {
          return (
            <div key={g.title}>
              <h4>{g.title}</h4>
              <div className="needs">
                {g.items.map((n) => {
                  const proof = proofOf(n, names),
                    mine = a.confirmed.includes(n.id);
                  return (
                    <span
                      key={n.id}
                      className={
                        proof.startsWith("Close")
                          ? "near"
                          : proof || mine
                            ? "yes"
                            : ""
                      }
                      title={
                        n.shown[0]?.quote && !n.on_profile
                          ? `${proof}: “${n.shown[0].quote}”`
                          : proof ||
                            (mine ? "You confirmed this" : "No proof yet")
                      }
                    >
                      {(proof || mine) && <Check />}
                      {n.phrase}
                      <button
                        aria-label={"Ignore " + n.phrase}
                        onClick={() => change(n.id, { on: false })}
                      >
                        <X />
                      </button>
                    </span>
                  );
                })}
              </div>
            </div>
          );
        })}
        <div className="row">
          <input
            className="field !mt-0"
            placeholder="Add a skill the ad implies, then press Enter"
            value={text}
            onChange={(e) => T(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add();
              }
            }}
          />
          <button className="btn" disabled={!text.trim()} onClick={add}>
            <Plus />
            Add
          </button>
        </div>
        {full.some((n) => !n.on) && (
          <div>
            <h4>Ignored, click to bring back</h4>
            <div className="needs">
              {full
                .filter((n) => !n.on)
                .map((n) => (
                  <button
                    key={n.id}
                    title="Bring it back"
                    onClick={() => change(n.id, { on: true })}
                  >
                    <Undo2 />
                    {n.phrase}
                  </button>
                ))}
            </div>
          </div>
        )}
        <details>
          <summary>Original description</summary>
          <p className="whitespace-pre-wrap mt-3">{s.raw_jd_text}</p>
        </details>
      </div>
      <section className="panel mt-4">
        <div className="between">
          <h2>
            Skill gaps {gaps.length > 0 && <small>({gaps.length})</small>}
          </h2>
          {addable.length > 0 && (
            <button
              className="btn"
              onClick={() =>
                set({
                  ...a,
                  confirmed: all
                    ? a.confirmed.filter(
                        (id) => !addable.some((n) => n.id === id),
                      )
                    : [
                        ...new Set([
                          ...a.confirmed,
                          ...addable.map((n) => n.id),
                        ]),
                      ],
                })
              }
            >
              {all ? <X /> : <Plus />}
              {all ? "Clear all" : `Add all (${addable.length})`}
            </button>
          )}
        </div>
        <p className="mt-1 mb-3">
          {gaps.length
            ? "The ad asks for these, but nothing on your profile or in the Project Hub shows them. Tick the ones you have. The rest stay off your resume."
            : "Your profile and the Project Hub cover everything this job asks for."}
        </p>
        {gaps.map((n) => {
          const on = a.confirmed.includes(n.id);
          return (
            <div className="item" key={n.id}>
              <label className="between">
                <span>
                  {n.phrase}{" "}
                  <small>
                    {n.kind === "domain"
                      ? "Industry"
                      : n.kind === "people"
                        ? "People skill"
                        : weights[n.weight]}
                  </small>
                </span>
                <span className="row text-xs">
                  <input
                    type="checkbox"
                    checked={on}
                    onChange={(e) => tick(n.id, e.target.checked)}
                  />
                  I have this
                </span>
              </label>
              {on && (
                <input
                  className="field"
                  aria-label={ask(n)}
                  maxLength={1000}
                  placeholder="Where did you use it, and for what? (optional, gives the writer something to work with)"
                  value={a.notes[ask(n)] || ""}
                  onChange={(e) =>
                    set({
                      ...a,
                      notes: { ...a.notes, [ask(n)]: e.target.value },
                    })
                  }
                />
              )}
            </div>
          );
        })}
      </section>
      {checks.length > 0 && (
        <section className="panel mt-4">
          <h2>Check these yourself</h2>
          <p className="mt-1 mb-3">
            They don't change the resume text.
            {s.degrees.length > 0 && ` On your profile: ${s.degrees[0]}.`}
          </p>
          <div className="needs">
            {checks.map((n) => (
              <span key={n.id}>{n.phrase}</span>
            ))}
          </div>
        </section>
      )}
      <div className="bar">
        <button className="btn primary" onClick={submit}>
          {agents
            ? "Let the agents finish"
            : !changed && s.step > 1
              ? "Next: projects"
              : s.step > 1
                ? "Update projects"
                : "Continue to projects"}
          <ArrowRight />
        </button>
      </div>
    </>
  );
}

export function Projects({
  s,
  data,
  advance,
  quiet,
  next,
  run,
  refresh,
  receive,
  mode,
  link,
}: Obj) {
  const agents = mode === "instant";
  const [steer, S] = useState(s.steering || ""),
    [results, R] = useState<Obj>(s.results || {}),
    [picker, P] = useState<Obj | null>(null),
    [creating, C] = useState(false),
    [save, B] = useState(true),
    [role, setRole] = useState<Obj | null>(null),
    [detail, setDetail] = useState<Obj | null>(null),
    [q, Q] = useState("");
  const items: Obj[] = s.picks,
    options: Obj = Object.fromEntries(s.options.map((o: Obj) => [o.id, o])),
    owners: Obj = Object.fromEntries(
      data.profiles.map((p: Obj) => [p.id, p.profile_name]),
    ),
    from = (p: Obj) =>
      p.owner_id && p.owner_id !== s.profile_id
        ? owners[p.owner_id] || "someone else"
        : "",
    needs: Obj = Object.fromEntries(s.needs.map((n: Obj) => [n.id, n])),
    asked = s.needs.filter((n: Obj) => n.on && n.kind !== "qualification"),
    covered = new Set(items.flatMap((p) => p.covers)),
    // Projects set aside earlier that fit better than what is listed now.
    better = data.projects
      .filter((p: Obj) => {
        if (!s.excluded.includes(p.id) || !(options[p.id]?.fit >= 8))
          return false;
        const now = items.filter((x) => x.project_type === p.project_type);
        return (
          now.length < (p.project_type === "personal" ? 2 : 3) ||
          now.some((x) => (options[x.id]?.fit ?? x.fit) < options[p.id].fit)
        );
      })
      .sort((x: Obj, y: Obj) => options[y.id].fit - options[x.id].fit),
    changed =
      JSON.stringify(items.map((p) => p.id)) !==
        JSON.stringify((s.draft?.entries || []).map((e: Obj) => e.id)) ||
      JSON.stringify(results) !== JSON.stringify(s.results || {}) ||
      steer !== (s.steering || "");
  const send = (action: string, keep: Obj[], more: Obj = {}) => ({
    action,
    mode,
    keep: keep.map((p) => p.id),
    excluded: [],
    manual: [],
    steering: steer,
    results,
    ...more,
  });
  const store = (keep: Obj[], more: Obj = {}) =>
    quiet("projects", send("save", keep, more));
  function pick(p: Obj, more: Obj = {}) {
    store(
      picker?.swap
        ? items.map((x) => (x.id === picker.swap.id ? p : x))
        : [...items, p],
      { excluded: picker?.swap ? [picker.swap.id] : [], ...more },
    );
    P(null);
    C(false);
    Q("");
  }
  function add(p: Obj) {
    run("Adding project", async () => {
      if (save) {
        p = await api("projects", p);
        await refresh();
        pick(p);
      } else pick(p, { manual: [p] });
    });
  }
  /** The project as it is in the hub, when this person may change it. */
  const editable = (p: Obj) => {
    const found = data.projects.find(
      (x: Obj) =>
        x.id === p.id && (!x.owner_id || x.owner_id === data.active_id),
    );
    return found && { ...found, repo_url: data.links?.[p.id]?.url || null };
  };
  /** A personal project that will be on the page without a link, though I may have one. */
  const linkless = (p: Obj) => {
    const mine = data.links?.[p.id];
    return mine && !mine.url && !mine.none;
  };
  function improve(body: Obj) {
    run("Saving project", async () => {
      await api("projects", body);
      receive(await api("sessions/" + s.id + "/projects", send("save", items)));
      await refresh();
      setDetail(null);
    });
  }
  const best = () =>
    advance("Going back to the best match", "projects", send("reset", items));
  function changeJob(body: Obj) {
    run("Saving", async () => {
      await api("roles", body);
      receive(await api("sessions/" + s.id + "/projects", send("save", items)));
      await refresh();
      setRole(null);
    });
  }
  const pool = data.projects
    .filter(
      (p: Obj) =>
        options[p.id] &&
        p.project_type === picker?.type &&
        !items.some((x) => x.id === p.id) &&
        JSON.stringify(p).toLowerCase().includes(q.toLowerCase()),
    )
    .sort((x: Obj, y: Obj) => options[y.id].fit - options[x.id].fit);
  return (
    <>
      <div className="heading between">
        <div>
          <h1>Select projects</h1>
          <p>
            Chosen for {s.job.title} from everyone's projects. Swap any you
            don't want.
          </p>
        </div>
        <span
          className="score"
          title="Things this job asks for that at least one chosen project shows"
        >
          Shows{" "}
          {
            [...covered].filter((id) => asked.some((n: Obj) => n.id === id))
              .length
          }{" "}
          of {asked.length} needs
        </span>
      </div>
      {(s.warnings || []).map((w: string) => (
        <p className="warn mb-2" key={w}>
          {w}
        </p>
      ))}
      {better.length > 0 && (
        <div className="warn between mb-4">
          <span>
            You set aside{" "}
            {better.length > 1 ? "projects that fit" : "a project that fits"}{" "}
            this job better:{" "}
            {better
              .slice(0, 3)
              .map((p: Obj) => `${p.project_name} (${options[p.id].fit}%)`)
              .join(", ")}
            {better.length > 3 && ` and ${better.length - 3} more`}.
          </span>
          <button className="btn" onClick={best}>
            <Undo2 />
            Back to best match
          </button>
        </div>
      )}
      {["professional", "personal"].map((type, i) => {
        const group = items.filter((p) => p.project_type === type),
          max = i ? 2 : 3;
        return (
          <section className="panel mb-4" key={type}>
            <div className="between mb-3">
              <h2 className="row">
                {i ? <Folder /> : <BriefcaseBusiness />}
                {i ? "Personal projects" : "Work projects"}{" "}
                <small>
                  {group.length} / {max}
                </small>
              </h2>
              {group.length < max && (
                <button className="btn" onClick={() => P({ type })}>
                  <Plus />
                  Add
                </button>
              )}
            </div>
            {group.map((p) => (
              <div className="item flex gap-3" key={p.id}>
                <div className="flex-1 min-w-0">
                  <h3 className="row flex-wrap !gap-2">
                    {p.project_name}
                    <span
                      className={fitClass(p.fit)}
                      title="How much of what this job asks for this project shows, compared with the most one project could"
                    >
                      {p.fit}% fit
                    </span>
                    {from(p) && (
                      <span
                        className="owner"
                        title={`${from(p)} added this project to the hub`}
                      >
                        <UserRound />
                        From {from(p)}
                      </span>
                    )}
                  </h3>
                  {p.project_type === "professional" && (
                    <p>
                      {jobLine(p)
                        ? `Goes under ${jobLine(p)}${p.guessed ? ", your most recent job" : ""}. `
                        : "Goes under Projects, because your profile has no jobs yet. "}
                      <button className="link" onClick={() => setRole(p)}>
                        Change job
                      </button>
                    </p>
                  )}
                  {linkless(p) && (
                    <p>
                      Shown without a GitHub link.{" "}
                      <button className="link" onClick={() => link(p)}>
                        Add yours
                      </button>
                    </p>
                  )}
                  {p.reason && <p className="mt-1 !text-inherit">{p.reason}</p>}
                  {p.covers.length > 0 && (
                    <p className="mt-1">
                      Shows{" "}
                      {p.covers
                        .map((id: string) => needs[id])
                        .filter((n: Obj) => n?.on)
                        .map((n: Obj) => n.phrase)
                        .join(", ")}
                    </p>
                  )}
                  {said(p) < 60 && (
                    <p className="mt-1">
                      It only says {said(p)} words about the work, so its
                      bullets will be short.{" "}
                      {editable(p) ? (
                        <button
                          className="link"
                          onClick={() => setDetail(editable(p))}
                        >
                          Add detail
                        </button>
                      ) : (
                        from(p) && `Ask ${from(p)} to add detail.`
                      )}
                    </p>
                  )}
                  {!p.impact && (
                    <input
                      className="field"
                      aria-label={"Result of " + p.project_name}
                      maxLength={600}
                      placeholder="What came of it? For example: 200 users, or 3 times faster"
                      value={results[p.id] || ""}
                      onChange={(e) =>
                        R({ ...results, [p.id]: e.target.value })
                      }
                      onBlur={() =>
                        results[p.id] !== (s.results || {})[p.id] &&
                        store(items)
                      }
                    />
                  )}
                  <details className="mt-2">
                    <summary>Details and proof</summary>
                    <p className="mt-2">
                      {p.description} {p.impact}
                    </p>
                    <p className="mt-2">{p.tech_stack.join(" · ")}</p>
                    {s.needs
                      .filter((n: Obj) => n.on && p.covers.includes(n.id))
                      .map((n: Obj) => (
                        <p key={n.id} className="mt-1 text-xs">
                          <b>{n.phrase}</b>: “
                          {n.shown.find((x: Obj) => x.project === p.id)?.quote}”
                        </p>
                      ))}
                    {p.repo_url && (
                      <a
                        className="link mt-2"
                        href={p.repo_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Your link ↗
                      </a>
                    )}
                  </details>
                </div>
                <button
                  className="icon"
                  title="Swap"
                  aria-label={"Swap " + p.project_name}
                  onClick={() => P({ type, swap: p })}
                >
                  <ArrowLeftRight />
                </button>
                <button
                  className="icon"
                  title="Remove"
                  aria-label={"Remove " + p.project_name}
                  onClick={() =>
                    store(
                      items.filter((x) => x !== p),
                      { excluded: [p.id] },
                    )
                  }
                >
                  <X />
                </button>
              </div>
            ))}
          </section>
        );
      })}
      <section className="panel">
        <label>
          Anything to focus on?
          <input
            className="field"
            placeholder="Docker and backend API work"
            maxLength={1500}
            value={steer}
            onChange={(e) => S(e.target.value)}
          />
        </label>
        <div className="row flex-wrap mt-4">
          <button
            className="btn"
            disabled={items.length === 5}
            onClick={() =>
              advance("Choosing projects", "projects", send("replace", items))
            }
          >
            <Plus />
            Fill empty places
          </button>
          <button
            className="btn"
            title="Sets these aside and picks the next best. You can go back at any time"
            onClick={() =>
              advance("Choosing projects", "projects", send("repick", items))
            }
          >
            <RefreshCw />
            Try other projects
          </button>
          {s.excluded.length > 0 && (
            <button className="link" onClick={best}>
              <Undo2 />
              Back to best match
            </button>
          )}
        </div>
      </section>
      <div className="bar">
        {s.draft && !changed && !agents && (
          <button
            className="btn"
            onClick={() => advance("Writing", "projects", send("draft", items))}
          >
            <Sparkles />
            Write it again
          </button>
        )}
        <button
          className="btn primary"
          disabled={!items.length}
          onClick={() =>
            s.draft && !changed && !agents
              ? next()
              : advance("Writing", "projects", send("draft", items))
          }
        >
          {agents
            ? s.draft
              ? "Let the agents rewrite it"
              : "Let the agents finish"
            : s.draft && !changed
              ? "Next: preview"
              : s.draft
                ? "Rewrite with these projects"
                : "Write my resume"}
          <ArrowRight />
        </button>
      </div>
      {picker && (
        <Modal
          title={
            picker.swap
              ? "Swap " + picker.swap.project_name
              : "Add a " +
                (picker.type === "professional" ? "work" : "personal") +
                " project"
          }
          close={() => {
            P(null);
            C(false);
            Q("");
          }}
        >
          {!creating ? (
            <>
              <input
                className="field !mt-0 mb-2"
                placeholder="Search projects or skills"
                value={q}
                onChange={(e) => Q(e.target.value)}
              />
              {pool.map((p: Obj) => (
                <button
                  className="item between w-full text-left"
                  key={p.id}
                  onClick={() => pick(p)}
                >
                  <div className="min-w-0">
                    <strong className="row flex-wrap !gap-2">
                      {p.project_name}
                      <span className={fitClass(options[p.id].fit)}>
                        {options[p.id].fit}% fit
                      </span>
                      {from(p) && <span className="owner">From {from(p)}</span>}
                    </strong>
                    <p>
                      {options[p.id].covers.length
                        ? "Shows " +
                          options[p.id].covers
                            .map((id: string) => needs[id]?.phrase)
                            .filter(Boolean)
                            .join(", ")
                        : "Shows nothing this job asks for"}
                    </p>
                  </div>
                  <Plus />
                </button>
              ))}
              {!pool.length && <p>No other projects here.</p>}
              <button className="btn mt-4" onClick={() => C(true)}>
                <Plus />
                Write a new one
              </button>
            </>
          ) : (
            <ProjectForm
              type={picker.type}
              jobs={data.templates[0]?.jobs}
              submit={add}
            >
              <label className="row">
                <input
                  type="checkbox"
                  checked={save}
                  onChange={(e) => B(e.target.checked)}
                />
                Save to the shared Project Hub
              </label>
            </ProjectForm>
          )}
        </Modal>
      )}
      {detail && (
        <Modal
          title={"Add detail to " + detail.project_name}
          close={() => setDetail(null)}
        >
          <ProjectForm
            project={detail}
            jobs={data.templates[0]?.jobs}
            submit={improve}
          />
        </Modal>
      )}
      {role && (
        <Modal
          title={"Where " + role.project_name + " goes"}
          close={() => setRole(null)}
        >
          <JobForm
            project={role}
            owner={from(role)}
            profile={data.templates[0]}
            submit={changeJob}
          />
        </Modal>
      )}
    </>
  );
}
