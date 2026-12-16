from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Label, Static
from textual.widgets.data_table import ColumnKey, RowKey


class SummaryBar(Static):
    """Displays global counts and stats."""


class ContainerTable(DataTable):
    """Table for displaying container snapshots."""

    name_column: ColumnKey

    def on_mount(self) -> None:
        keys = self.add_columns(
            "  State",
            "Name",
            "Image",
            "Status",
            "CPU %",
            "MEM",
            "MEM %",
            "Net In / Out",
            "Uptime",
        )
        self.name_column = keys[1]

    @property
    def ordered_row_keys(self) -> list[RowKey]:
        """Row keys in the order they are displayed."""
        return [row.key for row in self.ordered_rows]


class ConfirmScreen(ModalScreen[bool]):
    """A yes/no question. Anything but an explicit yes means no."""

    CSS = """
    ConfirmScreen {
        align: center middle;
    }
    #confirm_box {
        width: auto;
        max-width: 80%;
        height: auto;
        padding: 1 3;
        border: round $error;
        background: $surface;
    }
    #confirm_box Label {
        width: auto;
    }
    """

    BINDINGS = [
        Binding("y", "answer(True)", "Yes"),
        Binding("n,escape,q", "answer(False)", "No"),
    ]

    def __init__(self, question: str) -> None:
        super().__init__()
        self._question = question

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm_box"):
            yield Label(self._question, markup=False)
            yield Label("\n[bold]y[/] Yes    [bold]n[/] No")

    def action_answer(self, confirmed: bool) -> None:
        self.dismiss(confirmed)
