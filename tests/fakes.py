"""A small in-memory stand-in for the Docker SDK client."""

from __future__ import annotations

from types import SimpleNamespace

from docker.errors import APIError, NotFound


class FakeContainer:
    def __init__(self, client, name, status="running", exit_code=0, logs=(), **state):
        self.client = client
        self.id = f"id-{name}"
        self.name = name
        self.lines = list(logs)
        self.cpu_per_sample = 0
        self.stats_error: Exception | None = None
        self._cpu = 0
        self._system = 0
        self.attrs = {
            "State": {"Status": status, "ExitCode": exit_code, "StartedAt": "", **state},
            "Config": {"Image": f"{name}:latest"},
            "HostConfig": {"Memory": 0},
            "RestartCount": 0,
        }

    @property
    def status(self):
        return self.attrs["State"]["Status"]

    @status.setter
    def status(self, value):
        self.attrs["State"]["Status"] = value

    def reload(self):
        if self not in self.client.all:
            raise NotFound("gone")

    def stats(self, stream=False, one_shot=False):
        if self.stats_error:
            raise self.stats_error
        self._cpu += self.cpu_per_sample
        self._system += 1000
        return {
            "cpu_stats": {
                "cpu_usage": {"total_usage": self._cpu},
                "system_cpu_usage": self._system,
                "online_cpus": 1,
            },
            "memory_stats": {"usage": 50 * 1024 * 1024, "limit": 100 * 1024 * 1024},
        }

    def log(self, message):
        number = len(self.lines)
        self.lines.append(f"2026-01-01T00:00:{number % 60:02d}.{number:09d}Z {message}")

    def logs(self, tail=200, timestamps=True):
        return "".join(line + "\n" for line in self.lines[-tail:]).encode()

    def start(self):
        self.status = "running"

    unpause = restart = start

    def stop(self):
        self.status = "exited"

    def pause(self):
        self.status = "paused"

    def remove(self):
        if self.status == "running":
            raise APIError("conflict", explanation="cannot remove [/running] container")
        self.client.all.remove(self)


class FakeClient:
    def __init__(self):
        self.all: list[FakeContainer] = []
        self.down = False
        self.api = SimpleNamespace(_version="1.45")
        self.containers = SimpleNamespace(list=self._list, get=self._get)

    def add(self, name, **kwargs) -> FakeContainer:
        self.all.append(FakeContainer(self, name, **kwargs))
        return self.all[-1]

    def _list(self, **_):
        if self.down:
            raise ConnectionError("daemon went away")
        return list(self.all)

    def _get(self, name):
        for ctr in self.all:
            if ctr.name == name:
                return ctr
        raise NotFound("no such container")
