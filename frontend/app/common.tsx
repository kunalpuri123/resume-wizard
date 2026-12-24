import { useEffect, useRef, useState } from "react";
import {
  X,
  ChevronRight,
  Check,
  FileText,
  ArrowDownLeft,
  ArrowUpRight,
  Coins,
  LoaderCircle,
  Trash2,
  UserRoundCheck,
  Zap,
} from "lucide-react";
export type Obj = Record<string, any>;
export const fmt = (n: number = 0) => n.toLocaleString("en-US");
export const money = (n: number = 0) =>
  n ? "$" + n.toFixed(4).replace(/0{1,2}$/, "") : "$0.00";
export const split = (text: string) =>
  text
    .split(/,|\n/)
    .map((t) => t.trim())
    .filter(Boolean);
export const same = (a: string, b: string) =>
  a.trim().toLowerCase() === b.trim().toLowerCase();
export const labels: Obj = {
  hitl_1: "Review skills",
  hitl_2: "Select projects",
  hitl_3: "Draft",
  exported: "Exported",
  analyzing: "Analyzing",
  drafting: "Writing",
  extracting: "Choosing projects",
};
export const fitClass = (n: number) =>
  "score mini " + (n >= 55 ? "" : n >= 25 ? "mid" : "low");
export const weights: Obj = {
  must: "Required",
  important: "Important",
  nice: "Nice to have",
};
/** The ad's requirements in the groups people look for them. */
export const groups = (needs: Obj[]) =>
  [
    ...Object.entries(weights).map(([w, title]) => ({
      title: title as string,
      items: needs.filter((n) => n.weight === w && n.kind !== "people"),
    })),
    {
      title: "People skills",
      items: needs.filter((n) => n.kind === "people"),
    },
  ].filter((g) => g.items.length);
export async function api(path: string, body?: any, method?: string) {
  const form = body instanceof FormData;
  const headers: Record<string, string> = {};
  const token = sessionStorage.getItem("wizard-session");
  if (token) headers["X-Wizard-Session"] = token;
  if (!form && body) headers["Content-Type"] = "application/json";
  const r = await fetch("/api/" + path, {
    method: method || (body ? "POST" : "GET"),
    headers,
    body: form ? body : body ? JSON.stringify(body) : undefined,
  }).catch(() => {
    throw Error("The app isn't responding. Check that it's still running.");
  });
  if (r.status === 401 && token && path === "home") {
    sessionStorage.removeItem("wizard-session");
    window.location.replace("/#new");
    window.location.reload();
    throw Error("Please reopen your profile.");
  }
  if (!r.ok) {
    const e = await r.json().catch(() => null);
    throw Error(
      e?.detail ||
        "Could not complete this request. Check the server and try again.",
    );
  }
  return r.headers.get("content-disposition") ? r.blob() : r.json();
}
/** State that survives a page refresh, for work not sent to the server yet. */
export function useKept<T>(key: string, first: T) {
  const [value, set] = useState<T>(() => {
    try {
      const old = sessionStorage.getItem("kept-" + key);
      return old ? JSON.parse(old) : first;
    } catch {
      return first;
    }
  });
  const skip = useRef(true);
  useEffect(() => {
    if (skip.current) skip.current = false;
    else sessionStorage.setItem("kept-" + key, JSON.stringify(value));
  }, [key, value]);
  const forget = () => sessionStorage.removeItem("kept-" + key);
  return [value, set, forget] as const;
}
export function Modal({ title, close, children, wide }: Obj) {
  useEffect(() => {
    function esc(e: KeyboardEvent) {
      if (e.key === "Escape") close();
    }
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [close]);
  return (
    <div
      className="shade"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={"modal " + (wide ? "large" : "")}
      >
        <div className="between mb-5">
          <h2>{title}</h2>
          <button className="icon" onClick={close} aria-label="Close">
            <X />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}
/** Who decides: the agents, or the person at every step. Can be flipped at any time. */
export function ModeSwitch({ mode, set, note }: Obj) {
  return (
    <div className="who">
      <div className="switch" role="radiogroup" aria-label="Who decides">
        {[
          ["instant", Zap, "Ultra-instant", "AI decides"],
          ["guided", UserRoundCheck, "HITL", "You decide"],
        ].map(([key, Icon, name, says]: any) => (
          <button
            key={key}
            role="radio"
            aria-checked={mode === key}
            onClick={() => mode !== key && set(key)}
          >
            <Icon />
            <b>{name}</b>
            <span>{says}</span>
          </button>
        ))}
      </div>
      <p>{note}</p>
    </div>
  );
}
/** What the app did and what went wrong, newest at the bottom. */
export function Log({ id = "" }: Obj) {
  const [log, set] = useState<Obj | null>(null),
    [err, E] = useState("");
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    api("log?id=" + id).then(set, (e) => E(e.message));
  }, [id]);
  useEffect(() => {
    box.current?.scrollTo(0, box.current.scrollHeight);
  }, [log]);
  if (err) return <p className="warn">{err}</p>;
  return (
    <>
      <pre className="log" ref={box}>
        {!log
          ? "Loading…"
          : !log.lines.length
            ? "Nothing here yet."
            : log.lines.map((line: string, i: number) =>
                /  (WARNING|ERROR)  /.test(line) ? (
                  <b key={i}>{line + "\n"}</b>
                ) : (
                  line + "\n"
                ),
              )}
      </pre>
      {log?.file && <small>Full log: {log.file}</small>}
    </>
  );
}
/** The four steps. Any step already reached can be opened again. */
export function Steps({ step, reached, open }: Obj) {
  return (
    <nav className="steps" aria-label="Steps">
      {[
        "Job description",
        "Review skills",
        "Select projects",
        "Preview & export",
      ].map((t, i) => (
        <div
          className={step === i ? "active" : i <= reached ? "done" : ""}
          key={i}
        >
          <button
            disabled={i > reached || i === step}
            aria-current={i === step ? "step" : undefined}
            onClick={() => open(i)}
          >
            <span>
              {i < step && i <= reached ? <Check size={14} /> : i + 1}
            </span>
            <b>{t}</b>
          </button>
          {i !== 3 && <i />}
        </div>
      ))}
    </nav>
  );
}
/** What the agents are doing right now. */
export function Progress({ progress, instant }: Obj) {
  const [extra, tick] = useState(0);
  useEffect(() => {
    tick(0);
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [progress.seconds]);
  return (
    <section className="panel working" aria-live="polite">
      <div className="between">
        <h2>{progress.now}…</h2>
        <small>{progress.seconds + extra}s</small>
      </div>
      <ol>
        {progress.steps.map((s: Obj) => (
          <li key={s.name} className={s.state}>
            {s.state === "done" ? (
              <Check />
            ) : s.state === "now" ? (
              <LoaderCircle className="animate-spin" />
            ) : (
              <i />
            )}
            {s.name}
          </li>
        ))}
      </ol>
      <p>
        {progress.note ||
          (instant
            ? "This usually takes 3 to 5 minutes. You can leave this page, it carries on."
            : "You can leave this page, it carries on.")}
      </p>
    </section>
  );
}
export function Usage({ u = {}, expanded = false }: Obj) {
  return (
    <div className="usage">
      <div className="row">
        <span>
          <ArrowDownLeft />
          {fmt(u.input_tokens)} input
        </span>
        <span>
          <ArrowUpRight />
          {fmt(u.output_tokens)} output
        </span>
        <span>
          <Coins />
          {money(u.cost_usd)} est.
        </span>
      </div>
      {expanded && (
        <>
          <p className="my-3">
            Totals for this resume include {fmt(u.cached_tokens)} cached input
            and {fmt(u.thinking_tokens)} thinking tokens. OpenRouter models show
            what was charged. Google models show paid prices, but the free plan
            costs nothing.
          </p>
          {u.incomplete && (
            <p className="warn">
              Some calls have no price or token data, so the total is partial.
            </p>
          )}
          {(u.calls || []).map((v: Obj) => (
            <div key={v.id} className="item between">
              <div>
                <strong>{v.stage}</strong>
                <p>{v.model}</p>
              </div>
              <div className="text-right">
                {v.cost_usd == null ? "Unavailable" : money(v.cost_usd)}
                <p>
                  {fmt(v.input_tokens)} in · {fmt(v.output_tokens)} out
                </p>
              </div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}
export function History({ sessions, open, forget }: Obj) {
  return (
    <div>
      {!sessions.length && (
        <div className="blank">
          <FileText />
          Your saved resumes will appear here.
        </div>
      )}
      {sessions.map((s: Obj) => (
        <div key={s.id} className="history">
          <button className="row flex-1 min-w-0" onClick={() => open(s.id)}>
            <span className="tile">
              <FileText />
            </span>
            <div className="flex-1 min-w-0 text-left">
              <strong className="block truncate">{s.title}</strong>
              <p>
                {new Date(s.updated).toLocaleDateString(undefined, {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                })}{" "}
                · {labels[s.status]}
              </p>
            </div>
            <Usage u={s.usage} />
            <ChevronRight />
          </button>
          <button
            className="icon"
            aria-label={"Delete resume " + s.title}
            title="Delete resume"
            onClick={() => forget(s)}
          >
            <Trash2 />
          </button>
        </div>
      ))}
    </div>
  );
}
