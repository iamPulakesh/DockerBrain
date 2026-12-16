from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

import pytest

from dockerbrain.config.settings import MonitorConfig
from dockerbrain.docker_client import quick
from dockerbrain.monitor import collector
from dockerbrain.monitor.log_analyzer import _build_prompt, check_container_status
from dockerbrain.storage.metrics_repository import MetricsRepository
from tests.fakes import FakeClient


@pytest.fixture()
def client():
    return FakeClient()


def make_monitor(client, **config):
    return collector.ContainerMonitor(client=client, config=MonitorConfig(**config))


def labels(monitor):
    return {s.name: s.health_label for s in monitor.poll()}


def test_cpu_is_unknown_until_the_second_sample(client):
    client.add("busy").cpu_per_sample = 500
    monitor = make_monitor(client)
    assert monitor.poll()[0].cpu_known is False
    assert MetricsRepository().get_all_container_names() == []  # nothing misleading is saved
    second = monitor.poll()[0]
    assert second.cpu_known and second.cpu_percent == pytest.approx(50.0)


def test_stopped_containers_are_never_healthy_or_idle(client):
    client.add("crashed", status="exited", exit_code=1)
    client.add("finished", status="exited", exit_code=0)
    client.add("killed", status="exited", exit_code=137)
    client.add("oom", status="exited", exit_code=137, OOMKilled=True)
    client.add("paused", status="paused")
    monitor = make_monitor(client)
    for _ in range(10):
        result = labels(monitor)
    assert result == {
        "crashed": "EXIT CODE 1",
        "finished": "STOPPED",
        "killed": "STOPPED (137)",
        "oom": "OUT OF MEMORY",
        "paused": "PAUSED",
    }


def test_failing_healthcheck_is_shown(client):
    client.add("web", Health={"Status": "unhealthy"})
    assert labels(make_monitor(client)) == {"web": "UNHEALTHY"}


def test_thresholds_come_from_config(client):
    client.add("web").cpu_per_sample = 500  # 50% memory
    assert labels(make_monitor(client)) == {"web": "HEALTHY"}
    assert labels(make_monitor(client, alert_memory_pct=40)) == {"web": "WARNING"}

    client.all[0].cpu_per_sample = 0
    monitor = make_monitor(client, idle_consecutive_polls=2)
    assert [labels(monitor)["web"] for _ in range(3)] == ["HEALTHY", "HEALTHY", "IDLE"]


def test_one_failed_read_keeps_the_row(client):
    ctr = client.add("web")
    monitor = make_monitor(client)
    monitor.poll()
    ctr.stats_error = RuntimeError("timeout")
    assert [s.name for s in monitor.poll()] == ["web"]


def test_removed_container_disappears_and_is_forgotten(client):
    client.add("web")
    monitor = make_monitor(client)
    monitor.poll()
    client.all.clear()
    assert monitor.poll() == []
    assert not monitor._prev_cpu and not monitor._last


def test_only_running_containers_are_stored(client):
    client.add("web")
    client.add("old", status="exited")
    monitor = make_monitor(client)
    monitor.poll()
    monitor.poll()
    assert MetricsRepository().get_all_container_names() == ["web"]


def test_storage_failure_does_not_stop_monitoring(client):
    client.add("web")
    repo = MagicMock()
    repo.store_snapshots.side_effect = sqlite3.OperationalError("disk full")
    monitor = collector.ContainerMonitor(client=client, metrics_repo=repo)
    monitor.poll()
    assert len(monitor.poll()) == 1
    assert monitor.storage_error == "disk full"


def test_prune_removes_only_old_rows():
    repo = MetricsRepository()
    repo.store_raw({"name": "old", "timestamp": "2001-01-01T00:00:00+00:00"})
    repo.store_raw({"name": "new"})
    assert repo.prune(7) == 1
    assert repo.get_all_container_names() == ["new"]


def test_quick_list_parses_the_raw_api_reply(monkeypatch):
    body = (
        b'[{"Names":["/web"],"State":"running","Image":"nginx","Status":"Up 1s (unhealthy)"},'
        b'{"Names":["/job"],"State":"exited","Image":"sha256:0123456789abcdef","Status":"Exited (3) 1s ago"}]'
    )
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(quick, "_exchange", lambda _: b"HTTP/1.0 200 OK\r\nA: b\r\n\r\n" + body)
    job, web = quick.ContainerPreview().result()
    assert (web.name, web.image_tag, web.health_label) == ("web", "nginx", "UNHEALTHY")
    assert (job.name, job.image_tag, job.health_label) == ("job", "0123456789ab", "EXIT CODE 3")


@pytest.mark.parametrize("reply", [b"", b"garbage", b"HTTP/1.0 500 Oops\r\n\r\n{}", b"HTTP/1.0 200 OK\r\n\r\n<"])
def test_quick_list_gives_up_quietly(monkeypatch, reply):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(quick, "_exchange", lambda _: reply)
    assert quick.ContainerPreview().result() == []


@pytest.mark.parametrize(
    ("status", "state", "healthy"),
    [
        ("running", {}, True),
        ("running", {"Health": {"Status": "unhealthy"}}, False),
        ("exited", {"exit_code": 0}, True),
        ("exited", {"exit_code": 1}, False),
        ("exited", {"exit_code": 137, "OOMKilled": True}, False),
        ("created", {}, True),
        ("restarting", {}, False),
    ],
)
def test_scan_only_analyzes_failures(client, status, state, healthy):
    client.add("web", status=status, **state)
    assert check_container_status(client, "web").healthy is healthy


def test_scan_of_missing_container_stops_early(client):
    assert check_container_status(client, "ghost").healthy is True


def test_scan_prompt_has_exit_details_and_no_secrets(client):
    ctr = client.add("web", status="exited", exit_code=3)
    prompt = _build_prompt(ctr, "connecting with password=hunter2\n")
    assert "Exit code: 3" in prompt
    assert "hunter2" not in prompt
