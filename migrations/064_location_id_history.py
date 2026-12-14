"""India revenue-geography plan, Phase A (2026-12-14): the Location ID crosswalk.

Creates location_id_history (schema from docs/location_id_crosswalk_schema.md, owned by
location_history_core.SCHEMA): one permanent row per retired Location ID saying which ID replaced
it. Rows can never be deleted (a trigger refuses). Creates the empty table only; no location is
retired by this migration and no existing row anywhere is changed. Safe to re-run.
"""
from __future__ import annotations

import location_history_core


def run(conn) -> None:
    location_history_core.ensure_table(conn)
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM location_id_history").fetchone()[0]
    print(f"    location_id_history ready ({n} rows).")
