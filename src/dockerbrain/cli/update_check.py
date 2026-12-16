"""New-release notice, based on a cached answer so it never delays a command."""

from __future__ import annotations

from pathlib import Path

_CHECK_EVERY_SECONDS = 86400


def _cache_file() -> Path:
    return Path.home() / ".dockerbrain" / ".update_check.json"


def _parse_version(version: str) -> tuple[int, ...]:
    return tuple(int(x) if x.isdigit() else 0 for x in (version.split(".") + ["0", "0"])[:3])


def read_cache() -> tuple[str | None, bool]:
    """Return (newer version or None, whether the cache is due for a refresh)."""
    import json
    import time

    from dockerbrain import __version__

    try:
        data = json.loads(_cache_file().read_text(encoding="utf-8"))
        latest = str(data["latest_version"])
        stale = time.time() - float(data["last_check"]) > _CHECK_EVERY_SECONDS
    except (OSError, ValueError, KeyError, TypeError):
        return None, True
    return (latest if _parse_version(latest) > _parse_version(__version__) else None), stale


def refresh_cache() -> None:
    """Ask PyPI for the latest version. Any failure just means trying again later."""
    import json
    import time
    from urllib import request

    try:
        with request.urlopen("https://pypi.org/pypi/dockerbrain/json", timeout=5) as resp:
            latest = json.loads(resp.read().decode("utf-8"))["info"]["version"]
        path = _cache_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"last_check": time.time(), "latest_version": latest}), encoding="utf-8"
        )
    except Exception:
        pass
