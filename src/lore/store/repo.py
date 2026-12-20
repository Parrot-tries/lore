"""Repository: the only module that contains SQL."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from lore.clock import Clock
from lore.model.grids import GRID_H, GRID_W, pack, unpack
from lore.model.neglect import NeglectSample
from lore.model.stress import StressEvent
from lore.store import schema

logger = logging.getLogger(__name__)

LAYERS = ("traffic", "dwell", "clicks")
TABLES = (
    "meta",
    "day_grids",
    "day_apps",
    "day_activity",
    "neglect_samples",
    "stress_events",
    "rituals",
)


@dataclass(frozen=True)
class RepoStats:
    """Summary of what the database holds."""

    counts: dict[str, int]
    first_day: str | None
    last_day: str | None
    size_bytes: int
    path: str
    days: int


class Repository:
    """All persistence for Lore, backed by one SQLite file."""

    def __init__(self, path: Path | str, *, clock: Clock) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self._conn = sqlite3.connect(str(self.path), timeout=15.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=15000")
        self._conn.execute("PRAGMA foreign_keys=ON")
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            # WAL is persistent per database file; another connection may hold the
            # lock while opening. Continue with the existing journal mode.
            logger.debug("could not set WAL journal mode", exc_info=True)
        schema.migrate(self._conn)

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def __enter__(self) -> Repository:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---------------------------------------------------------------- meta
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        """Return a metadata value or the default."""
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return default if row is None else str(row["value"])

    def set_meta(self, key: str, value: str) -> None:
        """Store a metadata value."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # --------------------------------------------------------------- grids
    def add_to_day_grid(self, day: str, layer: str, delta: np.ndarray, monitor: int = 0) -> None:
        """Add a uint32 delta grid to the stored grid for (day, layer)."""
        if layer not in LAYERS:
            raise ValueError(f"unknown layer: {layer!r}")
        grid = np.asarray(delta)
        if grid.ndim != 2 or grid.dtype.kind not in "ui":
            raise ValueError("delta must be a 2D integer array")
        h, w = grid.shape
        row = self._conn.execute(
            "SELECT data, w, h FROM day_grids WHERE day = ? AND monitor = ? AND layer = ?",
            (day, monitor, layer),
        ).fetchone()
        if row is not None and int(row["w"]) == w and int(row["h"]) == h:
            existing = unpack(bytes(row["data"]), w, h)
            merged = existing.astype(np.uint64) + grid.astype(np.uint64)
        else:
            merged = grid.astype(np.uint64)
        capped = np.minimum(merged, np.iinfo(np.uint32).max).astype(np.uint32)
        blob = pack(capped)
        with self._conn:
            self._conn.execute(
                "INSERT INTO day_grids(day, monitor, layer, w, h, data) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(day, monitor, layer) DO UPDATE SET "
                "w = excluded.w, h = excluded.h, data = excluded.data",
                (day, monitor, layer, w, h, blob),
            )

    def get_day_grid(self, day: str, layer: str, monitor: int = 0) -> np.ndarray | None:
        """Return the stored grid for (day, layer), or None."""
        row = self._conn.execute(
            "SELECT data, w, h FROM day_grids WHERE day = ? AND monitor = ? AND layer = ?",
            (day, monitor, layer),
        ).fetchone()
        if row is None:
            return None
        return unpack(bytes(row["data"]), int(row["w"]), int(row["h"]))

    def list_days(self) -> list[str]:
        """Return sorted days that have any data."""
        rows = self._conn.execute(
            "SELECT day FROM day_grids UNION SELECT day FROM day_apps "
            "UNION SELECT day FROM day_activity ORDER BY day"
        ).fetchall()
        return [str(row["day"]) for row in rows]

    # ------------------------------------------------------ apps / activity
    def add_app_seconds(self, day: str, category: str, seconds: float) -> None:
        """Add seconds of app-category usage for a day."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO day_apps(day, category, seconds) VALUES (?, ?, ?) "
                "ON CONFLICT(day, category) DO UPDATE SET seconds = seconds + excluded.seconds",
                (day, category, float(seconds)),
            )

    def get_app_seconds(self, since_day: str, until_day: str) -> dict[str, dict[str, float]]:
        """Return {day: {category: seconds}} for an inclusive day range."""
        rows = self._conn.execute(
            "SELECT day, category, seconds FROM day_apps WHERE day >= ? AND day <= ? "
            "ORDER BY day, category",
            (since_day, until_day),
        ).fetchall()
        result: dict[str, dict[str, float]] = {}
        for row in rows:
            result.setdefault(str(row["day"]), {})[str(row["category"])] = float(row["seconds"])
        return result

    def add_active_seconds(self, day: str, seconds: float) -> None:
        """Add active seconds for a day."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO day_activity(day, active_seconds) VALUES (?, ?) "
                "ON CONFLICT(day) DO UPDATE SET "
                "active_seconds = active_seconds + excluded.active_seconds",
                (day, float(seconds)),
            )

    def total_active_seconds(self, until_day: str | None = None) -> float:
        """Return total active seconds, optionally up to and including a day."""
        if until_day is None:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(active_seconds), 0) AS total FROM day_activity"
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(active_seconds), 0) AS total FROM day_activity WHERE day <= ?",
                (until_day,),
            ).fetchone()
        return float(row["total"])

    # ------------------------------------------------------------- neglect
    def add_neglect_sample(self, sample: NeglectSample) -> None:
        """Insert or replace a neglect sample by its timestamp."""
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO neglect_samples"
                "(ts, uptime_days, downloads, desktop, trash, disk, tidy_age, index_value) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    int(sample.ts),
                    float(sample.uptime_days),
                    float(sample.downloads),
                    float(sample.desktop),
                    float(sample.trash),
                    float(sample.disk),
                    float(sample.tidy_age),
                    float(sample.index_value),
                ),
            )

    def latest_neglect_index(self, default: float = 0.0) -> float:
        """Return the newest smoothed neglect index."""
        row = self._conn.execute(
            "SELECT index_value FROM neglect_samples ORDER BY ts DESC LIMIT 1"
        ).fetchone()
        return float(row["index_value"]) if row is not None else float(default)

    def neglect_index_as_of(self, ts: int, default: float = 0.0) -> float:
        """Return the newest neglect index with a timestamp at or before ts."""
        row = self._conn.execute(
            "SELECT index_value FROM neglect_samples WHERE ts <= ? ORDER BY ts DESC LIMIT 1",
            (int(ts),),
        ).fetchone()
        return float(row["index_value"]) if row is not None else float(default)

    # --------------------------------------------------------------- stress
    def next_stress_id(self) -> int:
        """Return the id the next opened stress event will get."""
        row = self._conn.execute(
            "SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM stress_events"
        ).fetchone()
        return int(row["next_id"])

    def open_event(
        self, key: str, kind: str, severity: float, seed: int, geometry: dict[str, Any]
    ) -> int:
        """Insert a new open stress event and return its id."""
        payload = json.dumps(geometry, separators=(",", ":"), sort_keys=True)
        with self._conn:
            cursor = self._conn.execute(
                "INSERT INTO stress_events(key, kind, severity, opened_at, healed_at, seed, "
                "geometry) VALUES (?, ?, ?, ?, NULL, ?, ?)",
                (key, kind, float(severity), int(self.clock.now()), int(seed), payload),
            )
        return int(cursor.lastrowid or 0)

    def set_event_geometry(self, event_id: int, geometry: dict[str, Any]) -> None:
        """Replace the stored geometry of an event."""
        payload = json.dumps(geometry, separators=(",", ":"), sort_keys=True)
        with self._conn:
            self._conn.execute(
                "UPDATE stress_events SET geometry = ? WHERE id = ?", (payload, event_id)
            )

    def update_event_severity(self, event_id: int, severity: float) -> None:
        """Raise the stored maximum severity of an open event."""
        with self._conn:
            self._conn.execute(
                "UPDATE stress_events SET severity = MAX(severity, ?) "
                "WHERE id = ? AND healed_at IS NULL",
                (float(severity), event_id),
            )

    def heal_event(self, event_id: int, healed_at: int) -> None:
        """Mark an open event as healed."""
        with self._conn:
            self._conn.execute(
                "UPDATE stress_events SET healed_at = ? WHERE id = ? AND healed_at IS NULL",
                (int(healed_at), event_id),
            )

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> StressEvent:
        return StressEvent(
            id=int(row["id"]),
            key=str(row["key"]),
            kind=str(row["kind"]),
            severity=float(row["severity"]),
            opened_at=int(row["opened_at"]),
            healed_at=None if row["healed_at"] is None else int(row["healed_at"]),
            seed=int(row["seed"]),
            geometry=json.loads(str(row["geometry"])),
        )

    def open_events(self) -> list[StressEvent]:
        """Return all events that are not healed yet."""
        rows = self._conn.execute(
            "SELECT * FROM stress_events WHERE healed_at IS NULL ORDER BY opened_at, id"
        ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def all_events(self, until_ts: int | None = None) -> list[StressEvent]:
        """Return all events opened at or before until_ts, oldest first."""
        if until_ts is None:
            rows = self._conn.execute(
                "SELECT * FROM stress_events ORDER BY opened_at, id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM stress_events WHERE opened_at <= ? ORDER BY opened_at, id",
                (int(until_ts),),
            ).fetchall()
        return [self._row_to_event(row) for row in rows]

    # -------------------------------------------------------------- rituals
    def add_ritual(self, kind: str, ts: int) -> None:
        """Record a wipe or tidy ritual."""
        with self._conn:
            self._conn.execute("INSERT INTO rituals(ts, kind) VALUES (?, ?)", (int(ts), kind))

    def last_ritual(self, kind: str, until_ts: int | None = None) -> int | None:
        """Return the newest ritual timestamp for a kind, or None."""
        if until_ts is None:
            row = self._conn.execute(
                "SELECT MAX(ts) AS ts FROM rituals WHERE kind = ?", (kind,)
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT MAX(ts) AS ts FROM rituals WHERE kind = ? AND ts <= ?",
                (kind, int(until_ts)),
            ).fetchone()
        if row is None or row["ts"] is None:
            return None
        return int(row["ts"])

    # ------------------------------------------------------------ lifecycle
    def list_categories(self) -> list[str]:
        """Return the distinct app categories that have stored seconds."""
        rows = self._conn.execute(
            "SELECT DISTINCT category FROM day_apps ORDER BY category"
        ).fetchall()
        return [str(row["category"]) for row in rows]

    def stats(self) -> RepoStats:
        """Return row counts, date range and file size."""
        counts: dict[str, int] = {}
        for table in TABLES:
            row = self._conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            counts[table] = int(row["n"])
        days = self.list_days()
        size = (
            self.path.stat().st_size if str(self.path) != ":memory:" and (self.path.exists()) else 0
        )
        return RepoStats(
            counts=counts,
            first_day=days[0] if days else None,
            last_day=days[-1] if days else None,
            size_bytes=size,
            path=str(self.path),
            days=len(days),
        )

    def purge(self) -> None:
        """Drop all tables, vacuum, and recreate an empty schema."""
        with self._conn:
            for table in reversed(TABLES):
                self._conn.execute(f"DROP TABLE IF EXISTS {table}")
            self._conn.execute("PRAGMA user_version = 0")
        self._conn.execute("VACUUM")
        schema.migrate(self._conn)


def default_grid() -> np.ndarray:
    """Return an empty uint32 grid of the standard size."""
    return np.zeros((GRID_H, GRID_W), dtype=np.uint32)
