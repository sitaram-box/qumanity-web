"""Bring production's DATABASE up to the Mac India master before Phase B (2026-12-15).

Production's master and DB are both from the 11 Oct upload. The Mac master since got three fixes
that never reached production: the Haryana district fix (scripts/fix_haryana_districts.py, 25 Oct;
21 tehsils promoted/split into new districts NS.HR.B..N, district NS.HR.7 split in three, mapping
in scripts/haryana_id_remap.json), Ganesh Pura (CS.DL.7.4.C) and Navi Mumbai (12 tehsils, 70
villages). The Haryana fix's own follow-up scripts (migrate_haryana_location_ids.py,
regenerate_location_data.py) were never written, so nothing re-pointed the database.

What this does, in ONE transaction, using the same crosswalk/re-point code as the edit tool:
  1. crosswalk rows (approved) for the 22 retired Haryana ids: the 21 tehsils of the remap file and
     district NS.HR.7 -> NS.HR.L (Bhiwani; a district can only map to one district);
  2. re-points every catalogued reference (users' location JSON, location_elements, boards, ...,
     india_villages.tehsil_id) from each old id to its new id, with the new district in the chain;
  3. adds the India villages that are in the master but missing from india_villages (expected 71);
  4. checks: no catalogued reference to a retired id is left (history tables excepted), nothing
     outside the catalogue holds one, and india_villages now equals the master for ALL of India.
Never touches any master file. Refuses unless the ids that disappear between the old master
(production's) and the new one (Mac pre-Phase-B) are exactly the 22 mapped ids.

Dry run by default: runs everything on a copy of the DB in /tmp and prints the result.
--apply: backs up the DB (SQLite backup API), applies in one transaction, rebuilds the search index.

Usage, from the repo folder:
  "$PY" india-geo-audit/phaseB/reconcile_oct_fixes.py <old master> <new master> <db>
  "$PY" india-geo-audit/phaseB/reconcile_oct_fixes.py <old master> <new master> <db> --apply --approved-by "Name"
"""
import argparse
import json
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import location_history_core as lhc  # noqa: E402
from india_diff import india_places  # noqa: E402

EVIDENCE = ("scripts/fix_haryana_districts.py + scripts/haryana_id_remap.json (Haryana district fix, "
            "applied to the Mac master 2026-10-25, never reached production)")
DISTRICT_MOVES = {"NS.HR.7": "NS.HR.L"}  # Bhiwani-Mahendragarh -> Bhiwani (its tehsils go to L, M, N)


def master_villages(places):
    return {i: (p[2], p[1]) for i, p in places.items() if p[0] == "village"}


def plan(old, new, remap):
    tehsil_moves = {r["old_tehsil_id"]: r for r in remap}
    gone = set(old) - set(new)
    mapped = set(tehsil_moves) | set(DISTRICT_MOVES)
    problems = []
    if gone != mapped:
        problems.append(f"ids that disappear ({len(gone)}) are not exactly the mapped ids ({len(mapped)}): "
                        f"unmapped {sorted(gone - mapped)}, mapped but not disappearing {sorted(mapped - gone)}")
    rows = []
    for o, r in sorted(tehsil_moves.items()):
        n = r["new_tehsil_id"]
        if o not in old or old[o][0] != "tehsil" or old[o][1] != r["old_tehsil_name"] or old[o][2] != r["old_district_id"]:
            problems.append(f"{o}: old master does not have tehsil {r['old_tehsil_name']!r} under {r['old_district_id']}")
            continue
        if n not in new or new[n][0] != "tehsil" or new[n][2] != r["new_district_id"]:
            problems.append(f"{n}: new master does not have this tehsil under {r['new_district_id']}")
            continue
        rows.append(dict(retired_id=o, surviving_id=n, category="Tehsil", historical_name=old[o][1],
                         historical_parent_id=old[o][2], surviving_parent_id=new[n][2],
                         new_name=new[n][1], new_district_name=new[new[n][2]][1]))
    for o, n in DISTRICT_MOVES.items():
        if o not in old or old[o][0] != "district" or n not in new or new[n][0] != "district":
            problems.append(f"district {o} -> {n}: not a district in old/new master")
            continue
        rows.append(dict(retired_id=o, surviving_id=n, category="District", historical_name=old[o][1],
                         historical_parent_id=old[o][2], surviving_parent_id=new[n][2], new_name=new[n][1]))
    return rows, problems


def reconcile(conn, rows, new, approved_by):
    """Everything inside the caller's transaction. Returns (report lines, ok)."""
    out, ok = [], True
    ids = [r["retired_id"] for r in rows]
    before = {k: v for k, v in lhc.count_references(conn, ids).items() if k[2] not in ("missing",)}
    for (t, c, how), v in sorted(before.items()):
        if any(v.values()):
            out.append(f"  before: {t}.{c} ({how}): " + ", ".join(f"{i}={n}" for i, n in sorted(v.items()) if n))
    for r in rows:
        if lhc.is_retired(conn, r["retired_id"]):
            out.append(f"  crosswalk {r['retired_id']} already present, kept")
            continue
        lhc.record_retirement(conn, retired_id=r["retired_id"], surviving_id=r["surviving_id"], category=r["category"],
                              historical_name=r["historical_name"], historical_parent_id=r["historical_parent_id"],
                              surviving_parent_id=r["surviving_parent_id"], evidence_ref=EVIDENCE,
                              reason="Haryana district fix: tehsil promoted to/split into its real district",
                              approval_status="approved", approved_by=approved_by)
        out.append(f"  crosswalk {r['category']:8} {r['retired_id']} {r['historical_name']!r} -> {r['surviving_id']} {r['new_name']!r}")
    moves = {r["retired_id"]: (r["surviving_id"], r["new_name"]) for r in rows}
    parents = {r["surviving_id"]: (r["surviving_parent_id"], r["new_district_name"]) for r in rows if r["category"] == "Tehsil"}
    vmoves = {r["retired_id"]: r["surviving_id"] for r in rows if r["category"] == "Tehsil"}
    done = lhc.repoint(conn, moves, parents, vmoves)
    for k, n in sorted(done.items()):
        if n:
            out.append(f"  re-pointed {k}: {n}")
    want = master_villages(new)
    have = {i: (t, n) for i, t, n in conn.execute("SELECT id, tehsil_id, name FROM india_villages")}
    add = sorted(set(want) - set(have))
    conn.executemany("INSERT INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                     [(i, want[i][0], want[i][1]) for i in add])
    out.append(f"  added {len(add)} village(s) to india_villages: " + ", ".join(add[:5]) + (" ..." if len(add) > 5 else ""))
    for r in rows:
        lhc.mark_effective(conn, r["retired_id"])
    # checks
    left = {}
    for (t, c, how), v in lhc.count_references(conn, ids).items():
        if how in ("keep", "missing"):
            continue
        for i, n in v.items():
            if n:
                left[f"{t}.{c}:{i}"] = n
    unlisted = lhc.sweep_unlisted(conn, ids)
    have = {i: (t, n) for i, t, n in conn.execute("SELECT id, tehsil_id, name FROM india_villages")}
    only_m, only_db = set(want) - set(have), set(have) - set(want)
    differ = sorted(i for i in set(want) & set(have) if want[i] != have[i])
    n_xw = conn.execute(f"SELECT COUNT(*) FROM location_id_history WHERE approval_status = 'approved' AND retired_id IN "
                        f"({','.join('?' * len(ids))})", ids).fetchone()[0]
    users = done.get("users.birth_location_json", 0) + done.get("users.present_location_json", 0)
    out.append(f"  SUMMARY: crosswalk rows {n_xw} (of {len(ids)}); users location fields re-pointed {users}; "
               f"location_elements {done.get('location_elements.location_id', 0)}; village parents "
               f"{done.get('india_villages.tehsil_id', 0)}; villages inserted {len(add)}")
    out.append(f"  references to retired ids left: {left or 0}")
    out.append(f"  outside the catalogue: {unlisted or 'none'}")
    out.append(f"  india_villages vs master (all India): master {len(want)}, DB {len(have)}; only in master "
               f"{len(only_m)}, only in DB {len(only_db)}, different parent/name {len(differ)}")
    for i in differ[:10]:
        out.append(f"    differs: {i} master={want[i]} db={have[i]}")
    for i in sorted(only_db)[:10]:
        out.append(f"    only in DB: {i} {have[i]}")
    ok = not left and not unlisted and not only_m and not only_db and not differ
    return out, ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("old_master")
    ap.add_argument("new_master")
    ap.add_argument("db")
    ap.add_argument("--remap", default=str(ROOT / "scripts" / "haryana_id_remap.json"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approved-by")
    a = ap.parse_args()
    if a.apply and not a.approved_by:
        sys.exit("--apply needs --approved-by")
    old, _, _ = india_places(a.old_master)
    new, new_sha, _ = india_places(a.new_master)
    rows, problems = plan(old, new, json.loads(Path(a.remap).read_text()))
    print(f"new master sha256 {new_sha}")
    print(f"{len(rows)} retired id(s) mapped")
    if problems:
        print("BLOCKERS:\n  " + "\n  ".join(problems))
        return 2
    db = Path(a.db).expanduser()
    if a.apply:
        dest = db.with_name(f"{db.stem}.before_reconcile_oct_fixes_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{db.suffix}")
        target = db
    else:
        dest = Path(tempfile.mkdtemp(prefix="qm_reconcile_")) / db.name
        target = dest
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(str(dest))
    src.backup(dst)
    dst.close()
    src.close()
    print(("backup: " if a.apply else "dry run on a copy: ") + str(dest))
    conn = sqlite3.connect(str(target), isolation_level=None)
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("BEGIN IMMEDIATE")
    t0 = time.monotonic()
    try:
        lines, ok = reconcile(conn, rows, new, a.approved_by or "dry run")
    except Exception as e:  # noqa: BLE001
        conn.execute("ROLLBACK")
        print(f"STOPPED, nothing changed: {e!r}")
        return 1
    print("\n".join(lines))
    print(f"  transaction time: {time.monotonic() - t0:.1f} s")
    if not ok:
        conn.execute("ROLLBACK")
        print("CHECKS FAILED: rolled back, nothing changed")
        return 1
    conn.execute("COMMIT")
    conn.close()
    if not a.apply:
        print("Dry run OK (the copy was changed, the real database was not).")
        return 0
    sys.path.insert(0, str(ROOT / "scripts"))
    from edit_master_location import _rebuild_search_index  # noqa: E402
    print(_rebuild_search_index(db))
    print("Applied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
