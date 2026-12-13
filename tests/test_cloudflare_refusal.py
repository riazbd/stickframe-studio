from PIL import Image

from backend.painting import service


def test_one_refused_prompt_does_not_stop_the_batch(monkeypatch):
    calls = []

    def paint(prompt, seed=None):
        calls.append(prompt)
        if "meter" in prompt:
            raise RuntimeError('HTTP 400: {"errors":[{"message":"AiError: Input prompt contains NSFW content."}]}')
        return Image.new("RGB", (64, 64)), 1.0

    monkeypatch.setattr(service.cloudflare_painter, "configured", lambda: True)
    monkeypatch.setattr(service.cloudflare_painter, "paint", paint)
    monkeypatch.setattr(service.picture_check, "acceptable", lambda img: (True, "ok"))
    monkeypatch.setattr(service, "_save", lambda pid, sid, g, img, painter, meta: {"group": g["key"]})
    jobs = [{"ref": None, "prompt": f"a street with a {w}", "seed": 1, "group": {"key": w}} for w in ("meter", "cafe", "park")]
    painted, notes = [], []
    left = service._cloudflare("p", "CARTOON", jobs, painted, notes, {"rejected": 0}, None, True)
    assert [p["group"] for p in painted] == ["cafe", "park"]
    assert [j["group"]["key"] for j in left] == ["meter"]
    assert len(calls) == 3
