#!/usr/bin/env python3
"""Tests for `scripts/edit_master_location.py batch` and the one-row `add --category Village` path
(2026-12-22, India geography Phase E prerequisite, owner decision PE-2).

Synthetic only: a small fixture master (one state, two districts, three tehsils) and a throwaway
SQLite database holding india_villages, a members table with saved location chains and the
location_id_history crosswalk. Never touches the real master, the real database or static/data.

Standalone script (project convention, not pytest): python3 tests/test_village_batch.py
"""
import csv
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import edit_master_location as em  # noqa: E402
import location_history_core as lhc  # noqa: E402

TOOL = ROOT / "scripts" / "edit_master_location.py"
FAILS = []


def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def fixture_master() -> dict:
    return {"name": "Earth", "id": "O", "Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{
        "name": "India", "id": "O_AS_IND", "Zones": [{"name": "Eastern Subcontinent", "id": "IND/ES", "States": [{
            "name": "Test State", "id": "ZZ.TS", "Districts": [
                {"name": "Puri", "id": "ZZ.TS.D", "tehsils": [
                    {"name": "Puri", "id": "ZZ.TS.D.1", "villages": [
                        {"id": "ZZ.TS.D.1.1", "name": "Alpha"},
                        {"id": "ZZ.TS.D.1.2", "name": "Beta Pur"},
                        {"id": "ZZ.TS.D.1.3", "name": "Gamma"}]},
                    {"name": "Nimapada", "id": "ZZ.TS.D.12", "villages": []}]},
                {"name": "Khordha", "id": "ZZ.TS.E", "tehsils": [
                    {"name": "Jatani", "id": "ZZ.TS.E.5", "villages": [{"id": "ZZ.TS.E.5.1", "name": "Delta"}]}]},
            ]}]}]}]}]}


CHAIN_BETA = {"state": {"id": "ZZ.TS", "name": "Test State"}, "district": {"id": "ZZ.TS.D", "name": "Puri"},
              "tehsil": {"id": "ZZ.TS.D.1", "name": "Puri"}, "village": {"id": "ZZ.TS.D.1.2", "name": "Beta Pur"}}
CHAIN_GAMMA = {**CHAIN_BETA, "village": {"id": "ZZ.TS.D.1.3", "name": "Gamma"}}


def make_db(path: Path, retired=("ZZ.TS.D.12.9",)) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT NOT NULL, name TEXT NOT NULL);
        CREATE TABLE users (id INTEGER PRIMARY KEY, present_location_json TEXT, birth_location_json TEXT);
        CREATE TABLE account_ids (user_id INTEGER, present_location_json TEXT);
    """)
    for tid, t in (("ZZ.TS.D.1", [("ZZ.TS.D.1.1", "Alpha"), ("ZZ.TS.D.1.2", "Beta Pur"), ("ZZ.TS.D.1.3", "Gamma")]),
                   ("ZZ.TS.E.5", [("ZZ.TS.E.5.1", "Delta")])):
        conn.executemany("INSERT INTO india_villages VALUES (?, ?, ?)", [(v, tid, n) for v, n in t])
    conn.execute("INSERT INTO users (present_location_json, birth_location_json) VALUES (?, ?)",
                 (json.dumps(CHAIN_BETA), json.dumps(CHAIN_GAMMA)))
    lhc.ensure_table(conn)
    for rid in retired:
        lhc.record_retirement(conn, retired_id=rid, surviving_id="ZZ.TS.D.12.1", category="Village",
                              historical_name="Old", reason="test", approval_status="approved", approved_by="test",
                              surviving_category="Village")
    conn.commit()
    conn.close()
    return path


def write_ops(path: Path, rows) -> Path:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["op", "category", "id", "name", "parent", "evidence"])
        w.writerows(rows)
    return path


def run(*args):
    res = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, cwd=ROOT)
    return res.returncode, res.stdout + res.stderr


def db_dump(db: Path):
    c = sqlite3.connect(db)
    try:
        return (sorted(c.execute("SELECT id, tehsil_id, name FROM india_villages")),
                sorted(c.execute("SELECT present_location_json, birth_location_json FROM users")),
                c.execute("SELECT COUNT(*) FROM location_id_history").fetchone()[0])
    finally:
        c.close()


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


GOOD = [
    ("add", "Village", "ZZ.TS.D.12.1", "Nimapada", "ZZ.TS.D.12", "LGD 3058"),
    ("add", "Village", "ZZ.TS.D.12.2", "Kantapada", "ZZ.TS.D.12", "LGD 3058"),
    ("reparent", "Village", "ZZ.TS.D.1.2", "", "ZZ.TS.D.12", "LGD village in Nimapada"),
    # the name "Beta Pur" left Puri in the row above, so a new "Beta Pur" may be added there now
    ("add", "Village", "ZZ.TS.D.1.4", "Beta Pur", "ZZ.TS.D.1", "LGD second Beta Pur"),
]

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)

    # ---------------------------------------------------------------- 1. dry run
    print("\n1. dry run of a good batch")
    master = tmp / "master.json"
    master.write_text(json.dumps(fixture_master(), ensure_ascii=False), encoding="utf-8")
    db = make_db(tmp / "q.db")
    ops = write_ops(tmp / "ops.csv", GOOD)
    m0, d0 = sha(master), db_dump(db)
    code, out = run("batch", "--ops", str(ops), "--master", str(master), "--db-path", str(db), "--log", str(tmp / "log.csv"))
    check("dry run exits 0", code == 0)
    check("dry run counts 3 adds and 1 move", "3 add, 1 move, 0 already done, 0 refused" in out)
    check("dry run reports 3 india_villages rows and the member chains it would change",
          "india_villages rows added (dry run, rolled back): 3" in out and "users.present_location_json=1" in out)
    check("dry run says no crosswalk rows", "Crosswalk rows: none" in out)
    check("dry run writes neither the master nor the database", sha(master) == m0 and db_dump(db) == d0)
    log = list(csv.DictReader(open(tmp / "log.csv", encoding="utf-8")))
    check("--log has one line per row, all todo", len(log) == 4 and {r["status"] for r in log} == {"todo"})

    # ---------------------------------------------------------------- 2. every refusal
    print("\n2. refused rows: nothing is written")
    BAD = GOOD + [
        ("add", "Tehsil", "ZZ.TS.D.13", "Kanas", "ZZ.TS.D", ""),                     # category
        ("merge", "Village", "ZZ.TS.D.1.1", "", "ZZ.TS.D.1", ""),                    # op
        ("add", "Village", "ZZ.TS.D.12.1", "Again", "ZZ.TS.D.12", ""),               # twice in batch
        ("add", "Village", "ZZ.TS.D.99.1", "Nowhere", "ZZ.TS.D.99", ""),             # unknown tehsil
        ("add", "Village", "ZZ.TS.D.12.9", "Retired", "ZZ.TS.D.12", ""),             # retired id
        ("add", "Village", "ZZ.TS.E.5.1", "Delta Two", "ZZ.TS.E.5", ""),             # id in use
        ("add", "Village", "ZZ.TS.D.1.05", "Bad Id", "ZZ.TS.D.1", ""),               # id format
        ("add", "Village", "ZZ.TS.E.5.2", "delta", "ZZ.TS.E.5", ""),                 # same name (case)
        ("add", "Village", "ZZ.TS.E.5.3", "", "ZZ.TS.E.5", ""),                      # no name
        ("reparent", "Village", "ZZ.TS.D.12.2", "", "ZZ.TS.E.5", ""),                # added above: same id twice
        ("reparent", "Village", "ZZ.TS.X.1", "", "ZZ.TS.E.5", ""),                   # not found
        ("reparent", "Village", "ZZ.TS.D.1.1", "", "ZZ.TS.D.12", ""),                # Alpha: fine on its own
        ("add", "Village", "ZZ.TS.D.12.3", "Alpha", "ZZ.TS.D.12", ""),               # ...then the name clashes
    ]
    bad_ops = write_ops(tmp / "bad.csv", BAD)
    code, out = run("batch", "--ops", str(bad_ops), "--master", str(master), "--db-path", str(db),
                    "--approved-by", "Test", "--evidence", "test", "--apply", "--log", str(tmp / "bad_log.csv"))
    check("a batch with refused rows exits 1", code == 1)
    check("12 rows are refused", "12 refused" in out)
    check("moving a village added in the same batch is refused (same id twice)", out.count("appears twice") == 2)
    for needle in ("Village rows only", "add and reparent only", "appears twice", "'ZZ.TS.D.99' not found",
                   "location_id_history", "id already exists", "does not match the established convention",
                   "already sits under ZZ.TS.E.5", "add needs a name",
                   "village not found", "already sits under ZZ.TS.D.12"):
        check(f"refusal reported: {needle!r}", needle in out)
    check("nothing written after refusals (master + database)", sha(master) == m0 and db_dump(db) == d0)
    check("no backup was made", not list(tmp.glob("*.before_edit_master_location_*")))

    # ---------------------------------------------------------------- 3. apply needs approval
    print("\n3. apply needs --approved-by and --evidence")
    code, out = run("batch", "--ops", str(ops), "--master", str(master), "--db-path", str(db), "--apply")
    check("apply without --approved-by/--evidence is refused",
          code == 1 and "--approved-by is required" in out and "--evidence is required" in out)
    check("... and writes nothing", sha(master) == m0 and db_dump(db) == d0)

    # ---------------------------------------------------------------- 4. apply
    print("\n4. apply")
    code, out = run("batch", "--ops", str(ops), "--master", str(master), "--db-path", str(db),
                    "--approved-by", "Test", "--evidence", "LGD 2026-12-08 test", "--apply")
    check("apply exits 0", code == 0)
    after = json.loads(master.read_text(encoding="utf-8"))
    tehsils, villages = em._india_village_index(after)
    check("adds sit under their tehsils", villages["ZZ.TS.D.12.1"][1]["id"] == "ZZ.TS.D.12"
          and villages["ZZ.TS.D.12.2"][1]["id"] == "ZZ.TS.D.12" and villages["ZZ.TS.D.1.4"][1]["id"] == "ZZ.TS.D.1")
    check("the moved village keeps its id and record", villages["ZZ.TS.D.1.2"][1]["id"] == "ZZ.TS.D.12"
          and villages["ZZ.TS.D.1.2"][0] == {"id": "ZZ.TS.D.1.2", "name": "Beta Pur"})
    check("untouched villages stay put", villages["ZZ.TS.D.1.1"][1]["id"] == "ZZ.TS.D.1" and len(villages) == 7)
    rows, users, xw = db_dump(db)
    rowmap = {r[0]: r[1] for r in rows}
    check("india_villages has the 3 new rows and the moved row's new tehsil",
          rowmap.get("ZZ.TS.D.12.1") == "ZZ.TS.D.12" and rowmap.get("ZZ.TS.D.12.2") == "ZZ.TS.D.12"
          and rowmap.get("ZZ.TS.D.1.4") == "ZZ.TS.D.1" and rowmap.get("ZZ.TS.D.1.2") == "ZZ.TS.D.12" and len(rows) == 7)
    pres, birth = json.loads(users[0][0]), json.loads(users[0][1])
    check("the member living in the moved village now shows the new tehsil, same village and district",
          pres["tehsil"] == {"id": "ZZ.TS.D.12", "name": "Nimapada"} and pres["village"]["id"] == "ZZ.TS.D.1.2"
          and pres["district"]["id"] == "ZZ.TS.D")
    check("a chain on a village that did not move is untouched", birth == CHAIN_GAMMA)
    check("no crosswalk row was added", xw == 1)
    check("exactly one master backup and one database backup",
          len(list(tmp.glob("master.before_edit_master_location_*.json"))) == 1
          and len(list(tmp.glob("q.before_edit_master_location_*.db"))) == 1)
    check("the master stays compact JSON", master.read_bytes() == json.dumps(after, ensure_ascii=False).encode("utf-8"))

    # ---------------------------------------------------------------- 5. re-run
    print("\n5. re-run of the same batch")
    m1, d1 = sha(master), db_dump(db)
    code, out = run("batch", "--ops", str(ops), "--master", str(master), "--db-path", str(db),
                    "--approved-by", "Test", "--evidence", "test", "--apply")
    check("re-run exits 0 and reports every row already done", code == 0 and "4 already done" in out
          and "Nothing to do" in out)
    check("re-run writes nothing", sha(master) == m1 and db_dump(db) == d1)

    # ---------------------------------------------------------------- 6. database error rolls back
    print("\n6. a database error leaves both files as they were")
    master2 = tmp / "m2.json"
    master2.write_text(json.dumps(fixture_master(), ensure_ascii=False), encoding="utf-8")
    db2 = make_db(tmp / "q2.db")
    c = sqlite3.connect(db2)
    c.execute("INSERT INTO india_villages VALUES ('ZZ.TS.D.12.2', 'ZZ.TS.E.5', 'Stray')")  # in the DB, not the master
    c.commit()
    c.close()
    m2, d2 = sha(master2), db_dump(db2)
    code, out = run("batch", "--ops", str(ops), "--master", str(master2), "--db-path", str(db2),
                    "--approved-by", "Test", "--evidence", "test", "--apply")
    check("a stray india_villages row stops the batch before anything is written",
          code == 1 and "already has ZZ.TS.D.12.2" in out and "rolled back" in out)
    check("... master and database unchanged (the move earlier in the batch rolled back too)",
          sha(master2) == m2 and db_dump(db2) == d2)

    # ---------------------------------------------------------------- 7. one-row add path
    print("\n7. add --category Village now writes india_villages too")
    master3 = tmp / "m3.json"
    master3.write_text(json.dumps(fixture_master(), ensure_ascii=False), encoding="utf-8")
    db3 = make_db(tmp / "q3.db")
    code, out = run("add", "--category", "Village", "--id", "ZZ.TS.D.12.1", "--name", "Kanas Village",
                    "--parent", "ZZ.TS.D.12", "--master", str(master3), "--db-path", str(db3), "--apply")
    c = sqlite3.connect(db3)
    got = c.execute("SELECT tehsil_id, name FROM india_villages WHERE id = 'ZZ.TS.D.12.1'").fetchone()
    c.close()
    check("single add applies and inserts the india_villages row", code == 0 and got == ("ZZ.TS.D.12", "Kanas Village"))
    code, out = run("add", "--category", "Village", "--id", "ZZ.TS.D.12.9", "--name", "Reused",
                    "--parent", "ZZ.TS.D.12", "--master", str(master3), "--db-path", str(db3))
    check("single add refuses a retired id", code == 1 and "location_id_history" in out)

    # ---------------------------------------------------------------- 8. pretty-printed master
    print("\n8. a master that is not compact JSON is never rewritten")
    master4 = tmp / "m4.json"
    master4.write_text(json.dumps(fixture_master(), indent=2), encoding="utf-8")
    db4 = make_db(tmp / "q4.db")
    m4, d4 = sha(master4), db_dump(db4)
    code, out = run("batch", "--ops", str(ops), "--master", str(master4), "--db-path", str(db4),
                    "--approved-by", "Test", "--evidence", "test", "--apply")
    check("apply on a pretty-printed master is refused", code == 1 and "splice_india.py" in out)
    check("... and writes nothing", sha(master4) == m4 and db_dump(db4) == d4)

    # ---------------------------------------------------------------- 9. bad file
    print("\n9. a batch file without the required columns")
    (tmp / "nohdr.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    code, out = run("batch", "--ops", str(tmp / "nohdr.csv"), "--master", str(master3), "--db-path", str(db3))
    check("missing columns are reported, exit 2", code == 2 and "missing column" in out)

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1)
print("All checks passed.")
