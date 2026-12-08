"""SQLite-backed state store to track seen releases."""

import os
import sqlite3
from datetime import datetime, timezone


class StateStore:
    """Persists seen release IDs across restarts."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS seen_items (
                source TEXT NOT NULL,
                item_id TEXT NOT NULL,
                seen_at TEXT NOT NULL,
                PRIMARY KEY (source, item_id)
            )
            """
        )
        self._conn.commit()

    def is_empty(self) -> bool:
        """Return True if no items have ever been recorded."""
        cur = self._conn.execute("SELECT 1 FROM seen_items LIMIT 1")
        return cur.fetchone() is None

    def is_seen(self, source: str, item_id: str) -> bool:
        """Return True if (source, item_id) has already been recorded."""
        cur = self._conn.execute(
            "SELECT 1 FROM seen_items WHERE source = ? AND item_id = ?",
            (source, item_id),
        )
        return cur.fetchone() is not None

    def mark_seen(self, source: str, item_id: str) -> None:
        """Record (source, item_id) as seen."""
        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            "INSERT OR IGNORE INTO seen_items (source, item_id, seen_at) VALUES (?, ?, ?)",
            (source, item_id, now),
        )
        self._conn.commit()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
