import io

from PIL import Image

from backend.painting import service


def _png(color):
    b = io.BytesIO()
    Image.new("RGB", (64, 36), color).save(b, "PNG")
    return b.getvalue()


def test_second_take_used_when_first_rejected(monkeypatch):
    sent = {}

    def fake_paint(batch):
        sent["batch"] = batch
        # place A: take 1 red (rejected), take 2 green; place B: take 1 green; place C: both red
        cols = ["red", "green", "green", "green", "red", "red"]
        return {"images": [{"png": _png(c), "seconds": 1} for c in cols], "model": "m", "gpu": "g", "wall_s": 5}

    monkeypatch.setattr(service.kaggle_painter, "paint", fake_paint)
    monkeypatch.setattr(service.picture_check, "acceptable",
                        lambda img: (img.getpixel((0, 0))[1] > 100, "clean"))
    saved = []
    monkeypatch.setattr(service, "_save", lambda pid, sid, g, img, who, meta: saved.append((g["key"], meta["take"])) or g["key"])
    jobs = [{"prompt": f"p{k}", "seed": 10 + n, "group": {"key": k}} for n, k in enumerate("ABC")]
    stats = {"rejected": 0}
    left = service._kaggle_rounds("pid", "CARTOON", jobs, 64, 36, [], [], stats, None)
    assert len(sent["batch"]) == 6
    assert sent["batch"][0]["seed"] == 10 and sent["batch"][1]["seed"] == 10 + service.KAGGLE_SEED_STEP
    assert saved == [("A", 2), ("B", 1)]
    assert [j["group"]["key"] for j in left] == ["C"]
    assert stats["rejected"] == 3
