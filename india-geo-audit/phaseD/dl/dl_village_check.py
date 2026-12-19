"""Delhi village check (Phase D evidence, 2026-12-18; same method as the rj/tn/up/or/br/wb village checks). READ-ONLY: reads the master and two CSVs
in this folder; writes only report files under [out dir] (default /tmp/qm_dl_check). No database.

  python3 india-geo-audit/phaseD/dl/dl_village_check.py <master.json> [out dir]

Inputs (this folder):
  dl_tehsils_evidence.csv     tehsil table (verdict + LGD sub-district per tehsil)
  lgd_dl_villages.csv  LGD village list for Delhi (dump of 2026-12-08, 353 rows)

For every Delhi tehsil in the master that holds villages, each village name is looked up in LGD
(normalize: NFKC, lowercase, non letters/digits -> space, spaces collapsed):
  HOME       found in the tehsil's own LGD sub-district
  ELSEWHERE  not in its own sub-district, found in exactly one other Delhi sub-district
             (if several, the one in the same LGD district is taken; otherwise AMBIGUOUS)
  AMBIGUOUS  found in several other sub-districts, none decidable
  SPACING    found only when spaces are ignored too (reported, never decides)
  NOT_IN_LGD not found
Every VILLAGE CHECK tehsil (names LGD does not have, seats with villages) is scored against the LGD
sub-districts its village names are found in (top 3, villages found per candidate); its HOME is the best one.
The spelling twins: same-name villages in both tehsils, and whether LGD has one village or two.

Seats: every tehsil the evidence calls an assembly seat is classified for the owner:
  EMPTY       no villages (retires into its target in Phase D)
  DUPLICATE   its village names are (almost) all also in ONE other tehsil (>= 90% of its names): a copy
  OWN         holds villages that are not a copy of another tehsil (case by case)
The same copy test is run for every other tehsil that holds villages (reported only when it is a copy).

Delhi: the 32 seats marked BLOCKED (Table III) are skipped and only counted. Most Delhi 'villages' in the
master are urban colonies, which are not LGD revenue villages, so NOT_IN_LGD is expected to be high.

Outputs: summary.txt (also printed), villages.csv (one row per village), twins.csv, seats.csv.
"""
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = "CS.DL"


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s)
    return re.sub(r"\s+", " ", s).strip()


def state_tehsils(master_path):
    m = json.loads(Path(master_path).read_text(encoding="utf-8"))
    india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    for z in india.get("Zones") or []:
        for s in z.get("States") or []:
            if s["id"] == STATE:
                for d in s.get("Districts") or []:
                    for t in d.get("tehsils") or []:
                        yield d, t


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    out = Path(argv[1] if len(argv) > 1 else "/tmp/qm_dl_check")
    out.mkdir(parents=True, exist_ok=True)
    lgd = list(csv.DictReader(open(HERE / "lgd_dl_villages.csv", encoding="utf-8")))
    ev = {r["tehsil_id"]: r for r in csv.DictReader(open(HERE / "dl_tehsils_evidence.csv", encoding="utf-8"))}
    sub_name = {r["subdistrict_code"]: (r["subdistrict_name"], r["district_name"]) for r in lgd}
    by_sub = defaultdict(lambda: defaultdict(list))        # sub code -> norm name -> [lgd rows]
    by_name = defaultdict(list)                            # norm name -> [lgd rows]
    by_sq = defaultdict(list)
    for r in lgd:
        k = norm(r["village_name"])
        by_sub[r["subdistrict_code"]][k].append(r)
        by_name[k].append(r)
        by_sq[k.replace(" ", "")].append(r)
    subs_by_label = {(n, d): c for c, (n, d) in sub_name.items()}
    ours_of = defaultdict(list)                            # LGD sub-district code -> our tehsils matched to it
    for r in ev.values():
        if r.get("lgd_code"):
            ours_of[r["lgd_code"]].append(r["tehsil_id"])

    lines, vrows, per_tehsil = [], [], []
    say = lambda s="": (print(s), lines.append(s))  # noqa: E731
    say(f"Delhi village check, master {argv[0]}")
    tehsils = list(state_tehsils(argv[0]))
    say(f"master: {len(tehsils)} tehsils, {sum(len(t.get('villages') or []) for _, t in tehsils)} villages; "
        f"LGD: {len(lgd)} villages in {len(sub_name)} sub-districts")
    missing_ev = [t["id"] for _, t in tehsils if t["id"] not in ev]
    if missing_ev:
        say(f"WARNING: tehsils not in the evidence table: {missing_ev}")
    sample = next((t["villages"][0] for _, t in tehsils if t.get("villages")), {})
    say(f"village record keys in the master: {sorted(sample)}")
    totals = Counter()
    twin_names = {}
    amb_scores = {}
    elsewhere_to = Counter()
    blocked = []
    for d, t in tehsils:
        vs = t.get("villages") or []
        e = ev.get(t["id"], {})
        if e.get("verdict", "").startswith("BLOCKED"):
            blocked.append((t["id"], t["name"], d["id"], len(vs)))
            continue
        if not vs:
            continue
        home = e.get("lgd_code") or ""
        cands = []
        if e.get("verdict") == "VILLAGE CHECK":
            for part in re.findall(r"([^/]+?) \(([^,]+), \d+ villages\)", e.get("note", "")):
                c = subs_by_label.get((part[0].strip().replace("AMBIGUOUS: ", ""), part[1].strip()))
                if c:
                    cands.append(c)
            if not cands:  # no candidates named in the evidence: score every sub-district the names are found in
                hits = Counter(s for v in vs for s in {r["subdistrict_code"] for r in by_name.get(norm(v.get("name")), [])})
                cands = [c for c, _ in hits.most_common(3)]
            amb_scores[t["id"]] = {c: sum(1 for v in vs if norm(v.get("name")) in by_sub[c]) for c in cands}
            home = max(cands, key=lambda c: amb_scores[t["id"]][c]) if cands else ""
        home_district = sub_name.get(home, ("", ""))[1]
        c = Counter()
        seen = Counter(norm(v.get("name")) for v in vs)
        for v in vs:
            k = norm(v.get("name"))
            status, tgt, code = "NOT_IN_LGD", "", ""
            if home and k in by_sub[home]:
                status, tgt = "HOME", home
                code = ";".join(r["village_code"] for r in by_sub[home][k])
            elif by_name.get(k):
                subs = sorted({r["subdistrict_code"] for r in by_name[k]})
                same_d = [s for s in subs if sub_name[s][1] == home_district]
                pick = subs if len(subs) == 1 else same_d if len(same_d) == 1 else []
                if pick:
                    status, tgt = "ELSEWHERE", pick[0]
                    code = ";".join(r["village_code"] for r in by_sub[tgt][k])
                    elsewhere_to[(t["id"], tgt)] += 1
                else:
                    status = "AMBIGUOUS"
                    tgt = "|".join(f"{sub_name[s][0]} ({sub_name[s][1]})" for s in subs[:6])
            elif by_sq.get(k.replace(" ", "")):
                status = "SPACING"
                tgt = "|".join(sorted({f"{r['subdistrict_name']} ({r['district_name']})" for r in by_sq[k.replace(' ', '')]})[:4])
            c[status] += 1
            vrows.append({"tehsil_id": t["id"], "tehsil": t["name"], "district_id": d["id"], "village_id": v["id"],
                          "village": v.get("name"), "status": status,
                          "lgd_subdistrict": (f"{sub_name[tgt][0]} ({sub_name[tgt][1]})" if tgt in sub_name else tgt),
                          "lgd_subdistrict_code": tgt if tgt in sub_name else "", "lgd_village_code": code,
                          "dup_name_in_tehsil": "yes" if seen[k] > 1 else ""})
        totals.update(c)
        totals["dup_name_groups"] += sum(1 for n in seen.values() if n > 1)
        per_tehsil.append((t["id"], t["name"], e.get("verdict", "?"), sub_name.get(home, ("?", "?")), len(vs), c,
                           sum(1 for n in seen.values() if n > 1)))
        if e.get("verdict", "").startswith("MERGE"):
            twin_names[t["id"]] = (e.get("target"), {norm(v.get("name")): v for v in vs})
    say()
    say("== per tehsil (villages: HOME / ELSEWHERE / AMBIGUOUS / SPACING / NOT_IN_LGD; same-name groups inside) ==")
    for tid, name, verdict, (sn, sd), n, c, dups in per_tehsil:
        flag = "" if c["HOME"] >= 0.9 * n else "   <-- under 90% home"
        say(f"{tid} {name} [{verdict}] -> LGD {sn} ({sd}): {n} villages: {c['HOME']} / {c['ELSEWHERE']} / "
            f"{c['AMBIGUOUS']} / {c['SPACING']} / {c['NOT_IN_LGD']}; dups {dups}{flag}")
    say()
    say(f"== BLOCKED seats (skipped, waiting for Table III; no target derived): {len(blocked)} seats, "
        f"{sum(b[3] for b in blocked)} villages/colonies ==")
    for tid, name, did, nv in blocked:
        say(f"{tid} {name} ({did}): {nv} villages/colonies - BLOCKED")
    say()
    say("== VILLAGE CHECK tehsils: villages found per candidate LGD sub-district ==")
    for tid, sc in amb_scores.items():
        tot = len([t for _, t in tehsils if t["id"] == tid][0].get("villages") or [])
        say(f"{tid} ({tot} villages): " + ", ".join(f"{sub_name[c][0]} ({sub_name[c][1]}) {n}"
                                                    + (f" [ours: {', '.join(ours_of[c])}]" if ours_of.get(c) else " [not in master]")
                                                    for c, n in sorted(sc.items(), key=lambda x: -x[1])))
    say()
    say("== ELSEWHERE: villages whose LGD sub-district is not their tehsil's (tehsil -> LGD sub-district: count) ==")
    for (tid, s), n in sorted(elsewhere_to.items(), key=lambda x: -x[1])[:80]:
        say(f"{tid} -> {sub_name[s][0]} ({sub_name[s][1]}, LGD {s}): {n}")
    if len(elsewhere_to) > 80:
        say(f"... {len(elsewhere_to) - 80} more pairs in villages.csv")
    say()
    say("== spelling twins: same-name villages in both tehsils ==")
    trows = []
    for tid, (surv, names) in twin_names.items():
        other = next(((d2, t2) for d2, t2 in tehsils if t2["id"] == surv), (None, None))[1]
        if not other:
            say(f"{tid}: twin {surv} not in master")
            continue
        onames = {norm(v.get("name")): v for v in other.get("villages") or []}
        both = sorted(set(names) & set(onames))
        say(f"{tid} '{[t['name'] for _, t in tehsils if t['id'] == tid][0]}' ({len(names)} villages) + {surv} '{other['name']}' "
            f"({len(onames)} villages): {len(both)} names in both")
        for k in both:
            sub = ev.get(tid, {}).get("lgd_code", "")
            codes = {r["village_code"] for r in by_sub[sub].get(k, [])}
            trows.append({"tehsil": tid, "twin": surv, "name": k, "village_a": names[k]["id"], "village_b": onames[k]["id"],
                          "lgd_villages_with_this_name": len(codes), "lgd_codes": ";".join(sorted(codes))})
        one = sum(1 for r in trows if r["tehsil"] == tid and r["lgd_villages_with_this_name"] == 1)
        two = sum(1 for r in trows if r["tehsil"] == tid and r["lgd_villages_with_this_name"] >= 2)
        say(f"   in their LGD sub-district: {one} are ONE LGD village (merge candidates), {two} are 2+ LGD villages (keep both), "
            f"{len(both) - one - two} not in LGD (hold)")
    say()
    say("== assembly seats (and copies): EMPTY / DUPLICATE of another tehsil / OWN villages ==")
    names_of = {t["id"]: {norm(v.get("name")) for v in t.get("villages") or []} for _, t in tehsils}
    holders = defaultdict(set)
    for tid, ns in names_of.items():
        for k in ns:
            holders[k].add(tid)
    tname = {t["id"]: (t["name"], d["id"]) for d, t in tehsils}
    srows, scount = [], Counter()
    for d, t in tehsils:
        tid, ns = t["id"], names_of[t["id"]]
        if ev.get(tid, {}).get("verdict", "").startswith("BLOCKED"):
            continue
        seat = ev.get(tid, {}).get("kind", "").startswith("assembly seat")
        best, share = "", 0.0
        if ns:
            overlap = Counter(o for k in ns for o in holders[k] if o != tid)
            if overlap:
                best, n = overlap.most_common(1)[0]
                share = n / len(ns)
        cls = "EMPTY" if not ns else "DUPLICATE" if share >= 0.9 else "OWN"
        if not seat and cls != "DUPLICATE":
            continue
        scount[("seat " if seat else "non-seat ") + cls] += 1
        srows.append({"tehsil_id": tid, "tehsil": t["name"], "district_id": d["id"], "seat": "yes" if seat else "no",
                      "villages": len(t.get("villages") or []), "class": cls, "copy_of": best if cls == "DUPLICATE" else "",
                      "copy_of_name": tname.get(best, ("", ""))[0] if cls == "DUPLICATE" else "",
                      "copy_of_villages": len(names_of.get(best, ())) if cls == "DUPLICATE" else "",
                      "share_in_copy": f"{share:.2f}" if ns else "", "evidence_verdict": ev.get(tid, {}).get("verdict", "?"),
                      "evidence_target": ev.get(tid, {}).get("target", "")})
    say(", ".join(f"{k} {v}" for k, v in sorted(scount.items())))
    for r in srows:
        if r["class"] != "EMPTY":
            say(f"{r['tehsil_id']} {r['tehsil']} [{'seat' if r['seat'] == 'yes' else 'not a seat'}] {r['villages']} villages: {r['class']}"
                + (f" of {r['copy_of']} {r['copy_of_name']} ({r['copy_of_villages']} villages, {r['share_in_copy']} of names)" if r["copy_of"] else ""))
    with open(out / "seats.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(srows[0]) if srows else ["tehsil_id"])
        w.writeheader()
        w.writerows(srows)
    say()
    say("== totals (the 38 matched seats only) ==")
    say(", ".join(f"{k} {v}" for k, v in sorted(totals.items())))
    say(f"skipped: {len(blocked)} BLOCKED seats with {sum(b[3] for b in blocked)} villages/colonies (Table III)")
    with open(out / "villages.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(vrows[0]) if vrows else ["tehsil_id"])
        w.writeheader()
        w.writerows(vrows)
    with open(out / "twins.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["tehsil", "twin", "name", "village_a", "village_b", "lgd_villages_with_this_name", "lgd_codes"])  # counted inside the twin's LGD sub-district
        w.writeheader()
        w.writerows(trows)
    (out / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nwrote {out / 'summary.txt'}, {out / 'villages.csv'}, {out / 'twins.csv'}, {out / 'seats.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
