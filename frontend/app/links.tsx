import { useEffect, useState } from "react";
import { Check, Link as LinkIcon, Plus } from "lucide-react";
import { api, Obj, useKept } from "./common";
const ownerOf = (data: Obj, p: Obj) =>
  data.profiles.find((x: Obj) => x.id === p.owner_id)?.profile_name || "";
const account = (link = "") =>
  link.match(/github\.com\/([\w-]+)/i)?.[1] || "";
/** Teammates' personal projects that don't have this person's own link yet. */
export const unlinked = (data: Obj): Obj[] =>
  !data.active || data.active.sample
    ? []
    : data.projects.filter((p: Obj) => {
        const mine = data.links?.[p.id];
        return (
          mine && !mine.url && !mine.none && p.owner_id !== data.active_id
        );
      });
/** Tells people about projects in the hub that still need their own link. 'Later' hides these
 * ones until the app is opened again. A project added after that shows up right away. */
export function LinkNotice({ data, link, none, go }: Obj) {
  const [later, L] = useKept<string[]>("later-" + data.active_id, []);
  const fresh = unlinked(data).filter((p) => !later.includes(p.id));
  if (!fresh.length) return null;
  const one = fresh.length === 1,
    adders = [...new Set(fresh.map((p) => ownerOf(data, p)))],
    who = adders.length === 1 ? adders[0] : "",
    names = fresh.slice(0, 3).map((p) => p.project_name);
  return (
    <section className="notice" aria-label="Projects without your link">
      <span className="tile">
        <LinkIcon />
      </span>
      <div className="flex-1 min-w-0">
        <strong>
          {who
            ? `${who} added ${one ? names[0] : fresh.length + " projects"}`
            : one
              ? `${names[0]} is in the Project Hub`
              : `${fresh.length} projects in the Project Hub don't have your link`}
        </strong>
        <p>
          {!one &&
            names.join(", ") +
              (fresh.length > 3 ? ` and ${fresh.length - 3} more` : "") +
              ". "}
          Add your GitHub link{one ? "" : "s"} so your resume can show{" "}
          {one ? "it" : "them"}.
        </p>
        <div className="row flex-wrap mt-3">
          <button
            className="btn"
            onClick={() => (one ? link(fresh[0]) : go("library"))}
          >
            <Plus />
            Add {one ? "link" : "links"}
          </button>
          <button className="btn" onClick={() => none(fresh)}>
            {one ? "I don't have one" : "I don't have any of these"}
          </button>
          <button
            className="link"
            onClick={() => L([...later, ...fresh.map((p) => p.id)])}
          >
            Later
          </button>
        </div>
      </div>
    </section>
  );
}
/** Every personal project in the hub with this person's own link to it. */
export function LinkList({ data, link, open }: Obj) {
  const projects = data.projects.filter((p: Obj) => data.links?.[p.id]);
  const rank = (p: Obj) => {
    const { url, none } = data.links[p.id];
    return url ? 1 : none ? 2 : 0;
  };
  projects.sort((a: Obj, b: Obj) => rank(a) - rank(b));
  return (
    <section className="panel mt-5" id="links">
      <h2>My project links</h2>
      <p className="mt-2 mb-4">
        Your resume shows your own link next to a personal project. Without one
        it shows no link, never a teammate's. Changes here also reach the resumes
        you've already made.
      </p>
      {!projects.length && (
        <div className="blank">
          Personal projects from the Project Hub will be listed here.
        </div>
      )}
      {projects.map((p: Obj) => {
        const { url, none } = data.links[p.id],
          owner = p.owner_id !== data.active_id && ownerOf(data, p);
        return (
          <div key={p.id} className="item between">
            <div className="min-w-0">
              <strong className="row flex-wrap !gap-2">
                <button className="open" onClick={() => open(p)}>
                  {p.project_name}
                </button>
                {owner && <span className="owner">From {owner}</span>}
                {!url && !none && (
                  <span className="score mini low">No link yet</span>
                )}
              </strong>
              {url ? (
                <a className="link" href={url} target="_blank" rel="noreferrer">
                  {url.replace(/^https?:\/\/(www\.)?/, "")} ↗
                </a>
              ) : (
                none && <p>You said you don't have one</p>
              )}
            </div>
            <button
              className="btn"
              aria-label={(url ? "Change link to " : "Add link to ") + p.project_name}
              onClick={() => link(p)}
            >
              {url ? "Change" : "Add link"}
            </button>
          </div>
        );
      })}
    </section>
  );
}
const plain = (name: string) => name.toLowerCase().replace(/[^a-z0-9]/g, "");
/** The repository and the project seem to have the same name. */
function alike(a: string, b: string) {
  const [x, y] = [plain(a), plain(b)];
  return (
    x === y ||
    (Math.min(x.length, y.length) > 4 && (x.includes(y) || y.includes(x)))
  );
}
const looked: Record<string, Obj[]> = {}; // GitHub allows few lookups an hour, so remember them.
/** My own link to one project: paste it or pick one of my repositories. */
export function LinkForm({ project, data, save }: Obj) {
  const profile = data.templates[0],
    old = data.links?.[project.id] || {},
    owner = project.owner_id !== data.active_id && ownerOf(data, project);
  const [value, set] = useState<string>(old.url || ""),
    [doubt, D] = useState(""),
    [user, U] = useState(account(profile.personal_info.github)),
    [repos, R] = useState<Obj[] | null>(null),
    [trouble, T] = useState("");
  async function find(name: string) {
    T("");
    R(null);
    try {
      looked[name] ||= await api(
        `repos/${encodeURIComponent(name)}?forks=true`,
      );
      R(looked[name]);
    } catch (e: any) {
      T(e.message);
    }
  }
  useEffect(() => {
    if (user) find(user);
  }, []);
  const change = (v: string) => {
    set(v);
    D("");
  };
  const send = async (body: Obj) =>
    D((await save({ project_ids: [project.id], ...body })) || "");
  const listed = repos && [...repos];
  listed?.sort(
    (a, b) =>
      +alike(b.title, project.project_name) -
      +alike(a.title, project.project_name),
  );
  return (
    <div className="stack">
      <p>
        <b>{project.project_name}</b>
        {owner && `, added by ${owner}`}. Your resume shows the link you save
        here{owner && `, never ${owner}'s`}.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send({ repo_url: value.trim(), sure: !!doubt });
        }}
      >
        <label>
          Your link
          <input
            className="field"
            inputMode="url"
            maxLength={500}
            placeholder="https://github.com/your-name/project"
            value={value}
            onChange={(e) => change(e.target.value)}
          />
        </label>
        {doubt && (
          <p className="warn mt-3" role="alert">
            {doubt} Change it, or save it anyway if it's right.
          </p>
        )}
        <div className="row flex-wrap mt-4">
          <button className="btn primary" disabled={!value.trim()}>
            {doubt ? "Save it anyway" : "Save link"}
          </button>
          {!old.none && (
            <button
              type="button"
              className="btn"
              onClick={() => send({ none: true })}
            >
              I don't have one
            </button>
          )}
        </div>
      </form>
      <form
        className="repos"
        onSubmit={(e) => {
          e.preventDefault();
          find(user);
        }}
      >
        <label>
          Or pick one of your repositories
          <span className="row mt-2">
            <input
              className="field !mt-0"
              placeholder="GitHub username"
              value={user}
              onChange={(e) => U(e.target.value.trim())}
            />
            <button className="btn" disabled={!user}>
              Find
            </button>
          </span>
        </label>
        {trouble && <p className="warn mt-3">{trouble}</p>}
        {listed && !listed.length && (
          <p className="mt-3">No public repositories found.</p>
        )}
        {listed && listed.length > 0 && (
          <div className="choices">
            {listed.map((r) => (
              <button
                type="button"
                key={r.name}
                className={"item between " + (value === r.url ? "on" : "")}
                aria-pressed={value === r.url}
                onClick={() => change(r.url)}
              >
                <span className="min-w-0">
                  <strong>{r.title}</strong>{" "}
                  <small>
                    {[r.language, r.about].filter(Boolean).join(" · ")}
                  </small>
                </span>
                {value === r.url ? (
                  <Check />
                ) : (
                  alike(r.title, project.project_name) && (
                    <span className="score mini">Same name</span>
                  )
                )}
              </button>
            ))}
          </div>
        )}
      </form>
    </div>
  );
}
