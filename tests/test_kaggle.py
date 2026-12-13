from backend.painting import kaggle_painter as k


def test_status_names_from_every_api_form():
    assert k._norm_status(None) == "queued"          # the API leaves out the zero value while queued
    assert k._norm_status("RUNNING") == "running"
    assert k._norm_status("KERNEL_WORKER_STATUS_COMPLETE") == "complete"
    assert k._norm_status("CANCEL_ACKNOWLEDGED") == "cancelacknowledged"
    assert k._norm_status("error") == "error"


def test_jobs_are_embedded_as_plain_base64():
    src = k.build_source([{"prompt": "a quiet street", "width": 1024, "height": 576, "seed": 3}])
    assert "@@JOBS_B64@@" not in src


def test_condense_puts_the_place_and_light_first():
    p = ("Flat 2D animated-series background painting: clean shapes. Scene: a small apartment living room (a sofa and "
         "a lamp), at night, legible cool night colours. Framed like a set. Mood: tense. Palette: warm creams.")
    c = k.condense(p)
    assert c.startswith(k.SDXL_LEAD + ", a small apartment living room") and "deep blue night" in c and "tense mood" in c
    assert c.endswith(k.SDXL_STYLE)
    assert "Scene:" not in k.condense("Scene: a forest path, at dusk. Mood: calm.") and "golden" in k.condense(
        "Scene: a forest path, at dusk. Mood: calm.")


def test_kernel_source_compiles_and_loads_no_peft():
    src = k.build_source([{"prompt": "Scene: a street, in clear daylight. Mood: calm.", "width": 1152, "height": 2048,
                           "seed": 5}])
    compile(src, "kernel", "exec")
    assert "load_lora_weights" not in src  # Kaggle's peft refuses its torchao; the full Lightning UNet is used
    assert "sdxl_lightning_8step_unet.safetensors" in src


def test_a_run_given_up_in_the_queue_is_removed_and_a_full_account_pauses(monkeypatch):
    """2026-12-12: runs we stopped waiting for stayed queued and held both of Kaggle's GPU places, so every later job
    was refused. A run given up in the queue deletes nothing on Kaggle; a refusal for the session count pauses."""
    calls = []
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    monkeypatch.setattr(k, "KERNEL_TEMPLATE", "x")
    monkeypatch.setattr(k, "_state", lambda: {})
    paused = {}
    monkeypatch.setattr(k, "_pause", lambda h, why: paused.update(h=h, why=why))
    monkeypatch.setattr(k, "build_source", lambda jobs: "src")
    monkeypatch.setattr(k, "LOCK_PATH", "/tmp/sf-kaggle-test.lock")
    monkeypatch.setattr(k, "POLL_S", 0)
    monkeypatch.setattr(k, "QUEUE_LIMIT_S", -1)
    clock = iter(range(0, 10**6, 1))
    monkeypatch.setattr(k.time, "time", lambda: next(clock))
    monkeypatch.setattr(k.time, "sleep", lambda s: None)

    def call(client, name, body, timeout=60):
        calls.append(name)
        return 200, {}
    monkeypatch.setattr(k, "_call", call)
    import pytest
    with pytest.raises(k.PainterUnavailable):
        k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert "SaveKernel" in calls and "DeleteKernel" not in calls
    assert paused["h"] == k.NO_GPU_PAUSE_H  # a run that never got a GPU: the next videos don't wait 20 minutes too
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: (400, {"error": {"message": "Maximum batch GPU session count of 2 reached."}}))
    with pytest.raises(k.PainterUnavailable):
        k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert paused["h"] == k.SLOTS_BUSY_PAUSE_H and "session count" in paused["why"]


def test_a_run_still_going_is_not_stacked(monkeypatch):
    import pytest
    monkeypatch.setattr(k, "available", lambda: True)
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    monkeypatch.setattr(k, "LOCK_PATH", "/tmp/sf-kaggle-test.lock")
    calls = []

    def call(client, name, body, timeout=60):
        calls.append(name)
        return 200, {"status": "RUNNING"}
    monkeypatch.setattr(k, "_call", call)
    with pytest.raises(k.PainterUnavailable):
        k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert "SaveKernel" not in calls


def test_condense_keeps_the_look_inside_the_first_tokens():
    from backend.painting.service import kit_for
    p = kit_for("CARTOON").prompt("road", "the interstate highway at night", "night", "tense", True)
    c = k.condense(p)
    assert c.startswith(k.SDXL_LEAD) and "paint exactly" not in c and "interstate highway" in c
    assert "deep blue night" in " ".join(c.split()[:45])


def test_a_push_asks_for_a_gpu_but_no_machine_shape(monkeypatch):
    seen = {}
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: (seen.update(b), (200, {}))[1])
    k._push("src", None)
    assert seen["enableGpu"] is True and "machineShape" not in seen
