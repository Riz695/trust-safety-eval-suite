"""scripts/publish_hf.py: the Hugging Face configs read one combined file per golden set."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("publish_hf", ROOT / "scripts" / "publish_hf.py")
publish_hf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish_hf)


def test_combined_cases_concatenate_every_slice_but_not_pending(tmp_path):
    (tmp_path / "pending").mkdir()
    (tmp_path / "happy.jsonl").write_text('{"id": "HP-1"}\n')
    (tmp_path / "edge.jsonl").write_text('{"id": "ED-1"}')  # no trailing newline
    (tmp_path / "pending" / "x.jsonl").write_text('{"id": "PF-9"}\n')
    rows = [json.loads(line) for line in publish_hf.combined_cases(tmp_path).splitlines()]
    assert sorted(r["id"] for r in rows) == ["ED-1", "HP-1"]


def test_card_configs_point_at_the_combined_files():
    card = (ROOT / "docs" / "hf_dataset_card.md").read_text()
    paths = re.findall(r"path: (\S+)", card)
    assert paths == [f"cases/{v}.jsonl" for v in ("v1", "v2", "v3")]
    assert "split: all" not in card  # `all` is reserved by the datasets library
