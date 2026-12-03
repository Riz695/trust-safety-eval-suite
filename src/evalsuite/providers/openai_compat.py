"""Any OpenAI-compatible chat endpoint: OpenAI, or a local Ollama / vLLM server.

Set ``OPENAI_BASE_URL`` (e.g. ``http://localhost:11434/v1`` for Ollama) and
``OPENAI_API_KEY`` (any non-empty string for local servers).
"""

from __future__ import annotations

import base64

from .base import Completion, Image, ProviderError


class OpenAICompatProvider:
    name = "openai"

    def __init__(self, model: str, max_tokens: int = 1024, client=None):
        self.model = model
        self.max_tokens = max_tokens
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import openai  # optional dependency: `uv sync --extra openai`

            self._client = openai.OpenAI()
        return self._client

    @staticmethod
    def _content(user: str, images: list[Image] | None):
        if not images:
            return user
        parts = []
        for img in images:
            b64 = base64.standard_b64encode(img.data).decode("ascii")
            parts.append({"type": "text", "text": img.label})
            parts.append({"type": "image_url",
                          "image_url": {"url": f"data:{img.media_type};base64,{b64}"}})
        parts.append({"type": "text", "text": user})
        return parts

    def complete(self, system: str, user: str, images: list[Image] | None = None) -> Completion:
        import openai

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": self._content(user, images)}],
            )
        except (openai.RateLimitError, openai.InternalServerError,
                openai.APIConnectionError) as e:
            raise ProviderError(f"{type(e).__name__}: {e}") from e
        choice = resp.choices[0]
        usage = resp.usage
        return Completion(
            text=choice.message.content or "",
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            stop_reason=choice.finish_reason,
            served_model=resp.model,
        )
