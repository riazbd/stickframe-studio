"""Provider contracts and the error taxonomy the router relies on.

Recoverable errors (the router may try the next *verified-free* model): rate limits, timeouts,
5xx, temporary model unavailability. Non-recoverable errors stop that provider: bad/missing
credentials, payment required, local or remote quota exhausted, blocked by budget policy.
"""
from __future__ import annotations

from dataclasses import dataclass, field


class ProviderError(Exception):
    recoverable = False
    code = "provider_error"

    def __init__(self, message: str, status: int | None = None, provider: str | None = None, model: str | None = None):
        super().__init__(message)
        self.status = status
        self.provider = provider
        self.model = model

    def to_dict(self) -> dict:
        return {"code": self.code, "message": str(self), "status": self.status, "provider": self.provider,
                "model": self.model, "recoverable": self.recoverable}


class NotConfigured(ProviderError):
    code = "not_configured"


class AuthError(ProviderError):
    code = "auth_error"


class PaymentRequired(ProviderError):
    code = "payment_required"


class QuotaExhausted(ProviderError):
    code = "quota_exhausted"


class BlockedByPolicy(ProviderError):
    code = "blocked_by_policy"


class RateLimited(ProviderError):
    recoverable = True
    code = "rate_limited"

    def __init__(self, message: str, retry_after: float | None = None, **kw):
        super().__init__(message, **kw)
        self.retry_after = retry_after


class ProviderTimeout(ProviderError):
    recoverable = True
    code = "timeout"


class ServerError(ProviderError):
    recoverable = True
    code = "server_error"


class ModelUnavailable(ProviderError):
    recoverable = True
    code = "model_unavailable"


class BadResponse(ProviderError):
    recoverable = True
    code = "bad_response"


@dataclass
class ChatRequest:
    messages: list[dict]
    max_tokens: int = 1200
    temperature: float = 0.7
    json_mode: bool = False
    purpose: str = "general"
    use_cache: bool = True


@dataclass
class ChatResult:
    text: str
    provider: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    neurons: float = 0.0
    latency_ms: int = 0
    cached: bool = False
    attempts: list[dict] = field(default_factory=list)

    @property
    def source(self) -> str:
        return f"ai:{self.provider}/{self.model}"


def map_http_error(status: int, body: str, provider: str, model: str | None, retry_after: float | None = None) -> ProviderError:
    low = (body or "").lower()
    kw = {"status": status, "provider": provider, "model": model}
    snippet = (body or "")[:300]
    if status in (401, 403):
        if "credit" in low or "billing" in low or "payment" in low:
            return PaymentRequired(f"Provider requires payment: {snippet}", **kw)
        return AuthError(f"Authentication failed ({status}). Check the stored key.", **kw)
    if status == 402:
        return PaymentRequired("Payment required (insufficient credits / paid-only model). Stopped; no paid fallback.", **kw)
    if status == 429:
        if any(w in low for w in ("daily", "per day", "quota", "exceeded your current quota", "free-models-per-day", "neurons")):
            return QuotaExhausted(f"Free quota exhausted: {snippet}", **kw)
        return RateLimited(f"Rate limited: {snippet}", retry_after=retry_after, **kw)
    if status in (404, 410):
        return ModelUnavailable(f"Model not found or no longer available: {snippet}", **kw)
    if status == 400 and ("model" in low and ("not" in low or "invalid" in low or "unknown" in low)):
        return ModelUnavailable(f"Model rejected: {snippet}", **kw)
    if status in (408, 504):
        return ProviderTimeout(f"Upstream timeout ({status})", **kw)
    if status >= 500:
        return ServerError(f"Server error {status}: {snippet}", **kw)
    return ProviderError(f"HTTP {status}: {snippet}", **kw)
