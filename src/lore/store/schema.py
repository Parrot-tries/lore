"""Database schema and migrations for Lore."""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1

DDL_V1 = """
CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS day_grids (
  day     TEXT    NOT NULL,
  monitor INTEGER NOT NULL DEFAULT 0,
  layer   TEXT    NOT NULL CHECK (layer IN ('traffic','dwell','clicks')),
  w       INTEGER NOT NULL,
  h       INTEGER NOT NULL,
  data    BLOB    NOT NULL,
  PRIMARY KEY (day, monitor, layer)
);

CREATE TABLE IF NOT EXISTS day_apps (
  day      TEXT NOT NULL,
  category TEXT NOT NULL,
  seconds  REAL NOT NULL,
  PRIMARY KEY (day, category)
);

CREATE TABLE IF NOT EXISTS day_activity (
  day            TEXT PRIMARY KEY,
  active_seconds REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS neglect_samples (
  ts            INTEGER PRIMARY KEY,
  uptime_days   REAL NOT NULL,
  downloads     REAL NOT NULL,
  desktop       REAL NOT NULL,
  trash         REAL NOT NULL,
  disk          REAL NOT NULL,
  tidy_age      REAL NOT NULL,
  index_value   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS stress_events (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  key       TEXT    NOT NULL,
  kind      TEXT    NOT NULL,
  severity  REAL    NOT NULL,
  opened_at INTEGER NOT NULL,
  healed_at INTEGER,
  seed      INTEGER NOT NULL,
  geometry  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_stress_open ON stress_events(key) WHERE healed_at IS NULL;

CREATE TABLE IF NOT EXISTS rituals (
  ts   INTEGER NOT NULL,
  kind TEXT    NOT NULL CHECK (kind IN ('wipe','tidy'))
);
"""


def migrate(conn: sqlite3.Connection) -> None:
    """Bring a connection up to the current schema version."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version < 1:
        conn.executescript(DDL_V1)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    # Future migrations append `if version < 2: ...` blocks here.
