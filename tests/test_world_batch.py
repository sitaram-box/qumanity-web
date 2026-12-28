"""`scripts/edit_master_location.py world-batch` (scripts/world_zones_splice.py), plan "Zones and
states for every country" (owner approved G0-G8, 28 Dec 2026).

On small synthetic masters in both formats the tool meets (the Mac's compact one-line file and
production's pretty-printed file):
  1. the dry run writes nothing; the result adds exactly the Zones and nothing else;
  2. India's and every neighbour's bytes are unchanged; bytes outside the changed countries too;
  3. apply writes a backup, a log and the new file; a second run says "already done";
  4. refusals: a country of the 10, an ID already in the master, an ID in location_id_history,
     different Zones already there, a country listed twice, apply without --approved-by.

Standalone script, PASS/FAIL printing, exit 1 on failure. Run: python3 tests/test_world_batch.py
"""
from __future__ import annotations

import copy
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import world_zones_splice as wzs  # noqa: E402

FAILS = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


MASTER = {"name": "Earth", "id": "O", "Continents": [
    {"name": "Asia", "id": "O_AS", "code": "AS", "country_count": 3, "Countries": [
        {"name": "India", "id": "O_AS_IND", "code": "IND", "Zones": [
            {"name": "East India", "id": "IND/ES", "States": [{"name": "Odisha", "id": "ES.OR", "Districts": [
                {"name": "Puri", "id": "ES.OR.D", "tehsils": []}]}]}]},
        {"name": "Nepal", "id": "O_AS_NPL", "code": "NPL", "Zones": [
            {"name": "Nepal", "id": "NPL/NP", "States": [{"name": "Bagmati Province", "id": "NP.BA", "Districts": []}]}]},
        {"name": "Japan", "id": "O_AS_JPN", "code": "JPN"}]},
    {"name": "Europe", "id": "O_EU", "code": "EU", "country_count": 2, "Countries": [
        {"name": "Germany", "id": "O_EU_DEU", "code": "DEU"},
        {"name": "España [test]", "id": "O_EU_ESP", "code": "ESP", "note": "brackets { } [ ] in a string"}]}]}

OPS = {"format": wzs.OPS_FORMAT, "version": 1, "countries": [
    {"id": "O_EU_DEU", "zones": [{"id": "DEU/S", "name": "South Germany", "states": [{"id": "DEU.BY", "name": "Bavaria"}]},
                                  {"id": "DEU/N", "name": "North Germany", "states": [{"id": "DEU.HH", "name": "Hamburg"}]}]},
    {"id": "O_EU_ESP", "zones": [{"id": "ESP/S", "name": "South Spain", "states": [{"id": "ESP.AN", "name": "Andalucía"}]}]},
    {"id": "O_AS_JPN", "zones": [{"id": "JPN/E", "name": "East Japan", "states": [{"id": "JPN.13", "name": "Tokyo"}]}]}]}

tmp = Path(tempfile.mkdtemp())
FORMATS = {
    "compact (Mac)": json.dumps(MASTER, ensure_ascii=False),
    "pretty (production)": json.dumps(MASTER, indent=2, ensure_ascii=False),
    "pretty, ASCII escapes": json.dumps(MASTER, indent=4, ensure_ascii=True),
}

for label, text in FORMATS.items():
    print(f"\n{label}")
    p = wzs.plan(text, OPS)
    check("plan is ok", p["ok"])
    if not p["ok"]:
        print("   ", p["blockers"])
        continue
    new = json.loads(p["new_text"])
    want = copy.deepcopy(MASTER)
    for cont in want["Continents"]:
        for c in cont["Countries"]:
            for oc in OPS["countries"]:
                if oc["id"] == c["id"]:
                    c["Zones"] = [{"name": z["name"], "id": z["id"], "States": z["states"]} for z in oc["zones"]]
    check("result = old master + exactly the Zones", new == want)
    check("India and Nepal bytes unchanged", p["protected"]["O_AS_IND"][1] and p["protected"]["O_AS_NPL"][1])
    old_spans, new_spans = wzs.country_spans(text), wzs.country_spans(p["new_text"])
    first_change = min(s for cid in ("O_AS_JPN", "O_EU_DEU", "O_EU_ESP") for s, _ in old_spans[cid])
    check("every byte before the first changed country is identical", p["new_text"][:first_change] == text[:first_change])
    tail_old = text[old_spans["O_EU_ESP"][0][1]:]
    tail_new = p["new_text"][new_spans["O_EU_ESP"][0][1]:]
    check("every byte after the last changed country is identical", tail_old == tail_new)
    check("counts: 3 countries, 4 zones, 4 states", (len(p["todo"]), p["zones"], p["states"]) == (3, 4, 4))

print("\nApply through edit_master_location.py (compact master)")
master = tmp / "Qumanity_Master.json"
master.write_text(FORMATS["compact (Mac)"], encoding="utf-8")
ops_path = tmp / "ops.json"
ops_path.write_text(json.dumps(OPS), encoding="utf-8")
db = tmp / "empty.db"
sqlite3.connect(db).close()
before = master.read_bytes()


def run(*extra):
    env = dict(os.environ, QM_DB_PATH=str(db))
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "edit_master_location.py"), "world-batch",
                           "--master", str(master), "--ops", str(ops_path), "--db-path", str(db), *extra],
                          capture_output=True, text=True, env=env)


r = run()
check("dry run exits 0 and writes nothing", r.returncode == 0 and master.read_bytes() == before)
check("dry run prints India UNCHANGED", "O_AS_IND: bytes UNCHANGED" in r.stdout)
r = run("--apply")
check("--apply without --approved-by is refused, nothing written", r.returncode != 0 and master.read_bytes() == before)
r = run("--apply", "--approved-by", "owner", "--evidence", "test")
check("--apply with approval writes", r.returncode == 0 and master.read_bytes() != before)
check("a backup equal to the old file is next to it",
      any(b.read_bytes() == before for b in tmp.glob("Qumanity_Master.before_world_zones_*.json")))
check("a log is written", any(tmp.glob("Qumanity_Master.world_zones_*.log")))
r = run()
check("a second run finds everything already done", r.returncode == 0 and "already done: 3" in r.stdout)

print("\nRefusals")
text = FORMATS["pretty (production)"]
bad = copy.deepcopy(OPS)
bad["countries"].append({"id": "O_AS_NPL", "zones": [{"id": "NPL/N", "name": "North Nepal", "states": [{"id": "NPL.1", "name": "x"}]}]})
check("a country of the 10 is refused", not wzs.plan(text, bad)["ok"])
bad = copy.deepcopy(OPS)
bad["countries"][0]["zones"][0]["states"][0]["id"] = "ES.OR"
check("an ID already in the master is refused", not wzs.plan(text, bad)["ok"])
bad = copy.deepcopy(OPS)
bad["countries"][0]["zones"][0]["states"].append({"id": "DEU.HH", "name": "again"})
check("an ID twice in the ops is refused", not wzs.plan(text, bad)["ok"])
hist = tmp / "hist.db"
conn = sqlite3.connect(hist)
conn.execute("CREATE TABLE location_id_history (retired_id TEXT, survivor_id TEXT)")
conn.execute("INSERT INTO location_id_history VALUES ('DEU.BY', 'X')")
conn.commit()
conn.close()
check("an ID in location_id_history is refused", not wzs.plan(text, OPS, hist)["ok"])
other = copy.deepcopy(MASTER)
other["Continents"][1]["Countries"][0]["Zones"] = [{"name": "Old", "id": "DEU/X", "States": []}]
check("different Zones already there are refused", not wzs.plan(json.dumps(other, indent=2), OPS)["ok"])
twice = copy.deepcopy(MASTER)
twice["Continents"][0]["Countries"].append({"name": "Germany", "id": "O_EU_DEU", "code": "DEU"})
check("a country found twice is refused", not wzs.plan(json.dumps(twice, indent=2), OPS)["ok"])
check("a wrong ops format is refused", not wzs.plan(text, {"countries": []})["ok"])

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks PASSED.")
