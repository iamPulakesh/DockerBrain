"""Anthropic provider — uses anthropic SDK."""

from __future__ import annotations

from typing import Iterator

from dockerbrain.llm.base import LLMProvider
from dockerbrain.llm.errors import EmptyResponseError, SDKNotInstalledError

# Current Claude models think before answering, and thinking counts toward this limit.
_MAX_TOKENS = 16000


class AnthropicProvider(LLMProvider):
    """LLM provider for Anthropic Claude."""

    def stream(self, prompt: str, system_instruction: str) -> Iterator[str]:
        try:
            import anthropic
        except ImportError as exc:
            raise SDKNotInstalledError("anthropic") from exc

        client = anthropic.Anthropic(
            api_key=self.config.api_key, base_url=self.config.base_url or None
        )
        got_text = False
        with client.messages.stream(
            model=self.config.model,
            max_tokens=_MAX_TOKENS,
            system=system_instruction,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            for text in stream.text_stream:
                got_text = got_text or bool(text)
                yield text
            if not got_text:
                reason = stream.get_final_message().stop_reason
                raise EmptyResponseError(f"The model returned no answer (reason: {reason}).")
