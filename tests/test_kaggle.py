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


def _runs_in_memory(monkeypatch):
    store = {}
    monkeypatch.setattr(k, "get_setting", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(k, "set_setting", lambda key, val: store.__setitem__(key, val))
    monkeypatch.setattr(k, "RUNS_LOCK", "/tmp/sf-kaggle-runs-test.lock")
    return store


def test_a_run_given_up_in_the_queue_is_removed_and_a_full_account_pauses(monkeypatch):
    """2026-12-12: runs we stopped waiting for stayed queued and held both of Kaggle's GPU places, so every later job
    was refused. A run given up in the queue deletes nothing on Kaggle; a refusal for the session count pauses."""
    _runs_in_memory(monkeypatch)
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
        if name == "GetKernelSessionStatus" and "SaveKernel" not in calls:
            return 200, {"status": "COMPLETE"}   # the last run ended; ours then sits in the queue
        return 200, {}
    monkeypatch.setattr(k, "_call", call)
    import pytest
    with pytest.raises(k.PainterUnavailable):
        k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert "SaveKernel" in calls and "DeleteKernel" not in calls
    assert paused["h"] == k.NO_GPU_PAUSE_H  # a run that never got a GPU: the next videos don't wait 20 minutes too
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: (200, {"status": "COMPLETE"}) if n == "GetKernelSessionStatus"
                        else (400, {"error": {"message": "Maximum batch GPU session count of 2 reached."}}))
    k.forget_run(k.KERNEL_SLUG)  # as if Kaggle had since ended that run
    with pytest.raises(k.PainterUnavailable):
        k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert paused["h"] == k.SLOTS_BUSY_PAUSE_H and "session count" in paused["why"]


def test_a_run_still_going_is_not_stacked(monkeypatch):
    import pytest
    _runs_in_memory(monkeypatch)
    k.record_push(k.KERNEL_SLUG, "other-batch")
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


def _fake_kaggle(monkeypatch, statuses):
    """Kaggle with runs per kernel: statuses[slug] is what GetKernelSessionStatus says; SaveKernel queues the run."""
    calls = []

    def call(client, name, body, timeout=60):
        calls.append((name, body.get("kernelSlug") or body.get("newTitle")))
        if name == "SaveKernel":
            statuses[body["newTitle"]] = "QUEUED"
            return 200, {}
        if name == "GetKernelSessionStatus":
            st = statuses.get(body["kernelSlug"], "COMPLETE")
            return 200, ({} if st == "QUEUED" else {"status": st})
        return 200, {}
    monkeypatch.setattr(k, "_call", call)
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    return calls


def test_the_painter_leaves_a_place_for_the_voice(monkeypatch):
    """2026-12-14: a painter run and a voice run, both given up in Kaggle's queue and left there, held the account's
    two GPU places for hours. While any run of ours is still on Kaggle, the painter paints elsewhere."""
    import pytest
    _runs_in_memory(monkeypatch)
    statuses = {}
    calls = _fake_kaggle(monkeypatch, statuses)
    monkeypatch.setattr(k, "available", lambda: True)
    monkeypatch.setattr(k, "LOCK_PATH", "/tmp/sf-kaggle-test.lock")
    k._push("voice lines", None, "stickframe-voice")
    with pytest.raises(k.PainterUnavailable, match="voice keeps a GPU place"):
        k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert [c for c in calls if c[0] == "SaveKernel"] == [("SaveKernel", "stickframe-voice")]
    statuses["stickframe-voice"] = "COMPLETE"   # once the voice run ends, its note goes and Kaggle paints again
    assert k.active_runs(None) == {}


def test_the_same_batch_asked_again_takes_its_queued_run(monkeypatch):
    _runs_in_memory(monkeypatch)
    statuses = {}
    calls = _fake_kaggle(monkeypatch, statuses)
    monkeypatch.setattr(k, "available", lambda: True)
    monkeypatch.setattr(k, "LOCK_PATH", "/tmp/sf-kaggle-test.lock")
    monkeypatch.setattr(k, "build_source", lambda jobs: "same batch")
    monkeypatch.setattr(k, "_outputs", lambda c: ({}, {}))
    monkeypatch.setattr(k.time, "sleep", lambda s: statuses.__setitem__(k.KERNEL_SLUG, "COMPLETE"))
    k._push("same batch", None)
    res = k.paint([{"prompt": "p", "width": 64, "height": 64, "seed": 1}])
    assert sum(1 for c in calls if c[0] == "SaveKernel") == 1 and res["images"] == [None]
    assert k.active_runs(None) == {}


def test_a_stale_note_is_dropped(monkeypatch):
    store = _runs_in_memory(monkeypatch)
    _fake_kaggle(monkeypatch, {"stickframe-painter": "RUNNING"})
    store[k.RUNS_KEY] = {"stickframe-painter": {"t": k.time.time() - k.RUN_FORGET_S - 5, "key": "x"}}
    # the old note goes, but a kernel of ours that Kaggle still runs is counted all the same (a run pushed before
    # a server restart has no note and still holds a place); it is waited for, never taken over
    assert k.active_runs(None) == {"stickframe-painter": "running"} and store[k.RUNS_KEY] == {}
    assert k.own_run(None, "stickframe-painter")["key"] is None


def test_a_run_stuck_in_the_queue_is_named_and_dropped_only_with_the_owners_yes(monkeypatch):
    """2026-12-14: a painter run pushed at 13:40 never left Kaggle's queue while a voice run pushed at 14:14 started
    at once. A run still queued after STUCK_S is marked stuck (the voice check reads it); with the owner's yes our
    own kernel is deleted, which drops the run, and the next push makes it again."""
    store = _runs_in_memory(monkeypatch)
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    calls = []

    def call(client, name, body, timeout=60):
        calls.append(name)
        return 200, {}          # still queued: Kaggle leaves the status out
    monkeypatch.setattr(k, "_call", call)
    store[k.CLEAR_STUCK_KEY] = False
    k.record_push(k.KERNEL_SLUG, "batch")
    assert k.own_run(None, k.KERNEL_SLUG)["status"] == "queued"
    assert k.stuck_runs() == {}
    store[k.RUNS_KEY][k.KERNEL_SLUG]["t"] -= k.STUCK_S + 60
    assert k.own_run(None, k.KERNEL_SLUG)["status"] == "stuck"
    assert k.KERNEL_SLUG in k.stuck_runs() and "DeleteKernel" not in calls   # turned off: nothing deleted
    store[k.CLEAR_STUCK_KEY] = True
    assert k.own_run(None, k.KERNEL_SLUG) is None
    assert "DeleteKernel" in calls and k.stuck_runs() == {} and k.KERNEL_SLUG not in store[k.RUNS_KEY]


def test_a_stopped_run_clears_its_stuck_mark(monkeypatch):
    store = _runs_in_memory(monkeypatch)
    store[k.CLEAR_STUCK_KEY] = False
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    k.record_push(k.KERNEL_SLUG, "batch")
    store[k.RUNS_KEY][k.KERNEL_SLUG]["t"] -= k.STUCK_S + 60
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: (200, {}))
    k.own_run(None, k.KERNEL_SLUG)
    assert k.KERNEL_SLUG in k.stuck_runs()
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: (200, {"status": "CANCEL_ACKNOWLEDGED"}))
    assert k.own_run(None, k.KERNEL_SLUG) is None and k.stuck_runs() == {}


def test_clearing_stuck_runs_is_on_by_the_owners_word():
    assert k.CLEAR_STUCK_DEFAULT is True   # owner 2026-12-14: "Yes, clear stuck runs"


def test_a_deleted_kernel_holds_no_run(monkeypatch):
    """2026-12-14 17:44: after clear_stuck deleted our kernels, Kaggle answered 403 for them; read as "unknown" that
    counted as a run still there, so the voice waited behind a kernel that no longer existed."""
    store = _runs_in_memory(monkeypatch)
    monkeypatch.setattr(k, "_creds", lambda: ("u", "t"))
    denied = (403, {"error": {"code": 403, "message": "Permission 'kernels.get' was denied"}})
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: denied)
    assert k.own_run(None, "stickframe-voice") is None          # no note, kernel gone
    k.record_push(k.KERNEL_SLUG, "batch")
    assert k.own_run(None, k.KERNEL_SLUG) is None and k.KERNEL_SLUG not in store[k.RUNS_KEY]
    assert k.active_runs(None) == {}
    monkeypatch.setattr(k, "_call", lambda c, n, b, timeout=60: (500, {}))
    assert k.own_run(None, "stickframe-voice")["status"] == "unknown"   # a server error still counts as there


def test_a_run_cleared_as_stuck_marks_kaggle_jammed_for_a_while(monkeypatch):
    from backend.painting import kaggle_painter as kp
    store, now = {}, {"t": 10_000.0}
    monkeypatch.setattr(kp, "get_setting", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(kp, "set_setting", lambda key, val: store.__setitem__(key, val))
    monkeypatch.setattr(kp, "_creds", lambda: ("me", "key"))
    monkeypatch.setattr(kp, "_call", lambda *a, **k: (200, {}))
    monkeypatch.setattr(kp, "RUNS_LOCK", "/tmp/sf-kaggle-runs-test3.lock")
    monkeypatch.setattr(kp.time, "time", lambda: now["t"])
    assert kp.jammed("stickframe-voice") is None
    assert kp.clear_stuck(None, "stickframe-voice")
    assert kp.jammed("stickframe-voice") == 10_000.0 and kp.jammed("stickframe-painter") is None
    now["t"] += kp.JAMMED_S + 1
    assert kp.jammed("stickframe-voice") is None
