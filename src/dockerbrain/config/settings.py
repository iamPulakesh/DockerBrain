"""LLM and monitor configuration loading."""

from __future__ import annotations

from dataclasses import dataclass, field

from dockerbrain.config.rc_file import read_rc_section
from dockerbrain.llm.errors import (
    LLMConfigError,
    MissingAPIKeyError,
    UnsupportedProviderError,
)

_PROVIDER_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "",  # uses anthropic SDK
}

VALID_PROVIDERS = tuple(sorted(_PROVIDER_BASE_URLS))

_SETUP_HINT = "Run 'dockerb init' to set it up, or 'dockerb config' to edit the file."


@dataclass
class LLMConfig:
    """Resolved LLM configuration."""

    provider: str
    model: str
    api_key: str = field(repr=False)
    base_url: str = ""


def load_llm_config() -> LLMConfig:
    """Resolve LLM configuration from .dockerbrainrc only."""
    rc = read_rc_section("llm")

    provider = (rc.get("provider") or "").lower()
    if not provider:
        raise LLMConfigError(f"Missing 'provider' in config. {_SETUP_HINT}")
    if provider not in _PROVIDER_BASE_URLS:
        raise UnsupportedProviderError(
            f"Unknown LLM provider: '{provider}'. Valid providers: {', '.join(VALID_PROVIDERS)}."
        )

    model = rc.get("model")
    if not model:
        raise LLMConfigError(f"Missing 'model' in config. {_SETUP_HINT}")

    api_key = rc.get("api_key")
    if not api_key:
        raise MissingAPIKeyError(f"Missing API key in config. {_SETUP_HINT}")

    return LLMConfig(
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=rc.get("base_url") or _PROVIDER_BASE_URLS[provider],
    )


@dataclass
class MonitorConfig:
    """Settings from the [monitor] section, with defaults for anything unset."""

    interval: int = 1
    alert_memory_pct: float = 70.0
    alert_cpu_idle: float = 0.1
    idle_consecutive_polls: int = 5
    history_days: int = 7
    warnings: list[str] = field(default_factory=list, compare=False)


# key -> (type, minimum, maximum)
_MONITOR_RULES: dict[str, tuple[type, float, float]] = {
    "interval": (int, 1, 3600),
    "alert_memory_pct": (float, 1, 100),
    "alert_cpu_idle": (float, 0, 100),
    "idle_consecutive_polls": (int, 1, 100_000),
    "history_days": (int, 0, 36_500),
}


def load_monitor_config() -> MonitorConfig:
    """Load [monitor] settings. A bad value falls back to its default with a warning."""
    cfg = MonitorConfig()
    for key, raw in read_rc_section("monitor").items():
        rule = _MONITOR_RULES.get(key)
        if rule is None or raw == "":
            continue
        kind, low, high = rule
        try:
            value = kind(raw)
            if not low <= value <= high:
                raise ValueError
        except ValueError:
            cfg.warnings.append(
                f"Ignoring invalid [monitor] {key} = {raw!r} "
                f"(expected a number from {low:g} to {high:g}); using {getattr(cfg, key):g}."
            )
            continue
        setattr(cfg, key, value)
    return cfg
