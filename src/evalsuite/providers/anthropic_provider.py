"""Claude via the official Anthropic Python SDK.

* The system prompt (policy) is marked for prompt caching, so the same policy
  is billed at the cache-read rate after the first case.
* ``effort`` is passed through ``output_config``. Classification often holds up
  at lower effort; sweep it with ``--effort`` and compare scorecards.
* Server-side refusal fallbacks are on by default for models that support
  them. A moderation classifier sees hateful and violent text by design, and a
  refusal would otherwise show up as a missing label. Refusals that survive
  the fallback chain are recorded (``stop_reason == "refusal"``) and scored as
  invalid outputs, so they stay visible in the report.
"""

from __future__ import annotations

import base64

from .base import PRICES, Completion, Image, ProviderError

FALLBACK_MODELS = {"claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        effort: str | None = None,
        max_tokens: int = 16000,
        fallbacks: bool = True,
        client=None,
    ):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks and model in FALLBACK_MODELS
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import anthropic  # optional dependency: `uv sync --extra anthropic`

            self._client = anthropic.Anthropic()
        return self._client

    def _cost(self, usage) -> float | None:
        if self.model not in PRICES:
            return None
        pin, pout = PRICES[self.model]
        cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
        cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
        effective_in = usage.input_tokens + 1.25 * cache_write + 0.1 * cache_read
        return (effective_in * pin + usage.output_tokens * pout) / 1_000_000

    @staticmethod
    def _content(user: str, images: list[Image] | None):
        if not images:
            return user
        blocks = []
        for img in images:
            blocks.append({"type": "text", "text": img.label})
            blocks.append({"type": "image", "source": {
                "type": "base64", "media_type": img.media_type,
                "data": base64.standard_b64encode(img.data).decode("ascii")}})
        blocks.append({"type": "text", "text": user})
        return blocks

    def complete(self, system: str, user: str, images: list[Image] | None = None) -> Completion:
        import anthropic

        kwargs = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": self._content(user, images)}],
        )
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        try:
            if self.fallbacks:
                resp = self.client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **kwargs
                )
            else:
                resp = self.client.messages.create(**kwargs)
        except (anthropic.RateLimitError, anthropic.InternalServerError,
                anthropic.APIConnectionError) as e:
            raise ProviderError(f"{type(e).__name__}: {e}") from e

        text = "".join(b.text for b in resp.content if b.type == "text")
        usage = resp.usage
        return Completion(
            text=text,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=self._cost(usage),
            stop_reason=resp.stop_reason,
            served_model=resp.model,
        )
