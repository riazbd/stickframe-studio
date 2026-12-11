import { useCallback, useEffect, useState, type ReactElement } from "react";
import { api, type Any } from "./api";
import { AppCtx, StyleBadge, useToasts } from "./ui";
import Dashboard from "./pages/Dashboard";
import CreateEpisode from "./pages/CreateEpisode";
import Projects from "./pages/Projects";
import ScriptEditor from "./pages/ScriptEditor";
import Storyboard from "./pages/Storyboard";
import AnimationStudio from "./pages/AnimationStudio";
import AssetLibrary from "./pages/AssetLibrary";
import AudioStudio from "./pages/AudioStudio";
import RenderQueue from "./pages/RenderQueue";
import Publishing from "./pages/Publishing";
import Analytics from "./pages/Analytics";
import Settings from "./pages/Settings";

type Page = { id: string; label: string; step?: number; el: () => ReactElement | null; flush?: boolean };
const PAGES: Page[] = [
  { id: "dashboard", label: "Dashboard", el: Dashboard },
  { id: "create", label: "Create Episode", step: 1, el: CreateEpisode },
  { id: "script", label: "Script Editor", step: 2, el: ScriptEditor },
  { id: "storyboard", label: "Storyboard", step: 3, el: Storyboard },
  { id: "studio", label: "Animation Studio", step: 4, el: AnimationStudio, flush: true },
  { id: "audio", label: "Audio Studio", step: 5, el: AudioStudio },
  { id: "render", label: "Render Queue", step: 6, el: RenderQueue },
  { id: "publish", label: "Publishing Studio", step: 7, el: Publishing },
  { id: "projects", label: "Projects", el: Projects },
  { id: "assets", label: "Asset Library", el: AssetLibrary },
  { id: "analytics", label: "Analytics", el: Analytics },
  { id: "settings", label: "Settings", el: Settings },
];
const STAGE_LABEL: Record<string, string> = {
  created: "Created", idea: "Idea", script: "Script", storyboard: "Storyboard", narration: "Narration",
  preview: "Preview", final: "Final", review: "Reviewed", publish: "Packaged",
};

const readRoute = () => (window.location.hash.replace(/^#\/?/, "").split("?")[0] || "dashboard");

export default function App() {
  const [route, setRoute] = useState(readRoute());
  const [projectId, setPid] = useState<string | null>(localStorage.getItem("sf.project"));
  const [project, setProject] = useState<Any | null>(null);
  const [health, setHealth] = useState<Any | null>(null);
  const { toasts, toast } = useToasts();

  useEffect(() => {
    const h = () => {
      setRoute(readRoute());
      const pid = new URLSearchParams(window.location.hash.split("?")[1] || "").get("project");
      if (pid) { localStorage.setItem("sf.project", pid); setPid(pid); }
    };
    h();
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);
  useEffect(() => { api.get("/health").then(setHealth).catch(() => setHealth(null)); }, []);

  const go = useCallback((r: string) => { window.location.hash = `#/${r}`; }, []);
  const setProjectId = useCallback((id: string | null) => {
    if (id) localStorage.setItem("sf.project", id); else localStorage.removeItem("sf.project");
    setPid(id);
  }, []);
  const reloadProject = useCallback(() => {
    if (!projectId) { setProject(null); return; }
    api.get(`/projects/${projectId}`).then(setProject).catch(() => { setProject(null); setProjectId(null); });
  }, [projectId, setProjectId]);
  useEffect(reloadProject, [reloadProject]);

  const page = PAGES.find((p) => p.id === route) ?? PAGES[0];
  const El = page.el;
  return (
    <AppCtx.Provider value={{ route, go, projectId, setProjectId, toast, project, reloadProject }}>
      <div className="shell">
        <aside className="rail">
          <div className="brand">
            <img src="/favicon.svg" width={30} height={30} alt="" />
            <div><b>StickFrame Studio</b><span>Local animation studio</span></div>
          </div>
          <nav aria-label="Main">
            {PAGES.slice(0, 1).map((p) => <NavLink key={p.id} p={p} active={p.id === page.id} go={go} />)}
            <div className="group">Make an episode</div>
            {PAGES.filter((p) => p.step).map((p) => <NavLink key={p.id} p={p} active={p.id === page.id} go={go} />)}
            <div className="group">Studio</div>
            {PAGES.slice(8).map((p) => <NavLink key={p.id} p={p} active={p.id === page.id} go={go} />)}
          </nav>
          <div className="foot">
            {health ? <>Free-only mode {health.free_only_mode ? "on" : "off"} · v{health.version}</> : "Backend not reachable"}
          </div>
        </aside>
        <main className="main">
          <div className="projbar">
            {project ? (
              <>
                <StyleBadge id={project.style_id} />
                <span className="title" title={project.name}>{project.name}</span>
                <span className="muted small">{project.format === "short" ? "Short 9:16" : "Long-form 16:9"}</span>
                <div className="stages" aria-label="Episode progress">
                  {(project.stages as string[]).map((s, i) => (
                    <span key={s} className={`stage ${i < project.stage_index ? "done" : i === project.stage_index ? "cur" : ""}`}>{STAGE_LABEL[s] ?? s}</span>
                  ))}
                </div>
                <span style={{ flex: 1 }} />
                <button className="ghost small" onClick={() => go("projects")}>Switch project</button>
              </>
            ) : (
              <><span className="muted">No episode open.</span><button className="ghost small" onClick={() => go("projects")}>Open project</button>
                <button className="ghost small" onClick={() => go("create")}>New episode</button></>
            )}
          </div>
          <div className={`content ${page.flush ? "flush" : ""}`}>
            <El key={`${page.id}:${projectId}`} />
          </div>
        </main>
      </div>
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.err ? "err" : ""}`}>{t.text}</div>)}
      </div>
    </AppCtx.Provider>
  );
}

function NavLink({ p, active, go }: { p: Page; active: boolean; go: (r: string) => void }) {
  return (
    <button className={`navlink ${active ? "active" : ""}`} onClick={() => go(p.id)} aria-current={active ? "page" : undefined}>
      {p.step ? <span className="step">{p.step}</span> : <span className="step" />}
      {p.label}
    </button>
  );
}
