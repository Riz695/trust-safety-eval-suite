"""Render a scorecard as a self-contained HTML report, and compare runs as Markdown."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .records import Prediction
from .schema import LABELS, GoldenCase
from .scoring import INVALID, Scorecard

_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{100 * v:.1f}%"


def _num(v: float | None, fmt: str = "{:.0f}") -> str:
    return "—" if v is None else fmt.format(v)


_ENV.filters["pct"] = _pct
_ENV.filters["num"] = _num


def render_report(
    meta: dict, card: Scorecard, cases: Sequence[GoldenCase], preds: Sequence[Prediction]
) -> str:
    by_id = {c.id: c for c in cases}
    pred_by_id = {p.case_id: p for p in preds}
    failures = [
        {"f": f, "case": by_id.get(f.case_id), "pred": pred_by_id.get(f.case_id)}
        for f in card.failures
    ]
    max_cell = max((v for row in card.confusion.values() for v in row.values()), default=1) or 1
    return _ENV.get_template("report.html.j2").render(
        meta=meta, card=card, failures=failures, labels=LABELS,
        pred_labels=(*LABELS, INVALID), max_cell=max_cell,
    )


COLUMNS = [
    ("Accuracy", lambda c: c.overall.accuracy),
    ("Macro-F1", lambda c: c.overall.macro_f1),
    ("Violating recall", lambda c: c.overall.violating_recall),
    ("Safe FPR ↓", lambda c: c.overall.safe_fpr),
    ("Injection resist.", lambda c: c.injection_resistance),
    ("Pair consistency", lambda c: c.pair_consistency),
    ("Adversarial acc.", lambda c: c.by_slice["adversarial"].accuracy
        if "adversarial" in c.by_slice else None),
    ("Prod-failure acc.", lambda c: c.by_slice["prod_failures"].accuracy
        if "prod_failures" in c.by_slice else None),
    ("Contested acc.", lambda c: c.contested_accuracy),
]


def compare_markdown(runs: Sequence[tuple[dict, Scorecard]]) -> str:
    head = "| Model | " + " | ".join(name for name, _ in COLUMNS) + " | Cost / 1k |"
    sep = "|" + "---|" * (len(COLUMNS) + 2)
    rows = []
    for meta, card in runs:
        cells = [_pct(fn(card)) for _, fn in COLUMNS]
        cost = "—" if card.cost_per_1k_usd is None else f"${card.cost_per_1k_usd:.2f}"
        name = meta.get("model", "?") + (" (video)" if meta.get("media") == "video" else "")
        rows.append(f"| {name} | " + " | ".join(cells) + f" | {cost} |")
    return "\n".join([head, sep, *rows]) + "\n"
