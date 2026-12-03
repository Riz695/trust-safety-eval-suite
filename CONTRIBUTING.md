# Contributing

Thanks for helping make moderation evals better. Contributions welcome:

- **New failure patterns.** Algospeak, dog-whistles, injection techniques, new languages.
- **Label disputes.** If you think a golden label is wrong, open a
  [label dispute](.github/ISSUE_TEMPLATE/label_dispute.md).
- **New incidents.** A realistic production failure, plus its regression cases.
- **Providers and metrics.** New model backends, calibration metrics, and similar.

## Development

```bash
uv sync --all-extras
uv run pytest -q          # unit tests + dataset acceptance tests
uv run ruff check .
uv run evalsuite validate
```

This project is **test-first**. For code, write the failing test, then the
implementation. For data, the acceptance tests in `tests/test_golden_dataset.py` define
what a valid dataset is. If your change needs a new rule, add the test first.

## Adding cases

See [docs/adding_cases.md](docs/adding_cases.md). In short: follow the
[annotation guidelines](docs/annotation_guidelines.md), write a rationale, document
ambiguity honestly, add a twin where you can, and never include real slurs, real people,
or real personal data.

## Pull requests

- Keep each PR focused on one change.
- If your change moves the baseline scorecard, regenerate `results/baseline-keyword-v1/`
  in the same PR and explain why it moved.
- Record dataset changes in `CHANGELOG.md`.
