"""The one thing generation needs from a model: messages in, text out.

Any provider fits behind Model. OpenAICompatible covers every endpoint that speaks the
OpenAI chat API (OpenAI, Gemini, Ollama, ...), so switching is a matter of base_url.
"""

from typing import Protocol


class Model(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


class OpenAICompatible:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 60) -> None:
        from openai import OpenAI  # imported here so the rest of the package works without it

        self.client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout)
        self.model = model

    def complete(self, messages: list[dict[str, str]], retries: int = 4) -> str:
        """Call the model, waiting and retrying on rate limits and server errors (5, 15, 30, 60 s)."""
        import time

        from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError

        for attempt in range(retries + 1):
            try:
                response = self.client.chat.completions.create(model=self.model, messages=messages)
                return response.choices[0].message.content or ""
            except (RateLimitError, InternalServerError, APIConnectionError, APITimeoutError):
                if attempt == retries:
                    raise
                time.sleep([5, 15, 30, 60][min(attempt, 3)])
        raise AssertionError("unreachable")
