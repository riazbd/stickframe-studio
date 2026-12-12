"""Text provider adapters: Gemini (AI Studio free tier), Groq (free plan), NVIDIA NIM, OpenRouter, Cloudflare Workers AI.

Adapters only talk HTTP. Budget policy, quotas, caching and fallback live in the router.
"""
from __future__ import annotations

from ..core import secrets
from ..core.ids import utcnow
from . import http
from .base import AuthError, BadResponse, ChatRequest, ChatResult, NotConfigured, ProviderTimeout, RateLimited, ServerError
from .model_catalog import neuron_cost_from_price, CLOUDFLARE_BASE, CLOUDFLARE_PAID_ONLY, GROQ_BASE, NVIDIA_BASE, OPENROUTER_BASE, cloudflare_neurons


def reasoning_cap(answer_tokens: int) -> int:
    """Thinking-token allowance for OpenRouter reasoning models: half the answer budget, 256-1024."""
    return max(256, min(1024, answer_tokens // 2))


def _openai_body(model_id: str, req: ChatRequest) -> dict:
    body = {"model": model_id, "messages": req.messages, "max_tokens": req.max_tokens, "temperature": req.temperature,
            "stream": False}
    if req.json_mode:
        body["response_format"] = {"type": "json_object"}
    return body


def _openai_parse(data: dict, provider: str, model_id: str) -> tuple[str, int, int]:
    try:
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError) as e:
        raise BadResponse("Unexpected response shape (no choices[0].message)", provider=provider, model=model_id) from e
    if not text.strip():
        if choice.get("finish_reason") == "length":
            raise BadResponse("The model used its whole token budget on reasoning and returned no answer.",
                              provider=provider, model=model_id)
        raise BadResponse("Empty completion", provider=provider, model=model_id)
    u = data.get("usage") or {}
    return text, int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0)


class TextProvider:
    id = ""
    secret_names: tuple[str, ...] = ()

    def configured(self) -> bool:
        return all(secrets.get_secret(n) for n in self.secret_names)

    def _key(self, name: str) -> str:
        v = secrets.get_secret(name)
        if not v:
            raise NotConfigured(f"{name} is not stored. Add it on the Settings page.", provider=self.id)
        return v

    def chat(self, model: dict, req: ChatRequest, timeout: float = 120.0) -> ChatResult:  # pragma: no cover - abstract
        raise NotImplementedError

    def test_connection(self) -> dict:  # pragma: no cover - abstract
        raise NotImplementedError

    def sync_models(self) -> list[dict]:
        return []


class NvidiaProvider(TextProvider):
    id = "nvidia"
    secret_names = ("NVIDIA_API_KEY",)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key('NVIDIA_API_KEY')}", "Accept": "application/json"}

    def chat(self, model: dict, req: ChatRequest, timeout: float = 120.0) -> ChatResult:
        mid = model["model_id"]
        data, _, lat = http.request_json("POST", f"{NVIDIA_BASE}/chat/completions", self._headers(), self.id, mid,
                                         _openai_body(mid, req), timeout)
        text, ti, to = _openai_parse(data, self.id, mid)
        return ChatResult(text, self.id, mid, ti, to, 0.0, lat)

    def test_connection(self) -> dict:
        data, status, lat = http.request_json("GET", f"{NVIDIA_BASE}/models", self._headers(), self.id, timeout=30)
        ids = [m.get("id") for m in data.get("data", []) if m.get("id")]
        return {"ok": True, "status": status, "latency_ms": lat, "detail": f"Authenticated; {len(ids)} models listed.",
                "models_listed": len(ids)}

    def sync_models(self) -> list[dict]:
        data, _, _ = http.request_json("GET", f"{NVIDIA_BASE}/models", self._headers(), self.id, timeout=30)
        return [{"model_id": m["id"], "available": True} for m in data.get("data", []) if m.get("id")]


class GroqProvider(TextProvider):
    """Groq's free plan (OpenAI-compatible). Each model allows about 8,000 tokens a minute, so one request (prompt
    plus answer) is kept under that or Groq refuses it outright."""
    id = "groq"
    secret_names = ("GROQ_API_KEY",)
    TPM = 8000

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key('GROQ_API_KEY')}", "Accept": "application/json"}

    def body(self, mid: str, req: ChatRequest) -> dict:
        body = _openai_body(mid, req)
        prompt = sum(len(str(m.get("content", ""))) for m in req.messages) // 3 + 50
        body["max_tokens"] = max(256, min(int(req.max_tokens or 2048), self.TPM - 200 - prompt))
        if mid.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
            body["include_reasoning"] = False
        return body

    def chat(self, model: dict, req: ChatRequest, timeout: float = 120.0) -> ChatResult:
        mid = model["model_id"]
        data, _, lat = http.request_json("POST", f"{GROQ_BASE}/chat/completions", self._headers(), self.id, mid,
                                         self.body(mid, req), timeout)
        text, ti, to = _openai_parse(data, self.id, mid)
        return ChatResult(text, self.id, mid, ti, to, 0.0, lat)

    def test_connection(self) -> dict:
        data, status, lat = http.request_json("GET", f"{GROQ_BASE}/models", self._headers(), self.id, timeout=30)
        ids = [m.get("id") for m in data.get("data", []) if m.get("id")]
        return {"ok": True, "status": status, "latency_ms": lat, "detail": f"Authenticated; {len(ids)} models listed.",
                "models_listed": len(ids)}

    def sync_models(self) -> list[dict]:
        data, _, _ = http.request_json("GET", f"{GROQ_BASE}/models", self._headers(), self.id, timeout=30)
        return [{"model_id": m["id"], "available": True} for m in data.get("data", []) if m.get("id")]


class OpenRouterProvider(TextProvider):
    id = "openrouter"
    secret_names = ("OPENROUTER_API_KEY",)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key('OPENROUTER_API_KEY')}", "X-Title": "StickFrame Studio",
                "HTTP-Referer": "http://127.0.0.1:8765"}

    def chat(self, model: dict, req: ChatRequest, timeout: float = 120.0) -> ChatResult:
        mid = model["model_id"]
        body = _openai_body(mid, req)
        # Reasoning models spend completion tokens thinking before they answer; without a cap some free models
        # use the whole budget and return nothing. Cap the thinking and add it on top, so the answer keeps
        # req.max_tokens. Models that do not reason ignore the field.
        think = reasoning_cap(req.max_tokens)
        body["reasoning"] = {"max_tokens": think, "exclude": True}
        body["max_tokens"] = req.max_tokens + think
        body["provider"] = {"allow_fallbacks": False} if mid != "openrouter/free" else {}
        if not body["provider"]:
            body.pop("provider")
        data, _, lat = http.request_json("POST", f"{OPENROUTER_BASE}/chat/completions", self._headers(), self.id, mid, body, timeout)
        text, ti, to = _openai_parse(data, self.id, mid)
        used = data.get("model") or mid
        res = ChatResult(text, self.id, mid, ti, to, 0.0, lat)
        if used != mid:
            res.attempts.append({"routed_model": used})
        return res

    def key_info(self) -> dict:
        data, _, _ = http.request_json("GET", f"{OPENROUTER_BASE}/key", self._headers(), self.id, timeout=30)
        return data.get("data", data)

    def test_connection(self) -> dict:
        info = self.key_info()
        fr = info.get("free_model_daily_requests") or {}
        detail = "Authenticated."
        if fr:
            detail += f" Free-model requests today: {fr.get('used')}/{fr.get('limit')} (remaining {fr.get('remaining')})."
        return {"ok": True, "detail": detail, "is_free_tier": info.get("is_free_tier"),
                "free_model_daily_requests": fr, "limit_remaining": info.get("limit_remaining")}

    def sync_models(self) -> list[dict]:
        data, _, _ = http.request_json("GET", f"{OPENROUTER_BASE}/models", self._headers(), self.id, timeout=60)
        out = []
        today = utcnow().date().isoformat()
        for m in data.get("data", []):
            mid = m.get("id")
            pr = m.get("pricing") or {}
            try:
                # prompt and completion must be listed and zero; every other listed price must be zero too
                listed = {k: float(v) for k, v in pr.items() if v not in (None, "")}
                is_zero = "prompt" in listed and "completion" in listed and all(v == 0 for v in listed.values())
            except (TypeError, ValueError):
                is_zero = False
            outs = ((m.get("architecture") or {}).get("output_modalities")) or ["text"]
            is_free = is_zero and "text" in outs and (mid.endswith(":free") or mid == "openrouter/free")
            if not is_free:
                continue  # paid models are never imported
            out.append({"model_id": mid, "display_name": m.get("name"), "available": True, "status": "FREE_WITH_LIMITS",
                        "pricing_note": "pricing.prompt = pricing.completion = 0 on OpenRouter's model list",
                        "pricing_source": f"openrouter.ai/api/v1/models fetched {today}", "last_verified": today,
                        "capabilities": {"context": m.get("context_length"),
                                         "json": "response_format" in (m.get("supported_parameters") or [])}})
        return out


class CloudflareProvider(TextProvider):
    id = "cloudflare"
    secret_names = ("CLOUDFLARE_ACCOUNT_ID",)

    def configured(self) -> bool:
        has_acct = bool(secrets.get_secret("CLOUDFLARE_ACCOUNT_ID"))
        token = bool(secrets.get_secret("CLOUDFLARE_API_TOKEN"))
        legacy = bool(secrets.get_secret("CLOUDFLARE_GLOBAL_API_KEY") and secrets.get_secret("CLOUDFLARE_EMAIL"))
        return has_acct and (token or legacy)

    def auth_mode(self) -> str:
        if secrets.get_secret("CLOUDFLARE_API_TOKEN"):
            return "api_token"
        if secrets.get_secret("CLOUDFLARE_GLOBAL_API_KEY") and secrets.get_secret("CLOUDFLARE_EMAIL"):
            return "global_api_key"
        return "none"

    def _headers(self) -> dict:
        mode = self.auth_mode()
        if mode == "api_token":
            return {"Authorization": f"Bearer {self._key('CLOUDFLARE_API_TOKEN')}"}
        if mode == "global_api_key":
            # Legacy Global API Key: full-account credential, sent as X-Auth-Key + X-Auth-Email (never Bearer).
            return {"X-Auth-Key": self._key("CLOUDFLARE_GLOBAL_API_KEY"), "X-Auth-Email": self._key("CLOUDFLARE_EMAIL")}
        raise NotConfigured("Store a Cloudflare API token (recommended) or Global API Key + email.", provider=self.id)

    def _acct(self) -> str:
        return self._key("CLOUDFLARE_ACCOUNT_ID")

    def estimate_neurons(self, model: dict, req: ChatRequest) -> float:
        chars = sum(len(str(m.get("content", ""))) for m in req.messages)
        est = cloudflare_neurons(model, int(chars / 3.6) + 20, req.max_tokens)
        return float(est or 0.0)

    def chat(self, model: dict, req: ChatRequest, timeout: float = 120.0) -> ChatResult:
        mid = model["model_id"]
        if mid in CLOUDFLARE_PAID_ONLY:
            from .base import BlockedByPolicy
            raise BlockedByPolicy("Paid-billing-only Cloudflare model", provider=self.id, model=mid)
        body = {"messages": req.messages, "max_tokens": req.max_tokens, "temperature": req.temperature}
        if req.json_mode and model.get("capabilities", {}).get("json"):
            body["response_format"] = {"type": "json_object"}
        data, _, lat = http.request_json("POST", f"{CLOUDFLARE_BASE}/accounts/{self._acct()}/ai/run/{mid}", self._headers(),
                                         self.id, mid, body, timeout)
        if not data.get("success", True):
            raise BadResponse(f"Cloudflare error: {data.get('errors')}", provider=self.id, model=mid)
        result = data.get("result") or {}
        text = result.get("response")  # classic Workers AI shape
        if text is None and result.get("choices"):  # OpenAI-compatible shape used by newer models
            ch = result["choices"][0] or {}
            text = (ch.get("message") or {}).get("content")
            if not text and ch.get("finish_reason") == "length":
                raise BadResponse("The model used its whole token budget on reasoning and returned no answer.",
                                  provider=self.id, model=mid)
        if isinstance(text, dict):
            import json as _json
            text = _json.dumps(text)
        if not text or not str(text).strip():
            raise BadResponse("Empty completion", provider=self.id, model=mid)
        u = result.get("usage") or {}
        ti, to = int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0)
        if not ti:
            ti = int(sum(len(str(m.get("content", ""))) for m in req.messages) / 3.6) + 20
        if not to:
            to = int(len(str(text)) / 3.6) + 1
        reported = u.get("neurons")  # Cloudflare's own count when it reports one
        neurons = float(reported) if isinstance(reported, (int, float)) else (cloudflare_neurons(model, ti, to) or 0.0)
        return ChatResult(str(text), self.id, mid, ti, to, neurons, lat)

    def test_connection(self) -> dict:
        mode = self.auth_mode()
        hdr = self._headers()
        if mode == "api_token":
            try:
                data, _, _ = http.request_json("GET", f"{CLOUDFLARE_BASE}/user/tokens/verify", hdr, self.id, timeout=30)
            except AuthError:
                data, _, _ = http.request_json("GET", f"{CLOUDFLARE_BASE}/accounts/{self._acct()}/tokens/verify", hdr, self.id, timeout=30)
            st = (data.get("result") or {}).get("status")
            if st != "active":
                raise AuthError(f"API token status is '{st}'", provider=self.id)
        # Workers AI access on this account (all a scoped Workers AI token needs; reading account details is not)
        data, _, lat = http.request_json("GET", f"{CLOUDFLARE_BASE}/accounts/{self._acct()}/ai/models/search", hdr, self.id,
                                         timeout=30, params={"task": "Text Generation", "per_page": 100})
        n = len(data.get("result") or [])
        return {"ok": True, "auth_mode": mode, "latency_ms": lat,
                "detail": f"Authenticated ({'API token' if mode == 'api_token' else 'legacy Global API Key'}); "
                          f"Workers AI reachable, {n} text models listed.",
                "warning": None if mode == "api_token" else
                "The Global API Key has full account access. Prefer a scoped API token with Workers AI permission."}

    def sync_models(self) -> list[dict]:
        data, _, _ = http.request_json("GET", f"{CLOUDFLARE_BASE}/accounts/{self._acct()}/ai/models/search", self._headers(),
                                       self.id, timeout=60, params={"task": "Text Generation", "per_page": 100})
        out = []
        today = utcnow().date().isoformat()
        for m in data.get("result", []):
            name = m.get("name")
            if not name:
                continue
            props = {p.get("property_id"): p.get("value") for p in m.get("properties", []) if isinstance(p, dict)}
            dep = str(props.get("planned_deprecation_date") or "")
            item = {"model_id": name, "available": not (dep and dep[:10] <= today), "display_name": name.split("/")[-1],
                    "paid_only": name in CLOUDFLARE_PAID_ONLY}
            nc = neuron_cost_from_price(props.get("price"))
            if nc and not item["paid_only"] and item["available"]:
                # Inside the free daily allocation every non-paid-only model is free; the price fixes its neuron rate.
                item.update({"status": "FREE_WITH_LIMITS", "neuron_cost": nc,
                             "pricing_note": f"Free inside 10,000 Neurons/day: {nc['in_per_m']:,} Neurons per M input tokens, "
                                             f"{nc['out_per_m']:,} per M output (USD price / $0.011 per 1k Neurons).",
                             "pricing_source": f"Cloudflare ai/models/search price property fetched {today}"})
            out.append(item)
        return out


THINK_ROOM = 2048


class GeminiTextProvider(TextProvider):
    """Gemini through the AI Studio free tier (the same key as the narration voice). Only models the pricing page
    lists as free of charge are seeded. Each model has its own daily cap, so a spent model fails alone and the router
    moves to the next. Free-tier content may be used by Google to improve its products."""
    id = "gemini_text"
    secret_names = ("GEMINI_API_KEY",)
    _client = None

    def _genai(self):
        from google import genai
        from google.genai import types
        if self._client is None:
            self._client = genai.Client(api_key=self._key("GEMINI_API_KEY"),
                                        http_options=types.HttpOptions(timeout=150_000, retry_options=types.HttpRetryOptions(attempts=1)))
        return self._client, types

    def chat(self, model: dict, req: ChatRequest, timeout: float = 120.0) -> ChatResult:
        import time as _t
        mid = model["model_id"]
        client, types = self._genai()
        system = "\n\n".join(str(m.get("content", "")) for m in req.messages if m.get("role") == "system")
        turns = [types.Content(role="model" if m.get("role") == "assistant" else "user",
                               parts=[types.Part.from_text(text=str(m.get("content", "")))])
                 for m in req.messages if m.get("role") != "system"]
        # The newer Flash models think before answering and the thinking counts against max_output_tokens: a short
        # ask came back empty on 2026-12-12. Give the thinking its own room, and keep it light for short asks.
        extra = {}
        if req.max_tokens <= 1500 and "lite" not in mid:
            extra["thinking_config"] = types.ThinkingConfig(thinking_level="low")
        cfg = types.GenerateContentConfig(temperature=req.temperature, max_output_tokens=int(req.max_tokens) + THINK_ROOM,
                                          system_instruction=system or None,
                                          response_mime_type="application/json" if req.json_mode else None, **extra)
        t0 = _t.time()
        try:
            r = client.models.generate_content(model=mid, contents=turns, config=cfg)
        except Exception as e:  # noqa: BLE001 - map the SDK's errors onto the router's
            msg = str(e)[:300]
            code = getattr(e, "code", None) or getattr(e, "status_code", None)
            if code == 429 or "RESOURCE_EXHAUSTED" in msg:
                # caps are per model: a spent model must not stop the router trying the next Gemini model
                raise RateLimited(msg, status=429, provider=self.id, model=mid) from e
            if code in (401, 403):
                raise AuthError(msg, status=code, provider=self.id, model=mid) from e
            if "timed out" in msg.lower() or "timeout" in msg.lower():
                raise ProviderTimeout(msg, provider=self.id, model=mid) from e
            raise ServerError(msg, status=code if isinstance(code, int) else None, provider=self.id, model=mid) from e
        text = (getattr(r, "text", None) or "").strip()
        if not text:
            raise BadResponse("Empty completion", provider=self.id, model=mid)
        u = getattr(r, "usage_metadata", None)
        ti = int(getattr(u, "prompt_token_count", 0) or 0) if u else 0
        to = int(getattr(u, "candidates_token_count", 0) or 0) if u else 0
        return ChatResult(text, self.id, mid, ti, to, 0.0, int((_t.time() - t0) * 1000))

    def test_connection(self) -> dict:
        client, _ = self._genai()
        n = sum(1 for _ in client.models.list())
        return {"ok": True, "detail": f"Authenticated; {n} models listed."}


PROVIDERS: dict[str, TextProvider] = {"gemini_text": GeminiTextProvider(), "groq": GroqProvider(), "nvidia": NvidiaProvider(),
                                      "openrouter": OpenRouterProvider(), "cloudflare": CloudflareProvider()}
