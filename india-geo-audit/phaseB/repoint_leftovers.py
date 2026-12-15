"""Re-point any reference still on a retired Delhi tehsil id after the Phase B apply (for example a
member who signed up with a retired tehsil while the 63 merges were running). Uses the same
catalogue and re-pointing as edit_master_location.py, for the pairs that already have an APPROVED
crosswalk row only. Dry run by default (done in a transaction, then rolled back, so the counts are
exact); --apply commits. Changes nothing in the master.

Usage, from the repo folder:
  python3 india-geo-audit/phaseB/repoint_leftovers.py <database.db>            # dry run
  python3 india-geo-audit/phaseB/repoint_leftovers.py <database.db> --apply
"""
import csv
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import location_history_core as lhc  # noqa: E402

db, apply = sys.argv[1], "--apply" in sys.argv[2:]
pairs = list(csv.DictReader(open(ROOT / "india-geo-audit/phaseB/delhi_tehsil_merges_63.csv", encoding="utf-8")))
conn = sqlite3.connect(db, isolation_level=None)
conn.execute("PRAGMA foreign_keys = ON")
moves, vmoves = {}, {}
for p in pairs:
    r = lhc.row_for(conn, p["retired_id"])
    if r and r["approval_status"] == "approved" and r["surviving_id"] == p["survivor_id"]:
        moves[p["retired_id"]] = (p["survivor_id"], p["survivor_name"])
        vmoves[p["retired_id"]] = p["survivor_id"]
print(f"{len(moves)} approved retired ids")
conn.execute("BEGIN IMMEDIATE")
try:
    done = lhc.repoint(conn, moves, {}, vmoves)
except Exception as exc:
    conn.execute("ROLLBACK")
    print(f"BLOCKER: {type(exc).__name__}: {exc} (nothing changed)")
    sys.exit(1)
print("Re-pointed" + ("" if apply else " (dry run, rolled back)") + ": " +
      (", ".join(f"{k}={v}" for k, v in done.items() if v) or "nothing left to re-point"))
conn.execute("COMMIT" if apply else "ROLLBACK")
conn.close()
