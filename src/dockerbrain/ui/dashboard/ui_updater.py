"""UI updater mixin — table rendering, sorting, and row event handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from dockerbrain.ui.cli.tables import format_bytes
from dockerbrain.ui.dashboard.formatters import (
    STATUS_ICON,
    STATUS_STYLE,
    format_uptime,
    get_cpu_color,
    get_mem_color,
)
from dockerbrain.ui.dashboard.sorter import sort_snapshots
from dockerbrain.ui.dashboard.widgets import ContainerTable

if TYPE_CHECKING:
    from dockerbrain.monitor.snapshot import ContainerSnapshot
    from dockerbrain.ui.dashboard.app import DockerBrainMonitor

_SORT_STATES = [
    ("name", False),
    ("name", True),
    ("cpu", True),
    ("cpu", False),
    ("mem", True),
    ("mem", False),
]


class UIUpdaterMixin:
    """Handles table rendering, in-place updates, sorting, and row events."""

    @staticmethod
    def _format_row(snapshot: "ContainerSnapshot", busy: str | None = None) -> tuple[str, ...]:
        """Format a snapshot into a tuple of Rich-styled cell values."""
        icon = STATUS_ICON.get(snapshot.status, "? ")
        style = STATUS_STYLE.get(snapshot.status, "white")
        status_text = "stopped" if snapshot.status == "exited" else snapshot.status
        state = f"[bold yellow]~ {busy}...[/]" if busy else f"[{style}]{icon}{status_text}[/]"
        health = f"[bold {snapshot.health_style}]{snapshot.health_label}[/]"
        name = f"[bold]{snapshot.name}[/]"
        image = f"[dim]{snapshot.image_tag}[/]"

        if snapshot.status not in ("running", "paused"):
            return (state, name, image, health, *["[dim]-[/]"] * 5)

        if snapshot.is_preview:
            if snapshot.health_label == "HEALTHY":  # not measured yet, so do not claim it
                health = "[dim]...[/]"
            return (state, name, image, health, *["[dim]...[/]"] * 5)

        # Numbers are padded so that columns keep their width as values change.
        received, sent = format_bytes(snapshot.net_rx_bytes), format_bytes(snapshot.net_tx_bytes)
        cpu_color = get_cpu_color(snapshot.cpu_percent)
        mem_color = get_mem_color(snapshot.mem_percent, snapshot.mem_warning_pct)
        return (
            state,
            name,
            image,
            health,
            f"[{cpu_color}]{snapshot.cpu_percent:5.1f}%[/]" if snapshot.cpu_known else "[dim]   ...[/]",
            f"{snapshot.mem_usage_mb:6.1f} MB",
            f"[{mem_color}]{snapshot.mem_percent:5.1f}%[/]",
            f"{received:>10} / {sent:<10}",
            f"[dim]{format_uptime(snapshot.uptime_seconds)}[/]",
        )

    def _update_ui(self: "DockerBrainMonitor", snaps: list["ContainerSnapshot"]) -> None:
        """Bring the table and summary bar in line with fresh snapshots."""
        snaps = sort_snapshots(snaps, self._sort_key, self._sort_reverse)
        self._snapshots = snaps
        self._update_summary()

        table = self._table
        self._finish_loading()
        wanted = {s.name: self._format_row(s, self._busy.get(s.name)) for s in snaps}

        resized = False
        with self.batch_update():
            # Only touch what changed: rebuilding the table would flicker and lose the
            # user's place.
            for name in self._row_cache.keys() - wanted.keys():
                table.remove_row(name)
            for name, row in wanted.items():
                old = self._row_cache.get(name)
                if old is None:
                    table.add_row(*row, key=name)
                    continue
                for column, before, after in zip(table.columns, old, row):
                    if before != after:
                        table.update_cell(name, column, after, update_width=True)
                        resized = resized or len(before) != len(after)
            self._row_cache = wanted

            if [key.value for key in table.ordered_row_keys] != list(wanted):
                rank = {row[1]: position for position, row in enumerate(wanted.values())}
                table.sort(table.name_column, key=lambda cell: rank[cell])

            if self._selected_name in wanted:
                row_index = table.get_row_index(self._selected_name)
                if row_index != table.cursor_row:
                    table.move_cursor(row=row_index, scroll=False)

        if resized:
            # The table repaints only changed cells, which misaligns the other rows if a
            # column got wider. Widths are recalculated when idle, so repaint after that.
            self.call_after_refresh(table.refresh)
        self._sync_selection()

    def _finish_loading(self: "DockerBrainMonitor") -> None:
        """Reveal the table and give it the keyboard, so arrow keys work right away."""
        if self._table.loading:
            self._table.loading = False
            self.call_after_refresh(self._table.focus)

    def _update_summary(self: "DockerBrainMonitor") -> None:
        bar = self._summary
        snaps = self._snapshots
        if not snaps:
            bar.update("No containers yet.")
            return

        counts = {
            status: sum(1 for s in snaps if s.status == status)
            for status in ("running", "exited", "paused")
        }
        arrow = "desc" if self._sort_reverse else "asc"
        bar.update(
            f"[ansi_bright_green]{counts['running']} running[/]   "
            f"[bold red]{counts['exited']} stopped[/]   "
            f"[bold #ff8c00]{counts['paused']} paused[/]   "
            f"[dim]total: {len(snaps)}[/]   "
            f"[dim cyan]sort: {self._sort_key} {arrow}[/]"
        )

    def _show_disconnected(self: "DockerBrainMonitor") -> None:
        self._finish_loading()
        self._summary.update(
            "[bold red]Docker is not responding.[/] The data below is out of date. Retrying..."
        )

    def _sync_selection(self: "DockerBrainMonitor") -> None:
        """Make the selected container match the row the cursor is really on.

        Highlight events arrive late, so a queued one may describe a row the cursor
        has already left. Asking the table avoids acting on those.
        """
        table = self._table
        name = None
        if table.row_count and table.is_valid_row_index(table.cursor_row):
            name = table.ordered_row_keys[table.cursor_row].value
        if name != self._selected_name:
            self._selected_name = name
            self._show_logs_for_selection()

    def on_data_table_row_highlighted(
        self: "DockerBrainMonitor", event: ContainerTable.RowHighlighted
    ) -> None:
        self._sync_selection()

    def on_data_table_row_selected(
        self: "DockerBrainMonitor", event: ContainerTable.RowSelected
    ) -> None:
        self._sync_selection()
        if self._scan_target:  # Enter returns from a scan result to the live logs
            self._show_logs_for_selection()

    def action_cycle_sort(self: "DockerBrainMonitor") -> None:
        current = _SORT_STATES.index((self._sort_key, self._sort_reverse))
        self._sort_key, self._sort_reverse = _SORT_STATES[(current + 1) % len(_SORT_STATES)]
        if self._snapshots:
            self._update_ui(self._snapshots)
