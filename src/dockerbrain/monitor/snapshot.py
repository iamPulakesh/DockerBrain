from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

IDLE_CPU_THRESHOLD: float = 0.1
IDLE_CONSECUTIVE_POLLS: int = 5
MEM_WARNING_PCT: float = 70.0
MEM_CRITICAL_PCT: float = 85.0

# SIGKILL and SIGTERM: what `docker stop` normally leaves behind, so not a crash.
_STOP_SIGNAL_CODES = (137, 143)


def short_image(image: str) -> str:
    """Image name for display. Untagged images are identified by hash, so shorten that."""
    return image[7:19] if image.startswith("sha256:") else image


@dataclass
class ContainerSnapshot:
    """One point-in-time snapshot of a container's resource usage."""

    name: str
    status: str
    cpu_percent: float = 0.0
    mem_usage_mb: float = 0.0
    mem_limit_mb: float = 0.0
    mem_percent: float = 0.0
    net_rx_bytes: int = 0
    net_tx_bytes: int = 0
    mem_cache_mb: float = 0.0
    is_idle: bool = False
    idle_polls: int = 0
    uptime_seconds: float = 0.0
    restart_count: int = 0
    image_tag: str = ""
    exit_code: int = 0
    oom_killed: bool = False
    unhealthy: bool = False  # the image's own HEALTHCHECK is failing
    has_mem_limit: bool = True
    cpu_known: bool = True  # False until a second sample makes CPU usage measurable
    is_preview: bool = False  # name and state only; no measurements yet
    mem_warning_pct: float = MEM_WARNING_PCT
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def _health(self) -> tuple[str, str]:
        """(label, Rich style) describing the container's condition."""
        if self.status == "exited":
            if self.oom_killed:
                return "OUT OF MEMORY", "red"
            if self.exit_code in _STOP_SIGNAL_CODES:
                return f"STOPPED ({self.exit_code})", "dim"
            if self.exit_code:
                return f"EXIT CODE {self.exit_code}", "red"
            return "STOPPED", "dim"
        if self.status == "dead":
            return "DEAD", "red"
        if self.status == "restarting":
            return "RESTARTING", "red"
        if self.status != "running":
            return self.status.upper(), "dim"
        if self.unhealthy:
            return "UNHEALTHY", "red"
        if self.is_idle:
            return "IDLE", "red"
        if self.mem_percent > max(MEM_CRITICAL_PCT, self.mem_warning_pct):
            return "CRITICAL", "red"
        if self.mem_percent > self.mem_warning_pct:
            return "WARNING", "yellow"
        return "HEALTHY", "green"

    @property
    def health_label(self) -> str:
        return self._health[0]

    @property
    def health_style(self) -> str:
        """Return a Rich style string based on health status."""
        return self._health[1]
