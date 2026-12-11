import { useRef, useState } from "react";
import { api, fileUrl, fmtDate, qs, type Any } from "../api";
import { Empty, Field, Modal, StyleBadge, useAction, useApp, useLoad } from "../ui";

export default function Projects() {
  const { setProjectId, go, projectId } = useApp();
  const [q, setQ] = useState("");
  const [style, setStyle] = useState("");
  const [format, setFormat] = useState("");
  const [archived, setArchived] = useState(false);
  const list = useLoad<Any[]>(`/projects?${qs({ q, style, format, archived })}`);
  const [sel, setSel] = useState<Any | null>(null);
  const [modal, setModal] = useState<"rename" | "delete" | "versions" | null>(null);
  const [text, setText] = useState("");
  const versions = useLoad<Any[]>(modal === "versions" && sel ? `/projects/${sel.id}/versions` : null);
  const { busy, run } = useAction();
  const fileRef = useRef<HTMLInputElement>(null);

  const act = (key: string, fn: () => Promise<unknown>, msg: string) => run(key, async () => { await fn(); list.reload(); }, msg);
  const open = (p: Any, route = "script") => { setProjectId(p.id); go(route); };

  return (
    <>
      <div className="pagehead">
        <div><h1>Projects</h1><p>Every episode, its style and where it stands.</p></div>
        <div className="row">
          <button onClick={() => fileRef.current?.click()} disabled={!!busy}>Import project</button>
          <input ref={fileRef} type="file" accept=".zip" hidden onChange={(e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            const fd = new FormData();
            fd.append("file", f);
            run("import", async () => {
              const r = await api.upload("/projects/import", fd);
              list.reload();
              if (r.warnings?.length) alert("Imported with notes:\n" + r.warnings.join("\n"));
            }, "Project imported");
            e.target.value = "";
          }} />
          <button className="primary" onClick={() => go("create")}>New episode</button>
        </div>
      </div>
      <div className="panel">
        <div className="row" style={{ marginBottom: 10 }}>
          <input placeholder="Search by name" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 240 }} aria-label="Search projects" />
          <select value={style} onChange={(e) => setStyle(e.target.value)} aria-label="Style"><option value="">All styles</option><option>B1</option><option>B4</option></select>
          <select value={format} onChange={(e) => setFormat(e.target.value)} aria-label="Format"><option value="">All formats</option><option value="short">Shorts</option><option value="long">Long-form</option></select>
          <label className="check"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />Show archived</label>
        </div>
        {list.data && list.data.length === 0 ? (
          <Empty title={q || style || format ? "No matches" : "No projects yet"} action={<button className="primary" onClick={() => go("create")}>Create an episode</button>}>
            {q || style || format ? "Try a different search or filter." : "Projects hold the script, storyboard, narration and renders of one episode."}
          </Empty>
        ) : (
          <table className="data">
            <thead><tr><th>Style</th><th>Name</th><th>Format</th><th>Stage</th><th>Updated</th><th style={{ textAlign: "right" }}>Actions</th></tr></thead>
            <tbody>
              {(list.data ?? []).map((p) => (
                <tr key={p.id} className="click" onClick={() => open(p)} style={p.id === projectId ? { boxShadow: "inset 2px 0 0 var(--lamp)" } : undefined}>
                  <td><StyleBadge id={p.style_id} /></td>
                  <td>{p.name}{p.archived && <span className="badge" style={{ marginLeft: 6 }}>archived</span>}{p.origin === "sample" && <span className="badge info" style={{ marginLeft: 6 }}>sample</span>}</td>
                  <td className="muted">{p.format === "short" ? "Short" : "Long-form"}</td>
                  <td>{p.stage}</td>
                  <td className="muted num">{fmtDate(p.updated_at)}</td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row" style={{ justifyContent: "flex-end", gap: 4 }}>
                      <button className="ghost small" onClick={() => { setSel(p); setText(p.name); setModal("rename"); }}>Rename</button>
                      <button className="ghost small" onClick={() => act("dup", () => api.post(`/projects/${p.id}/duplicate`), "Duplicated")}>Duplicate</button>
                      <button className="ghost small" onClick={() => { setSel(p); setModal("versions"); }}>Versions</button>
                      <button className="ghost small" onClick={() => run("export", async () => {
                        const r = await api.post(`/projects/${p.id}/export`);
                        window.location.href = fileUrl(r.path, true);
                      }, "Project exported to the exports folder")}>Export</button>
                      <button className="ghost small" onClick={() => act("arch", () => api.patch(`/projects/${p.id}`, { archived: !p.archived }), p.archived ? "Restored from archive" : "Archived")}>
                        {p.archived ? "Unarchive" : "Archive"}</button>
                      <button className="ghost small danger" onClick={() => { setSel(p); setText(""); setModal("delete"); }}>Delete</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {modal === "rename" && sel && (
        <Modal title="Rename project" onClose={() => setModal(null)} actions={<>
          <button onClick={() => setModal(null)}>Cancel</button>
          <button className="primary" disabled={!text.trim()} onClick={() => act("rename", () => api.patch(`/projects/${sel.id}`, { name: text }), "Renamed").then(() => setModal(null))}>Rename</button></>}>
          <Field label="Name"><input autoFocus value={text} onChange={(e) => setText(e.target.value)} /></Field>
        </Modal>
      )}
      {modal === "delete" && sel && (
        <Modal title="Delete project" onClose={() => setModal(null)} actions={<>
          <button onClick={() => setModal(null)}>Cancel</button>
          <button className="primary" style={{ background: "var(--red)", borderColor: "var(--red)" }} disabled={text !== sel.name}
            onClick={() => act("del", () => api.post(`/projects/${sel.id}/delete`, { confirm_name: text }), "Project deleted").then(() => {
              if (sel.id === projectId) setProjectId(null);
              setModal(null);
            })}>Delete permanently</button></>}>
          <p>This removes the script, storyboard, narration, renders and reviews of <b>{sel.name}</b>. Exported folders are kept.</p>
          <Field label={`Type “${sel.name}” to confirm`}><input autoFocus value={text} onChange={(e) => setText(e.target.value)} /></Field>
        </Modal>
      )}
      {modal === "versions" && sel && (
        <Modal title={`Versions of ${sel.name}`} onClose={() => setModal(null)}>
          <p className="small muted">A version stores the script, storyboard and narration list. Restoring saves the current state first, so nothing is lost.</p>
          <div className="row" style={{ margin: "8px 0" }}>
            <input placeholder="Label, e.g. Before rewrite" value={text} onChange={(e) => setText(e.target.value)} style={{ flex: 1 }} />
            <button onClick={() => run("snap", async () => { await api.post(`/projects/${sel.id}/versions`, { label: text || "Manual snapshot" }); versions.reload(); setText(""); }, "Version saved")}>Save version</button>
          </div>
          {(versions.data ?? []).length === 0 ? <p className="muted">No saved versions yet.</p> : (
            <div className="list">{versions.data!.map((v) => (
              <div className="item row between" key={v.id}>
                <span><b>v{v.version_no}</b> {v.label} <span className="muted small">{fmtDate(v.created_at)}</span></span>
                <button className="small" onClick={() => run("restore", async () => { await api.post(`/projects/${sel.id}/versions/${v.id}/restore`); versions.reload(); list.reload(); }, `Restored v${v.version_no} as a new revision`)}>Restore</button>
              </div>))}</div>
          )}
        </Modal>
      )}
    </>
  );
}
