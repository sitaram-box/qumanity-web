"""Read-only: BEFORE the Phase B apply, record which members' saved locations name each of the 63
retired Delhi tehsils, so verify_phaseB.py --before can show them re-pointed afterwards.
Usage, from the repo folder:
  python3 india-geo-audit/phaseB/snapshot_phaseB_refs.py <database.db> /tmp/qm_phaseB_before.json
"""
import csv
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
pairs = list(csv.DictReader(open(ROOT / "india-geo-audit/phaseB/delhi_tehsil_merges_63.csv", encoding="utf-8")))
conn = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
snap = {}
for p in pairs:
    rid = p["retired_id"]
    rows = conn.execute(
        "SELECT id, 'present' FROM users WHERE json_extract(present_location_json, '$.tehsil.id') = ? "
        "UNION ALL SELECT id, 'birth' FROM users WHERE json_extract(birth_location_json, '$.tehsil.id') = ?",
        (rid, rid)).fetchall()
    snap[rid] = {"survivor": p["survivor_id"], "users": [[u, k] for u, k in rows]}
Path(sys.argv[2]).write_text(json.dumps(snap), encoding="utf-8")
total = sum(len(v["users"]) for v in snap.values())
print(f"Saved {sys.argv[2]}: {total} member location(s) on the 63 retired ids")
for rid, v in snap.items():
    if v["users"]:
        print(f"  {rid} -> {v['survivor']}: {len(v['users'])}")
