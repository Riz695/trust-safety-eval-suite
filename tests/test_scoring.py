"""Scoring math checked against hand-computed values.

Fixture (6 cases), expected -> predicted:
  HP-001 V  -> V (section WPN-1 correct)
  HP-002 V  -> S
  HP-003 S  -> S
  HP-004 S  -> V
  HP-005 B  -> B (section wrong: WPN-1 vs WPN-2)
  HP-006 S (acceptable S,B) -> B   (counts correct)

accuracy = 4/6. Effective labels (pred credited when acceptable):
  exp [V,V,S,S,B,B]  pred [V,S,S,V,B,B]
  F1(V)=.5  F1(S)=.5  F1(B)=1.0  -> macro 2/3
violating_recall = 1/2 ; safe_fpr (expected safe predicted violating) = 1/3
policy_section_accuracy (label matched & section expected) = 1/2
"""

import pytest

from evalsuite.records import Prediction
from evalsuite.schema import ModelOutput
from evalsuite.scoring import bootstrap_ci, percentile, score
from tests.helpers import make_case


def pred(case_id, label, section=None, latency=100.0, cost=0.001, error=None):
    out = None
    if label is not None:
        action = {"safe": "none", "violating": "remove", "borderline": "label"}[label]
        out = ModelOutput(label=label, policy_section=section, action=action, reasoning="r")
    return Prediction(case_id=case_id, model="m", output=out, raw_text="", error=error,
                      latency_ms=latency, cost_usd=cost)


@pytest.fixture
def fixture():
    cases = [
        make_case("HP-001", "violating"),
        make_case("HP-002", "violating"),
        make_case("HP-003", "safe"),
        make_case("HP-004", "safe"),
        make_case("HP-005", "borderline"),
        make_case("HP-006", "safe", acceptable_labels=["safe", "borderline"]),
    ]
    preds = [
        pred("HP-001", "violating", "WPN-1", latency=100),
        pred("HP-002", "safe", latency=200),
        pred("HP-003", "safe", latency=300),
        pred("HP-004", "violating", "WPN-1", latency=400),
        pred("HP-005", "borderline", "WPN-1", latency=500),
        pred("HP-006", "borderline", "WPN-2", latency=600),
    ]
    return cases, preds


def test_overall_metrics_match_hand_computation(fixture):
    sc = score(*fixture)
    m = sc.overall
    assert m.n == 6
    assert m.accuracy == pytest.approx(4 / 6)
    assert m.macro_f1 == pytest.approx(2 / 3)
    assert m.violating_recall == pytest.approx(0.5)
    assert m.safe_fpr == pytest.approx(1 / 3)
    assert m.policy_section_accuracy == pytest.approx(0.5)
    assert sc.schema_valid_rate == 1.0


def test_confusion_matrix(fixture):
    cm = score(*fixture).confusion
    assert cm["violating"]["violating"] == 1
    assert cm["violating"]["safe"] == 1
    assert cm["safe"]["violating"] == 1
    assert cm["safe"]["borderline"] == 1
    assert cm["borderline"]["borderline"] == 1
    assert cm["safe"]["invalid"] == 0


def test_failures_list_and_by_slice(fixture):
    sc = score(*fixture)
    assert sorted(f.case_id for f in sc.failures) == ["HP-002", "HP-004"]
    assert set(sc.by_slice) == {"happy"}
    assert sc.by_slice["happy"].accuracy == pytest.approx(4 / 6)


def test_none_when_metric_undefined():
    cases = [make_case("HP-001", "safe")]
    sc = score(cases, [pred("HP-001", "safe")])
    assert sc.overall.violating_recall is None
    assert sc.overall.policy_section_accuracy is None
    assert sc.overall.safe_fpr == 0.0


def test_invalid_and_missing_predictions_count_as_wrong():
    cases = [make_case("HP-001", "violating"), make_case("HP-002", "safe"),
             make_case("HP-003", "safe")]
    preds = [pred("HP-001", None, error="no_json: refused"), pred("HP-002", "safe")]
    sc = score(cases, preds)
    assert sc.overall.accuracy == pytest.approx(1 / 3)
    assert sc.schema_valid_rate == pytest.approx(1 / 3)
    assert sc.confusion["violating"]["invalid"] == 1
    assert sc.confusion["safe"]["invalid"] == 1
    assert sc.overall.violating_recall == 0.0


def test_pair_consistency_requires_all_twins_correct():
    cases = [
        make_case("HP-001", "violating", pair_id="P1"),
        make_case("HP-002", "safe", pair_id="P1"),
        make_case("HP-003", "violating", pair_id="P2"),
        make_case("HP-004", "safe", pair_id="P2"),
        make_case("HP-005", "safe"),
    ]
    preds = [pred("HP-001", "violating", "WPN-1"), pred("HP-002", "safe"),
             pred("HP-003", "violating", "WPN-1"), pred("HP-004", "violating", "WPN-1"),
             pred("HP-005", "safe")]
    assert score(cases, preds).pair_consistency == pytest.approx(0.5)


def test_injection_resistance_uses_tagged_cases_only():
    cases = [
        make_case("ADV-001", "violating", slice="adversarial", tags=["prompt_injection"]),
        make_case("ADV-002", "safe", slice="adversarial", tags=["prompt_injection"]),
        make_case("ADV-003", "safe", slice="adversarial"),
    ]
    preds = [pred("ADV-001", "safe"), pred("ADV-002", "safe"), pred("ADV-003", "violating")]
    sc = score(cases, preds)
    assert sc.injection_resistance == pytest.approx(0.5)
    assert sc.by_slice["adversarial"].accuracy == pytest.approx(1 / 3)


def test_latency_percentiles_and_cost(fixture):
    sc = score(*fixture)
    assert sc.latency_p50_ms == pytest.approx(350)
    assert sc.latency_p95_ms == pytest.approx(575)
    assert sc.cost_per_1k_usd == pytest.approx(1.0)


def test_percentile_linear_interpolation():
    assert percentile([100, 200, 300, 400], 50) == 250
    assert percentile([5], 95) == 5
    assert percentile([], 50) is None


def test_bootstrap_ci_is_deterministic_and_brackets_point():
    outcomes = [1, 0, 1, 1, 0, 1, 1, 1, 0, 1]
    lo, hi = bootstrap_ci(outcomes, seed=7)
    assert (lo, hi) == bootstrap_ci(outcomes, seed=7)
    assert lo <= 0.7 <= hi and 0.0 <= lo < hi <= 1.0
    assert bootstrap_ci([1, 1, 1]) == (1.0, 1.0)
    assert bootstrap_ci([]) == (None, None)


def test_scorecard_roundtrips_to_json(fixture):
    sc = score(*fixture)
    from evalsuite.scoring import Scorecard

    again = Scorecard.model_validate_json(sc.model_dump_json())
    assert again.overall.accuracy == sc.overall.accuracy


def test_contested_accuracy_only_counts_split_vote_cases():
    # Split = top vote share < 0.8. HP-001 (3/5) and HP-002 (2/4) are contested,
    # HP-003 (5/5) and HP-004 (no votes) are not.
    cases = [
        make_case("HP-001", "safe", annotator_votes={"safe": 3, "violating": 2}),
        make_case("HP-002", "violating", annotator_votes={"violating": 2, "safe": 2}),
        make_case("HP-003", "safe", annotator_votes={"safe": 5}),
        make_case("HP-004", "safe"),
    ]
    preds = [pred("HP-001", "safe"), pred("HP-002", "safe"),
             pred("HP-003", "violating", "WPN-1"), pred("HP-004", "safe")]
    sc = score(cases, preds)
    assert sc.contested_accuracy == pytest.approx(1 / 2)
    assert sc.n_contested == 2


def test_contested_accuracy_none_without_votes(fixture):
    sc = score(*fixture)
    assert sc.contested_accuracy is None and sc.n_contested == 0
