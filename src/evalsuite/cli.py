"""Command-line interface: ``evalsuite validate | run | score | report | compare | gate``."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
import yaml

from .dataset import DatasetError, filter_cases, load_cases
from .gate import check_gate
from .prompt import build_system_prompt
from .qa import qa_report
from .records import load_predictions, write_predictions
from .report import compare_markdown, render_report
from .scoring import Scorecard, score

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="Golden-dataset eval harness for LLM content-moderation classifiers.")

DEFAULT_DATA = Path("data/golden/v1")
DEFAULT_POLICY = Path("policies/clipstream_policy_v1.md")


def _load(data: Path):
    try:
        return load_cases(data)
    except DatasetError as e:
        typer.echo(f"ERROR {e}", err=False)
        raise typer.Exit(1) from e


@app.command()
def validate(data: Annotated[Path, typer.Argument()] = DEFAULT_DATA,
             threshold: float = 0.8) -> None:
    """Schema-validate every case and run dataset QA (duplicates, split leakage)."""
    cases = _load(data)
    rep = qa_report(cases, threshold=threshold)
    typer.echo(f"{rep['n_cases']} cases · dev ratio {rep['dev_ratio']}")
    for slc, counts in rep["label_balance"].items():
        typer.echo(f"  {slc:14s} " + "  ".join(f"{k}={v}" for k, v in counts.items()))
    for a, b in rep["exact_duplicates"]:
        typer.echo(f"  EXACT DUPLICATE {a} == {b}")
    for a, b, s in rep["cross_split_near_duplicates"]:
        typer.echo(f"  LEAKAGE {a} ~ {b} (jaccard {s}) across dev/test")
    typer.echo("OK" if rep["ok"] else "FAILED")
    raise typer.Exit(0 if rep["ok"] else 1)


@app.command()
def run(
    provider: Annotated[str, typer.Option(help="baseline | anthropic | openai")] = "baseline",
    model: Annotated[str | None, typer.Option(help="Model id for the provider")] = None,
    data: Path = DEFAULT_DATA,
    policy: Path = DEFAULT_POLICY,
    out: Annotated[Path | None, typer.Option(help="Run directory")] = None,
    slice: Annotated[list[str] | None, typer.Option("--slice")] = None,
    split: Annotated[list[str] | None, typer.Option("--split")] = None,
    tag: Annotated[list[str] | None, typer.Option("--tag")] = None,
    limit: int | None = None,
    concurrency: int = 4,
    effort: Annotated[str | None, typer.Option(help="anthropic only: low..max")] = None,
    cache_dir: Annotated[Path | None, typer.Option(help="Response cache directory")] = None,
) -> None:
    """Run a provider over the golden set and write predictions + scorecard."""
    from .providers import get_provider
    from .runner import run_eval

    cases = filter_cases(_load(data), slices=slice, splits=split, tags=tag)
    if limit:
        cases = cases[:limit]
    kwargs = {"effort": effort} if (effort and provider == "anthropic") else {}
    prov = get_provider(provider, model, **kwargs)
    policy_text = policy.read_text(encoding="utf-8")
    system = build_system_prompt(policy_text)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    out = out or Path("results") / prov.model / stamp

    done = 0
    lock = threading.Lock()

    def progress(_):
        nonlocal done
        with lock:
            done += 1
            if done % 20 == 0 or done == len(cases):
                typer.echo(f"  {done}/{len(cases)}")

    typer.echo(f"Running {prov.name}:{prov.model} on {len(cases)} cases -> {out}")
    preds = run_eval(cases, prov, system, concurrency=concurrency, cache_dir=cache_dir,
                     on_result=progress)
    card = score(cases, preds)

    out.mkdir(parents=True, exist_ok=True)
    write_predictions(preds, out / "predictions.jsonl")
    (out / "scorecard.json").write_text(card.model_dump_json(indent=2), encoding="utf-8")
    meta = {
        "provider": prov.name, "model": prov.model, "effort": effort,
        "dataset": str(data), "policy": str(policy),
        "policy_sha256": hashlib.sha256(policy_text.encode()).hexdigest(),
        "filters": {"slice": slice, "split": split, "tag": tag, "limit": limit},
        "n_cases": len(cases), "created_at": stamp,
    }
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    o = card.overall
    typer.echo(f"accuracy {o.accuracy:.3f} · violating recall {o.violating_recall} · "
               f"safe FPR {o.safe_fpr} · injection resistance {card.injection_resistance}")


@app.command("score")
def score_cmd(run_dir: Path, data: Path = DEFAULT_DATA) -> None:
    """Re-score an existing run (e.g. after a label fix) without calling the model."""
    meta = json.loads((run_dir / "run_meta.json").read_text())
    preds = load_predictions(run_dir / "predictions.jsonl")
    ids = {p.case_id for p in preds}
    cases = [c for c in _load(data) if c.id in ids]
    card = score(cases, preds)
    (run_dir / "scorecard.json").write_text(card.model_dump_json(indent=2), encoding="utf-8")
    typer.echo(f"{meta['model']}: accuracy {card.overall.accuracy:.3f} on {len(cases)} cases")


@app.command()
def report(run_dir: Path, data: Path = DEFAULT_DATA) -> None:
    """Render run_dir/report.html."""
    meta = json.loads((run_dir / "run_meta.json").read_text())
    card = Scorecard.model_validate_json((run_dir / "scorecard.json").read_text())
    preds = load_predictions(run_dir / "predictions.jsonl")
    html = render_report(meta, card, _load(data), preds)
    (run_dir / "report.html").write_text(html, encoding="utf-8")
    typer.echo(f"wrote {run_dir / 'report.html'}")


@app.command()
def compare(run_dirs: list[Path]) -> None:
    """Print a Markdown comparison table of several runs."""
    runs = []
    for d in run_dirs:
        meta = json.loads((d / "run_meta.json").read_text())
        card = Scorecard.model_validate_json((d / "scorecard.json").read_text())
        runs.append((meta, card))
    typer.echo(compare_markdown(runs), nl=False)


@app.command()
def gate(
    scorecard: Path,
    thresholds: Annotated[Path, typer.Option()] = Path("thresholds.yaml"),
    reference: Annotated[Path | None, typer.Option(help="Reference scorecard.json")] = None,
) -> None:
    """Exit non-zero if the scorecard breaks a threshold or regresses vs the reference."""
    card = Scorecard.model_validate_json(scorecard.read_text())
    th = yaml.safe_load(thresholds.read_text()) or {}
    ref = Scorecard.model_validate_json(reference.read_text()) if reference else None
    fails = check_gate(card, th, reference=ref)
    for f in fails:
        typer.echo(f"FAIL {f}")
    typer.echo("GATE PASSED" if not fails else f"GATE FAILED ({len(fails)})")
    raise typer.Exit(1 if fails else 0)


if __name__ == "__main__":
    app()
