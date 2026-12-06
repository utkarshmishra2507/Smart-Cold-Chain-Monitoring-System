"""Store-and-forward outbox (reference implementation for device/gateway firmware).

Every reading is written to a local SQLite database *before* any transmission attempt and is
deleted only after the broker acknowledges it (MQTT QoS 1 PUBACK). If the network, broker or
platform is unavailable, readings accumulate locally and are replayed in recorded order
(oldest first) after reconnection. Replays may produce duplicates (e.g. PUBACK lost); the
platform de-duplicates on (device_id, sequence, recorded_at).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PendingMessage:
    id: int
    device_id: str
    payload: dict[str, Any]


class Outbox:
    def __init__(self, path: str, max_rows: int = 500_000) -> None:
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, "
            "payload TEXT NOT NULL, created_at REAL NOT NULL, inflight_mid INTEGER)"
        )
        self._conn.execute("CREATE INDEX IF NOT EXISTS ix_outbox_device ON outbox(device_id, id)")
        self._conn.execute("CREATE TABLE IF NOT EXISTS device_state (device_id TEXT PRIMARY KEY, sequence INTEGER)")
        self.max_rows = max_rows

    # --- sequence numbers persist across restarts (like device non-volatile memory) ----------
    def next_sequence(self, device_id: str) -> int:
        with self._lock:
            row = self._conn.execute("SELECT sequence FROM device_state WHERE device_id = ?", (device_id,)).fetchone()
            seq = (row[0] + 1) if row else 1
            self._conn.execute(
                "INSERT INTO device_state(device_id, sequence) VALUES (?, ?) "
                "ON CONFLICT(device_id) DO UPDATE SET sequence = excluded.sequence",
                (device_id, seq),
            )
            return seq

    # --- queue operations -----------------------------------------------------------------------
    def enqueue(self, device_id: str, payload: dict[str, Any]) -> int:
        with self._lock:
            count = self._conn.execute("SELECT COUNT(*) FROM outbox WHERE device_id = ?", (device_id,)).fetchone()[0]
            if count >= self.max_rows:  # bounded storage: drop the oldest (documented data loss)
                self._conn.execute(
                    "DELETE FROM outbox WHERE id = (SELECT MIN(id) FROM outbox WHERE device_id = ?)", (device_id,)
                )
            cur = self._conn.execute(
                "INSERT INTO outbox(device_id, payload, created_at) VALUES (?, ?, ?)",
                (device_id, json.dumps(payload, separators=(",", ":")), time.time()),
            )
            return int(cur.lastrowid or 0)

    def pending(self, device_id: str, limit: int) -> list[PendingMessage]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, device_id, payload FROM outbox WHERE device_id = ? AND inflight_mid IS NULL "
                "ORDER BY id LIMIT ?",
                (device_id, limit),
            ).fetchall()
        return [PendingMessage(r[0], r[1], json.loads(r[2])) for r in rows]

    def mark_inflight(self, ids: list[int], mid: int) -> None:
        with self._lock:
            self._conn.executemany("UPDATE outbox SET inflight_mid = ? WHERE id = ?", [(mid, i) for i in ids])

    def acknowledge(self, device_id: str, mid: int) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM outbox WHERE device_id = ? AND inflight_mid = ?", (device_id, mid))
            return cur.rowcount

    def release_inflight(self, device_id: str) -> None:
        """After a disconnect, unacknowledged messages become pending again (will be resent)."""
        with self._lock:
            self._conn.execute("UPDATE outbox SET inflight_mid = NULL WHERE device_id = ?", (device_id,))

    def count(self, device_id: str) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM outbox WHERE device_id = ?", (device_id,)).fetchone()[0])

    def close(self) -> None:
        with self._lock:
            self._conn.close()
