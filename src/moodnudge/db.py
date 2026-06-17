"""SQLite storage layer for the mood-nudge bot.

Two tables are managed here:

* ``entries`` — one raw mood record per check-in (score + timestamps + source,
  plus an optional free-text ``reason``).
* ``entry_analysis`` — LLM-extracted themes/tags/note for an entry, keyed by
  ``entry_id``. Kept separate so reasons can be re-parsed/backfilled without
  touching the raw entries.

Only the stdlib ``sqlite3`` and ``json`` modules are used.
"""

from __future__ import annotations

import json
import os
import sqlite3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    utc_ts   TEXT    NOT NULL,
    local_ts TEXT    NOT NULL,
    score    INTEGER NOT NULL,
    source   TEXT    NOT NULL,
    reason   TEXT
);

CREATE TABLE IF NOT EXISTS entry_analysis (
    entry_id INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
    themes   TEXT,
    tags     TEXT,
    note     TEXT
);

CREATE INDEX IF NOT EXISTS idx_entries_local_ts ON entries(local_ts);
"""


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection to the SQLite database at ``db_path``.

    Creates the parent directory if it is missing, sets ``row_factory`` to
    ``sqlite3.Row`` for dict-like access, and enables foreign-key enforcement.
    """
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create both tables and the ``local_ts`` index if they do not exist."""
    conn.executescript(_SCHEMA)
    conn.commit()


def insert_entry(
    conn: sqlite3.Connection,
    utc_ts: str,
    local_ts: str,
    score: int,
    source: str,
    reason: str | None = None,
) -> int:
    """Insert one entry and return its new row id."""
    cur = conn.execute(
        "INSERT INTO entries (utc_ts, local_ts, score, source, reason) "
        "VALUES (?, ?, ?, ?, ?)",
        (utc_ts, local_ts, score, source, reason),
    )
    conn.commit()
    return cur.lastrowid


def set_reason(conn: sqlite3.Connection, entry_id: int, reason: str) -> None:
    """Update the ``reason`` of an existing entry."""
    conn.execute(
        "UPDATE entries SET reason = ? WHERE id = ?",
        (reason, entry_id),
    )
    conn.commit()


def upsert_analysis(
    conn: sqlite3.Connection,
    entry_id: int,
    themes: list,
    tags: list,
    note: str,
) -> None:
    """Insert or replace the analysis row for ``entry_id``.

    ``themes`` and ``tags`` are Python lists serialized to JSON strings.
    """
    conn.execute(
        "INSERT OR REPLACE INTO entry_analysis (entry_id, themes, tags, note) "
        "VALUES (?, ?, ?, ?)",
        (entry_id, json.dumps(themes), json.dumps(tags), note),
    )
    conn.commit()


def entries_in_range(
    conn: sqlite3.Connection,
    start_local_iso: str,
    end_local_iso: str,
) -> list[dict]:
    """Return entries with ``local_ts`` in ``[start, end)``, ordered ascending.

    Each entry is a plain dict with keys: id, utc_ts, local_ts, score,
    source, reason.
    """
    rows = conn.execute(
        "SELECT id, utc_ts, local_ts, score, source, reason "
        "FROM entries "
        "WHERE local_ts >= ? AND local_ts < ? "
        "ORDER BY local_ts ASC",
        (start_local_iso, end_local_iso),
    ).fetchall()
    return [dict(row) for row in rows]


def get_entry(conn: sqlite3.Connection, entry_id: int) -> dict | None:
    """Return one entry as a dict, or ``None`` if no entry has that id."""
    row = conn.execute(
        "SELECT id, utc_ts, local_ts, score, source, reason "
        "FROM entries WHERE id = ?",
        (entry_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def get_analysis_in_range(
    conn: sqlite3.Connection,
    start_local_iso: str,
    end_local_iso: str,
) -> list[dict]:
    """Join entries with their analysis for the given ``local_ts`` range.

    Used by ``/summary``. Returns a list of dicts with keys: entry_id,
    local_ts, score, source, reason, themes (parsed list), tags (parsed
    list), note. Ordered by ``local_ts`` ascending.
    """
    rows = conn.execute(
        "SELECT e.id AS entry_id, e.local_ts, e.score, e.source, e.reason, "
        "       a.themes, a.tags, a.note "
        "FROM entries e "
        "JOIN entry_analysis a ON a.entry_id = e.id "
        "WHERE e.local_ts >= ? AND e.local_ts < ? "
        "ORDER BY e.local_ts ASC",
        (start_local_iso, end_local_iso),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["themes"] = json.loads(item["themes"]) if item["themes"] else []
        item["tags"] = json.loads(item["tags"]) if item["tags"] else []
        result.append(item)
    return result
