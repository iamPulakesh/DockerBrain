"""Minimal read-only Docker requests that need no SDK.

Loading the Docker SDK takes the better part of a second. These helpers let the first
screen show real data before that. They only cover the default local daemon and return
None for anything else, so callers must be ready to fall back to the SDK.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from typing import Any, Callable

from dockerbrain.monitor.snapshot import ContainerSnapshot, short_image

_PIPE = r"\\.\pipe\docker_engine"
_SOCKET = "/var/run/docker.sock"
_EXITED = re.compile(r"Exited \((\d+)\)")


def _exchange(request: bytes) -> bytes:
    """Send a request to the local daemon and read until it closes the connection."""
    if sys.platform == "win32":
        with open(_PIPE, "r+b", buffering=0) as pipe:
            pipe.write(request)
            return _read_all(pipe.read)

    import socket

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect(_SOCKET)
        sock.sendall(request)
        return _read_all(sock.recv)


def _read_all(read: Any) -> bytes:
    chunks = []
    while True:
        try:
            chunk = read(65536)
        except BrokenPipeError:  # how Windows reports the end of a pipe
            chunk = b""
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def quick_get(path: str) -> Any | None:
    """GET a Docker API path as JSON, or None if that was not possible."""
    if os.environ.get("DOCKER_HOST"):
        return None
    try:
        # HTTP/1.0, so the reply is neither chunked nor kept open.
        reply = _exchange(f"GET {path} HTTP/1.0\r\nHost: docker\r\n\r\n".encode())
        head, _, body = reply.partition(b"\r\n\r\n")
        if head.split(b" ", 2)[1] != b"200":
            return None
        return json.loads(body)
    except (OSError, ValueError, IndexError):
        return None


def _to_preview(item: dict) -> ContainerSnapshot:
    detail = item.get("Status", "")
    exited = _EXITED.search(detail)
    return ContainerSnapshot(
        name=item["Names"][0].lstrip("/"),
        status=item["State"],
        image_tag=short_image(item.get("Image", "")),
        exit_code=int(exited.group(1)) if exited else 0,
        unhealthy="(unhealthy)" in detail,
        cpu_known=False,
        is_preview=True,
    )


class ContainerPreview:
    """Fetches the container list in the background while the dashboard is loading."""

    def __init__(self, on_ready: Callable[[list[ContainerSnapshot]], None] | None = None) -> None:
        self._snapshots: list[ContainerSnapshot] = []
        self._on_ready = on_ready
        # Daemon: a daemon that never answers must not keep the program alive.
        self._thread = threading.Thread(target=self._fetch, daemon=True)
        self._thread.start()

    def _fetch(self) -> None:
        try:
            items = quick_get("/containers/json?all=1") or []
            snaps = sorted((_to_preview(item) for item in items), key=lambda s: s.name.lower())
        except (KeyError, IndexError, TypeError):
            return
        self._snapshots = snaps
        if self._on_ready:
            self._on_ready(snaps)

    def result(self) -> list[ContainerSnapshot]:
        """What has arrived by now; empty if it is not there yet."""
        self._thread.join(timeout=0.1)
        return self._snapshots
