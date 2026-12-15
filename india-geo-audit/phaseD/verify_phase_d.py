"""Read-only checks after one Phase D state migration (2026-12-15). Exit 0 only when everything holds.

  "$PY" india-geo-audit/phaseD/verify_phase_d.py <master.json> <database.db> <ops.csv> <before.json>

<before.json> is the snapshot the state's builder wrote (e.g. rj_before.json): the state's ids before,
its village count, the other crosswalk rows (count + digest), the expected end counts and the
final id of every tehsil.

1. every op is done in the master (same state check as the runner);
2. every retired id (merges and moved tehsils' old ids) has an APPROVED crosswalk row and resolves
   to its final id; no retired id is still in the master;
3. no catalogued database reference to a retired id is left (history tables excepted), and no
   column outside the catalogue holds one;
4. gone == mapped: the state ids that left the master are EXACTLY the retired ids, and the new ids
   are EXACTLY the added districts + the moved tehsils' new ids (no village id changes);
5. india_villages agrees with the master for the whole state (id and parent tehsil);
6. the crosswalk rows of earlier phases are untouched (count + digest), and the state has the
   expected numbers of districts, tehsils and villages.
"""
import csv
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] if (HERE.parents[1] / "location_history_core.py").is_file() else Path.cwd()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "india-geo-audit" / "phaseC"))
import location_history_core as lhc  # noqa: E402
from run_phase_c import india_index, state_of  # noqa: E402


def other_digest(conn, state):
    rows = conn.execute("SELECT retired_id, surviving_id, approval_status FROM location_id_history "
                        "WHERE retired_id NOT LIKE ? ORDER BY retired_id", (state + ".%",)).fetchall()
    return len(rows), hashlib.sha256(json.dumps([list(r) for r in rows]).encode()).hexdigest()


def main(argv):
    if len(argv) < 4:
        print(__doc__)
        return 2
    master, db, ops_path, before_path = (Path(a).expanduser() for a in argv[:4])
    rows = list(csv.DictReader(open(ops_path, encoding="utf-8")))
    before = json.loads(before_path.read_text(encoding="utf-8"))
    st = before["state"]
    idx = india_index(master)
    renamed = {r["id"]: r["new_id"] for r in rows if r["op"] == "reparent" and r["category"] == "Tehsil"}
    bad = []
    not_done = [(r["id"], s) for r in rows for s in [state_of(r, idx, renamed)] if s != "done"]
    print(f"1. ops done in the master: {len(rows) - len(not_done)} of {len(rows)}")
    for i, s in not_done[:20]:
        print(f"   NOT DONE {i}: {s}")
    bad += not_done

    final = before["final"]
    expected = {}
    for r in rows:
        if r["op"] == "merge":
            expected[r["id"]] = final.get(r["id"]) or r["into"] if r["category"] == "Tehsil" else r["into"]
        elif r["op"] == "reparent" and r["category"] == "Tehsil":
            expected[r["id"]] = r["new_id"]
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    wrong = []
    for old, new in expected.items():
        row = lhc.row_for(conn, old)
        if row is None or row["approval_status"] != "approved" or lhc.resolve(conn, old) != new or old in idx:
            wrong.append((old, new, dict(row)["surviving_id"] if row else None, lhc.resolve(conn, old)))
    print(f"2. crosswalk rows approved and resolving to the final id: {len(expected) - len(wrong)} of {len(expected)}")
    for w in wrong[:20]:
        print(f"   WRONG retired {w[0]} expected {w[1]} row-> {w[2]} resolves-> {w[3]}")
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

    was = set(before["ids"])
    now = {i for i in idx if i == st or i.startswith(st + ".")}
    gone, new = was - now, now - was
    want_new = {r["id"] for r in rows if r["op"] == "add"} | set(renamed.values())
    ok4 = gone == set(expected) and new == want_new
    print(f"4. gone == mapped: {len(gone)} ids left the master, {len(expected)} retired by the ops; "
          f"{len(new)} new ids, {len(want_new)} expected -> {'EQUAL' if ok4 else 'DIFFERENT'}")
    if not ok4:
        print(f"   gone but not retired: {sorted(gone - set(expected))[:20]}; retired but still there: "
              f"{sorted(set(expected) - gone)[:20]}; unexpected new: {sorted(new - want_new)[:20]}; "
              f"missing new: {sorted(want_new - new)[:20]}")
        bad.append("gone != mapped")

    want = {i: p for i, (cat, p) in idx.items() if cat == "Village" and i.startswith(st + ".")}
    have = {r["id"]: r["tehsil_id"] for r in conn.execute("SELECT id, tehsil_id FROM india_villages WHERE id LIKE ?",
                                                          (st + ".%",))}
    only_m, only_db = set(want) - set(have), set(have) - set(want)
    differ = sorted(i for i in set(want) & set(have) if want[i] != have[i])
    print(f"5. india_villages vs master ({st}): master {len(want)}, DB {len(have)}; only in master {len(only_m)}, "
          f"only in DB {len(only_db)}, different parent {len(differ)}")
    for i in sorted(only_m)[:10] + sorted(only_db)[:10] + differ[:10]:
        print(f"   {i}: master {want.get(i)} db {have.get(i)}")
    bad += list(only_m) + list(only_db) + differ

    n_other, dig = other_digest(conn, st)
    n_d = sum(1 for i, (c, p) in idx.items() if c == "District" and p == st)
    n_t = sum(1 for i, (c, p) in idx.items() if c == "Tehsil" and i.startswith(st + "."))
    exp = before["expected"]
    probs6 = []
    if (n_other, dig) != (before["other_crosswalk_rows"], before["other_crosswalk_digest"]):
        probs6.append(f"other crosswalk rows changed: {n_other} {dig[:12]} (before {before['other_crosswalk_rows']} "
                      f"{before['other_crosswalk_digest'][:12]})")
    if n_d != exp["districts"] or n_t != exp["tehsils"] or len(want) != before["villages"]:
        probs6.append(f"counts: districts {n_d}/{exp['districts']}, tehsils {n_t}/{exp['tehsils']}, "
                      f"villages {len(want)}/{before['villages']}")
    n_x = conn.execute("SELECT COUNT(*) FROM location_id_history WHERE retired_id LIKE ?", (st + ".%",)).fetchone()[0]
    if n_x != exp["crosswalk_rows"]:
        probs6.append(f"{st} crosswalk rows {n_x}, expected {exp['crosswalk_rows']}")
    print(f"6. other phases' crosswalk rows: {n_other} (digest {dig[:12]}, before {before['other_crosswalk_digest'][:12]}); "
          f"{st}: {n_d} districts, {n_t} tehsils, {len(want)} villages, {n_x} crosswalk rows -> "
          f"{'OK' if not probs6 else 'PROBLEM'}")
    for p in probs6:
        print(f"   {p}")
    bad += probs6
    print("VERIFY: " + ("PASS" if not bad else f"FAIL ({len(bad)} problem(s))"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
