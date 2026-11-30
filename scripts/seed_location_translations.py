#!/usr/bin/env python3
"""Load static/data/location_translations_seed.json into the location_translations table as
source='manual' rows -- idempotent (INSERT OR REPLACE), safe to re-run any time the seed file
gains more entries. Called once by migrations/054_location_translations.py on every boot (a
no-op after the first run, same as every other migration here), and directly re-runnable:

    python3 scripts/seed_location_translations.py

See location_i18n_core.py's module docstring for why the seed is scoped to just India's states
and the 10 country names for now.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SEED_FILE = REPO_ROOT / "static" / "data" / "location_translations_seed.json"


def resolve_db_path() -> Path:
    """Same resolution order as scripts/import_india_villages.py's own resolve_db_path(), so
    this always writes to the exact DB the running app reads."""
    env = os.environ.get("QM_DB_PATH")
    if env:
        return Path(env).expanduser()
    if Path("/data").is_dir():
        return Path("/data/qumanity_prototype.db")
    return REPO_ROOT / "qumanity_prototype.db"


def seed(conn: sqlite3.Connection) -> int:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS location_translations (
            location_id TEXT NOT NULL,
            lang_code TEXT NOT NULL,
            translated_name TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'machine',
            created_at TEXT NOT NULL,
            PRIMARY KEY (location_id, lang_code)
        )
        """
    )
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    rows = []
    for location_id, by_lang in data.items():
        if location_id.startswith("_"):   # the "_comment" key
            continue
        for lang_code, translated_name in by_lang.items():
            rows.append((location_id, lang_code, translated_name, "manual", now))
    conn.executemany(
        "INSERT OR REPLACE INTO location_translations (location_id, lang_code, translated_name, source, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


def main():
    db_path = resolve_db_path()
    conn = sqlite3.connect(db_path)
    try:
        count = seed(conn)
    finally:
        conn.close()
    print(f"    location_translations seeded: {count} row(s) from {SEED_FILE.name}.")


if __name__ == "__main__":
    main()
