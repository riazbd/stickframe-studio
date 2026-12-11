import { useEffect, useMemo, useState } from "react";
import { api, fileUrl, fmtDate, fmtTime, type Any } from "../api";
import { Empty, Field, NeedProject, useAction, useApp, useLoad } from "../ui";
import { QcList } from "./RenderQueue";

export default function Publishing() {
  const { project, projectId } = useApp();
  const [tab, setTab] = useState<"review" | "package">("review");
  if (!projectId || !project) return <NeedProject what="The Publishing Studio" />;
  return (
    <>
      <div className="pagehead">
        <div><h1>Publishing Studio</h1><p>A person watches and approves the final video; only then can it be packaged. StickFrame never uploads anything.</p></div>
        <div className="seg" role="tablist">
          <button role="tab" aria-selected={tab === "review"} className={tab === "review" ? "on" : ""} onClick={() => setTab("review")}>Visual review</button>
          <button role="tab" aria-selected={tab === "package"} className={tab === "package" ? "on" : ""} onClick={() => setTab("package")}>Package</button>
        </div>
      </div>
      {tab === "review" ? <Review /> : <Package />}
    </>
  );
}

function Review() {
  const { project, projectId, reloadProject } = useApp();
  const outputs = useLoad<Any[]>(`/projects/${projectId}/outputs`);
  const rv = useLoad<Any>(`/projects/${projectId}/review`);
  const settings = useLoad<Any>("/settings");
  const videos = useMemo(() => (outputs.data ?? []).filter((o) => ["final", "preview", "opening"].includes(o.kind)), [outputs.data]);
  const [outId, setOutId] = useState<string>("");
  const [crit, setCrit] = useState<Record<string, string>>({});
  const [viewing, setViewing] = useState({ watched_full: false, normal_speed: false, phone_size: false });
  const [phone, setPhone] = useState(project.format === "short");
  const [reviewer, setReviewer] = useState("");
  const [notes, setNotes] = useState("");
  const { busy, run } = useAction();
  useEffect(() => { if (!outId && videos.length) setOutId((videos.find((v) => v.kind === "final") ?? videos[0]).id); }, [videos, outId]);
  useEffect(() => { if (settings.data?.settings?.reviewer_name && !reviewer) setReviewer(settings.data.settings.reviewer_name); }, [settings.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const out = videos.find((v) => v.id === outId);
  const criteria: Any[] = rv.data?.criteria ?? [];
  const allMarked = criteria.every((c) => crit[c.id]);
  const anyFail = criteria.some((c) => crit[c.id] === "fail");

  const submit = (result: string) => run("rev", async () => {
    await api.post(`/projects/${projectId}/review`, { output_id: outId, result, reviewer, notes, criteria: crit, viewing });
    if (reviewer && reviewer !== settings.data?.settings?.reviewer_name) api.put("/settings", { reviewer_name: reviewer }).catch(() => undefined);
    rv.reload(); reloadProject();
  }, result === "approved" ? "Approved for publishing" : "Review saved");

  if (!videos.length) return <div className="panel"><Empty title="Nothing to review yet">Render a preview or the final video in the Render Queue first.</Empty></div>;
  return (
    <div className="split">
      <div>
        <div className="panel">
          <div className="row between" style={{ marginBottom: 8 }}>
            <select value={outId} onChange={(e) => { setOutId(e.target.value); setCrit({}); setViewing({ watched_full: false, normal_speed: false, phone_size: false }); }} aria-label="Output to review">
              {videos.map((v) => <option key={v.id} value={v.id}>{v.kind} · {fmtDate(v.created_at)} · {fmtTime(v.meta?.duration)}</option>)}
            </select>
            {project.format === "short" && <label className="check"><input type="checkbox" checked={phone} onChange={(e) => setPhone(e.target.checked)} />Phone-size player</label>}
          </div>
          {out && (
            <video key={out.id} className={`player ${phone ? "phone" : ""}`} src={fileUrl(out.path)} controls
              onRateChange={(e) => { if (e.currentTarget.playbackRate !== 1) setViewing((v) => ({ ...v, normal_speed: false })); }}>
              {out.meta?.vtt && <track kind="captions" src={fileUrl(out.meta.vtt)} srcLang="en" label="Captions" />}
            </video>
          )}
          {out?.meta?.flags?.not_for_publishing && <div className="notice warn" style={{ marginTop: 10 }}>This render uses test tones or is missing narration. It can be reviewed for picture, but it cannot be approved for publishing.</div>}
          {out?.qc && <><h3 style={{ marginTop: 12 }}>Technical checks (automatic)</h3><QcList checks={out.qc.technical.checks} /></>}
        </div>
      </div>
      <div>
        <div className="panel">
          <h2>{project.style_id} review checklist</h2>
          <p className="small muted">Technical checks cannot judge these. Mark every line after watching.</p>
          <div className="criteria">
            {criteria.map((c) => (
              <div className="criterion" key={c.id}>
                <div><b className="small">{c.label}</b><div className="small muted">{c.check ?? c.look_for}</div></div>
                <div className="seg">
                  {(["pass", "fail", "na"] as const).map((k) => (
                    <button key={k} className={`${k} ${crit[c.id] === k ? "on" : ""}`} onClick={() => setCrit({ ...crit, [c.id]: k })}>{k === "na" ? "n/a" : k}</button>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <hr className="sep" />
          <div className="stack" style={{ gap: 6 }}>
            <label className="check"><input type="checkbox" checked={viewing.watched_full} onChange={(e) => setViewing({ ...viewing, watched_full: e.target.checked })} />I watched the whole video</label>
            <label className="check"><input type="checkbox" checked={viewing.normal_speed} onChange={(e) => setViewing({ ...viewing, normal_speed: e.target.checked })} />At normal speed with sound</label>
            {project.format === "short" && <label className="check"><input type="checkbox" checked={viewing.phone_size} onChange={(e) => setViewing({ ...viewing, phone_size: e.target.checked })} />At phone size (portrait)</label>}
          </div>
          <div className="stack" style={{ marginTop: 10 }}>
            <Field label="Reviewer"><input value={reviewer} onChange={(e) => setReviewer(e.target.value)} /></Field>
            <Field label="Notes"><textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What should change, with timestamps" /></Field>
            <div className="row">
              <button className="primary" disabled={!!busy || !reviewer.trim() || !allMarked || anyFail || out?.kind !== "final"}
                title={out?.kind !== "final" ? "Only final renders can be approved" : !allMarked ? "Mark every criterion" : anyFail ? "A criterion failed" : ""}
                onClick={() => submit("approved")}>Approve for publishing</button>
              <button disabled={!!busy || !reviewer.trim()} onClick={() => submit("changes_requested")}>Request changes</button>
              <button className="danger" disabled={!!busy || !reviewer.trim()} onClick={() => submit("rejected")}>Reject</button>
            </div>
          </div>
        </div>
        <div className="panel">
          <h2>Review history</h2>
          {(rv.data?.reviews ?? []).length === 0 ? <p className="muted small">No reviews yet.</p> : (
            <div className="list">{rv.data.reviews.map((r: Any) => (
              <div className="item small" key={r.id}>
                <span className={`badge ${r.result === "approved" ? "ok" : r.result === "rejected" ? "err" : "warn"}`}>{r.result.replace("_", " ")}</span>{" "}
                {r.target} by {r.reviewer} · {fmtDate(r.reviewed_at)}
                {r.failed_criteria?.length > 0 && <div className="muted">Failed: {r.failed_criteria.join(", ")}</div>}
                {r.notes && <div className="dim">{r.notes}</div>}
              </div>))}</div>
          )}
        </div>
      </div>
    </div>
  );
}

function Package() {
  const { projectId, project, reloadProject } = useApp();
  const info = useLoad<Any>(`/projects/${projectId}/publish`);
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [tags, setTags] = useState("");
  const [thumb, setThumb] = useState<string | null>(null);
  const [exported, setExported] = useState<string | null>(null);
  const { busy, run } = useAction();
  const m = info.data?.metadata;
  useEffect(() => {
    if (!m) return;
    setTitle(m.titles[0] ?? ""); setDesc(m.description); setTags([...m.tags].join(", "));
  }, [m]);
  if (info.error) return <div className="notice warn">{info.error}</div>;
  if (!m) return <div className="muted">Loading…</div>;
  const hashtags = (m.hashtags ?? []).join(" ");
  return (
    <div className="split">
      <div>
        {!info.data.ready && <div className="notice warn" style={{ marginBottom: 12 }}>{info.data.blocker}</div>}
        <div className="panel">
          <h2>Title and description</h2>
          <div className="stack">
            <Field label="Title" hint={`${title.length}/100 characters`}>
              <input value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} list="title-options" />
              <datalist id="title-options">{m.titles.map((t: string) => <option key={t} value={t} />)}</datalist>
            </Field>
            <Field label="Description"><textarea rows={12} value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
            <Field label="Tags" hint="Comma separated"><input value={tags} onChange={(e) => setTags(e.target.value)} /></Field>
            <div className="small muted">Hashtags: {hashtags} · Category: {m.category} · Made for kids: no</div>
          </div>
        </div>
        <div className="panel">
          <h2>Disclosure</h2>
          <p className="small">{m.disclosure.note}</p>
          {m.disclosure.synthetic_voice && <p className="small" style={{ color: "var(--lamp)" }}>The narration is AI-generated (Gemini TTS); the description credits it.</p>}
        </div>
      </div>
      <div>
        <div className="panel">
          <h2>Thumbnail</h2>
          {thumb ? <img src={`${fileUrl(thumb)}&v=${Date.now()}`} alt="Thumbnail" style={{ width: "100%", borderRadius: 4, display: "block", marginBottom: 8 }} />
            : <p className="small muted">Generated from the episode's own characters and style.</p>}
          <button disabled={!!busy} onClick={() => run("thumb", async () => { const r = await api.post(`/projects/${projectId}/publish/thumbnail`, { title }); setThumb(r.path); }, "Thumbnail created")}>
            {thumb ? "Regenerate thumbnail" : "Create thumbnail"}</button>
        </div>
        <div className="panel">
          <h2>Export</h2>
          {info.data.approved_final ? (
            <p className="small">Approved final from {fmtDate(info.data.approved_final.created_at)}, reviewed by {info.data.review.reviewer}.</p>
          ) : <p className="small muted">Waiting for an approved final render.</p>}
          <p className="small muted">Writes the video, thumbnail, SRT/VTT captions, metadata, quality report and font licenses to one folder.</p>
          <button className="primary" disabled={!info.data.ready || !!busy} onClick={() => run("exp", async () => {
            const r = await api.post(`/projects/${projectId}/publish/export`, { title, description: desc, tags: tags.split(",").map((x) => x.trim()).filter(Boolean) });
            setExported(r.folder); reloadProject();
          }, "Publishing package exported")}>Export package</button>
          {exported && <div className="notice ok small" style={{ marginTop: 10 }}>Saved to <span className="mono">{exported}</span>. Upload it in YouTube Studio.</div>}
          {project.stage === "publish" && !exported && <p className="small muted" style={{ marginTop: 8 }}>This episode has been packaged before.</p>}
        </div>
      </div>
    </div>
  );
}
