import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { api, fileUrl, fmtTime, type Any } from "../api";
import { Field, JobLine, Modal, NeedProject, useAction, useApp, useJob, useLoad } from "../ui";

const EASES = ["linear", "ease_in", "ease_out", "ease_in_out", "anticipate", "overshoot", "anticipate_overshoot", "bounce", "elastic", "step"];
const CAMERA_ACTIONS = ["camera_push", "camera_pull", "camera_pan", "camera_shake", "camera_focus"];
const TEXT_ACTIONS = ["text_reveal", "text_hide", "emphasis"];
type Sel = { kind: "scene" | "background" | "camera" | "captions" | "character" | "prop" | "text" | "light"; ref?: string };
type Clip = { kind: "event" | "text" | "cue"; idx: number };

export default function AnimationStudio() {
  const { project, projectId, toast } = useApp();
  const voc = useLoad<Any>(projectId ? `/projects/${projectId}/vocabulary` : null);
  const sounds = useLoad<Any>("/library/sounds");
  const sb = useLoad<Any>(projectId ? `/projects/${projectId}/storyboard` : null);
  const sceneIds: string[] = (sb.data?.latest?.storyboard?.scenes ?? []).map((s: Any) => s.scene_id);
  const [sceneId, setSceneId] = useState<string | null>(localStorage.getItem("sf.studioScene"));
  const activeId = sceneId && sceneIds.includes(sceneId) ? sceneId : sceneIds[0] ?? null;
  const info = useLoad<Any>(projectId && activeId ? `/projects/${projectId}/studio/scene?scene_id=${activeId}` : null);

  const [draft, setDraft] = useState<Any | null>(null);
  const past = useRef<Any[]>([]);
  const future = useRef<Any[]>([]);
  const [, force] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "unsaved" | "error">("saved");
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [img, setImg] = useState<string | null>(null);
  const [frameErr, setFrameErr] = useState<string | null>(null);
  const [captions, setCaptions] = useState(true);
  const [sel, setSel] = useState<Sel>({ kind: "scene" });
  const [clip, setClip] = useState<Clip | null>(null);
  const [pps, setPps] = useState(170);
  const [kf, setKf] = useState<Any | null>(null);
  const [previewJob, setPreviewJob] = useState<string | null>(null);
  const [previewVideo, setPreviewVideo] = useState<string | null>(null);
  const { run } = useAction();
  const delRef = useRef<((c: Clip) => void) | null>(null);

  // load scene (retimed to narration) into the editor
  useEffect(() => {
    if (!info.data) return;
    setDraft(structuredClone(info.data.scene));
    past.current = []; future.current = [];
    setDirty(false); setSaveState("saved"); setT(0); setClip(null);
  }, [info.data?.scene?.scene_id, info.data?.storyboard?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const commit = useCallback((fn: (d: Any) => void, pushHistory = true) => {
    setDraft((d: Any) => {
      if (!d) return d;
      if (pushHistory) { past.current.push(d); if (past.current.length > 100) past.current.shift(); future.current = []; }
      const n = structuredClone(d);
      fn(n);
      return n;
    });
    setDirty(true); setSaveState("unsaved");
  }, []);
  const undo = useCallback(() => { const p = past.current.pop(); if (!p) return; setDraft((d: Any) => { future.current.push(d); return p; }); setDirty(true); setSaveState("unsaved"); force((x) => x + 1); }, []);
  const redo = useCallback(() => { const f = future.current.pop(); if (!f) return; setDraft((d: Any) => { past.current.push(d); return f; }); setDirty(true); setSaveState("unsaved"); force((x) => x + 1); }, []);

  // autosave
  useEffect(() => {
    if (!dirty || !draft || !projectId) return;
    const h = setTimeout(async () => {
      setSaveState("saving");
      try {
        await api.put(`/projects/${projectId}/storyboard/scenes/${draft.scene_id}`, draft);
        setDirty(false); setSaveState("saved");
        if (info.data?.storyboard?.approved) { toast("Saved as a new draft revision; the approved storyboard is unchanged."); sb.reload(); }
      } catch (e: Any) { setSaveState("error"); toast(`Autosave failed: ${e.message}`, true); }
    }, 1400);
    return () => clearTimeout(h);
  }, [draft, dirty]); // eslint-disable-line react-hooks/exhaustive-deps

  // frame rendering (latest request wins)
  const reqId = useRef(0);
  const renderFrame = useCallback(async (time: number, w: number) => {
    if (!draft || !projectId) return;
    const id = ++reqId.current;
    try {
      const res = await fetch(`/api/projects/${projectId}/studio/frame`, {
        method: "POST", headers: { "Content-Type": "application/json", "X-StickFrame": "1" },
        body: JSON.stringify({ scene: draft, t: time, w, captions }),
      });
      if (!res.ok) { const j = await res.json().catch(() => ({})); throw new Error(j.detail || res.statusText); }
      const blob = await res.blob();
      if (id !== reqId.current) return;
      setImg((old) => { if (old) URL.revokeObjectURL(old); return URL.createObjectURL(blob); });
      setFrameErr(null);
    } catch (e: Any) { if (id === reqId.current) setFrameErr(String(e.message || e)); }
  }, [draft, projectId, captions]);
  const short = project?.format === "short";
  useEffect(() => {
    if (playing) return;
    const h = setTimeout(() => renderFrame(t, short ? 540 : 960), 90);
    return () => clearTimeout(h);
  }, [t, renderFrame, playing, short]);

  // playback: fetch frames as fast as the renderer allows, advancing by wall-clock time
  useEffect(() => {
    if (!playing || !draft) return;
    let live = true;
    const t0 = performance.now();
    const start = t >= draft.duration - 0.05 ? 0 : t;
    (async () => {
      while (live) {
        const now = start + (performance.now() - t0) / 1000;
        if (now >= draft.duration) { setT(draft.duration - 0.001); setPlaying(false); break; }
        setT(now);
        await renderFrame(now, short ? 300 : 520);
      }
    })();
    return () => { live = false; };
  }, [playing]); // eslint-disable-line react-hooks/exhaustive-deps

  // keyboard shortcuts
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
      else if (e.key === " ") { e.preventDefault(); setPlaying((p) => !p); }
      else if (e.key === "ArrowRight") setT((x) => Math.min((draft?.duration ?? 1) - 0.001, x + 1 / 30));
      else if (e.key === "ArrowLeft") setT((x) => Math.max(0, x - 1 / 30));
      else if ((e.key === "Delete" || e.key === "Backspace") && clip) { delRef.current?.(clip); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  const pj = useJob(previewJob, (j) => {
    if (j.state === "COMPLETED" && j.result?.video) setPreviewVideo(j.result.video);
    else if (j.state === "FAILED") toast(`Preview failed: ${j.error}`, true);
    setPreviewJob(null);
  });

  if (!projectId || !project) return <NeedProject what="The Animation Studio" />;
  if (sb.data && !sb.data.latest) return <div className="content"><div className="panel">Create a storyboard first; the Studio animates its scenes.</div></div>;
  if (!draft || !info.data) return <div style={{ padding: 24 }} className="muted">{info.error ?? "Loading scene…"}</div>;

  const d = draft;
  const ev: Any[] = d.animation_events ?? [];
  const dur: number = d.duration;
  const deleteClip = (c: Clip) => {
    commit((n) => {
      if (c.kind === "event") n.animation_events.splice(c.idx, 1);
      else if (c.kind === "cue") n.audio_cues.splice(c.idx, 1);
      else if (c.kind === "text") n.texts.splice(c.idx, 1);
    });
    setClip(null);
  };
  delRef.current = deleteClip;
  const targetsOf = () => [
    ...(d.characters ?? []).map((c: Any) => ({ ref: c.ref, label: `${c.ref} (character)` })),
    ...(d.props ?? []).map((p: Any) => ({ ref: p.ref, label: `${p.ref} (prop)` })),
    ...(d.lights ?? []).map((l: Any) => ({ ref: l.ref, label: `${l.ref} (light)` })),
    ...(d.texts ?? []).map((x: Any) => ({ ref: x.ref, label: `${x.ref} (text)` })),
  ];
  const newRef = (base: string, list: Any[]) => { let i = 1; while (list.some((x) => x.ref === `${base}${i}`)) i++; return `${base}${i}`; };
  const nextEvId = () => { let i = ev.length + 1; while (ev.some((e) => e.id === `e${i}`)) i++; return `e${i}`; };

  const addEvent = (action: string, target: string) => {
    commit((n) => { n.animation_events.push({ id: nextEvId(), action, target, start: Math.round(t * 100) / 100, duration: 0.6, params: {}, ease: "ease_in_out" }); });
    setClip({ kind: "event", idx: ev.length });
  };

  const openKeyframe = async () => {
    if (!sel.ref) return;
    const r = await api.post(`/projects/${projectId}/studio/frame`, { scene: d, t, w: 200, captions: false, state: true });
    const [W, H] = r.design;
    const list = sel.kind === "character" ? r.state.characters : r.state.props;
    const s = list.find((x: Any) => x.ref === sel.ref);
    if (!s) return;
    setKf({ ref: sel.ref, kind: sel.kind, x: +(s.x / W).toFixed(3), y: +(s.y / H).toFixed(3), scale: +s.scale.toFixed(3), rotation: +(s.rotation ?? 0).toFixed(1), opacity: +s.opacity.toFixed(2), duration: 0.6, ease: "ease_in_out" });
  };

  // ---------------- timeline lanes
  type Lane = { label: string; clips: { key: string; start: number; dur: number; label: string; cls: string; clip?: Clip; locked?: boolean }[] };
  const evClips = (pred: (e: Any) => boolean) => ev.map((e, i) => ({ e, i })).filter(({ e }) => pred(e)).map(({ e, i }) => ({
    key: `ev${i}`, start: e.start, dur: Math.max(0.08, e.duration), label: e.action === "transform" ? "◆ keyframe" : e.action.replace(/_/g, " "),
    cls: e.action === "transform" ? "light" : "", clip: { kind: "event" as const, idx: i } }));
  const charRefs = new Set((d.characters ?? []).map((c: Any) => c.ref));
  const propRefs = new Set((d.props ?? []).map((p: Any) => p.ref));
  const lightRefs = new Set((d.lights ?? []).map((p: Any) => p.ref));
  const textRefs = new Set((d.texts ?? []).map((p: Any) => p.ref));
  const lanes: Lane[] = [
    { label: `Background · ${d.background.template}`, clips: [{ key: "bg", start: 0, dur, label: `${d.background.template} · ${d.background.time_of_day}`, cls: "cap", locked: true },
      ...evClips((e) => ["ambient_change", "fx"].includes(e.action) || (!e.target && !CAMERA_ACTIONS.includes(e.action)))] },
    ...(d.characters ?? []).map((c: Any) => ({ label: c.ref, clips: evClips((e) => e.target === c.ref).map((x) => ({ ...x, cls: x.cls || "char" })) })),
    ...(d.props ?? []).filter((p: Any) => p.layer !== "foreground").map((p: Any) => ({ label: `${p.ref} · ${p.prop_id}`, clips: evClips((e) => e.target === p.ref).map((x) => ({ ...x, cls: x.cls || "prop" })) })),
    ...(d.props ?? []).filter((p: Any) => p.layer === "foreground").map((p: Any) => ({ label: `Foreground · ${p.ref}`, clips: evClips((e) => e.target === p.ref).map((x) => ({ ...x, cls: x.cls || "prop" })) })),
    ...(d.lights ?? []).map((l: Any) => ({ label: `Light · ${l.ref}`, clips: evClips((e) => e.target === l.ref).map((x) => ({ ...x, cls: "light" })) })),
    ...(d.texts ?? []).map((x: Any, i: number) => ({ label: `Text · ${x.ref}`, clips: [
      { key: `tx${i}`, start: x.start, dur: Math.max(0.2, (x.end ?? dur) - x.start), label: x.text, cls: "text", clip: { kind: "text" as const, idx: i } },
      ...evClips((e) => e.target === x.ref && TEXT_ACTIONS.includes(e.action)).map((c) => ({ ...c, cls: "text" }))] })),
    { label: `Camera · ${d.camera.move}`, clips: [{ key: "cam", start: 0, dur, label: `${d.camera.move} ${d.camera.move !== "static" ? `(${d.camera.intensity})` : ""}`, cls: "cam", locked: true },
      ...evClips((e) => CAMERA_ACTIONS.includes(e.action)).map((x) => ({ ...x, cls: "cam" })),
      ...(d.shots ?? []).map((s: Any, i: number) => ({ key: `sh${i}`, start: s.start, dur: 0.12, label: s.label, cls: "key", locked: true }))] },
    { label: "Narration", clips: info.data.narration.map((n: Any) => ({ key: n.segment_id, start: n.start, dur: n.duration, label: `${n.measured ? "" : "≈ "}${n.text ?? n.segment_id}`, cls: "nar", locked: true })) },
    { label: "Music", clips: [{ key: "mus", start: 0, dur, label: info.data.tracks.find((x: Any) => x.kind === "music")?.name ?? `${info.data.music?.profile ?? "episode"} bed`, cls: "mus", locked: true }] },
    { label: "SFX", clips: [
      ...(d.audio_cues ?? []).map((c: Any, i: number) => ({ key: `cue${i}`, start: c.at, dur: Math.max(0.25, c.duration ?? 0.4), label: c.sfx, cls: "sfx", clip: { kind: "cue" as const, idx: i } })),
      ...info.data.auto_sfx.filter((a: Any) => !(d.audio_cues ?? []).some((c: Any) => c.event_id && c.event_id === a.event_id)).map((a: Any, i: number) => ({ key: `auto${i}`, start: a.at, dur: 0.3, label: `auto: ${a.sfx}`, cls: "cap", locked: true }))] },
    { label: "Captions", clips: d.caption?.enabled === false ? [] : info.data.captions.map((c: Any, i: number) => ({ key: `c${i}`, start: c.start, dur: c.end - c.start, label: c.text, cls: "cap", locked: true })) },
  ];
  const orphan = ev.filter((e) => e.target && !charRefs.has(e.target) && !propRefs.has(e.target) && !lightRefs.has(e.target) && !textRefs.has(e.target));

  const dragClip = (e: RPointerEvent, c: Clip, mode: "move" | "resize") => {
    e.stopPropagation();
    setClip(c);
    const x0 = e.clientX;
    const src = c.kind === "event" ? ev[c.idx] : c.kind === "cue" ? d.audio_cues[c.idx] : d.texts[c.idx];
    const s0 = c.kind === "cue" ? src.at : src.start;
    const d0 = c.kind === "event" ? src.duration : c.kind === "text" ? (src.end ?? dur) - src.start : src.duration ?? 0.4;
    let first = true;
    const move = (m: PointerEvent) => {
      const dt = (m.clientX - x0) / pps;
      if (Math.abs(dt) < 0.01) return;
      commit((n) => {
        const r = (v: number) => Math.round(v * 100) / 100;
        if (c.kind === "event") {
          const o = n.animation_events[c.idx];
          if (mode === "move") o.start = r(Math.max(0, Math.min(dur - 0.05, s0 + dt))); else o.duration = r(Math.max(0.05, Math.min(dur - o.start, d0 + dt)));
        } else if (c.kind === "cue") {
          const o = n.audio_cues[c.idx];
          if (mode === "move") o.at = r(Math.max(0, Math.min(dur - 0.05, s0 + dt)));
        } else {
          const o = n.texts[c.idx];
          if (mode === "move") { o.start = r(Math.max(0, Math.min(dur - 0.1, s0 + dt))); if (src.end != null) o.end = r(Math.min(dur, o.start + d0)); }
          else o.end = r(Math.max(o.start + 0.2, Math.min(dur, s0 + d0 + dt)));
        }
      }, first);
      first = false;
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  const seekFromRuler = (e: RPointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const f = (m: { clientX: number }) => setT(Math.max(0, Math.min(dur - 0.001, (m.clientX - rect.left) / pps)));
    f(e);
    setPlaying(false);
    const up = () => { window.removeEventListener("pointermove", f); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", f);
    window.addEventListener("pointerup", up);
  };

  const width = Math.max(600, dur * pps + 40);
  const idx = info.data.index as number;
  const selEvent = clip?.kind === "event" ? ev[clip.idx] : null;

  return (
    <div className="studio">
      {/* ---------- layers ---------- */}
      <div className="layers">
        <div style={{ padding: "10px 12px 0" }}>
          <select value={activeId ?? ""} onChange={(e) => { if (dirty) return toast("Wait for autosave before switching scenes", true); localStorage.setItem("sf.studioScene", e.target.value); setSceneId(e.target.value); }}
            aria-label="Scene" style={{ width: "100%" }}>
            {sceneIds.map((s, i) => <option key={s} value={s}>Shot {i + 1} · {s}</option>)}
          </select>
        </div>
        <h4>Scene</h4>
        {([["scene", "Scene timing"], ["background", "Background"], ["camera", "Camera"], ["captions", "Captions & transition"]] as const).map(([k, l]) => (
          <div key={k} className={`layer ${sel.kind === k ? "sel" : ""}`} onClick={() => setSel({ kind: k })}>{l}</div>
        ))}
        <h4>Characters</h4>
        {(d.characters ?? []).map((c: Any) => <div key={c.ref} className={`layer ${sel.ref === c.ref ? "sel" : ""}`} onClick={() => setSel({ kind: "character", ref: c.ref })}>
          {c.ref}<span className="kind">{c.character_id.split("_")[1]}{c.visible === false ? " · hidden" : ""}</span></div>)}
        <h4>Props</h4>
        {(d.props ?? []).map((p: Any) => <div key={p.ref} className={`layer ${sel.ref === p.ref ? "sel" : ""}`} onClick={() => setSel({ kind: "prop", ref: p.ref })}>
          {p.ref}<span className="kind">{p.prop_id}{p.layer !== "main" ? ` · ${p.layer === "foreground" ? "fg" : "bg"}` : ""}</span></div>)}
        {(d.lights ?? []).length > 0 && <h4>Lights</h4>}
        {(d.lights ?? []).map((l: Any) => <div key={l.ref} className={`layer ${sel.ref === l.ref ? "sel" : ""}`} onClick={() => setSel({ kind: "light", ref: l.ref })}>{l.ref}<span className="kind">{l.kind}</span></div>)}
        <h4>Text</h4>
        {(d.texts ?? []).map((x: Any) => <div key={x.ref} className={`layer ${sel.ref === x.ref ? "sel" : ""}`} onClick={() => setSel({ kind: "text", ref: x.ref })}>
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{x.text}</span><span className="kind">{x.role}</span></div>)}
        <div className="stack" style={{ padding: 12, gap: 6 }}>
          <button className="small" onClick={() => { const ref = newRef("char", d.characters); commit((n) => n.characters.push({ ref, character_id: voc.data?.characters?.[0], x: 0.5, scale: 1, facing: "right", pose: "stand", expression: "neutral", visible: true, layer: 0, talking: false })); setSel({ kind: "character", ref }); }}>Add character</button>
          <button className="small" onClick={() => { const ref = newRef("prop", d.props); commit((n) => n.props.push({ ref, prop_id: voc.data?.props?.[0], x: 0.5, scale: 1, rotation: 0, state: {}, layer: "main", visible: true, flip: false })); setSel({ kind: "prop", ref }); }}>Add prop</button>
          <button className="small" onClick={() => { const ref = newRef("t", d.texts); commit((n) => n.texts.push({ ref, text: "New text", role: "label", x: 0.5, y: 0.3, size: 1, start: Math.round(t * 10) / 10, reveal: "write_on", emphasis: [], underline: false, group: 0 })); setSel({ kind: "text", ref }); }}>Add text</button>
          <button className="small" onClick={() => { const ref = newRef("light", d.lights); commit((n) => n.lights.push({ ref, kind: "point", x: 0.5, y: 0.25, radius: 0.35, intensity: 1, color: "#ffd28a", angle: 90, spread: 28, on: true })); setSel({ kind: "light", ref }); }}>Add light</button>
        </div>
      </div>

      {/* ---------- stage ---------- */}
      <div className="stagearea">
        <div className="viewport">
          {img ? <img src={img} alt={`Frame at ${t.toFixed(2)} s`} style={{ aspectRatio: short ? "9/16" : "16/9" }} /> : <span className="muted">Rendering frame…</span>}
          {frameErr && <div className="notice err" style={{ position: "absolute", bottom: 12, left: 12, right: 12 }}>{frameErr}</div>}
        </div>
        <div className="transport">
          <button className="icon" onClick={() => setT(0)} aria-label="Go to start">⏮</button>
          <button className="primary icon" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause" : "Play"}>{playing ? "❚❚" : "▶"}</button>
          <span className="num small" style={{ minWidth: 104 }}>{t.toFixed(2)} / {dur.toFixed(2)} s</span>
          <input type="range" min={0} max={dur} step={1 / 30} value={t} onChange={(e) => { setPlaying(false); setT(Number(e.target.value)); }} style={{ flex: 1 }} aria-label="Playhead" />
          <label className="check small"><input type="checkbox" checked={captions} onChange={(e) => setCaptions(e.target.checked)} />Captions</label>
          <button className="small" disabled={!!previewJob || dirty} title={dirty ? "Wait for autosave" : "Render this scene with narration, music and effects"}
            onClick={() => run("prev", async () => { const j = await api.post(`/projects/${projectId}/render`, { mode: "scene", scene_id: d.scene_id, priority: 10 }); setPreviewJob(j.id); })}>Preview with sound</button>
          <span className="small" style={{ color: saveState === "error" ? "var(--red)" : "var(--muted)", minWidth: 70, textAlign: "right" }}>
            {saveState === "saving" ? "Saving…" : saveState === "unsaved" ? "Unsaved" : saveState === "error" ? "Not saved" : "Saved"}</span>
          <button className="ghost icon" onClick={undo} disabled={!past.current.length} aria-label="Undo" title="Undo (Ctrl+Z)">↶</button>
          <button className="ghost icon" onClick={redo} disabled={!future.current.length} aria-label="Redo" title="Redo (Ctrl+Y)">↷</button>
        </div>
        {pj && <div style={{ padding: "6px 12px", background: "var(--slate)" }}><JobLine job={pj} /></div>}
      </div>

      {/* ---------- inspector ---------- */}
      <div className="inspector">
        {selEvent ? (
          <EventInspector key={clip!.idx} e={selEvent} dur={dur} targets={targetsOf()} actions={voc.data?.actions ?? []}
            onChange={(fn) => commit((n) => fn(n.animation_events[clip!.idx]))} onDelete={() => deleteClip(clip!)} onClose={() => setClip(null)} />
        ) : clip?.kind === "cue" ? (
          <CueInspector c={d.audio_cues[clip.idx]} sfx={sounds.data?.sfx ?? []} onChange={(fn) => commit((n) => fn(n.audio_cues[clip.idx]))} onDelete={() => deleteClip(clip)} onClose={() => setClip(null)} />
        ) : (
          <LayerInspector sel={sel} d={d} voc={voc.data} t={t} commit={commit} addEvent={addEvent} openKeyframe={openKeyframe}
            onDelete={(kind, ref) => { commit((n) => { n[kind] = n[kind].filter((x: Any) => x.ref !== ref); n.animation_events = n.animation_events.filter((e: Any) => e.target !== ref); }); setSel({ kind: "scene" }); }}
            info={info.data} sfx={sounds.data?.sfx ?? []} />
        )}
        {orphan.length > 0 && <div className="notice warn small" style={{ marginTop: 10 }}>{orphan.length} event(s) target missing elements and are ignored: {orphan.map((e) => e.target).join(", ")}</div>}
        <hr className="sep" />
        <p className="small muted">Shot {idx + 1} of {sceneIds.length} · starts at {fmtTime(info.data.start)} in the episode{info.data.retimed ? " · timing fitted to the narration" : ""}. Space plays, ←/→ steps a frame, Ctrl+Z undoes.</p>
      </div>

      {/* ---------- timeline ---------- */}
      <div className="timeline">
        <div className="row" style={{ padding: "4px 10px", position: "sticky", left: 0, background: "var(--graphite)" }}>
          <span className="small muted">Timeline</span>
          <span style={{ flex: 1 }} />
          <span className="small muted">Zoom</span>
          <input type="range" min={40} max={400} value={pps} onChange={(e) => setPps(Number(e.target.value))} aria-label="Timeline zoom" style={{ width: 120 }} />
        </div>
        <div className="tl" style={{ width: width + 130 }}>
          <div className="lbl" style={{ height: 22 }} />
          <div className="ruler" onPointerDown={seekFromRuler} style={{ width }}>
            {Array.from({ length: Math.ceil(dur) + 1 }, (_, i) => <span key={i} className="tick" style={{ left: i * pps }}>{i}s</span>)}
            <div className="playhead" style={{ left: t * pps }} />
          </div>
          {lanes.map((ln, li) => (
            <FragmentLane key={li} lane={ln} pps={pps} t={t} width={width} selKey={clip ? `${clip.kind}${clip.idx}` : ""}
              onClip={(c, e, mode) => dragClip(e, c, mode)} onSeek={(x) => setT(Math.min(dur - 0.001, Math.max(0, x)))} />
          ))}
        </div>
      </div>

      {kf && (
        <Modal title={`Keyframe for ${kf.ref} at ${t.toFixed(2)} s`} onClose={() => setKf(null)} actions={<>
          <button onClick={() => setKf(null)}>Cancel</button>
          <button className="primary" onClick={() => {
            const params: Any = { x: kf.x, y: kf.y, scale: kf.scale, opacity: kf.opacity };
            if (kf.kind === "prop") params.rotation = kf.rotation;
            commit((n) => n.animation_events.push({ id: nextEvId(), action: "transform", target: kf.ref, start: Math.round(t * 100) / 100, duration: kf.duration, params, ease: kf.ease }));
            setKf(null);
          }}>Add keyframe</button></>}>
          <p className="small muted">The element eases from wherever it is at the playhead to these values over the duration. Values are fractions of the frame (x, y) or multipliers.</p>
          <div className="grid cols-3">
            {(["x", "y", "scale", ...(kf.kind === "prop" ? ["rotation"] : []), "opacity", "duration"] as string[]).map((k) => (
              <Field key={k} label={k}><input type="number" step={k === "rotation" ? 1 : 0.01} value={kf[k]} onChange={(e) => setKf({ ...kf, [k]: Number(e.target.value) })} /></Field>
            ))}
            <Field label="Ease"><select value={kf.ease} onChange={(e) => setKf({ ...kf, ease: e.target.value })}>{EASES.map((x) => <option key={x}>{x}</option>)}</select></Field>
          </div>
        </Modal>
      )}
      {previewVideo && (
        <Modal title="Scene preview" onClose={() => setPreviewVideo(null)}>
          <video className={`player ${short ? "phone" : ""}`} src={fileUrl(previewVideo)} controls autoPlay />
        </Modal>
      )}
    </div>
  );
}

function FragmentLane({ lane, pps, t, width, selKey, onClip, onSeek }: { lane: Any; pps: number; t: number; width: number; selKey: string;
  onClip: (c: Clip, e: RPointerEvent, mode: "move" | "resize") => void; onSeek: (x: number) => void }) {
  return (
    <>
      <div className="lbl" title={lane.label}>{lane.label}</div>
      <div className="lane" style={{ width }} onPointerDown={(e) => { if (e.target === e.currentTarget) onSeek((e.clientX - e.currentTarget.getBoundingClientRect().left) / pps); }}>
        {lane.clips.map((c: Any) => (
          <div key={c.key} className={`clip ${c.cls} ${c.clip && selKey === `${c.clip.kind}${c.clip.idx}` ? "sel" : ""}`} title={`${c.label} · ${c.start.toFixed(2)}s`}
            style={{ left: c.start * pps, width: Math.max(8, c.dur * pps), cursor: c.locked ? "default" : "grab", opacity: c.locked && c.cls === "cap" ? 0.75 : 1 }}
            onPointerDown={c.locked || !c.clip ? undefined : (e) => onClip(c.clip, e, "move")}>
            {c.label}
            {!c.locked && c.clip && c.cls !== "key" && (
              <span onPointerDown={(e) => onClip(c.clip, e, "resize")} style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: 6, cursor: "ew-resize" }} />
            )}
          </div>
        ))}
        <div className="playhead" style={{ left: t * pps }} />
      </div>
    </>
  );
}

function Num({ label, value, onChange, step = 0.01, min, max }: { label: string; value: number | null | undefined; onChange: (v: number | null) => void; step?: number; min?: number; max?: number }) {
  return (
    <Field label={label}>
      <input type="number" step={step} min={min} max={max} value={value ?? ""} placeholder="auto"
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />
    </Field>
  );
}

function LayerInspector({ sel, d, voc, t, commit, addEvent, openKeyframe, onDelete, info, sfx }: {
  sel: Sel; d: Any; voc: Any; t: number; commit: (fn: (n: Any) => void) => void; addEvent: (a: string, target: string) => void;
  openKeyframe: () => void; onDelete: (kind: string, ref: string) => void; info: Any; sfx: Any[] }) {
  const [action, setAction] = useState("");
  const [cue, setCue] = useState("");
  const listKey = sel.kind === "character" ? "characters" : sel.kind === "prop" ? "props" : sel.kind === "text" ? "texts" : sel.kind === "light" ? "lights" : null;
  const idx = listKey ? d[listKey].findIndex((x: Any) => x.ref === sel.ref) : -1;
  const el = listKey && idx >= 0 ? d[listKey][idx] : null;
  const set = (k: string, v: unknown) => commit((n) => { if (listKey) n[listKey][idx][k] = v; });
  const charActions = useMemo(() => (voc?.actions ?? []).filter((a: string) => !a.startsWith("prop_") && !a.startsWith("light_") && !a.startsWith("camera_") && !TEXT_ACTIONS.includes(a)), [voc]);

  if (sel.kind === "scene") return (
    <div className="stack">
      <h3>Scene timing</h3>
      <Num label="Duration (s)" value={d.duration} step={0.1} min={0.5} onChange={(v) => v && commit((n) => { n.duration = v; })} />
      <label className="check"><input type="checkbox" checked={!!d.duration_locked} onChange={(e) => commit((n) => { n.duration_locked = e.target.checked; })} />Keep this duration when narration changes</label>
      <Field label="Summary"><textarea rows={2} value={d.summary} onChange={(e) => commit((n) => { n.summary = e.target.value; })} /></Field>
      <h3>Sound effects</h3>
      <div className="row"><select value={cue} onChange={(e) => setCue(e.target.value)} style={{ flex: 1 }} aria-label="Sound effect"><option value="">Choose a sound…</option>
        {sfx.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select>
        <button className="small" disabled={!cue} onClick={() => commit((n) => { n.audio_cues.push({ sfx: cue, at: Math.round(t * 100) / 100, volume_db: -10 }); })}>Add at playhead</button></div>
      <p className="small muted">Automatic effects follow the actions ({info.auto_sfx.length} in this scene). Turn them off per project in Audio Studio.</p>
      <h3>Scene-wide event</h3>
      <div className="row"><select value={action} onChange={(e) => setAction(e.target.value)} style={{ flex: 1 }} aria-label="Scene action"><option value="">Choose…</option>
        {["ambient_change", "fx", ...CAMERA_ACTIONS].map((a) => <option key={a}>{a}</option>)}</select>
        <button className="small" disabled={!action} onClick={() => addEvent(action, "")}>Add at playhead</button></div>
    </div>
  );
  if (sel.kind === "background") return (
    <div className="stack">
      <h3>Background</h3>
      <Field label="Template"><select value={d.background.template} onChange={(e) => commit((n) => { n.background.template = e.target.value; })}>{(voc?.backgrounds ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
      <Field label="Time of day"><select value={d.background.time_of_day} onChange={(e) => commit((n) => { n.background.time_of_day = e.target.value; })}>{["day", "dusk", "night"].map((b) => <option key={b}>{b}</option>)}</select></Field>
      <Num label="Variant" value={d.background.variant} step={1} min={0} onChange={(v) => commit((n) => { n.background.variant = v ?? 0; })} />
      <Field label="Mood"><input value={d.background.mood} onChange={(e) => commit((n) => { n.background.mood = e.target.value; })} /></Field>
      <Num label="Ambient light (B4)" value={d.background.ambient} min={0} max={1} step={0.05} onChange={(v) => commit((n) => { n.background.ambient = v ?? 1; })} />
    </div>
  );
  if (sel.kind === "camera") return (
    <div className="stack">
      <h3>Camera</h3>
      <Field label="Move"><select value={d.camera.move} onChange={(e) => commit((n) => { n.camera.move = e.target.value; })}>{(voc?.camera_moves ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
      <div className="grid cols-2">
        <Num label="Intensity" value={d.camera.intensity} min={0} max={0.5} onChange={(v) => commit((n) => { n.camera.intensity = v ?? 0; })} />
        <Num label="Zoom" value={d.camera.zoom} min={0.5} max={3} onChange={(v) => commit((n) => { n.camera.zoom = v ?? 1; })} />
        <Num label="Focus x" value={d.camera.focus_x} onChange={(v) => commit((n) => { n.camera.focus_x = v ?? 0.5; })} />
        <Num label="Focus y" value={d.camera.focus_y} onChange={(v) => commit((n) => { n.camera.focus_y = v ?? 0.5; })} />
      </div>
      <p className="small muted">Camera movement never counts as picture motion for the still-frame checks.</p>
    </div>
  );
  if (sel.kind === "captions") return (
    <div className="stack">
      <h3>Captions</h3>
      <label className="check"><input type="checkbox" checked={d.caption?.enabled !== false} onChange={(e) => commit((n) => { n.caption = { ...(n.caption || {}), enabled: e.target.checked }; })} />Burn captions in this scene</label>
      <Field label="Position"><select value={d.caption?.position ?? "auto"} onChange={(e) => commit((n) => { n.caption = { ...(n.caption || {}), position: e.target.value }; })}>{["auto", "top", "middle", "bottom"].map((b) => <option key={b}>{b}</option>)}</select></Field>
      <h3>Transition to the next shot</h3>
      <Field label="Type"><select value={d.transition.type} onChange={(e) => commit((n) => { n.transition.type = e.target.value; })}>{["cut", "fade", "dip_black", "dip_white", "wipe"].map((b) => <option key={b}>{b}</option>)}</select></Field>
      <Num label="Duration (s)" value={d.transition.duration} min={0} max={2} onChange={(v) => commit((n) => { n.transition.duration = v ?? 0.3; })} />
    </div>
  );
  if (!el) return <p className="muted">Select a layer.</p>;
  return (
    <div className="stack">
      <div className="row between"><h3>{sel.kind} · {el.ref}</h3>
        <button className="ghost small danger" onClick={() => confirm(`Remove ${el.ref} and its events?`) && onDelete(listKey!, el.ref)}>Remove</button></div>
      {sel.kind === "character" && <>
        <Field label="Character"><select value={el.character_id} onChange={(e) => set("character_id", e.target.value)}>{(voc?.characters ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
        <div className="grid cols-2">
          <Field label="Pose"><select value={el.pose} onChange={(e) => set("pose", e.target.value)}>{(voc?.poses ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
          <Field label="Expression"><select value={el.expression} onChange={(e) => set("expression", e.target.value)}>{(voc?.expressions ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
          <Field label="Facing"><select value={el.facing} onChange={(e) => set("facing", e.target.value)}>{["left", "right", "front"].map((b) => <option key={b}>{b}</option>)}</select></Field>
          <Num label="Layer order" value={el.layer} step={1} onChange={(v) => set("layer", v ?? 0)} />
        </div>
      </>}
      {sel.kind === "prop" && <>
        <Field label="Prop"><select value={el.prop_id} onChange={(e) => set("prop_id", e.target.value)}>{(voc?.props ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
        <div className="grid cols-2">
          <Field label="Layer"><select value={el.layer} onChange={(e) => set("layer", e.target.value)}>{["background", "main", "foreground"].map((b) => <option key={b}>{b}</option>)}</select></Field>
          <Field label="Held by"><select value={el.held_by ?? ""} onChange={(e) => set("held_by", e.target.value || null)}><option value="">Nobody</option>
            {d.characters.flatMap((c: Any) => [`${c.ref}.f`, `${c.ref}.b`]).map((h: string) => <option key={h} value={h}>{h.replace(".f", " (front hand)").replace(".b", " (back hand)")}</option>)}</select></Field>
        </div>
        <label className="check"><input type="checkbox" checked={!!el.flip} onChange={(e) => set("flip", e.target.checked)} />Mirror</label>
      </>}
      {sel.kind === "text" && <>
        <Field label="Text"><textarea rows={2} value={el.text} maxLength={160} onChange={(e) => set("text", e.target.value)} /></Field>
        <div className="grid cols-2">
          <Field label="Role"><select value={el.role} onChange={(e) => set("role", e.target.value)}>{(voc?.text_roles ?? []).map((b: string) => <option key={b}>{b}</option>)}</select></Field>
          <Field label="Reveal"><select value={el.reveal} onChange={(e) => set("reveal", e.target.value)}>{["write_on", "fade", "pop", "group", "none"].map((b) => <option key={b}>{b}</option>)}</select></Field>
          <Num label="Starts (s)" value={el.start} onChange={(v) => set("start", v ?? 0)} />
          <Num label="Ends (s)" value={el.end} onChange={(v) => set("end", v)} />
        </div>
        <Field label="Emphasised words" hint="Comma separated"><input value={(el.emphasis ?? []).join(", ")} onChange={(e) => set("emphasis", e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} /></Field>
        <label className="check"><input type="checkbox" checked={!!el.underline} onChange={(e) => set("underline", e.target.checked)} />Underline</label>
      </>}
      {sel.kind === "light" && <>
        <div className="grid cols-2">
          <Field label="Kind"><select value={el.kind} onChange={(e) => set("kind", e.target.value)}>{["point", "beam", "window", "ambient"].map((b) => <option key={b}>{b}</option>)}</select></Field>
          <Field label="Colour"><input type="color" value={el.color} onChange={(e) => set("color", e.target.value)} /></Field>
          <Num label="Radius" value={el.radius} onChange={(v) => set("radius", v ?? 0.35)} />
          <Num label="Intensity" value={el.intensity} min={0} max={3} onChange={(v) => set("intensity", v ?? 1)} />
          <Num label="Angle" value={el.angle} step={1} onChange={(v) => set("angle", v ?? 90)} />
          <Num label="Spread" value={el.spread} step={1} onChange={(v) => set("spread", v ?? 28)} />
        </div>
        <label className="check"><input type="checkbox" checked={el.on !== false} onChange={(e) => set("on", e.target.checked)} />On at the start</label>
      </>}
      <h3 style={{ marginTop: 6 }}>Placement</h3>
      <div className="grid cols-2">
        <Num label="Position x" value={el.x} onChange={(v) => set("x", v ?? 0.5)} />
        <Num label="Position y" value={el.y} onChange={(v) => set("y", v)} />
        {"scale" in el && <Num label="Scale" value={el.scale} min={0.06} onChange={(v) => set("scale", v ?? 1)} />}
        {"size" in el && <Num label="Size" value={el.size} min={0.25} onChange={(v) => set("size", v ?? 1)} />}
        {sel.kind === "prop" && <Num label="Rotation°" value={el.rotation} step={1} onChange={(v) => set("rotation", v ?? 0)} />}
      </div>
      {"visible" in el && <label className="check"><input type="checkbox" checked={el.visible !== false} onChange={(e) => set("visible", e.target.checked)} />Visible at the start</label>}
      {sel.kind === "character" && <p className="small muted">Leave y empty to stand on the style's ground line.</p>}
      <h3 style={{ marginTop: 6 }}>Animate</h3>
      {(sel.kind === "character" || sel.kind === "prop") && <button className="small" onClick={openKeyframe}>Add keyframe at {t.toFixed(2)} s</button>}
      <div className="row">
        <select value={action} onChange={(e) => setAction(e.target.value)} style={{ flex: 1 }} aria-label="Action">
          <option value="">Choose an action…</option>
          {(sel.kind === "character" ? charActions : sel.kind === "prop" ? (voc?.actions ?? []).filter((a: string) => a.startsWith("prop_") || a === "draw_on" || a === "shadow_approach")
            : sel.kind === "light" ? (voc?.actions ?? []).filter((a: string) => a.startsWith("light_")) : TEXT_ACTIONS).map((a: string) => <option key={a}>{a}</option>)}
        </select>
        <button className="small" disabled={!action} onClick={() => addEvent(action, el.ref)}>Add at playhead</button>
      </div>
    </div>
  );
}

function EventInspector({ e, dur, targets, actions, onChange, onDelete, onClose }: { e: Any; dur: number; targets: Any[]; actions: string[];
  onChange: (fn: (o: Any) => void) => void; onDelete: () => void; onClose: () => void }) {
  const [params, setParams] = useState(JSON.stringify(e.params ?? {}, null, 1));
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setParams(JSON.stringify(e.params ?? {}, null, 1)), [e.params]);
  return (
    <div className="stack">
      <div className="row between"><h3>{e.action === "transform" ? "Keyframe" : "Action"} {e.id}</h3><button className="ghost small" onClick={onClose}>Done</button></div>
      <Field label="Action"><select value={e.action} onChange={(x) => onChange((o) => { o.action = x.target.value; })}>{[...new Set([e.action, ...actions, "transform"])].map((a) => <option key={a}>{a}</option>)}</select></Field>
      <Field label="Target"><select value={e.target} onChange={(x) => onChange((o) => { o.target = x.target.value; })}><option value="">Scene</option>{targets.map((x) => <option key={x.ref} value={x.ref}>{x.label}</option>)}</select></Field>
      <div className="grid cols-2">
        <Num label="Start (s)" value={e.start} min={0} max={dur} onChange={(v) => onChange((o) => { o.start = Math.max(0, v ?? 0); })} />
        <Num label="Duration (s)" value={e.duration} min={0} onChange={(v) => onChange((o) => { o.duration = Math.max(0, v ?? 0.6); })} />
      </div>
      <Field label="Easing"><select value={e.ease} onChange={(x) => onChange((o) => { o.ease = x.target.value; })}>{EASES.map((a) => <option key={a}>{a}</option>)}</select></Field>
      <Field label="Parameters" hint="e.g. {&quot;x&quot;: 0.7} for walk_to, {&quot;prop&quot;: &quot;ph&quot;} for pick_up, {&quot;at&quot;: &quot;ref&quot;} for look/point">
        <textarea rows={5} className="mono" value={params} onChange={(x) => setParams(x.target.value)} onBlur={() => {
          try { const p = JSON.parse(params || "{}"); if (typeof p !== "object" || Array.isArray(p)) throw new Error("must be an object"); setErr(null); onChange((o) => { o.params = p; }); }
          catch (ex: Any) { setErr(`Invalid JSON: ${ex.message}`); }
        }} />
      </Field>
      {err && <div className="small" style={{ color: "var(--red)" }}>{err}</div>}
      <Field label="Narrative intent"><input value={e.intent ?? ""} onChange={(x) => onChange((o) => { o.intent = x.target.value || null; })} /></Field>
      <button className="danger small" onClick={onDelete}>Delete action</button>
    </div>
  );
}

function CueInspector({ c, sfx, onChange, onDelete, onClose }: { c: Any; sfx: Any[]; onChange: (fn: (o: Any) => void) => void; onDelete: () => void; onClose: () => void }) {
  return (
    <div className="stack">
      <div className="row between"><h3>Sound effect</h3><button className="ghost small" onClick={onClose}>Done</button></div>
      <Field label="Sound"><select value={c.sfx} onChange={(x) => onChange((o) => { o.sfx = x.target.value; })}>{sfx.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select></Field>
      <audio controls src={`/api/library/sounds/sfx/${c.sfx}.wav`} style={{ width: "100%" }} />
      <div className="grid cols-2">
        <Num label="At (s)" value={c.at} min={0} onChange={(v) => onChange((o) => { o.at = Math.max(0, v ?? 0); })} />
        <Num label="Volume (dB)" value={c.volume_db} step={1} min={-60} max={6} onChange={(v) => onChange((o) => { o.volume_db = v ?? -8; })} />
      </div>
      <Field label="Why this sound"><input value={c.reason ?? ""} onChange={(x) => onChange((o) => { o.reason = x.target.value || null; })} /></Field>
      <button className="danger small" onClick={onDelete}>Delete sound</button>
    </div>
  );
}
