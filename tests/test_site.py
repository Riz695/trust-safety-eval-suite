"""The static explorer's data bundle: every case, every run, predictions joined by id."""

import json

from typer.testing import CliRunner

from evalsuite.cli import app
from evalsuite.records import Prediction, write_predictions
from evalsuite.schema import ModelOutput
from evalsuite.site import build_site_data, parse_sections
from tests.helpers import case_dict

POLICY = """# Policy
**WPN-1: Violating (remove)**
- stuff
**WPN-2: Borderline (label / age_restrict)**
**ECO-3: Violating (remove)**
"""


def _dataset(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    rows = [case_dict("HP-001", "violating"),
            case_dict("HP-002", "safe", input={"caption": "<script>alert(1)</script>"})]
    (d / "happy.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    pol = tmp_path / f"{name}.md"
    pol.write_text(POLICY)
    return d, pol


def _run(results, sub, dataset_dir, model="m1"):
    rd = results / sub
    rd.mkdir(parents=True)
    out = ModelOutput(label="safe", action="none", reasoning="looks fine", confidence=0.7)
    write_predictions([
        Prediction(case_id="HP-001", model=model, output=out, raw_text="", latency_ms=12.0),
        Prediction(case_id="HP-002", model=model, output=None, raw_text="", error="no_json"),
    ], rd / "predictions.jsonl")
    (rd / "run_meta.json").write_text(json.dumps(
        {"provider": "p", "model": model, "dataset": str(dataset_dir), "n_cases": 2,
         "created_at": "2026-12-03T00-00-00Z"}))
    (rd / "scorecard.json").write_text(json.dumps({"overall": {"accuracy": 0.0}}))
    return rd


def test_parse_sections():
    assert parse_sections(POLICY) == {
        "WPN-1": "Violating (remove)",
        "WPN-2": "Borderline (label / age_restrict)",
        "ECO-3": "Violating (remove)",
    }


def test_build_site_data_joins_runs_to_versions(tmp_path):
    d1, p1 = _dataset(tmp_path, "v1")
    d2, p2 = _dataset(tmp_path, "v2")
    results = tmp_path / "results"
    _run(results, "a", d1, "m1")
    _run(results, "v2/b", d2, "m2")
    _run(results, "orphan", tmp_path / "elsewhere", "m3")  # dataset not exported: skipped

    data = build_site_data({"v1": (d1, p1), "v2": (d2, p2)}, results)

    assert set(data["versions"]) == {"v1", "v2"}
    v1 = data["versions"]["v1"]
    assert [c["id"] for c in v1["cases"]] == ["HP-001", "HP-002"]
    assert v1["sections"]["WPN-1"] == "Violating (remove)"
    # raw text is kept as data; escaping is the page's job (textContent only)
    assert v1["cases"][1]["input"]["caption"] == "<script>alert(1)</script>"

    runs = {r["model"]: r for r in data["runs"]}
    assert set(runs) == {"m1", "m2"}
    assert runs["m2"]["version"] == "v2"
    p = runs["m1"]["predictions"]
    assert p["HP-001"]["label"] == "safe" and p["HP-001"]["reasoning"] == "looks fine"
    assert p["HP-002"]["label"] == "invalid" and p["HP-002"]["error"] == "no_json"
    assert runs["m1"]["scorecard"]["overall"]["accuracy"] == 0.0
    json.dumps(data)  # serialisable


def test_export_site_cli(tmp_path, monkeypatch):
    from evalsuite import cli

    d1, p1 = _dataset(tmp_path, "v1")
    monkeypatch.setattr(cli, "DATASETS", {"v1": (d1, p1)})
    results = tmp_path / "results"
    _run(results, "a", d1)
    out = tmp_path / "site" / "data.js"
    r = CliRunner().invoke(app, ["export-site", "--out", str(out), "--results", str(results)])
    assert r.exit_code == 0, r.output
    text = out.read_text()
    assert text.startswith("window.EVAL_DATA = ")
    payload = json.loads(text.removeprefix("window.EVAL_DATA = ").rstrip().rstrip(";"))
    assert len(payload["versions"]["v1"]["cases"]) == 2 and len(payload["runs"]) == 1
    # CI and Pages regenerate data.js with no flags: the published videos must still play
    assert payload["media_base"] == cli.HF_MEDIA_BASE
    assert cli.HF_MEDIA_BASE.startswith("https://huggingface.co/datasets/")


def test_video_runs_perception_and_media_base(tmp_path):
    d, p = _dataset(tmp_path, "v3")
    (d / "video_meta").mkdir()
    (d / "video_meta" / "perception.jsonl").write_text(json.dumps(
        {"id": "HP-001", "language": "ms", "duration_s": 4.0, "frame_times": [1.0],
         "transcript": "[0.0-1.0] pedas gila"}) + "\n")
    results = tmp_path / "results"
    rd = _run(results, "v3/video", d)
    meta = json.loads((rd / "run_meta.json").read_text())
    meta["media"] = "video"
    (rd / "run_meta.json").write_text(json.dumps(meta))
    data = build_site_data({"v3": (d, p)}, results, media_base="https://hf.example/videos/")
    v3 = data["versions"]["v3"]
    assert v3["perception"]["HP-001"]["transcript"] == "[0.0-1.0] pedas gila"
    assert data["media_base"] == "https://hf.example/videos/"
    assert data["runs"][0]["media"] == "video"


def test_media_base_defaults_to_none_and_text_runs(tmp_path):
    d, p = _dataset(tmp_path, "v1")
    results = tmp_path / "results"
    _run(results, "a", d)
    data = build_site_data({"v1": (d, p)}, results)
    assert data["media_base"] is None
    assert data["runs"][0]["media"] == "text"
    assert data["versions"]["v1"]["perception"] == {}
