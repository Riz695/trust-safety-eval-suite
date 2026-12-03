import threading

from evalsuite.providers.base import Completion, ProviderError
from evalsuite.runner import run_eval
from tests.helpers import make_case

GOOD = '{"label": "safe", "action": "none", "confidence": 0.9, "reasoning": "ok"}'


class FakeProvider:
    name = "fake"

    def __init__(self, script=None, fail_times=0, model="fake-1"):
        self.model = model
        self.script = script or {}
        self.fail_times = fail_times
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, system, user):
        with self._lock:
            self.calls += 1
            if self.fail_times > 0:
                self.fail_times -= 1
                raise ProviderError("transient")
        for key, text in self.script.items():
            if key in user:
                return Completion(text=text, input_tokens=1000, output_tokens=100)
        return Completion(text=GOOD, input_tokens=1000, output_tokens=100)


def cases(n=5):
    return [make_case(f"HP-{i:03d}") for i in range(1, n + 1)]


def test_predictions_returned_in_case_order_with_parsed_output():
    preds = run_eval(cases(), FakeProvider(), system_prompt="s", concurrency=3)
    assert [p.case_id for p in preds] == [c.id for c in cases()]
    assert all(p.output and p.output.label == "safe" for p in preds)
    assert all(p.latency_ms is not None and p.model == "fake-1" for p in preds)


def test_unparseable_output_recorded_as_error_not_exception():
    prov = FakeProvider(script={"HP-002": "I refuse."})
    preds = run_eval(cases(3), prov, system_prompt="s")
    bad = preds[1]
    assert bad.output is None and bad.error.startswith("no_json")
    assert bad.raw_text == "I refuse."


def test_transient_errors_are_retried():
    prov = FakeProvider(fail_times=2)
    preds = run_eval(cases(1), prov, system_prompt="s", max_retries=2, sleep=lambda s: None)
    assert preds[0].output is not None and prov.calls == 3


def test_exhausted_retries_become_provider_error():
    prov = FakeProvider(fail_times=10)
    preds = run_eval(cases(1), prov, system_prompt="s", max_retries=1, sleep=lambda s: None)
    assert preds[0].output is None and preds[0].error.startswith("provider_error")


def test_cache_avoids_repeat_calls_and_keys_on_model_and_prompt(tmp_path):
    prov = FakeProvider()
    run_eval(cases(3), prov, system_prompt="s", cache_dir=tmp_path)
    assert prov.calls == 3
    run_eval(cases(3), prov, system_prompt="s", cache_dir=tmp_path)
    assert prov.calls == 3  # all cached
    run_eval(cases(3), prov, system_prompt="DIFFERENT", cache_dir=tmp_path)
    assert prov.calls == 6
    run_eval(cases(3), FakeProvider(model="fake-2"), system_prompt="s", cache_dir=tmp_path)
    assert prov.calls == 6  # other provider instance did the calls


def test_failed_calls_are_not_cached(tmp_path):
    run_eval(cases(1), FakeProvider(fail_times=10), system_prompt="s", cache_dir=tmp_path,
             max_retries=0, sleep=lambda s: None)
    prov = FakeProvider()
    preds = run_eval(cases(1), prov, system_prompt="s", cache_dir=tmp_path)
    assert prov.calls == 1 and preds[0].output is not None


def test_cost_computed_from_price_table():
    prov = FakeProvider(model="claude-sonnet-5-5")
    preds = run_eval(cases(1), prov, system_prompt="s")
    # 1000 in * $2/M + 100 out * $10/M
    assert abs(preds[0].cost_usd - 0.003) < 1e-9


def test_progress_callback_called_per_case():
    seen = []
    run_eval(cases(4), FakeProvider(), system_prompt="s", on_result=lambda p: seen.append(p))
    assert len(seen) == 4
