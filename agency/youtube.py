"""YouTube Data + Analytics API for the owner's channel. OAuth refresh token and API key come from the keyring."""
from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

from . import vault

API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
_tok: dict = {}


class YouTubeError(RuntimeError):
    pass


def _token() -> str:
    if _tok.get("exp", 0) > time.time() + 60:
        return _tok["t"]
    d = vault.youtube_oauth()
    if not d:
        raise YouTubeError("YouTube is not connected (no YOUTUBE_OAUTH in the keyring).")
    r = httpx.post(d["token_uri"], data={"client_id": d["client_id"], "client_secret": d["client_secret"],
                                         "refresh_token": d["refresh_token"], "grant_type": "refresh_token"}, timeout=60)
    if r.status_code != 200:
        raise YouTubeError(f"YouTube sign-in refresh failed ({r.status_code}); the owner must sign in again.")
    j = r.json()
    _tok.update(t=j["access_token"], exp=time.time() + j.get("expires_in", 3600))
    return _tok["t"]


def _req(method: str, url: str, *, params=None, body=None, auth=True, tries=5, **kw) -> dict:
    for attempt in range(tries):
        headers = kw.pop("headers", {}) or {}
        if auth:
            headers["Authorization"] = "Bearer " + _token()
        try:
            r = httpx.request(method, url, params=params, json=body, headers=headers, timeout=120, **kw)
        except httpx.HTTPError as e:
            if attempt < tries - 1:
                time.sleep(5 * 2 ** attempt)
                continue
            raise YouTubeError(f"network: {e}") from e
        if r.status_code in (500, 502, 503, 504) and attempt < tries - 1:
            time.sleep(5 * 2 ** attempt)
            continue
        if r.status_code >= 400:
            raise YouTubeError(f"YouTube {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else {}
    raise YouTubeError("unreachable")


def api(method: str, path: str, params=None, body=None) -> dict:
    return _req(method, f"{API}/{path}", params=params, body=body)


def public(path: str, params: dict) -> dict:
    """Public data with the API key (research; no channel access)."""
    key = vault.get("YOUTUBE_API_KEY")
    if not key:
        return api("GET", path, params)
    # The key is sent as a header, never in the URL.
    return _req("GET", f"{API}/{path}", params=params, auth=False, headers={"X-Goog-Api-Key": key})


def channel() -> dict:
    it = api("GET", "channels", {"part": "snippet,statistics,contentDetails,brandingSettings", "mine": "true"})["items"][0]
    return it


def upload(video: Path, title: str, description: str, tags: list[str], publish_at: float | None,
           category: str = "27", synthetic: bool = True) -> str:
    """Resumable upload. With publish_at the video is private and goes public at that time (YouTube schedules it)."""
    status = {"privacyStatus": "private" if publish_at else "public", "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": synthetic, "embeddable": True}
    if publish_at:
        status["publishAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(publish_at))
    meta = {"snippet": {"title": title[:100], "description": description[:4900], "tags": tags, "categoryId": category,
                        "defaultLanguage": "en", "defaultAudioLanguage": "en"}, "status": status}
    size = video.stat().st_size
    r = httpx.post(UPLOAD, params={"uploadType": "resumable", "part": "snippet,status"}, json=meta, timeout=60,
                   headers={"Authorization": "Bearer " + _token(), "X-Upload-Content-Type": "video/mp4",
                            "X-Upload-Content-Length": str(size)})
    if r.status_code >= 400:
        raise YouTubeError(f"upload start {r.status_code}: {r.text[:300]}")
    loc = r.headers["Location"]
    for attempt in range(5):
        try:
            with open(video, "rb") as f:
                u = httpx.put(loc, content=f.read(), timeout=1800,
                              headers={"Authorization": "Bearer " + _token(), "Content-Type": "video/mp4"})
            if u.status_code in (200, 201):
                return u.json()["id"]
            if u.status_code < 500:
                raise YouTubeError(f"upload {u.status_code}: {u.text[:300]}")
        except httpx.HTTPError:
            pass
        time.sleep(10 * 2 ** attempt)
    raise YouTubeError("upload failed after retries")


def set_thumbnail(video_id: str, image: Path) -> bool:
    try:
        r = httpx.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set", params={"videoId": video_id},
                       content=image.read_bytes(), timeout=120,
                       headers={"Authorization": "Bearer " + _token(), "Content-Type": "image/png"})
        return r.status_code < 400
    except httpx.HTTPError:
        return False


def comment(video_id: str, text: str) -> None:
    api("POST", "commentThreads?part=snippet", body={"snippet": {"videoId": video_id,
                                                                  "topLevelComment": {"snippet": {"textOriginal": text}}}})


def video_stats(ids: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(ids), 50):
        for it in api("GET", "videos", {"part": "statistics,status", "id": ",".join(ids[i:i + 50])}).get("items", []):
            s = it["statistics"]
            out[it["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                             "comments": int(s.get("commentCount", 0)), "privacy": it["status"]["privacyStatus"]}
    return out


def analytics(ids: list[str], start: str) -> dict[str, dict]:
    """Per-video retention and growth from YouTube Analytics (may lag ~2 days)."""
    if not ids:
        return {}
    out = {}
    for i in range(0, len(ids), 200):
        try:
            r = _req("GET", ANALYTICS, params={
                "ids": "channel==MINE", "startDate": start, "endDate": time.strftime("%Y-%m-%d"), "dimensions": "video",
                "metrics": "views,engagedViews,averageViewPercentage,averageViewDuration,subscribersGained",
                "filters": "video==" + ",".join(ids[i:i + 200]), "maxResults": 200})
        except YouTubeError:
            r = _req("GET", ANALYTICS, params={
                "ids": "channel==MINE", "startDate": start, "endDate": time.strftime("%Y-%m-%d"), "dimensions": "video",
                "metrics": "views,averageViewPercentage,averageViewDuration,subscribersGained",
                "filters": "video==" + ",".join(ids[i:i + 200]), "maxResults": 200})
        cols = [h["name"] for h in r.get("columnHeaders", [])]
        for row in r.get("rows", []) or []:
            d = dict(zip(cols, row))
            out[d["video"]] = {"avg_pct": float(d.get("averageViewPercentage", 0)), "avg_sec": float(d.get("averageViewDuration", 0)),
                               "subs": int(d.get("subscribersGained", 0)), "engaged": int(d.get("engagedViews", 0) or 0)}
    return out


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)[:500]
