import { useEffect, useMemo, useState } from "react";
import { api, fmtDate, fmtTime, type Any } from "../api";
import { Empty, JobLine, Modal, NeedProject, useAction, useApp, useJob, useLoad } from "../ui";

const BEATS = ["hook", "setup", "build", "turn", "payoff", "cta"];
type Seg = { id: string; text: string; beat: string; delivery?: string | null; visual?: string | null; speaker?: string };
type Doc = { title: string; hook: string; segments: Seg[]; language?: string };

const words = (t: string) => t.replace(/\[[^\]]*\]/g, " ").split(/\s+/).filter(Boolean).length;
const estSeconds = (t: string) => words(t) / 2.5 + 0.25;

export default function ScriptEditor() {
  const { project, projectId, reloadProject, go } = useApp();
  const script = useLoad<Any>(projectId ? `/projects/${projectId}/script` : null);
  const sb = useLoad<Any>(projectId ? `/projects/${projectId}/storyboard` : null);
  const style = useLoad<Any>(project ? `/styles/${project.style_id}` : null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [dirty, setDirty] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [revise, setRevise] = useState<{ idx: number; instruction: string; result?: string } | null>(null);
  const [history, setHistory] = useState(false);
  const { busy, run } = useAction();
  const job = useJob(jobId, () => { script.reload(); reloadProject(); });

  const latest = script.data?.latest;
  useEffect(() => { if (latest && !dirty) setDoc(structuredClone(latest.doc)); }, [latest?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const sceneOf = useMemo(() => {
    const m: Record<string, string[]> = {};
    for (const sc of sb.data?.latest?.storyboard?.scenes ?? []) for (const s of sc.narration_segment_ids ?? []) (m[s] ||= []).push(sc.scene_id.replace("scene_", "Scene "));
    return m;
  }, [sb.data]);

  if (!projectId || !project) return <NeedProject what="The script editor" />;
  const idea = project.episode?.idea;
  const runtime = doc ? doc.segments.reduce((a, s) => a + estSeconds(s.text), 0) : 0;
  const st = project.settings;

  const edit = (fn: (d: Doc) => void) => { setDoc((d) => { const n = structuredClone(d!); fn(n); return n; }); setDirty(true); };
  const renumber = (d: Doc) => d.segments.forEach((s, i) => (s.id = `seg_${String(i + 1).padStart(3, "0")}`));
  const save = () => run("save", async () => { await api.post(`/projects/${projectId}/script`, { doc }); setDirty(false); script.reload(); reloadProject(); }, "Script saved as a new revision");
  const generate = () => run("gen", async () => { const j = await api.post(`/projects/${projectId}/script/generate`); setJobId(j.id); setDirty(false); });

  if (!latest && !doc) {
    return (
      <>
        <div className="pagehead"><div><h1>Script</h1><p>{idea?.title ? `Idea: ${idea.title}` : "Choose an idea first, or start writing."}</p></div></div>
        <div className="panel">
          {job && job.state !== "COMPLETED" ? <JobLine job={job} /> : (
            <Empty title="No script yet" action={<div className="row" style={{ justifyContent: "center" }}>
              <button className="primary" disabled={!idea?.title || !!busy} onClick={generate}>Write the script with AI</button>
              <button onClick={() => { setDoc({ title: idea?.title || project.name, hook: idea?.hook || "", segments: [{ id: "seg_001", beat: "hook", text: idea?.hook || "" }] }); setDirty(true); }}>Write it myself</button>
              {!idea?.title && <button onClick={() => go("create")}>Choose an idea</button>}
            </div>}>
              The script is split into narration segments. Each segment becomes one voice clip and drives scene timing.
            </Empty>
          )}
        </div>
      </>
    );
  }
  if (!doc) return null;
  const checks = latest?.checks;

  return (
    <>
      <div className="pagehead">
        <div>
          <h1>Script</h1>
          <p>Revision {latest?.revision ?? "–"} {latest?.approved ? "· approved" : "· draft"} · source {latest?.source ?? "manual"} · estimated <b className="num">{fmtTime(runtime)}</b> (target {st.min_s}–{st.max_s}s)</p>
        </div>
        <div className="row">
          <button onClick={() => setHistory(true)}>Revision history</button>
          <button disabled={!!busy || !idea?.title} onClick={() => { if (!dirty || confirm("Discard unsaved edits and write a new AI draft?")) generate(); }}>New AI draft</button>
          <button className="primary" disabled={!dirty || !!busy} onClick={save}>Save revision</button>
          <button disabled={dirty || !latest || latest.approved || !!busy} onClick={() => run("approve", async () => {
            await api.post(`/projects/${projectId}/script/${latest.id}/approve`); script.reload(); reloadProject();
          }, "Script approved; narration segments updated")}>Approve script</button>
          {latest?.approved && !dirty && <button onClick={() => go("storyboard")}>Go to storyboard</button>}
        </div>
      </div>
      {job && job.state !== "COMPLETED" && <div className="panel tight" style={{ marginBottom: 12 }}><JobLine job={job} /></div>}
      <div className="split">
        <div>
          <div className="panel">
            <div className="stack">
              <label className="field">Title<input value={doc.title} onChange={(e) => edit((d) => { d.title = e.target.value; })} /></label>
              <label className="field">Hook<textarea rows={2} value={doc.hook} onChange={(e) => edit((d) => { d.hook = e.target.value; })} /></label>
            </div>
          </div>
          <div className="panel">
            <div className="row between"><h2>Narration segments</h2><span className="small muted">{doc.segments.length} segments · {doc.segments.reduce((a, s) => a + words(s.text), 0)} words</span></div>
            <div className="list">
              {doc.segments.map((s, i) => (
                <div className="item" key={i}>
                  <div className="row between" style={{ marginBottom: 4 }}>
                    <span className="row small">
                      <b className="num">{s.id.replace("seg_", "#")}</b>
                      <select value={s.beat} onChange={(e) => edit((d) => { d.segments[i].beat = e.target.value; })} aria-label="Story beat">
                        {BEATS.map((b) => <option key={b}>{b}</option>)}</select>
                      <span className="muted num">{fmtTime(estSeconds(s.text))}</span>
                      {sceneOf[s.id] && <span className="badge info">{sceneOf[s.id].join(", ")}</span>}
                    </span>
                    <span className="row" style={{ gap: 2 }}>
                      <button className="ghost small" onClick={() => setRevise({ idx: i, instruction: "" })}>Rewrite with AI</button>
                      <button className="ghost small icon" aria-label="Move up" disabled={i === 0} onClick={() => edit((d) => { [d.segments[i - 1], d.segments[i]] = [d.segments[i], d.segments[i - 1]]; renumber(d); })}>↑</button>
                      <button className="ghost small icon" aria-label="Move down" disabled={i === doc.segments.length - 1} onClick={() => edit((d) => { [d.segments[i + 1], d.segments[i]] = [d.segments[i], d.segments[i + 1]]; renumber(d); })}>↓</button>
                      <button className="ghost small icon" aria-label="Insert after" onClick={() => edit((d) => { d.segments.splice(i + 1, 0, { id: "", beat: "build", text: "" }); renumber(d); })}>+</button>
                      <button className="ghost small icon danger" aria-label="Remove" disabled={doc.segments.length === 1} onClick={() => edit((d) => { d.segments.splice(i, 1); renumber(d); })}>×</button>
                    </span>
                  </div>
                  <textarea rows={2} style={{ width: "100%" }} value={s.text} onChange={(e) => edit((d) => { d.segments[i].text = e.target.value; })} aria-label={`Segment ${i + 1} text`} />
                  <div className="grid cols-2" style={{ marginTop: 6 }}>
                    <input placeholder="Delivery (e.g. hushed, slower)" value={s.delivery ?? ""} onChange={(e) => edit((d) => { d.segments[i].delivery = e.target.value || null; })} aria-label="Delivery" />
                    <input placeholder="Visual note for the storyboard" value={s.visual ?? ""} onChange={(e) => edit((d) => { d.segments[i].visual = e.target.value || null; })} aria-label="Visual note" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div>
          {checks && (
            <div className="panel">
              <h2>Script checks</h2>
              <div className="list">
                {checks.items.map((c: Any) => (
                  <div className="item small row between" key={c.id} style={{ alignItems: "flex-start" }}>
                    <span>{c.detail}</span>
                    <span className={`badge ${c.passed ? "ok" : c.level === "error" ? "err" : "warn"}`}>{c.passed ? "ok" : c.level}</span>
                  </div>
                ))}
              </div>
              {dirty && <p className="small muted" style={{ marginTop: 6 }}>Checks run again when you save.</p>}
            </div>
          )}
          <div className="panel">
            <h2>Characters</h2>
            <p className="small muted">{project.style_id} characters available to the storyboard.</p>
            <div className="list">
              {(style.data?.characters ?? []).map((c: Any) => (
                <div className="item small" key={c.id}><b>{c.name}</b> <span className="muted">{c.role || c.personality || c.description || ""}</span></div>
              ))}
            </div>
          </div>
          {idea?.title && (
            <div className="panel"><h2>Idea</h2><p><b>{idea.title}</b></p>{idea.premise && <p className="small dim">{idea.premise}</p>}</div>
          )}
        </div>
      </div>

      {revise && (
        <Modal title={`Rewrite segment ${revise.idx + 1}`} onClose={() => setRevise(null)} actions={<>
          <button onClick={() => setRevise(null)}>Cancel</button>
          {revise.result === undefined ? (
            <button className="primary" disabled={!revise.instruction.trim() || !!busy} onClick={() => run("rev", async () => {
              const r = await api.post(`/projects/${projectId}/script/revise-segment`, { text: doc.segments[revise.idx].text, instruction: revise.instruction });
              setRevise({ ...revise, result: r.text });
            })}>{busy === "rev" ? "Writing…" : "Suggest rewrite"}</button>
          ) : (
            <button className="primary" onClick={() => { edit((d) => { d.segments[revise.idx].text = revise.result!; }); setRevise(null); }}>Use this version</button>
          )}</>}>
          <p className="small muted">Only this segment changes. The rest of the script stays as it is.</p>
          <p className="dim">{doc.segments[revise.idx].text}</p>
          <label className="field">What should change?<input autoFocus value={revise.instruction} onChange={(e) => setRevise({ ...revise, instruction: e.target.value, result: undefined })} placeholder="Shorter, more surprising, simpler words" /></label>
          {revise.result !== undefined && <div className="notice ok" style={{ marginTop: 10 }}>{revise.result}</div>}
        </Modal>
      )}
      {history && (
        <Modal title="Script revisions" onClose={() => setHistory(false)}>
          <div className="list">{(script.data?.history ?? []).map((h: Any) => (
            <div className="item row between" key={h.id}>
              <span><b>r{h.revision}</b> {h.title} <span className="muted small">{h.source} · {fmtDate(h.created_at)}</span> {h.approved && <span className="badge ok">approved</span>}</span>
              <button className="small" onClick={() => { setDoc(structuredClone(h.doc)); setDirty(true); setHistory(false); }}>Load into editor</button>
            </div>))}</div>
        </Modal>
      )}
    </>
  );
}
