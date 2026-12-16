""".dockerbrainrc section parsing."""

from __future__ import annotations

from pathlib import Path


def rc_path() -> Path:
    """Location of the user's config file."""
    return Path.home() / ".dockerbrain" / ".dockerbrainrc"


def _parse_value(raw: str) -> str:
    """Unquote a value and drop any trailing comment.

    A ``#`` inside quotes is part of the value. A quoted value that *starts* with
    ``#`` is an unedited placeholder from the config template, so it counts as empty.
    """
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        value = raw[1:end] if end != -1 else raw[1:]
    else:
        value = raw.split("#", 1)[0]
    value = value.strip()
    return "" if value.startswith("#") else value


def read_rc_section(section: str = "llm") -> dict[str, str]:
    """Read a section from ~/.dockerbrain/.dockerbrainrc (simple TOML-like INI parser)."""
    path = rc_path()
    if not path.exists():
        return {}

    data: dict[str, str] = {}
    in_section = False

    # utf-8-sig: some Windows editors prepend a BOM, which would hide the first section.
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("["):
            in_section = stripped[1:].split("]", 1)[0].strip().lower() == section
            continue
        if in_section and "=" in stripped:
            key, _, val = stripped.partition("=")
            data[key.strip().lower()] = _parse_value(val)

    return data
