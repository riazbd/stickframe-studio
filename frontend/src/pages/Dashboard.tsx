import { useEffect } from "react";
import { api, fmtBytes, fmtDate, type Any } from "../api";
import { Empty, JobLine, StyleBadge, useAction, useApp, useLoad } from "../ui";

export default function Dashboard() {
  const { go, setProjectId } = useApp();
  const { data, error, reload } = useLoad<Any>("/dashboard");
  const { run } = useAction();
  useEffect(() => {
    const t = setInterval(reload, 5000);
    return () => clearInterval(t);
  }, [reload]);

  if (error) return <div className="notice err">Could not reach the backend: {error}. Start it with start-studio.bat.</div>;
  if (!data) return <div className="muted">Loading…</div>;
  const p = data.projects;
  const open = (id: string, r = "script") => { setProjectId(id); go(r); };
  const paused = data.jobs.recent.filter((j: Any) => j.state === "PAUSED" || j.state === "FAILED");
  const textProviders = data.providers.filter((x: Any) => x.kind === "text");
  const gem = data.providers.find((x: Any) => x.id === "gemini");
  const st = data.storage;

  return (
    <>
      <div className="pagehead">
        <div><h1>Dashboard</h1><p>Everything happening in the studio right now.</p></div>
        <div className="row">
          <button className="primary" onClick={() => go("create?format=short")}>New Short</button>
          <button onClick={() => go("create?format=long")}>New Long-form</button>
          <button onClick={() => go("projects")}>Open Project</button>
          <button disabled={!paused.length} onClick={() => run("resume", async () => {
            for (const j of paused) await api.post(`/jobs/${j.id}/${j.state === "PAUSED" ? "resume" : "retry"}`);
            reload();
          }, "Rendering continues")}>Continue Rendering</button>
        </div>
      </div>

      <div className="grid cols-3" style={{ marginBottom: 14 }}>
        <div className="panel row between">
          <div className="stat"><span className="v">{p.total}</span><span className="l">Projects</span></div>
          <div className="stat"><span className="v">{p.drafts}</span><span className="l">Drafts</span></div>
          <div className="stat"><span className="v">{p.completed}</span><span className="l">Completed</span></div>
          <div className="stat"><span className="v">{data.final_videos}</span><span className="l">Final renders</span></div>
        </div>
        <div className="panel row between">
          <div className="stat"><span className="v">{data.jobs.active}</span><span className="l">Jobs running or queued</span></div>
          <div className="stat"><span className="v" style={{ color: data.jobs.failed ? "var(--red)" : undefined }}>{data.jobs.failed}</span><span className="l">Failed jobs</span></div>
        </div>
        <div className="panel">
          <div className="row between small"><span>Local storage</span><span className="muted">{fmtBytes(st.free)} free</span></div>
          <div className="kv" style={{ marginTop: 6 }}>
            <dt>Projects</dt><dd className="num">{fmtBytes(st.projects)}</dd>
            <dt>Renders</dt><dd className="num">{fmtBytes(st.renders)}</dd>
            <dt>Exports</dt><dd className="num">{fmtBytes(st.exports)}</dd>
            <dt>Cache</dt><dd className="num">{fmtBytes(st.cache)}</dd>
          </div>
        </div>
      </div>

      <div className="split">
        <div>
          <div className="panel">
            <div className="row between"><h2>Recent projects</h2><button className="ghost small" onClick={() => go("projects")}>All projects</button></div>
            {p.recent.length === 0 ? (
              <Empty title="Nothing on the desk yet" action={<button className="primary" onClick={() => go("create")}>Create your first episode</button>}>
                Pick a style, write a topic, and StickFrame drafts the script and storyboard with you.
              </Empty>
            ) : (
              <table className="data"><tbody>
                {p.recent.map((r: Any) => (
                  <tr key={r.id} className="click" onClick={() => open(r.id)}>
                    <td><StyleBadge id={r.style_id} /></td><td>{r.name}</td>
                    <td className="muted">{r.format === "short" ? "Short" : "Long-form"}</td><td className="muted">{r.stage}</td>
                  </tr>
                ))}
              </tbody></table>
            )}
          </div>
          <div className="panel">
            <div className="row between"><h2>Render jobs</h2><button className="ghost small" onClick={() => go("render")}>Render queue</button></div>
            {data.jobs.recent.length === 0 ? <p className="muted">No jobs yet. Previews and finals appear here while they render.</p> :
              <div className="list">{data.jobs.recent.map((j: Any) => (
                <div className="item" key={j.id}><div className="small muted">{j.kind.replace("_", " ")} · {fmtDate(j.created_at)}</div><JobLine job={j} /></div>
              ))}</div>}
          </div>
        </div>
        <div>
          <div className="panel">
            <h2>AI providers</h2>
            <div className="list">
              {textProviders.map((x: Any) => (
                <div className="item row between" key={x.id}>
                  <span className="row"><span className={`dot ${x.health === "ok" ? "ok" : x.health === "error" ? "err" : ""}`} />{x.name}</span>
                  <span className="small muted">{!x.configured ? "no key" : !x.enabled ? "disabled" : `${x.eligible_models} free model${x.eligible_models === 1 ? "" : "s"}`}</span>
                </div>
              ))}
              {gem && (
                <div className="item row between">
                  <span className="row"><span className={`dot ${gem.health === "ok" ? "ok" : gem.health === "error" ? "err" : ""}`} />Gemini TTS</span>
                  <span className="small muted">{!gem.configured ? "no key" : !data.tts.consent ? "consent needed" : data.tts.model}</span>
                </div>
              )}
            </div>
            <button className="ghost small" style={{ marginTop: 8 }} onClick={() => go("settings")}>Provider settings</button>
          </div>
          <div className="panel">
            <h2>Latest exports</h2>
            {data.exports.length === 0 ? <p className="muted small">Approved finals exported from the Publishing Studio land in the exports folder.</p> :
              <div className="list">{data.exports.map((e: Any) => <div key={e.name} className="item small">{e.name}</div>)}</div>}
          </div>
          <div className="panel">
            <h2>Activity</h2>
            <div className="list">{data.activity.map((a: Any) => (
              <div className="item small" key={a.id}><span className="muted">{fmtDate(a.created_at)}</span> {a.message}</div>
            ))}</div>
          </div>
        </div>
      </div>
    </>
  );
}
