"""Shared Rich panel helpers — error panels, status panels, header panels."""

from __future__ import annotations

from rich.align import Align
from rich.panel import Panel
from rich.text import Text

from dockerbrain.ui.cli.console import get_console


def print_error_panel(message: str, title: str = "Error", detail: str | None = None) -> None:
    """Print a red error panel."""
    console = get_console()
    # Text, not markup: details often come from an API and may contain [brackets].
    body = Text(message, style="red bold")
    if detail:
        body.append(f"\n\n{detail}", style="not bold dim default")
    console.print(
        Panel(
            body,
            title=f"[bold red]{title}[/]",
            border_style="red",
            expand=False,
        )
    )


def print_header_panel(title: str, subtitle: str = "") -> None:
    """Print a styled header panel."""
    console = get_console()
    header_text = Text()
    header_text.append(title, style="bold cyan")
    if subtitle:
        header_text.append(f"  {subtitle}", style="dim")
    console.print(
        Panel(
            Align.center(header_text),
            border_style="bright_blue",
            style="on #1a1a2e",
        )
    )


def print_parse_error(raw: str) -> None:
    """Print a parse-error panel for unparseable AI responses."""
    print_error_panel(
        "Could not parse AI response.",
        title="Parse Error",
        detail=raw[:500],
    )
