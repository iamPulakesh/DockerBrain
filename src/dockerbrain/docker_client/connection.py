"""Docker connection wrapper and OS-specific offline hint."""

from __future__ import annotations

import os
import sys
import time

import docker
from docker.errors import DockerException


def get_docker_offline_hint() -> str:
    """Return an OS-specific hint for starting Docker."""
    if sys.platform == "win32":
        return "Make sure Docker Desktop is running, then try again."
    elif sys.platform == "darwin":
        return (
            "Make sure Docker Desktop (or OrbStack/Colima) is running, then try again."
        )
    else:
        return "Make sure the Docker daemon is running (e.g. `sudo systemctl start docker`), then try again."


def _context_host() -> str | None:
    """Local socket of the active `docker context`, if any.

    The Docker SDK ignores contexts, so setups like Colima or Docker Desktop on
    Linux work with the `docker` command but not with `docker.from_env()`.
    """
    if os.environ.get("DOCKER_HOST"):
        return None
    try:
        from docker.context import ContextAPI

        host = ContextAPI.get_current_context().Host
    except Exception:
        return None
    return host if host and host.startswith(("unix://", "npipe://")) else None


def _shorten_pipe_retries() -> None:
    """Stop the Docker SDK from sleeping a full second when a Windows pipe is busy.

    That happens whenever several connections open at once, as on the first poll, and
    the pipe is usually free again within milliseconds. Same wait in total, finer steps.
    """
    from types import SimpleNamespace

    from docker.transport import npipesocket

    npipesocket.time = SimpleNamespace(sleep=lambda _seconds: time.sleep(0.02))
    npipesocket.MAXIMUM_RETRY_COUNT = 300


if sys.platform == "win32":
    _shorten_pipe_retries()


def get_client() -> docker.DockerClient:
    """Return a client for a daemon that answered a ping, or raise DockerException."""
    try:
        client = docker.from_env()
        client.ping()
        return client
    except (DockerException, OSError) as exc:
        first_error = exc

    host = _context_host()
    if host:
        try:
            client = docker.DockerClient(base_url=host)
            client.ping()
            return client
        except (DockerException, OSError):
            pass
    raise DockerException(str(first_error)) from first_error


def explain_docker_error(exc: Exception) -> str:
    """One sentence telling the user how to fix a failed connection."""
    if "permission denied" in str(exc).lower():
        return (
            "Your user is not allowed to use Docker. Run "
            "`sudo usermod -aG docker $USER`, then log out and back in."
        )
    return get_docker_offline_hint()
