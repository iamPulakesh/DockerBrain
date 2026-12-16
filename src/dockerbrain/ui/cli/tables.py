"""Shared Rich table renderers and AI response parsing."""

from __future__ import annotations

import json
from typing import Literal

from rich.table import Table
from rich.text import Text

from dockerbrain.llm.base import strip_code_fences
from dockerbrain.ui.cli.console import get_console


def render_findings_table(
    findings: list[dict],
    mode: Literal["container", "dockerfile"],
) -> None:
    """Render AI findings as a compact Rich table."""
    console = get_console()

    if not findings:
        console.print("[green bold]No issues found.[/]")
        return

    if mode == "dockerfile":
        _render_simple(findings, console, first_col_key="line", first_col_label="Line")
    else:
        _render_simple(findings, console, first_col_key="container", first_col_label="Container")


def _render_simple(
    findings: list[dict],
    console,
    *,
    first_col_key: str,
    first_col_label: str,
) -> None:
    """Compact 3-column table (container/line, issue, recommendation)."""
    table = Table(
        show_header=True,
        header_style="bold cyan",
        border_style="bright_blue",
        show_lines=True,
        expand=True,
    )

    is_line = first_col_key == "line"
    if is_line:
        table.add_column(first_col_label, style="bold", justify="right", width=6)
    else:
        table.add_column(first_col_label, style="bold", no_wrap=True, min_width=16)
    table.add_column("Issue", style="yellow")
    table.add_column("Recommendation", style="green")

    for f in findings:
        first = f.get(first_col_key)
        # Text, not str: Rich would read "uvicorn[standard]" as markup and drop the brackets.
        table.add_row(
            Text(str(first) if first is not None else "-"),
            Text(str(f.get("issue", "?"))),
            Text(str(f.get("recommendation", "?"))),
        )

    console.print(table)
    console.print(f"\n[dim]{len(findings)} finding(s)[/]")


def _load_json(text: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def parse_findings_json(raw: str) -> list[dict] | None:
    """Parse raw AI response text into a list of finding dicts.

    Models sometimes add code fences or a sentence around the JSON, or wrap the array
    in an object, so those are accepted too. Returns None if there is no usable list.
    """
    text = strip_code_fences(raw)
    data = _load_json(text)
    if data is None:
        data = _load_json(text[text.find("["): text.rfind("]") + 1])
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    if not isinstance(data, list):
        return None
    findings = [item for item in data if isinstance(item, dict)]
    return findings if findings or not data else None


def format_bytes(b: int | float) -> str:
    """Human-readable byte string (e.g. 1.23 GiB)."""
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(b) < 1024:
            return f"{b:.2f} {unit}"
        b /= 1024
    return f"{b:.2f} PiB"
