"""Shared test fixtures."""

import pytest


@pytest.fixture(autouse=True)
def _isolated_environment(tmp_path, monkeypatch):
    """Keep tests away from the developer's real Docker daemon, config and database."""
    monkeypatch.setattr("dockerbrain.docker_client.connection._context_host", lambda: None)
    monkeypatch.setattr("dockerbrain.storage.database._DB_PATH", tmp_path / "metrics.db")
