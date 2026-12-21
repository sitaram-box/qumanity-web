"""Phase D Tier 1 (2026-12-19): build_tier1_ops.py -> run_phase_c.py rehearsal -> verify_phase_d.py for the
9 Tier 1 states back to back, on a stand-in master made from the derived file and the batch evidence
(villages = LGD names of each matched sub-district; the Nancowry twin, the Andaman copies and the Goa copies
are shaped so the owner's gates hold). Also: CS.LD is a no-op, and the gates STOP when the data differ."""
import collections
import csv
import gzip
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / "india-geo-audit" / "phaseD" / "batch"
BUILD = B / "build_tier1_ops.py"
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
VERIFY = ROOT / "india-geo-audit" / "phaseD" / "verify_phase_d.py"
# Frozen pre-apply snapshot of the derived file (Tier 1 states only). The live static/data file was
# rewritten by the Tier 1 apply, so reading it here would test the builder against post-apply ids.
FROZEN = ROOT / "tests" / "fixtures" / "phase_d" / "tier1_derived_pre_apply.json"
T1 = ["CS.LD", "CS.AN", "CS.CH", "CS.DN", "CS.DD", "CS.PY", "CS.LA", "WS.GA", "CS.SK"]
fails = []
sys.path.insert(0, str(ROOT))
import location_history_core as lhc  # noqa: E402


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def stand_in(tmp):
    der = json.loads(FROZEN.read_text(encoding="utf-8"))["states"]
    states = []
    for st in T1:
        f = next(B.glob(f"??_{st}"))
        ev = {r["tehsil_id"]: r for r in csv.DictReader(open(f / f"{st}_tehsils_evidence.csv", encoding="utf-8"))}
        lg = collections.defaultdict(list)
        for r in csv.DictReader(gzip.open(f / f"{st}_lgd_villages.csv.gz", "rt", encoding="utf-8")):
            lg[r["subdistrict_code"]].append(r["village_name"])
        ds = []
        for d in der[st]["districts"]:
            ts = []
            for t in d["tehsils"]:
                e = ev[t["id"]]
                names = list(dict.fromkeys(lg.get(e["lgd_code"]) or [f"{t['name']} village {i}" for i in range(3)])) if e["villages_in_master"] == ">0" else []
                ts.append({"id": t["id"], "name": t["name"], "villages": names})
            ds.append({"id": d["id"], "name": d["name"], "tehsils": ts})
        states.append({"id": st, "name": der[st]["name"], "Districts": ds})
    S = {s["id"]: s for s in states}

    def T(st, tid):
        return next(t for d in S[st]["Districts"] for t in d["tehsils"] if t["id"] == tid)
    nan = T("CS.AN", "CS.AN.1.D")["villages"]
    T("CS.AN", "CS.AN.1.8")["villages"] = nan[:5] + ["Own A", "Own B", "Own C", "Own D"]
    T("CS.AN", "CS.AN.1.A")["villages"] = nan[10:17]
    T("CS.AN", "CS.AN.1.B")["villages"] = nan[20:32]
    T("CS.AN", "CS.AN.1.9")["villages"] = nan[40:43] + ["Kamorta X"]
    for keep, seat in (("WS.GA.1.3", "WS.GA.1.11"), ("WS.GA.2.1", "WS.GA.2.2"), ("WS.GA.1.2", "WS.GA.1.4"), ("WS.GA.2.4", "WS.GA.2.7")):
        T("WS.GA", seat)["villages"] = T("WS.GA", keep)["villages"] + ["seat extra 1", "seat extra 2"]
    for tid in ("CS.PY.2.1", "CS.PY.3.1"):
        T("CS.PY", tid)["villages"] = [x + " taluk" for x in T("CS.PY", tid)["villages"]]
    for s in states:
        for d in s["Districts"]:
            for t in d["tehsils"]:
                t["villages"] = [{"id": f"{t['id']}.{i + 1:X}", "name": n} for i, n in enumerate(t["villages"])]
    m = {"Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
        {"id": "Z", "name": "Z", "States": states}]}]}]}
    M, D = tmp / "m.json", tmp / "db.db"
    M.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    c = sqlite3.connect(D)
    c.executescript("CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT);"
                    "CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);")
    for s in states:
        for d in s["Districts"]:
            for t in d["tehsils"]:
                for v in t["villages"]:
                    c.execute("INSERT INTO india_villages VALUES (?,?,?)", (v["id"], t["id"], v["name"]))
    c.execute("INSERT INTO users VALUES (1,?,?)", (json.dumps({"district": {"id": "CS.AN.1"}, "tehsil": {"id": "CS.AN.1.1"},
                                                               "village": {"id": "CS.AN.1.1.2"}}), json.dumps({"tehsil": {"id": "CS.SK.1.5"}})))
    c.commit()
    c.close()
    c = sqlite3.connect(D, isolation_level=None)
    lhc.ensure_table(c)
    lhc.record_retirement(c, retired_id="NS.RJ.6", surviving_id="NS.RJ.8", category="District", historical_name="Jaipur Rural",
                          historical_parent_id="NS.RJ", surviving_parent_id="NS.RJ", reason="earlier phase", evidence_ref="test",
                          approval_status="approved", approved_by="Tester", surviving_category="District")
    c.close()
    return M, D


tmp = Path(tempfile.mkdtemp())
M, D = stand_in(tmp)
M0, D0 = tmp / "m0.json", tmp / "db0.db"
shutil.copy2(M, M0)
shutil.copy2(D, D0)
for st in T1:
    out = tmp / st
    b = subprocess.run([sys.executable, str(BUILD), "--state", st, str(M), str(D), str(out)], capture_output=True, text=True)
    if st == "CS.LD":
        check("CS.LD is a no-op (no ops file)", b.returncode == 0 and "no-op" in b.stdout and not (out / "CS.LD_ops.csv").exists())
        continue
    check(f"{st}: builder exit 0", b.returncode == 0)
    if b.returncode:
        print(b.stdout[-2000:], b.stderr[-2000:])
        continue
    r = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(out / f"{st}_ops.csv")],
                       capture_output=True, text=True, cwd=ROOT)
    check(f"{st}: rehearsal ALL OPS DONE", r.returncode == 0 and "ALL OPS DONE" in r.stdout)
    v = subprocess.run([sys.executable, str(VERIFY), "/tmp/qm_phaseC/master.json", "/tmp/qm_phaseC/copy.db",
                        str(out / f"{st}_ops.csv"), str(out / f"{st}_before.json")], capture_output=True, text=True, cwd=ROOT)
    check(f"{st}: verify PASS", v.returncode == 0 and "VERIFY: PASS" in v.stdout)
    if v.returncode:
        print(v.stdout[-3000:])
    shutil.copy2("/tmp/qm_phaseC/master.json", M)
    shutil.copy2("/tmp/qm_phaseC/copy.db", D)

ops = {st: list(csv.DictReader(open(tmp / st / f"{st}_ops.csv", encoding="utf-8"))) for st in T1[1:]
       if (tmp / st / f"{st}_ops.csv").exists()}
an = ops.get("CS.AN", [])
check("CS.AN: CS.AN.1 retires into South Andamans CS.AN.4", any(o["id"] == "CS.AN.1" and o["into"] == "CS.AN.4" for o in an))
check("CS.AN: Nancowry 1.8 merges into 1.D, 5 village merges", any(o["id"] == "CS.AN.1.8" and o["into"] == "CS.AN.1.D" for o in an)
      and sum(o["category"] == "Village" for o in an) == 5)
check("CS.AN: village merges go 1.8.x -> 1.D.x", all(o["id"].startswith("CS.AN.1.8.") and o["into"].startswith("CS.AN.1.D.")
                                                     for o in an if o["category"] == "Village"))
check("CS.AN: held Kamorta/Katchal/Teressa move to Nicobars", {o["id"] for o in an if o["parent"] == "CS.AN.2"} >= {"CS.AN.1.9", "CS.AN.1.A", "CS.AN.1.B"})
py = {o["id"]: o["into"] for o in ops.get("CS.PY", []) if o["op"] == "merge"}
check("CS.PY: owner merges + twins + 3 empty seats + 2 districts", py.get("CS.PY.1.6") == "CS.PY.1.1F" and py.get("CS.PY.2.1") == "CS.PY.1.1D"
      and py.get("CS.PY.1.1") == "CS.PY.1.5" and py.get("CS.PY.2") == "CS.PY.1" and len(py) == 13)
check("CS.AN: no member on either Nancowry twin, owner's survivor 1.D still holds (prod case)", not any(o["id"] == "CS.AN.1.D" and o["op"] == "merge" for o in an))
pym = {o["id"]: o["parent"] for o in ops.get("CS.PY", []) if o["op"] == "reparent"}
check("CS.PY: Karaikal North/South/Neravy held-move to CS.PY.4", all(pym.get(i) == "CS.PY.4" for i in ("CS.PY.1.1A", "CS.PY.1.1B", "CS.PY.1.1C")))
check("WS.GA: 5 empty seats retire, 3 moves to Kushavati", sum(o["op"] == "merge" for o in ops.get("WS.GA", [])) == 5
      and sum(o["op"] == "reparent" for o in ops.get("WS.GA", [])) == 3)
sk = ops.get("CS.SK", [])
check("CS.SK: 32 moves (31 held) and CS.SK.1 retires into Gangtok", sum(o["op"] == "reparent" for o in sk) == 32
      and any(o["id"] == "CS.SK.1" and o["into"] == "CS.SK.2" for o in sk))

# gates
m = json.loads(M0.read_text(encoding="utf-8"))
tz = m["Continents"][0]["Countries"][0]["Zones"][0]["States"]
an_t = next(s for s in tz if s["id"] == "CS.AN")["Districts"][0]["tehsils"]
next(t for t in an_t if t["id"] == "CS.AN.1.8")["villages"].pop(0)
M2 = tmp / "m2.json"
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "CS.AN", str(M2), str(D0), str(tmp / "g1")], capture_output=True, text=True)
check("CS.AN stops when the Nancowry pairs are not 5", b.returncode == 2 and "owner gate 5" in b.stdout)
ga_t = next(s for s in tz if s["id"] == "WS.GA")["Districts"][0]["tehsils"]
next(t for t in ga_t if t["id"] == "WS.GA.1.11")["villages"] = []
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "WS.GA", str(M2), str(D0), str(tmp / "g2")], capture_output=True, text=True)
check("WS.GA stops when the non-seat copies are not 4", b.returncode == 2 and "owner reviewed 4" in b.stdout)
next(s for s in tz if s["id"] == "CS.CH")["Districts"][0]["tehsils"].pop()
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "CS.CH", str(M2), str(D0), str(tmp / "g3")], capture_output=True, text=True)
check("stops when the master differs from the evidence", b.returncode == 2 and "differ from the evidence" in b.stdout)

print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
sys.exit(1 if fails else 0)
