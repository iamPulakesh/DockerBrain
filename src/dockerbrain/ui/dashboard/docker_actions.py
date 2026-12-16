from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import docker


class DockerActionService:
    """Service to handle Docker actions for the TUI."""

    def __init__(self, client: docker.DockerClient):
        self.client = client

    def start_container(self, name: str) -> None:
        self.client.containers.get(name).start()

    def stop_container(self, name: str) -> None:
        self.client.containers.get(name).stop()

    def pause_container(self, name: str) -> None:
        self.client.containers.get(name).pause()

    def unpause_container(self, name: str) -> None:
        self.client.containers.get(name).unpause()

    def restart_container(self, name: str) -> None:
        self.client.containers.get(name).restart()

    def remove_container(self, name: str) -> None:
        # No force: if it was started again in the meantime, Docker should refuse.
        self.client.containers.get(name).remove()

    def fetch_logs(self, name: str, tail: int = 200) -> str:
        ctr = self.client.containers.get(name)
        return ctr.logs(tail=tail, timestamps=True).decode("utf-8", errors="replace")
