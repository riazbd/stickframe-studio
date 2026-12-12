import { useRef, useState } from "react";
import { api, fileUrl, fmtDate, type Any } from "../api";
import { Empty, Field, Modal, useAction, useApp, useLoad, useStyles } from "../ui";

type Tab = "characters" | "props" | "backgrounds" | "sounds" | "imports";

export default function AssetLibrary() {
  const { project } = useApp();
  const styleList = useStyles();
  const [picked, setStyle] = useState<string>(project?.style_id ?? "");
  const style = picked || project?.style_id || styleList[0]?.id || "";
  const [tab, setTab] = useState<Tab>("characters");
  return (
    <>
      <div className="pagehead">
        <div><h1>Asset Library</h1><p>Everything is drawn or synthesised by StickFrame itself, so it is safe to publish. Imported files need a license on record.</p></div>
        <div className="row">
          {tab !== "sounds" && tab !== "imports" && (styleList.length > 6
            ? <select aria-label="Style" value={style} onChange={(e) => setStyle(e.target.value)}>{styleList.map((s) => <option key={s.id} value={s.id}>{s.id} · {s.name}</option>)}</select>
            : <div className="seg">{styleList.map((s) => <button key={s.id} className={style === s.id ? "on" : ""} onClick={() => setStyle(s.id)}>{s.id}</button>)}</div>)}
          <div className="seg" role="tablist">
            {(["characters", "props", "backgrounds", "sounds", "imports"] as Tab[]).map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t === "imports" ? "Imports & licenses" : t[0].toUpperCase() + t.slice(1)}</button>
            ))}
          </div>
        </div>
      </div>
      {tab === "characters" && style && <Characters style={style} />}
      {tab === "props" && style && <Props style={style} />}
      {tab === "backgrounds" && style && <Backgrounds key={style} style={style} />}
      {tab === "sounds" && <Sounds />}
      {tab === "imports" && <Imports />}
    </>
  );
}

function Characters({ style }: { style: string }) {
  const chars = useLoad<Any[]>(`/library/characters?style=${style}`);
  const detail = useLoad<Any>(`/styles/${style}`);
  const [pose, setPose] = useState("stand");
  const [expr, setExpr] = useState("neutral");
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <Field label="Pose"><select value={pose} onChange={(e) => setPose(e.target.value)}>{(detail.data?.poses ?? []).map((p: string) => <option key={p}>{p}</option>)}</select></Field>
        <Field label="Expression"><select value={expr} onChange={(e) => setExpr(e.target.value)}>{(detail.data?.expressions ?? []).map((p: string) => <option key={p}>{p}</option>)}</select></Field>
      </div>
      <div className="scenes" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))" }}>
        {(chars.data ?? []).map((c) => (
          <div className="scenecard" key={c.id}>
            <div className="thumb" style={{ aspectRatio: "9 / 16" }}>
              <img loading="lazy" src={`/api/library/characters/${c.id}/preview?pose=${pose}&expression=${expr}&w=300`} alt={`${c.name}, ${pose}, ${expr}`} />
            </div>
            <div className="body">
              <div className="row between"><b>{c.name}</b><span className="badge">v{c.version}</span></div>
              <div className="dim">{c.bible.role}</div>
              {c.bible.notes && <div className="muted">{c.bible.notes}</div>}
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

function Props({ style }: { style: string }) {
  const voc = useLoad<Any>(`/library/vocabulary/${style}`);
  const all: string[] = voc.data?.props ?? [];
  if (!voc.data) return <div className="muted">Loading…</div>;
  return (
    <div className="scenes" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))" }}>
      {all.map((p) => (
        <div className="scenecard" key={p}>
          <div className="thumb" style={{ aspectRatio: "9 / 16" }}><img loading="lazy" src={`/api/library/${style}/props/${p}/preview?w=200`} alt={p} /></div>
          <div className="body"><b>{p.replace(/_/g, " ")}</b></div>
        </div>
      ))}
    </div>
  );
}

function Backgrounds({ style }: { style: string }) {
  const s = useLoad<Any>(`/styles/${style}`);
  const [pick, setTod] = useState("");
  const tod = pick || s.data?.default_time_of_day || "day";
  return (
    <>
      <div className="seg" style={{ marginBottom: 12 }}>{["day", "dusk", "night"].map((t) => <button key={t} className={tod === t ? "on" : ""} onClick={() => setTod(t)}>{t}</button>)}</div>
      <div className="scenes" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))" }}>
        {(s.data?.backgrounds ?? []).map((b: string) => (
          <div className="scenecard" key={b}>
            <div className="thumb" style={{ aspectRatio: "9 / 16" }}><img loading="lazy" src={`/api/library/${style}/backgrounds/${b}/preview?time_of_day=${tod}&w=220`} alt={`${b} at ${tod}`} /></div>
            <div className="body"><b>{b}</b></div>
          </div>
        ))}
      </div>
    </>
  );
}

function Sounds() {
  const s = useLoad<Any>("/library/sounds");
  if (!s.data) return <div className="muted">Loading…</div>;
  const Item = ({ kind, id, label }: { kind: string; id: string; label: string }) => (
    <div className="item row between"><span>{label}</span><audio controls preload="none" src={`/api/library/sounds/${kind}/${id}.wav`} style={{ height: 30 }} /></div>
  );
  return (
    <div className="grid cols-2">
      <div className="panel"><h2>Effects</h2><div className="list">{s.data.sfx.map((x: Any) => <Item key={x.id} kind="sfx" id={x.id} label={x.label} />)}</div></div>
      <div>
        <div className="panel"><h2>Ambience</h2><div className="list">{s.data.ambience.map((x: string) => <Item key={x} kind="ambience" id={x} label={x.replace("amb_", "").replace(/_/g, " ")} />)}</div></div>
        <div className="panel"><h2>Music beds</h2><div className="list">{s.data.music.map((x: string) => <Item key={x} kind="music" id={x} label={x === "light" ? "Light (calm and bright stories)" : "Tension (tense and night stories)"} />)}</div>
          <p className="small muted" style={{ marginTop: 8 }}>{s.data.note}</p></div>
      </div>
    </div>
  );
}

function Imports() {
  const assets = useLoad<Any[]>("/library/assets");
  const lic = useLoad<Any>("/library/licenses");
  const { project } = useApp();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ kind: "music", license: "", source: "", attribution: "", confirm: false, project: false });
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const { busy, run } = useAction();
  const list = assets.data ?? [];
  return (
    <>
      <div className="panel">
        <div className="row between"><h2>Files and licenses</h2><button className="primary" onClick={() => setOpen(true)}>Import a file</button></div>
        {list.length === 0 ? <Empty title="No files">Bundled fonts and your imports appear here with their license.</Empty> : (
          <table className="data"><thead><tr><th>Name</th><th>Kind</th><th>Origin</th><th>License</th><th>Added</th></tr></thead>
            <tbody>{list.map((a) => (
              <tr key={a.id}><td>{a.name}{a.kind !== "font" && <div><a className="small" href={fileUrl(a.path, true)}>Download</a></div>}</td><td>{a.kind}</td><td className="muted">{a.origin}</td>
                <td>{a.license ? <><span className={`badge ${a.license.verified ? "ok" : "warn"}`}>{a.license.license}</span><div className="small muted">{a.license.source}{a.license.attribution ? ` · ${a.license.attribution}` : ""}</div></> : <span className="badge err">none</span>}</td>
                <td className="small muted">{fmtDate(a.created_at)}</td></tr>))}</tbody></table>
        )}
      </div>
      {open && (
        <Modal title="Import a file" onClose={() => setOpen(false)} actions={<>
          <button onClick={() => setOpen(false)}>Cancel</button>
          <button className="primary" disabled={!file || !f.license || !f.confirm || !!busy} onClick={() => run("imp", async () => {
            const fd = new FormData();
            fd.append("file", file!); fd.append("kind", f.kind); fd.append("license", f.license); fd.append("source", f.source);
            fd.append("attribution", f.attribution); fd.append("confirm_rights", String(f.confirm)); if (f.project && project) fd.append("project_id", project.id);
            await api.upload("/library/assets", fd); setOpen(false); assets.reload();
          }, "File imported with its license")}>Import</button></>}>
          <div className="stack">
            <div className="seg">{["music", "sfx", "image"].map((k) => <button key={k} className={f.kind === k ? "on" : ""} onClick={() => setF({ ...f, kind: k })}>{k}</button>)}</div>
            <input ref={fileRef} type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} accept={f.kind === "image" ? "image/png,image/jpeg,image/webp" : "audio/*"} />
            <Field label="License"><select value={f.license} onChange={(e) => setF({ ...f, license: e.target.value })}><option value="">Choose…</option>
              {(lic.data?.choices ?? []).map((l: string) => <option key={l}>{l}</option>)}</select></Field>
            <Field label="Where it comes from" hint="URL or description, kept with the file."><input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} /></Field>
            <Field label="Attribution line" hint="Required for CC-BY; added to the video description."><input value={f.attribution} onChange={(e) => setF({ ...f, attribution: e.target.value })} /></Field>
            {project && <label className="check"><input type="checkbox" checked={f.project} onChange={(e) => setF({ ...f, project: e.target.checked })} />Only for “{project.name}”</label>}
            <label className="check"><input type="checkbox" checked={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.checked })} />I have the right to use this file in published videos.</label>
          </div>
        </Modal>
      )}
    </>
  );
}
