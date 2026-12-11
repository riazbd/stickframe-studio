"""Budget policy: only verified-free, recently verified models are ever eligible."""
from datetime import datetime, timedelta, timezone

from backend.providers.eligibility import check

PROV = {"id": "openrouter", "enabled": True}
NOW = datetime(2026, 12, 9, tzinfo=timezone.utc)


def model(**kw):
    base = {"model_id": "x/y:free", "provider_id": "openrouter", "status": "FREE_WITH_LIMITS", "available": True,
            "last_verified": "2026-12-01T00:00:00", "neuron_cost": {}, "pricing_source": "test"}
    base.update(kw)
    return base


def test_free_and_fresh_is_ok():
    assert check(model(), PROV, NOW).ok


def test_paid_unknown_disabled_blocked():
    for st in ("PAID", "UNKNOWN", "DISABLED"):
        assert not check(model(status=st), PROV, NOW).ok


def test_stale_verification_blocked():
    old = (NOW - timedelta(days=45)).isoformat()
    assert not check(model(last_verified=old), PROV, NOW).ok


def test_never_verified_blocked():
    assert not check(model(last_verified=None), PROV, NOW).ok


def test_cloudflare_needs_neuron_rate():
    cf = {"id": "cloudflare", "enabled": True}
    assert not check(model(provider_id="cloudflare", model_id="@cf/x", neuron_cost={}), cf, NOW).ok
    assert check(model(provider_id="cloudflare", model_id="@cf/x", neuron_cost={"in_per_m": 1, "out_per_m": 1}), cf, NOW).ok


def test_disabled_provider_blocks_models():
    assert not check(model(), {"id": "openrouter", "enabled": False}, NOW).ok
