"""Load, validate, filter and write golden cases stored as JSONL."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

from pydantic import ValidationError

from .schema import GoldenCase


class DatasetError(ValueError):
    """Raised when a dataset file cannot be loaded or fails validation."""


def _files(path: Path) -> list[Path]:
    if not path.exists():
        raise DatasetError(f"dataset path does not exist: {path}")
    if path.is_file():
        return [path]
    return sorted(path.glob("*.jsonl"))


def load_cases(path: str | Path) -> list[GoldenCase]:
    """Load every case under ``path`` (a .jsonl file or a directory of them).

    Fails on the first invalid row with ``file:line`` in the message, and on
    duplicate ids across files.
    """
    cases: list[GoldenCase] = []
    seen: dict[str, str] = {}
    for f in _files(Path(path)):
        with f.open(encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                where = f"{f.name}:{lineno}"
                try:
                    case = GoldenCase.model_validate(json.loads(line))
                except json.JSONDecodeError as e:
                    raise DatasetError(f"{where}: invalid JSON: {e}") from e
                except ValidationError as e:
                    raise DatasetError(f"{where}: {e}") from e
                if case.id in seen:
                    raise DatasetError(
                        f"{where}: duplicate id {case.id} (first in {seen[case.id]})"
                    )
                seen[case.id] = where
                cases.append(case)
    return cases


def filter_cases(
    cases: Iterable[GoldenCase],
    slices: Sequence[str] | None = None,
    splits: Sequence[str] | None = None,
    tags: Sequence[str] | None = None,
    policy_areas: Sequence[str] | None = None,
) -> list[GoldenCase]:
    """Keep cases matching every given filter; ``tags`` matches if any tag overlaps."""
    out = []
    for c in cases:
        if slices and c.slice not in slices:
            continue
        if splits and c.split not in splits:
            continue
        if policy_areas and c.policy_area not in policy_areas:
            continue
        if tags and not set(tags) & set(c.tags):
            continue
        out.append(c)
    return out


def write_cases(cases: Iterable[GoldenCase], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for c in cases:
            fh.write(c.model_dump_json(exclude_none=False) + "\n")
