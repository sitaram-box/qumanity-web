"""Delhi colony merge builder + runner + verifier on a small fixture (2026-12-15)."""
import csv
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "india-geo-audit" / "dupfix" / "build_colony_merge_ops.py"
VERIFY = ROOT / "india-geo-audit" / "dupfix" / "verify_colony_merges.py"
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
fails = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def T(i, n, vs):
    return {"id": i, "name": n, "villages": [{"id": a, "name": b} for a, b in vs]}


tmp = Path(tempfile.mkdtemp())
dl = {"id": "CS.DL", "name": "Delhi", "Districts": [{"id": "CS.DL.7", "name": "Chandni Chowk", "tehsils": [
    T("CS.DL.7.4", "Tri Nagar", [("CS.DL.7.4.C", "Ganesh Pura Tri Nagar"), ("CS.DL.7.14.12", "Ganesh Pura, Tri Nagar"),
                                 ("CS.DL.7.4.1", "Onkar Nagar"), ("CS.DL.7.14.3", "Onkar  Nagar."),
                                 ("CS.DL.7.4.2", "Ram Pura"), ("CS.DL.7.14.4", "Rampura"),
                                 ("CS.DL.7.4.5", "Twin"), ("CS.DL.7.4.6", "Twin")]),
    T("CS.DL.7.8", "Chandni Chowk", [("CS.DL.7.8.6", "Kinari Bazar"), ("CS.DL.7.D.5", "Kinari Bazar"), ("CS.DL.7.D.A", "Kinari Bazar"),
                                     ("CS.DL.7.8.9", "Chira Khana"), ("CS.DL.7.D.8", "Chira Khana"), ("CS.DL.7.D.C", "Chira Khana")])]}]}
M = tmp / "master.json"
M.write_text(json.dumps({"Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
    {"id": "IND/CS", "name": "Central", "States": [dl]}]}]}]}, ensure_ascii=False), encoding="utf-8")
D = tmp / "db.db"
c = sqlite3.connect(D)
c.executescript("""CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT);
CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);
CREATE TABLE location_translations (location_id TEXT NOT NULL, lang_code TEXT NOT NULL, translated_name TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'machine', created_at TEXT NOT NULL, PRIMARY KEY (location_id, lang_code));""")
for d in dl["Districts"]:
    for t in d["tehsils"]:
        for v in t["villages"]:
            c.execute("INSERT INTO india_villages VALUES (?,?,?)", (v["id"], t["id"], v["name"]))


def chain(t, v, vn):
    return json.dumps({"state": {"id": "CS.DL", "name": "Delhi"}, "district": {"id": "CS.DL.7", "name": "Chandni Chowk"},
                       "tehsil": {"id": t, "name": "x"}, "village": {"id": v, "name": vn}})


# Ganesh Pura: members only on the HIGHER id -> it survives
c.execute("INSERT INTO users VALUES (1, NULL, ?)", (chain("CS.DL.7.4", "CS.DL.7.14.12", "Ganesh Pura, Tri Nagar"),))
c.execute("INSERT INTO users VALUES (2, ?, NULL)", (chain("CS.DL.7.4", "CS.DL.7.14.12", "Ganesh Pura, Tri Nagar"),))
# Onkar Nagar: members on both -> lower id
c.execute("INSERT INTO users VALUES (3, NULL, ?)", (chain("CS.DL.7.4", "CS.DL.7.4.1", "Onkar Nagar"),))
c.execute("INSERT INTO users VALUES (4, NULL, ?)", (chain("CS.DL.7.4", "CS.DL.7.14.3", "Onkar Nagar"),))
# Kinari Bazar triple: members on the two HIGHER ids -> lowest of those two (7.D.5)
c.execute("INSERT INTO users VALUES (5, NULL, ?)", (chain("CS.DL.7.8", "CS.DL.7.D.5", "Kinari Bazar"),))
c.execute("INSERT INTO users VALUES (6, NULL, ?)", (chain("CS.DL.7.8", "CS.DL.7.D.A", "Kinari Bazar"),))
c.execute("INSERT INTO location_translations VALUES ('CS.DL.7.4.C','hi','a','machine','t'), ('CS.DL.7.14.12','hi','b','manual','t')")
c.commit()
c.close()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
m0, d0 = sha(M), sha(D)
OUT = tmp / "out"

print("colony merge builder")
b = subprocess.run([sys.executable, str(BUILD), str(M), str(D), str(OUT)], capture_output=True, text=True, cwd=ROOT)
print(b.stdout[-1500:], b.stderr[-1500:])
check("builder exits 0 and leaves master + DB untouched", b.returncode == 0 and sha(M) == m0 and sha(D) == d0)
ops = list(csv.DictReader(open(OUT / "colony_merge_ops.csv", encoding="utf-8")))
into = {r["id"]: r["into"] for r in ops}
check("Ganesh Pura: side with members (higher id CS.DL.7.14.12) survives", into.get("CS.DL.7.4.C") == "CS.DL.7.14.12")
check("Onkar Nagar: both with members -> lower id CS.DL.7.4.1", into.get("CS.DL.7.14.3") == "CS.DL.7.4.1")
check("Kinari Bazar triple: 2 of 3 with members -> CS.DL.7.D.5; two rows into it",
      into.get("CS.DL.7.8.6") == "CS.DL.7.D.5" and into.get("CS.DL.7.D.A") == "CS.DL.7.D.5")
check("Chira Khana triple, no members -> lowest CS.DL.7.8.9, two rows", into.get("CS.DL.7.D.8") == "CS.DL.7.8.9" and into.get("CS.DL.7.D.C") == "CS.DL.7.8.9")
check("spacing-only (Ram Pura / Rampura) and native twins not merged",
      not {"CS.DL.7.4.2", "CS.DL.7.14.4", "CS.DL.7.4.5", "CS.DL.7.4.6"} & set(into))
surv = (OUT / "survivors.txt").read_text(encoding="utf-8")
check("survivor log names members per side", "survivor CS.DL.7.14.12 'Ganesh Pura, Tri Nagar' kept (members: 2); CS.DL.7.4.C" in surv
      and "HELD spacing-only" in surv and "HELD native" in surv)
check("6 merge rows", len(ops) == 6)

print("rehearsal + verify")
r = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OUT / "colony_merge_ops.csv")],
                   capture_output=True, text=True, cwd=ROOT)
check("rehearsal: all ops done", r.returncode == 0 and "RESULT: ALL OPS DONE" in r.stdout)
if r.returncode:
    print(r.stdout[-3000:], r.stderr[-2000:])
check("rehearsal: real master and DB untouched", sha(M) == m0 and sha(D) == d0)
v = subprocess.run([sys.executable, str(VERIFY), "/tmp/qm_phaseC/master.json", "/tmp/qm_phaseC/copy.db",
                    str(OUT / "colony_merge_ops.csv"), str(OUT / "delhi_villages_before.txt")], capture_output=True, text=True, cwd=ROOT)
print(v.stdout[-2500:], v.stderr[-1500:])
check("verify passes on the rehearsed copies", v.returncode == 0 and "VERIFY: PASS" in v.stdout)
cc = sqlite3.connect("/tmp/qm_phaseC/copy.db")
u1 = json.loads(cc.execute("SELECT present_location_json FROM users WHERE id = 5").fetchone()[0])
u6 = json.loads(cc.execute("SELECT present_location_json FROM users WHERE id = 6").fetchone()[0])
check("triple: member of a retired side now points at the survivor", u6["village"]["id"] == "CS.DL.7.D.5" and u1["village"]["id"] == "CS.DL.7.D.5")
tr = cc.execute("SELECT location_id, translated_name, source FROM location_translations WHERE lang_code='hi'").fetchall()
check("translation clash: manual wins, kept on the survivor", tr == [("CS.DL.7.14.12", "b", "manual")])
check("crosswalk: CS.DL.7.4.C -> CS.DL.7.14.12", cc.execute(
    "SELECT surviving_id FROM location_id_history WHERE retired_id='CS.DL.7.4.C'").fetchone() == ("CS.DL.7.14.12",))
r2 = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OUT / "colony_merge_ops.csv")],
                    capture_output=True, text=True, cwd=ROOT)
check("deterministic: second rehearsal gives the same master hash",
      [l for l in r.stdout.splitlines() if l.startswith("master after")][0].split()[-1] ==
      [l for l in r2.stdout.splitlines() if l.startswith("master after")][0].split()[-1])

print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED'}")
sys.exit(1 if fails else 0)
