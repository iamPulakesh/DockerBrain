"""DockerBrain TUI app — thin orchestrator that composes mixins."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, Any, Callable

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Vertical
from textual.widgets import Footer, Header, RichLog

from dockerbrain.ui.dashboard.app_mixins import ContainerLifecycleMixin
from dockerbrain.ui.dashboard.docker_actions import DockerActionService
from dockerbrain.ui.dashboard.polling import PollingMixin
from dockerbrain.ui.dashboard.ui_updater import UIUpdaterMixin
from dockerbrain.ui.dashboard.widgets import ContainerTable, SummaryBar

if TYPE_CHECKING:
    from dockerbrain.config.settings import MonitorConfig
    from dockerbrain.monitor.collector import ContainerMonitor
    from dockerbrain.monitor.snapshot import ContainerSnapshot


def _connect(config: "MonitorConfig") -> "ContainerMonitor":
    """Load the Docker SDK and connect. Slow, so the dashboard calls it from a thread."""
    from dockerbrain.monitor.collector import ContainerMonitor

    return ContainerMonitor(config=config)


class DockerBrainMonitor(App, PollingMixin, UIUpdaterMixin, ContainerLifecycleMixin):
    """DockerBrain -- Interactive Docker Monitor TUI."""

    TITLE = "DockerBrain Monitor"

    CSS = """
    Screen {
        background: $background;
    }
    SummaryBar {
        height: 3;
        background: $surface;
        border: hkey $accent;
        padding: 0 2;
        color: $text-muted;
    }
    #main_table {
        height: 1fr;
        min-height: 6;
        border: round $primary;
    }
    ContainerTable {
        height: 1fr;
    }
    ContainerTable > .datatable--header {
        background: $primary-darken-2;
        color: $accent;
        text-style: bold;
    }
    ContainerTable > .datatable--cursor {
        background: $accent 30%;
        color: $text;
    }
    #log_pane {
        height: 40%;
        min-height: 5;
        border: round $primary;
    }
    #log_pane:focus {
        border: round $accent;
    }
    Footer {
        background: $surface;
    }
    .logs-expanded #main_table {
        display: none;
    }
    .logs-expanded #summary_bar {
        display: none;
    }
    .logs-expanded #log_pane {
        height: 1fr;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("ctrl+c", "quit", "Quit", show=False),
        Binding("r", "refresh", "Refresh"),
        Binding("s", "stop_container", "Stop"),
        Binding("p", "pause_container", "Start/Pause"),
        Binding("t", "restart_container", "Restart"),
        Binding("e", "toggle_expand", "Expand logs"),
        Binding("escape", "collapse", "Back", show=False),
        Binding("x", "remove_container", "Remove"),
        Binding("c", "cycle_sort", "Sort"),
        Binding("i", "scan_issues", "Scan Issues"),
    ]

    def __init__(
        self,
        config: "MonitorConfig",
        duration: int | None = None,
        preview: Callable[[], list["ContainerSnapshot"]] = list,
        connect: Callable[["MonitorConfig"], "ContainerMonitor"] = _connect,
        **kwargs,
    ):
        super().__init__(**kwargs)
        # Without a fixed size, Rich asks the terminal for it whenever a cell is measured.
        # On Windows that takes milliseconds each time and made every refresh stutter.
        self.console.size = shutil.get_terminal_size()
        self._config = config
        self._duration = duration
        self._preview = preview
        self._connect = connect
        # Both are set once Docker has answered.
        self._monitor: ContainerMonitor | None = None
        self._action_service: DockerActionService | None = None

        self._snapshots: list[ContainerSnapshot] = []
        self._selected_name: str | None = None
        self._sort_key = "name"
        self._sort_reverse = False
        self._row_cache: dict[str, tuple] = {}
        self._busy: dict[str, str] = {}  # container name -> action in progress

        self._is_polling = False
        self._poll_again = False
        self._storage_warned = False

        # Kept as attributes because query_one() searches the active screen, which is the
        # wrong one while a dialog is open.
        self._summary = SummaryBar("Connecting to Docker...", id="summary_bar")
        self._table = ContainerTable(zebra_stripes=True, cursor_type="row")
        # auto_scroll is off because we only follow the log while the user is at the end.
        self._log_pane = RichLog(
            id="log_pane", auto_scroll=False, max_lines=2000, wrap=True, min_width=20
        )

        # What the log pane shows. The token changes whenever its content changes
        # owner, so late results from a background thread can be recognized and dropped.
        self._pane_token = 0
        self._scan_target: str | None = None
        self._log_lines: list[str] | None = None
        self._log_fetching = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Vertical():
            yield self._summary
            with Container(id="main_table"):
                yield self._table
            yield self._log_pane
        yield Footer()

    def on_mount(self) -> None:
        self._table.loading = True  # until the first poll; also blocks focus
        self._log_pane.border_title = "Logs"
        for warning in self._config.warnings:
            self.notify(warning, severity="warning", timeout=10, markup=False)

        self.set_interval(self._config.interval, self._poll_stats)
        if self._duration:
            self.set_timer(self._duration, self.exit)
        self.call_after_refresh(self._show_first_screen)

    def on_resize(self) -> None:
        self.console.size = self.size

    def _show_first_screen(self) -> None:
        """Draw what is known already, and only then start loading the Docker SDK."""
        snaps = self._preview()
        if snaps:
            self._update_ui(snaps)
        # The pause lets that frame reach the terminal: loading the SDK keeps the CPU busy.
        self.set_timer(0.05, self._poll_stats)

    def _from_thread(self, callback: Callable[..., Any], *args: Any) -> None:
        """Run a callback on the UI thread without waiting for it.

        Unlike call_from_thread this cannot block or raise if the app is closing.
        """
        if self.is_running:
            self.call_later(callback, *args)

    def action_toggle_expand(self) -> None:
        """Toggle fullscreen mode for the logs pane."""
        self.toggle_class("logs-expanded")
        if self.has_class("logs-expanded"):
            self._log_pane.focus()
        else:
            self._table.focus()

    def action_collapse(self) -> None:
        """Leave fullscreen logs and return to the container list."""
        self.remove_class("logs-expanded")
        self._table.focus()

    def action_refresh(self) -> None:
        """Poll now, and return from a scan result to the live logs."""
        self._show_logs_for_selection()
        self._poll_stats()
