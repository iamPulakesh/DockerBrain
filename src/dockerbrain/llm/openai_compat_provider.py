"""OpenAI-compatible provider — covers OpenAI."""

from __future__ import annotations

from typing import Iterator

from dockerbrain.llm.base import LLMProvider
from dockerbrain.llm.errors import EmptyResponseError, SDKNotInstalledError


class OpenAICompatProvider(LLMProvider):
    """LLM provider for OpenAI-compatible APIs (OpenAI)."""

    def stream(self, prompt: str, system_instruction: str) -> Iterator[str]:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise SDKNotInstalledError("openai") from exc

        client = OpenAI(api_key=self.config.api_key, base_url=self.config.base_url or None)
        stream = client.chat.completions.create(
            model=self.config.model,
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            stream=True,
        )
        got_text = False
        for chunk in stream:
            delta = chunk.choices[0].delta if chunk.choices else None
            if delta and delta.content:
                got_text = True
                yield delta.content
        if not got_text:
            raise EmptyResponseError("The model returned no answer.")
