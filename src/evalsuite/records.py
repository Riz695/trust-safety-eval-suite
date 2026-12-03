"""Run-time records produced by the runner and consumed by scoring/reporting."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel

from .schema import ModelOutput


class Prediction(BaseModel):
    case_id: str
    model: str
    output: ModelOutput | None
    raw_text: str = ""
    error: str | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None


def write_predictions(preds: Iterable[Prediction], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for p in preds:
            fh.write(p.model_dump_json() + "\n")


def load_predictions(path: str | Path) -> list[Prediction]:
    with Path(path).open(encoding="utf-8") as fh:
        return [Prediction.model_validate(json.loads(line)) for line in fh if line.strip()]
