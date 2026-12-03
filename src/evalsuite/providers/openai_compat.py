"""Any OpenAI-compatible chat endpoint: OpenAI, or a local Ollama / vLLM server.

Set ``OPENAI_BASE_URL`` (e.g. ``http://localhost:11434/v1`` for Ollama) and
``OPENAI_API_KEY`` (any non-empty string for local servers).
"""

from __future__ import annotations

from .base import Completion, ProviderError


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

    def complete(self, system: str, user: str) -> Completion:
        import openai

        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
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
