"""FREE_ONLY_MODE enforcement. Every provider call passes through `check()` first.

A model is usable only when ALL of these hold:
  * FREE_ONLY_MODE is on (it cannot be turned off) and the model's status is VERIFIED_FREE or
    FREE_WITH_LIMITS - UNKNOWN, PAID and DISABLED are blocked;
  * the free status was verified within VERIFICATION_MAX_AGE_DAYS (stale -> blocked until re-verified);
  * the model is not on a provider's paid-only list;
  * Cloudflare models have a known Neuron rate (so the daily allocation can be enforced);
  * the provider is enabled.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..config.settings import FREE_ONLY_MODE, VERIFICATION_MAX_AGE_DAYS
from .model_catalog import CLOUDFLARE_PAID_ONLY

USABLE = {"VERIFIED_FREE", "FREE_WITH_LIMITS"}
ALL_STATES = ["VERIFIED_FREE", "FREE_WITH_LIMITS", "PAID", "UNKNOWN", "DISABLED"]


@dataclass
class Eligibility:
    ok: bool
    reason: str
    code: str = "ok"

    def to_dict(self) -> dict:
        return {"ok": self.ok, "reason": self.reason, "code": self.code}


def _as_dt(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def check(model: dict, provider: dict | None = None, now: datetime | None = None) -> Eligibility:
    now = now or datetime.now(timezone.utc)
    if not FREE_ONLY_MODE:  # pragma: no cover - constant is True; guard kept for clarity
        return Eligibility(False, "Budget policy misconfigured", "policy")
    if provider is not None and not provider.get("enabled", True):
        return Eligibility(False, f"Provider {provider.get('id')} is disabled", "provider_disabled")
    status = model.get("status", "UNKNOWN")
    if status == "PAID":
        return Eligibility(False, "Paid model - blocked by FREE_ONLY_MODE", "paid")
    if status == "DISABLED":
        return Eligibility(False, "Disabled by user", "disabled")
    if status not in USABLE:
        return Eligibility(False, "Free eligibility unknown - verify before use", "unknown")
    if model.get("provider_id") == "cloudflare":
        if model.get("model_id") in CLOUDFLARE_PAID_ONLY:
            return Eligibility(False, "Cloudflare paid-billing-only model", "paid")
        nc = model.get("neuron_cost") or {}
        if not nc.get("in_per_m") or not nc.get("out_per_m"):
            return Eligibility(False, "Neuron rate unknown - cannot enforce the free allocation", "unknown_cost")
    lv = _as_dt(model.get("last_verified"))
    if lv is None:
        return Eligibility(False, "Free status has no verification date", "unverified")
    if now - lv > timedelta(days=VERIFICATION_MAX_AGE_DAYS):
        return Eligibility(False, f"Free status last verified {lv.date()} (> {VERIFICATION_MAX_AGE_DAYS} days) - re-verify", "stale")
    if model.get("available") is False:
        return Eligibility(False, "Model reported unavailable by the provider", "unavailable")
    return Eligibility(True, f"{status} (verified {lv.date()})")
