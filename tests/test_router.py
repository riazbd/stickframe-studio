"""Free-only text router with a mocked network (httpx.MockTransport): fallback, no paid switch,
quota enforcement, caching, and honest failure."""
import json

import httpx
import pytest

from backend.core import secrets
from backend.database.repo import set_setting
from backend.providers import http, service
from backend.providers.base import ChatRequest


def _chat_ok(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})


@pytest.fixture
def keys():
    secrets.set_secret("OPENROUTER_API_KEY", "sk-or-test-key-000000")
    secrets.set_secret("CLOUDFLARE_API_TOKEN", "cf-test-token-000000")
    secrets.set_secret("CLOUDFLARE_ACCOUNT_ID", "acct123")
    set_setting("provider_order", ["openrouter", "cloudflare", "nvidia"])
    set_setting("openrouter_limits", {"requests_per_day": 1000, "requests_per_minute": 20, "concurrency": 1})
    set_setting("cloudflare_limits", {"neurons_per_day": 8000, "requests_per_day": 1000, "requests_per_minute": 60, "concurrency": 1,
                                      "account_plan": "unknown"})
    yield
    for n in ("OPENROUTER_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        secrets.delete_secret(n)
    http.set_transport(None)


def route(handler):
    calls = []

    def h(req: httpx.Request):
        calls.append(req)
        return handler(req)
    http.set_transport(httpx.MockTransport(h))
    return calls


def req(prompt):
    return ChatRequest([{"role": "user", "content": prompt}], max_tokens=50, purpose="test", use_cache=True)


def test_uses_first_free_provider(keys):
    calls = route(lambda r: _chat_ok("hello"))
    res = service.complete(req("p-first"))
    assert res.text == "hello" and res.provider == "openrouter"
    body = json.loads(calls[0].content)
    assert body["model"] == "openrouter/free"
    assert "sk-or-test-key-000000" not in str(calls[0].url)  # keys never in URLs


def test_falls_back_on_rate_limit(keys):
    def h(r):
        if "openrouter" in str(r.url):
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(200, json={"success": True, "result": {"response": "from cloudflare"}})
    calls = route(h)
    res = service.complete(req("p-fallback"))
    assert res.provider == "cloudflare" and res.text == "from cloudflare"
    assert any("cloudflare" in str(c.url) for c in calls)
    assert res.neurons > 0


def test_payment_required_demotes_and_never_pays(keys):
    def h(r):
        if "openrouter" in str(r.url):
            return httpx.Response(402, json={"error": {"message": "insufficient credits"}})
        return httpx.Response(503, json={"error": "down"})
    route(h)
    with pytest.raises(service.AllProvidersFailed):
        service.complete(req("p-402"))
    m = next(m for p in service.list_providers() if p["id"] == "openrouter" for m in p["models"] if m["model_id"] == "openrouter/free")
    assert m["status"] == "UNKNOWN" and not m["eligibility"]["ok"]
    # restore for other tests
    service.update_model(m["id"], {"status": "FREE_WITH_LIMITS", "pricing_source": "test restore"})


def test_cache_hit_makes_no_request(keys):
    route(lambda r: _chat_ok("cached answer"))
    service.complete(req("p-cache"))
    calls = route(lambda r: _chat_ok("should not be called"))
    res = service.complete(req("p-cache"))
    assert res.cached and res.text == "cached answer" and not calls


def test_local_quota_stops_requests(keys):
    set_setting("openrouter_limits", {"requests_per_day": 0, "requests_per_minute": 20, "concurrency": 1})
    set_setting("cloudflare_limits", {"neurons_per_day": 0, "requests_per_day": 0, "requests_per_minute": 60, "concurrency": 1})
    calls = route(lambda r: _chat_ok("x"))
    with pytest.raises(service.AllProvidersFailed):
        service.complete(req("p-quota"))
    assert not calls


def test_no_eligible_model_is_an_honest_error(no_network):
    with pytest.raises(service.AllProvidersFailed) as e:
        service.complete(req("p-nokeys"))
    assert "Nothing was generated" in str(e.value) or "No verified-free" in str(e.value)


def test_unknown_models_never_called(keys):
    calls = route(lambda r: _chat_ok("x"))
    service.complete(req("p-unknown-check"))
    for c in calls:
        assert "llama-3.1-8b-instruct-fast" not in str(c.url) and "nvidia" not in str(c.url)


def test_cloudflare_openai_shape_and_reported_neurons(keys):
    """Newer Workers AI models answer with `choices`; the Neurons Cloudflare reports are used as-is."""
    def h(r):
        if "openrouter" in str(r.url):
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(200, json={"success": True, "result": {
            "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 27, "completion_tokens": 40, "neurons": 1.3364}}})
    route(h)
    res = service.complete(req("p-cf-choices"))
    assert res.provider == "cloudflare" and res.text == '{"ok": true}' and abs(res.neurons - 1.3364) < 1e-6


def test_gone_model_is_retired_from_routing(keys):
    def h(r):
        if "openrouter" in str(r.url):
            return httpx.Response(410, json={"error": {"message": "Model has been deprecated"}})
        return httpx.Response(200, json={"success": True, "result": {"response": "cf answer"}})
    route(h)
    assert service.complete(req("p-gone")).provider == "cloudflare"
    m = next(m for p in service.list_providers() if p["id"] == "openrouter" for m in p["models"] if m["model_id"] == "openrouter/free")
    assert m["available"] is False and not m["eligibility"]["ok"]
    from backend.database.db import session_scope
    from backend.database.models import ProviderModel
    with session_scope() as s:  # restore for other tests
        s.get(ProviderModel, m["id"]).available = True


def test_neuron_cost_from_cloudflare_price():
    from backend.providers.model_catalog import neuron_cost_from_price
    nc = neuron_cost_from_price([{"unit": "per M input tokens", "price": 0.1, "currency": "USD"},
                                 {"unit": "per M output tokens", "price": 0.3, "currency": "USD"},
                                 {"unit": "per M cached input tokens", "price": 0.05, "currency": "USD"}])
    assert nc == {"in_per_m": 9091, "out_per_m": 27273}
    assert neuron_cost_from_price([{"unit": "per M input tokens", "price": 0.1}]) is None


def test_openrouter_sync_keeps_only_zero_priced_free_text_models(keys):
    data = {"data": [
        {"id": "a/model:free", "pricing": {"prompt": "0", "completion": "0"}},                      # no 'request' field
        {"id": "b/model:free", "pricing": {"prompt": "0", "completion": "0", "image": "0.001"}},     # some price is not zero
        {"id": "c/model", "pricing": {"prompt": "0", "completion": "0"}},                           # not a :free id
        {"id": "d/music:free", "pricing": {"prompt": "0", "completion": "0"}, "architecture": {"output_modalities": ["audio"]}},
        {"id": "e/model:free", "pricing": {"prompt": "0"}}]}                                       # completion price missing
    route(lambda r: httpx.Response(200, json=data))
    from backend.providers.text_providers import PROVIDERS
    assert [m["model_id"] for m in PROVIDERS["openrouter"].sync_models()] == ["a/model:free"]


def test_model_priority_orders_models_inside_provider(keys):
    ms = {m["model_id"]: m for p in service.list_providers() if p["id"] == "cloudflare" for m in p["models"]}
    a = ms["@cf/google/gemma-4-26b-a4b-it"]
    service.update_model(a["id"], {"priority": 0})
    order = [m["model_id"] for p, m in service.eligible_models("text") if p["id"] == "cloudflare"]
    assert order[0] == "@cf/google/gemma-4-26b-a4b-it"
    with pytest.raises(ValueError):
        service.update_model(a["id"], {"priority": "first"})
    service.update_model(a["id"], {"priority": 3})


def test_openrouter_caps_reasoning_and_explains_budget_exhaustion(keys):
    from backend.providers.base import BadResponse
    from backend.providers.text_providers import PROVIDERS, reasoning_cap

    calls = route(lambda r: _chat_ok("{}"))
    model = {"model_id": "some/reasoner:free"}
    PROVIDERS["openrouter"].chat(model, ChatRequest([{"role": "user", "content": "x"}], max_tokens=1600))
    body = json.loads(calls[-1].content)
    assert body["reasoning"]["max_tokens"] == reasoning_cap(1600) == 800
    assert body["max_tokens"] == 1600 + 800  # the answer keeps its own budget
    assert reasoning_cap(100) == 256 and reasoning_cap(10000) == 1024

    route(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "", "reasoning": "thinking..."},
                                                             "finish_reason": "length"}]}))
    with pytest.raises(BadResponse, match="reasoning"):
        PROVIDERS["openrouter"].chat(model, ChatRequest([{"role": "user", "content": "x"}], max_tokens=50))
