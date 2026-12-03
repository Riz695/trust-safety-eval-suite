from evalsuite.gate import check_gate
from evalsuite.scoring import Metrics, Scorecard


def card(acc=0.9, fpr=0.05, happy_acc=0.95, inj=0.9, valid=1.0):
    m = Metrics(n=10, accuracy=acc, macro_f1=acc, violating_recall=acc, safe_fpr=fpr,
                policy_section_accuracy=None)
    h = Metrics(n=5, accuracy=happy_acc, macro_f1=happy_acc, violating_recall=1.0,
                safe_fpr=0.0, policy_section_accuracy=None)
    return Scorecard(overall=m, by_slice={"happy": h}, by_policy_area={}, confusion={},
                     pair_consistency=0.8, injection_resistance=inj, schema_valid_rate=valid,
                     accuracy_ci=(0.8, 0.95), latency_p50_ms=None, latency_p95_ms=None,
                     cost_per_1k_usd=None, failures=[])


THRESHOLDS = {
    "overall": {"accuracy": 0.85, "safe_fpr": 0.10},
    "slices": {"happy": {"accuracy": 0.9}},
    "scorecard": {"injection_resistance": 0.8, "schema_valid_rate": 0.95},
    "max_regression": 0.05,
}


def test_passes_when_all_floors_met():
    assert check_gate(card(), THRESHOLDS) == []


def test_floor_violations_reported():
    fails = check_gate(card(acc=0.8, happy_acc=0.5, inj=0.5, valid=0.9), THRESHOLDS)
    joined = "\n".join(fails)
    assert "overall.accuracy" in joined
    assert "slices.happy.accuracy" in joined
    assert "injection_resistance" in joined
    assert "schema_valid_rate" in joined
    assert len(fails) == 4


def test_lower_is_better_metric_uses_ceiling():
    fails = check_gate(card(fpr=0.2), THRESHOLDS)
    assert len(fails) == 1 and "overall.safe_fpr" in fails[0]


def test_missing_slice_or_none_metric_is_a_failure():
    th = {"slices": {"edge": {"accuracy": 0.5}}}
    assert any("edge" in f for f in check_gate(card(), th))
    th = {"overall": {"policy_section_accuracy": 0.5}}
    assert any("policy_section_accuracy" in f for f in check_gate(card(), th))


def test_regression_vs_reference():
    ref = card(acc=0.95, happy_acc=0.99, fpr=0.01)
    fails = check_gate(card(acc=0.88, happy_acc=0.97, fpr=0.08), {"max_regression": 0.05},
                       reference=ref)
    joined = "\n".join(fails)
    assert "overall.accuracy" in joined  # dropped 0.07
    assert "slices.happy.accuracy" not in joined  # dropped 0.02 only
    assert "overall.safe_fpr" in joined  # rose 0.07


def test_improvement_is_never_a_regression():
    ref = card(acc=0.5, fpr=0.5)
    assert check_gate(card(acc=0.9, fpr=0.01), {"max_regression": 0.0}, reference=ref) == []
