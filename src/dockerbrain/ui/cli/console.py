"""Console singleton — every file that needs Rich output imports from here."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rich.console import Console

_console: Console | None = None


def get_console() -> Console:
    global _console
    if _console is None:
        from rich.console import Console

        _console = Console()
    return _console


def is_interactive() -> bool:
    """True when a person is at the keyboard, so it is safe to ask questions."""
    return sys.stdin.isatty() and sys.stdout.isatty()
