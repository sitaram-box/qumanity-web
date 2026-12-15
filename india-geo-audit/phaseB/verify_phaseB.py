"""Read-only checks after the Phase B apply (2026-12-15). Usage, from the repo folder:
  python3 india-geo-audit/phaseB/verify_phaseB.py <master.json> <database.db> [before.json]
Prints: the crosswalk rows, that every retired id is gone from the master and resolves to its
survivor, Tri Nagar's village count, and (when the search index exists) that the old id
CS.DL.7.14 lands on CS.DL.7.4 with resolved_from, as /api/search and /explore use it.
"""
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
master_path, db_path = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
os.environ.setdefault("QM_DB_PATH", str(db_path))
import location_history_core as lhc  # noqa: E402

pairs = list(csv.DictReader(open(ROOT / "india-geo-audit/phaseB/delhi_tehsil_merges_63.csv", encoding="utf-8")))
m = json.loads(master_path.read_text(encoding="utf-8"))
india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c["name"] == "India")
teh = {t["id"]: t for z in india["Zones"] for s in z["States"] for d in s.get("Districts") or [] for t in d.get("tehsils") or []}
conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
rows = {r["retired_id"]: r for r in conn.execute(
    "SELECT retired_id, surviving_id, historical_name, approval_status, reference_update_status, approved_by "
    "FROM location_id_history WHERE retired_id LIKE 'CS.DL.%' ORDER BY id")}
print(f"Crosswalk rows for Delhi: {len(rows)}")
bad = 0
for p in pairs:
    r = rows.get(p["retired_id"])
    ok = (r is not None and r["surviving_id"] == p["survivor_id"] and r["approval_status"] == "approved"
          and r["reference_update_status"] == "complete" and p["retired_id"] not in teh and p["survivor_id"] in teh
          and lhc.resolve(conn, p["retired_id"]) == p["survivor_id"])
    bad += not ok
    print(f"  {'OK ' if ok else 'BAD'} {p['retired_id']} -> {r['surviving_id'] if r else '(no row)'} "
          f"{p['retired_name']!r} [{r['approval_status'] if r else '-'}/{r['reference_update_status'] if r else '-'}] "
          f"gone from master: {p['retired_id'] not in teh}")
# Live-DB sweep, run AFTER the apply on the real database (not the snapshot): nothing re-pointable
# may still name a retired id, e.g. a sign-up that picked a retired tehsil after its pair ran.
retired = [p["retired_id"] for p in pairs if p["retired_id"] in rows]
left, kept = {}, {}
for (tb, col, how), v in lhc.count_references(conn, retired).items():
    if how in ("missing", "self"):
        continue
    for i, n in v.items():
        if n:
            (kept if how == "keep" else left).setdefault(f"{tb}.{col}", {})[i] = n
unlisted = {f"{tb}.{col}": v for (tb, col), v in lhc.sweep_unlisted(conn, retired).items()}
print(f"\nLive DB sweep over {len(retired)} retired ids:")
print(f"  catalogued references left on a retired id: {left or 0}")
print(f"  columns outside the catalogue holding a retired id: {unlisted or 'none'}")
print(f"  kept on purpose (history/permanent addresses, resolved through the crosswalk): {kept or 'none'}")
if left or unlisted:
    bad += 1
    print("  NOT CLEAN: run india-geo-audit/phaseB/repoint_leftovers.py (dry run, then --apply) and verify again")
t = teh.get("CS.DL.7.4")
print(f"CS.DL.7.4 Tri Nagar villages: {len(t.get('villages') or []) if t else 'NOT FOUND'}; CS.DL.7.14 in master: {'CS.DL.7.14' in teh}")
try:
    import search_core
    c2 = sqlite3.connect(str(db_path)); c2.row_factory = sqlite3.Row
    if search_core.attach(c2):
        p = search_core.place_by_id(c2, "CS.DL.7.14")
        print(f"Search/Explore lookup of CS.DL.7.14: id={p and p.get('id')} resolved_from={p and p.get('resolved_from')} name={p and p.get('name')}")
    else:
        print("Search index not built for this database yet (start the app once after the derived files are regenerated)")
except Exception as e:  # report, never fail the read-only check on this
    print(f"Search lookup skipped: {e}")
if len(sys.argv) > 3:  # --before snapshot from snapshot_phaseB_refs.py
    snap = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
    moved = wrong = 0
    shown = 0
    for rid, v in snap.items():
        for uid, kind in v["users"]:
            col = "present_location_json" if kind == "present" else "birth_location_json"
            raw = conn.execute(f"SELECT {col} FROM users WHERE id = ?", (uid,)).fetchone()
            now = (json.loads(raw[0]).get("tehsil") or {}).get("id") if raw and raw[0] else None
            if now == v["survivor"]:
                moved += 1
                if shown < 10:
                    print(f"  member {uid} {kind}: {rid} -> {now}")
                    shown += 1
            else:
                wrong += 1
                print(f"  NOT MOVED member {uid} {kind}: was {rid}, now {now}")
    print(f"Member locations re-pointed: {moved} of {moved + wrong} recorded before the apply")
    bad += wrong
print(f"\n{len(pairs) - bad} of {len(pairs)} pairs verified" + ("" if not bad else f"; {bad} NOT OK"))
sys.exit(1 if bad else 0)
