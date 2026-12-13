"""Provider registry (DB), model management, health checks and the text router."""
from __future__ import annotations

import re

import time
from datetime import datetime, timezone

from sqlalchemy import select

from ..core import secrets
from ..core.ids import utcnow
from ..core.logging_setup import get_logger
from ..database.db import session_scope
from ..database.models import Provider, ProviderModel
from ..database.repo import get_setting, log_activity
from . import eligibility, quota
from .base import (AuthError, ChatRequest, ChatResult, NotConfigured, PaymentRequired, ProviderError, QuotaExhausted,
                   ModelUnavailable, RateLimited)
from .model_catalog import CLOUDFLARE_PAID_ONLY, GEMINI_TEXT_MODELS, GEMINI_TTS_MODELS, GROQ_MODELS, MODELS, RETIRED_MODELS, PROVIDERS as PROVIDER_SEEDS
from .text_providers import PROVIDERS

log = get_logger("providers")


class AllProvidersFailed(ProviderError):
    code = "all_providers_failed"

    def __init__(self, message: str, attempts: list[dict]):
        super().__init__(message)
        self.attempts = attempts

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["attempts"] = self.attempts
        return d


def _model_dict(m: ProviderModel) -> dict:
    return {"id": m.id, "provider_id": m.provider_id, "model_id": m.model_id, "display_name": m.display_name,
            "endpoint": m.endpoint, "status": m.status, "pricing_note": m.pricing_note, "pricing_source": m.pricing_source,
            "available": m.available, "rate_limits": m.rate_limits or {}, "daily_budget": m.daily_budget or {},
            "neuron_cost": m.neuron_cost or {}, "last_verified": m.last_verified.isoformat() if m.last_verified else None,
            "account_status": m.account_status, "user_approved": m.user_approved, "capabilities": m.capabilities or {}}


def _prov_dict(p: Provider) -> dict:
    return {"id": p.id, "name": p.name, "kind": p.kind, "enabled": p.enabled, "priority": p.priority, "base_url": p.base_url,
            "config": p.config or {}, "health": p.health, "health_detail": p.health_detail,
            "last_checked": p.last_checked.isoformat() if p.last_checked else None}


def seed() -> None:
    """Insert providers/models that are missing. Never overwrites user decisions."""
    with session_scope() as s:
        for p in PROVIDER_SEEDS:
            if s.get(Provider, p["id"]) is None:
                s.add(Provider(**p))
        s.flush()
        existing = {(m.provider_id, m.model_id) for m in s.execute(select(ProviderModel)).scalars()}
        for m in MODELS + GEMINI_TEXT_MODELS + GROQ_MODELS + GEMINI_TTS_MODELS:
            if (m["provider_id"], m["model_id"]) in existing:
                continue
            row = ProviderModel(provider_id=m["provider_id"], model_id=m["model_id"], display_name=m.get("display_name"),
                                endpoint=m.get("endpoint", ""), status=m["status"], pricing_note=m.get("pricing_note"),
                                pricing_source=m.get("pricing_source"), neuron_cost=m.get("neuron_cost", {}),
                                capabilities=m.get("capabilities", {}), rate_limits={}, daily_budget={})
            if m.get("last_verified"):
                row.last_verified = datetime.fromisoformat(m["last_verified"]).replace(tzinfo=None)
            s.add(row)
        for (pid, mid), why in RETIRED_MODELS.items():
            for row in s.execute(select(ProviderModel).where(ProviderModel.provider_id == pid, ProviderModel.model_id == mid)).scalars():
                if row.available:
                    row.available = False
                    row.pricing_note = why


def list_providers() -> list[dict]:
    with session_scope() as s:
        provs = [_prov_dict(p) for p in s.execute(select(Provider).order_by(Provider.priority)).scalars()]
        models = [_model_dict(m) for m in s.execute(select(ProviderModel).order_by(ProviderModel.provider_id)).scalars()]
    order = get_setting("provider_order", ["nvidia", "openrouter", "cloudflare"])
    for p in provs:
        p["configured"] = _configured(p["id"])
        p["order"] = order.index(p["id"]) if p["id"] in order else 99
        p["quota"] = quota.status(p["id"])
        p["models"] = []
        for m in models:
            if m["provider_id"] == p["id"]:
                m["eligibility"] = eligibility.check(m, p).to_dict()
                p["models"].append(m)
        if p["id"] == "cloudflare":
            p["auth_mode"] = PROVIDERS["cloudflare"].auth_mode() if p["configured"] else "none"
    return sorted(provs, key=lambda p: (p["kind"] != "text", p["order"]))


def _configured(pid: str) -> bool:
    if pid == "gemini":
        return bool(secrets.get_secret("GEMINI_API_KEY"))
    prov = PROVIDERS.get(pid)
    return bool(prov and prov.configured())


def set_provider(pid: str, enabled: bool | None = None) -> dict:
    with session_scope() as s:
        p = s.get(Provider, pid)
        if p is None:
            raise KeyError(pid)
        if enabled is not None:
            p.enabled = enabled
        return _prov_dict(p)


def update_model(model_pk: int, changes: dict) -> dict:
    """User actions: verify free (with a source), disable/enable, set Cloudflare neuron rate, mark paid."""
    allowed_status = set(eligibility.ALL_STATES)
    with session_scope() as s:
        m = s.get(ProviderModel, model_pk)
        if m is None:
            raise KeyError(model_pk)
        st = changes.get("status")
        if st is not None:
            if st not in allowed_status:
                raise ValueError("invalid status")
            if st in ("VERIFIED_FREE", "FREE_WITH_LIMITS"):
                if m.provider_id == "cloudflare" and m.model_id in CLOUDFLARE_PAID_ONLY:
                    raise ValueError("This Cloudflare model requires paid billing and cannot be marked free.")
                src = (changes.get("pricing_source") or "").strip()
                if not src:
                    raise ValueError("Marking a model free requires a verification source (URL or 'checked on my account').")
                m.pricing_source = f"{src} (user-verified {utcnow().date().isoformat()})"
                m.last_verified = utcnow()
                m.user_approved = True
            m.status = st
        if "neuron_cost" in changes and m.provider_id == "cloudflare":
            nc = changes["neuron_cost"] or {}
            m.neuron_cost = {"in_per_m": float(nc.get("in_per_m", 0)), "out_per_m": float(nc.get("out_per_m", 0))}
        if "pricing_note" in changes:
            m.pricing_note = changes["pricing_note"]
        if "priority" in changes:  # order inside the provider: lower is tried first
            try:
                pr = int(changes["priority"])
            except (TypeError, ValueError) as e:
                raise ValueError("priority must be a whole number 0-99") from e
            m.capabilities = {**(m.capabilities or {}), "priority": max(0, min(99, pr))}
        out = _model_dict(m)
    log_activity("provider", f"Model {out['provider_id']}/{out['model_id']} updated: {changes.get('status', 'settings')}")
    return out


def add_model(provider_id: str, model_id: str, display_name: str | None = None) -> dict:
    with session_scope() as s:
        if s.execute(select(ProviderModel).where(ProviderModel.provider_id == provider_id, ProviderModel.model_id == model_id)).first():
            raise ValueError("model already exists")
        if s.get(Provider, provider_id) is None:
            raise KeyError(provider_id)
        m = ProviderModel(provider_id=provider_id, model_id=model_id.strip(), display_name=display_name, endpoint="",
                          status="UNKNOWN", pricing_note="Added by user; verify free access before enabling.",
                          rate_limits={}, daily_budget={}, neuron_cost={}, capabilities={"priority": 9})
        s.add(m)
        s.flush()
        return _model_dict(m)


def test_provider(pid: str) -> dict:
    """Real connection test. Result is stored as the provider's health."""
    t0 = time.perf_counter()
    try:
        if not _configured(pid):
            raise NotConfigured("No credentials stored.", provider=pid)
        if pid == "gemini":
            from .gemini_tts import GeminiTTS
            res = GeminiTTS().test_connection()
        else:
            res = PROVIDERS[pid].test_connection()
        health, detail = "ok", res.get("detail", "ok")
    except ProviderError as e:
        res = {"ok": False, **e.to_dict()}
        health = "not_configured" if isinstance(e, NotConfigured) else "error"
        detail = str(e)
    res["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
    with session_scope() as s:
        p = s.get(Provider, pid)
        if p:
            p.health, p.health_detail, p.last_checked = health, detail[:500], utcnow()
    log_activity("provider", f"Connection test {pid}: {health}")
    return res


def sync_models(pid: str) -> dict:
    prov = PROVIDERS.get(pid)
    if prov is None:
        raise KeyError(pid)
    found = prov.sync_models()
    added = updated = 0
    with session_scope() as s:
        rows = {m.model_id: m for m in s.execute(select(ProviderModel).where(ProviderModel.provider_id == pid)).scalars()}
        listed = {f["model_id"] for f in found}
        for f in found:
            m = rows.get(f["model_id"])
            if m is None:
                m = ProviderModel(provider_id=pid, model_id=f["model_id"], display_name=f.get("display_name"), endpoint="",
                                  status="UNKNOWN", rate_limits={}, daily_budget={}, neuron_cost={}, capabilities={"priority": 9})
                s.add(m)
                added += 1
            m.available = f.get("available", True)
            if f.get("paid_only"):
                m.status = "PAID"
                m.pricing_note = "Requires Workers Paid billing (blocked)."
            if f.get("status") in ("VERIFIED_FREE", "FREE_WITH_LIMITS") and m.status not in ("DISABLED",):
                m.status = f["status"]
                m.pricing_note = f.get("pricing_note")
                m.pricing_source = f.get("pricing_source")
                m.last_verified = utcnow()
                if f.get("neuron_cost"):
                    m.neuron_cost = f["neuron_cost"]
                updated += 1
            if f.get("available") is False:
                m.available = False
            if f.get("capabilities"):
                m.capabilities = {**(m.capabilities or {}), **{k: v for k, v in f["capabilities"].items() if v is not None}}
        for mid, m in rows.items():
            if mid not in listed and pid != "gemini" and found:
                m.available = False
    log_activity("provider", f"Model sync {pid}: {len(found)} listed, {added} added, {updated} verified free")
    return {"listed": len(found), "added": added, "verified_free": updated}


# --------------------------------------------------------------------------- router
# A muddled script from a weak free model went out on 2026-12-12. Scripts, ideas and the story check go to the
# strongest free writers first; storyboards and other JSON keep the general order.
WRITER_ORDER = ["gemini_text", "groq", "nvidia", "openrouter", "cloudflare"]
WRITING_PURPOSES = ("script", "idea", "topic", "revise", "story", "agency", "packag")
NVIDIA_TIMEOUT_S = 75.0  # NVIDIA's free endpoint can hold a request for many minutes; give up and move on


def _small(model_id: str) -> bool:
    """A light model. Silo Short 2026-12-12: once Gemini's big models ran out for the day, Gemini's lite model wrote
    the storyboard (no events, a rocket in a farmyard) while Groq's large free model sat unused. Light models go
    after every provider's large ones."""
    return bool(re.search(r"(?:^|[-/_.])(?:lite|mini|nano|tiny|small|instant|[1-9]b|[12]\db)(?:$|[-/_.])", str(model_id).lower()))


def is_writing(purpose: str | None) -> bool:
    # storyboards too (2026-12-12): the free OpenRouter models dropped most narration lines from a storyboard, the
    # video fell back to the rule-based one and showed a flat indoors for a story at a mountain lake
    return str(purpose or "").lower().startswith(WRITING_PURPOSES)


def eligible_models(kind: str = "text") -> list[tuple[dict, dict]]:
    order = get_setting("provider_order", ["nvidia", "openrouter", "cloudflare"])
    out = []
    for p in list_providers():
        if p["kind"] != kind or not p["configured"] or not p["enabled"]:
            continue
        ms = [m for m in p["models"] if m["eligibility"]["ok"]]
        ms.sort(key=lambda m: m["capabilities"].get("priority", 9))
        for m in ms:
            out.append((p, m))
    out.sort(key=lambda pm: order.index(pm[0]["id"]) if pm[0]["id"] in order else 99)
    return out


def complete(req: ChatRequest, prefer: str | None = None, timeout: float | None = None,
             avoid: set[tuple[str, str]] | None = None) -> ChatResult:
    """Run a chat request through the free-only router. Raises AllProvidersFailed with every attempt.
    `avoid` holds (provider, model) pairs to skip, e.g. a model whose answer just came back broken."""
    timeout = timeout or float(get_setting("request_timeout_s", 120))
    cands = eligible_models("text")
    if avoid:
        cands = [pm for pm in cands if (pm[0]["id"], pm[1]["model_id"]) not in avoid] or cands
    cands = [pm for pm in cands if not quota.resting(pm[0]["id"], pm[1]["model_id"])] or cands
    if is_writing(req.purpose):  # the words people hear: the strongest free writers first (2026-12-12)
        cands.sort(key=lambda pm: (_small(pm[1]["model_id"]),
                                   WRITER_ORDER.index(pm[0]["id"]) if pm[0]["id"] in WRITER_ORDER else len(WRITER_ORDER)))
    if prefer:
        cands.sort(key=lambda pm: 0 if pm[0]["id"] == prefer else 1)
    attempts: list[dict] = []
    if not cands:
        raise AllProvidersFailed("No verified-free text model is configured. Add a key and verify a free model in Settings.", attempts)
    dead_providers: set[str] = set()
    for p, m in cands:
        pid, mid = p["id"], m["model_id"]
        if pid in dead_providers:
            continue
        payload = {"messages": req.messages, "max_tokens": req.max_tokens, "temperature": req.temperature, "json": req.json_mode}
        key = quota.cache_key(pid, mid, payload)
        if req.use_cache:
            hit = quota.cache_get(key)
            if hit:
                quota.record(pid, mid, True, 200, purpose=req.purpose, cached=True)
                return ChatResult(hit["text"], pid, mid, hit.get("tokens_in", 0), hit.get("tokens_out", 0), 0.0, 0, True, attempts)
        prov = PROVIDERS[pid]
        est = prov.estimate_neurons(m, req) if pid == "cloudflare" else 0.0
        try:
            quota.check_allowed(pid, est)
        except QuotaExhausted as e:
            attempts.append({"provider": pid, "model": mid, **e.to_dict()})
            dead_providers.add(pid)
            continue
        except RateLimited as e:
            attempts.append({"provider": pid, "model": mid, **e.to_dict()})
            continue
        sem = quota.semaphore(pid)
        if not sem.acquire(timeout=timeout):
            attempts.append({"provider": pid, "model": mid, "code": "busy", "message": "concurrency limit"})
            continue
        try:
            res = prov.chat(m, req, min(timeout, NVIDIA_TIMEOUT_S) if pid == "nvidia" else timeout)
        except ProviderError as e:
            quota.record(pid, mid, False, e.status, purpose=req.purpose, error=str(e))
            attempts.append({"provider": pid, "model": mid, **e.to_dict()})
            log.warning("provider attempt failed", extra={"provider": pid, "model": mid, "code": e.code})
            if isinstance(e, PaymentRequired):
                _demote(m["id"], "Provider answered 'payment required' - re-verify before use.")
                continue
            if isinstance(e, ModelUnavailable):
                _mark_unavailable(m["id"], str(e)[:300])
                continue
            if isinstance(e, (AuthError, QuotaExhausted, NotConfigured)):
                dead_providers.add(pid)
                continue
            if e.recoverable:
                continue
            continue
        finally:
            sem.release()
        quota.record(pid, mid, True, 200, res.tokens_in, res.tokens_out, res.neurons, res.latency_ms, req.purpose)
        if req.use_cache:
            quota.cache_put(key, pid, mid, {"text": res.text, "tokens_in": res.tokens_in, "tokens_out": res.tokens_out})
        res.attempts = attempts + res.attempts
        return res
    msgs = "; ".join(f"{a['provider']}/{a['model']}: {a.get('message', a.get('code'))}" for a in attempts)
    raise AllProvidersFailed(f"All free providers failed or are exhausted. Nothing was generated. ({msgs})", attempts)


def _mark_unavailable(model_pk: int, note: str) -> None:
    """The provider says the model is gone (404/410): stop routing to it until a sync lists it again."""
    with session_scope() as s:
        m = s.get(ProviderModel, model_pk)
        if m is not None:
            m.available = False
            m.pricing_note = f"Provider reported the model unavailable: {note}"


def _demote(model_pk: int, note: str) -> None:
    with session_scope() as s:
        m = s.get(ProviderModel, model_pk)
        if m:
            m.status = "UNKNOWN"
            m.pricing_note = note
    log_activity("provider", f"Model demoted to UNKNOWN: {note}")


def usage_summary() -> dict:
    return {pid: quota.status(pid) for pid in ("nvidia", "openrouter", "cloudflare", "gemini")} | {"history": quota.history()}


def verified_now() -> str:
    return datetime.now(timezone.utc).isoformat()
