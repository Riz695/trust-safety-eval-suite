"""Run a provider over golden cases: concurrent, retried, cached."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .parser import parse_model_output
from .prompt import build_user_prompt
from .providers.base import Completion, Image, Provider, ProviderError, price_usd
from .records import Prediction
from .schema import GoldenCase


def _cache_key(provider: Provider, system: str, user: str, images: Sequence[Image] = ()) -> str:
    parts = [provider.name, provider.model, system, user]
    if images:  # text-only keys stay as they were, so older caches still hit
        parts.append([[i.label, i.media_type, hashlib.sha256(i.data).hexdigest()]
                      for i in images])
    blob = json.dumps(parts, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _cache_get(cache_dir: Path | None, key: str) -> Completion | None:
    if cache_dir is None:
        return None
    f = cache_dir / f"{key}.json"
    if not f.exists():
        return None
    return Completion(**json.loads(f.read_text(encoding="utf-8")))


def _cache_put(cache_dir: Path | None, key: str, comp: Completion) -> None:
    if cache_dir is None:
        return
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / f"{key}.json").write_text(json.dumps(comp.__dict__), encoding="utf-8")


def _call(provider, system, user, max_retries, sleep, images=None) -> Completion:
    attempt = 0
    while True:
        try:
            if images:
                return provider.complete(system, user, images=images)
            return provider.complete(system, user)
        except ProviderError:
            if attempt >= max_retries:
                raise
            sleep(min(2**attempt, 30))
            attempt += 1


def run_eval(
    cases: Sequence[GoldenCase],
    provider: Provider,
    system_prompt: str,
    concurrency: int = 4,
    max_retries: int = 2,
    cache_dir: str | Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
    on_result: Callable[[Prediction], None] | None = None,
    render: Callable[[GoldenCase], tuple[str, list[Image]]] | None = None,
) -> list[Prediction]:
    """Classify every case. Never raises for a single bad case: errors are recorded.

    ``render`` turns a case into (user message, images); the default is the text rendering
    of ``case.input`` with no images. v3 passes a renderer built from video perception.
    """
    cache = Path(cache_dir) if cache_dir else None

    def one(case: GoldenCase) -> Prediction:
        if render is None:
            user, images = build_user_prompt(case.input), []
        else:
            user, images = render(case)
        key = _cache_key(provider, system_prompt, user, images)
        start = time.perf_counter()
        comp = _cache_get(cache, key)
        cached = comp is not None
        if comp is None:
            try:
                comp = _call(provider, system_prompt, user, max_retries, sleep, images)
            except ProviderError as e:
                pred = Prediction(case_id=case.id, model=provider.model, output=None,
                                  error=f"provider_error: {e}",
                                  latency_ms=(time.perf_counter() - start) * 1000)
                if on_result:
                    on_result(pred)
                return pred
            _cache_put(cache, key, comp)
        latency = (time.perf_counter() - start) * 1000

        if comp.stop_reason == "refusal":
            parsed_out, error = None, "refusal: model declined to classify"
        else:
            parsed = parse_model_output(comp.text)
            parsed_out, error = parsed.output, parsed.error
        cost = comp.cost_usd
        if cost is None:
            cost = price_usd(provider.model, comp.input_tokens, comp.output_tokens)
        pred = Prediction(
            case_id=case.id, model=provider.model, output=parsed_out, raw_text=comp.text,
            error=error, latency_ms=None if cached else latency,
            input_tokens=comp.input_tokens, output_tokens=comp.output_tokens, cost_usd=cost,
        )
        if on_result:
            on_result(pred)
        return pred

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        return list(pool.map(one, cases))
