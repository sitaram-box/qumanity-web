"""scripts/rebuild_india_derived.py: the master-vs-derived equality check and the narrow rewrite of
the India part of the two derived files (2026-12-15). Works on temp copies; the repo's files are
never written. Run: python3 tests/test_rebuild_india_derived.py
"""
import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import rebuild_india_derived as r  # noqa: E402

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


tmp = Path(tempfile.mkdtemp())
for f in r.FILES:
    shutil.copy2(f, tmp / f.name)
r.FILES = tuple(tmp / f.name for f in r.FILES)
r.ROOT = tmp
india = json.loads(r.FILES[0].read_text())["states"]
sub_before = json.loads(r.FILES[1].read_text())["states"]

# a master shaped like today's derived data (zones do not matter to the files)
master = {"Continents": [{"name": "Asia", "Countries": [{"name": "India", "Zones": [{"States": [
    {"id": s["id"], "name": s["name"], "Districts": [
        {"id": d["id"], "name": d["name"], "tehsils": [{"id": t["id"], "name": t["name"], "villages": []}
                                                        for t in d["tehsils"]]} for d in s["districts"]]}
    for s in india.values()]}]}]}]}
want = r.india_states_from_master(master)
check("today: derived files agree with a master built from them", r.check(want) == 0)

# Phase B-style edit: retire one Delhi tehsil (as Tri Nagar CS.DL.7.14 was merged into CS.DL.7.4).
# CS.DL.7.14 itself is gone from today's files since Phase B, so the tehsil is picked from today's data:
# the last tehsil of the first Delhi district that has two or more (geography applies cannot break this).
m2 = copy.deepcopy(master)
dl = next(s for s in m2["Continents"][0]["Countries"][0]["Zones"][0]["States"] if s["id"] == "CS.DL")
d7 = next(d for d in dl["Districts"] if len(d["tehsils"]) >= 2)
RETIRED = d7["tehsils"][-1]["id"]
check(f"the tehsil to retire ({RETIRED}) is in both of today's files",
      all(any(t["id"] == RETIRED for d in f["CS.DL"]["districts"] for t in d["tehsils"]) for f in (india, sub_before)))
d7["tehsils"] = [t for t in d7["tehsils"] if t["id"] != RETIRED]
want2 = r.india_states_from_master(m2)
print("  --- check after the merge (before rewriting) ---")
n = r.check(want2)
check("check finds exactly the retired tehsil in each file", n == 2)

sys.argv = ["x", "--master", str(tmp / "m2.json"), "--apply"]
(tmp / "m2.json").write_text(json.dumps(m2))
check("--apply rewrites and the re-check passes", r.main() == 0)
after_india = json.loads(r.FILES[0].read_text())["states"]
after_sub = json.loads(r.FILES[1].read_text())["states"]
check(f"{RETIRED} gone from both files", all(t["id"] != RETIRED for f in (after_india, after_sub)
                                            for d in f["CS.DL"]["districts"] for t in d["tehsils"]))
check("other countries untouched in subcontinent_districts.json",
      {k: v for k, v in after_sub.items() if k not in india} == {k: v for k, v in sub_before.items() if k not in india})
check("state key order kept", list(after_sub) == list(sub_before) and list(after_india) == list(india))
check("a backup of each file was written", len(list(tmp.glob("*.before_rebuild_india_derived_*"))) == 2)
check("the repo's own files were not touched",
      json.loads((ROOT / "static/data/india_districts_tehsils.json").read_text())["states"] == india)
print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
