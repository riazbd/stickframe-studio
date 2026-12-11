"""Analytics: manual records and YouTube Studio CSV import (no API access, no scraping)."""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict

from sqlalchemy import select

from ..core.ids import iso, new_id
from ..database.db import session_scope
from ..database.models import AnalyticsRecord

METRIC_ALIASES = {
    "views": ["views"], "watch_time_hours": ["watch time (hours)", "watch time hours"],
    "avg_view_duration_s": ["average view duration"], "avg_percentage_viewed": ["average percentage viewed (%)", "average percentage viewed"],
    "impressions": ["impressions"], "ctr_percent": ["impressions click-through rate (%)", "click-through rate (%)"],
    "subscribers": ["subscribers", "subscribers gained"], "likes": ["likes"], "comments": ["comments added", "comments"],
    "shares": ["shares"], "stayed_to_watch_percent": ["stayed to watch (%)", "viewed vs. swiped away (%)"],
}


def _num(v: str) -> float | None:
    if v is None:
        return None
    v = str(v).strip().replace(",", "")
    if not v or v in ("-", "--"):
        return None
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2})", v) or re.fullmatch(r"(\d+):(\d{2})", v)
    if m:
        parts = [int(x) for x in m.groups()]
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2]) if len(parts) == 3 else float(parts[0] * 60 + parts[1])
    try:
        return float(v.rstrip("%"))
    except ValueError:
        return None


def rec_dict(r: AnalyticsRecord) -> dict:
    return {"id": r.id, "project_id": r.project_id, "video_title": r.video_title, "video_id": r.video_id, "format": r.format,
            "published_on": r.published_on, "topic": r.topic, "hook": r.hook, "pillar": r.pillar, "style_id": r.style_id,
            "metrics": r.metrics or {}, "source": r.source, "created_at": iso(r.created_at)}


def add_record(data: dict) -> dict:
    metrics = {k: _num(v) if not isinstance(v, (int, float)) else float(v) for k, v in (data.get("metrics") or {}).items()
               if k in METRIC_ALIASES}
    with session_scope() as s:
        r = AnalyticsRecord(id=new_id("ana"), project_id=data.get("project_id"), video_title=str(data.get("video_title", ""))[:300] or "Untitled",
                            video_id=data.get("video_id"), format=data.get("format") or "short", published_on=data.get("published_on"),
                            topic=data.get("topic"), hook=data.get("hook"), pillar=data.get("pillar"), style_id=data.get("style_id"),
                            metrics=metrics, source="manual")
        s.add(r)
        s.flush()
        return rec_dict(r)


def import_csv(text: str, defaults: dict | None = None) -> dict:
    defaults = defaults or {}
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        raise ValueError("Empty CSV")
    header = [h.strip().lower() for h in rows[0]]

    def col(names):
        for n in names:
            if n in header:
                return header.index(n)
        return None
    c_title = col(["video title", "title"])
    c_id = col(["content", "video", "video id"])
    c_pub = col(["video publish time", "publish time", "published"])
    if c_title is None:
        raise ValueError("CSV needs a 'Video title' column (YouTube Studio > Analytics > Advanced mode > Export > CSV)")
    mcols = {k: col(v) for k, v in METRIC_ALIASES.items()}
    added, skipped = 0, 0
    with session_scope() as s:
        for row in rows[1:]:
            if len(row) <= c_title or not row[c_title].strip() or row[c_title].strip().lower() == "total":
                skipped += 1
                continue
            metrics = {k: _num(row[i]) for k, i in mcols.items() if i is not None and i < len(row)}
            vid = row[c_id].strip() if c_id is not None and c_id < len(row) else None
            existing = s.execute(select(AnalyticsRecord).where(AnalyticsRecord.video_id == vid)).scalar_one_or_none() if vid else None
            if existing:
                existing.metrics = {**(existing.metrics or {}), **{k: v for k, v in metrics.items() if v is not None}}
                added += 1
                continue
            s.add(AnalyticsRecord(id=new_id("ana"), project_id=defaults.get("project_id"), video_title=row[c_title].strip()[:300],
                                  video_id=vid, format=defaults.get("format") or "short",
                                  published_on=row[c_pub].strip()[:20] if c_pub is not None and c_pub < len(row) else None,
                                  topic=None, hook=None, pillar=defaults.get("pillar"), style_id=defaults.get("style_id"),
                                  metrics=metrics, source="csv"))
            added += 1
    return {"imported": added, "skipped": skipped, "columns": [h for h in header]}


def list_records() -> list[dict]:
    with session_scope() as s:
        return [rec_dict(r) for r in s.execute(select(AnalyticsRecord).order_by(AnalyticsRecord.created_at.desc())).scalars()]


def update_record(rid: str, data: dict) -> dict:
    with session_scope() as s:
        r = s.get(AnalyticsRecord, rid)
        if r is None:
            raise KeyError(rid)
        for k in ("project_id", "video_title", "format", "published_on", "topic", "hook", "pillar", "style_id"):
            if k in data:
                setattr(r, k, data[k])
        if "metrics" in data:
            r.metrics = {**(r.metrics or {}), **{k: _num(v) if not isinstance(v, (int, float)) else float(v)
                                                  for k, v in data["metrics"].items() if k in METRIC_ALIASES}}
        return rec_dict(r)


def delete_record(rid: str) -> None:
    with session_scope() as s:
        r = s.get(AnalyticsRecord, rid)
        if r:
            s.delete(r)


def summary() -> dict:
    recs = list_records()
    groups: dict[str, dict] = {}
    for key in ("style_id", "pillar", "format"):
        agg: dict = defaultdict(lambda: {"n": 0, "views": 0.0, "ctr": [], "avd": [], "apv": []})
        for r in recs:
            g = r.get(key) or "unknown"
            m = r["metrics"]
            a = agg[g]
            a["n"] += 1
            a["views"] += m.get("views") or 0
            for src, dst in (("ctr_percent", "ctr"), ("avg_view_duration_s", "avd"), ("avg_percentage_viewed", "apv")):
                if m.get(src) is not None:
                    a[dst].append(m[src])
        groups[key] = {g: {"videos": a["n"], "views": a["views"], "avg_views": round(a["views"] / a["n"], 1) if a["n"] else 0,
                           "avg_ctr": round(sum(a["ctr"]) / len(a["ctr"]), 2) if a["ctr"] else None,
                           "avg_view_duration_s": round(sum(a["avd"]) / len(a["avd"]), 1) if a["avd"] else None,
                           "avg_percentage_viewed": round(sum(a["apv"]) / len(a["apv"]), 1) if a["apv"] else None}
                       for g, a in agg.items()}
    top = sorted(recs, key=lambda r: -(r["metrics"].get("views") or 0))[:5]
    return {"count": len(recs), "by": groups, "top": [{"title": r["video_title"], "views": r["metrics"].get("views"),
                                                       "hook": r["hook"], "style": r["style_id"]} for r in top],
            "note": "Small samples are noisy: compare styles/pillars only after several videos each."}
