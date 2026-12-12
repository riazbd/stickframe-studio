"""Money guard for the Modal painter. StickFrame must never cause a charge: Modal paintings are paid from the
owner's monthly free credit ($30). The studio project was retired on 2026-12-11, so StickFrame may use nearly all of it.

Two limits, both checked before a batch starts:
  - StickFrame's own Modal spend this month (local ledger) + the batch estimate <= painter.modal_cap_usd_month.
  - The whole workspace's metered cost this cycle (Modal billing summary) + estimate <= painter.workspace_ceiling_usd,
    which stays below the $30 free credit.
If Modal's billing cannot be read, Modal is not used (the caller falls back to Cloudflare or procedural).
"""
from __future__ import annotations

from datetime import datetime, timezone

from ..database.repo import get_setting, set_setting

# Modal list prices (USD/hour), read with `modal billing rates` on 2026-12-11. CPU and memory for the container are
# small; RATE_OVERHEAD covers them with margin.
GPU_RATE = {"L40S": 1.99, "A10G": 1.10, "L4": 0.80, "A100": 2.69, "H100": 4.29, "H200": 4.99, "B200": 7.49, "T4": 0.59}
RATE_OVERHEAD = 0.15
COLD_START_S = 110.0     # container start + model load from the volume, measured 74 s with a first download
# Per model: (cold start incl. load and first-picture warm-up, seconds per 1152x2048 picture)
MODEL_TIMES = {"qwen": (110.0, 7.0), "h3": (160.0, 11.0)}
PER_IMAGE_S = 7.0        # Qwen-Image-2.1 Lightning, 4 steps + tiled VAE on an L40S: 6.6 s at 1152x2048 (live 2026-12-11)
IDLE_S = 20.0            # scaledown window after the batch


class BudgetRefused(Exception):
    pass


def month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


SETTINGS_REV = 3
PAINTERS = ("kaggle", "cloudflare", "modal")
DEFAULT_ORDER = ("kaggle", "cloudflare", "modal")


def settings() -> dict:
    cfg = dict(get_setting("painter", {}) or {})
    if int(cfg.get("rev", 0)) < SETTINGS_REV:
        # 2026-12-12: MiniMax-H3 painted every place as a corridor under a night sky, bedrooms included, while
        # Cloudflare's free flux painted proper rooms from the same prompt. The free painter goes first; Modal is
        # the fallback once its daily images run out (~38 fit in the free neurons).
        if cfg.get("order", ["modal", "cloudflare"]) == ["modal", "cloudflare"]:
            cfg["order"] = ["cloudflare", "modal"]
        if int(cfg.get("cloudflare_images_per_day", 20)) <= 20:
            cfg["cloudflare_images_per_day"] = 36
        # 2026-12-12 (rev 3): the free Kaggle GPU (SDXL-Lightning, ~5 s a picture, 30 GPU hours a week) paints first,
        # so the daily Cloudflare allowance and the Modal credit are only the fallbacks.
        if int(cfg.get("rev", 0)) < 3:
            order = [x for x in cfg.get("order", list(DEFAULT_ORDER)) if x in PAINTERS]
            cfg["order"] = ["kaggle"] + [x for x in order if x != "kaggle"]
        cfg["rev"] = SETTINGS_REV
        try:
            from ..database.repo import set_setting
            set_setting("painter", cfg)
        except Exception:  # noqa: BLE001 - a read never fails on the upgrade
            pass
    return cfg


def rate(gpu: str) -> float:
    return GPU_RATE.get(gpu, 3.95) + RATE_OVERHEAD


def estimate_usd(n_images: int, gpu: str = "L40S", warm: bool = False, model: str | None = None) -> float:
    cold, per = MODEL_TIMES.get(model or "", (COLD_START_S, PER_IMAGE_S))
    secs = (0.0 if warm else cold) + n_images * per + IDLE_S
    return round(secs / 3600.0 * rate(gpu), 4)


def ledger() -> dict:
    return dict(get_setting("painter_ledger", {}) or {})


def spent_this_month() -> float:
    return float(ledger().get(month_key(), 0.0))


def record_spend(usd: float, model: str | None = None) -> None:
    led = ledger()
    k = month_key()
    led[k] = round(float(led.get(k, 0.0)) + max(0.0, float(usd)), 4)
    if model:
        mk = f"{k}:{model}"
        led[mk] = round(float(led.get(mk, 0.0)) + max(0.0, float(usd)), 4)
    set_setting("painter_ledger", led)


def spent_on(model: str) -> float:
    return float(ledger().get(f"{month_key()}:{model}", 0.0))


def best_model(n_images: int) -> list[str]:
    """Models to try, best first. MiniMax-H3 while its own monthly share lasts (it costs ~5x Qwen per video), then
    Qwen-Image-2.1. painter.h3_cap_usd_month = 0 turns H3 off."""
    cap = float(settings().get("h3_cap_usd_month", 18.0))
    if spent_on("h3") + estimate_usd(n_images, "H200", model="h3") <= cap:
        return ["h3", "qwen"]
    return ["qwen"]


def check(estimate: float, workspace_metered: float | None) -> None:
    cfg = settings()
    cap = float(cfg.get("modal_cap_usd_month", 26.0))
    ceiling = float(cfg.get("workspace_ceiling_usd", 28.0))
    mine = spent_this_month()
    if mine + estimate > cap:
        raise BudgetRefused(f"StickFrame's Modal limit for this month would be passed (${mine:.2f} used + "
                            f"${estimate:.2f} > ${cap:.2f}).")
    if workspace_metered is None:
        raise BudgetRefused("Modal's billing could not be read, so Modal is not used for this batch.")
    if workspace_metered + estimate > ceiling:
        raise BudgetRefused(f"The Modal workspace is close to its free credit (${workspace_metered:.2f} used this cycle + "
                            f"${estimate:.2f} > ${ceiling:.2f}).")
