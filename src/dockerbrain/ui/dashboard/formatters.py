from __future__ import annotations
from datetime import datetime

from rich.text import Text

from dockerbrain.monitor.snapshot import MEM_WARNING_PCT, MEM_CRITICAL_PCT

def format_uptime(seconds: float) -> str:
    """Convert seconds to a human-readable uptime string."""
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m"
    hours = seconds // 3600
    mins = (seconds % 3600) // 60
    if hours < 24:
        return f"{hours:.0f}h {mins:.0f}m"
    days = hours // 24
    hours = hours % 24
    return f"{days:.0f}d {hours:.0f}h"

def get_cpu_color(pct: float) -> str:
    if pct > 80:
        return "red"
    if pct > 50:
        return "yellow"
    return "green"

def get_mem_color(pct: float, warning_pct: float = MEM_WARNING_PCT) -> str:
    if pct > max(MEM_CRITICAL_PCT, warning_pct):
        return "red"
    if pct > warning_pct:
        return "yellow"
    return "cyan"

STATUS_ICON = {
    "running": "* ",
    "exited": "* ",
    "paused": "* ",
    "restarting": "~ ",
    "created": "- ",
    "dead": "x ",
}

STATUS_STYLE = {
    "running": "bold green",
    "exited": "bold #FF0000",
    "paused": "bold #ff8c00",
    "restarting": "bold yellow",
    "created": "cyan",
    "dead": "bold red",
}

def _split_timestamp(line: str) -> tuple[str | None, str]:
    """Split Docker's UTC timestamp off a log line and convert it to local time."""
    stamp, _, message = line.partition(" ")
    if "T" not in stamp or not stamp.endswith("Z"):
        return None, line
    seconds, _, fraction = stamp[:-1].partition(".")
    try:
        # Docker uses nanoseconds; Python 3.10 accepts exactly six fractional digits.
        parsed = datetime.fromisoformat(f"{seconds}.{fraction[:6]:0<6}+00:00")
    except ValueError:
        return None, line
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M:%S"), message


def format_log_line(line: str) -> Text:
    """Render one raw Docker log line, keeping the program's own colors."""
    stamp, message = _split_timestamp(line)
    # Progress bars redraw a line using carriage returns; show only the final state.
    message = message.rstrip("\r").rsplit("\r", 1)[-1]
    text = Text.from_ansi(message)
    return Text.assemble((f"[{stamp}] ", "dim"), text) if stamp else text
