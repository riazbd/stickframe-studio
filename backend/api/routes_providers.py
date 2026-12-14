"""Provider routes: status, connection tests, model verification/sync, usage, Gemini voices/audition."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..providers import service
from ..providers.gemini_tts import AUDIO_TAGS, GeminiTTS

router = APIRouter(tags=["providers"])


@router.get("/providers")
def providers():
    return service.list_providers()


@router.post("/providers/{pid}/test")
def test(pid: str):
    return service.test_provider(pid)


@router.post("/providers/{pid}/sync")
def sync(pid: str):
    return service.sync_models(pid)


@router.patch("/providers/{pid}")
def patch_provider(pid: str, body: dict):
    return service.set_provider(pid, enabled=body.get("enabled"))


class ModelIn(BaseModel):
    model_id: str
    display_name: str | None = None


@router.post("/providers/{pid}/models")
def add_model(pid: str, body: ModelIn):
    return service.add_model(pid, body.model_id, body.display_name)


@router.patch("/models/{model_pk}")
def patch_model(model_pk: int, body: dict):
    return service.update_model(model_pk, body)


@router.get("/usage")
def usage():
    return service.usage_summary()


@router.get("/tts/voices")
def voices(live: bool = False):
    return {"voices": GeminiTTS().voices(live), "tags": AUDIO_TAGS,
            "models": ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]}


@router.get("/tts/open")
def tts_open(fmt: str = "short"):
    """Whether a new video of this format can get its voice now, and how (the agency asks before it starts one)."""
    from ..providers.chatterbox_tts import voice_open
    ok, how = voice_open("long" if fmt == "long" else "short")
    return {"open": ok, "how": how}


class AuditionIn(BaseModel):
    voice: str
    text: str | None = None
    model: str | None = None
    delivery: str | None = None


@router.post("/tts/audition")
def audition(body: AuditionIn):
    from ..audio.segments_service import audition as aud
    path = aud(body.voice, body.text or "", body.model, body.delivery)
    return FileResponse(path, media_type="audio/wav")


class CompleteIn(BaseModel):
    prompt: str
    max_tokens: int = 1500
    temperature: float = 0.7
    json_mode: bool = False
    purpose: str = "agency"


@router.post("/ai/complete")
def ai_complete(body: CompleteIn):
    """Free-only text completion for the local agency (agency/). The answer is untrusted text for the caller to parse."""
    from ..providers.base import ChatRequest
    req = ChatRequest(messages=[{"role": "user", "content": body.prompt[:20000]}], max_tokens=max(64, min(body.max_tokens, 4000)),
                      temperature=max(0.0, min(body.temperature, 1.2)), json_mode=body.json_mode, purpose=body.purpose[:40],
                      use_cache=False)
    res = service.complete(req)
    return {"text": res.text, "provider": res.provider, "model": getattr(res, "model", None)}
