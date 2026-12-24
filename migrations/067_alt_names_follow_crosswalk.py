"""Old city names (Bombay, Madras, Calcutta, ...) on retired Location IDs (2026-12-22).

The Phase B-D geography applies re-pointed place_alt_names rows to the surviving places, but
static/data/place_alt_names_seed.json still named the retired IDs, so search_core.ensure_alt_names()
added the 20 seed rows again on those dead IDs at the next start. Production held 122 live seed
rows against 102 in the file: the 20 extra rows sit on retired IDs and find nothing. Several old
IDs also merged into one survivor (6 Bombay districts into Mumbai and Mumbai Suburban), so some
survivors hold the same name more than once.

This migration runs search_core.tidy_alt_names() once:
  - a row on a retired ID is marked removed (removed_at) when the surviving place already has the
    same name, otherwise it moves to the surviving ID (location_history_core.resolve);
  - a second live copy of the same name on the same place is marked removed (lowest id stays).
No row is deleted; a removed row keeps its old Location ID as history, and ensure_alt_names()
never re-adds a removed row. No Location ID or crosswalk row changes. The search index is
rebuilt by the next start because search_core.INDEX_VERSION moved to 3.

Safe to run twice: on a second run every live row is on a current ID with no copies, so nothing
changes. Runs on deploy through tools/run_migrations.py (calls run(conn)). Run by hand, it only
previews unless given --apply:
    QM_DB_PATH=/path/to/copy.db python3 migrations/067_alt_names_follow_crosswalk.py          # preview
    QM_DB_PATH=/path/to/copy.db python3 migrations/067_alt_names_follow_crosswalk.py --apply
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import search_core  # noqa: E402


def _print(report: dict, apply: bool) -> None:
    verb = {"moved": "moved", "same_name": "removed (survivor already has the name)",
            "duplicate": "removed (second copy on the same place)"}
    for what in ("moved", "same_name", "duplicate"):
        for alt_id, name, old, new in report[what]:
            arrow = f"{old} -> {new}" if old != new else old
            print(f"    {'' if apply else '[dry run] '}#{alt_id} {name}: {arrow} {verb[what]}")
    print(f"    place_alt_names: {len(report['moved'])} moved, {len(report['same_name'])} removed as "
          f"already on the survivor, {len(report['duplicate'])} removed as duplicates"
          f"{'' if apply else ' (dry run, nothing written)'}.")


def run(conn, apply: bool = True) -> dict:
    report = search_core.tidy_alt_names(conn, apply=apply)
    _print(report, apply)
    return report


if __name__ == "__main__":
    import db as dbmod
    c = dbmod.get_db()
    try:
        run(c, apply="--apply" in sys.argv)
    finally:
        c.close()
