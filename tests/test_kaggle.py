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
