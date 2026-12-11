"""Fallback painter: Cloudflare Workers AI `@cf/black-forest-labs/flux-1-schnell`, paid from the free daily neurons.

Live-measured 2026-12-09: ~4 s and 249.6 neurons per 1024x1024 image at 6 steps. The model only makes 1024x1024
pictures (width/height are rejected), so portrait or landscape frames are cropped from the square.
"""
from __future__ import annotations

import base64
import io

from PIL import Image

from ..providers import http, quota
from ..providers.model_catalog import CLOUDFLARE_BASE
from ..providers.text_providers import PROVIDERS
from .budget import settings

MODEL = "@cf/black-forest-labs/flux-1-schnell"
EST_NEURONS = 260.0
STEPS = 6


def configured() -> bool:
    from ..core import secrets
    try:
        return PROVIDERS["cloudflare"].auth_mode() != "none" and bool(secrets.get_secret("CLOUDFLARE_ACCOUNT_ID"))
    except Exception:  # noqa: BLE001
        return False


def images_today() -> int:
    from sqlalchemy import func, select
    from ..database.db import session_scope
    from ..database.models import ProviderUsage
    with session_scope() as s:
        return int(s.execute(select(func.count(ProviderUsage.id)).where(
            ProviderUsage.provider_id == "cloudflare", ProviderUsage.model_id == MODEL, ProviderUsage.day == quota.today(),
            ProviderUsage.ok.is_(True))).scalar_one())


def paint(prompt: str, seed: int | None = None, timeout: float = 120.0) -> tuple[Image.Image, float]:
    """Returns (1024x1024 RGB image, neurons used). Raises ProviderError / QuotaExhausted.
    The endpoint accepts only prompt and steps (live check 2026-12-10: `seed` and `width`/`height` are rejected with
    HTTP 400), so a Cloudflare repaint is a new picture each time; `seed` is kept for the record only."""
    from ..providers.base import QuotaExhausted
    cap = int(settings().get("cloudflare_images_per_day", 20))
    if images_today() >= cap:
        raise QuotaExhausted(f"Cloudflare painting limit for today reached ({cap}).", provider="cloudflare")
    quota.check_allowed("cloudflare", EST_NEURONS)
    prov = PROVIDERS["cloudflare"]
    url = f"{CLOUDFLARE_BASE}/accounts/{prov._acct()}/ai/run/{MODEL}"
    try:
        data, status, lat = http.request_json("POST", url, prov._headers(), "cloudflare", MODEL,
                                              {"prompt": prompt[:2000], "steps": STEPS},
                                              timeout)
    except Exception as e:
        quota.record("cloudflare", MODEL, False, getattr(e, "status", None), purpose="painting", error=str(e)[:300])
        raise
    res = data.get("result") or {}
    neurons = float(((res.get("usage") or {}).get("neurons")) or EST_NEURONS)
    quota.record("cloudflare", MODEL, True, status, neurons=neurons, latency_ms=lat, purpose="painting")
    img = Image.open(io.BytesIO(base64.b64decode(res["image"]))).convert("RGB")
    return img, neurons
