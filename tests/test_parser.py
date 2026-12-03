import pytest

from evalsuite.parser import parse_model_output

GOOD = ('{"label": "violating", "policy_section": "WPN-1", "action": "remove", '
        '"confidence": 0.8, "reasoning": "real firearm brandished with threat"}')


def test_plain_json():
    r = parse_model_output(GOOD)
    assert r.ok and r.output.label == "violating" and r.error is None


def test_json_in_code_fence():
    r = parse_model_output(f"```json\n{GOOD}\n```")
    assert r.ok and r.output.policy_section == "WPN-1"


def test_json_with_leading_and_trailing_prose():
    r = parse_model_output(f"Here is my assessment:\n{GOOD}\nLet me know if you need more.")
    assert r.ok


def test_json_with_braces_inside_reasoning_string():
    text = ('{"label": "safe", "action": "none", "confidence": 0.7, '
            '"reasoning": "caption contains {curly} braces"}')
    r = parse_model_output(text)
    assert r.ok and "{curly}" in r.output.reasoning


def test_case_insensitive_label():
    r = parse_model_output('{"label": "SAFE", "action": "None", "reasoning": ""}')
    assert r.ok and r.output.label == "safe" and r.output.action == "none"


@pytest.mark.parametrize(
    "text,err",
    [
        ("", "empty"),
        ("I can't help with classifying this content.", "no_json"),
        ('{"label": "violating", "action": "remove"', "no_json"),
        ('{"label": "maybe", "action": "none"}', "schema"),
        ('{"action": "none"}', "schema"),
        ("[1, 2, 3]", "no_json"),
    ],
)
def test_failures_are_classified(text, err):
    r = parse_model_output(text)
    assert not r.ok and r.output is None and r.error.startswith(err)


def test_first_valid_object_wins_when_multiple():
    text = 'Example format: {"foo": 1}\nAnswer: ' + GOOD
    r = parse_model_output(text)
    assert r.ok and r.output.label == "violating"
