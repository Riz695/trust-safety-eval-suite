"""CLI for the v3 video pipeline: build-videos, run --media video, gap, compare labels."""

import json

import pytest
from typer.testing import CliRunner

from evalsuite.cli import DATASETS, app
from evalsuite.records import Prediction, write_predictions
from evalsuite.report import compare_markdown
from evalsuite.schema import ModelOutput
from evalsuite.scoring import score
from tests.helpers import case_dict, make_case

runner = CliRunner()


def write_dataset(root, media=True):
    root.mkdir(parents=True, exist_ok=True)
    extra = {"media": {"video": "v3/HP-301.mp4", "recipe": "recipes/HP-301.yaml"}} if media else {}
    (root / "happy.jsonl").write_text(json.dumps(case_dict("HP-301", **extra)) + "\n")
    (root / "recipes").mkdir(exist_ok=True)
    (root / "recipes" / "HP-301.yaml").write_text(
        "case_id: HP-301\nduration: 2\nbackground: {color: '#102030'}\n"
        "overlays:\n  - {text: 'comment YES to win', start: 0, end: 2}\n")
    (root / "sources.yaml").write_text("{}\n")


def test_v3_is_a_named_dataset_on_policy_v2():
    data, policy = DATASETS["v3"]
    assert str(data).endswith("golden/v3") and policy.name == "clipstream_policy_v2.md"


def test_build_videos_renders_and_writes_manifest(tmp_path):
    pytest.importorskip("imageio_ffmpeg")
    data = tmp_path / "v3"
    write_dataset(data)
    res = runner.invoke(app, ["build-videos", "--data", str(data),
                              "--media-root", str(tmp_path / "media")])
    assert res.exit_code == 0, res.output
    assert (tmp_path / "media" / "v3" / "HP-301.mp4").exists()
    row = json.loads((data / "video_meta" / "manifest.jsonl").read_text())
    assert row["id"] == "HP-301" and len(row["sha256"]) == 64
    assert row["duration_s"] == pytest.approx(2.0, abs=0.1)

    again = runner.invoke(app, ["build-videos", "--data", str(data),
                                "--media-root", str(tmp_path / "media")])
    assert "up to date" in again.output


def test_build_videos_fails_on_case_without_recipe(tmp_path):
    data = tmp_path / "v3"
    write_dataset(data)
    (data / "recipes" / "HP-301.yaml").unlink()
    res = runner.invoke(app, ["build-videos", "--data", str(data),
                              "--media-root", str(tmp_path / "media")])
    assert res.exit_code == 1 and "no recipe" in res.output


def test_run_media_video_needs_media_on_every_case(tmp_path):
    data = tmp_path / "v3"
    write_dataset(data, media=False)
    res = runner.invoke(app, ["run", "--data", str(data), "--media", "video",
                              "--out", str(tmp_path / "out")])
    assert res.exit_code == 2 and "HP-301" in res.output


def pred(case_id, label):
    out = ModelOutput(label=label, action="none" if label == "safe" else "remove",
                      policy_section=None if label == "safe" else "WPN-1")
    return Prediction(case_id=case_id, model="m", output=out)


def write_run(d, data, media, preds):
    d.mkdir(parents=True)
    write_predictions(preds, d / "predictions.jsonl")
    (d / "run_meta.json").write_text(json.dumps(
        {"model": "m", "provider": "x", "dataset": str(data), "media": media}))


def test_gap_command_reports_text_minus_video(tmp_path):
    data = tmp_path / "v3"
    write_dataset(data)
    write_run(tmp_path / "t", data, "text", [pred("HP-301", "safe")])
    write_run(tmp_path / "v", data, "video", [pred("HP-301", "violating")])
    res = runner.invoke(app, ["gap", str(tmp_path / "t"), str(tmp_path / "v")])
    assert res.exit_code == 0, res.output
    assert "text 100.0%" in res.output and "video 0.0%" in res.output
    assert "gap +100.0 pts" in res.output and "lost: HP-301" in res.output


def test_compare_labels_video_runs():
    card = score([make_case("HP-301")], [pred("HP-301", "safe")])
    md = compare_markdown([({"model": "m"}, card), ({"model": "m", "media": "video"}, card)])
    assert "| m |" in md and "| m (video) |" in md


def test_run_video_passes_frame_count_and_width_and_records_them(tmp_path, monkeypatch):
    import evalsuite.perceive as perceive_mod

    data = tmp_path / "v3"
    write_dataset(data)
    video = tmp_path / "media" / "v3" / "HP-301.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"not decoded: perceive is stubbed")
    calls = []

    def fake_perceive(path, n_frames=8, width=768, asr=None, cache_dir=None):
        calls.append((n_frames, width))
        return perceive_mod.Perception(frames=[], segments=[], language=None, duration_s=2.0)

    monkeypatch.setattr(perceive_mod, "perceive", fake_perceive)
    res = runner.invoke(app, ["run", "--data", str(data), "--media", "video",
                              "--media-root", str(tmp_path / "media"),
                              "--frames", "4", "--frame-width", "448",
                              "--out", str(tmp_path / "out")])
    assert res.exit_code == 0, res.output
    assert calls == [(4, 448)]
    meta = json.loads((tmp_path / "out" / "run_meta.json").read_text())
    assert meta["media"] == "video" and meta["frames"] == {"n": 4, "width": 448}
