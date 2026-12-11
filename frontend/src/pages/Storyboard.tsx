import { useEffect, useMemo, useState } from "react";
import { api, fmtTime, qs, TERMINAL, type Any } from "../api";
import { Empty, Field, JobLine, NeedProject, useAction, useApp, useJob, useLoad, useStyles } from "../ui";

const TRANSITIONS = ["cut", "fade", "dip_black", "dip_white", "wipe"];
const TIMES = ["day", "dusk", "night"];

export default function Storyboard() {
  const { project, projectId, reloadProject, go } = useApp();
  const styleCard = useStyles().find((x) => x.id === project?.style_id);
  const sb = useLoad<Any>(projectId ? `/projects/${projectId}/storyboard` : null);
  const segs = useLoad<Any[]>(projectId ? `/projects/${projectId}/segments` : null);
  const voc = useLoad<Any>(projectId ? `/projects/${projectId}/vocabulary` : null);
  const tl = useLoad<Any>(projectId ? `/projects/${projectId}/timeline` : null, [sb.data?.latest?.updated_at]);
  const paint = useLoad<Any>(projectId ? `/projects/${projectId}/paintings` : null, [sb.data?.latest?.updated_at]);
  const [sel, setSel] = useState<string | null>(null);
  const [draft, setDraft] = useState<Any | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const { busy, run } = useAction();
  const job = useJob(jobId, () => { sb.reload(); reloadProject(); });

  const latest = sb.data?.latest;
  const scenes: Any[] = latest?.storyboard?.scenes ?? [];
  const segText = useMemo(() => Object.fromEntries((segs.data ?? []).map((s) => [s.segment_key, s])), [segs.data]);
  const retimed = useMemo(() => Object.fromEntries((tl.data?.timeline?.scenes ?? []).map((s: Any) => [s.scene_id, s])), [tl.data]);
  const current = scenes.find((s) => s.scene_id === sel) ?? null;
  const paintSig = (paint.data?.places ?? []).map((g: Any) => g.painting?.id ?? "-").join(".");
  useEffect(() => { setDraft(current ? structuredClone(current) : null); }, [sel, latest?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!projectId || !project) return <NeedProject what="The storyboard" />;
  const scriptOk = project.summary?.script?.approved;

  const generate = (method: "ai" | "rule") => run("gen", async () => { const j = await api.post(`/projects/${projectId}/storyboard/generate`, { method }); setJobId(j.id); });
  const setScenes = (list: Any[], msg: string) => run("scenes", async () => { await api.put(`/projects/${projectId}/storyboard/scenes`, { scenes: list }); sb.reload(); tl.reload(); }, msg);
  const nextId = () => {
    const n = Math.max(0, ...scenes.map((s) => parseInt(s.scene_id.replace("scene_", ""), 10))) + 1;
    return `scene_${String(n).padStart(3, "0")}`;
  };
  const move = (i: number, d: number) => { const l = [...scenes]; [l[i], l[i + d]] = [l[i + d], l[i]]; setScenes(l, "Scenes reordered"); };
  const saveScene = () => run("scene", async () => { await api.put(`/projects/${projectId}/storyboard/scenes/${draft.scene_id}`, draft); sb.reload(); tl.reload(); }, "Scene saved");
  const upd = (fn: (d: Any) => void) => setDraft((d: Any) => { const n = structuredClone(d); fn(n); return n; });
  const thumb = (sc: Any) => `/api/projects/${projectId}/studio/frame?${qs({ scene_id: sc.scene_id, t: Math.min(sc.duration * 0.6, (retimed[sc.scene_id]?.duration ?? sc.duration) - 0.05), w: 300, captions: false, v: latest?.updated_at, p: paintSig })}`;
  const short = project.format === "short";

  if (!latest) {
    return (
      <>
        <div className="pagehead"><div><h1>Storyboard</h1><p>Turn the approved script into scenes.</p></div></div>
        <div className="panel">
          {job && job.state !== "COMPLETED" ? <JobLine job={job} /> : (
            <Empty title={scriptOk ? "Ready to storyboard" : "Approve the script first"} action={scriptOk ? (
              <div className="row" style={{ justifyContent: "center" }}>
                <button className="primary" disabled={!!busy} onClick={() => generate("ai")}>Storyboard with AI</button>
                <button disabled={!!busy} onClick={() => generate("rule")}>Build from rules (no AI)</button>
              </div>) : <button onClick={() => go("script")}>Open the script</button>}>
              The AI plans shots with the {project.style_id} vocabulary only; the rule builder maps each segment to a scene offline.
            </Empty>
          )}
        </div>
      </>
    );
  }

  return (
    <>
      <div className="pagehead">
        <div>
          <h1>Storyboard</h1>
          <p>Revision {latest.revision} · {scenes.length} scenes · {fmtTime(tl.data?.timeline?.duration)} with current narration · {latest.approved ? "approved" : "draft"}
            {latest.validation?.ok === false && <span style={{ color: "var(--red)" }}> · validation issues</span>}</p>
        </div>
        <div className="row">
          <button disabled={!!busy || !scriptOk} onClick={() => confirm("Replace this storyboard with a new AI draft? The current one stays in history.") && generate("ai")}>New AI draft</button>
          <button disabled={!!busy || !scriptOk} onClick={() => confirm("Rebuild the storyboard from rules?") && generate("rule")}>Rebuild from rules</button>
          <button className="primary" disabled={latest.approved || !!busy} onClick={() => run("approve", async () => { await api.post(`/projects/${projectId}/storyboard/${latest.id}/approve`); sb.reload(); reloadProject(); }, "Storyboard approved")}>Approve storyboard</button>
          {latest.approved && <button onClick={() => go("audio")}>Go to narration</button>}
        </div>
      </div>
      {job && job.state !== "COMPLETED" && <div className="panel tight" style={{ marginBottom: 12 }}><JobLine job={job} /></div>}
      {paint.data?.paintable && <Places data={paint.data} short={short} onChanged={paint.reload} />}
      {latest.approved && <div className="notice" style={{ marginBottom: 12 }}>This storyboard is approved. Edits are saved as a new draft revision, so the approved one stays intact.</div>}
      {(latest.validation?.scenes ?? []).some((v: Any) => (v.issues ?? []).length) && (
        <div className="notice warn" style={{ marginBottom: 12 }}>
          {(latest.validation.scenes as Any[]).flatMap((v) => (v.issues ?? []).map((x: Any, k: number) => (
            <div key={`${v.scene_id}${k}`} className="small"><span className={`badge ${x.level === "error" ? "err" : "warn"}`}>{x.level}</span> {x.message}</div>)))}
        </div>
      )}
      <div className="split" style={{ gridTemplateColumns: draft ? "minmax(0,1.6fr) minmax(320px,1fr)" : "1fr" }}>
        <div className="scenes" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(${short ? 190 : 260}px, 1fr))` }}>
          {scenes.map((sc, i) => {
            const rt = retimed[sc.scene_id];
            const ev = (sc.animation_events ?? [])[0];
            return (
              <div key={sc.scene_id} className={`scenecard ${sel === sc.scene_id ? "sel" : ""}`}>
                <button className="thumb" style={{ aspectRatio: short ? "9 / 16" : "16 / 9", border: 0, padding: 0, cursor: "pointer" }} onClick={() => setSel(sc.scene_id)} aria-label={`Edit scene ${i + 1}`}>
                  <img loading="lazy" src={thumb(sc)} alt={sc.summary || sc.scene_id} />
                </button>
                <div className="body">
                  <div className="row between"><b>Shot {i + 1}</b><span className="num muted">{fmtTime(rt?.duration ?? sc.duration)}{sc.duration_locked ? " · locked" : ""}</span></div>
                  <div className="dim" style={{ minHeight: 34 }}>{(sc.narration_segment_ids ?? []).map((k: string) => segText[k]?.text).filter(Boolean).join(" ") || <span className="muted">No narration</span>}</div>
                  <dl className="kv">
                    <dt>Characters</dt><dd>{(sc.characters ?? []).map((c: Any) => `${c.character_id.split("_")[1]} (${c.expression})${c.predrawn ? " · kept" : ""}`).join(", ") || "–"}</dd>
                    <dt>Background</dt><dd>{sc.background?.location || sc.background?.template} · {sc.background?.time_of_day}{sc.background?.paint === false ? " · hand-built" : ""}{sc.background?.continue_canvas ? " · same canvas" : ""}</dd>
                    <dt>Props</dt><dd>{(sc.props ?? []).map((p: Any) => p.prop_id).join(", ") || "–"}</dd>
                    <dt>Action</dt><dd>{sc.main_action || ev?.action || "–"}</dd>
                    <dt>Camera</dt><dd>{sc.camera?.move}</dd>
                    <dt>SFX</dt><dd>{(sc.audio_cues ?? []).map((c: Any) => c.sfx).join(", ") || "auto"}</dd>
                    <dt>Music</dt><dd>{sc.music || "episode bed"}</dd>
                    <dt>Transition</dt><dd>{sc.transition?.type}</dd>
                  </dl>
                  <div className="row" style={{ gap: 2, marginTop: 4 }}>
                    <button className="ghost small icon" aria-label="Move earlier" disabled={i === 0 || !!busy} onClick={() => move(i, -1)}>←</button>
                    <button className="ghost small icon" aria-label="Move later" disabled={i === scenes.length - 1 || !!busy} onClick={() => move(i, 1)}>→</button>
                    <button className="ghost small" disabled={!!busy} onClick={() => setScenes([...scenes.slice(0, i + 1), { ...structuredClone(sc), scene_id: nextId(), opening: null }, ...scenes.slice(i + 1)], "Scene duplicated")}>Duplicate</button>
                    <button className="ghost small danger" disabled={scenes.length === 1 || !!busy} onClick={() => confirm(`Delete shot ${i + 1}?`) && setScenes(scenes.filter((_, j) => j !== i), "Scene deleted")}>Delete</button>
                    <span style={{ flex: 1 }} />
                    <button className="ghost small" onClick={() => { setSel(sc.scene_id); go("studio"); localStorage.setItem("sf.studioScene", sc.scene_id); }}>Animate</button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
        {draft && (
          <div className="panel" style={{ position: "sticky", top: 0 }}>
            <div className="row between"><h2>Edit {draft.scene_id.replace("scene_", "shot ")}</h2><button className="ghost small" onClick={() => setSel(null)}>Close</button></div>
            <div className="stack">
              <Field label="Summary"><input value={draft.summary} onChange={(e) => upd((d) => { d.summary = e.target.value; })} /></Field>
              <div className="grid cols-2">
                <Field label="Duration (s)" hint="Narration still sets the final length unless locked.">
                  <input type="number" step={0.1} min={0.5} value={draft.duration} onChange={(e) => upd((d) => { d.duration = Number(e.target.value); })} /></Field>
                <label className="check" style={{ alignSelf: "center" }}><input type="checkbox" checked={!!draft.duration_locked} onChange={(e) => upd((d) => { d.duration_locked = e.target.checked; })} />Lock duration</label>
              </div>
              <div className="grid cols-2">
                <Field label="Background"><select value={draft.background.template} onChange={(e) => upd((d) => { d.background.template = e.target.value; })}>
                  {(voc.data?.backgrounds ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
                <Field label="Time of day"><select value={draft.background.time_of_day} onChange={(e) => upd((d) => { d.background.time_of_day = e.target.value; })}>
                  {TIMES.map((t) => <option key={t}>{t}</option>)}</select></Field>
              </div>
              {paint.data?.paintable && (
                <div className="grid cols-2">
                  <Field label="Place name" hint="Shots with the same place and time of day share one painting."><input value={draft.background.location ?? ""} maxLength={120}
                    placeholder={draft.background.template} onChange={(e) => upd((d) => { d.background.location = e.target.value; })} /></Field>
                  <label className="check" style={{ alignSelf: "center" }}><input type="checkbox" checked={draft.background.paint !== false}
                    onChange={(e) => upd((d) => { d.background.paint = e.target.checked; })} />Painted background</label>
                </div>
              )}
              {styleCard?.canvas_continuation && scenes.findIndex((x: Any) => x.scene_id === draft.scene_id) > 0 && (
                <label className="check"><input type="checkbox" checked={!!draft.background.continue_canvas}
                  onChange={(e) => upd((d) => { d.background.continue_canvas = e.target.checked; })} />
                  Continue the previous shot's canvas (keep its finished drawing and add to it)</label>
              )}
              {(draft.characters as Any[]).map((c, ci) => (
                <div key={c.ref} className="grid cols-3">
                  <Field label={`Character ${ci + 1}`}><select value={c.character_id} onChange={(e) => upd((d) => { d.characters[ci].character_id = e.target.value; })}>
                    {(voc.data?.characters ?? []).map((x: string) => <option key={x}>{x}</option>)}</select></Field>
                  <Field label="Expression"><select value={c.expression} onChange={(e) => upd((d) => { d.characters[ci].expression = e.target.value; })}>
                    {(voc.data?.expressions ?? []).map((x: string) => <option key={x}>{x}</option>)}</select></Field>
                  <Field label="Pose"><select value={c.pose} onChange={(e) => upd((d) => { d.characters[ci].pose = e.target.value; })}>
                    {(voc.data?.poses ?? []).map((x: string) => <option key={x}>{x}</option>)}</select></Field>
                </div>
              ))}
              {(draft.props as Any[]).map((p, pi) => (
                <Field key={p.ref} label={`Prop “${p.ref}”`}><select value={p.prop_id} onChange={(e) => upd((d) => { d.props[pi].prop_id = e.target.value; })}>
                  {(voc.data?.props ?? []).map((x: string) => <option key={x}>{x}</option>)}</select></Field>
              ))}
              {(draft.animation_events as Any[]).length > 0 && (
                <Field label="Main action" hint="Changes the first animated event. Fine timing lives in the Animation Studio.">
                  <select value={draft.animation_events[0].action} onChange={(e) => upd((d) => { d.animation_events[0].action = e.target.value; d.main_action = e.target.value; })}>
                    {(voc.data?.actions ?? []).map((x: string) => <option key={x}>{x}</option>)}</select></Field>
              )}
              <div className="grid cols-2">
                <Field label="Camera"><select value={draft.camera.move} onChange={(e) => upd((d) => { d.camera.move = e.target.value; })}>
                  {(voc.data?.camera_moves ?? []).map((x: string) => <option key={x}>{x}</option>)}</select></Field>
                <Field label="Transition out"><select value={draft.transition.type} onChange={(e) => upd((d) => { d.transition.type = e.target.value; })}>
                  {TRANSITIONS.map((x) => <option key={x}>{x}</option>)}</select></Field>
              </div>
              <label className="check"><input type="checkbox" checked={draft.caption?.enabled !== false} onChange={(e) => upd((d) => { d.caption = { ...(d.caption || {}), enabled: e.target.checked }; })} />Burn captions in this scene</label>
              <hr className="sep" />
              <h3>Narration in this scene</h3>
              {(draft.narration_segment_ids ?? []).map((k: string) => segText[k] && (
                <SegEdit key={k} seg={segText[k]} onSaved={() => { segs.reload(); tl.reload(); }} />
              ))}
              <div className="row"><button className="primary" disabled={!!busy} onClick={saveScene}>Save scene</button>
                <button onClick={() => setDraft(structuredClone(current))}>Revert</button></div>
            </div>
          </div>
        )}
      </div>
    </>
  );
}

function SegEdit({ seg, onSaved }: { seg: Any; onSaved: () => void }) {
  const { projectId } = useApp();
  const [text, setText] = useState(seg.text);
  const { busy, run } = useAction();
  return (
    <div className="stack" style={{ gap: 4 }}>
      <textarea rows={2} value={text} disabled={seg.locked} onChange={(e) => setText(e.target.value)} aria-label={`Narration ${seg.segment_key}`} />
      <div className="row small">
        <span className="muted">{seg.segment_key} · {seg.locked ? "locked voice take" : seg.path ? "has audio (will need regenerating)" : "no audio yet"}</span>
        <button className="small" disabled={text === seg.text || seg.locked || !!busy} onClick={() => run("seg", async () => { await api.patch(`/projects/${projectId}/segments/${seg.id}`, { text }); onSaved(); }, "Narration updated")}>Save line</button>
      </div>
    </div>
  );
}

const PAINTER_LABEL: Record<string, string> = { modal: "Modal", cloudflare: "Cloudflare" };

function Places({ data, short, onChanged }: { data: Any; short: boolean; onChanged: () => void }) {
  const { projectId } = useApp();
  const [jobId, setJobId] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const { busy, run } = useAction();
  const job = useJob(jobId, onChanged);
  const places: Any[] = data.places ?? [];
  const missing = places.filter((g) => !g.painting);
  const versions = (key: string) => (data.paintings ?? []).filter((p: Any) => p.key === key).reverse();
  const img = (id: string) => `/api/projects/${projectId}/paintings/${id}/image`;
  const paint = (keys: string[] | null, force: boolean) => run("paint", async () => {
    const j = await api.post(`/projects/${projectId}/paintings/paint`, { keys, force }); setJobId(j.id);
  });
  const working = !!job && !TERMINAL.includes(job.state);
  if (!places.length) return null;
  return (
    <div className="panel" style={{ marginBottom: 12 }}>
      <div className="row between">
        <div>
          <h2 style={{ margin: 0 }}>Places</h2>
          <p className="small muted">{places.length} place{places.length === 1 ? "" : "s"} · {missing.length ? `${missing.length} still use the hand-built background` : "all painted"}.
            Shots at the same place and time share one painting. <a href="#/settings?tab=painter">Painter settings</a></p>
        </div>
        <button className="primary" disabled={!missing.length || working || !!busy} onClick={() => paint(null, false)}>
          {missing.length ? `Paint ${missing.length} place${missing.length === 1 ? "" : "s"}` : "Everything is painted"}</button>
      </div>
      {job && (working || job.state === "FAILED") && <div style={{ marginTop: 8 }}><JobLine job={job} /></div>}
      {job?.state === "COMPLETED" && ((job.result?.notes ?? []).length > 0 || job.result?.skipped) && (
        <div className={`notice ${(job.result?.unpainted ?? []).length ? "warn" : ""} small`} style={{ marginTop: 8 }}>
          {job.result.skipped && <div>{job.result.skipped}</div>}
          {((job.result.notes ?? []) as string[]).map((n, i) => <div key={i}>{n}</div>)}
          {(job.result?.unpainted ?? []).length > 0 && <div>Still hand-built: {job.result.unpainted.join(", ")}.</div>}
        </div>
      )}
      <div className="places" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(${short ? 120 : 200}px, 1fr))` }}>
        {places.map((g) => {
          const vs = versions(g.key);
          return (
            <div key={g.key} className="place">
              <div className="thumb" style={{ aspectRatio: short ? "9 / 16" : "16 / 9" }}>
                {g.painting ? <img loading="lazy" src={img(g.painting.id)} alt={`Painting of ${g.location || g.template} at ${g.time_of_day}`} />
                  : <span className="small muted">hand-built</span>}
              </div>
              <div className="small"><b>{g.location || g.template}</b> · {g.time_of_day}</div>
              <div className="small muted">{g.scene_ids.length} shot{g.scene_ids.length === 1 ? "" : "s"}{g.painting ? ` · ${PAINTER_LABEL[g.painting.painter] ?? g.painting.painter}` : ""}</div>
              <div className="row" style={{ gap: 2 }}>
                <button className="ghost small" disabled={working || !!busy} onClick={() => paint([g.key], !!g.painting)}>{g.painting ? "Repaint" : "Paint"}</button>
                {vs.length > 1 && <button className="ghost small" onClick={() => setOpen(open === g.key ? null : g.key)}>{vs.length} versions</button>}
              </div>
              {open === g.key && (
                <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>
                  {vs.map((v: Any) => (
                    <button key={v.id} className={`versionpick ${v.active ? "on" : ""}`} disabled={v.active || !!busy} title={v.active ? "In use" : "Use this version"}
                      onClick={() => run("act", async () => { await api.post(`/projects/${projectId}/paintings/${v.id}/activate`); onChanged(); }, "Painting switched")}>
                      <img src={img(v.id)} alt={`Version from ${v.created_at ?? ""}`} />
                    </button>))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
