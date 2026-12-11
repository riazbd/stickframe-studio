import { useEffect, useMemo, useState } from "react";
import { api, fileUrl, fmtDate, fmtTime, type Any } from "../api";
import { Empty, Modal, Progress, StateBadge, useAction, useApp, useLoad } from "../ui";

const KIND_LABEL: Record<string, string> = {
  render_preview: "Preview", render_opening: "Opening 20 s", render_final: "Final", render_scene: "Scene preview",
  tts_batch: "Narration batch", ai_topics: "Ideas", ai_script: "Script", ai_storyboard: "Storyboard",
};

export default function RenderQueue() {
  const { project, projectId, toast } = useApp();
  const [mine, setMine] = useState(false);
  const jobs = useLoad<Any[]>(`/jobs?limit=150${mine && projectId ? `&project_id=${projectId}` : ""}`);
  const projects = useLoad<Any[]>("/projects?archived=true");
  const outputs = useLoad<Any[]>(projectId ? `/projects/${projectId}/outputs` : null);
  const [play, setPlay] = useState<Any | null>(null);
  const [report, setReport] = useState<string | null>(null);
  const { busy, run } = useAction();
  const names = useMemo(() => Object.fromEntries((projects.data ?? []).map((p) => [p.id, p.name])), [projects.data]);
  const active = (jobs.data ?? []).some((j) => ["RUNNING", "QUEUED"].includes(j.state));
  useEffect(() => {
    const h = setInterval(() => { jobs.reload(); if (active) outputs.reload(); }, active ? 1200 : 4000);
    return () => clearInterval(h);
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = (id: string, a: string, body?: Any) => run(a, async () => { await api.post(`/jobs/${id}/${a}`, body); jobs.reload(); });
  const start = (mode: string) => run(mode, async () => { await api.post(`/projects/${projectId}/render`, { mode }); jobs.reload(); }, `${mode === "final" ? "Final" : mode === "opening" ? "Opening" : "Preview"} render queued`);
  const segs = project?.summary?.segments;

  return (
    <>
      <div className="pagehead">
        <div><h1>Render Queue</h1><p>Jobs survive restarts. Finished scenes are kept, so a failed or cancelled render resumes where it stopped.</p></div>
        <label className="check"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} disabled={!projectId} />Only this project</label>
      </div>
      {project && (
        <div className="panel" style={{ marginBottom: 14 }}>
          <div className="row between">
            <div>
              <h2>Render “{project.name}”</h2>
              <p className="small muted" style={{ margin: 0 }}>
                {segs ? `${segs.with_audio}/${segs.total} segments have audio${segs.synthetic ? ` (${segs.synthetic} test tones: output marked not for publishing)` : ""}.` : ""}
                {" "}Preview renders at reduced size and fast settings. Final renders full-size H.264 + AAC.
              </p>
            </div>
            <div className="row">
              <button disabled={!!busy || !project.summary?.storyboard} onClick={() => start("opening")}>Render opening</button>
              <button disabled={!!busy || !project.summary?.storyboard} onClick={() => start("preview")}>Render preview</button>
              <button className="primary" disabled={!!busy || !project.summary?.storyboard?.approved} title={!project.summary?.storyboard?.approved ? "Approve the storyboard first" : ""}
                onClick={() => start("final")}>Render final</button>
            </div>
          </div>
        </div>
      )}
      <div className="panel">
        {(jobs.data ?? []).length === 0 ? <Empty title="Queue is empty">Renders, narration batches and AI drafts appear here.</Empty> : (
          <table className="data">
            <thead><tr><th>Episode</th><th>Job</th><th>Stage</th><th style={{ width: 200 }}>Progress</th><th>Elapsed</th><th>State</th><th style={{ textAlign: "right" }}>Actions</th></tr></thead>
            <tbody>
              {jobs.data!.map((j) => (
                <tr key={j.id}>
                  <td>{names[j.project_id] ?? <span className="muted">–</span>}</td>
                  <td><b>{KIND_LABEL[j.kind] ?? j.kind}</b><div className="small muted mono">{j.id}</div></td>
                  <td className="small">{j.stage || "–"}{j.current_scene && <div className="muted">{j.current_scene}</div>}
                    {j.error && <div style={{ color: "var(--red)", maxWidth: 360 }}>{j.error}</div>}
                    {j.recovery_note && <div style={{ color: "var(--lamp)" }}>{j.recovery_note}</div>}</td>
                  <td><Progress value={j.progress} state={j.state} /><span className="small muted num">{Math.round(j.progress * 100)}%</span></td>
                  <td className="num small">{fmtTime(j.elapsed_s)}<div className="muted">{fmtDate(j.created_at)}</div></td>
                  <td><StateBadge state={j.state} />{j.pause_requested && j.state === "RUNNING" && <div className="small muted">pausing…</div>}</td>
                  <td>
                    <div className="row" style={{ justifyContent: "flex-end", gap: 2 }}>
                      {j.state === "RUNNING" && <button className="ghost small" onClick={() => act(j.id, "pause")}>Pause</button>}
                      {j.state === "PAUSED" && <button className="ghost small" onClick={() => act(j.id, "resume")}>Resume</button>}
                      {["FAILED", "CANCELLED"].includes(j.state) && <button className="ghost small" onClick={() => act(j.id, "retry")}>Retry</button>}
                      {["QUEUED", "RUNNING", "PAUSED"].includes(j.state) && <button className="ghost small danger" onClick={() => act(j.id, "cancel")}>Cancel</button>}
                      {j.state === "QUEUED" && <button className="ghost small" title="Move to the front" onClick={() => act(j.id, "priority", { priority: 1 })}>Run next</button>}
                      {["COMPLETED", "FAILED", "CANCELLED"].includes(j.state) && <button className="ghost small" onClick={() => act(j.id, "delete")}>Remove</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {project && (
        <div className="panel">
          <h2>Outputs of “{project.name}”</h2>
          {(outputs.data ?? []).length === 0 ? <p className="muted">No renders yet.</p> : (
            <table className="data">
              <thead><tr><th>Kind</th><th>Rendered</th><th>Length</th><th>Speed</th><th>Technical QC</th><th>Flags</th><th /></tr></thead>
              <tbody>{outputs.data!.map((o) => (
                <tr key={o.id}>
                  <td><b>{o.kind.replace("_", " ")}</b></td>
                  <td className="small muted">{fmtDate(o.created_at)}</td>
                  <td className="num">{fmtTime(o.meta?.duration)}</td>
                  <td className="small muted num">{o.meta?.realtime_factor ? `${o.meta.realtime_factor}× realtime` : "–"}</td>
                  <td>{o.qc ? <span className={`badge ${o.qc.passed ? "ok" : "err"}`}>{o.qc.passed ? "passed" : "failed"}</span> : "–"}</td>
                  <td className="small">{o.meta?.flags?.not_for_publishing ? <span className="badge warn">not for publishing</span> : ""}</td>
                  <td><div className="row" style={{ justifyContent: "flex-end", gap: 2 }}>
                    <button className="ghost small" onClick={() => setPlay(o)}>Watch</button>
                    {o.qc?.report_path && <button className="ghost small" onClick={() => api.get(`/files?path=${encodeURIComponent(o.qc.report_path)}`).then(setReport).catch((e) => toast(e.message, true))}>QC report</button>}
                    {o.meta?.srt && <a className="btn ghost small" href={fileUrl(o.meta.srt, true)}>SRT</a>}
                    <a className="btn ghost small" href={fileUrl(o.path, true)}>Download</a>
                  </div></td>
                </tr>))}</tbody>
            </table>
          )}
        </div>
      )}
      {play && (
        <Modal title={`${play.kind} render`} onClose={() => setPlay(null)}>
          <video className={`player ${project?.format === "short" ? "phone" : ""}`} src={fileUrl(play.path)} controls autoPlay>
            {play.meta?.vtt && <track kind="captions" src={fileUrl(play.meta.vtt)} srcLang="en" label="Captions" />}
          </video>
          {play.qc && <QcList checks={play.qc.technical.checks} />}
        </Modal>
      )}
      {report !== null && <Modal title="Quality report" onClose={() => setReport(null)}><pre className="report">{report}</pre></Modal>}
    </>
  );
}

export function QcList({ checks }: { checks: Any[] }) {
  return (
    <div className="list" style={{ marginTop: 10 }}>
      {checks.map((c) => (
        <div className="item small row between" key={c.id} style={{ alignItems: "flex-start" }}>
          <span><b>{c.id.replace(/_/g, " ")}</b> <span className="muted">{c.detail}</span></span>
          <span className={`badge ${c.passed ? "ok" : c.level === "error" ? "err" : "warn"}`}>{c.passed ? "ok" : c.level}</span>
        </div>
      ))}
    </div>
  );
}
