"""Best-effort masking of credentials before text is sent to an LLM provider."""

from __future__ import annotations

import re

MASK = "***REDACTED***"

_NAME = (
    r"[\w.-]*(?:password|passwd|passphrase|secret|token|credential|"
    r"api[_-]?key|access[_-]?key|private[_-]?key|encryption[_-]?key)[\w.-]*"
)
# A quoted string, or a bare run of characters. Values that are only a variable
# reference ($FOO, ${FOO}) hold no secret and are left alone.
_VALUE = r"""(?!["']?\$\{?\w)(?:"[^"\n]*"|'[^'\n]*'|[^\s"',;&]+)"""

_RULES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
        MASK,
    ),
    # scheme://user:password@host
    (re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s:/@]*:)[^\s@/]+(@)", re.I), rf"\1{MASK}\2"),
    (re.compile(r"(\bbearer\s+)[\w.~+/=-]{16,}", re.I), rf"\1{MASK}"),
    (re.compile(r"""(\bauthorization["']?\s*[:=]\s*["']?basic\s+)[\w+/=-]+""", re.I), rf"\1{MASK}"),
    # NAME=value, NAME: value, "name": "value"
    (re.compile(rf"""(\b{_NAME}["']?\s*[=:]\s*){_VALUE}""", re.I), rf"\1{MASK}"),
    # Dockerfile legacy form: ENV NAME value
    (re.compile(rf"(^\s*(?:\d+\s*\|\s*)?ENV\s+{_NAME}[ \t]+)(?!=){_VALUE}", re.I | re.M), rf"\1{MASK}"),
    # Well-known token formats, wherever they appear
    (
        re.compile(
            r"\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|"
            r"pypi-[\w-]{20,}|xox[abprs]-[\w-]{10,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|"
            r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]+)"
        ),
        MASK,
    ),
]


def redact_secrets(text: str) -> str:
    """Return *text* with anything that looks like a credential masked."""
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text
