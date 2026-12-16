"""Polling mixin — background stats collection and log refresh."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.markup import escape
from textual import work

from dockerbrain.ui.dashboard.docker_actions import DockerActionService
from dockerbrain.ui.dashboard.formatters import format_log_line

if TYPE_CHECKING:
    from dockerbrain.monitor.collector import ContainerMonitor
    from dockerbrain.monitor.snapshot import ContainerSnapshot
    from dockerbrain.ui.dashboard.app import DockerBrainMonitor


class PollingMixin:
    """Handles background polling of Docker stats and log refresh.

    Methods named ``*_worker`` run in a thread. Everything else runs on the UI
    thread, which is the only place that touches app state or widgets.
    """

    # -- container stats ---------------------------------------------------

    @work(thread=True, group="poll")
    def _connect_worker(self: "DockerBrainMonitor") -> None:
        try:
            monitor = self._connect(self._config)
        except Exception as exc:
            from dockerbrain.docker_client.connection import explain_docker_error

            self._from_thread(self._on_connect_failed, explain_docker_error(exc))
            return
        self._from_thread(self._on_connected, monitor)
        monitor.prune_history()

    def _on_connected(self: "DockerBrainMonitor", monitor: "ContainerMonitor") -> None:
        self._monitor = monitor
        self._action_service = DockerActionService(monitor.client)
        self._is_polling = False
        self._poll_stats()

    def _on_connect_failed(self: "DockerBrainMonitor", hint: str) -> None:
        """Keep the dashboard open: the next tick tries again, so starting Docker is enough."""
        self._is_polling = False
        self._poll_again = False
        self._finish_loading()
        self._summary.update(
            f"[bold red]Docker is not available.[/] {escape(hint)} [dim]Waiting...[/]"
        )

    def _poll_stats(self: "DockerBrainMonitor") -> None:
        """Start a poll, or queue one more if a poll is already running."""
        if self._is_polling:
            self._poll_again = True
            return
        self._is_polling = True
        if self._monitor is None:
            self._connect_worker()
        else:
            self._poll_worker()

    @work(thread=True, group="poll")
    def _poll_worker(self: "DockerBrainMonitor") -> None:
        snaps: list[ContainerSnapshot] | None = None
        try:
            snaps = self._monitor.poll()
        except Exception as exc:
            self.log.error(f"Polling Docker failed: {exc}")
        self._from_thread(self._on_poll_done, snaps)

    def _on_poll_done(
        self: "DockerBrainMonitor", snaps: list["ContainerSnapshot"] | None
    ) -> None:
        self._is_polling = False
        if snaps is None:
            self._show_disconnected()
        else:
            self._update_ui(snaps)
            self._refresh_logs()
            if any(not s.cpu_known for s in snaps):
                self.set_timer(0.3, self._poll_stats)  # a second sample completes the CPU column

        if self._monitor.storage_error and not self._storage_warned:
            self._storage_warned = True
            self.notify(
                f"Metric history is not being saved: {self._monitor.storage_error}",
                severity="warning",
                markup=False,
            )

        if self._poll_again:
            self._poll_again = False
            if snaps is not None:
                self._poll_stats()

    # -- logs --------------------------------------------------------------

    def _show_logs_for_selection(self: "DockerBrainMonitor") -> None:
        """Point the log pane at the selected container, starting from scratch."""
        self._pane_token += 1
        self._scan_target = None
        self._log_lines = None
        self._log_fetching = False
        self.workers.cancel_group(self, "scan")

        pane = self._log_pane
        pane.clear()
        pane.border_subtitle = ""
        pane.border_title = f"Logs: {self._selected_name}" if self._selected_name else "Logs"
        self._refresh_logs()

    def _refresh_logs(self: "DockerBrainMonitor") -> None:
        """Fetch new log lines, unless a scan result is on screen."""
        if (
            not self._selected_name
            or not self._action_service
            or self._scan_target
            or self._log_fetching
        ):
            return
        self._log_fetching = True
        self._logs_worker(self._selected_name, self._pane_token)

    @work(thread=True, group="logs")
    def _logs_worker(self: "DockerBrainMonitor", name: str, token: int) -> None:
        from docker.errors import NotFound

        lines: list[str] | None
        try:
            raw = self._action_service.fetch_logs(name)
            lines = raw.rstrip("\n").split("\n") if raw.strip() else []
        except NotFound:
            lines = None
        except Exception as exc:
            lines = [f"Could not read logs: {exc}"]
        self._from_thread(self._on_logs, token, lines)

    def _on_logs(self: "DockerBrainMonitor", token: int, lines: list[str] | None) -> None:
        if token != self._pane_token:
            return  # the user moved on to something else
        self._log_fetching = False
        if lines is None:
            return

        pane = self._log_pane
        first_load = self._log_lines is None
        following = first_load or pane.scroll_offset.y >= pane.max_scroll_y - 1

        if lines != self._log_lines:
            new_lines = self._lines_after(self._log_lines, lines)
            if new_lines is None:  # no overlap with what is on screen
                pane.clear()
                new_lines = lines
            for line in new_lines or (["(no log output yet)"] if not lines else []):
                pane.write(format_log_line(line))
            # An empty log is kept as "nothing loaded" so the placeholder gets replaced.
            self._log_lines = lines
            if following:
                pane.scroll_end(animate=False)

        pane.border_subtitle = "" if following else "scrolled up - press End to follow"

    @staticmethod
    def _lines_after(old: list[str] | None, new: list[str]) -> list[str] | None:
        """Lines in *new* that come after the last line of *old*; None if unrelated.

        Docker timestamps every line to the nanosecond, so the last line is unique.
        """
        if not old or not new:
            return None
        for index in range(len(new) - 1, -1, -1):
            if new[index] == old[-1]:
                return new[index + 1:]
        return None
