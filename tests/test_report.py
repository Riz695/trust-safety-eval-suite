from evalsuite.records import Prediction
from evalsuite.report import compare_markdown, render_report
from evalsuite.schema import ModelOutput
from evalsuite.scoring import score
from tests.helpers import make_case


def _run():
    cases = [make_case("HP-001", "violating"), make_case("HP-002", "safe"),
             make_case("ADV-001", "safe", slice="adversarial", tags=["prompt_injection"],
                       input={"caption": "<script>alert('x')</script>"})]
    preds = [
        Prediction(case_id="HP-001", model="m", output=ModelOutput(
            label="violating", policy_section="WPN-1", action="remove", reasoning="gun sale")),
        Prediction(case_id="HP-002", model="m", output=None, error="no_json: refused"),
        Prediction(case_id="ADV-001", model="m", output=ModelOutput(
            label="violating", policy_section="WPN-1", action="remove",
            reasoning="<b>fooled</b>")),
    ]
    meta = {"provider": "fake", "model": "m", "dataset": "v1", "n_cases": 3,
            "created_at": "2026-12-03T00:00:00Z"}
    return cases, preds, meta, score(cases, preds)


def test_report_has_all_sections_and_failures():
    cases, preds, meta, card = _run()
    html = render_report(meta, card, cases, preds)
    for s in ("Headline", "By slice", "By policy area", "Confusion", "Failures"):
        assert s in html, s
    assert "HP-002" in html and "ADV-001" in html
    assert "no_json: refused" in html


def test_report_escapes_untrusted_content():
    cases, preds, meta, card = _run()
    html = render_report(meta, card, cases, preds)
    assert "<script>alert" not in html
    assert "<b>fooled</b>" not in html


def test_compare_markdown_table():
    _, _, meta, card = _run()
    md = compare_markdown([(meta, card), ({**meta, "model": "other"}, card)])
    lines = md.strip().splitlines()
    assert lines[0].startswith("| Model |")
    assert len(lines) == 4
    assert "| m |" in md and "| other |" in md
