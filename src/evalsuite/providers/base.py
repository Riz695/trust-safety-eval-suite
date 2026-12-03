"""Provider interface: anything that turns (system, user) text into text."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

# USD per 1M tokens (input, output). Anthropic first-party list prices.
PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


class ProviderError(RuntimeError):
    """A call failed in a way that may succeed on retry (network, 5xx, rate limit)."""


@dataclass(frozen=True)
class Image:
    """One image sent with a request, preceded in the message by its ``label``."""

    media_type: str
    data: bytes
    label: str


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None  # set when the provider knows better than PRICES
    stop_reason: str | None = None
    served_model: str | None = None


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, user: str,
                 images: list[Image] | None = None) -> Completion: ...


def price_usd(model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    if model not in PRICES or input_tokens is None or output_tokens is None:
        return None
    pin, pout = PRICES[model]
    return (input_tokens * pin + output_tokens * pout) / 1_000_000
