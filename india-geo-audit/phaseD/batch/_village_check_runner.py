"""Batch village check for the 29 remaining states (Phase D evidence, 2026-12-19; same method as the
rj/tn/up/or/br/wb village checks). READ-ONLY: reads the master and the evidence files in this folder;
writes only report files under the out dir (default /tmp/qm_batch_check). No database, no master writes.

  python3 india-geo-audit/phaseD/batch/_village_check_runner.py <master.json> --tier 1
  python3 india-geo-audit/phaseD/batch/_village_check_runner.py <master.json> --state CS.PY [--state WS.GA ...]
  python3 india-geo-audit/phaseD/batch/_village_check_runner.py <master.json> --all
  options: --out DIR (default /tmp/qm_batch_check)

States run in folder order (NN_<state id>/, see BATCH_PLAN.md). Per state it writes
<out>/<state>/<state>_summary.txt (also printed), villages.csv, twins.csv, seats.csv, and one line per
state in <out>/_index.txt.

Invariants, checked first for every state (STOP = that state's report is not written, exit code 2 at the end):
  STOP  the master's district ids or tehsil ids (with parent) differ from the evidence table
        (the evidence was built from the derived files of 548b134; a difference means the master moved on)
  STOP  the LGD extract's sub-district count differs from the count recorded in _counts.json
  FLAG  our village count vs LGD outside 80%-120%  ("significantly off")
  FLAG  a pattern the plan did not expect for this state's tier (see "pattern check" in the summary)

Village statuses (normalize: NFKC, lowercase, non letters/digits -> space, spaces collapsed):
  HOME       found in the tehsil's own LGD sub-district
  ELSEWHERE  not in its own sub-district, found in exactly one other sub-district of the state
             (if several, the one in the same LGD district is taken; otherwise AMBIGUOUS)
  AMBIGUOUS  found in several other sub-districts, none decidable
  SPACING    found only when spaces are ignored too (reported, never decides)
  NOT_IN_LGD not found
VILLAGE CHECK tehsils are scored against the LGD sub-districts their names are found in (top 3).
Twins: same-name villages in both tehsils and whether LGD has one village or two there.
Seats: EMPTY / DUPLICATE (>= 90% of its names also in ONE other tehsil) / OWN; copies among non-seats too.
"""
import argparse
import csv
import gzip
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s)
    return re.sub(r"\s+", " ", s).strip()


def india_states(master_path):
    m = json.loads(Path(master_path).read_text(encoding="utf-8"))
    india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    return {s["id"]: s for z in india.get("Zones") or [] for s in z.get("States") or []}


def folders():
    return sorted(p for p in HERE.iterdir() if p.is_dir() and re.fullmatch(r"\d\d_[A-Z]{2}\.[A-Z]{2}", p.name))


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def check_state(folder, st, state, counts, outroot):
    out = outroot / st
    lines = []
    say = lambda s="": (print(s), lines.append(s))  # noqa: E731
    rec = counts[st]
    lgd = list(csv.DictReader(gzip.open(folder / f"{st}_lgd_villages.csv.gz", "rt", encoding="utf-8")))
    ev = {r["tehsil_id"]: r for r in csv.DictReader(open(folder / f"{st}_tehsils_evidence.csv", encoding="utf-8"))}
    evd = list(csv.DictReader(open(folder / f"{st}_districts_evidence.csv", encoding="utf-8")))
    missing = list(csv.DictReader(open(folder / f"{st}_lgd_subdistricts_missing.csv", encoding="utf-8")))
    say(f"== {st} {rec['name']} (tier {rec['tier']}, order {rec['order']:02d}) ==")
    if state is None:
        say(f"STOP: state {st} not in the master")
        return "STOP", lines
    tehsils = [(d, t) for d in state.get("Districts") or [] for t in d.get("tehsils") or []]
    # invariant 1: ids and parents equal to the evidence
    ours_d = {d["id"] for d in state.get("Districts") or []}
    ev_d = {r["id"] for r in evd if r["verdict"] != "ADD"}
    ours_t = {t["id"]: d["id"] for d, t in tehsils}
    ev_t = {k: r["our_district"].split(" ")[0] for k, r in ev.items()}
    if ours_d != ev_d or ours_t != ev_t:
        say(f"STOP: master differs from the evidence table: districts only in master {sorted(ours_d - ev_d)}, only in evidence {sorted(ev_d - ours_d)}; "
            f"tehsils only in master {sorted(set(ours_t) - set(ev_t))[:20]}, only in evidence {sorted(set(ev_t) - set(ours_t))[:20]}, "
            f"other parent {sorted(k for k in set(ours_t) & set(ev_t) if ours_t[k] != ev_t[k])[:20]}")
        return "STOP", lines
    sub_name = {r["subdistrict_code"]: (r["subdistrict_name"], r["district_name"]) for r in lgd}
    lgd_subs_total = rec["lgd_subdistricts"]
    covered = {r["lgd_code"] for r in ev.values() if r["lgd_code"]}
    if len(covered) + len(missing) != lgd_subs_total:
        say(f"STOP: evidence covers {len(covered)} + missing {len(missing)} != LGD sub-districts {lgd_subs_total}")
        return "STOP", lines
    nv = sum(len(t.get("villages") or []) for _, t in tehsils)
    ratio = nv / len(lgd) if lgd else None
    flags = []
    if lgd and not 0.8 <= ratio <= 1.2:
        flags.append(f"village count off: ours {nv} vs LGD {len(lgd)} ({ratio:.0%})")
    if not lgd and nv:
        flags.append(f"LGD has 0 villages, master has {nv}")
    say(f"invariants: districts {len(ours_d)} = evidence; tehsils {len(ours_t)} = evidence; LGD sub-districts {lgd_subs_total} = "
        f"{len(covered)} matched + {len(missing)} missing")
    say(f"districts ours/LGD {rec['our_districts']}/{rec['lgd_districts']}: keep {rec['d_keep']}, add {rec['d_add']}, retire {rec['d_retire']} "
        f"(Lok Sabha {rec['d_retire_ls']}, other {rec['d_retire'] - rec['d_retire_ls']}; successor by hand {rec['dist_succ_unknown']})")
    say(f"tehsils ours/LGD {rec['our_tehsils']}/{rec['lgd_subdistricts']}: keep {rec['t_keep']}, move {rec['t_move']}, twin {rec['t_twin']}, "
        f"seat retire {rec['t_seat_retire']} (+{rec['t_seat_hand']} target by hand), village check {rec['t_village_check']}, hand {rec['t_hand']}")
    say(f"villages ours/LGD: {nv} / {len(lgd)}" + (f" ({ratio:.0%})" if ratio is not None else "")
        + f"; LGD sub-districts missing: {len(missing)} ({sum(int(r['lgd_villages']) for r in missing)} villages, Phase E)")
    sample = next((t["villages"][0] for _, t in tehsils if t.get("villages")), {})
    say(f"village record keys in the master: {sorted(sample)}")

    by_sub = defaultdict(lambda: defaultdict(list))
    by_name = defaultdict(list)
    by_sq = defaultdict(list)
    for r in lgd:
        k = norm(r["village_name"])
        by_sub[r["subdistrict_code"]][k].append(r)
        by_name[k].append(r)
        by_sq[k.replace(" ", "")].append(r)
    subs_by_label = {(n, d): c for c, (n, d) in sub_name.items()}
    ours_of = defaultdict(list)
    for r in ev.values():
        if r.get("lgd_code"):
            ours_of[r["lgd_code"]].append(r["tehsil_id"])
    vrows, per_tehsil = [], []
    totals = Counter()
    twin_names, amb_scores = {}, {}
    elsewhere_to = Counter()
    for d, t in tehsils:
        vs = t.get("villages") or []
        if not vs:
            continue
        e = ev.get(t["id"], {})
        home = e.get("lgd_code") or ""
        if e.get("verdict") == "VILLAGE CHECK":
            cands = []
            for part in re.findall(r"([^/]+?) \(([^,]+), \d+ villages\)", e.get("note", "")):
                c = subs_by_label.get((part[0].strip().replace("AMBIGUOUS: ", "").replace("SPLIT BLOCK: LGD has ", ""), part[1].strip()))
                if c:
                    cands.append(c)
            if not cands:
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
    under = 0
    for tid, name, verdict, (sn, sd), n, c, dups in per_tehsil:
        low = c["HOME"] < 0.9 * n
        under += low
        say(f"{tid} {name} [{verdict}] -> LGD {sn} ({sd}): {n} villages: {c['HOME']} / {c['ELSEWHERE']} / "
            f"{c['AMBIGUOUS']} / {c['SPACING']} / {c['NOT_IN_LGD']}; dups {dups}" + ("   <-- under 90% home" if low else ""))
    say()
    say("== VILLAGE CHECK tehsils: villages found per candidate LGD sub-district ==")
    for tid, sc in amb_scores.items():
        tot = len(next(t for _, t in tehsils if t["id"] == tid).get("villages") or [])
        say(f"{tid} ({tot} villages): " + (", ".join(f"{sub_name[c][0]} ({sub_name[c][1]}) {n}"
                                                     + (f" [ours: {', '.join(ours_of[c])}]" if ours_of.get(c) else " [not in master]")
                                                     for c, n in sorted(sc.items(), key=lambda x: -x[1])) or "no candidate in LGD"))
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
        other = next((t2 for _, t2 in tehsils if t2["id"] == surv), None)
        if not other:
            say(f"{tid}: twin {surv} not in master")
            continue
        onames = {norm(v.get("name")): v for v in other.get("villages") or []}
        both = sorted(set(names) & set(onames))
        say(f"{tid} ({len(names)} villages) + {surv} '{other['name']}' ({len(onames)} villages): {len(both)} names in both")
        sub = ev.get(tid, {}).get("lgd_code", "")
        for k in both:
            codes = {r["village_code"] for r in by_sub[sub].get(k, [])}
            trows.append({"tehsil": tid, "twin": surv, "name": k, "village_a": names[k]["id"], "village_b": onames[k]["id"],
                          "lgd_villages_with_this_name": len(codes), "lgd_codes": ";".join(sorted(codes))})
        one = sum(1 for r in trows if r["tehsil"] == tid and r["lgd_villages_with_this_name"] == 1)
        two = sum(1 for r in trows if r["tehsil"] == tid and r["lgd_villages_with_this_name"] >= 2)
        say(f"   in their LGD sub-district: {one} ONE LGD village (merge candidates), {two} 2+ LGD villages (keep both), "
            f"{len(both) - one - two} not in LGD (hold)")
    say()
    say("== assembly seats (and copies): EMPTY / DUPLICATE of another tehsil / OWN villages ==")
    names_of = {t["id"]: {norm(v.get("name")) for v in t.get("villages") or []} for _, t in tehsils}
    holders = defaultdict(set)
    for tid, ns in names_of.items():
        for k in ns:
            holders[k].add(tid)
    tname = {t["id"]: t["name"] for _, t in tehsils}
    srows, scount = [], Counter()
    for d, t in tehsils:
        tid, ns = t["id"], names_of[t["id"]]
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
                      "copy_of_name": tname.get(best, "") if cls == "DUPLICATE" else "",
                      "copy_of_villages": len(names_of.get(best, ())) if cls == "DUPLICATE" else "",
                      "share_in_copy": f"{share:.2f}" if ns else "", "evidence_verdict": ev.get(tid, {}).get("verdict", "?"),
                      "evidence_target": ev.get(tid, {}).get("target", "")})
    say(", ".join(f"{k} {v}" for k, v in sorted(scount.items())) or "none")
    for r in srows:
        if r["class"] != "EMPTY":
            say(f"{r['tehsil_id']} {r['tehsil']} [{'seat' if r['seat'] == 'yes' else 'not a seat'}] {r['villages']} villages: {r['class']}"
                + (f" of {r['copy_of']} {r['copy_of_name']} ({r['copy_of_villages']} villages, {r['share_in_copy']} of names)" if r["copy_of"] else ""))
    # pattern check against the tier assumptions in BATCH_PLAN.md
    say()
    say("== pattern check ==")
    nonseat_dup = scount.get("non-seat DUPLICATE", 0)
    seat_own = scount.get("seat OWN", 0) + scount.get("seat DUPLICATE", 0)
    home_share = totals["HOME"] / max(1, sum(totals[k] for k in ("HOME", "ELSEWHERE", "AMBIGUOUS", "SPACING", "NOT_IN_LGD")))
    if home_share < 0.7:
        flags.append(f"only {home_share:.0%} of villages are HOME (Odisha-like units?)")
    if nonseat_dup:
        flags.append(f"{nonseat_dup} non-seat tehsils are copies of another tehsil (UP/WB-like duplicate lists)")
    if rec["tier"] == 1 and (rec["t_hand"] or rec["dist_succ_unknown"] or seat_own > 5):
        flags.append("tier 1 state with hand checks or seats holding villages")
    if under > 0.25 * max(1, len(per_tehsil)):
        flags.append(f"{under} of {len(per_tehsil)} populated tehsils are under 90% HOME")
    say(f"HOME share {home_share:.0%}; populated tehsils under 90% HOME: {under}/{len(per_tehsil)}; seats with villages {seat_own}; "
        f"non-seat copies {nonseat_dup}")
    for f in flags:
        say(f"FLAG: {f}")
    if not flags:
        say("no flags: pattern as expected for the tier")
    say()
    say("== totals ==")
    say(", ".join(f"{k} {v}" for k, v in sorted(totals.items())) or "no villages in the master for this state")
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "villages.csv", vrows, ["tehsil_id", "tehsil", "district_id", "village_id", "village", "status", "lgd_subdistrict",
                                            "lgd_subdistrict_code", "lgd_village_code", "dup_name_in_tehsil"])
    write_csv(out / "twins.csv", trows, ["tehsil", "twin", "name", "village_a", "village_b", "lgd_villages_with_this_name", "lgd_codes"])
    write_csv(out / "seats.csv", srows, ["tehsil_id", "tehsil", "district_id", "seat", "villages", "class", "copy_of", "copy_of_name",
                                         "copy_of_villages", "share_in_copy", "evidence_verdict", "evidence_target"])
    (out / f"{st}_summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    status = "FLAG" if flags else "OK"
    return (f"{status} {st}: villages ours/LGD {nv}/{len(lgd)}; HOME {home_share:.0%}; seats w/ villages {seat_own}; "
            f"twins {len(twin_names)}; flags {len(flags)}"), lines


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("master")
    ap.add_argument("--state", action="append", default=[])
    ap.add_argument("--tier", type=int, action="append", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default="/tmp/qm_batch_check")
    a = ap.parse_args(argv)
    counts = {r["state"]: r for r in json.load(open(HERE / "_counts.json", encoding="utf-8"))}
    picked = [(p, p.name[3:]) for p in folders()
              if a.all or p.name[3:] in a.state or counts[p.name[3:]]["tier"] in a.tier]
    unknown = set(a.state) - set(counts)
    if unknown or not picked:
        print(f"nothing to run (unknown states: {sorted(unknown)}); use --state, --tier or --all")
        return 2
    states = india_states(a.master)
    outroot = Path(a.out)
    outroot.mkdir(parents=True, exist_ok=True)
    index, stop = [], False
    for folder, st in picked:
        res, lines = check_state(folder, st, states.get(st), counts, outroot)
        if res == "STOP":
            stop = True
            (outroot / st).mkdir(parents=True, exist_ok=True)
            (outroot / st / f"{st}_summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            res = f"STOP {st}: " + lines[-1]
        index.append(res)
        print()
    (outroot / "_index.txt").write_text(f"master {a.master}\n" + "\n".join(index) + "\n", encoding="utf-8")
    print("\n".join(index))
    print(f"\nwrote {outroot}/<state>/<state>_summary.txt (+ villages.csv, twins.csv, seats.csv) and {outroot}/_index.txt")
    return 2 if stop else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
