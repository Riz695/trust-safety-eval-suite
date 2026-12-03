import json

import pytest

from evalsuite.dataset import DatasetError, filter_cases, load_cases, write_cases
from evalsuite.schema import CANARY
from tests.helpers import case_dict


def _write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_load_directory_reads_all_jsonl_sorted(tmp_path):
    _write_jsonl(tmp_path / "b_edge.jsonl", [case_dict("ED-001", slice="edge")])
    _write_jsonl(tmp_path / "a_happy.jsonl", [case_dict("HP-001"), case_dict("HP-002")])
    (tmp_path / "notes.txt").write_text("ignored")
    cases = load_cases(tmp_path)
    assert [c.id for c in cases] == ["HP-001", "HP-002", "ED-001"]


def test_load_single_file_and_skips_blank_lines(tmp_path):
    p = tmp_path / "x.jsonl"
    p.write_text(json.dumps(case_dict("HP-001")) + "\n\n", encoding="utf-8")
    assert len(load_cases(p)) == 1


def test_invalid_row_reports_file_and_line(tmp_path):
    bad = case_dict("HP-002")
    bad["expected"]["label"] = "nope"
    _write_jsonl(tmp_path / "h.jsonl", [case_dict("HP-001"), bad])
    with pytest.raises(DatasetError, match=r"h\.jsonl:2"):
        load_cases(tmp_path)


def test_malformed_json_reports_line(tmp_path):
    (tmp_path / "h.jsonl").write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(DatasetError, match=r"h\.jsonl:1"):
        load_cases(tmp_path)


def test_duplicate_ids_rejected(tmp_path):
    _write_jsonl(tmp_path / "h.jsonl", [case_dict("HP-001"), case_dict("HP-001")])
    with pytest.raises(DatasetError, match="duplicate id"):
        load_cases(tmp_path)


def test_missing_path_raises(tmp_path):
    with pytest.raises(DatasetError):
        load_cases(tmp_path / "nope")


def test_filter_by_slice_split_tag_area(tmp_path):
    cases = [
        case_dict("HP-001", tags=["firearm"]),
        case_dict("HP-002", split="dev", canary=None, policy_area="hate"),
        case_dict("ADV-001", slice="adversarial", tags=["prompt_injection"]),
    ]
    _write_jsonl(tmp_path / "x.jsonl", cases)
    loaded = load_cases(tmp_path)
    assert [c.id for c in filter_cases(loaded, slices=["happy"])] == ["HP-001", "HP-002"]
    assert [c.id for c in filter_cases(loaded, splits=["dev"])] == ["HP-002"]
    assert [c.id for c in filter_cases(loaded, tags=["prompt_injection"])] == ["ADV-001"]
    assert [c.id for c in filter_cases(loaded, policy_areas=["hate"])] == ["HP-002"]
    assert len(filter_cases(loaded)) == 3


def test_write_then_load_roundtrip(tmp_path):
    _write_jsonl(tmp_path / "x.jsonl", [case_dict("HP-001")])
    cases = load_cases(tmp_path)
    out = tmp_path / "out" / "y.jsonl"
    write_cases(cases, out)
    again = load_cases(out)
    assert again == cases
    assert CANARY in out.read_text()
