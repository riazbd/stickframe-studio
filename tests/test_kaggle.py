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
    assert c.startswith("a small apartment living room") and "deep blue night" in c and "tense mood" in c
    assert c.endswith(k.SDXL_STYLE)
    assert "Scene:" not in k.condense("Scene: a forest path, at dusk. Mood: calm.") and "golden" in k.condense(
        "Scene: a forest path, at dusk. Mood: calm.")


def test_kernel_source_compiles_and_loads_no_peft():
    src = k.build_source([{"prompt": "Scene: a street, in clear daylight. Mood: calm.", "width": 1152, "height": 2048,
                           "seed": 5}])
    compile(src, "kernel", "exec")
    assert "load_lora_weights" not in src  # Kaggle's peft refuses its torchao; the full Lightning UNet is used
    assert "sdxl_lightning_8step_unet.safetensors" in src
