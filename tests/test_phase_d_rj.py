"""Phase D Rajasthan: builder -> runner (rehearsal + apply) -> verifier on a small fixture (2026-12-15).
Covers: new district, ambiguous tehsil move, plain move, seat retirement into a moved tehsil, a spelling
twin whose HIGHER id holds the villages (survivor then moves), Lok Sabha district retirement (District
merge in the edit tool), earlier phases' crosswalk rows untouched, and the builder's stop rules."""
import csv
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "india-geo-audit" / "phaseD" / "rj" / "build_rj_ops.py"
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
VERIFY = ROOT / "india-geo-audit" / "phaseD" / "verify_phase_d.py"
fails = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def T(i, n, vs):
    return {"id": i, "name": n, "villages": [{"id": a, "name": b} for a, b in vs]}


tmp = Path(tempfile.mkdtemp())
rj = {"id": "NS.RJ", "name": "Rajasthan", "Districts": [
    {"id": "NS.RJ.6", "name": "Jaipur Rural", "tehsils": [
        T("NS.RJ.6.3", "Shahpura", [("NS.RJ.6.3.1", "Amarsar"), ("NS.RJ.6.3.2", "Phulera Kalan")]),
        T("NS.RJ.6.5", "Jhotwara", []),
        T("NS.RJ.6.6", "Amber", [("NS.RJ.6.6.1", "Kukas")])]},
    {"id": "NS.RJ.8", "name": "Jaipur", "tehsils": [T("NS.RJ.8.7", "Sanganer", [("NS.RJ.8.7.1", "Muhana")])]},
    {"id": "NS.RJ.C", "name": "Karauli-Dholpur", "tehsils": [
        T("NS.RJ.C.3", "Dholpur", []),
        T("NS.RJ.C.9", "Dhaulpur", [("NS.RJ.C.9.1", "Sarani"), ("NS.RJ.C.9.2", "Bari Kheda")])]}]}
other = {"id": "CS.DL", "name": "Delhi", "Districts": [
    {"id": "CS.DL.7", "name": "Chandni Chowk", "tehsils": [T("CS.DL.7.14", "Tri Nagar", [("CS.DL.7.14.12", "Ganesh Pura")])]}]}


def master_doc(state):
    return {"Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
        {"id": "IND/NS", "name": "North", "States": [state, other]}]}]}]}


M = tmp / "master.json"
M.write_text(json.dumps(master_doc(rj), ensure_ascii=False), encoding="utf-8")
D = tmp / "db.db"
c = sqlite3.connect(D)
c.executescript("""CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT);
CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);""")
for st in (rj, other):
    for d in st["Districts"]:
        for t in d["tehsils"]:
            for v in t["villages"]:
                c.execute("INSERT INTO india_villages VALUES (?,?,?)", (v["id"], t["id"], v["name"]))
c.execute("INSERT INTO users VALUES (1, ?, ?)", (
    json.dumps({"district": {"id": "NS.RJ.6", "name": "Jaipur Rural"}, "tehsil": {"id": "NS.RJ.6.3", "name": "Shahpura"},
                "village": {"id": "NS.RJ.6.3.1", "name": "Amarsar"}}),
    json.dumps({"district": {"id": "NS.RJ.C", "name": "Karauli-Dholpur"}, "tehsil": {"id": "NS.RJ.C.9", "name": "Dhaulpur"},
                "village": {"id": "NS.RJ.C.9.1", "name": "Sarani"}})))
c.commit()
c.close()
# an earlier phase's crosswalk row (must stay untouched), made the real way
sys.path.insert(0, str(ROOT))
import location_history_core as lhc  # noqa: E402

c = sqlite3.connect(D, isolation_level=None)
lhc.ensure_table(c)
lhc.record_retirement(c, retired_id="CS.DL.7.4.C", surviving_id="CS.DL.7.14.12", category="Village",
                      historical_name="Ganesh Pura Tri Nagar", historical_parent_id="CS.DL.7.4",
                      surviving_parent_id="CS.DL.7.14", reason="colony merge", evidence_ref="test",
                      approval_status="approved", approved_by="Tester", surviving_category="Village")
c.close()

TEH = tmp / "teh.csv"
DIS = tmp / "dis.csv"
TF = ["tehsil_id", "tehsil", "our_district", "kind", "villages_in_master", "lgd_subdistrict", "lgd_code", "lgd_district",
      "lgd_villages", "verdict", "target", "target_district", "note"]


def write_evidence(teh_rows):
    with open(TEH, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(TF)
        w.writerows(teh_rows)
    with open(DIS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "lgd_code", "lgd_name", "verdict", "crosswalk_to", "note"])
        w.writerows([
            ["NS.RJ.6", "Jaipur Rural", "", "", "RETIRE (Lok Sabha seat)", "NS.RJ.8 Jaipur", "Jaipur 583"],
            ["NS.RJ.8", "Jaipur", "102", "Jaipur", "KEEP", "", ""],
            ["NS.RJ.C", "Karauli-Dholpur", "", "", "RETIRE (Lok Sabha seat)", "NS.RJ.1F Dholpur", "Dholpur 762"],
            ["NS.RJ.1C", "Beawar", "774", "Beawar", "ADD", "", ""],
            ["NS.RJ.1F", "Dholpur", "98", "Dholpur", "ADD", "", ""],
            ["NS.RJ.29", "Pratapgarh", "629", "Pratapgarh", "ADD", "", ""]])


GOOD = [
    ["NS.RJ.6.3", "Shahpura", "NS.RJ.6 Jaipur Rural", "subdistrict+AC name", ">0", "", "", "", "", "VILLAGE CHECK", "", "", "AMBIGUOUS"],
    ["NS.RJ.6.5", "Jhotwara", "NS.RJ.6 Jaipur Rural", "assembly seat", "0", "", "", "", "", "RETIRE-SEAT", "NS.RJ.6.6 Amber", "NS.RJ.8 Jaipur", "AC's largest sub-district"],
    ["NS.RJ.6.6", "Amber", "NS.RJ.6 Jaipur Rural", "subdistrict+AC name", ">0", "Amber", "547", "Jaipur", "81", "MOVE", "", "NS.RJ.8 Jaipur", ""],
    ["NS.RJ.8.7", "Sanganer", "NS.RJ.8 Jaipur", "subdistrict+AC name", ">0", "Sanganer", "545", "Jaipur", "233", "KEEP", "", "NS.RJ.8 Jaipur", ""],
    ["NS.RJ.C.3", "Dholpur", "NS.RJ.C Karauli-Dholpur", "subdistrict+AC name", "0", "Dholpur", "518", "Dholpur", "118", "MOVE (empty: villages in Phase E)", "", "NS.RJ.1F Dholpur (NEW)", ""],
    ["NS.RJ.C.9", "Dhaulpur", "NS.RJ.C Karauli-Dholpur", "subdistrict", ">0", "Dholpur", "518", "Dholpur", "118", "MERGE (twin, lower id survives unless members say otherwise)", "NS.RJ.C.3", "NS.RJ.1F Dholpur (NEW)", ""]]
write_evidence(GOOD)
OUT = tmp / "out"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
m0, d0 = sha(M), sha(D)


def build(out=OUT):
    return subprocess.run([sys.executable, str(BUILD), str(M), str(D), str(out), "--tehsils", str(TEH), "--districts", str(DIS)],
                          capture_output=True, text=True, cwd=ROOT)


print("phase D Rajasthan builder")
b = build()
check("builder exits 0", b.returncode == 0)
check("builder is read-only", sha(M) == m0 and sha(D) == d0)
ops = list(csv.DictReader(open(OUT / "rj_ops.csv", encoding="utf-8")))
by = {(o["op"], o["id"]): o for o in ops}
check("order: add districts, twins, moves, seats, LS districts", [o["step"] for o in ops] == sorted(o["step"] for o in ops))
check("3 districts added", sum(1 for o in ops if o["op"] == "add") == 3)
check("twin: empty lower id C.3 retires into populated C.9", by.get(("merge", "NS.RJ.C.3"), {}).get("into") == "NS.RJ.C.9")
check("C.9 moves to new Dholpur with a fresh id", by.get(("reparent", "NS.RJ.C.9"), {}).get("new_id") == "NS.RJ.1F.1")
check("ambiguous Shahpura goes to Jaipur NS.RJ.8 with a fresh id", by.get(("reparent", "NS.RJ.6.3"), {}).get("new_id") == "NS.RJ.8.8")
check("Amber moves to Jaipur as NS.RJ.8.9", by.get(("reparent", "NS.RJ.6.6"), {}).get("new_id") == "NS.RJ.8.9")
check("seat Jhotwara retires into Amber's FINAL id", by.get(("merge", "NS.RJ.6.5"), {}).get("into") == "NS.RJ.8.9")
check("Sanganer stays (no op)", not any(o["id"] == "NS.RJ.8.7" for o in ops))
check("LS districts retire last into Jaipur / Dholpur",
      by.get(("merge", "NS.RJ.6"), {}).get("into") == "NS.RJ.8" and by.get(("merge", "NS.RJ.C"), {}).get("into") == "NS.RJ.1F"
      and ops[-1]["category"] == "District")
check("no village op at all", not any(o["category"] == "Village" for o in ops))
before = json.loads((OUT / "rj_before.json").read_text())
check("expected counts: 4 districts, 4 tehsils, 7 crosswalk rows",
      before["expected"] == {"districts": 4, "tehsils": 4, "crosswalk_rows": 7})
check("snapshot holds the other phase's crosswalk row", before["other_crosswalk_rows"] == 1)

VC = tmp / "villages.csv"
VF = ["tehsil_id", "tehsil", "district_id", "village_id", "village", "status", "lgd_subdistrict", "lgd_subdistrict_code",
      "lgd_village_code", "dup_name_in_tehsil"]
with open(VC, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(VF)
    w.writerows([["NS.RJ.6.3", "Shahpura", "NS.RJ.6", "NS.RJ.6.3.1", "Amarsar", "HOME", "Shahpura (Jaipur)", "552", "1", ""],
                  ["NS.RJ.6.3", "Shahpura", "NS.RJ.6", "NS.RJ.6.3.2", "Phulera Kalan", "ELSEWHERE", "Shahpura (Bhilwara)", "612", "2", ""],
                  ["NS.RJ.6.6", "Amber", "NS.RJ.6", "NS.RJ.6.6.1", "Kukas", "HOME", "Amber (Jaipur)", "547", "3", ""],
                  ["NS.RJ.8.7", "Sanganer", "NS.RJ.8", "NS.RJ.8.7.1", "Muhana", "NOT_IN_LGD", "", "", "", ""],
                  ["NS.RJ.C.9", "Dhaulpur", "NS.RJ.C", "NS.RJ.C.9.1", "Sarani", "HOME", "Dholpur (Dholpur)", "518", "4", ""],
                  ["NS.RJ.C.9", "Dhaulpur", "NS.RJ.C", "NS.RJ.C.9.2", "Bari Kheda", "HOME", "Dholpur (Dholpur)", "518", "5", ""]])
bv = subprocess.run([sys.executable, str(BUILD), str(M), str(D), str(tmp / "ov"), "--tehsils", str(TEH), "--districts", str(DIS),
                     "--villages", str(VC)], capture_output=True, text=True, cwd=ROOT)
pe = list(csv.DictReader(open(tmp / "ov" / "rj_phase_e_villages.csv", encoding="utf-8"))) if bv.returncode == 0 else []
check("--villages: Phase E list holds the non-HOME villages with their tehsil after Phase D",
      [(r["village_id"], r["tehsil_after_phase_d"], r["lgd_subdistrict"]) for r in pe]
      == [("NS.RJ.6.3.2", "NS.RJ.8.8", "Shahpura (Bhilwara)"), ("NS.RJ.8.7.1", "NS.RJ.8.7", "")])
check("--villages: plan flags Shahpura's Bhilwara villages", "1 villages of LGD Shahpura (Bhilwara)" in bv.stdout)
check("--villages: same ops as without it", (tmp / "ov" / "rj_ops.csv").read_bytes() == (OUT / "rj_ops.csv").read_bytes())

print("runner + verifier")
OPS = OUT / "rj_ops.csv"
r = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS)],
                   capture_output=True, text=True, cwd=ROOT)
check("rehearsal: all ops done", r.returncode == 0 and "RESULT: ALL OPS DONE" in r.stdout)
if r.returncode:
    print(r.stdout[-3000:])
check("rehearsal leaves real files untouched", sha(M) == m0 and sha(D) == d0)
v = subprocess.run([sys.executable, str(VERIFY), "/tmp/qm_phaseC/master.json", "/tmp/qm_phaseC/copy.db", str(OPS),
                    str(OUT / "rj_before.json")], capture_output=True, text=True, cwd=ROOT)
check("verify PASS on rehearsal copies", v.returncode == 0 and "VERIFY: PASS" in v.stdout)
if v.returncode:
    print(v.stdout)
rehearsed = sha("/tmp/qm_phaseC/master.json")
r2 = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS), "--apply"],
                    capture_output=True, text=True, cwd=ROOT, env={**__import__("os").environ, "OUT_DIR": str(tmp / "apply")})
check("apply: all ops done, same master hash as rehearsal", r2.returncode == 0 and sha(M) == rehearsed)
r3 = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS), "--apply"],
                    capture_output=True, text=True, cwd=ROOT, env={**__import__("os").environ, "OUT_DIR": str(tmp / "apply")})
check("re-run after apply skips every op (twin merge recognised although its survivor moved)",
      r3.returncode == 0 and r3.stdout.count("already done") == len(ops))
v2 = subprocess.run([sys.executable, str(VERIFY), str(M), str(D), str(OPS), str(OUT / "rj_before.json")],
                    capture_output=True, text=True, cwd=ROOT)
check("verify PASS after apply", v2.returncode == 0)
c = sqlite3.connect(D)
c.row_factory = sqlite3.Row
res = {i: lhc.resolve(c, i) for i in ("NS.RJ.6", "NS.RJ.C", "NS.RJ.C.3", "NS.RJ.C.9", "NS.RJ.6.5", "NS.RJ.6.3", "CS.DL.7.4.C")}
check("resolutions: 6->8, C->1F, C.3->1F.1 (chain), C.9->1F.1, 6.5->8.9, 6.3->8.8, colony row unchanged",
      res == {"NS.RJ.6": "NS.RJ.8", "NS.RJ.C": "NS.RJ.1F", "NS.RJ.C.3": "NS.RJ.1F.1", "NS.RJ.C.9": "NS.RJ.1F.1",
              "NS.RJ.6.5": "NS.RJ.8.9", "NS.RJ.6.3": "NS.RJ.8.8", "CS.DL.7.4.C": "CS.DL.7.14.12"})
u = c.execute("SELECT birth_location_json, present_location_json FROM users").fetchone()
bj, pj = json.loads(u[0]), json.loads(u[1])
check("member re-pointed: birth district NS.RJ.8 + tehsil NS.RJ.8.8, village id unchanged",
      bj["district"]["id"] == "NS.RJ.8" and bj["tehsil"]["id"] == "NS.RJ.8.8" and bj["village"]["id"] == "NS.RJ.6.3.1")
check("member re-pointed: present district NS.RJ.1F + tehsil NS.RJ.1F.1",
      pj["district"]["id"] == "NS.RJ.1F" and pj["tehsil"]["id"] == "NS.RJ.1F.1")
check("india_villages follow their tehsils", dict(c.execute("SELECT id, tehsil_id FROM india_villages WHERE id IN ('NS.RJ.C.9.1','NS.RJ.6.3.1')").fetchall())
      == {"NS.RJ.C.9.1": "NS.RJ.1F.1", "NS.RJ.6.3.1": "NS.RJ.8.8"})
c.close()
outside = json.loads(M.read_text())["Continents"][0]["Countries"][0]["Zones"][0]["States"][1]
check("other state byte-for-byte the same", outside == other)

print("builder stop rules")
M2 = tmp / "m2.json"
rj2 = json.loads(json.dumps(rj))
rj2["Districts"][2]["tehsils"][0]["villages"] = [{"id": "NS.RJ.C.3.1", "name": "X"}]
M2.write_text(json.dumps(master_doc(rj2)), encoding="utf-8")
D3 = tmp / "d3.db"
c = sqlite3.connect(D3)
c.executescript("CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);")
c.execute("INSERT INTO users VALUES (1, ?, NULL)", (json.dumps({"tehsil": {"id": "NS.RJ.C.3"}}),))
c.commit()
c.close()
b3 = subprocess.run([sys.executable, str(BUILD), str(M2), str(D3), str(tmp / "o3"), "--tehsils", str(TEH), "--districts", str(DIS)],
                    capture_output=True, text=True, cwd=ROOT)
check("stops when both twins hold villages", b3.returncode == 2 and "both have villages" in b3.stdout)
M4 = tmp / "m4.json"
M4.write_text(json.dumps(master_doc(rj)), encoding="utf-8")
b4 = subprocess.run([sys.executable, str(BUILD), str(M4), str(D3), str(tmp / "o4"), "--tehsils", str(TEH), "--districts", str(DIS)],
                    capture_output=True, text=True, cwd=ROOT)
check("stops when the empty twin is named by a member and the survivor is not", b4.returncode == 2 and "member" in b4.stdout)
write_evidence(GOOD[:-1])
b5 = build(tmp / "o5")
check("stops when master and evidence tehsils differ", b5.returncode == 2 and "in master but not in evidence" in b5.stdout)
write_evidence(GOOD)

print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
sys.exit(1 if fails else 0)
