"""Drives the real dashboard with key presses against a fake Docker client."""

from __future__ import annotations

import asyncio
import os
import threading

import pytest

from dockerbrain.config.settings import MonitorConfig
from dockerbrain.monitor.collector import ContainerMonitor
from dockerbrain.monitor.snapshot import ContainerSnapshot
from dockerbrain.ui.dashboard.app import DockerBrainMonitor
from dockerbrain.ui.dashboard.formatters import format_log_line
from dockerbrain.ui.dashboard.widgets import ConfirmScreen
from tests.fakes import FakeClient


class Harness:
    def __init__(self, app, pilot, client):
        self.app, self.pilot, self.client = app, pilot, client
        self.notes: list[str] = []
        original = app.notify

        def notify(message, **kwargs):
            self.notes.append(message)
            original(message, **kwargs)

        app.notify = notify

    async def until(self, condition, timeout=8.0):
        """Poll until condition() holds; fails the test if it never does."""
        for _ in range(int(timeout / 0.05)):
            if condition():
                return
            await self.pilot.pause(0.05)
        raise AssertionError("condition was never met")

    async def refresh(self):
        self.app._poll_stats()
        await self.until(lambda: not self.app._is_polling and not self.app._log_fetching)

    async def select(self, name):
        self.app._table.move_cursor(row=self.names.index(name))
        await self.until(lambda: self.app._selected_name == name and self.app._log_lines is not None)

    @property
    def names(self):
        return [key.value for key in self.app._table.ordered_row_keys]

    @property
    def log_text(self):
        return "\n".join(line.text for line in self.app._log_pane.lines)


@pytest.fixture()
def drive():
    def run(scenario, client, connect=None, preview=list):
        async def main():
            # A long interval, so tests decide when polls happen.
            app = DockerBrainMonitor(
                config=MonitorConfig(interval=3600),
                preview=preview,
                connect=connect or (lambda cfg: ContainerMonitor(client=client, config=cfg)),
            )
            async with app.run_test(size=(140, 40)) as pilot:
                harness = Harness(app, pilot, client)
                await harness.until(
                    lambda: not app._table.loading and (preview is not list or not app._is_polling)
                )
                await pilot.pause()
                await scenario(harness)

        asyncio.run(main())

    return run


@pytest.fixture()
def client():
    fake = FakeClient()
    for name in ("api", "db", "web"):
        fake.add(name)
    return fake


def test_arrow_keys_select_containers_right_away(drive, client):
    async def scenario(h):
        await h.until(lambda: h.app.focused is h.app._table)
        await h.pilot.press("down")
        await h.until(lambda: h.app._selected_name == "db")

    drive(scenario, client)


def test_selection_survives_sorting_and_list_changes(drive, client):
    async def scenario(h):
        await h.select("db")
        client.all[2].cpu_per_sample = 900
        await h.refresh()
        await h.pilot.press("c", "c")  # name desc, then cpu desc
        assert h.names[0] == "web"
        client.add("aaa")
        client.all.pop(0)
        await h.refresh()
        assert sorted(h.names) == ["aaa", "db", "web"]
        assert h.app._selected_name == "db"
        assert h.names[h.app._table.cursor_row] == "db"

    drive(scenario, client)


def test_logs_append_without_moving_a_scrolled_up_view(drive, client):
    api = client.all[0]
    for i in range(100):
        api.log(f"line {i}")

    async def scenario(h):
        pane = h.app._log_pane
        await h.until(lambda: "line 99" in h.log_text)
        await h.until(lambda: pane.scroll_offset.y == pane.max_scroll_y > 0)
        pane.scroll_to(y=5, animate=False)
        await h.pilot.pause()
        api.log("fresh")
        await h.refresh()
        assert "fresh" in h.log_text
        assert h.log_text.count("line 99") == 1
        assert pane.scroll_offset.y == 5

        pane.scroll_end(animate=False)
        await h.pilot.pause()
        api.log("newest")
        await h.refresh()
        await h.until(lambda: pane.scroll_offset.y == pane.max_scroll_y)

    drive(scenario, client)


def test_remove_asks_first(drive, client):
    client.all[0].status = "exited"

    async def scenario(h):
        await h.select("api")
        await h.pilot.press("x")
        await h.until(lambda: isinstance(h.app.screen, ConfirmScreen))
        await h.refresh()  # polling keeps working behind the dialog
        await h.pilot.press("n")
        await h.pilot.pause()
        assert "api" in h.names
        await h.pilot.press("x")
        await h.until(lambda: isinstance(h.app.screen, ConfirmScreen))
        await h.pilot.press("y")
        await h.until(lambda: "api" not in h.names)
        assert h.app._selected_name == "db"

    drive(scenario, client)


def test_running_container_cannot_be_removed(drive, client):
    async def scenario(h):
        await h.pilot.press("x")
        await h.pilot.pause()
        assert not isinstance(h.app.screen, ConfirmScreen)
        assert h.notes == ["Stop api before removing it"]

    drive(scenario, client)


def test_pause_resume_stop_start_restart(drive, client):
    api = client.all[0]

    async def scenario(h):
        for key, status in [
            ("p", "paused"), ("p", "running"), ("s", "exited"), ("p", "running"),
            ("s", "exited"), ("t", "running"),
        ]:
            await h.pilot.press(key)
            await h.until(lambda: api.status == status and not h.app._busy)
            await h.refresh()
        assert h.notes == [
            "Paused api", "Resumed api", "Stopped api", "Started api", "Stopped api", "Restarted api",
        ]

    drive(scenario, client)


def test_docker_error_with_brackets_is_shown(drive, client):
    async def scenario(h):
        h.app._start_action("api", "removing", "Removed", h.app._action_service.remove_container)
        await h.until(lambda: bool(h.notes))
        assert "cannot remove [/running] container" in h.notes[0]

    drive(scenario, client)


def test_docker_going_away_and_coming_back(drive, client):
    async def scenario(h):
        client.down = True
        await h.refresh()
        assert "not responding" in str(h.app._summary.render())
        assert h.names == ["api", "db", "web"]
        client.down = False
        await h.refresh()
        assert "3 running" in str(h.app._summary.render())

    drive(scenario, client)


def test_waits_for_docker_to_start(drive, client):
    attempts = []

    def connect(config):
        attempts.append(1)
        if len(attempts) == 1:
            raise ConnectionError("no daemon")
        return ContainerMonitor(client=client, config=config)

    async def scenario(h):
        assert "Docker is not available" in str(h.app._summary.render())
        await h.pilot.press("s", "p", "t", "x", "i", "c", "e", "escape")  # none may crash
        h.app._poll_stats()
        await h.until(lambda: sorted(h.names) == ["api", "db", "web"])

    drive(scenario, client, connect)


def test_first_screen_shows_containers_before_docker_is_connected(drive, client):
    go = threading.Event()

    def connect(config):
        go.wait(10)
        return ContainerMonitor(client=client, config=config)

    def preview():
        return [
            ContainerSnapshot("api", "running", is_preview=True, cpu_known=False),
            ContainerSnapshot("db", "exited", exit_code=1, is_preview=True, cpu_known=False),
        ]

    async def scenario(h):
        try:
            assert h.names == ["api", "db"]
            assert "HEALTHY" not in str(h.app._table.get_row("api"))
            assert "EXIT CODE 1" in str(h.app._table.get_row("db"))
            await h.pilot.press("s", "i")
            assert h.notes == ["Still connecting to Docker"] * 2
        finally:
            go.set()
        await h.until(lambda: h.names == ["api", "db", "web"])
        await h.until(lambda: "HEALTHY" in str(h.app._table.get_row("api")))

    drive(scenario, client, connect, preview)


def test_columns_stay_aligned_when_values_grow(drive, client):
    async def scenario(h):
        table = h.app._table

        def line_lengths():
            text = [h.app.screen._compositor.render_strips()[y].text for y in range(*rows)]
            return {line.index("HEALTHY") for line in text}

        await h.refresh()
        top = table.region.y + 1
        rows = (top, top + 3)
        await h.until(lambda: len(line_lengths()) == 1)
        before = line_lengths()
        client.all[1].cpu_per_sample = 5000  # 0.0% -> 500.0%
        await h.refresh()
        await h.until(lambda: "500.0%" in str(table.get_row("db")))
        await h.pilot.pause(0.2)
        assert line_lengths() == before

    drive(scenario, client)


def test_refresh_does_not_query_the_terminal(drive, client, monkeypatch):
    """Each query takes milliseconds on Windows, and one per table cell froze the screen."""
    calls = []

    def count_call(*_):
        calls.append(1)
        return os.terminal_size((80, 24))

    async def scenario(h):
        client.add("extra-long-container-name")
        # Undone right after the refresh: this is the real os module, and pytest itself
        # calls the same function to print its progress.
        with monkeypatch.context() as patch:
            patch.setattr("rich.console.os.get_terminal_size", count_call)
            await h.refresh()
        assert "extra-long-container-name" in h.names
        assert h.app.console.size == (140, 40)
        assert calls == []

    drive(scenario, client)


def test_no_containers(drive):
    async def scenario(h):
        assert "No containers yet" in str(h.app._summary.render())
        await h.pilot.press("s", "x", "i", "c", "r")
        client.add("first")
        await h.refresh()
        await h.until(lambda: h.app._selected_name == "first")

    client = FakeClient()
    drive(scenario, client)


def test_scan_shows_analysis_and_refresh_returns_to_logs(drive, client, monkeypatch):
    client.all[0].status = "exited"
    client.all[0].attrs["State"]["ExitCode"] = 1
    client.all[0].log("boom")
    monkeypatch.setattr(
        "dockerbrain.monitor.log_analyzer.analyze_logs_stream",
        lambda *_: iter(["## Root Cause\nno ", "[/db] found"]),
    )

    async def scenario(h):
        await h.pilot.press("i")
        await h.until(lambda: "End of analysis" in h.log_text)
        assert "no [/db] found" in h.log_text
        await h.refresh()
        assert "boom" not in h.log_text  # live logs must not overwrite the result
        await h.pilot.press("r")
        await h.until(lambda: "boom" in h.log_text)

    drive(scenario, client)


def test_scan_without_sdk_or_config_does_not_crash(drive, client, monkeypatch):
    client.all[0].status = "dead"
    monkeypatch.setattr("dockerbrain.config.settings.read_rc_section", lambda _: {})

    async def scenario(h):
        await h.pilot.press("i")
        await h.until(lambda: "Analysis failed: Missing 'provider'" in h.log_text)
        assert h.app.is_running

    drive(scenario, client)


def test_switching_container_discards_a_running_scan(drive, client, monkeypatch):
    client.all[0].status = "dead"
    client.all[1].log("db log")
    release = []

    def slow_stream(*_):
        import time

        while not release:
            time.sleep(0.02)
        yield "late answer\n"

    monkeypatch.setattr("dockerbrain.monitor.log_analyzer.analyze_logs_stream", slow_stream)

    async def scenario(h):
        await h.pilot.press("i")
        await h.until(lambda: "please wait" in h.log_text)
        await h.select("db")
        release.append(True)
        await h.pilot.pause(0.2)
        assert "late answer" not in h.log_text
        assert "db log" in h.log_text

    drive(scenario, client)


def test_expand_moves_focus_to_logs_and_back(drive, client):
    async def scenario(h):
        await h.pilot.press("e")
        assert h.app.focused is h.app._log_pane
        await h.pilot.press("escape")
        assert h.app.focused is h.app._table

    drive(scenario, client)


def test_log_line_formatting():
    line = format_log_line("2026-01-01T10:00:00.123456789Z \x1b[32mok\x1b[0m [/api] [bold]x[/bold]")
    assert line.plain.endswith("ok [/api] [bold]x[/bold]")
    assert "\x1b" not in line.plain
    assert format_log_line("2026-01-01T10:00:00Z 10%\r50%\r100%\r").plain.endswith("] 100%")
    assert format_log_line("no timestamp").plain == "no timestamp"
