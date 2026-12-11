import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, TERMINAL, type Any } from "./api";

/* ---------------- app context: route, current project, toasts ---------------- */
export type Toast = { id: number; text: string; err?: boolean };
type Ctx = {
  route: string;
  go: (r: string) => void;
  projectId: string | null;
  setProjectId: (id: string | null) => void;
  toast: (text: string, err?: boolean) => void;
  project: Any | null;
  reloadProject: () => void;
};
export const AppCtx = createContext<Ctx>(null as unknown as Ctx);
export const useApp = () => useContext(AppCtx);

export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toast = useCallback((text: string, err?: boolean) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-3), { id, text, err }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), err ? 9000 : 4000);
  }, []);
  return { toasts, toast };
}

/* ---------------- data hooks ---------------- */
export function useLoad<T = Any>(path: string | null, deps: unknown[] = []): { data: T | null; error: string | null; loading: boolean; reload: () => void; setData: (d: T) => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!path) { setData(null); return; }
    let live = true;
    setLoading(true);
    api.get<T>(path).then((d) => { if (live) { setData(d); setError(null); } })
      .catch((e) => { if (live) setError(String(e.message || e)); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, n, ...deps]);
  return { data, error, loading, reload: () => setN((x) => x + 1), setData };
}

/** Polls a job until it reaches a terminal state. */
export function useJob(jobId: string | null, onDone?: (job: Any) => void) {
  const [job, setJob] = useState<Any | null>(null);
  const cb = useRef(onDone);
  cb.current = onDone;
  useEffect(() => {
    if (!jobId) { setJob(null); return; }
    let live = true;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const j = await api.get(`/jobs/${jobId}`);
        if (!live) return;
        setJob(j);
        if (TERMINAL.includes(j.state)) { cb.current?.(j); return; }
      } catch { /* keep polling */ }
      timer = window.setTimeout(tick, 900);
    };
    tick();
    return () => { live = false; if (timer) clearTimeout(timer); };
  }, [jobId]);
  return job;
}

/** Runs an action with busy state and error toast. */
export function useAction() {
  const { toast } = useApp();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(async <T,>(key: string, fn: () => Promise<T>, ok?: string): Promise<T | undefined> => {
    setBusy(key);
    try {
      const r = await fn();
      if (ok) toast(ok);
      return r;
    } catch (e: Any) {
      toast(String(e?.message || e), true);
      return undefined;
    } finally {
      setBusy(null);
    }
  }, [toast]);
  return { busy, run };
}

/* ---------------- small components ---------------- */
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <span className="hand">{title}</span>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Progress({ value, state }: { value: number; state?: string }) {
  const cls = state === "COMPLETED" ? "done" : state === "FAILED" ? "fail" : "";
  return <div className={`progress ${cls}`}><i style={{ width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%` }} /></div>;
}

const STATE_BADGE: Record<string, string> = { COMPLETED: "ok", FAILED: "err", CANCELLED: "", RUNNING: "warn", QUEUED: "info", PAUSED: "info" };
export function StateBadge({ state }: { state: string }) {
  return <span className={`badge ${STATE_BADGE[state] ?? ""}`}>{state.toLowerCase()}</span>;
}

// Style cards from /api/styles, fetched once per page load: badges and pickers read colours and names from them,
// so the UI never hard-codes a style.
let stylesCache: Any[] | null = null;
let stylesWait: Promise<Any[]> | null = null;
export function useStyles(): Any[] {
  const [list, setList] = useState<Any[]>(stylesCache ?? []);
  useEffect(() => {
    if (stylesCache) return;
    stylesWait ??= api.get<Any[]>("/styles").then((d) => (stylesCache = d)).catch(() => { stylesWait = null; return []; });
    let live = true;
    stylesWait.then((d) => { if (live) setList(d); });
    return () => { live = false; };
  }, []);
  return list;
}

export function StyleBadge({ id }: { id: string }) {
  const card = useStyles().find((s) => s.id === id);
  const look = card?.look;
  return <span className="badge" title={card?.name} style={look ? { background: look.paper, color: look.ink, borderColor: look.accent } : undefined}>{id}</span>;
}

export function JobLine({ job }: { job: Any | null }) {
  if (!job) return null;
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div className="row between small">
        <span>{job.stage || job.kind}{job.current_scene ? ` · ${job.current_scene}` : ""}</span>
        <span className="row"><span className="num muted">{Math.round(job.progress * 100)}%</span><StateBadge state={job.state} /></span>
      </div>
      <Progress value={job.progress} state={job.state} />
      {job.error && <div className="small" style={{ color: "var(--red)" }}>{job.error}</div>}
    </div>
  );
}

export function Modal({ title, children, onClose, actions }: { title: string; children: ReactNode; onClose: () => void; actions?: ReactNode }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <h2>{title}</h2>
        {children}
        <div className="actions">{actions ?? <button onClick={onClose}>Close</button>}</div>
      </div>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="field">{label}{children}{hint && <span className="hint">{hint}</span>}</label>;
}

/** Shown on pages that need a current project. */
export function NeedProject({ what }: { what: string }) {
  const { go } = useApp();
  return (
    <Empty title="No episode open" action={<div className="row" style={{ justifyContent: "center" }}>
      <button className="primary" onClick={() => go("create")}>Create an episode</button>
      <button onClick={() => go("projects")}>Open a project</button></div>}>
      {what} works on one episode at a time. Open a project or start a new one.
    </Empty>
  );
}

export function Waveform({ peaks, height = 56, color = "#86a9c8", progress }: { peaks: number[]; height?: number; color?: string; progress?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const w = (c.width = c.clientWidth * devicePixelRatio);
    const h = (c.height = height * devicePixelRatio);
    const g = c.getContext("2d")!;
    g.clearRect(0, 0, w, h);
    const max = Math.max(0.05, ...peaks);
    const bw = w / peaks.length;
    peaks.forEach((p, i) => {
      const v = (p / max) * (h / 2 - 2);
      g.fillStyle = progress !== undefined && i / peaks.length < progress ? "#f0b54a" : color;
      g.fillRect(i * bw, h / 2 - v, Math.max(1, bw - 0.5), Math.max(1, v * 2));
    });
  }, [peaks, height, color, progress]);
  return <canvas ref={ref} className="wave" style={{ height }} />;
}
