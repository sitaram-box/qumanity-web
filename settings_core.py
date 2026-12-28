"""Tunable numbers the Founder can change from the Back Office without a code change (Status
design decision 15, owner 29 Dec 2026).

  - Defaults live in code, in the module that uses them (status_core.DEFAULTS). A key that was
    never changed reads its code default, so a new setting needs no migration.
  - A change is stored as JSON in qm_settings and every change is written to qm_settings_log
    (who, when, old value, new value). Only the Founder may write; the caller checks the role.
  - Values are checked against the default's type before they are saved, so a typo in the Back
    Office cannot turn a Qoin amount into text.
"""
from __future__ import annotations

import datetime as dt
import json

SCHEMA = """
CREATE TABLE IF NOT EXISTS qm_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_by INTEGER,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS qm_settings_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    old_json TEXT,
    new_json TEXT NOT NULL,
    changed_by INTEGER NOT NULL,
    changed_at TEXT NOT NULL,
    note TEXT
);
"""


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def get(conn, key: str, default):
    """The stored value for `key`, or `default` when it was never changed (or the table is new)."""
    try:
        row = conn.execute("SELECT value_json FROM qm_settings WHERE key = ?", (key,)).fetchone()
    except Exception:  # sqlite3.OperationalError: no such table on a database that never had one
        return default
    if not row:
        return default
    try:
        return json.loads(row[0])
    except ValueError:
        return default


def get_many(conn, defaults: dict) -> dict:
    return {k: get(conn, k, v) for k, v in defaults.items()}


def _same_shape(value, default) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str)
    if isinstance(default, list):
        return (isinstance(value, list) and len(value) == len(default)
                and all(_same_shape(v, d) for v, d in zip(value, default)))
    if isinstance(default, dict):
        return (isinstance(value, dict) and set(value) == set(default)
                and all(_same_shape(value[k], default[k]) for k in default))
    return False


def set_value(conn, key: str, value, default, changed_by: int, note: str | None = None) -> None:
    """Save a new value (Founder only; the caller checks). Refuses a value whose shape differs from
    the default's (an int stays an int, a list keeps its length, a dict keeps its keys)."""
    if not _same_shape(value, default):
        raise ValueError(f"The value for {key} must look like {json.dumps(default)}")
    ensure_tables(conn)
    old = conn.execute("SELECT value_json FROM qm_settings WHERE key = ?", (key,)).fetchone()
    new_json = json.dumps(value, sort_keys=True)
    now = _now()
    conn.execute(
        """INSERT INTO qm_settings (key, value_json, updated_by, updated_at) VALUES (?, ?, ?, ?)
           ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json,
                                          updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
        (key, new_json, changed_by, now),
    )
    conn.execute(
        "INSERT INTO qm_settings_log (key, old_json, new_json, changed_by, changed_at, note) VALUES (?, ?, ?, ?, ?, ?)",
        (key, old[0] if old else None, new_json, changed_by, now, note),
    )
    conn.commit()


def reset(conn, key: str, changed_by: int) -> None:
    """Back to the code default (the change is logged like any other)."""
    ensure_tables(conn)
    old = conn.execute("SELECT value_json FROM qm_settings WHERE key = ?", (key,)).fetchone()
    if not old:
        return
    conn.execute("DELETE FROM qm_settings WHERE key = ?", (key,))
    conn.execute(
        "INSERT INTO qm_settings_log (key, old_json, new_json, changed_by, changed_at, note) VALUES (?, ?, 'null', ?, ?, 'reset to default')",
        (key, old[0], changed_by, _now()),
    )
    conn.commit()


def history(conn, key_prefix: str = "", limit: int = 100) -> list[dict]:
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT * FROM qm_settings_log WHERE key LIKE ? ORDER BY id DESC LIMIT ?", (key_prefix + "%", limit)
    ).fetchall()
    return [dict(r) for r in rows]
