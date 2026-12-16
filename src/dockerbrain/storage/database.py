"""Connection factory and schema creation."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path.home() / ".dockerbrain" / "metrics.db"

# Module-level path — can be monkeypatched in tests
_DB_PATH = DEFAULT_DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS container_metrics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT    NOT NULL,
    container       TEXT    NOT NULL,
    status          TEXT,
    cpu_percent     REAL,
    mem_usage_mb    REAL,
    mem_limit_mb    REAL,
    mem_percent     REAL,
    net_rx_bytes    INTEGER,
    net_tx_bytes    INTEGER,
    is_idle         INTEGER DEFAULT 0,
    idle_polls      INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_metrics_timestamp ON container_metrics (timestamp);
CREATE INDEX IF NOT EXISTS idx_metrics_container ON container_metrics (container, id);
CREATE TABLE IF NOT EXISTS ai_suggestions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT    NOT NULL,
    summary         TEXT    NOT NULL,
    full_response   TEXT
);
"""


class Database:
    """Manages the SQLite connection and schema initialization."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or _DB_PATH

    def connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path))
        conn.executescript(_SCHEMA)
        return conn

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """Open a connection, commit on success, and always close it."""
        conn = self.connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()


def get_connection() -> sqlite3.Connection:
    """Module-level convenience function — uses _DB_PATH."""
    return Database(_DB_PATH).connect()
