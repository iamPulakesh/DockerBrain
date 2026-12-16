"""A plain first screen, shown while the real dashboard is still loading.

Importing Textual takes most of a second. This draws the container list in the same
place with a few escape codes, so the dashboard seems to open at once. Standard library
only, because every import here would delay the one thing it is for.
"""

from __future__ import annotations

import shutil
import sys
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dockerbrain.monitor.snapshot import ContainerSnapshot

_ENTER = "\x1b[?1049h\x1b[?25l\x1b[2J"
_LEAVE = "\x1b[?25h\x1b[?1049l"
_COLORS = {"running": "1;32", "exited": "1;31", "paused": "1;33"}


def _enable_escape_codes() -> bool:
    """The classic Windows console ignores escape codes until asked not to."""
    if sys.platform != "win32":
        return True
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.GetStdHandle(-11)
    mode = ctypes.c_ulong()
    if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        return False
    return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))


def render(snaps: list["ContainerSnapshot"], width: int, height: int) -> str:
    """The container list as text, laid out like the dashboard that replaces it."""
    states = ["stopped" if s.status == "exited" else s.status for s in snaps]
    state_width = max([7, *(len(state) + 2 for state in states)])
    name_width = max([4, *(len(s.name) for s in snaps)])

    def at(row: int, text: str, color: str = "0") -> str:
        return f"\x1b[{row};3H\x1b[{color}m{text[: max(width - 4, 0)]}\x1b[0m"

    title = "DockerBrain Monitor"
    parts = [f"\x1b[1;{max((width - len(title)) // 2, 0) + 1}H{title}"]
    parts.append(at(3, "Loading metrics...", "2"))
    if snaps:
        parts.append(at(6, f"{'  State':{state_width}}  {'Name':{name_width}}  Image", "1"))
    for row, (snap, state) in enumerate(zip(snaps, states), 7):
        if row >= height:
            break
        line = f"* {state:{state_width - 2}}  {snap.name:{name_width}}  {snap.image_tag}"
        parts.append(at(row, line, _COLORS.get(snap.status, "0")))
    return "".join(parts)


class EarlyScreen:
    """Takes over the terminal at once; close() must always follow open()."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False

    def _write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def open(self) -> None:
        if _enable_escape_codes():
            self._active = True
            self._write(_ENTER + render([], *shutil.get_terminal_size()))

    def show(self, snaps: list["ContainerSnapshot"]) -> None:
        """Draw the containers. Called from another thread, so it may come too late."""
        with self._lock:
            if self._active:
                self._write(render(snaps, *shutil.get_terminal_size()))

    def hand_over(self) -> None:
        """Stop drawing: from here on the dashboard owns the screen."""
        with self._lock:
            self._active = False

    def close(self) -> None:
        """Give the terminal back. Harmless if the dashboard has already done so."""
        self.hand_over()
        self._write(_LEAVE)
