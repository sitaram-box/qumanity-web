"""Phase D Tier 3 (2026-12-20): build_tier3_ops.py -> run_phase_c.py rehearsal -> verify_phase_d.py for the
7 Tier 3 states back to back, on a stand-in master made from the derived file and the batch evidence.
Stand-in villages: a matched tehsil gets the LGD names of its sub-district (one holder per sub-district, so no
accidental copies); a VILLAGE CHECK unit gets the LGD names of the first sub-district in its assembly-seat note
(so rule F4 runs), else placeholder names (no LGD candidate -> HOLD); the owner-reviewed copy counts are shaped in
(KA 41 + 31 seat copies, TS 3, AP 6, MH 13).
Also checks the owner's fixed decisions and that the gates STOP when the data differ."""
import collections
import csv
import gzip
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / "india-geo-audit" / "phaseD" / "batch"
BUILD = B / "build_tier3_ops.py"
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
VERIFY = ROOT / "india-geo-audit" / "phaseD" / "verify_phase_d.py"
# Frozen pre-apply snapshot of the derived file (Tier 3 states only). The live static/data file was
# rewritten by the Tier 3 apply, so reading it here would test the builder against post-apply ids.
FROZEN = ROOT / "tests" / "fixtures" / "phase_d" / "tier3_derived_pre_apply.json"
T2 = ["CS.AS", "SS.KA", "WS.GJ", "WS.MP", "SS.TS", "SS.AP", "WS.MH"]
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
    for st in T2:
        f = next(B.glob(f"??_{st}"))
        ev = {r["tehsil_id"]: r for r in csv.DictReader(open(f / f"{st}_tehsils_evidence.csv", encoding="utf-8"))}
        lg, label = collections.defaultdict(list), {}
        for r in csv.DictReader(gzip.open(f / f"{st}_lgd_villages.csv.gz", "rt", encoding="utf-8")):
            lg[r["subdistrict_code"]].append(r["village_name"])
            label[(r["subdistrict_name"], r["district_name"])] = r["subdistrict_code"]
        used, ds = set(), []
        for d in der[st]["districts"]:
            ts = []
            for t in d["tehsils"]:
                e = ev[t["id"]]
                names = []
                if e["villages_in_master"] == ">0":
                    code = e["lgd_code"]
                    if e["verdict"] == "VILLAGE CHECK":
                        ac = re.findall(r"AC: ([^(;]+) \(([^()=;]+)\)=\d+", e["note"])
                        code = label.get((ac[0][0].strip(), ac[0][1].strip())) if ac else None
                        names = list(dict.fromkeys(lg.get(code) or []))
                        names = names[:max(1, len(names) // 2)]
                    elif code and code not in used:
                        names = list(dict.fromkeys(lg.get(code) or []))
                    if e["verdict"].startswith("MERGE") or e["tehsil_id"] in twin_partners(ev):
                        names = list(dict.fromkeys(lg.get(e["lgd_code"]) or []))
                    used.add(code)
                    names = names or [f"{t['id']} village {i}" for i in range(3)]
                ts.append({"id": t["id"], "name": t["name"], "villages": names})
            ds.append({"id": d["id"], "name": d["name"], "tehsils": ts})
        states.append({"id": st, "name": der[st]["name"], "Districts": ds})
    S = {s["id"]: s for s in states}
    for st in T2:   # stand-in artefact: a matched tehsil sharing an LGD code with a twin pair would look like a copy
        f = next(B.glob(f"??_{st}"))
        ev = {r["tehsil_id"]: r for r in csv.DictReader(open(f / f"{st}_tehsils_evidence.csv", encoding="utf-8"))}
        tw = {x for r in ev.values() if r["verdict"].startswith("MERGE") for x in (r["tehsil_id"], r["target"].split()[0])}
        ts = [t for d in S[st]["Districts"] for t in d["tehsils"]]
        holders = collections.defaultdict(set)
        for t in ts:
            for n in set(t["villages"]):
                holders[n].add(t["id"])
        for t in ts:
            ns = set(t["villages"])
            if not ns or t["id"] in tw or ev[t["id"]]["kind"].startswith("assembly seat"):
                continue
            ov = collections.Counter(o for n in ns for o in holders[n] if o != t["id"])
            if ov and ov.most_common(1)[0][1] >= 0.9 * len(ns):
                t["villages"] = [f"{t['id']} own {i}" for i in range(3)]
    for st, n_copy, n_seat in (("SS.KA", 41, 31), ("SS.TS", 3, 0), ("SS.AP", 6, 0), ("WS.MH", 13, 0)):
        f = next(B.glob(f"??_{st}"))
        ev = {r["tehsil_id"]: r for r in csv.DictReader(open(f / f"{st}_tehsils_evidence.csv", encoding="utf-8"))}
        tw = {x for r in ev.values() if r["verdict"].startswith("MERGE") for x in (r["tehsil_id"], r["target"].split()[0])}
        ts = [t for d in S[st]["Districts"] for t in d["tehsils"]]
        seats = [t for t in ts if t["villages"] and ev[t["id"]]["kind"].startswith("assembly seat") and t["id"] not in tw]
        plain = [t for t in ts if t["villages"] and ev[t["id"]]["verdict"] in ("KEEP", "MOVE") and t["id"] not in tw
                 and not ev[t["id"]]["kind"].startswith("assembly seat")]
        big = [t for t in plain if len(t["villages"]) >= 6][:8]
        cp = [t for t in plain if t not in big][:n_copy]
        for t in seats[n_seat:]:   # seats that are not copies: own names
            t["villages"] = [f"{t['id']} own {i}" for i in range(3)]
        for n, t in enumerate(cp + seats[:n_seat]):
            z = big[n % len(big)]["villages"]
            t["villages"] = z[: max(1, len(z) // 2 - 1)]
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
    c.execute("INSERT INTO users VALUES (1,?,?)", (json.dumps({"district": {"id": "SS.AP.3"}, "tehsil": {"id": "SS.AP.3.E"}}),
                                                   json.dumps({"district": {"id": "WS.MH.1F"}, "tehsil": {"id": "WS.MH.1F.9"}})))
    c.commit()
    c.close()
    c = sqlite3.connect(D, isolation_level=None)
    lhc.ensure_table(c)
    lhc.record_retirement(c, retired_id="NS.RJ.6", surviving_id="NS.RJ.8", category="District", historical_name="Jaipur Rural",
                          historical_parent_id="NS.RJ", surviving_parent_id="NS.RJ", reason="earlier phase", evidence_ref="test",
                          approval_status="approved", approved_by="Tester", surviving_category="District")
    c.close()
    return M, D


def twin_partners(ev):
    return {r["target"].split()[0] for r in ev.values() if r["verdict"].startswith("MERGE") and r["target"]}


tmp = Path(tempfile.mkdtemp())
M, D = stand_in(tmp)
M0, D0 = tmp / "m0.json", tmp / "db0.db"
shutil.copy2(M, M0)
shutil.copy2(D, D0)
for st in T2:
    out = tmp / st
    b = subprocess.run([sys.executable, str(BUILD), "--state", st, str(M), str(D), str(out)], capture_output=True, text=True)
    check(f"{st}: builder exit 0", b.returncode == 0)
    if b.returncode:
        print(b.stdout[-2500:], b.stderr[-2500:])
        continue
    print("   " + (out / f"{st}_plan.txt").read_text(encoding="utf-8").splitlines()[0])
    r = subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(out / f"{st}_ops.csv")],
                       capture_output=True, text=True, cwd=ROOT)
    check(f"{st}: rehearsal ALL OPS DONE", r.returncode == 0 and "ALL OPS DONE" in r.stdout)
    if r.returncode:
        print(r.stdout[-2500:], r.stderr[-2500:])
    v = subprocess.run([sys.executable, str(VERIFY), "/tmp/qm_phaseC/master.json", "/tmp/qm_phaseC/copy.db",
                        str(out / f"{st}_ops.csv"), str(out / f"{st}_before.json")], capture_output=True, text=True, cwd=ROOT)
    check(f"{st}: verify PASS", v.returncode == 0 and "VERIFY: PASS" in v.stdout)
    if v.returncode:
        print(v.stdout[-3000:])
    shutil.copy2("/tmp/qm_phaseC/master.json", M)
    shutil.copy2("/tmp/qm_phaseC/copy.db", D)

ops = {st: list(csv.DictReader(open(tmp / st / f"{st}_ops.csv", encoding="utf-8"))) for st in T2 if (tmp / st / f"{st}_ops.csv").exists()}
into = {o["id"]: o["into"] for st in ops for o in ops[st] if o["op"] == "merge"}
moved = {o["id"]: o["parent"] for st in ops for o in ops[st] if o["op"] == "reparent"}
check("WS.MH.1B Mumbai North West -> Mumbai Suburban, WS.MH.1F Mumbai South -> Mumbai City",
      into.get("WS.MH.1B") == "WS.MH.35" and into.get("WS.MH.1F") == "WS.MH.34")
check("Goregaon WS.MH.1B.3 moves to Mumbai Suburban", moved.get("WS.MH.1B.3") == "WS.MH.35")
mum = ["WS.MH.1F." + x for x in "1 2 3 4 5 6 7 8 9 A B C D E F".split()]
check("all 15 Mumbai South units (11 localities + 4 seats) held and moved to Mumbai City, none merged",
      all(moved.get(i) == "WS.MH.34" for i in mum) and not set(mum) & set(into))
pairs = {"CS.AS.4.18": "CS.AS.4.14", "CS.AS.4.19": "CS.AS.4.15", "CS.AS.B.D": "CS.AS.4.11", "CS.AS.B.12": "CS.AS.4.D",
         "SS.TS.C.14": "SS.TS.9.A", "SS.AP.A.D": "SS.AP.3.E", "SS.AP.C.1": "SS.AP.8.5", "SS.AP.C.6": "SS.AP.6.21", "SS.AP.19.2B": "SS.AP.D.2A"}
check("9 same-name twins merge (lower id survives)", all(into.get(a) == b or into.get(b) == a for a, b in pairs.items()))
hand = {r["tehsil_id"] for st in T2 for r in csv.DictReader(open(next(B.glob(f"??_{st}")) / f"{st}_tehsils_evidence.csv", encoding="utf-8"))
        if r["verdict"] in ("HAND CHECK", "RETIRE-SEAT (target needs hand check)")}
check(f"no HAND CHECK unit or by-hand seat ({len(hand)}) is merged", not hand & set(into))
byhand = collections.Counter(st for st in T2 for r in csv.DictReader(open(next(B.glob(f"??_{st}")) / f"{st}_tehsils_evidence.csv", encoding="utf-8"))
                             if r["verdict"] == "RETIRE-SEAT (target needs hand check)")
check(f"by-hand seats KA 13, GJ 9, MP 12, MH 9 ({dict(byhand)})", byhand == {"SS.KA": 13, "WS.GJ": 9, "WS.MP": 12, "WS.MH": 9})
check("no village merges in Tier 3", not any(o["category"] == "Village" for st in ops for o in ops[st]))

# gates
m = json.loads(M0.read_text(encoding="utf-8"))
tz = {s["id"]: s for s in m["Continents"][0]["Countries"][0]["Zones"][0]["States"]}
M2 = tmp / "m2.json"
ap = [t for d in tz["SS.AP"]["Districts"] for t in d["tehsils"]]
evap = {r["tehsil_id"]: r for r in csv.DictReader(open(next(B.glob("??_SS.AP")) / "SS.AP_tehsils_evidence.csv", encoding="utf-8"))}
plain = [t for t in ap if t["villages"] and evap[t["id"]]["verdict"] in ("KEEP", "MOVE") and len(t["villages"]) >= 6]
plain[-1]["villages"] = plain[-2]["villages"][:2]
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "SS.AP", str(M2), str(D0), str(tmp / "g1")], capture_output=True, text=True)
check("SS.AP stops when the non-seat copies are not 6", b.returncode == 2 and "owner reviewed 6" in b.stdout)
m = json.loads(M0.read_text(encoding="utf-8"))
tz = {s["id"]: s for s in m["Continents"][0]["Countries"][0]["Zones"][0]["States"]}
next(t for d in tz["CS.AS"]["Districts"] for t in d["tehsils"] if t["id"] == "CS.AS.4.14")["name"] = "Kalaigaon Town"
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "CS.AS", str(M2), str(D0), str(tmp / "g2")], capture_output=True, text=True)
check("CS.AS stops when a listed same-name twin is not same-name in the master", b.returncode == 2 and "same-name twin" in b.stdout)
tz["WS.GJ"]["Districts"][0]["tehsils"].pop()
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "WS.GJ", str(M2), str(D0), str(tmp / "g3")], capture_output=True, text=True)
check("stops when the master differs from the evidence", b.returncode == 2 and "differ from the evidence" in b.stdout)

print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
sys.exit(1 if fails else 0)
