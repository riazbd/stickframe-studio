"""Local quota enforcement, usage tracking and the response cache.

Limits come from settings (<provider>_limits). Daily counters reset at 00:00 UTC (matching the
providers' own resets). Cached responses do not count against limits.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from ..core.ids import sha256_json, utcnow
from ..database.db import session_scope
from ..database.models import ProviderCache, ProviderUsage
from ..database.repo import get_setting
from .base import QuotaExhausted, RateLimited

_sems: dict[str, threading.BoundedSemaphore] = {}
_sem_lock = threading.Lock()


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def limits(provider_id: str) -> dict:
    return dict(get_setting(f"{provider_id}_limits", {}) or {})


def semaphore(provider_id: str) -> threading.BoundedSemaphore:
    with _sem_lock:
        if provider_id not in _sems:
            n = int(limits(provider_id).get("concurrency", 1) or 1)
            _sems[provider_id] = threading.BoundedSemaphore(max(1, n))
        return _sems[provider_id]


def usage_today(provider_id: str) -> dict:
    with session_scope() as s:
        row = s.execute(select(func.count(ProviderUsage.id), func.coalesce(func.sum(ProviderUsage.neurons), 0.0),
                               func.coalesce(func.sum(ProviderUsage.tokens_in), 0), func.coalesce(func.sum(ProviderUsage.tokens_out), 0))
                        .where(ProviderUsage.provider_id == provider_id, ProviderUsage.day == today(),
                               ProviderUsage.cached.is_(False))).one()
        ok = s.execute(select(func.count(ProviderUsage.id)).where(ProviderUsage.provider_id == provider_id,
                                                               ProviderUsage.day == today(), ProviderUsage.ok.is_(True),
                                                               ProviderUsage.cached.is_(False))).scalar_one()
        since = utcnow() - timedelta(seconds=60)
        last_min = s.execute(select(func.count(ProviderUsage.id)).where(ProviderUsage.provider_id == provider_id,
                                                                     ProviderUsage.ts >= since,
                                                                     ProviderUsage.cached.is_(False))).scalar_one()
    return {"requests": int(row[0]), "successful": int(ok), "neurons": float(row[1]), "tokens_in": int(row[2]),
            "tokens_out": int(row[3]), "last_minute": int(last_min), "day": today()}


def status(provider_id: str) -> dict:
    lim = limits(provider_id)
    use = usage_today(provider_id)
    out = {"limits": lim, "usage": use}
    if "requests_per_day" in lim:
        out["requests_remaining"] = max(0, int(lim["requests_per_day"]) - use["requests"])
    if "neurons_per_day" in lim:
        out["neurons_remaining"] = max(0.0, float(lim["neurons_per_day"]) - use["neurons"])
    return out


def check_allowed(provider_id: str, est_neurons: float = 0.0) -> None:
    lim = limits(provider_id)
    use = usage_today(provider_id)
    rpd = lim.get("requests_per_day")
    if rpd is not None and use["requests"] >= int(rpd):
        raise QuotaExhausted(f"Local daily request limit reached ({use['requests']}/{rpd}). Resets 00:00 UTC.", provider=provider_id)
    npd = lim.get("neurons_per_day")
    if npd is not None and use["neurons"] + est_neurons > float(npd):
        raise QuotaExhausted(f"Local daily Neuron ceiling would be exceeded ({use['neurons']:.0f}+{est_neurons:.0f} > {npd}). "
                             "Resets 00:00 UTC.", provider=provider_id)
    rpm = lim.get("requests_per_minute")
    if rpm is not None and use["last_minute"] >= int(rpm):
        raise RateLimited(f"Local per-minute limit reached ({rpm}/min)", retry_after=20, provider=provider_id)


def record(provider_id: str, model_id: str, ok: bool, status_code: int | None = None, tokens_in: int = 0, tokens_out: int = 0,
           neurons: float = 0.0, latency_ms: int = 0, purpose: str | None = None, error: str | None = None, cached: bool = False) -> None:
    with session_scope() as s:
        s.add(ProviderUsage(provider_id=provider_id, model_id=model_id, day=today(), ok=ok, status_code=status_code,
                            tokens_in=tokens_in, tokens_out=tokens_out, neurons=neurons, latency_ms=latency_ms,
                            purpose=purpose, error=(error or "")[:500] or None, cached=cached))


def history(days: int = 14) -> list[dict]:
    start = (datetime.now(timezone.utc) - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    with session_scope() as s:
        rows = s.execute(select(ProviderUsage.day, ProviderUsage.provider_id, func.count(ProviderUsage.id),
                                func.sum(ProviderUsage.neurons))
                         .where(ProviderUsage.day >= start, ProviderUsage.cached.is_(False))
                         .group_by(ProviderUsage.day, ProviderUsage.provider_id)).all()
    return [{"day": r[0], "provider": r[1], "requests": int(r[2]), "neurons": float(r[3] or 0)} for r in rows]


# ------------------------------------------------------------------------- cache
CACHE_TTL_DAYS = 14


def cache_key(provider_id: str, model_id: str, payload: dict) -> str:
    return sha256_json({"p": provider_id, "m": model_id, "x": payload})


def cache_get(key: str) -> dict | None:
    with session_scope() as s:
        row = s.get(ProviderCache, key)
        if row is None:
            return None
        created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - created > timedelta(days=CACHE_TTL_DAYS):
            s.delete(row)
            return None
        return dict(row.response)


def cache_put(key: str, provider_id: str, model_id: str, response: dict) -> None:
    with session_scope() as s:
        row = s.get(ProviderCache, key)
        if row is None:
            s.add(ProviderCache(key=key, provider_id=provider_id, model_id=model_id, response=response))
        else:
            row.response = response
            row.created_at = utcnow()
