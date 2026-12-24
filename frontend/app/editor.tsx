import { useState, useRef } from "react";
import { api, groups, Modal, Obj, same, split } from "./common";
import {
  ArrowUp,
  ArrowDown,
  Check,
  CircleAlert,
  Download,
  History as Clock,
  Plus,
  Redo2,
  Scan,
  SendHorizontal,
  ShieldCheck,
  Trash2,
  Undo2,
  X,
} from "lucide-react";

const rect = ([x, y, w, h]: number[]) => ({
  left: x + "%",
  top: y + "%",
  width: w + "%",
  height: h + "%",
});
function apply(d: Obj, path: string, value: string) {
  const a = structuredClone(d),
    keys = path.slice(1).split("/");
  if (keys[0] === "skills") {
    a.skills[+keys[1]].items = split(value);
    a.skills = a.skills.filter((g: Obj) => g.items.length);
  } else {
    let item = a;
    for (const k of keys.slice(0, -1)) item = item[k];
    item[keys.at(-1)!] = value.trim();
  }
  return a;
}
const pretty = (model: string) =>
  model
    .split("/")
    .at(-1)!
    .split("-")
    .map((w) => (w === "gpt" ? "GPT" : w[0]?.toUpperCase() + w.slice(1)))
    .join(" ");

export function Editor({
  s,
  run,
  receive,
  refresh,
  flash,
  fail,
  go,
  step: open,
  mode,
}: Obj) {
  const d = s.draft,
    ats = s.ats,
    proof = s.proof,
    report = s.report;
  const [edit, E] = useState<Obj | null>(null),
    [text, T] = useState(""),
    [prev, P] = useState<Obj[]>([]),
    [next, N] = useState<Obj[]>([]),
    [tab, setTab] = useState("Checks"),
    [older, O] = useState(false),
    [skill, K] = useState("");
  const [query, Q] = useState(""),
    [changes, C] = useState<Obj[]>([]),
    [log, L] = useState<Obj[]>([]);
  const saving = useRef(false);
  const path = "sessions/" + s.id + "/edit";
  const known = new Map<string, Obj>(
      report.lines.map((x: Obj) => [x.text, x] as [string, Obj]),
    ),
    lines: string[] = [d.summary, ...d.entries.flatMap((e: Obj) => e.bullets)],
    unchecked = lines.filter((t) => !known.has(t)),
    flagged = lines.filter((t) => known.get(t)?.how === "flagged"),
    fixed = lines.filter((t) =>
      ["corrected", "replaced"].includes(known.get(t)?.how),
    ),
    placed = s.coverage.filter((c: Obj) => c.place),
    used = d.skills.flatMap((g: Obj) => g.items) as string[],
    unused = (s.allowed as string[]).filter(
      (a) => !used.some((u) => same(u, a)),
    );
  const waiting = useRef<Obj | null>(null),
    sending = useRef(false);
  /** Small changes show at once and are sent behind the scenes, one after another. When several
      wait, only the newest goes out, because each holds the whole draft. */
  async function send() {
    if (sending.current) return;
    sending.current = true;
    while (waiting.current) {
      const job = waiting.current;
      waiting.current = null;
      try {
        const result = await api(path, job);
        if (!waiting.current) receive(result, true);
      } catch (e: any) {
        waiting.current = null;
        await fail(e.message);
      }
    }
    sending.current = false;
  }
  function change(updated: Obj, mode = "", skill = "") {
    if (mode === "undo") {
      N([d, ...next]);
      P(prev.slice(0, -1));
    } else if (mode === "redo") {
      P([...prev, d]);
      N(next.slice(1));
    } else {
      P([...prev.slice(-29), d]);
      N([]);
    }
    E(null);
    if (mode !== "patch") C([]);
    receive({ ...s, draft: updated }, true);
    waiting.current = {
      draft: updated,
      action: skill ? "skill" : "save",
      request: skill,
    };
    send();
  }
  /** Things that take a moment: fitting, checking, downloading. */
  function process(action: string) {
    if (saving.current) return;
    saving.current = true;
    const label: Obj = {
      fit: "Fitting to one page",
      check: "Checking your lines",
      pdf: "Preparing your PDF",
      docx: "Preparing your Word file",
      refresh: "Updating your details",
    };
    run(label[action], async () => {
      const result = await api(path, { draft: d, action });
      if (result instanceof Blob) {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(result);
        link.download = s.name + " Resume." + action;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 2000);
        receive({ ...s, status: "exported" }, true);
        flash("Downloaded");
      } else {
        if (JSON.stringify(result.draft) !== JSON.stringify(d)) {
          P([...prev.slice(-29), d]);
          N([]);
        }
        receive(result, true);
        E(null);
        C([]);
        if (result.dropped?.length)
          flash(
            `Removed ${result.dropped.length} item${result.dropped.length > 1 ? "s" : ""} to fit. Undo brings them back.`,
          );
        else if (action === "fit")
          flash(
            result.proof.count === 1
              ? "Fits on one page"
              : "Still too long. Shorten the longest lines.",
          );
        else if (action === "refresh") flash("Your details are up to date");
      }
      refresh().catch(() => {});
    }).finally(() => (saving.current = false));
  }
  function commit() {
    if (!edit) return;
    const value = text.trim();
    if (!value || value === edit.value) {
      E(null);
      return;
    }
    if (edit.insert) {
      const [, , i, , n] = edit.path.split("/"),
        draft = structuredClone(d);
      draft.entries[+i].bullets.splice(+n + 1, 0, value);
      change(draft);
    } else change(apply(d, edit.path, value));
  }
  function bullet(action: string) {
    if (!edit) return;
    if (action === "add") {
      E({ ...edit, insert: true, value: "" });
      T("");
      return;
    }
    const [, , i, , n] = edit.path.split("/"),
      draft = structuredClone(d),
      list = draft.entries[+i].bullets;
    if (action === "delete") {
      if (list.length <= 1) {
        flash("Keep at least one bullet.");
        return;
      }
      list.splice(+n, 1);
    } else {
      const dest = +n + (action === "up" ? -1 : 1);
      if (dest < 0 || dest >= list.length) return;
      [list[dest], list[n]] = [list[n], list[dest]];
    }
    change(draft);
  }
  function ask(q: string) {
    if (!q.trim()) return;
    Q("");
    setTab("Copilot");
    if (/\bfit\b|auto.?fit/i.test(q)) return process("fit");
    run("Reviewing your draft", async () => {
      const result = await api(path, { action: "ask", draft: d, request: q });
      receive({ ...s, usage: result.usage }, true);
      L([...log, { q, a: result.message }]);
      C(result.patches);
    });
  }
  function restore(id: string) {
    O(false);
    run("Restoring", async () => {
      receive(await api(`sessions/${s.id}/restore/${id}`, {}), true);
      P([]);
      N([]);
      C([]);
      flash("Earlier version restored");
    });
  }
  function addSkill(name: string) {
    K("");
    if (!name.trim() || used.some((u) => same(u, name))) return;
    // The server puts it in the group where it belongs.
    change(d, "", name.trim());
  }
  const title = (id: string) =>
    d.entries.find((e: Obj) => e.id === id)?.title || "Project";
  const reviewers = [...new Set(report.reviewers || [])] as string[];
  return (
    <>
      <div className="tools">
        <div className="row">
          <button
            title="Undo"
            aria-label="Undo"
            className="icon"
            disabled={!prev.length}
            onClick={() => change(prev.at(-1)!, "undo")}
          >
            <Undo2 />
          </button>
          <button
            title="Redo"
            aria-label="Redo"
            className="icon"
            disabled={!next.length}
            onClick={() => change(next[0], "redo")}
          >
            <Redo2 />
          </button>
          {s.versions.length > 0 && (
            <button className="btn" onClick={() => O(true)}>
              <Clock />
              Earlier versions
            </button>
          )}
          <button className="link" onClick={() => process("refresh")}>
            Update my details
          </button>
        </div>
        <div className="row">
          <button className="btn" onClick={() => process("fit")}>
            <Scan />
            Auto-fit
          </button>
          {["docx", "pdf"].map((x) => (
            <button
              key={x}
              disabled={proof.count !== 1}
              title={proof.count !== 1 ? "Fit it to one page first" : ""}
              className={"btn " + (x === "pdf" ? "primary" : "")}
              onClick={() => process(x)}
            >
              <Download />
              {x === "pdf" ? "Download PDF" : "Word"}
            </button>
          ))}
        </div>
      </div>
      <div className="workspace">
        <div className="min-w-0">
          <div className={"fit between " + (proof.count > 1 ? "over" : "")}>
            <div className="row">
              <span>
                <i style={{ width: proof.filled + "%" }} />
              </span>
              {proof.count > 1
                ? `Runs ${proof.overflow} line${proof.overflow === 1 ? "" : "s"} onto a second page`
                : proof.filled < 80
                  ? `${proof.filled}% full. There's room for another project or line`
                  : `${proof.filled}% full · 1 page`}
            </div>
            {proof.count > 1 ? (
              <button className="link" onClick={() => process("fit")}>
                Fit it for me
              </button>
            ) : (
              ats && (
                <button className="link" onClick={() => setTab("ATS")}>
                  ATS match {ats.score}%
                </button>
              )
            )}
          </div>
          {proof.pages.map((p: Obj, i: number) => (
            <div key={i} className={"proof " + (i ? "extra" : "")}>
              <img
                src={"data:image/png;base64," + p.image}
                alt={"Resume page " + (i + 1)}
              />
              {p.fields.map((f: Obj, k: number) => (
                <button
                  key={k}
                  aria-label={"Edit " + f.value}
                  title={
                    known.get(f.value)?.proof?.length
                      ? "Click to edit. Backed by: " +
                        known.get(f.value)!.proof.join(" … ")
                      : "Click to edit"
                  }
                  style={rect(f.rect)}
                  className={
                    "target " +
                    (flagged.includes(f.value)
                      ? "doubt"
                      : unchecked.includes(f.value)
                        ? "yours"
                        : "")
                  }
                  onClick={() => {
                    E({ ...f, page: i });
                    T(f.value);
                  }}
                />
              ))}
              {p.links.map((a: Obj, k: number) => (
                <a
                  className="target"
                  key={k}
                  href={a.url}
                  target="_blank"
                  rel="noreferrer"
                  aria-label={a.url}
                  style={rect(a.rect)}
                />
              ))}
              {edit?.page === i && (
                <div className="editbox" style={{ top: edit.rect[1] + "%" }}>
                  <textarea
                    aria-label="Edit text"
                    autoFocus
                    key={edit.insert ? "new" : "old"}
                    placeholder={edit.insert ? "Write the new line" : ""}
                    value={text}
                    onBlur={commit}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") {
                        e.preventDefault();
                        E(null);
                      }
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        commit();
                      }
                    }}
                    onChange={(e) => T(e.target.value)}
                  />
                  <div className="row" onMouseDown={(e) => e.preventDefault()}>
                    {edit.path.includes("/bullets/") && !edit.insert && (
                      <>
                        <button title="Move up" onClick={() => bullet("up")}>
                          <ArrowUp />
                        </button>
                        <button
                          title="Move down"
                          onClick={() => bullet("down")}
                        >
                          <ArrowDown />
                        </button>
                        <button
                          title="Add a line below"
                          onClick={() => bullet("add")}
                        >
                          <Plus />
                        </button>
                        <button
                          title="Delete line"
                          onClick={() => bullet("delete")}
                        >
                          <Trash2 />
                        </button>
                      </>
                    )}
                    <button className="ml-auto" onClick={() => E(null)}>
                      Cancel
                    </button>
                    <button className="link" onClick={commit}>
                      Apply <Check />
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
          <p className="text-xs">
            Click any text to edit it. Your name, jobs, dates and education come
            from your profile.
          </p>
        </div>
        <section className="panel assistant">
          <div className="tabs" role="tablist">
            {["Checks", ...(ats ? ["ATS"] : []), "Skills", "Copilot"].map(
              (t) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={tab === t}
                  onClick={() => setTab(t)}
                >
                  {t}
                  {t === "Checks" && unchecked.length + flagged.length > 0 && (
                    <i>{unchecked.length + flagged.length}</i>
                  )}
                </button>
              ),
            )}
          </div>
          {tab === "Checks" && (
            <div className="stack !gap-4">
              {!unchecked.length && !flagged.length ? (
                <p className="good row">
                  <ShieldCheck />
                  All {lines.length} lines are backed by your projects.
                </p>
              ) : (
                <div className="warn">
                  {flagged.length > 0 &&
                    `${flagged.length} line${flagged.length > 1 ? "s aren't" : " isn't"} backed by your projects. `}
                  {unchecked.length > 0 && (
                    <>
                      You changed {unchecked.length} line
                      {unchecked.length > 1 ? "s" : ""} since the last check.{" "}
                      <button className="link" onClick={() => process("check")}>
                        Check now
                      </button>
                    </>
                  )}
                </div>
              )}
              {flagged.map((t) => (
                <div className="change" key={t}>
                  <strong>{t}</strong>
                  <p>{known.get(t)!.why}</p>
                  {known.get(t)!.idea && (
                    <button
                      className="link"
                      onClick={() => {
                        const draft = structuredClone(d);
                        if (draft.summary === t)
                          draft.summary = known.get(t)!.idea;
                        for (const e of draft.entries)
                          e.bullets = e.bullets.map((b: string) =>
                            b === t ? known.get(t)!.idea : b,
                          );
                        change(draft);
                      }}
                    >
                      Use “{known.get(t)!.idea}”
                    </button>
                  )}
                </div>
              ))}
              {report.files?.map((f: Obj) => (
                <p key={f.name} className={"row " + (f.ok ? "good" : "bad")}>
                  {f.ok ? <Check /> : <CircleAlert />}
                  {f.ok
                    ? `${f.name} file reads back complete`
                    : `${f.name} file is missing: ${f.missing.join(", ")}`}
                </p>
              ))}
              {report.backups?.length > 0 && (
                <p className="warn">
                  The strong models weren't available, so lighter ones (
                  {report.backups.map(pretty).join(", ")}) did part of this. Go
                  back one step and write it again for a better version.
                </p>
              )}
              {mode === "instant" && s.picks.some((p: Obj) => p.reason) && (
                <details open>
                  <summary>What the agents decided</summary>
                  {s.picks.map((p: Obj) => (
                    <div className="change" key={p.id}>
                      <strong>{p.project_name}</strong>
                      <p className="!text-inherit">{p.reason}</p>
                    </div>
                  ))}
                  {s.coverage.some((c: Obj) => !c.proven) && (
                    <p className="mt-3">
                      {s.coverage.filter((c: Obj) => !c.proven).length} of the
                      things this job asks for stayed off the page, because
                      nothing shows you have them. Only you can say.{" "}
                      <button className="link" onClick={() => open(1)}>
                        Tick the ones you have
                      </button>
                    </p>
                  )}
                </details>
              )}
              {fixed.length + (report.removed?.length || 0) > 0 && (
                <details>
                  <summary>
                    What the reviewer changed (
                    {fixed.length + (report.removed?.length || 0)})
                  </summary>
                  {fixed.map((t) => (
                    <div className="change" key={t}>
                      <del>{known.get(t)!.was}</del>
                      <p>{t}</p>
                      <small>{known.get(t)!.why}</small>
                    </div>
                  ))}
                  {report.removed?.map((x: Obj) => (
                    <div className="change" key={x.text}>
                      <del>{x.text}</del>
                      <small>Removed: {x.why}</small>
                    </div>
                  ))}
                </details>
              )}
              {s.spare?.length > 0 && (
                <details>
                  <summary>
                    Checked lines that didn't fit ({s.spare.length})
                  </summary>
                  {s.spare
                    .filter((x: Obj) => !lines.includes(x.text))
                    .map((x: Obj) => (
                      <div className="change" key={x.text}>
                        <small>{title(x.id)}</small>
                        <p className="!text-inherit">{x.text}</p>
                        <button
                          className="link"
                          onClick={() => {
                            const draft = structuredClone(d);
                            draft.entries
                              .find((e: Obj) => e.id === x.id)
                              ?.bullets.push(x.text);
                            change(draft);
                          }}
                        >
                          <Plus />
                          Use it
                        </button>
                      </div>
                    ))}
                </details>
              )}
              {report.writer && (
                <small>
                  Written by {pretty(report.writer)}
                  {reviewers.length > 0 &&
                    `, checked by ${reviewers.map(pretty).join(" and ")}`}
                  .
                </small>
              )}
            </div>
          )}
          {ats && tab === "ATS" && (
            <>
              <h2>{ats.score}% match</h2>
              <p className="mb-3">
                {placed.length} of the {s.coverage.length} things this job asks
                for are on the page, counting required ones most. Every scanner
                has its own list, so other sites will show other numbers.
              </p>
              <div className="mb-4">
                {[
                  ats.title && [
                    ats.titled,
                    `“${ats.title}” is on the page`,
                    `The job title “${ats.title}” isn't on the page. Add it to the summary if it fits you`,
                  ],
                  [
                    ats.located,
                    "Your location is on the page",
                    "No location. Scanners look for your city, state and country. ",
                    <button className="link" onClick={() => go("library")}>
                      Add it to my profile
                    </button>,
                  ],
                  [
                    ats.words >= 480 && ats.words <= 750,
                    `${ats.words} words, a good length`,
                    ats.words < 480
                      ? `${ats.words} words. Most scanners want 500 to 700, so give your projects more detail`
                      : `${ats.words} words. Most scanners want 500 to 700`,
                  ],
                ]
                  .filter(Boolean)
                  .map(([ok, yes, no, fix]: any) => (
                    <p key={yes} className={"row " + (ok ? "good" : "bad")}>
                      {ok ? <Check /> : <CircleAlert />}
                      <span>
                        {ok ? yes : no}
                        {!ok && fix}
                      </span>
                    </p>
                  ))}
              </div>
              {groups(s.coverage).map((g) => {
                return (
                  <div key={g.title} className="mb-3">
                    <h4>{g.title}</h4>
                    <div className="needs">
                      {g.items.map((c: Obj) =>
                        !c.place && c.proven ? (
                          <button
                            key={c.id}
                            className="near"
                            title="You can prove this. Ask the copilot to work it in"
                            onClick={() =>
                              ask(
                                `Work "${c.phrase}" into the line where it fits best, only if it is true and reads naturally.`,
                              )
                            }
                          >
                            <Plus />
                            {c.phrase}
                          </button>
                        ) : (
                          <span
                            key={c.id}
                            className={
                              c.place === "sentence"
                                ? "yes"
                                : c.place
                                  ? "listed"
                                  : ""
                            }
                            title={
                              c.place === "sentence"
                                ? "Used in a sentence"
                                : c.place
                                  ? "In your skills or project details"
                                  : "Not on your profile or in your projects"
                            }
                          >
                            {c.place && <Check />}
                            {c.phrase}
                          </span>
                        ),
                      )}
                    </div>
                  </div>
                );
              })}
              <p className="text-xs">
                Dark green is in a sentence, light green is in a list, amber is
                something you can prove but haven't used. Grey has no proof yet:
                tick it under Review skills if you have it, or add it to a
                project.
              </p>
            </>
          )}
          {tab === "Skills" && (
            <>
              <p className="mb-3">
                These changes only affect this resume, not your profile.
              </p>
              {d.skills.map((g: Obj, i: number) => (
                <div key={i} className="mb-3">
                  <h4>{g.name}</h4>
                  <div className="needs">
                    {g.items.map((x: string) => (
                      <span key={x} className="listed">
                        {x}
                        <button
                          aria-label={"Remove " + x}
                          onClick={() =>
                            change(
                              apply(
                                d,
                                "/skills/" + i,
                                g.items
                                  .filter((v: string) => v !== x)
                                  .join(","),
                              ),
                            )
                          }
                        >
                          <X />
                        </button>
                      </span>
                    ))}
                  </div>
                </div>
              ))}
              <form
                className="row !p-0 !border-0"
                onSubmit={(e) => {
                  e.preventDefault();
                  addSkill(skill);
                }}
              >
                <input
                  className="field !mt-0"
                  aria-label="Add a skill"
                  placeholder="Add a skill"
                  value={skill}
                  onChange={(e) => K(e.target.value)}
                />
                <button aria-label="Add" disabled={!skill.trim()}>
                  <Plus />
                </button>
              </form>
              {unused.length > 0 && (
                <>
                  <h4 className="mt-4">Yours, not on the page</h4>
                  <div className="needs">
                    {unused.slice(0, 30).map((x) => (
                      <button key={x} onClick={() => addSkill(x)}>
                        <Plus />
                        {x}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </>
          )}
          {tab === "Copilot" && (
            <>
              <p className="mb-2">
                Ask for a change. Suggestions your projects don't back up are
                held back.
              </p>
              {[
                "Tighten the summary",
                "Shorten the longest bullets",
                "Make the first project's bullets stronger",
              ].map((q) => (
                <button className="suggest" key={q} onClick={() => ask(q)}>
                  {q}
                </button>
              ))}
              <div className="chat">
                {log.map((v, i) => (
                  <div key={i}>
                    <strong>{v.q}</strong>
                    <p>{v.a}</p>
                  </div>
                ))}
              </div>
              {changes.map((v, i) => (
                <div className="change" key={i}>
                  <small>
                    {v.path === "/summary"
                      ? "Summary"
                      : d.entries[+v.path.split("/")[2]].title}
                  </small>
                  <del>{v.before}</del>
                  <p>{v.value}</p>
                  <div className="row">
                    <button
                      className="link"
                      onClick={() => {
                        change(
                          apply(d, v.path, v.accepted ? v.before : v.value),
                          "patch",
                        );
                        C(
                          changes.map((x, k) =>
                            k === i ? { ...x, accepted: !x.accepted } : x,
                          ),
                        );
                      }}
                    >
                      {v.accepted ? "Revert" : "Accept"}
                    </button>
                    <button
                      onClick={() => C(changes.filter((_, n) => i !== n))}
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              ))}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  ask(query);
                }}
              >
                <textarea
                  aria-label="Ask for an edit"
                  maxLength={1000}
                  value={query}
                  onChange={(e) => Q(e.target.value)}
                  placeholder="Ask for an edit…"
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      ask(query);
                    }
                  }}
                />
                <button aria-label="Send" disabled={!query.trim()}>
                  <SendHorizontal />
                </button>
              </form>
            </>
          )}
        </section>
      </div>
      {older && (
        <Modal title="Earlier versions" close={() => O(false)}>
          <p className="mb-2">
            Restoring one keeps the current version in this list.
          </p>
          {s.versions.map((v: Obj) => (
            <div className="item between" key={v.id}>
              <div>
                <strong>{new Date(v.at).toLocaleString()}</strong>
                <p>{v.label}</p>
              </div>
              <button className="btn" onClick={() => restore(v.id)}>
                Restore
              </button>
            </div>
          ))}
        </Modal>
      )}
    </>
  );
}
