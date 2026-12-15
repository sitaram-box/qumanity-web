"""reconcile_oct_fixes.py: production DB brought up to the Mac India master (2026-12-15)."""
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import location_history_core as lhc  # noqa: E402

SCRIPT = ROOT / "india-geo-audit" / "phaseB" / "reconcile_oct_fixes.py"
fails = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def master(districts, delhi_villages):
    hr = {"id": "NS.HR", "name": "Haryana", "Districts": districts}
    dl = {"id": "CS.DL", "name": "Delhi", "Districts": [{"id": "CS.DL.7", "name": "Chandni Chowk", "tehsils": [
        {"id": "CS.DL.7.4", "name": "Tri Nagar", "villages": delhi_villages}]}]}
    return {"Continents": [{"name": "Asia", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
        {"id": "IND/NS", "name": "North", "States": [hr]}, {"id": "IND/CS", "name": "Central", "States": [dl]}]}]}]}


def T(i, n, vs):
    return {"id": i, "name": n, "villages": [{"id": v, "name": v[-3:]} for v in vs]}


old = master([
    {"id": "NS.HR.8", "name": "Rohtak", "tehsils": [T("NS.HR.8.1", "Rohtak", ["NS.HR.8.1.1"]), T("NS.HR.8.7", "Jhajjar", ["NS.HR.8.7.1", "NS.HR.8.7.2"])]},
    {"id": "NS.HR.7", "name": "Bhiwani-Mahendragarh", "tehsils": [T("NS.HR.7.4", "Bhiwani", ["NS.HR.7.4.1"]), T("NS.HR.7.8", "Narnaul", ["NS.HR.7.8.1"])]},
], [{"id": "CS.DL.7.4.1", "name": "Raja Enclave"}])
new = master([
    {"id": "NS.HR.8", "name": "Rohtak", "tehsils": [T("NS.HR.8.1", "Rohtak", ["NS.HR.8.1.1"])]},
    {"id": "NS.HR.C", "name": "Jhajjar", "tehsils": [T("NS.HR.C.1", "Jhajjar", ["NS.HR.8.7.1", "NS.HR.8.7.2"])]},
    {"id": "NS.HR.L", "name": "Bhiwani", "tehsils": [T("NS.HR.L.1", "Bhiwani", ["NS.HR.7.4.1"])]},
    {"id": "NS.HR.M", "name": "Mahendragarh", "tehsils": [T("NS.HR.M.2", "Narnaul", ["NS.HR.7.8.1"])]},
], [{"id": "CS.DL.7.4.1", "name": "Raja Enclave"}, {"id": "CS.DL.7.4.C", "name": "Ganesh Pura"}])
remap = [
    {"old_district_id": "NS.HR.8", "old_tehsil_id": "NS.HR.8.7", "old_tehsil_name": "Jhajjar", "new_district_id": "NS.HR.C", "new_tehsil_id": "NS.HR.C.1"},
    {"old_district_id": "NS.HR.7", "old_tehsil_id": "NS.HR.7.4", "old_tehsil_name": "Bhiwani", "new_district_id": "NS.HR.L", "new_tehsil_id": "NS.HR.L.1"},
    {"old_district_id": "NS.HR.7", "old_tehsil_id": "NS.HR.7.8", "old_tehsil_name": "Narnaul", "new_district_id": "NS.HR.M", "new_tehsil_id": "NS.HR.M.2"},
]

tmp = Path(tempfile.mkdtemp())
(tmp / "old.json").write_text(json.dumps(old))
(tmp / "new.json").write_text(json.dumps(new))
(tmp / "remap.json").write_text(json.dumps(remap))
db = tmp / "qm.db"
c = sqlite3.connect(db)
c.executescript("""
CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT);
CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);
CREATE TABLE location_elements (id INTEGER PRIMARY KEY, location_id TEXT);
CREATE TABLE staff_actions (id INTEGER PRIMARY KEY, location_id TEXT);
""")
c.executemany("INSERT INTO india_villages VALUES (?,?,?)", [
    ("NS.HR.8.1.1", "NS.HR.8.1", "1.1"), ("NS.HR.8.7.1", "NS.HR.8.7", "7.1"), ("NS.HR.8.7.2", "NS.HR.8.7", "7.2"),
    ("NS.HR.7.4.1", "NS.HR.7.4", "4.1"), ("NS.HR.7.8.1", "NS.HR.7.8", "8.1"), ("CS.DL.7.4.1", "CS.DL.7.4", "Raja Enclave")])
jh = {"state": {"id": "NS.HR", "name": "Haryana"}, "district": {"id": "NS.HR.8", "name": "Rohtak"},
      "tehsil": {"id": "NS.HR.8.7", "name": "Jhajjar"}, "village": {"id": "NS.HR.8.7.1", "name": "7.1"}}
nr = {"district": {"id": "NS.HR.7", "name": "Bhiwani-Mahendragarh"}, "tehsil": {"id": "NS.HR.7.8", "name": "Narnaul"}}
c.execute("INSERT INTO users VALUES (1, ?, ?)", (json.dumps(jh), json.dumps(nr)))
c.execute("INSERT INTO location_elements VALUES (1, 'NS.HR.8.7')")
c.execute("INSERT INTO staff_actions VALUES (1, 'NS.HR.8.7')")
lhc.ensure_table(c)
c.commit()
c.close()
before = db.read_bytes()


def dump(path):
    k = sqlite3.connect(path)
    try:
        return list(k.iterdump())
    finally:
        k.close()


before_dump = dump(db)


def run(*extra, old_m="old.json"):
    return subprocess.run([sys.executable, str(SCRIPT), str(tmp / old_m), str(tmp / "new.json"), str(db),
                           "--remap", str(tmp / "remap.json"), *extra], capture_output=True, text=True, cwd=ROOT)


print("reconcile_oct_fixes")
r = run()
print(r.stdout[-1500:], r.stderr[-800:])
check("dry run exits 0 and leaves the real DB byte-identical", r.returncode == 0 and db.read_bytes() == before)
check("dry run reports 0 left and all-India villages equal",
      "references to retired ids left: 0" in r.stdout and "only in master 0, only in DB 0, different parent/name 0" in r.stdout)

bad = json.loads(json.dumps(old))
bad["Continents"][0]["Countries"][0]["Zones"][0]["States"][0]["Districts"][0]["tehsils"].append(T("NS.HR.8.9", "Extra", []))
(tmp / "bad.json").write_text(json.dumps(bad))
r = run(old_m="bad.json")
check("refuses when an id disappears that the remap does not cover", r.returncode == 2 and "NS.HR.8.9" in r.stdout)
check("refusal changed nothing", db.read_bytes() == before)

check("--apply without --approved-by refused", run("--apply").returncode != 0 and db.read_bytes() == before)
r = run("--apply", "--approved-by", "Tester")
print(r.stdout[-600:], r.stderr[-800:])
check("apply exits 0 and writes a backup with the old DB's exact contents",
      r.returncode == 0 and any(dump(p) == before_dump for p in tmp.glob("qm.before_reconcile_oct_fixes_*.db")))
c = sqlite3.connect(db)
u = c.execute("SELECT birth_location_json, present_location_json FROM users").fetchone()
b, p = json.loads(u[0]), json.loads(u[1])
check("member birth chain: tehsil NS.HR.C.1, district NS.HR.C Jhajjar, village id unchanged",
      b["tehsil"]["id"] == "NS.HR.C.1" and b["district"] == {"id": "NS.HR.C", "name": "Jhajjar"} and b["village"]["id"] == "NS.HR.8.7.1")
check("split district chain: Narnaul lands in Mahendragarh NS.HR.M (not the NS.HR.7 -> L default)",
      p["tehsil"]["id"] == "NS.HR.M.2" and p["district"]["id"] == "NS.HR.M")
check("location_elements re-pointed", c.execute("SELECT location_id FROM location_elements").fetchone()[0] == "NS.HR.C.1")
check("staff_actions history kept as written", c.execute("SELECT location_id FROM staff_actions").fetchone()[0] == "NS.HR.8.7")
vs = dict(c.execute("SELECT id, tehsil_id FROM india_villages"))
check("villages re-parented, Ganesh Pura added", vs["NS.HR.8.7.2"] == "NS.HR.C.1" and vs["NS.HR.7.8.1"] == "NS.HR.M.2"
      and vs.get("CS.DL.7.4.C") == "CS.DL.7.4" and len(vs) == 7)
check("4 approved crosswalk rows, old ids resolve", c.execute(
    "SELECT COUNT(*) FROM location_id_history WHERE approval_status='approved'").fetchone()[0] == 4
      and lhc.resolve(c, "NS.HR.8.7") == "NS.HR.C.1" and lhc.resolve(c, "NS.HR.7") == "NS.HR.L")
c.close()
after = db.read_bytes()
r = run("--apply", "--approved-by", "Tester")
check("re-run is a no-op that still passes its checks", r.returncode == 0 and "added 0 village" in r.stdout)

print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
