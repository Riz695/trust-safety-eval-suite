"""Provider registry."""

from __future__ import annotations

from .base import Completion, Image, Provider, ProviderError, price_usd

__all__ = ["Completion", "Image", "Provider", "ProviderError", "get_provider", "price_usd"]


def get_provider(name: str, model: str | None = None, **kwargs) -> Provider:
    if name == "baseline":
        from .baseline import KeywordBaseline

        return KeywordBaseline(**({"model": model} if model else {}))
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(**({"model": model} if model else {}), **kwargs)
    if name == "openai":
        from .openai_compat import OpenAICompatProvider

        if not model:
            raise ValueError("openai provider needs --model")
        return OpenAICompatProvider(model=model, **kwargs)
    raise ValueError(f"unknown provider {name!r} (choose baseline | anthropic | openai)")
