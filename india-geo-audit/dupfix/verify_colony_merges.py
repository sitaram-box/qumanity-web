"""Read-only checks after the Delhi colony merges (2026-12-15). Exit 0 only when everything holds.

  "$PY" india-geo-audit/dupfix/verify_colony_merges.py <master.json> <database.db> <colony_merge_ops.csv> <delhi_villages_before.txt>

1. every op is done in the master (same state check as the runner);
2. every retired id has an APPROVED crosswalk row and resolves to its survivor; none is in the master;
3. no catalogued database reference to a retired id is left (history tables excepted), and no
   column outside the catalogue holds one;
4. gone == mapped: the Delhi village ids that left the master are EXACTLY the retired ids of the ops;
5. india_villages agrees with the master for all of Delhi (id and parent tehsil);
6. no Delhi tehsil still holds two villages with the same normalized name that a merge created.
"""
import csv
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# the repo is this file's grandparent, or (when the file was uploaded elsewhere) the current folder
ROOT = HERE.parents[1] if (HERE.parents[1] / "location_history_core.py").is_file() else Path.cwd()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "india-geo-audit" / "phaseC"))
sys.path.insert(0, str(HERE))
import location_history_core as lhc  # noqa: E402
from run_phase_c import india_index, state_of  # noqa: E402
from build_colony_merge_ops import delhi_tehsils, normalize  # noqa: E402


def main():
    master, db, ops_path, before_path = (Path(a).expanduser() for a in sys.argv[1:5])
    rows = list(csv.DictReader(open(ops_path, encoding="utf-8")))
    idx = india_index(master)
    bad = []
    not_done = [(r["id"], s) for r in rows for s in [state_of(r, idx)] if s != "done"]
    print(f"1. ops done in the master: {len(rows) - len(not_done)} of {len(rows)}")
    for i, s in not_done[:20]:
        print(f"   NOT DONE {i}: {s}")
    bad += not_done
    expected = {r["id"]: r["into"] for r in rows}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    wrong = []
    for old, new in expected.items():
        row = lhc.row_for(conn, old)
        if row is None or row["approval_status"] != "approved" or lhc.resolve(conn, old) != new or old in idx:
            wrong.append((old, new, dict(row) if row else None, lhc.resolve(conn, old)))
    print(f"2. crosswalk rows approved and resolving to the survivor: {len(expected) - len(wrong)} of {len(expected)}")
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
    before = {l.strip() for l in open(before_path, encoding="utf-8") if l.strip()}
    now = {i for i, (cat, _) in idx.items() if cat == "Village" and i.startswith("CS.DL.")}
    gone, new = before - now, now - before
    ok4 = gone == set(expected) and not new
    print(f"4. gone == mapped: {len(gone)} Delhi village ids left the master, {len(expected)} retired by the ops, "
          f"{len(new)} new ids -> {'EQUAL' if ok4 else 'DIFFERENT'}")
    if not ok4:
        print(f"   gone but not retired: {sorted(gone - set(expected))[:20]}; retired but still there: "
              f"{sorted(set(expected) - gone)[:20]}; new: {sorted(new)[:20]}")
        bad.append("gone != mapped")
    want = {i: p for i, (cat, p) in idx.items() if cat == "Village" and i.startswith("CS.DL.")}
    have = {r["id"]: r["tehsil_id"] for r in conn.execute("SELECT id, tehsil_id FROM india_villages WHERE id LIKE 'CS.DL.%'")}
    only_m, only_db = set(want) - set(have), set(have) - set(want)
    differ = sorted(i for i in set(want) & set(have) if want[i] != have[i])
    print(f"5. india_villages vs master (Delhi): master {len(want)}, DB {len(have)}; only in master {len(only_m)}, "
          f"only in DB {len(only_db)}, different parent {len(differ)}")
    for i in sorted(only_m)[:10] + sorted(only_db)[:10] + differ[:10]:
        print(f"   {i}: master {want.get(i)} db {have.get(i)}")
    bad += list(only_m) + list(only_db) + differ
    still = []
    for t in delhi_tehsils(master):
        seen = {}
        for v in t.get("villages") or []:
            k = normalize(v.get("name"))
            if k in seen and not (v["id"].startswith(t["id"] + ".") and seen[k].startswith(t["id"] + ".")):
                still.append(f"{t['id']}: {seen[k]} / {v['id']} '{k}'")
            seen.setdefault(k, v["id"])
    print(f"6. merge-created same-name groups left in Delhi: {len(still)}")
    for s in still[:20]:
        print(f"   {s}")
    bad += still
    print("VERIFY: " + ("PASS" if not bad else f"FAIL ({len(bad)} problem(s))"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
