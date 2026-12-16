"""ContainerMonitor — polls Docker, stores snapshots via injected repository."""

from __future__ import annotations

import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import docker
from docker.errors import NotFound
from docker.utils import version_lt

from dockerbrain.config.settings import MonitorConfig
from dockerbrain.docker_client.connection import get_client
from dockerbrain.docker_client.metrics import calc_cpu_percent, parse_container_stats
from dockerbrain.monitor.snapshot import ContainerSnapshot, short_image
from dockerbrain.storage.metrics_repository import MetricsRepository

_MAX_WORKERS = 8

# History is for trends, so it does not need every one-second poll.
_STORE_EVERY_SECONDS = 5.0


def _supports_one_shot(client: docker.DockerClient) -> bool:
    """One-shot stats return at once; without them each call blocks for over a second."""
    try:
        return not version_lt(client.api._version, "1.41")
    except Exception:
        return False


def _image_name(attrs: dict) -> str:
    """Image as the user wrote it. Works even after the image itself was deleted."""
    return short_image(attrs.get("Config", {}).get("Image") or attrs.get("Image", ""))


class ContainerMonitor:
    """Polls Docker container stats and tracks idle state."""

    def __init__(
        self,
        interval: int = 1,
        metrics_repo: MetricsRepository | None = None,
        config: MonitorConfig | None = None,
        client: docker.DockerClient | None = None,
    ) -> None:
        self.interval = interval
        self.config = config or MonitorConfig()
        self.client = client or get_client()
        self.storage_error: str | None = None
        self._metrics_repo = metrics_repo or MetricsRepository()
        self._one_shot = _supports_one_shot(self.client)
        # All keyed by container ID. Each worker thread only touches its own container.
        self._prev_cpu: dict[str, dict] = {}
        self._idle_counter: dict[str, int] = {}
        self._paused_uptime: dict[str, float] = {}
        self._last: dict[str, ContainerSnapshot] = {}
        self._last_store = 0.0

    def _read_stats(self, ctr: object) -> tuple[dict, bool]:
        """Fetch raw stats. Returns (stats, whether CPU usage can be calculated).

        CPU usage is the difference between two samples, so it is unknown the first
        time a container is seen.
        """
        if not self._one_shot:
            return ctr.stats(stream=False), True

        raw = ctr.stats(stream=False, one_shot=True)
        prev = self._prev_cpu.get(ctr.id)
        self._prev_cpu[ctr.id] = raw.get("cpu_stats", {})
        raw["precpu_stats"] = prev or {}
        return raw, prev is not None

    def _fetch_one(self, ctr: object) -> ContainerSnapshot | None:
        """Snapshot a single container. Returns None if it no longer exists."""
        try:
            ctr.reload()
            snap = self._build_snapshot(ctr)
        except NotFound:
            return None
        except Exception:
            # One failed read should not make the row flicker out of the table.
            return self._last.get(ctr.id)
        self._last[ctr.id] = snap
        return snap

    def _build_snapshot(self, ctr: object) -> ContainerSnapshot:
        attrs = ctr.attrs
        state = attrs.get("State", {})
        status = ctr.status
        snap = ContainerSnapshot(
            name=ctr.name,
            status=status,
            restart_count=attrs.get("RestartCount", 0),
            image_tag=_image_name(attrs),
            exit_code=state.get("ExitCode", 0),
            oom_killed=bool(state.get("OOMKilled")),
            unhealthy=(state.get("Health") or {}).get("Status") == "unhealthy",
            has_mem_limit=bool((attrs.get("HostConfig") or {}).get("Memory")),
            mem_warning_pct=self.config.alert_memory_pct,
        )

        if status not in ("running", "paused"):
            for cache in (self._prev_cpu, self._idle_counter, self._paused_uptime):
                cache.pop(ctr.id, None)
            return snap

        raw, cpu_known = self._read_stats(ctr)
        parsed = parse_container_stats(
            raw=raw,
            status=status,
            previous_paused_uptime=self._paused_uptime.get(ctr.id, 0.0),
            started_at=state.get("StartedAt", ""),
        )
        for key, value in parsed.items():
            setattr(snap, key, value)

        if status == "running":
            self._paused_uptime[ctr.id] = snap.uptime_seconds
            snap.cpu_known = cpu_known
            if not cpu_known:
                return snap
            snap.cpu_percent = calc_cpu_percent(raw)
            if snap.cpu_percent < self.config.alert_cpu_idle:
                self._idle_counter[ctr.id] = self._idle_counter.get(ctr.id, 0) + 1
            else:
                self._idle_counter[ctr.id] = 0
            snap.idle_polls = self._idle_counter[ctr.id]
            snap.is_idle = snap.idle_polls >= self.config.idle_consecutive_polls
        return snap

    def poll(self, store: bool = True) -> list[ContainerSnapshot]:
        """Collect one snapshot for every container in parallel."""
        containers = list(self.client.containers.list(all=True, sparse=True))

        live_ids = {ctr.id for ctr in containers}
        for cache in (self._prev_cpu, self._idle_counter, self._paused_uptime, self._last):
            for gone in cache.keys() - live_ids:
                del cache[gone]

        if not containers:
            return []

        with ThreadPoolExecutor(max_workers=min(len(containers), _MAX_WORKERS)) as pool:
            snapshots = [s for s in pool.map(self._fetch_one, containers) if s is not None]

        measured = [s for s in snapshots if s.status == "running" and s.cpu_known]
        if store and measured and time.monotonic() - self._last_store >= _STORE_EVERY_SECONDS:
            self._last_store = time.monotonic()
            self._store(measured)

        snapshots.sort(key=lambda s: s.name)
        return snapshots

    def _store(self, snapshots: list[ContainerSnapshot]) -> None:
        """Save history. A storage problem must never stop live monitoring."""
        try:
            self._metrics_repo.store_snapshots(snapshots)
            self.storage_error = None
        except (sqlite3.Error, OSError) as exc:
            self.storage_error = str(exc)

    def prune_history(self) -> None:
        """Drop metrics older than the configured number of days (0 keeps everything)."""
        if self.config.history_days:
            try:
                self._metrics_repo.prune(self.config.history_days)
            except (sqlite3.Error, OSError) as exc:
                self.storage_error = str(exc)
