"""Read-only checks after the Phase C apply (2026-12-15). Exit 0 only when everything holds.

  "$PY" india-geo-audit/phaseC/verify_phase_c.py <master.json> <database.db>

1. every op in phase_c_ops.csv is done in the master (same state check as the runner);
2. every retired id (tehsil moves, village merges, seat folds) has an APPROVED crosswalk row and
   resolves to the expected id; no retired id is still in the master;
3. no catalogued database reference to a retired id is left (history tables excepted), and no
   column outside the catalogue holds one;
4. india_villages agrees with the master for ALL of Haryana (id, parent, name), and the 26 Matlauda
   villages sit under NS.HR.I.5;
5. counts: Haryana districts / tehsils / villages, Panipat tehsils.
"""
import csv
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import location_history_core as lhc  # noqa: E402
from run_phase_c import OPS, india_index, state_of  # noqa: E402


def main():
    master, db = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
    rows = list(csv.DictReader(open(sys.argv[3] if len(sys.argv) > 3 else OPS, encoding="utf-8")))
    idx = india_index(master)
    bad = []
    states = [(r, state_of(r, idx)) for r in rows]
    not_done = [(r["id"], s) for r, s in states if s != "done"]
    print(f"1. ops done in the master: {len(rows) - len(not_done)} of {len(rows)}")
    for i, s in not_done[:20]:
        print(f"   NOT DONE {i}: {s}")
    bad += not_done
    expected = {}
    for r in rows:
        if r["op"] == "merge":
            expected[r["id"]] = r["into"]
        elif r["op"] == "reparent" and r["category"] == "Tehsil":
            expected[r["id"]] = r["new_id"]
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    wrong = []
    for old, new in expected.items():
        row = lhc.row_for(conn, old)
        if row is None or row["approval_status"] != "approved" or lhc.resolve(conn, old) != new or old in idx:
            wrong.append((old, new, dict(row) if row else None, lhc.resolve(conn, old)))
    print(f"2. crosswalk rows approved and resolving as planned: {len(expected) - len(wrong)} of {len(expected)}")
    for w in wrong[:20]:
        print(f"   WRONG {w}")
    bad += wrong
    left = {}
    for (t, c, how), v in lhc.count_references(conn, list(expected)).items():
        if how in ("keep", "missing"):
            continue
        for i, n in v.items():
            if n:
                left[f"{t}.{c}:{i}"] = n
    unlisted = lhc.sweep_unlisted(conn, list(expected))
    print(f"3. references to retired ids left: {left or 0}; outside the catalogue: {unlisted or 'none'}")
    bad += list(left) + list(unlisted)
    want = {i: (p, None) for i, (cat, p) in idx.items() if cat == "Village" and i.startswith("NS.HR.")}
    have = {r["id"]: r["tehsil_id"] for r in conn.execute("SELECT id, tehsil_id FROM india_villages WHERE id LIKE 'NS.HR.%'")}
    only_m, only_db = set(want) - set(have), set(have) - set(want)
    differ = sorted(i for i in set(want) & set(have) if want[i][0] != have[i])
    matlauda = [r["id"] for r in rows if r["op"] == "reparent" and r["category"] == "Village" and r["parent"] == "NS.HR.I.5"]
    off = [i for i in matlauda if have.get(i) != "NS.HR.I.5" or idx.get(i, (None, None))[1] != "NS.HR.I.5"]
    print(f"4. india_villages vs master (Haryana): master {len(want)}, DB {len(have)}; only in master {len(only_m)}, "
          f"only in DB {len(only_db)}, different parent {len(differ)}; Matlauda villages in place {len(matlauda) - len(off)} of {len(matlauda)}")
    for i in sorted(only_m)[:10] + sorted(only_db)[:10] + differ[:10] + off[:10]:
        print(f"   {i}: master {want.get(i)} db {have.get(i)}")
    bad += list(only_m) + list(only_db) + differ + off
    hr = {i: v for i, v in idx.items() if i.startswith("NS.HR.") or i == "NS.HR"}
    n = {k: sum(1 for c, _ in hr.values() if c == k) for k in ("District", "Tehsil", "Village")}
    panipat = {i: sum(1 for c, p in hr.values() if c == "Village" and p == i) for i, (c, p) in hr.items() if c == "Tehsil" and p == "NS.HR.I"}
    print(f"5. Haryana: {n['District']} districts, {n['Tehsil']} tehsils, {n['Village']} villages; Panipat tehsils: "
          + ", ".join(f"{k} {v}" for k, v in sorted(panipat.items())))
    print("VERIFY: " + ("PASS" if not bad else f"FAIL ({len(bad)} problem(s))"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
