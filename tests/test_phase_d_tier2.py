"""Phase D Tier 2 (2026-12-19): build_tier2_ops.py -> run_phase_c.py rehearsal -> verify_phase_d.py for the
13 Tier 2 states back to back, on a stand-in master made from the derived file and the batch evidence.
Stand-in villages: a matched tehsil gets the LGD names of its sub-district (one holder per sub-district, so no
accidental copies); a VILLAGE CHECK unit gets the LGD names of the first sub-district in its assembly-seat note
(so rule F4 runs), else placeholder names (no LGD candidate -> HOLD); Jharkhand gets 12 non-seat copies.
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
BUILD = B / "build_tier2_ops.py"
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
VERIFY = ROOT / "india-geo-audit" / "phaseD" / "verify_phase_d.py"
# Frozen pre-apply snapshot of the derived file (Tier 2 states only). The live static/data file was
# rewritten by the Tier 2 apply, so reading it here would test the builder against post-apply ids.
FROZEN = ROOT / "tests" / "fixtures" / "phase_d" / "tier2_derived_pre_apply.json"
T2 = ["NS.HP", "NS.UT", "NS.PB", "SS.KL", "CS.TR", "CS.MI", "CS.ME", "CS.MN", "CS.NL", "CS.AR", "CS.JK", "ES.JH", "WS.CT"]
fails = []
KL51 = ("1.1 1.2 1.3 1.6 2.1 2.4 2.5 3.1 3.3 3.4 3.6 4.5 4.6 5.1 6.1 6.3 7.1 7.3 8.1 8.3 8.7 9.3 9.4 9.6 A.1 A.4 B.2 B.3 B.6 B.7 "
        "C.3 C.4 D.4 D.6 E.1 E.4 E.6 F.7 10.4 10.6 11.2 11.4 11.7 12.2 12.5 13.1 13.3 13.4 13.7 14.3 14.7").split()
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
                    names = names or [f"{t['name']} village {i}" for i in range(3)]
                ts.append({"id": t["id"], "name": t["name"], "villages": names})
            ds.append({"id": d["id"], "name": d["name"], "tehsils": ts})
        states.append({"id": st, "name": der[st]["name"], "Districts": ds})
    S = {s["id"]: s for s in states}
    jh = [t for d in S["ES.JH"]["Districts"] for t in d["tehsils"]]
    evj = {r["tehsil_id"]: r for r in csv.DictReader(open(next(B.glob("??_ES.JH")) / "ES.JH_tehsils_evidence.csv", encoding="utf-8"))}
    src = [t for t in jh if t["villages"] and evj[t["id"]]["verdict"] in ("KEEP", "MOVE")]
    for i in range(6):   # 6 mutual pairs = 12 non-seat copies, counted as the village check counts them
        src[2 * i + 1]["villages"] = list(src[2 * i]["villages"])
    kl_list = [f"SS.KL.{i}" for i in KL51]   # Kerala: the owner's 51 non-seat copies, each a subset of a non-listed tehsil
    kl = {t["id"]: t for d in S["SS.KL"]["Districts"] for t in d["tehsils"]}
    big = [t for i, t in kl.items() if i not in kl_list and len(t["villages"]) >= 4]
    for n, i in enumerate(kl_list):
        z = big[n % len(big)]["villages"]
        kl[i]["villages"] = z[: max(1, len(z) // 2 - 1)]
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
    c.execute("INSERT INTO users VALUES (1,?,?)", (json.dumps({"district": {"id": "CS.NL.1"}, "tehsil": {"id": "CS.NL.1.5"}}),
                                                   json.dumps({"district": {"id": "WS.CT.A"}, "tehsil": {"id": "WS.CT.A.7"}})))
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
for a, b in (("CS.NL.1", "CS.NL.5"), ("CS.AR.1", "CS.AR.15"), ("CS.AR.2", "CS.AR.8"), ("CS.TR.1", "CS.TR.A"), ("CS.TR.2", "CS.TR.6"),
             ("CS.MN.2", "CS.MN.6"), ("CS.MN.1", "CS.MN.7"), ("CS.ME.1", "CS.ME.5"), ("CS.ME.2", "CS.ME.C"), ("CS.MI.1", "CS.MI.2"),
             ("SS.KL.F", "SS.KL.11"), ("CS.JK.3", "CS.JK.6")):
    check(f"district {a} retires into {b}", into.get(a) == b)
ct = ops.get("WS.CT", [])
check("WS.CT: Sarguja WS.CT.A kept (no merge, no WS.CT.22 add), Surajpur + Balrampur added",
      "WS.CT.A" not in into and not any(o["id"] == "WS.CT.22" for o in ct)
      and {"WS.CT.21", "WS.CT.E"} <= {o["id"] for o in ct if o["op"] == "add"})
check("WS.CT: Ambikapur WS.CT.A.7 stays in WS.CT.A; Surajpur WS.CT.A.12 moves to WS.CT.21",
      "WS.CT.A.7" not in moved and moved.get("WS.CT.A.12") == "WS.CT.21")
check("NS.PB: Firozpur City/Rural held (no merge), move out of retiring NS.PB.A",
      "NS.PB.A.1" not in into and "NS.PB.A.2" not in into and moved.get("NS.PB.A.2") == "NS.PB.10")
check("NS.PB: Bathinda twins both held; Ludhiana South 8.2 -> 8.1", "NS.PB.B.4" not in into and "NS.PB.B.3" not in into
      and into.get("NS.PB.8.2") == "NS.PB.8.1")
hand = {r["tehsil_id"] for st in T2 for r in csv.DictReader(open(next(B.glob(f"??_{st}")) / f"{st}_tehsils_evidence.csv", encoding="utf-8"))
        if r["verdict"] in ("HAND CHECK", "RETIRE-SEAT (target needs hand check)")}
check(f"no HAND CHECK unit or by-hand seat ({len(hand)}) is merged", not hand & set(into))
check("by-hand seats are 35", sum(1 for st in T2 for r in csv.DictReader(open(next(B.glob(f"??_{st}")) / f"{st}_tehsils_evidence.csv", encoding="utf-8"))
                                  if r["verdict"] == "RETIRE-SEAT (target needs hand check)") == 35)
check("no village merges in Tier 2", not any(o["category"] == "Village" for st in ops for o in ops[st]))
f4 = [o for st in ops for o in ops[st] if "rule F4" in o["reason"]]
check(f"rule F4 merged some VILLAGE CHECK units in the stand-in ({len(f4)})", len(f4) > 0)

kl_ops = {o["id"] for o in ops.get("SS.KL", [])}
kl_moves = {o["id"]: o["parent"] for o in ops.get("SS.KL", []) if o["op"] == "reparent"}
kl_ret = {"SS.KL.3", "SS.KL.7", "SS.KL.9", "SS.KL.B", "SS.KL.F", "SS.KL.13"}
check("SS.KL: the 51 copies are never merged; only those in a retiring district move (held-move)",
      not any(f"SS.KL.{i}" in into for i in KL51)
      and all((f"SS.KL.{i}" in kl_moves) == (f"SS.KL.{i}".rsplit(".", 1)[0] in kl_ret) for i in KL51))
check("SS.KL: no F4 merge into one of the 51", not any(into.get(o["id"]) in {f"SS.KL.{i}" for i in KL51}
                                                        for o in ops.get("SS.KL", []) if "rule F4" in o["reason"]))

# gates
m = json.loads(M0.read_text(encoding="utf-8"))
tz = {s["id"]: s for s in m["Continents"][0]["Countries"][0]["Zones"][0]["States"]}
M2 = tmp / "m2.json"
jt = [t for d in tz["ES.JH"]["Districts"] for t in d["tehsils"]]
cp = next(t for t in jt if t["villages"] and t["id"] in {"ES.JH.2.1", "ES.JH.2.2", "ES.JH.2.3", "ES.JH.2.4", "ES.JH.2.5", "ES.JH.2.6"} | {t2["id"] for t2 in jt})
saved = cp["villages"]
cp["villages"] = [{"id": cp["id"] + ".1", "name": "unique gate village"}]
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "ES.JH", str(M2), str(D0), str(tmp / "g1")], capture_output=True, text=True)
check("ES.JH stops when the non-seat copies are not 12", b.returncode == 2 and "owner reviewed 12" in b.stdout)
cp["villages"] = saved
hp = [t for d in tz["NS.HP"]["Districts"] for t in d["tehsils"]]
e = next(t for t in hp if not t["villages"])
e["villages"] = [{"id": e["id"] + ".1", "name": "stray"}]
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "NS.HP", str(M2), str(D0), str(tmp / "g2")], capture_output=True, text=True)
check("stops when a tehsil's villages differ from the evidence (empty vs populated)", b.returncode == 2 and "evidence says villages" in b.stdout)
e["villages"] = []
tz["CS.MI"]["Districts"][0]["tehsils"].pop()
M2.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
b = subprocess.run([sys.executable, str(BUILD), "--state", "CS.MI", str(M2), str(D0), str(tmp / "g3")], capture_output=True, text=True)
check("stops when the master differs from the evidence", b.returncode == 2 and "differ from the evidence" in b.stdout)

print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
sys.exit(1 if fails else 0)
