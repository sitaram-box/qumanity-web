"""Read-only evidence for the Panipat Rural village moves (owner's points 2a, 2b, 2c, 2026-12-15).
Usage, from the repo folder:
  python3 india-geo-audit/phaseB/panipat_village_evidence.py ~/Desktop/0_Earth/Qumanity_Master.json
Writes nothing except /tmp/qm_panipat_evidence.csv (a copy of what it prints).

2a  For each of the 42 Panipat-bound villages (NS.HR.3.6.x), finds the same-name village already
    under Panipat NS.HR.I.1 (the clash) and looks BOTH names up in LGD's Panipat sub-district (375).
    Verdict MERGE only when both resolve to the same single LGD village code; otherwise DECIDE.
2b  For each of the 26 Matlauda-bound villages, lists every OTHER village in our master, in any
    tehsil of Panipat, Karnal, Sonipat or Jind (Israna NS.HR.3.8 included), with the same name or
    the LGD spelling -- a possible duplicate to settle before Phase C moves it.
2c  Matlauda NS.HR.I.5 does not exist yet, so a same-name clash there cannot be checked; instead
    each Matlauda-bound village is checked against LGD's own Matlauda list (exactly one LGD village
    of that name = no internal duplicate) and the tehsils that could not be checked are named.
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
loose = lambda n: re.sub(r"[^0-9a-z]", "", re.sub(r"\(.*?\)", "", (n or "").lower()))  # noqa: E731

master = json.loads(Path(sys.argv[1]).expanduser().read_text(encoding="utf-8"))
india = next(c for a in master["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c["name"] == "India")
haryana = next(s for z in india["Zones"] for s in z["States"] if s["id"] == "NS.HR")
tehsil_of, name_of, tehsil_name, district_of = {}, {}, {}, {}
for d in haryana.get("Districts") or []:
    for t in d.get("tehsils") or []:
        tehsil_name[t["id"]] = t["name"]
        district_of[t["id"]] = (d["id"], d["name"])
        for v in t.get("villages") or []:
            tehsil_of[v["id"]], name_of[v["id"]] = t["id"], v["name"]
lgd = list(csv.DictReader(open(HERE / "lgd_villages_panipat_karnal_sonipat_jind.csv", encoding="utf-8")))
lgd_by_sd = defaultdict(lambda: defaultdict(list))
for r in lgd:
    lgd_by_sd[r["subdistrict_name"]][loose(r["village_name"])].append(r["village_code"])
moves = list(csv.DictReader(open(HERE / "panipat_rural_68_moves.csv", encoding="utf-8")))
out = []

print("== 2a: the 42 Panipat-bound villages vs their same-name village under NS.HR.I.1")
merge = decide = 0
for m in [x for x in moves if x["target_tehsil"] == "NS.HR.I.1"]:
    under_target = [vid for vid, t in tehsil_of.items() if t == "NS.HR.I.1" and vid != m["village_id"]
                    and loose(name_of[vid]) in (loose(m["our_name"]), loose(m["lgd_name"]))]
    twin = next((v for v in under_target if v.split(".")[-1] == m["village_id"].split(".")[-1]), None) or \
        (under_target[0] if under_target else None)
    codes_lgd_name = lgd_by_sd["Panipat"].get(loose(m["lgd_name"]), [])
    twin_codes = lgd_by_sd["Panipat"].get(loose(name_of[twin]), []) if twin else []
    if twin and not twin_codes:  # our spelling of the twin is not LGD's: same row's LGD spelling applies
        twin_codes = codes_lgd_name if loose(name_of[twin]) == loose(m["our_name"]) else []
    one = len(codes_lgd_name) == 1 and twin_codes == codes_lgd_name and codes_lgd_name[0] == m["lgd_code"]
    verdict = "MERGE" if twin and one else "DECIDE"
    merge += verdict == "MERGE"
    decide += verdict == "DECIDE"
    line = (f"  {verdict:6} {m['village_id']} {m['our_name']!r} LGD {m['lgd_code']}  ||  twin "
            f"{twin or '(none)'} {name_of.get(twin, '')!r} LGD {','.join(twin_codes) or '-'}  "
            f"(LGD villages of that name in Panipat sub-district: {len(codes_lgd_name)})")
    print(line)
    out.append(["2a", verdict, m["village_id"], m["our_name"], m["lgd_code"], twin or "", name_of.get(twin, ""),
                ",".join(twin_codes), len(codes_lgd_name)])
print(f"  -> MERGE {merge} (retire NS.HR.3.6.x into its twin, crosswalk row, twin id unchanged), DECIDE {decide}")

print("\n== 2b: the 26 Matlauda-bound villages vs every other village in Panipat/Karnal/Sonipat/Jind")
wanted = {"NS.HR.I", "NS.HR.3"} | {d for d, n in district_of.values() if n in ("Panipat", "Karnal", "Sonipat", "Jind")}
dups = 0
for m in [x for x in moves if x["target_tehsil"] == "NS.HR.I.5"]:
    keys = {loose(m["our_name"]), loose(m["lgd_name"])}
    hits = [vid for vid, t in tehsil_of.items() if vid != m["village_id"] and district_of[t][0] in wanted
            and loose(name_of[vid]) in keys]
    n_lgd = len(lgd_by_sd["Matlauda"].get(loose(m["lgd_name"]), []))
    if hits:
        dups += 1
        for h in hits:
            print(f"  DUP?   {m['village_id']} {m['our_name']!r} (LGD {m['lgd_code']}) = {h} {name_of[h]!r} under "
                  f"{tehsil_of[h]} {tehsil_name[tehsil_of[h]]!r} ({district_of[tehsil_of[h]][1]})")
            out.append(["2b", "DUP?", m["village_id"], m["our_name"], m["lgd_code"], h, name_of[h], tehsil_of[h], n_lgd])
    else:
        print(f"  clear  {m['village_id']} {m['our_name']!r} (LGD {m['lgd_code']}; LGD Matlauda villages of that name: {n_lgd})")
        out.append(["2b", "clear", m["village_id"], m["our_name"], m["lgd_code"], "", "", "", n_lgd])
print(f"  -> {dups} of 26 have a possible duplicate elsewhere")

print("\n== 2c: not checkable in the master today")
for tid, label in (("NS.HR.I.5", "Matlauda"), ("NS.HR.I.3", "Bapoli")):
    print(f"  {tid} {label}: {'present' if tid in tehsil_name else 'NOT IN MASTER (created in Phase C step a); clash check runs again then'}")
with open("/tmp/qm_panipat_evidence.csv", "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([["part", "verdict", "village_id", "our_name", "lgd_code", "other_id", "other_name",
                              "other_lgd_or_tehsil", "lgd_count"]] + out)
print("\nSaved /tmp/qm_panipat_evidence.csv")
