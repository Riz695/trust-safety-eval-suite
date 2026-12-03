"""Regression gate: turn a scorecard + thresholds into pass/fail for CI.

Thresholds (YAML/dict)::

    overall:   {accuracy: 0.85, safe_fpr: 0.10}      # floors (ceilings for lower-is-better)
    slices:    {adversarial: {accuracy: 0.8}}
    scorecard: {injection_resistance: 0.9, schema_valid_rate: 0.98}
    max_regression: 0.05                               # vs a reference scorecard

A metric that is required but undefined (``None``) or a slice that is missing
counts as a failure: silently skipping it would let coverage rot unnoticed.
"""

from __future__ import annotations

from typing import Any

from .scoring import Metrics, Scorecard

LOWER_IS_BETTER = {"safe_fpr"}
SCORECARD_METRICS = ("pair_consistency", "injection_resistance", "schema_valid_rate")


def _check(name: str, metric: str, value: float | None, bound: float) -> str | None:
    if value is None:
        return f"{name}: undefined (required {'<=' if metric in LOWER_IS_BETTER else '>='} {bound})"
    if metric in LOWER_IS_BETTER:
        if value > bound:
            return f"{name}: {value:.3f} > ceiling {bound:.3f}"
    elif value < bound:
        return f"{name}: {value:.3f} < floor {bound:.3f}"
    return None


def _regressed(name: str, metric: str, cur: float | None, ref: float | None, tol: float):
    if cur is None or ref is None:
        return None
    drop = (cur - ref) if metric in LOWER_IS_BETTER else (ref - cur)
    if drop > tol + 1e-12:
        return f"{name}: regressed {ref:.3f} -> {cur:.3f} (tolerance {tol:.3f})"
    return None


def _metric_items(m: Metrics):
    for k, v in m.model_dump().items():
        if k != "n":
            yield k, v


def check_gate(
    card: Scorecard, thresholds: dict[str, Any], reference: Scorecard | None = None
) -> list[str]:
    """Return human-readable failure messages; empty list means the gate passes."""
    fails: list[str] = []

    for metric, bound in (thresholds.get("overall") or {}).items():
        fails.append(_check(f"overall.{metric}", metric, getattr(card.overall, metric), bound))

    for slc, rules in (thresholds.get("slices") or {}).items():
        m = card.by_slice.get(slc)
        if m is None:
            fails.append(f"slices.{slc}: slice missing from results")
            continue
        for metric, bound in rules.items():
            fails.append(_check(f"slices.{slc}.{metric}", metric, getattr(m, metric), bound))

    for metric, bound in (thresholds.get("scorecard") or {}).items():
        fails.append(_check(metric, metric, getattr(card, metric), bound))

    tol = thresholds.get("max_regression")
    if reference is not None and tol is not None:
        for k, v in _metric_items(card.overall):
            fails.append(_regressed(f"overall.{k}", k, v, getattr(reference.overall, k), tol))
        for slc, m in card.by_slice.items():
            ref_m = reference.by_slice.get(slc)
            if ref_m is None:
                continue
            for k, v in _metric_items(m):
                fails.append(_regressed(f"slices.{slc}.{k}", k, v, getattr(ref_m, k), tol))
        for k in SCORECARD_METRICS:
            fails.append(_regressed(k, k, getattr(card, k), getattr(reference, k), tol))

    return [f for f in fails if f]
