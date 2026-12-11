import { useEffect, useRef, useState } from "react";
import { api, fileUrl, fmtTime, type Any } from "../api";
import { Empty, Field, JobLine, Modal, NeedProject, Waveform, useAction, useApp, useJob, useLoad } from "../ui";

const SOURCE_LABEL: Record<string, string> = { gemini: "Gemini voice", kokoro: "Kokoro voice (local)", imported: "Imported", "synthetic-test": "Test tone (not a voice)", none: "No audio" };

export default function AudioStudio() {
  const { project, projectId, reloadProject, go, toast } = useApp();
  const segs = useLoad<Any[]>(projectId ? `/projects/${projectId}/segments` : null);
  const tracks = useLoad<Any[]>(projectId ? `/projects/${projectId}/tracks` : null);
  const voices = useLoad<Any>("/tts/voices");
  const settings = useLoad<Any>("/settings");
  const sounds = useLoad<Any>("/library/sounds");
  const assets = useLoad<Any[]>("/library/assets");
  const outputs = useLoad<Any[]>(projectId ? `/projects/${projectId}/outputs` : null);
  const tl = useLoad<Any>(projectId ? `/projects/${projectId}/timeline` : null, [segs.data]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [audition, setAudition] = useState<string | null>(null);
  const [auditionText, setAuditionText] = useState("");
  const [addTrack, setAddTrack] = useState(false);
  const { busy, run } = useAction();
  const job = useJob(jobId, (j) => { segs.reload(); reloadProject(); if (j.result?.stopped) toast(`Stopped: ${j.result.stopped}`, true); });
  const audioRef = useRef<HTMLAudioElement>(null);

  if (!projectId || !project) return <NeedProject what="The Audio Studio" />;
  const st = project.settings;
  const consent = !!settings.data?.settings?.gemini_tts_consent;
  const model = st.tts_model || settings.data?.settings?.gemini_tts_model || "gemini-3.8-flash-tts";
  const voice = st.voice || settings.data?.settings?.default_voice || "";
  const setProj = (patch: Any, msg?: string) => run("proj", async () => { await api.patch(`/projects/${projectId}`, { settings: { ...st, ...patch } }); reloadProject(); }, msg);
  const list = segs.data ?? [];
  const lastMix = (outputs.data ?? []).find((o) => o.meta?.mix);

  const playAudition = (name: string) => run(`aud:${name}`, async () => {
    const res = await fetch("/api/tts/audition", { method: "POST", headers: { "Content-Type": "application/json", "X-StickFrame": "1" },
      body: JSON.stringify({ voice: name, text: auditionText || undefined, model, delivery: st.delivery || undefined }) });
    if (!res.ok) { const j = await res.json().catch(() => ({})); throw new Error(j.detail || res.statusText); }
    const url = URL.createObjectURL(await res.blob());
    setAudition(name);
    if (audioRef.current) { audioRef.current.src = url; audioRef.current.play(); }
  });

  return (
    <>
      <div className="pagehead">
        <div><h1>Audio Studio</h1><p>Narration, music and effects stay on separate tracks. Everything is mixed to −14 LUFS at render time.</p></div>
        <div className="row">
          <button className="primary" disabled={!!busy || !consent || !voice || (job && !["COMPLETED", "FAILED", "CANCELLED"].includes(job.state)) || !list.length}
            title={!consent ? "Accept the Gemini notice in Settings first" : !voice ? "Pick a voice first" : ""}
            onClick={() => run("all", async () => { const j = await api.post(`/projects/${projectId}/segments/generate-all`, { voice, model }); setJobId(j.id); })}>Generate all narration</button>
          <button onClick={() => go("render")}>Render preview</button>
        </div>
      </div>
      {job && job.state !== "COMPLETED" && <div className="panel tight" style={{ marginBottom: 12 }}><JobLine job={job} /></div>}
      {!consent && <div className="notice warn" style={{ marginBottom: 12 }}>Gemini TTS is the only voice engine. Before the first request, read and accept the data-use notice in <a href="#/settings">Settings</a>. Until then you can import recorded narration or use the test tone for timing.</div>}

      <div className="split">
        <div>
          <div className="panel">
            <div className="row between"><h2>Narration segments</h2><span className="small muted">{list.filter((s) => s.path && s.status !== "stale").length}/{list.length} with audio · {list.filter((s) => s.approved).length} approved</span></div>
            {list.length === 0 ? <Empty title="No segments yet" action={<button onClick={() => go("script")}>Open the script</button>}>Segments appear when the script is approved.</Empty> : (
              <div className="list">{list.map((s) => <SegmentRow key={s.id} s={s} voice={voice} model={model} consent={consent} onChange={() => { segs.reload(); reloadProject(); }} />)}</div>
            )}
          </div>
          <div className="panel">
            <h2>Segment timeline</h2>
            {tl.data?.timeline ? <SegmentTimeline tl={tl.data.timeline} /> : <p className="muted small">Appears once the storyboard exists.</p>}
            {(tl.data?.timeline?.warnings ?? []).map((w: string) => <div key={w} className="small" style={{ color: "var(--lamp)" }}>{w}</div>)}
          </div>
          <div className="panel">
            <div className="row between"><h2>Music, ambience and effects</h2><button className="small" onClick={() => setAddTrack(true)}>Add track</button></div>
            <div className="grid cols-3" style={{ marginBottom: 10 }}>
              <Field label="Music bed"><select value={st.music_profile === "none" ? "none" : "auto"} onChange={(e) => setProj({ music_profile: e.target.value }, "Music updated")}>
                <option value="auto">Style music (procedural)</option><option value="none">No music</option></select></Field>
              <Field label="Music level (dB vs narration)"><input type="number" step={1} min={-40} max={0} value={st.music_volume_db ?? ""} placeholder="style default"
                onChange={(e) => setProj({ music_volume_db: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
              <div className="stack" style={{ gap: 4, justifyContent: "flex-end" }}>
                <label className="check"><input type="checkbox" checked={st.auto_sfx !== false} onChange={(e) => setProj({ auto_sfx: e.target.checked })} />Automatic effects</label>
                <label className="check"><input type="checkbox" checked={st.auto_ambience !== false} onChange={(e) => setProj({ auto_ambience: e.target.checked })} />Automatic ambience</label>
              </div>
            </div>
            {(tracks.data ?? []).length === 0 ? <p className="small muted">No extra tracks. The style's music bed and automatic sound design are used.</p> : (
              <table className="data"><thead><tr><th>Track</th><th>Start</th><th>Length</th><th>Volume dB</th><th>Fade in/out</th><th>Duck</th><th>Mute</th><th /></tr></thead>
                <tbody>{tracks.data!.map((tr) => <TrackRow key={tr.id} tr={tr} onChange={tracks.reload} />)}</tbody></table>
            )}
          </div>
        </div>
        <div>
          <div className="panel">
            <h2>Voice</h2>
            <div className="grid cols-2" style={{ marginBottom: 8 }}>
              <Field label="Model"><select value={model} onChange={(e) => setProj({ tts_model: e.target.value })}>
                {(voices.data?.models ?? []).map((m: string) => <option key={m}>{m}</option>)}</select></Field>
              <Field label="Project voice"><select value={voice} onChange={(e) => setProj({ voice: e.target.value }, "Voice set for this project")}>
                <option value="">Choose…</option>{(voices.data?.voices ?? []).map((v: Any) => <option key={v.name} value={v.name}>{v.name}</option>)}</select></Field>
            </div>
            <Field label="Narration direction" hint="Sent with every segment as delivery guidance.">
              <textarea rows={2} defaultValue={st.delivery ?? ""} onBlur={(e) => e.target.value !== (st.delivery ?? "") && setProj({ delivery: e.target.value }, "Direction saved")} /></Field>
            <Field label="Audition line"><input value={auditionText} onChange={(e) => setAuditionText(e.target.value)} placeholder={list[0]?.text?.slice(0, 90) || "Here is how this voice sounds."} /></Field>
            <p className="small muted" style={{ margin: "6px 0" }}>Auditions use your Gemini quota and are cached, so replaying is free.</p>
            <div className="voicegrid">
              {(voices.data?.voices ?? []).map((v: Any) => (
                <button key={v.name} className={`voice ${voice === v.name ? "sel" : ""}`} disabled={!consent || !!busy} onClick={() => playAudition(v.name)}
                  title={consent ? "Play a sample" : "Accept the Gemini notice first"}>
                  {busy === `aud:${v.name}` ? "Generating…" : v.name}{audition === v.name ? " ♪" : ""}<small>{v.style}</small>
                </button>
              ))}
            </div>
            <audio ref={audioRef} style={{ display: "none" }} />
          </div>
          <div className="panel">
            <h2>Final mix preview</h2>
            {lastMix ? (
              <>
                <p className="small muted">From the latest {lastMix.kind} render.</p>
                <MixPreview path={lastMix.meta.mix} />
              </>
            ) : <p className="small muted">Render a preview to hear narration, music and effects mixed together.</p>}
          </div>
        </div>
      </div>
      {addTrack && <AddTrack sounds={sounds.data} assets={assets.data ?? []} onClose={() => setAddTrack(false)} onAdded={() => { setAddTrack(false); tracks.reload(); }} />}
    </>
  );
}

function SegmentRow({ s, voice, model, consent, onChange }: { s: Any; voice: string; model: string; consent: boolean; onChange: () => void }) {
  const { projectId } = useApp();
  const { busy, run } = useAction();
  const [wave, setWave] = useState<number[] | null>(null);
  const [delivery, setDelivery] = useState(s.delivery ?? "");
  const fileRef = useRef<HTMLInputElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);
  const [prog, setProg] = useState<number | undefined>(undefined);
  useEffect(() => {
    if (!s.path) { setWave(null); return; }
    api.get(`/waveform?path=${encodeURIComponent(s.path)}&n=300`).then((w) => setWave(w.peaks)).catch(() => setWave(null));
  }, [s.path, s.updated_at]);
  const p = `/projects/${projectId}/segments/${s.id}`;
  const stale = s.status === "stale";
  return (
    <div className="item">
      <div className="row between">
        <span className="row small">
          <b className="num">{s.segment_key.replace("seg_", "#")}</b>
          <span className={`badge ${s.source === "gemini" || s.source === "kokoro" ? "ok" : s.source === "synthetic-test" ? "warn" : s.source === "imported" ? "info" : ""}`}>{SOURCE_LABEL[s.source] ?? s.source}</span>
          {stale && <span className="badge warn">text changed · regenerate</span>}
          {s.approved && <span className="badge ok">approved</span>}
          {s.locked && <span className="badge">locked</span>}
          <span className="muted num">{s.duration ? fmtTime(s.duration) : `≈ ${fmtTime(s.estimated_duration)}`}</span>
          {s.voice && <span className="muted">{s.voice}</span>}
        </span>
        <span className="row" style={{ gap: 2 }}>
          <button className="small" disabled={!consent || !voice || s.locked || !!busy} title={s.locked ? "Unlock first" : ""}
            onClick={() => run("gen", async () => { await api.post(`${p}/generate`, { voice, model }); onChange(); }, "Narration generated")}>{busy === "gen" ? "Generating…" : s.path ? "Regenerate" : "Generate"}</button>
          <button className="ghost small" disabled={s.locked || !!busy} onClick={() => fileRef.current?.click()}>Import</button>
          <input ref={fileRef} type="file" accept="audio/*,.wav,.mp3,.m4a,.ogg,.flac" hidden onChange={(e) => {
            const f = e.target.files?.[0]; if (!f) return;
            const fd = new FormData(); fd.append("file", f);
            run("imp", async () => { await api.upload(`${p}/import`, fd); onChange(); }, "Recording imported");
            e.target.value = "";
          }} />
          <button className="ghost small" disabled={s.locked || !!busy} title="Timing-only test tone, never publishable" onClick={() => run("ph", async () => { await api.post(`${p}/placeholder`); onChange(); }, "Test tone added")}>Test tone</button>
          <button className="ghost small" disabled={!s.path || stale || !!busy} onClick={() => run("ap", async () => { await api.patch(p, { approved: !s.approved }); onChange(); })}>{s.approved ? "Unapprove" : "Approve"}</button>
          <button className="ghost small" onClick={() => run("lk", async () => { await api.patch(p, { locked: !s.locked }); onChange(); }, s.locked ? "Unlocked" : "Voice take locked")}>{s.locked ? "Unlock" : "Lock"}</button>
        </span>
      </div>
      <p style={{ margin: "4px 0" }}>{s.text}</p>
      {s.error && <div className="small" style={{ color: "var(--red)" }}>{s.error}</div>}
      {(s.validation?.issues ?? []).length > 0 && <div className="small" style={{ color: "var(--lamp)" }}>{s.validation.issues.map((i: Any) => i.message ?? String(i)).join("; ")}</div>}
      {s.validation?.text_mismatch && <div className="small" style={{ color: "var(--lamp)" }}>The script text changed, but this take is locked and keeps the old words.</div>}
      {wave && (
        <div onClick={() => { const a = audioRef.current; if (a) { a.paused ? a.play() : a.pause(); } }} style={{ cursor: "pointer" }} title="Click to play or pause">
          <Waveform peaks={wave} height={40} progress={prog} />
          <audio ref={audioRef} src={`/api${p}/audio?v=${encodeURIComponent(s.updated_at)}`} preload="none"
            onTimeUpdate={(e) => setProg(e.currentTarget.currentTime / (e.currentTarget.duration || 1))} onEnded={() => setProg(undefined)} />
        </div>
      )}
      <div className="row small" style={{ marginTop: 6 }}>
        <input style={{ flex: 1 }} placeholder="Delivery for this line (e.g. whisper, faster)" value={delivery} onChange={(e) => setDelivery(e.target.value)}
          onBlur={() => delivery !== (s.delivery ?? "") && run("dl", async () => { await api.patch(p, { delivery: delivery || null }); onChange(); })} aria-label="Delivery" />
        <label className="row">Lead <input type="number" step={0.05} min={0} max={3} style={{ width: 64 }} defaultValue={s.lead_pad}
          onBlur={(e) => Number(e.target.value) !== s.lead_pad && run("lp", async () => { await api.patch(p, { lead_pad: Number(e.target.value) }); onChange(); })} /></label>
        <label className="row">Gap <input type="number" step={0.05} min={0} max={3} style={{ width: 64 }} defaultValue={s.gap_after}
          onBlur={(e) => Number(e.target.value) !== s.gap_after && run("ga", async () => { await api.patch(p, { gap_after: Number(e.target.value) }); onChange(); })} /></label>
        <label className="row">dB <input type="number" step={0.5} min={-12} max={12} style={{ width: 64 }} defaultValue={s.volume_db}
          onBlur={(e) => Number(e.target.value) !== s.volume_db && run("vd", async () => { await api.patch(p, { volume_db: Number(e.target.value) }); onChange(); })} /></label>
      </div>
    </div>
  );
}

function SegmentTimeline({ tl }: { tl: Any }) {
  const D = Math.max(1, tl.duration);
  return (
    <div style={{ position: "relative", height: 64, background: "var(--graphite)", borderRadius: 4, overflow: "hidden" }}>
      {tl.scenes.map((s: Any, i: number) => (
        <div key={s.scene_id} title={`${s.scene_id} · ${fmtTime(s.duration)}`} style={{ position: "absolute", left: `${(s.start / D) * 100}%`, width: `${(s.duration / D) * 100}%`, top: 0, height: 22,
          borderRight: "1px solid var(--rule)", fontSize: 11, color: "var(--muted)", padding: "3px 5px", overflow: "hidden", whiteSpace: "nowrap" }}>Shot {i + 1}</div>
      ))}
      {tl.placements.map((p: Any) => (
        <div key={p.segment_id} title={`${p.segment_id} · ${fmtTime(p.duration)}${p.measured ? "" : " (estimated)"}`}
          style={{ position: "absolute", left: `${(p.start / D) * 100}%`, width: `${(p.duration / D) * 100}%`, top: 28, height: 26, borderRadius: 3,
            background: p.measured ? "var(--pencil)" : "transparent", border: p.measured ? 0 : "1px dashed var(--pencil)", fontSize: 11, color: "#1c1e21", padding: "4px 5px", overflow: "hidden", whiteSpace: "nowrap" }}>
          {p.segment_id.replace("seg_", "#")}</div>
      ))}
      <div className="small muted" style={{ position: "absolute", right: 6, bottom: 2 }}>{fmtTime(tl.duration)}</div>
    </div>
  );
}

function TrackRow({ tr, onChange }: { tr: Any; onChange: () => void }) {
  const { projectId } = useApp();
  const { run } = useAction();
  const patch = (k: string, v: unknown) => run("tr", async () => { await api.patch(`/projects/${projectId}/tracks/${tr.id}`, { [k]: v }); onChange(); });
  const num = (k: string, step = 0.1) => <input type="number" step={step} style={{ width: 70 }} defaultValue={tr[k] ?? ""} onBlur={(e) => patch(k, e.target.value === "" ? null : Number(e.target.value))} />;
  const src = tr.source?.type === "procedural" ? `/api/library/sounds/${tr.kind === "music" ? "music" : tr.kind}/${tr.source.id}.wav` : tr.source?.path ? fileUrl(tr.source.path) : null;
  return (
    <tr>
      <td><b>{tr.name}</b> <span className="muted small">{tr.kind}</span>{src && <audio controls preload="none" src={src} style={{ height: 26, display: "block", marginTop: 4, width: 180 }} />}</td>
      <td>{num("start")}</td><td>{num("duration")}</td><td>{num("volume_db", 1)}</td>
      <td className="row" style={{ gap: 4 }}>{num("fade_in")}{num("fade_out")}</td>
      <td><input type="checkbox" checked={tr.duck} onChange={(e) => patch("duck", e.target.checked)} aria-label="Duck under narration" /></td>
      <td><input type="checkbox" checked={tr.muted} onChange={(e) => patch("muted", e.target.checked)} aria-label="Mute" /></td>
      <td><button className="ghost small danger" onClick={() => run("del", async () => { await api.del(`/projects/${projectId}/tracks/${tr.id}`); onChange(); })}>Remove</button></td>
    </tr>
  );
}

function AddTrack({ sounds, assets, onClose, onAdded }: { sounds: Any; assets: Any[]; onClose: () => void; onAdded: () => void }) {
  const { projectId } = useApp();
  const { busy, run } = useAction();
  const [kind, setKind] = useState("ambience");
  const [src, setSrc] = useState("");
  const [start, setStart] = useState(0);
  const [vol, setVol] = useState(kind === "music" ? -14 : -6);
  const proc: string[] = kind === "music" ? (sounds?.music ?? []) : kind === "sfx" ? (sounds?.sfx ?? []).map((s: Any) => s.id) : (sounds?.ambience ?? []);
  const files = assets.filter((a) => (kind === "music" ? a.kind === "music" : kind === "sfx" ? a.kind === "sfx" : false) && a.license?.verified);
  return (
    <Modal title="Add audio track" onClose={onClose} actions={<>
      <button onClick={onClose}>Cancel</button>
      <button className="primary" disabled={!src || !!busy} onClick={() => run("add", async () => {
        const source = src.startsWith("file:") ? { type: "file", asset_id: src.slice(5) } : { type: "procedural", id: src };
        await api.post(`/projects/${projectId}/tracks`, { kind, source, start, volume_db: vol });
        onAdded();
      }, "Track added")}>Add track</button></>}>
      <div className="stack">
        <div className="seg">{["ambience", "music", "sfx"].map((k) => <button key={k} className={kind === k ? "on" : ""} onClick={() => { setKind(k); setSrc(""); }}>{k}</button>)}</div>
        <Field label="Sound" hint="Procedural sounds are generated by StickFrame. Imported files need a confirmed license (Asset Library).">
          <select value={src} onChange={(e) => setSrc(e.target.value)}>
            <option value="">Choose…</option>
            <optgroup label="Procedural">{proc.map((p) => <option key={p} value={p}>{p}</option>)}</optgroup>
            {files.length > 0 && <optgroup label="Licensed imports">{files.map((a) => <option key={a.id} value={`file:${a.id}`}>{a.name}</option>)}</optgroup>}
          </select>
        </Field>
        <div className="grid cols-2">
          <Field label="Start (s)"><input type="number" step={0.1} min={0} value={start} onChange={(e) => setStart(Number(e.target.value))} /></Field>
          <Field label="Volume (dB vs narration)"><input type="number" step={1} value={vol} onChange={(e) => setVol(Number(e.target.value))} /></Field>
        </div>
      </div>
    </Modal>
  );
}

function MixPreview({ path }: { path: string }) {
  const [w, setW] = useState<number[] | null>(null);
  const [prog, setProg] = useState<number | undefined>();
  useEffect(() => { api.get(`/waveform?path=${encodeURIComponent(path)}&n=500`).then((x) => setW(x.peaks)).catch(() => setW(null)); }, [path]);
  return (
    <div className="stack" style={{ gap: 6 }}>
      {w && <Waveform peaks={w} height={60} color="#83c08e" progress={prog} />}
      <audio controls src={fileUrl(path)} style={{ width: "100%" }} onTimeUpdate={(e) => setProg(e.currentTarget.currentTime / (e.currentTarget.duration || 1))} />
    </div>
  );
}
