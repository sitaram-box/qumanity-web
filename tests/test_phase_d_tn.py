"""Phase D Tamil Nadu: builder -> runner (rehearsal + apply + re-run) -> verifier on a small fixture (2026-12-16).
Covers: Erode (West) -> Erode (East) although both hold villages, then the same-name pairs (14 merge with the
member rule, 3 kept, 40 held), a held seat that moves with its retiring Lok Sabha district, a held seat that
stays, an owner-resolved empty seat (Colachal -> Kalkulam), the split check, and the --twins requirement."""
import csv
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "india-geo-audit" / "phaseD" / "tn" / "build_tn_ops.py"
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
VERIFY = ROOT / "india-geo-audit" / "phaseD" / "verify_phase_d.py"
sys.path.insert(0, str(ROOT))
import location_history_core as lhc  # noqa: E402

fails = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def T(i, n, vs):
    return {"id": i, "name": n, "villages": [{"id": a, "name": b} for a, b in vs]}


names = [f"Pudur {k}" for k in range(1, 58)]
east = [(f"SS.TN.11.2.{k:X}", nm) for k, nm in enumerate(names, 1)] + [("SS.TN.11.2.3A", "Only East")]
west = [(f"SS.TN.11.3.{k:X}", nm) for k, nm in enumerate(names, 1)]
tn = {"id": "SS.TN", "name": "Tamil Nadu", "Districts": [
    {"id": "SS.TN.4", "name": "Chennai North", "tehsils": [
        T("SS.TN.4.1", "Thiruvottiyur", [("SS.TN.4.1.1", "Kathivakkam")]),
        T("SS.TN.4.2", "Dr. Radhakrishnan Nagar", [("SS.TN.4.2.1", "Ponneri A"), ("SS.TN.4.2.2", "Ponneri B")])]},
    {"id": "SS.TN.11", "name": "Erode", "tehsils": [T("SS.TN.11.2", "Erode (East)", east), T("SS.TN.11.3", "Erode (West)", west)]},
    {"id": "SS.TN.16", "name": "Dindigul", "tehsils": [T("SS.TN.16.6", "Dindigul", [("SS.TN.16.6.1", "Seelapadi")])]},
    {"id": "SS.TN.27", "name": "Kanniyakumari", "tehsils": [T("SS.TN.27.3", "Colachal", []), T("SS.TN.27.8", "Kalkulam", [("SS.TN.27.8.1", "Thuckalay")])]}]}
other = {"id": "NS.RJ", "name": "Rajasthan", "Districts": [{"id": "NS.RJ.8", "name": "Jaipur", "tehsils": [T("NS.RJ.8.7", "Sanganer", [("NS.RJ.8.7.1", "Muhana")])]}]}
tmp = Path(tempfile.mkdtemp())
M = tmp / "master.json"
M.write_text(json.dumps({"Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
    {"id": "IND/SS", "name": "South", "States": [tn, other]}]}]}]}, ensure_ascii=False), encoding="utf-8")
D = tmp / "db.db"
c = sqlite3.connect(D)
c.executescript("""CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT);
CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);""")
for st in (tn, other):
    for d in st["Districts"]:
        for t in d["tehsils"]:
            for v in t["villages"]:
                c.execute("INSERT INTO india_villages VALUES (?,?,?)", (v["id"], t["id"], v["name"]))
c.execute("INSERT INTO users VALUES (1, ?, ?)", (
    json.dumps({"district": {"id": "SS.TN.11"}, "tehsil": {"id": "SS.TN.11.3"}, "village": {"id": "SS.TN.11.3.1"}}),
    json.dumps({"district": {"id": "SS.TN.4"}, "tehsil": {"id": "SS.TN.4.2"}, "village": {"id": "SS.TN.4.2.1"}})))
c.commit()
c.close()
c = sqlite3.connect(D, isolation_level=None)
lhc.ensure_table(c)
lhc.record_retirement(c, retired_id="NS.RJ.6", surviving_id="NS.RJ.8", category="District", historical_name="Jaipur Rural",
                      historical_parent_id="NS.RJ", surviving_parent_id="NS.RJ", reason="phase D", evidence_ref="test",
                      approval_status="approved", approved_by="Tester", surviving_category="District")
c.close()

TEH, DIS, TW = tmp / "teh.csv", tmp / "dis.csv", tmp / "twins.csv"
TF = ["tehsil_id", "tehsil", "our_district", "kind", "villages_in_master", "lgd_subdistrict", "lgd_code", "lgd_district",
      "lgd_villages", "verdict", "target", "target_district", "note"]
with open(TEH, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(TF)
    w.writerows([
        ["SS.TN.4.1", "Thiruvottiyur", "SS.TN.4 Chennai North", "subdistrict+AC name", ">0", "Tiruvottiyur", "1", "Chennai", "16", "MOVE", "", "SS.TN.2A Chennai (NEW)", ""],
        ["SS.TN.4.2", "Dr. Radhakrishnan Nagar", "SS.TN.4 Chennai North", "assembly seat", ">0", "", "", "", "", "VILLAGE CHECK", "", "", "seat with villages"],
        ["SS.TN.11.2", "Erode (East)", "SS.TN.11 Erode", "subdistrict+AC name", ">0", "Erode", "5753", "Erode", "51", "KEEP", "", "SS.TN.11 Erode", ""],
        ["SS.TN.11.3", "Erode (West)", "SS.TN.11 Erode", "subdistrict+AC name", ">0", "Erode", "5753", "Erode", "51", "MERGE (twin, lower id survives unless members say otherwise)", "SS.TN.11.2", "SS.TN.11 Erode", ""],
        ["SS.TN.16.6", "Dindigul", "SS.TN.16 Dindigul", "assembly seat", ">0", "", "", "", "", "VILLAGE CHECK", "", "", "seat with villages"],
        ["SS.TN.27.3", "Colachal", "SS.TN.27 Kanniyakumari", "neither", "0", "", "", "", "", "HAND CHECK", "", "", "no LGD sub-district by name"],
        ["SS.TN.27.8", "Kalkulam", "SS.TN.27 Kanniyakumari", "subdistrict+AC name", ">0", "Kalkulam", "2", "Kanniyakumari", "52", "KEEP", "", "SS.TN.27 Kanniyakumari", ""]])
with open(DIS, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id", "name", "lgd_code", "lgd_name", "verdict", "crosswalk_to", "note"])
    w.writerows([["SS.TN.4", "Chennai North", "", "", "RETIRE (Lok Sabha seat)", "SS.TN.2A Chennai", ""],
                 ["SS.TN.11", "Erode", "573", "Erode", "KEEP", "", ""],
                 ["SS.TN.16", "Dindigul", "572", "Dindigul", "KEEP", "", ""],
                 ["SS.TN.27", "Kanniyakumari", "575", "Kanniyakumari", "KEEP", "", ""],
                 ["SS.TN.2A", "Chennai", "568", "Chennai", "ADD", "", ""]])


def write_twins(split):
    with open(TW, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tehsil", "twin", "name", "village_a", "village_b", "lgd_villages_with_this_name", "lgd_codes"])
        for k, nm in enumerate(names, 1):
            n = split(k)
            w.writerow(["SS.TN.11.3", "SS.TN.11.2", nm.lower(), f"SS.TN.11.3.{k:X}", f"SS.TN.11.2.{k:X}", n, ";".join(str(900 + k + j) for j in range(n))])


write_twins(lambda k: 1 if k <= 14 else 2 if k <= 17 else 0)
OUT = tmp / "out"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
m0, d0 = sha(M), sha(D)
import shutil  # noqa: E402
M0, D0 = tmp / "m0.json", tmp / "d0.db"
shutil.copy2(M, M0)
shutil.copy2(D, D0)


def build(out, *extra, m=M, d=D):
    return subprocess.run([sys.executable, str(BUILD), str(m), str(d), str(out), "--tehsils", str(TEH), "--districts", str(DIS), *extra],
                          capture_output=True, text=True, cwd=ROOT)


print("phase D Tamil Nadu builder")
b = build(OUT, "--twins", str(TW))
check("builder exits 0", b.returncode == 0)
if b.returncode:
    print(b.stdout, b.stderr)
check("builder is read-only", sha(M) == m0 and sha(D) == d0)
ops = list(csv.DictReader(open(OUT / "tn_ops.csv", encoding="utf-8")))
by = {(o["op"], o["category"], o["id"]): o for o in ops}
check("Erode (West) retires into Erode (East)", by.get(("merge", "Tehsil", "SS.TN.11.3"), {}).get("into") == "SS.TN.11.2")
vm = [o for o in ops if o["category"] == "Village"]
check("14 Erode village merges, after the tehsil merge", len(vm) == 14 and ops.index(vm[0]) > ops.index(by[("merge", "Tehsil", "SS.TN.11.3")]))
check("member rule: West village 1 has a member -> East 1 retires into it", by.get(("merge", "Village", "SS.TN.11.2.1"), {}).get("into") == "SS.TN.11.3.1")
check("no member -> lower id (East) survives", by.get(("merge", "Village", "SS.TN.11.3.2"), {}).get("into") == "SS.TN.11.2.2")
pairs = list(csv.DictReader(open(OUT / "tn_erode_pairs.csv", encoding="utf-8")))
check("pairs report: 14 merge / 3 keep / 40 hold", [sum(1 for p in pairs if p["action"] == a) for a in ("merge", "keep", "hold")] == [14, 3, 40])
check("held seat in a retiring LS district moves to its successor", by.get(("reparent", "Tehsil", "SS.TN.4.2"), {}).get("parent") == "SS.TN.2A")
check("held seat in a kept district has no op", not any(o["id"] == "SS.TN.16.6" for o in ops))
check("Colachal retires into Kalkulam", by.get(("merge", "Tehsil", "SS.TN.27.3"), {}).get("into") == "SS.TN.27.8")
check("Chennai North retires last into Chennai", ops[-1]["id"] == "SS.TN.4" and ops[-1]["into"] == "SS.TN.2A")
before = json.loads((OUT / "tn_before.json").read_text())
check("expected: 4 districts, 5 tehsils, 19 crosswalk rows, villages - 14",
      before["expected"] == {"districts": 4, "tehsils": 5, "crosswalk_rows": 19} and before["villages"] == 58 + 57 + 3 + 1 + 1 - 14)

print("runner + verifier")
OPS = OUT / "tn_ops.csv"
r = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS)], capture_output=True, text=True, cwd=ROOT)
check("rehearsal: all ops done", r.returncode == 0 and "RESULT: ALL OPS DONE" in r.stdout)
if r.returncode:
    print(r.stdout[-3000:])
check("rehearsal leaves real files untouched", sha(M) == m0 and sha(D) == d0)
v = subprocess.run([sys.executable, str(VERIFY), "/tmp/qm_phaseC/master.json", "/tmp/qm_phaseC/copy.db", str(OPS), str(OUT / "tn_before.json")],
                   capture_output=True, text=True, cwd=ROOT)
check("verify PASS on rehearsal copies", v.returncode == 0 and "VERIFY: PASS" in v.stdout)
if v.returncode:
    print(v.stdout)
rehearsed = sha("/tmp/qm_phaseC/master.json")
env = {**os.environ, "OUT_DIR": str(tmp / "apply")}
r2 = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS), "--apply"], capture_output=True, text=True, cwd=ROOT, env=env)
check("apply: same master hash as rehearsal", r2.returncode == 0 and sha(M) == rehearsed)
r3 = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS), "--apply"], capture_output=True, text=True, cwd=ROOT, env=env)
check("re-run skips every op", r3.returncode == 0 and r3.stdout.count("already done") == len(ops))
v2 = subprocess.run([sys.executable, str(VERIFY), str(M), str(D), str(OPS), str(OUT / "tn_before.json")], capture_output=True, text=True, cwd=ROOT)
check("verify PASS after apply", v2.returncode == 0)
c = sqlite3.connect(D)
c.row_factory = sqlite3.Row
u = c.execute("SELECT birth_location_json, present_location_json FROM users").fetchone()
bj, pj = json.loads(u[0]), json.loads(u[1])
check("member: Erode West -> East, village 11.3.1 kept (survivor)", bj["tehsil"]["id"] == "SS.TN.11.2" and bj["village"]["id"] == "SS.TN.11.3.1")
check("member: held Chennai seat re-pointed to its new id under SS.TN.2A, village id unchanged",
      pj["district"]["id"] == "SS.TN.2A" and pj["tehsil"]["id"].startswith("SS.TN.2A.") and pj["village"]["id"] == "SS.TN.4.2.1")
check("resolutions: 11.2.2 kept, 11.3.2 -> 11.2.2, 11.2.1 -> 11.3.1, SS.TN.4 -> 2A, RJ row unchanged",
      [lhc.resolve(c, i) for i in ("SS.TN.11.2.2", "SS.TN.11.3.2", "SS.TN.11.2.1", "SS.TN.4", "NS.RJ.6")]
      == ["SS.TN.11.2.2", "SS.TN.11.2.2", "SS.TN.11.3.1", "SS.TN.2A", "NS.RJ.8"])
check("india_villages: kept/held pairs both still there (15 and 18)",
      c.execute("SELECT COUNT(*) FROM india_villages WHERE id IN ('SS.TN.11.3.F','SS.TN.11.2.F','SS.TN.11.3.12','SS.TN.11.2.12')").fetchone()[0] == 4)
c.close()

print("builder stop rules")
write_twins(lambda k: 1 if k <= 15 else 2 if k <= 17 else 0)
b2 = build(tmp / "o2", "--twins", str(TW), m=M0, d=D0)
check("stops when the Erode split differs from the reviewed 14/3/40", b2.returncode == 2 and "Erode pairs" in b2.stdout)
b3 = build(tmp / "o3", m=M0, d=D0)
check("stops without --twins", b3.returncode == 2 and "--twins" in b3.stdout)

print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
sys.exit(1 if fails else 0)
