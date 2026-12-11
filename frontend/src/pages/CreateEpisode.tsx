import { useMemo, useState } from "react";
import { api, type Any } from "../api";
import { Empty, Field, JobLine, Modal, useAction, useApp, useJob, useLoad, useStyles } from "../ui";

const PILLARS = ["What-If Stories", "Psychological Stories", "Survival Scenarios", "Strange World Rules", "Science-Fiction Stories", "Mystery and Suspense"];
const LANGS = [["en", "English"], ["es", "Spanish"], ["fr", "French"], ["de", "German"], ["pt", "Portuguese"], ["hi", "Hindi"], ["id", "Indonesian"], ["ja", "Japanese"]];
const DEFAULTS = { short: [35, 55], long: [240, 420] } as const;

type Form = {
  name: string; topic: string; premise: string; pillar: string; audience: string; language: string; format: "short" | "long";
  min_s: number; max_s: number; style_id: string; style_variant: string; provider: string; voice: string; delivery: string; notes: string;
};

export default function CreateEpisode() {
  const { setProjectId, go, project, reloadProject } = useApp();
  const q = new URLSearchParams(window.location.hash.split("?")[1] || "");
  const initialFormat = q.get("format") === "long" ? "long" : "short";
  const styleList = useStyles();
  const voices = useLoad<Any>("/tts/voices");
  const settings = useLoad<Any>("/settings");
  const [f, setF] = useState<Form>({
    name: "", topic: "", premise: "", pillar: "", audience: "", language: "en", format: initialFormat,
    min_s: DEFAULTS[initialFormat][0], max_s: DEFAULTS[initialFormat][1], style_id: "", style_variant: "", provider: "", voice: "", delivery: "", notes: "",
  });
  const [jobId, setJobId] = useState<string | null>(null);
  const [presetName, setPresetName] = useState("");
  const [showPreset, setShowPreset] = useState(false);
  const [manual, setManual] = useState({ title: "", hook: "", premise: "" });
  const { busy, run } = useAction();
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }));
  const presets: Any[] = settings.data?.settings?.creation_presets ?? [];
  const isNew = !project || project.stage_index > 1;
  const ideas: Any[] = (!isNew && project?.episode?.candidates) || [];
  const chosen = project?.episode?.idea;

  const job = useJob(jobId, (j) => { reloadProject(); if (j.state === "FAILED") setJobId(null); });
  const styleId = f.style_id || styleList[0]?.id || "";
  const styleCard = useMemo(() => styleList.find((s) => s.id === styleId), [styleList, styleId]);

  const create = () => run("create", async () => {
    const settingsBody: Any = { topic: f.topic, premise: f.premise, pillar: f.pillar, audience: f.audience, language: f.language,
      min_s: f.min_s, max_s: f.max_s, provider: f.provider || null, voice: f.voice || null, delivery: f.delivery || null, notes: f.notes,
      style_variant: f.style_variant };
    const p = await api.post("/projects", { name: f.name || f.topic || "Untitled episode", format: f.format, style_id: styleId, settings: settingsBody });
    setProjectId(p.id);
    return p;
  }, "Episode created");

  const generateIdeas = (pid: string) => run("ideas", async () => {
    const j = await api.post(`/projects/${pid}/ideas/generate`, {});
    setJobId(j.id);
  });

  const savePreset = () => run("preset", async () => {
    const { name: _n, topic: _t, premise: _p, ...rest } = f;
    const list = [...presets.filter((p) => p.name !== presetName), { name: presetName, ...rest }];
    await api.put("/settings", { creation_presets: list });
    settings.reload();
    setShowPreset(false);
  }, "Preset saved");

  const choose = (idea: Any) => run("choose", async () => {
    await api.post(`/projects/${project.id}/ideas/choose`, idea);
    reloadProject();
    go("script");
  });

  // ---- step 2: ideas for the open project
  if (!isNew) {
    return (
      <>
        <div className="pagehead">
          <div><h1>Pick the idea</h1><p>Generate five ideas with the free text providers, or write your own.</p></div>
          <div className="row">
            <button onClick={() => { setProjectId(null); }}>Start a different episode</button>
          </div>
        </div>
        <div className="split">
          <div className="panel">
            <div className="row between">
              <h2>Ideas for “{project.name}”</h2>
              <button className="primary" disabled={!!busy || (job && !["COMPLETED", "FAILED", "CANCELLED"].includes(job.state))}
                onClick={() => generateIdeas(project.id)}>{ideas.length ? "Generate new ideas" : "Generate 5 ideas"}</button>
            </div>
            {job && job.state !== "COMPLETED" && <div style={{ margin: "10px 0" }}><JobLine job={job} /></div>}
            {ideas.length === 0 ? (
              <Empty title="No ideas yet">Ideas come from your enabled free text providers. If none is set up, write your own idea on the right.</Empty>
            ) : (
              <div className="list">
                {ideas.map((it, i) => (
                  <div className="item" key={i}>
                    <div className="row between">
                      <h3>{it.title}</h3>
                      <button className={chosen?.title === it.title ? "primary small" : "small"} onClick={() => choose(it)}>
                        {chosen?.title === it.title ? "Chosen · write script" : "Use this idea"}</button>
                    </div>
                    {it.hook && <p className="dim">{it.hook}</p>}
                    {it.premise && <p className="small muted">{it.premise}</p>}
                    {it.score && <ScoreBreakdown score={it.score} />}
                    <div className="small muted">Source: {it.source}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="panel">
            <h2>Write your own idea</h2>
            <div className="stack">
              <Field label="Title"><input value={manual.title} onChange={(e) => setManual({ ...manual, title: e.target.value })} /></Field>
              <Field label="Hook" hint="The first line the viewer hears."><textarea rows={2} value={manual.hook} onChange={(e) => setManual({ ...manual, hook: e.target.value })} /></Field>
              <Field label="Premise"><textarea rows={3} value={manual.premise} onChange={(e) => setManual({ ...manual, premise: e.target.value })} /></Field>
              <button disabled={!manual.title.trim()} onClick={() => run("manual", async () => {
                await api.put(`/projects/${project.id}/ideas`, { ideas: [...ideas.map(({ score: _s, source: _src, ...x }) => x), manual] });
                reloadProject();
              }, "Idea added and scored")}>Add and score idea</button>
            </div>
          </div>
        </div>
      </>
    );
  }

  // ---- step 1: new episode form
  return (
    <>
      <div className="pagehead">
        <div><h1>Create an episode</h1><p>Choose the look, the format and what the story is about.</p></div>
        <div className="row">
          {presets.length > 0 && (
            <select aria-label="Load preset" value="" onChange={(e) => {
              const p = presets.find((x) => x.name === e.target.value);
              if (p) setF((x) => ({ ...x, ...p, name: x.name, topic: x.topic, premise: x.premise }));
            }}>
              <option value="">Load preset…</option>
              {presets.map((p) => <option key={p.name}>{p.name}</option>)}
            </select>
          )}
          <button onClick={() => setShowPreset(true)}>Save as preset</button>
        </div>
      </div>
      <div className="split">
        <div>
          <div className="panel">
            <h2>Visual style</h2>
            {([["code", "Code engine", "Drawn entirely by StickFrame: every frame is exact and repeatable."],
               ["model", "Model engine", "Painted scenery from the scene painter, with StickFrame's own characters on top."]] as [string, string, string][]).map(([eng, label, note]) => {
              const group = styleList.filter((s) => s.engine === eng);
              if (!group.length) return null;
              return (
                <div key={eng} className="stylegroup">
                  <div className="row between"><h3 style={{ margin: 0 }}>{label}</h3><span className="small muted">{note}</span></div>
                  <div className="stylecards">
                    {group.map((s) => {
                      return (
                        <button key={s.id} className={`stylecard ${styleId === s.id ? "sel" : ""}`} onClick={() => setF((x) => ({ ...x, style_id: s.id, style_variant: "" }))}
                          aria-pressed={styleId === s.id} style={{ background: s.look?.paper, color: s.look?.ink, borderColor: s.look?.accent }}>
                          <img className="stylethumb" loading="lazy" src={`/api/styles/${s.id}/thumb?w=120`} alt="" />
                          <span className="styletext">
                            <span className="name">{s.id} · {s.name}</span>
                            <span className="tag">{s.tagline}</span>
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
            {styleCard && (
              <div className="stack" style={{ marginTop: 10, gap: 6 }}>
                <p className="small" style={{ margin: 0 }}>{styleCard.description}</p>
                <p className="small muted" style={{ margin: 0 }}>Works well for: {(styleCard.suitable_for || []).join(", ")}. These are suggestions; any topic can use any style.</p>
                {(styleCard.variants ?? []).length > 0 && (
                  <Field label="Variant"><select value={f.style_variant || styleCard.variants[0].id} onChange={(e) => set("style_variant", e.target.value)}>
                    {styleCard.variants.map((v: Any) => <option key={v.id} value={v.id}>{v.label}</option>)}</select></Field>
                )}
              </div>
            )}
          </div>
          <div className="panel">
            <h2>Story</h2>
            <div className="grid cols-2">
              <Field label="Topic"><input value={f.topic} onChange={(e) => set("topic", e.target.value)} placeholder="Why do phones get warm?" /></Field>
              <Field label="Working title"><input value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="Defaults to the topic" /></Field>
            </div>
            <div style={{ marginTop: 10 }}><Field label="Story premise"><textarea rows={2} value={f.premise} onChange={(e) => set("premise", e.target.value)} /></Field></div>
            <div className="grid cols-3" style={{ marginTop: 10 }}>
              <Field label="Story pillar">
                <select value={f.pillar} onChange={(e) => set("pillar", e.target.value)}>
                  <option value="">Any</option>{PILLARS.map((p) => <option key={p}>{p}</option>)}
                </select>
              </Field>
              <Field label="Target audience"><input value={f.audience} onChange={(e) => set("audience", e.target.value)} placeholder="Curious teens and adults" /></Field>
              <Field label="Language">
                <select value={f.language} onChange={(e) => set("language", e.target.value)}>{LANGS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
              </Field>
            </div>
            <div style={{ marginTop: 10 }}><Field label="Creative instructions" hint="Passed to the script writer with every request.">
              <textarea rows={3} value={f.notes} onChange={(e) => set("notes", e.target.value)} placeholder="Keep it warm and a little funny. End on a practical tip." /></Field></div>
          </div>
        </div>
        <div>
          <div className="panel">
            <h2>Format</h2>
            <div className="seg" role="group" aria-label="Format">
              {(["short", "long"] as const).map((k) => (
                <button key={k} className={f.format === k ? "on" : ""} onClick={() => setF((x) => ({ ...x, format: k, min_s: DEFAULTS[k][0], max_s: DEFAULTS[k][1] }))}>
                  {k === "short" ? "Short · 9:16" : "Long-form · 16:9"}</button>
              ))}
            </div>
            <div className="grid cols-2" style={{ marginTop: 10 }}>
              <Field label="Minimum length (s)"><input type="number" min={10} max={1800} value={f.min_s} onChange={(e) => set("min_s", Number(e.target.value))} /></Field>
              <Field label="Maximum length (s)"><input type="number" min={15} max={3600} value={f.max_s} onChange={(e) => set("max_s", Number(e.target.value))} /></Field>
            </div>
            <p className="small muted" style={{ marginTop: 8 }}>{f.format === "short" ? "1080×1920, 30 fps. Default 35–55 seconds." : "1920×1080, 30 fps. Default 4–7 minutes."}</p>
          </div>
          <div className="panel">
            <h2>Voice and AI</h2>
            <div className="stack">
              <Field label="AI provider" hint="Free models only. Others are used as fallbacks.">
                <select value={f.provider} onChange={(e) => set("provider", e.target.value)}>
                  <option value="">Router order (Settings)</option><option value="nvidia">NVIDIA NIM first</option>
                  <option value="openrouter">OpenRouter first</option><option value="cloudflare">Cloudflare Workers AI first</option>
                </select>
              </Field>
              <Field label="TTS voice (Gemini)">
                <select value={f.voice} onChange={(e) => set("voice", e.target.value)}>
                  <option value="">Choose later in Audio Studio</option>
                  {(voices.data?.voices ?? []).map((v: Any) => <option key={v.name} value={v.name}>{v.name} — {v.style}</option>)}
                </select>
              </Field>
              <Field label="Narration direction" hint={styleCard?.narration_direction ? `Style default: ${styleCard.narration_direction}` : undefined}>
                <textarea rows={2} value={f.delivery} onChange={(e) => set("delivery", e.target.value)} placeholder="Calm, curious, slightly amused" />
              </Field>
            </div>
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            <button className="primary" disabled={!!busy || !(f.topic.trim() || f.name.trim())} onClick={async () => {
              const p = await create();
              if (p) generateIdeas(p.id);
            }}>Create and generate ideas</button>
            <button disabled={!!busy || !(f.topic.trim() || f.name.trim())} onClick={create}>Create without AI</button>
          </div>
        </div>
      </div>
      {showPreset && (
        <Modal title="Save creation preset" onClose={() => setShowPreset(false)} actions={<>
          <button onClick={() => setShowPreset(false)}>Cancel</button>
          <button className="primary" disabled={!presetName.trim()} onClick={savePreset}>Save preset</button></>}>
          <p className="muted small">Saves style, format, length, language, audience, pillar, provider, voice, direction and instructions. Topic and title are not saved.</p>
          <Field label="Preset name"><input autoFocus value={presetName} onChange={(e) => setPresetName(e.target.value)} /></Field>
        </Modal>
      )}
    </>
  );
}

export function ScoreBreakdown({ score }: { score: Any }) {
  const parts: [string, number][] = Object.entries(score.parts ?? score.breakdown ?? {}).map(([k, v]: Any) => [k, typeof v === "object" ? v.score ?? v.value : v]);
  return (
    <div className="row small" style={{ gap: 12, margin: "4px 0" }}>
      <span><b className="num">{Math.round(score.total)}</b><span className="muted"> / 100</span></span>
      {parts.map(([k, v]) => <span key={k} className="muted">{k.replace(/_/g, " ")} <span className="num dim">{typeof v === "number" ? Math.round(v * 10) / 10 : String(v)}</span></span>)}
      {(score.notes ?? []).length > 0 && <span style={{ color: "var(--lamp)" }}>{score.notes.join("; ")}</span>}
      <span className="muted" title={score.disclaimer}>(planning score, not a view prediction)</span>
    </div>
  );
}
