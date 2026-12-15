"""Read-only: for each of the 68 confirmed Panipat Rural (NS.HR.I.2) village moves, check the
real master for a village of the same name already under the target tehsil -- the same
punctuation-blind check `edit_master_location.py reparent --category Village` refuses on. Also
flags a village under the target that has the LGD spelling (a likely duplicate the tool would
NOT catch). Opens the master read-only and writes nothing.

Usage, from the repo folder:
  python3 india-geo-audit/phaseB/check_panipat_68_clashes.py ~/Desktop/0_Earth/Qumanity_Master.json
"""
import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
loose = lambda n: re.sub(r"[^0-9a-z]", "", (n or "").lower())  # noqa: E731

master = json.loads(Path(sys.argv[1]).expanduser().read_text(encoding="utf-8"))
asia = next(c for c in master["Continents"] if c["name"] == "Asia")
india = next(c for c in asia["Countries"] if c.get("name") == "India")
tehsils = {t["id"]: t for z in india["Zones"] for s in z["States"] for d in s.get("Districts") or []
           for t in d.get("tehsils") or []}
src = tehsils.get("NS.HR.I.2")
src_ids = {v["id"] for v in (src or {}).get("villages") or []}
rows = list(csv.DictReader(open(HERE / "panipat_rural_68_moves.csv", encoding="utf-8")))
block = warn = missing_target = not_in_source = 0
print(f"NS.HR.I.2 in master: {'yes, %d villages' % len(src_ids) if src else 'NOT FOUND'}")
for r in rows:
    t = tehsils.get(r["target_tehsil"])
    if r["village_id"] not in src_ids:
        not_in_source += 1
        print(f"NOT UNDER NS.HR.I.2  {r['village_id']} {r['our_name']}")
    if t is None:
        missing_target += 1
        continue
    have = {loose(v.get("name")): v["id"] for v in t.get("villages") or [] if v["id"] != r["village_id"]}
    if loose(r["our_name"]) in have:
        block += 1
        print(f"BLOCK  {r['village_id']} {r['our_name']!r}: same name already under {r['target_tehsil']} "
              f"({have[loose(r['our_name'])]})")
    elif loose(r["lgd_name"]) in have:
        warn += 1
        print(f"WARN   {r['village_id']} {r['our_name']!r}: LGD spelling {r['lgd_name']!r} already under "
              f"{r['target_tehsil']} ({have[loose(r['lgd_name'])]}) -- likely the same village")
targets = sorted({r["target_tehsil"] for r in rows})
print(f"targets: " + ", ".join(f"{x} {'present' if x in tehsils else 'NOT YET IN MASTER'}" for x in targets))
print(f"checked {len(rows)}: block={block} warn={warn} target-missing={missing_target} not-under-NS.HR.I.2={not_in_source}")
