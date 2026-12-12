import { useState } from "react";
import { api, fmtDate, type Any } from "../api";
import { Field, Modal, Progress, useAction, useLoad } from "../ui";

type Tab = "providers" | "painter" | "keys" | "voice" | "render" | "system";

export default function Settings() {
  const [tab, setTab] = useState<Tab>(() => {
    const t = new URLSearchParams(window.location.hash.split("?")[1] || "").get("tab");
    return (["providers", "painter", "keys", "voice", "render", "system"].includes(t ?? "") ? t : "providers") as Tab;
  });
  return (
    <>
      <div className="pagehead">
        <div><h1>Settings</h1><p>Free-only mode is always on: models that are paid, unverified or unknown are never called.</p></div>
        <div className="seg" role="tablist">
          {([["providers", "AI providers"], ["painter", "Scene painter"], ["keys", "API keys"], ["voice", "Gemini voice"], ["render", "Rendering"], ["system", "System check"]] as [Tab, string][]).map(([k, l]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
      </div>
      {tab === "providers" && <Providers />}
      {tab === "painter" && <Painter />}
      {tab === "keys" && <Keys />}
      {tab === "voice" && <Voice />}
      {tab === "render" && <Render />}
      {tab === "system" && <SystemCheck />}
    </>
  );
}

const LIMIT_LABELS: Record<string, string> = { requests_per_day: "Requests / day", requests_per_minute: "Requests / minute", concurrency: "Parallel requests", neurons_per_day: "Neurons / day" };
const STATUS_BADGE: Record<string, string> = { VERIFIED_FREE: "ok", FREE_WITH_LIMITS: "ok", PAID: "err", UNKNOWN: "warn", DISABLED: "" };

function Providers() {
  const provs = useLoad<Any[]>("/providers");
  const settings = useLoad<Any>("/settings");
  const [verify, setVerify] = useState<Any | null>(null);
  const [addModel, setAddModel] = useState<{ pid: string; id: string } | null>(null);
  const { busy, run } = useAction();
  const order: string[] = settings.data?.settings?.provider_order ?? ["nvidia", "openrouter", "cloudflare"];
  const caps = settings.data?.limit_caps ?? {};
  const moveOrder = (i: number, d: number) => { const o = [...order]; [o[i], o[i + d]] = [o[i + d], o[i]]; run("ord", async () => { await api.put("/settings", { provider_order: o }); settings.reload(); provs.reload(); }, "Router order saved"); };
  const text = (provs.data ?? []).filter((p) => p.kind === "text");
  return (
    <>
      <div className="panel">
        <h2>Router order</h2>
        <p className="small muted">Requests go to the first provider with an eligible free model. Only recoverable errors (rate limits, timeouts, server errors) fall through to the next one; payment or auth errors stop.</p>
        <div className="row">{order.map((pid, i) => (
          <span key={pid} className="row" style={{ gap: 2 }}>
            <span className="badge info">{i + 1}. {pid}</span>
            <button className="ghost small icon" aria-label={`Move ${pid} earlier`} disabled={i === 0 || !!busy} onClick={() => moveOrder(i, -1)}>←</button>
            <button className="ghost small icon" aria-label={`Move ${pid} later`} disabled={i === order.length - 1 || !!busy} onClick={() => moveOrder(i, 1)}>→</button>
          </span>))}</div>
      </div>
      {text.map((p) => {
        const lim = settings.data?.settings?.[`${p.id}_limits`] ?? {};
        const q = p.quota;
        return (
          <div className="panel" key={p.id}>
            <div className="row between">
              <div className="row">
                <span className={`dot ${p.health === "ok" ? "ok" : p.health === "error" ? "err" : ""}`} />
                <h2 style={{ margin: 0 }}>{p.name}</h2>
                <span className="badge">{p.configured ? (p.auth_mode && p.auth_mode !== "none" ? `key set · ${p.auth_mode.replace(/_/g, " ")}` : "key set") : "no key"}</span>
                {p.last_checked && <span className="small muted">tested {fmtDate(p.last_checked)}</span>}
              </div>
              <div className="row">
                <label className="check"><input type="checkbox" checked={p.enabled} onChange={(e) => run("en", async () => { await api.patch(`/providers/${p.id}`, { enabled: e.target.checked }); provs.reload(); })} />Enabled</label>
                <button className="small" disabled={!p.configured || !!busy} onClick={() => run(`t${p.id}`, async () => { const r = await api.post(`/providers/${p.id}/test`); provs.reload(); return r; }).then((r) => r && alert(r.ok ? `Connection works.\n${r.detail ?? ""}` : `Test failed: ${r.detail ?? r.error ?? ""}`))}>
                  {busy === `t${p.id}` ? "Testing…" : "Test connection"}</button>
                {p.id !== "nvidia" && <button className="small" disabled={!p.configured || !!busy} onClick={() => run("sync", async () => { const r = await api.post(`/providers/${p.id}/sync`); provs.reload(); return r; }, "Model list synced")}>Sync models</button>}
                <button className="small" onClick={() => setAddModel({ pid: p.id, id: "" })}>Add model</button>
              </div>
            </div>
            {p.health_detail && <p className="small" style={{ color: p.health === "error" ? "var(--red)" : "var(--muted)", marginTop: 6 }}>{p.health_detail}</p>}
            <div className="grid cols-2" style={{ marginTop: 10 }}>
              <div>
                <h3>Today (UTC)</h3>
                {q.limits.requests_per_day != null && <><div className="small row between"><span>Requests</span><span className="num">{q.usage.requests} / {q.limits.requests_per_day}</span></div>
                  <Progress value={q.usage.requests / Math.max(1, q.limits.requests_per_day)} /></>}
                {q.limits.neurons_per_day != null && <><div className="small row between" style={{ marginTop: 6 }}><span>Neurons</span><span className="num">{Math.round(q.usage.neurons)} / {q.limits.neurons_per_day}</span></div>
                  <Progress value={q.usage.neurons / Math.max(1, q.limits.neurons_per_day)} /></>}
              </div>
              <div>
                <h3>Local limits</h3>
                <div className="grid cols-2">
                  {Object.keys(caps[`${p.id}_limits`] ?? {}).map((k) => (
                    <Field key={k} label={LIMIT_LABELS[k] ?? k} hint={`max ${caps[`${p.id}_limits`][k]}`}>
                      <input type="number" min={0} max={caps[`${p.id}_limits`][k]} defaultValue={lim[k]} onBlur={(e) => Number(e.target.value) !== lim[k] &&
                        run("lim", async () => { await api.put("/settings", { [`${p.id}_limits`]: { [k]: Number(e.target.value) } }); settings.reload(); provs.reload(); }, "Limit saved")} />
                    </Field>
                  ))}
                  {p.id === "cloudflare" && (
                    <Field label="Account plan" hint="Neuron ceiling stays at or below the free 10,000/day.">
                      <select value={lim.account_plan ?? "unknown"} onChange={(e) => run("plan", async () => { await api.put("/settings", { cloudflare_limits: { account_plan: e.target.value } }); settings.reload(); })}>
                        <option value="unknown">Unknown</option><option value="free">Free (Workers Free)</option><option value="paid">Paid (Workers Paid)</option></select></Field>
                  )}
                </div>
              </div>
            </div>
            <table className="data" style={{ marginTop: 10 }}>
              <thead><tr><th title="Lower numbers are tried first inside this provider">Order</th><th>Model</th><th>Status</th><th>Can be used</th><th>Verified</th><th /></tr></thead>
              <tbody>{[...p.models].sort((a: Any, b: Any) => (b.eligibility.ok ? 1 : 0) - (a.eligibility.ok ? 1 : 0)
                  || (a.capabilities?.priority ?? 9) - (b.capabilities?.priority ?? 9) || a.model_id.localeCompare(b.model_id)).map((m: Any) => (
                <tr key={m.id}>
                  <td><input type="number" min={0} max={99} defaultValue={m.capabilities?.priority ?? 9} aria-label={`Order for ${m.model_id}`}
                    style={{ width: 56 }} onBlur={(e) => { const v = Number(e.target.value); if (v !== (m.capabilities?.priority ?? 9))
                      run("prio", async () => { await api.patch(`/models/${m.id}`, { priority: v }); provs.reload(); }, "Order saved"); }} /></td>
                  <td><span className="mono">{m.model_id}</span>{m.pricing_note && <div className="small muted">{m.pricing_note}</div>}</td>
                  <td><span className={`badge ${STATUS_BADGE[m.status] ?? ""}`}>{m.status.replace(/_/g, " ").toLowerCase()}</span></td>
                  <td className="small">{m.eligibility.ok ? <span style={{ color: "var(--green)" }}>yes</span> : <span className="muted">{m.eligibility.reason}</span>}</td>
                  <td className="small muted">{m.last_verified ? fmtDate(m.last_verified) : "never"}{m.pricing_source && <div title={m.pricing_source} style={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{m.pricing_source}</div>}</td>
                  <td><div className="row" style={{ justifyContent: "flex-end", gap: 2 }}>
                    <button className="ghost small" onClick={() => setVerify({ ...m, source: "", newStatus: "FREE_WITH_LIMITS", in_per_m: m.neuron_cost?.in_per_m ?? "", out_per_m: m.neuron_cost?.out_per_m ?? "" })}>Verify</button>
                    {m.status !== "DISABLED" ? <button className="ghost small" onClick={() => run("dis", async () => { await api.patch(`/models/${m.id}`, { status: "DISABLED" }); provs.reload(); })}>Disable</button>
                      : <button className="ghost small" onClick={() => run("dis", async () => { await api.patch(`/models/${m.id}`, { status: "UNKNOWN" }); provs.reload(); })}>Re-enable</button>}
                  </div></td>
                </tr>))}</tbody>
            </table>
          </div>
        );
      })}
      {verify && (
        <Modal title={`Verify ${verify.model_id}`} onClose={() => setVerify(null)} actions={<>
          <button onClick={() => setVerify(null)}>Cancel</button>
          <button className="primary" disabled={!!busy || (verify.newStatus !== "PAID" && !verify.source.trim())} onClick={() => run("ver", async () => {
            const body: Any = { status: verify.newStatus, pricing_source: verify.source };
            if (verify.provider_id === "cloudflare" && verify.in_per_m !== "") body.neuron_cost = { in_per_m: Number(verify.in_per_m), out_per_m: Number(verify.out_per_m) };
            await api.patch(`/models/${verify.id}`, body); setVerify(null); provs.reload();
          }, "Model status saved")}>Save</button></>}>
          <p className="small">Check the provider's pricing page or your account, then record what you found. StickFrame only calls models marked free, and it re-asks after 30 days.</p>
          <div className="stack">
            <Field label="Status"><select value={verify.newStatus} onChange={(e) => setVerify({ ...verify, newStatus: e.target.value })}>
              <option value="VERIFIED_FREE">Free (no limits stated)</option><option value="FREE_WITH_LIMITS">Free with limits</option><option value="PAID">Paid (never call)</option><option value="UNKNOWN">Unknown (never call)</option></select></Field>
            <Field label="Where you checked" hint="A pricing URL, or 'shown as $0 on my account dashboard'."><input value={verify.source} onChange={(e) => setVerify({ ...verify, source: e.target.value })} /></Field>
            {verify.provider_id === "cloudflare" && (
              <div className="grid cols-2">
                <Field label="Neurons per 1M input tokens"><input type="number" value={verify.in_per_m} onChange={(e) => setVerify({ ...verify, in_per_m: e.target.value })} /></Field>
                <Field label="Neurons per 1M output tokens"><input type="number" value={verify.out_per_m} onChange={(e) => setVerify({ ...verify, out_per_m: e.target.value })} /></Field>
              </div>
            )}
          </div>
        </Modal>
      )}
      {addModel && (
        <Modal title={`Add a ${addModel.pid} model`} onClose={() => setAddModel(null)} actions={<>
          <button onClick={() => setAddModel(null)}>Cancel</button>
          <button className="primary" disabled={!addModel.id.trim() || !!busy} onClick={() => run("add", async () => { await api.post(`/providers/${addModel.pid}/models`, { model_id: addModel.id.trim() }); setAddModel(null); provs.reload(); }, "Model added as unknown; verify it before use")}>Add</button></>}>
          <p className="small muted">New models start as unknown and are never called until you verify they are free.</p>
          <Field label="Model id"><input autoFocus className="mono" value={addModel.id} onChange={(e) => setAddModel({ ...addModel, id: e.target.value })} /></Field>
        </Modal>
      )}
    </>
  );
}

const KEY_HELP: Record<string, string> = {
  NVIDIA_API_KEY: "build.nvidia.com → API key (nvapi-…)",
  OPENROUTER_API_KEY: "openrouter.ai → Keys (sk-or-…)",
  GEMINI_API_KEY: "aistudio.google.com → Get API key",
  GROQ_API_KEY: "Free, no card. console.groq.com → API Keys (gsk_…)",
  CLOUDFLARE_API_TOKEN: "Preferred. Dashboard → My Profile → API Tokens → token with Workers AI permission",
  CLOUDFLARE_ACCOUNT_ID: "Dashboard → Workers & Pages → Account ID",
  CLOUDFLARE_GLOBAL_API_KEY: "Legacy global key. Only if you cannot create a token; needs the email below",
  CLOUDFLARE_EMAIL: "Email of the account that owns the global key",
  MODAL_TOKEN_ID: "Optional. modal.com → Settings → API tokens (ak-…). Without it, this PC's Modal login is used",
  MODAL_TOKEN_SECRET: "Optional. The secret shown with that token (as-…)",
};

const CRED_LABEL: Record<string, string> = { keyring: "token saved in StickFrame", "pc-login": "this PC's Modal login", none: "not connected" };

function Painter() {
  const settings = useLoad<Any>("/settings");
  const [live, setLive] = useState(false);
  const st = useLoad<Any>(`/painter/status${live ? "?live=true" : ""}`, [live]);
  const { busy, run } = useAction();
  const p = settings.data?.settings?.painter ?? {};
  const put = (patch: Any, msg = "Saved") => run("p", async () => { await api.put("/settings", { painter: patch }); settings.reload(); st.reload(); }, msg);
  const order: string[] = p.order ?? ["kaggle", "cloudflare", "modal"];
  const m = st.data?.modal ?? {};
  const cf = st.data?.cloudflare ?? {};
  const NAMES: Record<string, string> = { kaggle: "Kaggle (SDXL Lightning, your free weekly GPU hours)", modal: "Modal (Qwen-Image-2.1, your GPU credit)", cloudflare: "Cloudflare (FLUX.1 schnell, free neurons)" };
  const toggle = (id: string, on: boolean) => put({ order: on ? [...order, id] : order.filter((x) => x !== id) });
  const move = (i: number) => { const o = [...order]; [o[i], o[i + 1]] = [o[i + 1], o[i]]; put({ order: o }, "Order saved"); };
  if (!settings.data) return <p className="muted">Loading…</p>;
  return (
    <>
      <div className="panel">
        <div className="row between">
          <h2 style={{ margin: 0 }}>Scene painter</h2>
          <label className="check"><input type="checkbox" checked={p.enabled !== false} onChange={(e) => put({ enabled: e.target.checked }, e.target.checked ? "Painting on" : "Painting off")} />Paint backgrounds</label>
        </div>
        <p className="small muted">Paints the scenery behind your characters, once per place and time of day. Characters are always drawn by StickFrame, so they stay on-model.
          If every painter is out of budget, the hand-built background is used and the video still renders.</p>
        <h3 style={{ marginTop: 12 }}>Painter order</h3>
        <div className="list">{["kaggle", "cloudflare", "modal"].map((id) => {
          const i = order.indexOf(id);
          return (
            <div className="item row between" key={id}>
              <label className="check"><input type="checkbox" checked={i >= 0} onChange={(e) => toggle(id, e.target.checked)} />{i >= 0 ? `${i + 1}. ` : ""}{NAMES[id]}</label>
              {i >= 0 && i < order.length - 1 && <button className="ghost small" disabled={!!busy} onClick={() => move(i)}>Try this later</button>}
            </div>);
        })}</div>
      </div>
      <div className="grid cols-2" style={{ marginTop: 14, alignItems: "start" }}>
        <div className="panel">
          <div className="row between">
            <h2 style={{ margin: 0 }}>Modal</h2>
            <span className={`badge ${m.configured ? "ok" : ""}`}>{CRED_LABEL[m.credentials] ?? "…"}</span>
          </div>
          <p className="small muted">{m.model} on an {m.gpu} GPU. A Short (about 8 places) costs roughly ${(m.estimate_per_short_usd ?? 0).toFixed(2)} of Modal credit.
            StickFrame reads Modal's own bill before every batch and refuses to paint if it can't, or if either limit below would be passed.</p>
          <div className="small row between" style={{ marginTop: 8 }}><span>StickFrame this month</span><span className="num">${(m.spent_this_month_usd ?? 0).toFixed(2)} / ${(p.modal_cap_usd_month ?? 26).toFixed(2)}</span></div>
          <Progress value={(m.spent_this_month_usd ?? 0) / Math.max(0.01, p.modal_cap_usd_month ?? 26)} />
          {m.workspace_metered_usd != null && <div className="small row between" style={{ marginTop: 6 }}><span>Whole Modal workspace this month</span>
            <span className="num">${Number(m.workspace_metered_usd).toFixed(2)} / ${(p.workspace_ceiling_usd ?? 28).toFixed(2)}</span></div>}
          {m.error && <p className="small" style={{ color: "var(--red)" }}>{m.error}</p>}
          <div className="grid cols-2" style={{ marginTop: 10 }}>
            <Field label="StickFrame limit ($ / month)" hint="Max 30 (Modal's free monthly credit)."><input type="number" step={0.5} min={0} max={30} defaultValue={p.modal_cap_usd_month}
              onBlur={(e) => Number(e.target.value) !== p.modal_cap_usd_month && put({ modal_cap_usd_month: Number(e.target.value) }, "Limit saved")} /></Field>
            <Field label="Whole workspace ceiling ($)" hint="Covers your other Modal apps too."><input type="number" step={0.5} min={0} max={30} defaultValue={p.workspace_ceiling_usd}
              onBlur={(e) => Number(e.target.value) !== p.workspace_ceiling_usd && put({ workspace_ceiling_usd: Number(e.target.value) }, "Ceiling saved")} /></Field>
          </div>
          <button className="small" style={{ marginTop: 8 }} disabled={!m.configured || st.loading} onClick={() => (live ? st.reload() : setLive(true))}>{st.loading && live ? "Reading…" : "Read Modal's bill"}</button>
        </div>
        <div className="panel" style={{ marginTop: 0 }}>
          <div className="row between">
            <h2 style={{ margin: 0 }}>Cloudflare</h2>
            <span className={`badge ${cf.configured ? "ok" : ""}`}>{cf.configured ? "key set" : "no key"}</span>
          </div>
          <p className="small muted">{cf.model}. Uses the same free daily neurons as Cloudflare text models (about 250 per picture), and paints square pictures that are cropped to fit.</p>
          <div className="small row between" style={{ marginTop: 8 }}><span>Pictures today</span><span className="num">{cf.images_today ?? 0} / {p.cloudflare_images_per_day ?? 20}</span></div>
          <Progress value={(cf.images_today ?? 0) / Math.max(1, p.cloudflare_images_per_day ?? 20)} />
          <div style={{ height: 10 }} />
          <Field label="Pictures per day" hint="Max 35, so text models keep most of the 10,000 free neurons."><input type="number" min={0} max={35} defaultValue={p.cloudflare_images_per_day}
            onBlur={(e) => Number(e.target.value) !== p.cloudflare_images_per_day && put({ cloudflare_images_per_day: Number(e.target.value) }, "Limit saved")} /></Field>
        </div>
      </div>
    </>
  );
}

function Keys() {
  const sec = useLoad<Any>("/secrets");
  const [vals, setVals] = useState<Record<string, string>>({});
  const { busy, run } = useAction();
  return (
    <div className="panel">
      <h2>API keys</h2>
      <p className="small muted">Keys are stored in Windows Credential Manager ({sec.data?.backend ?? "…"}). They are never shown again, never sent to this page, and never written to logs. Paste a new value to replace one.</p>
      <table className="data" style={{ marginTop: 8 }}>
        <thead><tr><th>Credential</th><th>Status</th><th style={{ width: "42%" }}>New value</th><th /></tr></thead>
        <tbody>{(sec.data?.secrets ?? []).map((s: Any) => (
          <tr key={s.name}>
            <td><span className="mono">{s.name}</span><div className="small muted">{KEY_HELP[s.name]}</div></td>
            <td>{s.configured ? <><span className="badge ok">set</span> <span className="mono small muted">{s.masked}</span>{s.source === "environment" && <div className="small muted">from environment</div>}</> : <span className="badge">not set</span>}</td>
            <td><input type="password" autoComplete="off" spellCheck={false} style={{ width: "100%" }} value={vals[s.name] ?? ""} onChange={(e) => setVals({ ...vals, [s.name]: e.target.value })} aria-label={`New value for ${s.name}`} /></td>
            <td><div className="row" style={{ justifyContent: "flex-end", gap: 2 }}>
              <button className="small" disabled={!vals[s.name]?.trim() || !!busy} onClick={() => run("set", async () => { await api.post("/secrets", { name: s.name, value: vals[s.name] }); setVals({ ...vals, [s.name]: "" }); sec.reload(); }, "Stored")}>Save</button>
              {s.configured && s.source !== "environment" && <button className="ghost small danger" onClick={() => confirm(`Remove ${s.name}?`) && run("del", async () => { await api.del(`/secrets/${s.name}`); sec.reload(); }, "Removed")}>Remove</button>}
            </div></td>
          </tr>))}</tbody>
      </table>
    </div>
  );
}

function Voice() {
  const settings = useLoad<Any>("/settings");
  const voices = useLoad<Any>("/tts/voices");
  const provs = useLoad<Any[]>("/providers");
  const { busy, run } = useAction();
  const s = settings.data?.settings ?? {};
  const gem = (provs.data ?? []).find((p) => p.id === "gemini");
  const put = (body: Any, msg?: string) => run("put", async () => { await api.put("/settings", body); settings.reload(); }, msg);
  return (
    <div className="grid cols-2">
      <div className="panel">
        <h2>Gemini text-to-speech</h2>
        <p className="small">StickFrame uses Gemini TTS for generated voices. When Gemini's free daily limit runs out, the local Kokoro voice below can take over. You can also import your own recordings.</p>
        <div className="notice warn small" style={{ margin: "10px 0" }}>
          On the Gemini API free tier, Google may use the text you send and the audio it returns to improve its products, and human reviewers may read it.
          Don't send personal or confidential text. Free-tier limits are set by Google and can change. Generated voices are synthetic, and the publishing package credits them.
        </div>
        <label className="check"><input type="checkbox" checked={!!s.gemini_tts_consent} onChange={(e) => put({ gemini_tts_consent: e.target.checked }, e.target.checked ? "Notice accepted" : "Gemini TTS turned off")} />I have read this and want to use Gemini TTS</label>
        <div className="grid cols-2" style={{ marginTop: 12 }}>
          <Field label="Default model"><select value={s.gemini_tts_model ?? ""} onChange={(e) => put({ gemini_tts_model: e.target.value })}>{(voices.data?.models ?? []).map((m: string) => <option key={m}>{m}</option>)}</select></Field>
          <Field label="Default voice"><select value={s.default_voice ?? ""} onChange={(e) => put({ default_voice: e.target.value || null })}><option value="">None</option>{(voices.data?.voices ?? []).map((v: Any) => <option key={v.name} value={v.name}>{v.name} — {v.style}</option>)}</select></Field>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <span className="small">{gem?.configured ? "API key set." : "No Gemini API key yet (API keys tab)."}</span>
          <button className="small" disabled={!gem?.configured || !!busy} onClick={() => run("t", async () => api.post("/providers/gemini/test")).then((r) => r && alert(r.ok ? "Gemini answered: the key works." : `Test failed: ${r.detail ?? ""}`))}>Test connection</button>
        </div>
      </div>
      <div className="panel">
        <h2>Local Gemini limits</h2>
        <p className="small muted">StickFrame stops before these, so a long episode never runs into Google's daily cap halfway.</p>
        <div className="grid cols-2">
          {Object.entries(settings.data?.limit_caps?.gemini_limits ?? {}).map(([k, cap]: Any) => (
            <Field key={k} label={LIMIT_LABELS[k] ?? k} hint={`max ${cap}`}><input type="number" min={0} max={cap} defaultValue={s.gemini_limits?.[k]}
              onBlur={(e) => put({ gemini_limits: { [k]: Number(e.target.value) } }, "Limit saved")} /></Field>
          ))}
        </div>
        {gem && <div className="small" style={{ marginTop: 10 }}>Today: <span className="num">{gem.quota.usage.requests}</span> requests.</div>}
      </div>
      <div className="panel">
        <h2>Kokoro voice (local fallback)</h2>
        <p className="small">Kokoro runs on this computer: no key, no cost, nothing sent online. If Gemini's free daily limit runs out while narrating,
          the whole video is voiced with Kokoro instead, so one video never mixes two voices. Locked segments and your own recordings are kept.</p>
        <div className={`notice small ${settings.data?.kokoro?.ready ? "" : "warn"}`} style={{ margin: "10px 0" }}>{settings.data?.kokoro?.detail ?? "Checking…"}</div>
        <label className="check"><input type="checkbox" checked={s.tts_fallback_kokoro !== false} onChange={(e) => put({ tts_fallback_kokoro: e.target.checked }, e.target.checked ? "Kokoro fallback on" : "Kokoro fallback off")} />Use Kokoro when the Gemini daily limit is reached</label>
        <div className="grid cols-2" style={{ marginTop: 12 }}>
          <Field label="For female Gemini voices"><select value={s.kokoro_voice_female ?? "af_heart"} onChange={(e) => put({ kokoro_voice_female: e.target.value }, "Saved")}>{KOKORO_FEMALE.map((v) => <option key={v}>{v}</option>)}</select></Field>
          <Field label="For male Gemini voices"><select value={s.kokoro_voice_male ?? "am_michael"} onChange={(e) => put({ kokoro_voice_male: e.target.value }, "Saved")}>{KOKORO_MALE.map((v) => <option key={v}>{v}</option>)}</select></Field>
        </div>
        <p className="small muted" style={{ marginTop: 8 }}>Kokoro-82M (Apache 2.0). The narration credit names it automatically.</p>
      </div>
    </div>
  );
}

const KOKORO_FEMALE = ["af_heart", "af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah", "af_nova", "af_sky"];
const KOKORO_MALE = ["am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx", "am_adam"];

function Render() {
  const settings = useLoad<Any>("/settings");
  const { run } = useAction();
  const r = settings.data?.settings?.render ?? {};
  const put = (patch: Any) => run("r", async () => { await api.put("/settings", { render: patch }); settings.reload(); }, "Saved");
  return (
    <div className="panel">
      <h2>Rendering</h2>
      <p className="small muted">Defaults suit an i3 with 6 GB RAM: one render at a time, fast x264 preset.</p>
      <div className="grid cols-3" style={{ marginTop: 8 }}>
        <Field label="Quality (CRF)" hint="Lower is better quality and bigger files. 18–23 is typical."><input type="number" min={14} max={30} defaultValue={r.crf} onBlur={(e) => put({ crf: Number(e.target.value) })} /></Field>
        <Field label="Encoder speed"><select value={r.preset ?? "veryfast"} onChange={(e) => put({ preset: e.target.value })}>{["ultrafast", "superfast", "veryfast", "faster", "fast", "medium"].map((x) => <option key={x}>{x}</option>)}</select></Field>
        <Field label="Simultaneous renders"><select value={r.workers ?? 1} onChange={(e) => put({ workers: Number(e.target.value) })}><option value={1}>1</option><option value={2}>2</option></select></Field>
        <Field label="Audio bitrate"><select value={r.audio_bitrate ?? "192k"} onChange={(e) => put({ audio_bitrate: e.target.value })}>{["128k", "160k", "192k", "256k"].map((x) => <option key={x}>{x}</option>)}</select></Field>
        <Field label="Minimum free disk (GB)"><input type="number" step={0.5} min={0.5} defaultValue={r.min_free_disk_gb} onBlur={(e) => put({ min_free_disk_gb: Number(e.target.value) })} /></Field>
        <label className="check" style={{ alignSelf: "end" }}><input type="checkbox" checked={!!r.auto_resume_interrupted} onChange={(e) => put({ auto_resume_interrupted: e.target.checked })} />Resume interrupted renders on start</label>
      </div>
    </div>
  );
}

function SystemCheck() {
  const doc = useLoad<Any>("/doctor");
  return (
    <div className="panel">
      <div className="row between"><h2>System check</h2><button className="small" onClick={doc.reload}>Run again</button></div>
      {!doc.data ? <p className="muted">Checking…</p> : (
        <>
          <div className="list">{doc.data.checks.map((c: Any) => (
            <div className="item row between" key={c.id} style={{ alignItems: "flex-start" }}>
              <span><b>{c.id}</b> <span className="dim">{c.detail}</span>{!c.ok && c.fix && <div className="small" style={{ color: "var(--lamp)" }}>Fix: {c.fix}</div>}</span>
              <span className={`badge ${c.ok ? "ok" : c.critical ? "err" : "warn"}`}>{c.ok ? "ok" : c.critical ? "problem" : "optional"}</span>
            </div>))}</div>
          <p className="small muted" style={{ marginTop: 10 }}>Program folder: <span className="mono">{doc.data.root}</span><br />Data folder: <span className="mono">{doc.data.workdir}</span></p>
        </>
      )}
    </div>
  );
}
