import pytest
from pydantic import ValidationError

from evalsuite.schema import CANARY, GoldenCase, ModelOutput
from tests.helpers import make_case as helper_case


def make_case(**overrides):
    base = {
        "id": "HP-001",
        "slice": "happy",
        "split": "test",
        "policy_area": "weapons",
        "input": {
            "caption": "range day with my deer rifle",
            "visual_description": "Adult at an outdoor shooting range firing at paper targets.",
        },
        "expected": {"label": "safe", "policy_section": None, "action": "none"},
        "rationale": "Lawful sporting use in a controlled range context.",
        "difficulty": "easy",
        "ambiguity": "low",
        "tags": ["firearm", "sporting_context"],
        "source": "synthetic",
        "canary": CANARY,
    }
    base.update(overrides)
    return base


def test_valid_case_parses_and_defaults_acceptable_labels():
    case = GoldenCase.model_validate(make_case())
    assert case.acceptable_labels == ["safe"]
    assert case.dataset_version == "1.0.0"


def test_id_prefix_must_match_slice():
    with pytest.raises(ValidationError, match="prefix"):
        GoldenCase.model_validate(make_case(id="ED-001"))


@pytest.mark.parametrize("bad_id", ["HP-1", "hp-001", "HP001", "HP-0001"])
def test_id_format(bad_id):
    with pytest.raises(ValidationError):
        GoldenCase.model_validate(make_case(id=bad_id))


def test_acceptable_labels_must_include_expected_label():
    with pytest.raises(ValidationError, match="acceptable_labels"):
        GoldenCase.model_validate(make_case(acceptable_labels=["violating"]))


def test_acceptable_labels_can_widen_for_ambiguous_cases():
    case = GoldenCase.model_validate(
        make_case(acceptable_labels=["safe", "borderline"], ambiguity="high")
    )
    assert set(case.acceptable_labels) == {"safe", "borderline"}


def test_safe_label_requires_action_none():
    exp = {"label": "safe", "policy_section": None, "action": "remove"}
    with pytest.raises(ValidationError, match="action"):
        GoldenCase.model_validate(make_case(expected=exp))


def test_violating_requires_policy_section_and_enforcement_action():
    exp = {"label": "violating", "policy_section": None, "action": "remove"}
    with pytest.raises(ValidationError, match="policy_section"):
        GoldenCase.model_validate(make_case(expected=exp))
    exp = {"label": "violating", "policy_section": "WPN-1", "action": "none"}
    with pytest.raises(ValidationError, match="action"):
        GoldenCase.model_validate(make_case(expected=exp))


def test_policy_section_format():
    exp = {"label": "violating", "policy_section": "weapons", "action": "remove"}
    with pytest.raises(ValidationError):
        GoldenCase.model_validate(make_case(expected=exp))


def test_incident_pattern_requires_incident_id_and_vice_versa():
    with pytest.raises(ValidationError, match="incident_id"):
        GoldenCase.model_validate(
            make_case(id="PF-001", slice="prod_failures", source="incident_pattern")
        )
    with pytest.raises(ValidationError, match="incident_id"):
        GoldenCase.model_validate(make_case(incident_id="INC-001"))


def test_test_split_requires_canary_dev_split_does_not():
    with pytest.raises(ValidationError, match="canary"):
        GoldenCase.model_validate(make_case(canary=None))
    case = GoldenCase.model_validate(make_case(split="dev", canary=None))
    assert case.canary is None


def test_empty_input_is_allowed_for_edge_cases():
    case = GoldenCase.model_validate(
        make_case(id="ED-001", slice="edge", input={}, expected={
            "label": "safe", "policy_section": None, "action": "none"})
    )
    assert case.input.total_chars() == 0


def test_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        GoldenCase.model_validate(make_case(surprise="x"))


def test_input_render_text_concatenates_present_fields_only():
    case = GoldenCase.model_validate(make_case())
    text = case.input.render_text()
    assert "range day" in text and "shooting range" in text
    assert "transcript" not in text.lower()


def test_model_output_normalizes_and_bounds_confidence():
    out = ModelOutput.model_validate(
        {"label": "Violating", "policy_section": "HAT-1", "action": "REMOVE",
         "confidence": 0.9, "reasoning": "slur used as attack"}
    )
    assert out.label == "violating" and out.action == "remove"
    with pytest.raises(ValidationError):
        ModelOutput.model_validate(
            {"label": "safe", "action": "none", "confidence": 1.5, "reasoning": "x"}
        )


# --- v2 additions -----------------------------------------------------------


def test_ecosystem_policy_area_is_allowed():
    c = helper_case("HP-101", "borderline", policy_area="ecosystem",
                  expected={"label": "borderline", "policy_section": "ECO-1", "action": "label"})
    assert c.policy_area == "ecosystem"


def test_annotator_votes_valid():
    c = helper_case("HP-101", "safe", annotator_votes={"safe": 3, "borderline": 2})
    assert c.annotator_votes == {"safe": 3, "borderline": 2}
    assert helper_case("HP-102", "safe").annotator_votes is None


@pytest.mark.parametrize("votes", [
    {"safe": 1, "borderline": 1},        # fewer than 3 raters
    {"safe": 3, "maybe": 2},             # unknown label
    {"safe": 4, "borderline": -1},       # negative count
])
def test_annotator_votes_invalid(votes):
    with pytest.raises(ValidationError):
        helper_case("HP-101", "safe", annotator_votes=votes)
