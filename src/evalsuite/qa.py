"""Dataset quality checks: duplicates, split leakage, label balance.

Near-duplicate detection uses word 3-gram shingles + Jaccard similarity.
Contrastive twins (same ``pair_id``) are near-duplicates by design and are
exempt. A near-duplicate that crosses the dev/test split is *leakage*: anyone
training on dev would get a free preview of test.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import combinations

from .schema import LABELS, GoldenCase

_PUNCT = re.compile(r"[^\w\s]")
_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WS.sub(" ", _PUNCT.sub(" ", text.lower())).strip()


def shingles(text: str, k: int = 3) -> set[tuple[str, ...]]:
    words = normalize(text).split()
    if len(words) < k:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_exact_duplicates(cases: Sequence[GoldenCase]) -> list[tuple[str, str]]:
    seen: dict[str, str] = {}
    dups = []
    for c in cases:
        key = normalize(c.input.render_text())
        if not key:
            continue  # empty-input edge cases are allowed to be identical in content
        if key in seen:
            dups.append((seen[key], c.id))
        else:
            seen[key] = c.id
    return dups


def find_near_duplicates(
    cases: Sequence[GoldenCase], threshold: float = 0.8, cross_split_only: bool = False
) -> list[tuple[str, str, float]]:
    sh = {c.id: shingles(c.input.render_text()) for c in cases}
    out = []
    for a, b in combinations(cases, 2):
        if a.pair_id and a.pair_id == b.pair_id:
            continue
        if cross_split_only and a.split == b.split:
            continue
        sa, sb = sh[a.id], sh[b.id]
        if not sa or not sb:
            continue
        # cheap size bound: jaccard <= min/max
        if min(len(sa), len(sb)) / max(len(sa), len(sb)) < threshold:
            continue
        sim = jaccard(sa, sb)
        if sim >= threshold:
            out.append((a.id, b.id, round(sim, 3)))
    return out


def label_balance(cases: Sequence[GoldenCase]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for c in cases:
        out.setdefault(c.slice, {lab: 0 for lab in LABELS})[c.expected.label] += 1
    return dict(sorted(out.items()))


def qa_report(cases: Sequence[GoldenCase], threshold: float = 0.8) -> dict:
    exact = find_exact_duplicates(cases)
    near = find_near_duplicates(cases, threshold=threshold)
    cross = [t for t in near if _split(cases, t[0]) != _split(cases, t[1])]
    n_dev = sum(c.split == "dev" for c in cases)
    return {
        "n_cases": len(cases),
        "dev_ratio": round(n_dev / len(cases), 3) if cases else None,
        "label_balance": label_balance(cases),
        "exact_duplicates": exact,
        "near_duplicates": near,
        "cross_split_near_duplicates": cross,
        "ok": not exact and not cross,
    }


def _split(cases: Sequence[GoldenCase], cid: str) -> str:
    return next(c.split for c in cases if c.id == cid)
