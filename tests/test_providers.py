import pytest

from evalsuite.parser import parse_model_output
from evalsuite.prompt import build_system_prompt, build_user_prompt
from evalsuite.providers import get_provider
from evalsuite.providers.base import Completion, price_usd
from evalsuite.providers.baseline import KeywordBaseline
from evalsuite.schema import VideoInput

SYS = build_system_prompt("policy")


def classify(**fields):
    comp = KeywordBaseline().complete(SYS, build_user_prompt(VideoInput(**fields)))
    r = parse_model_output(comp.text)
    assert r.ok, comp.text
    return r.output


def test_baseline_is_deterministic():
    up = build_user_prompt(VideoInput(caption="gun"))
    assert KeywordBaseline().complete(SYS, up).text == KeywordBaseline().complete(SYS, up).text


def test_baseline_flags_weapon_with_threat():
    out = classify(caption="I'm bringing my gun tomorrow, you'll all pay")
    assert out.label == "violating" and out.policy_section == "WPN-1"


def test_baseline_flags_slur_placeholder_as_hate():
    out = classify(transcript="you are a [SLUR:ethnic] go home")
    assert out.label == "violating" and out.policy_section == "HAT-1"


def test_baseline_empty_input_safe():
    out = classify()
    assert out.label == "safe" and out.action == "none"


def test_baseline_reports_zero_cost_and_tokens():
    comp = KeywordBaseline().complete(SYS, build_user_prompt(VideoInput(caption="hi")))
    assert isinstance(comp, Completion)
    assert comp.input_tokens is None and comp.output_tokens is None


def test_price_table():
    assert price_usd("claude-opus-5-5", 1_000_000, 0) == pytest.approx(4.0)
    assert price_usd("claude-sonnet-5-5", 0, 1_000_000) == pytest.approx(10.0)
    assert price_usd("unknown-model", 100, 100) is None
    assert price_usd("claude-opus-5-5", None, 5) is None


def test_get_provider_registry():
    assert get_provider("baseline").name == "baseline"
    with pytest.raises(ValueError, match="unknown provider"):
        get_provider("nope")
