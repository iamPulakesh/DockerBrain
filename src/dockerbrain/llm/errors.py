"""LLM-specific error types and user-facing error descriptions."""

from __future__ import annotations


class LLMConfigError(ValueError):
    """Raised when the LLM configuration is invalid or incomplete."""


class MissingAPIKeyError(LLMConfigError):
    """Raised when the API key is missing for a provider that requires one."""


class UnsupportedProviderError(LLMConfigError):
    """Raised when the provider name is not recognized."""


class SDKNotInstalledError(LLMConfigError):
    """Raised when the required SDK for a provider is not installed."""

    def __init__(self, provider: str) -> None:
        super().__init__(
            f"The {provider} SDK is not installed. Install it with: "
            f'uv tool install "dockerbrain[{provider}]"  '
            f'(or: pip install "dockerbrain[{provider}]")'
        )


class EmptyResponseError(RuntimeError):
    """Raised when the model finished without returning any text."""


def is_retryable(exc: Exception) -> bool:
    """True for failures that may succeed on a second try (network, rate limit, 5xx)."""
    if isinstance(exc, (LLMConfigError, EmptyResponseError)):
        return False
    status = getattr(exc, "status_code", None)
    if status is None:
        return True
    return status in (408, 409, 429) or status >= 500


def describe_llm_error(exc: Exception) -> str:
    """Turn an SDK exception into one clear sentence the user can act on."""
    if isinstance(exc, (LLMConfigError, EmptyResponseError)):
        return str(exc)
    status = getattr(exc, "status_code", None)
    if status == 401:
        return "The API key was rejected. Check api_key with 'dockerb config'."
    if status == 403:
        return "This API key is not allowed to use the configured model."
    if status == 404:
        return "The configured model was not found. Check model with 'dockerb config'."
    if status == 429:
        return "Rate limit or quota reached. Wait a moment, or check your plan and billing."
    if status is not None and status >= 500:
        return "The LLM provider is having problems right now. Try again shortly."
    if type(exc).__name__ in ("APIConnectionError", "APITimeoutError"):
        return "Could not reach the LLM provider. Check your internet connection."
    return str(exc) or type(exc).__name__
