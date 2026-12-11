import { useRef, useState } from "react";
import { api, fmtTime, type Any } from "../api";
import { Empty, Field, Modal, useAction, useApp, useLoad, useStyles } from "../ui";

const METRICS: [string, string][] = [
  ["views", "Views"], ["watch_time_hours", "Watch time (h)"], ["avg_view_duration_s", "Avg view duration (s)"], ["avg_percentage_viewed", "Avg % viewed"],
  ["impressions", "Impressions"], ["ctr_percent", "CTR %"], ["stayed_to_watch_percent", "Stayed to watch %"], ["subscribers", "Subscribers"],
  ["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"],
];
const GROUPS: [string, string][] = [["style_id", "Style"], ["pillar", "Pillar"], ["format", "Format"]];

export default function Analytics() {
  const { project } = useApp();
  const styleList = useStyles();
  const data = useLoad<Any>("/analytics");
  const projects = useLoad<Any[]>("/projects?archived=true");
  const [edit, setEdit] = useState<Any | null>(null);
  const [group, setGroup] = useState("style_id");
  const fileRef = useRef<HTMLInputElement>(null);
  const { busy, run } = useAction();
  const recs: Any[] = data.data?.records ?? [];
  const sum = data.data?.summary;

  const newRecord = () => setEdit({
    video_title: project?.name ?? "", project_id: project?.id ?? "", format: project?.format ?? "short", style_id: project?.style_id ?? "",
    pillar: project?.settings?.pillar ?? "", topic: project?.settings?.topic ?? "", hook: project?.episode?.idea?.hook ?? "", published_on: "", metrics: {},
  });
  const save = () => run("save", async () => {
    const body = { ...edit, project_id: edit.project_id || null, metrics: Object.fromEntries(Object.entries(edit.metrics).filter(([, v]) => v !== "" && v !== null)) };
    if (edit.id) await api.patch(`/analytics/${edit.id}`, body); else await api.post("/analytics", body);
    setEdit(null); data.reload();
  }, "Saved");

  return (
    <>
      <div className="pagehead">
        <div><h1>Analytics</h1><p>Numbers you bring from YouTube Studio, to compare styles, pillars and hooks over time.</p></div>
        <div className="row">
          <button onClick={() => fileRef.current?.click()} disabled={!!busy}>Import YouTube Studio CSV</button>
          <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={(e) => {
            const f = e.target.files?.[0]; if (!f) return;
            const fd = new FormData(); fd.append("file", f);
            run("csv", async () => { const r = await api.upload("/analytics/import", fd); data.reload(); return r; })
              .then((r) => r && alert(`Imported ${r.imported} row(s), skipped ${r.skipped}.`));
            e.target.value = "";
          }} />
          <button className="primary" onClick={newRecord}>Add numbers</button>
        </div>
      </div>
      {recs.length === 0 ? (
        <div className="panel"><Empty title="No numbers yet" action={<button className="primary" onClick={newRecord}>Add numbers by hand</button>}>
          Export “Content” from YouTube Studio Analytics as CSV and import it, or type in the numbers for one video. Nothing is fetched from YouTube automatically.
        </Empty></div>
      ) : (
        <>
          <div className="panel">
            <div className="row between">
              <h2>Compare by</h2>
              <div className="seg">{GROUPS.map(([k, l]) => <button key={k} className={group === k ? "on" : ""} onClick={() => setGroup(k)}>{l}</button>)}</div>
            </div>
            <table className="data" style={{ marginTop: 8 }}>
              <thead><tr><th>{GROUPS.find((g) => g[0] === group)?.[1]}</th><th>Videos</th><th>Total views</th><th>Avg views</th><th>Avg CTR %</th><th>Avg view duration</th><th>Avg % viewed</th></tr></thead>
              <tbody>{Object.entries(sum?.by?.[group] ?? {}).map(([g, v]: Any) => (
                <tr key={g}><td><b>{g}</b></td><td className="num">{v.videos}</td><td className="num">{v.views.toLocaleString()}</td><td className="num">{v.avg_views.toLocaleString()}</td>
                  <td className="num">{v.avg_ctr ?? "–"}</td><td className="num">{v.avg_view_duration_s != null ? fmtTime(v.avg_view_duration_s) : "–"}</td><td className="num">{v.avg_percentage_viewed ?? "–"}</td></tr>))}</tbody>
            </table>
            <p className="small muted" style={{ marginTop: 8 }}>{sum?.note}</p>
          </div>
          <div className="panel">
            <h2>Videos</h2>
            <table className="data">
              <thead><tr><th>Title</th><th>Style</th><th>Pillar</th><th>Views</th><th>CTR %</th><th>Avg view</th><th>Source</th><th /></tr></thead>
              <tbody>{recs.map((r) => (
                <tr key={r.id} className="click" onClick={() => setEdit(structuredClone(r))}>
                  <td>{r.video_title}{r.hook && <div className="small muted">{r.hook}</div>}</td><td>{r.style_id || "–"}</td><td className="small">{r.pillar || "–"}</td>
                  <td className="num">{r.metrics.views?.toLocaleString() ?? "–"}</td><td className="num">{r.metrics.ctr_percent ?? "–"}</td>
                  <td className="num">{r.metrics.avg_view_duration_s != null ? fmtTime(r.metrics.avg_view_duration_s) : "–"}</td>
                  <td className="small muted">{r.source}</td>
                  <td onClick={(e) => e.stopPropagation()}><button className="ghost small danger" onClick={() => confirm("Delete this record?") && run("del", async () => { await api.del(`/analytics/${r.id}`); data.reload(); })}>Delete</button></td>
                </tr>))}</tbody>
            </table>
          </div>
        </>
      )}
      {edit && (
        <Modal title={edit.id ? "Edit numbers" : "Add numbers"} onClose={() => setEdit(null)} actions={<>
          <button onClick={() => setEdit(null)}>Cancel</button><button className="primary" disabled={!edit.video_title || !!busy} onClick={save}>Save</button></>}>
          <div className="stack">
            <Field label="Video title"><input value={edit.video_title} onChange={(e) => setEdit({ ...edit, video_title: e.target.value })} /></Field>
            <div className="grid cols-2">
              <Field label="Project"><select value={edit.project_id ?? ""} onChange={(e) => {
                const p = projects.data?.find((x) => x.id === e.target.value);
                setEdit({ ...edit, project_id: e.target.value, ...(p ? { style_id: p.style_id, format: p.format, pillar: p.settings?.pillar ?? edit.pillar } : {}) });
              }}><option value="">Not linked</option>{(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
              <Field label="Published on"><input type="date" value={edit.published_on ?? ""} onChange={(e) => setEdit({ ...edit, published_on: e.target.value })} /></Field>
              <Field label="Style"><select value={edit.style_id ?? ""} onChange={(e) => setEdit({ ...edit, style_id: e.target.value })}><option value="">–</option>{styleList.map((st) => <option key={st.id} value={st.id}>{st.id}</option>)}</select></Field>
              <Field label="Pillar"><input value={edit.pillar ?? ""} onChange={(e) => setEdit({ ...edit, pillar: e.target.value })} /></Field>
            </div>
            <Field label="Hook"><input value={edit.hook ?? ""} onChange={(e) => setEdit({ ...edit, hook: e.target.value })} /></Field>
            <div className="grid cols-3">
              {METRICS.map(([k, l]) => <Field key={k} label={l}><input type="number" step="any" value={edit.metrics[k] ?? ""} onChange={(e) => setEdit({ ...edit, metrics: { ...edit.metrics, [k]: e.target.value === "" ? "" : Number(e.target.value) } })} /></Field>)}
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
