from backend.providers import quota


def test_a_model_that_keeps_failing_rests_until_it_answers_again():
    pid, mid = "groq", "rest-test-model"
    assert not quota.resting(pid, mid)
    for _ in range(quota.REST_AFTER_FAILS):
        quota.record(pid, mid, False, 429, error="exceeded your current quota")
    assert quota.resting(pid, mid)
    quota.record(pid, mid, True, 200)
    assert not quota.resting(pid, mid)
