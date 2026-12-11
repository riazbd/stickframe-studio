"""Thin HTTP helper shared by providers. Keys travel only in headers; never in URLs or logs."""
from __future__ import annotations

import time

import httpx

from ..core.logging_setup import get_logger, register_secret
from .base import BadResponse, ProviderTimeout, ServerError, map_http_error

log = get_logger("providers.http")

_transport_override: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport here


def set_transport(t: httpx.BaseTransport | None) -> None:
    global _transport_override
    _transport_override = t


def client(timeout: float = 120.0) -> httpx.Client:
    kw = {"timeout": httpx.Timeout(timeout, connect=15.0), "follow_redirects": False,
          "headers": {"User-Agent": "StickFrameStudio/1.0 (local desktop app)"}}
    if _transport_override is not None:
        kw["transport"] = _transport_override
    return httpx.Client(**kw)


def request_json(method: str, url: str, headers: dict, provider: str, model: str | None = None, json_body: dict | None = None,
                 timeout: float = 120.0, params: dict | None = None) -> tuple[dict, int, int]:
    """Returns (json, status, latency_ms). Raises mapped ProviderError on failure."""
    for v in headers.values():
        if isinstance(v, str) and len(v) > 12:
            register_secret(v.replace("Bearer ", ""))
    t0 = time.perf_counter()
    try:
        with client(timeout) as c:
            r = c.request(method, url, headers=headers, json=json_body, params=params)
    except httpx.TimeoutException as e:
        raise ProviderTimeout(f"Request timed out after {timeout:.0f}s", provider=provider, model=model) from e
    except httpx.HTTPError as e:
        raise ServerError(f"Network error: {type(e).__name__}", provider=provider, model=model) from e
    latency = int((time.perf_counter() - t0) * 1000)
    if r.status_code >= 400:
        ra = r.headers.get("retry-after")
        try:
            retry_after = float(ra) if ra else None
        except ValueError:
            retry_after = None
        raise map_http_error(r.status_code, r.text, provider, model, retry_after)
    try:
        data = r.json()
    except ValueError as e:
        raise BadResponse("Provider returned non-JSON response", status=r.status_code, provider=provider, model=model) from e
    return data, r.status_code, latency
