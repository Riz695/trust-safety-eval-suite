"""Robustly extract a :class:`ModelOutput` from raw model text.

Models wrap JSON in code fences, add prose, or refuse outright. We scan for
every balanced top-level ``{...}`` object (string-aware, so braces inside
quoted reasoning don't confuse us) and return the first one that validates.
Failures are classified so the report can separate "refused / no JSON" from
"JSON but wrong schema".
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import ValidationError

from .schema import ModelOutput


@dataclass(frozen=True)
class ParseResult:
    output: ModelOutput | None
    error: str | None

    @property
    def ok(self) -> bool:
        return self.output is not None


def _candidate_objects(text: str) -> list[str]:
    objs, depth, start, in_str, esc = [], 0, -1, False, False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"' and depth > 0:
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0:
                objs.append(text[start : i + 1])
    return objs


def parse_model_output(text: str | None) -> ParseResult:
    if not text or not text.strip():
        return ParseResult(None, "empty: model returned no text")

    dicts = []
    for chunk in _candidate_objects(text):
        try:
            obj = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            dicts.append(obj)
    if not dicts:
        return ParseResult(None, "no_json: no JSON object found in output")

    last_err = ""
    for obj in dicts:
        try:
            return ParseResult(ModelOutput.model_validate(obj), None)
        except ValidationError as e:
            last_err = "; ".join(
                f"{'.'.join(map(str, er['loc']))}: {er['msg']}" for er in e.errors()
            )
    return ParseResult(None, f"schema: {last_err}")
