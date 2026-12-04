"""Citizen Reports location fix (2026-12-03). reports_core.create() used to write the literal
string 'village' into reports.location_id instead of the village's ID. The code is fixed; this
repairs the rows already saved that way. For each one, the village it was filed in is, in order:
  1. the first 'village' entry of escalation_path (where it started before being escalated), or
  2. current_holder_id, when it is still held at village level (never escalated).
A row matching neither is left as it is and counted in the output, never guessed from the
member's present village (which may have changed since they filed it).
"""
from __future__ import annotations

import json


def run(conn) -> None:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'reports'").fetchone():
        print("    no reports table -- nothing to repair.")
        return
    fixed = left = 0
    for r in conn.execute(
        "SELECT id, escalation_path, current_holder_level, current_holder_id FROM reports WHERE location_id = 'village'"
    ).fetchall():
        village_id = None
        try:
            path = json.loads(r["escalation_path"] or "[]")
        except ValueError:
            path = []
        for step in path:
            if step.get("level") == "village" and step.get("id"):
                village_id = step["id"]
                break
        if not village_id and r["current_holder_level"] == "village" and r["current_holder_id"]:
            village_id = r["current_holder_id"]
        if village_id:
            conn.execute("UPDATE reports SET location_id = ? WHERE id = ?", (village_id, r["id"]))
            fixed += 1
        else:
            left += 1
    conn.commit()
    print(f"    reports.location_id repaired for {fixed} report(s); {left} left unchanged (no village on record).")
