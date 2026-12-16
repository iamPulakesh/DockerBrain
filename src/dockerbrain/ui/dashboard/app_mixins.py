from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from rich.text import Text
from textual import work
from textual.worker import get_current_worker

from dockerbrain.llm.errors import describe_llm_error
from dockerbrain.ui.dashboard.widgets import ConfirmScreen

if TYPE_CHECKING:
    from dockerbrain.monitor.snapshot import ContainerSnapshot
    from dockerbrain.ui.dashboard.app import DockerBrainMonitor


class ContainerLifecycleMixin:
    """Mixin for DockerBrainMonitor containing container action handlers."""

    # -- start / stop / restart / remove -------------------------------------

    def _target(self: "DockerBrainMonitor") -> "ContainerSnapshot | None":
        """The selected container, or None (with a message) if it cannot be acted on."""
        snap = next((s for s in self._snapshots if s.name == self._selected_name), None)
        if snap is None:
            self.notify("Select a container first", severity="warning")
        elif self._action_service is None:
            self.notify("Still connecting to Docker", severity="warning")
            return None
        elif snap.name in self._busy:
            self.notify(f"Still {self._busy[snap.name]} {snap.name}", severity="warning")
            return None
        return snap

    def _start_action(
        self: "DockerBrainMonitor", name: str, verb: str, done: str, action: Callable[[str], None]
    ) -> None:
        """Run a Docker action in the background, showing its progress in the table."""
        self._busy[name] = verb
        self._update_ui(self._snapshots)
        self._action_worker(name, verb, done, action)

    @work(thread=True, group="action")
    def _action_worker(
        self: "DockerBrainMonitor", name: str, verb: str, done: str, action: Callable[[str], None]
    ) -> None:
        error = None
        try:
            action(name)
        except Exception as exc:
            error = getattr(exc, "explanation", None) or str(exc)
        self._from_thread(self._on_action_done, name, verb, done, error)

    def _on_action_done(
        self: "DockerBrainMonitor", name: str, verb: str, done: str, error: str | None
    ) -> None:
        self._busy.pop(name, None)
        if error:
            # markup=False: Docker's messages may contain [brackets].
            self.notify(f"{verb.capitalize()} {name} failed: {error}", severity="error", markup=False)
        else:
            self.notify(f"{done} {name}")
        self._update_ui(self._snapshots)
        self._poll_stats()

    def action_stop_container(self: "DockerBrainMonitor") -> None:
        snap = self._target()
        if snap is None:
            return
        if snap.status not in ("running", "paused", "restarting"):
            self.notify(f"{snap.name} is not running", severity="warning")
            return
        self._start_action(snap.name, "stopping", "Stopped", self._action_service.stop_container)

    def action_pause_container(self: "DockerBrainMonitor") -> None:
        snap = self._target()
        if snap is None:
            return
        service = self._action_service
        if snap.status == "running":
            self._start_action(snap.name, "pausing", "Paused", service.pause_container)
        elif snap.status == "paused":
            self._start_action(snap.name, "resuming", "Resumed", service.unpause_container)
        elif snap.status in ("exited", "created"):
            self._start_action(snap.name, "starting", "Started", service.start_container)
        else:
            self.notify(f"{snap.name} is {snap.status}", severity="warning")

    def action_restart_container(self: "DockerBrainMonitor") -> None:
        snap = self._target()
        if snap is not None:
            self._start_action(
                snap.name, "restarting", "Restarted", self._action_service.restart_container
            )

    def action_remove_container(self: "DockerBrainMonitor") -> None:
        snap = self._target()
        if snap is None:
            return
        if snap.status not in ("exited", "created", "dead"):
            self.notify(f"Stop {snap.name} before removing it", severity="warning")
            return

        def on_answer(confirmed: bool | None) -> None:
            if confirmed:
                self._start_action(
                    snap.name, "removing", "Removed", self._action_service.remove_container
                )

        self.push_screen(
            ConfirmScreen(f"Remove container {snap.name}?\nThis cannot be undone."), on_answer
        )

    # -- AI issue scan -------------------------------------------------------

    def action_scan_issues(self: "DockerBrainMonitor") -> None:
        snap = self._target()
        if snap is None:
            return
        name = snap.name
        if self._scan_target == name and any(
            w.group == "scan" and not w.is_finished for w in self.workers
        ):
            return  # already scanning it

        self._pane_token += 1
        self._scan_target = name
        pane = self._log_pane
        pane.clear()
        pane.border_title = f"Scan: {name}"
        pane.border_subtitle = "press r to return to logs"
        self._scan_worker(name, self._pane_token)

    @work(thread=True, exclusive=True, group="scan")
    def _scan_worker(self: "DockerBrainMonitor", name: str, token: int) -> None:
        from dockerbrain.monitor.log_analyzer import analyze_logs_stream, check_container_status

        worker = get_current_worker()

        def write(line: str, style: str = "") -> None:
            self._from_thread(self._write_scan, token, line, style)

        try:
            result = check_container_status(self._monitor.client, name)
            write(result.message, "bold")
            if result.healthy:
                return
            write("Analyzing logs, please wait...\n", "dim")

            buffer = ""
            for chunk in analyze_logs_stream(self._monitor.client, name):
                if worker.is_cancelled:
                    return
                buffer += chunk
                *lines, buffer = buffer.split("\n")
                for line in lines:
                    write(line)
            if buffer:
                write(buffer)
            write("\n--- End of analysis ---", "dim")
        except Exception as exc:
            write(f"\nAnalysis failed: {describe_llm_error(exc)}", "red")

    def _write_scan(self: "DockerBrainMonitor", token: int, line: str, style: str) -> None:
        if token != self._pane_token:
            return  # the user moved on to something else
        if line.startswith("#"):
            line, style = line.lstrip("# "), "bold cyan"
        self._log_pane.write(Text(line, style=style), scroll_end=True)
