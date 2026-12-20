"""Phase D ops lists for the Tier 3 states (2026-12-20), one state per run. READ-ONLY: reads the master,
the batch evidence of the state (NN_<state>/), its LGD village extract and the database (mode=ro);
writes only the output files below. Same engine as build_tier2_ops.py; only the owner's Tier 3 config differs.

  python3 india-geo-audit/phaseD/batch/build_tier3_ops.py --state CS.AS <master.json> <database.db> [out dir]

Out dir default /tmp/qm_tier3/<state>: <state>_ops.csv (Phase C ops format; run with
india-geo-audit/phaseC/run_phase_c.py --ops), <state>_before.json (for verify_phase_d.py), <state>_plan.txt
(first line = the one-line SUMMARY; REVIEW lines follow) and <state>_review.csv (every VILLAGE CHECK unit with
its F4 decision MERGE / HOLD / REVIEW, candidates and scores). Exit 0 when built; 2 on a STOP (nothing written).

Owner decisions 2026-12-20 (Tier 3 village check reviewed):
  - districts: LGD districts missing from the master are added (incl. Bengaluru South SS.KA.1D); Lok Sabha /
    non-LGD districts retire last, once empty, into their evidence successor, except: Mumbai North West
    WS.MH.1B -> Mumbai Suburban WS.MH.35 (evidence said Gondia) and Mumbai South WS.MH.1F -> Mumbai City WS.MH.34.
  - tehsils KEEP / MOVE as in the evidence (moves get new ids + crosswalk rows); Goregaon WS.MH.1B.3 goes to
    Mumbai Suburban (its evidence row matched Gondia's Goregaon), and nothing is merged into it by F4.
  - twins: one side empty -> merge, members side else the LOWER id survives; both sides with villages ->
    HOLD both, except the owner's 9 same-name pairs (AS Kalaigaon, Khoirabari, Jalah, Barama; TS Dharur;
    AP Gannavaram, Devarapalle, Pamarru, Rompicherla), which would land in one district under one name:
    they MERGE (Mizoram rule; villages keep ids, same-name villages side by side for Phase E).
  - empty assembly seats with an evidence target retire into it (target a held seat -> held too); every
    "target by hand" seat is HELD (KA 13, GJ 9, MP 12, MH 9); HAND CHECK units are HELD. Mumbai South seats
    Worli, Shivadi, Malabar Hill, Mumbadevi (evidence target Borivali) are HELD and move to Mumbai City.
  - Mumbai's 11 locality units (Byculla, Colaba, South Mumbai, Antop Hill, Dadar, Fort, Girgaon, Kalbadevi,
    Kamathipura, Matunga, Tardeo) are HELD and move to Mumbai City WS.MH.34 with their villages.
  - VILLAGE CHECK units, rule F4, as Tier 2 (tie / top under half / cross-district / top held -> held, REVIEW).
  - non-seat copies (>= 90% of village names in ONE other tehsil) HELD; owner-reviewed counts gate KA 41, TS 3,
    AP 6, MH 13 (STOP otherwise); AS/GJ/MP: every copy found is held and listed in the plan. Karnataka: its 31 seat copies (seats with villages that copy
    one other tehsil) are HELD too (STOP if not 31); other seats with villages go by F4.
  - a held unit moves (new id) only when its district retires (or the owner named a district): to the owner's
    district, else its evidence district, else the one LGD district of its assembly seat, else the district of
    most of its village names, else the district's successor.
No village moves and no village merges in Phase D. STOP before writing if any move would land a tehsil next
to a sibling of the same name (trimmed, lowercase), as the edit tool would refuse it mid-run.

Order: 1 add districts, 2 tehsil merges (twins, seats, F4; into the survivor's current id), 3 tehsil moves
(new ids, held units of retiring districts too), 5 district retirements.
"""
import csv
import gzip
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = ["step", "op", "category", "id", "name", "parent", "new_id", "into", "evidence", "reason"]
def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s)
    return re.sub(r"\s+", " ", s).strip()


def id_key(i):
    return [(0, int(s, 16), s) if re.fullmatch(r"[0-9A-F]+", s) else (1, 0, s) for s in i.split(".")]


def load_state(master_path, st):
    m = json.loads(Path(master_path).read_text(encoding="utf-8"))
    india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    for z in india.get("Zones") or []:
        for s in z.get("States") or []:
            if s["id"] == st:
                return s
    raise SystemExit(f"STOP: {st} not in the master")


def state_ids(state):
    ids = {state["id"]}
    for d in state.get("Districts") or []:
        ids.add(d["id"])
        for t in d.get("tehsils") or []:
            ids.add(t["id"])
            ids.update(v["id"] for v in t.get("villages") or [])
    return ids


def crosswalk_digest(conn, st):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'location_id_history'").fetchone():
        return 0, hashlib.sha256(b"[]").hexdigest(), set()
    rows = conn.execute("SELECT retired_id, surviving_id, approval_status FROM location_id_history "
                        "WHERE retired_id NOT LIKE ? ORDER BY retired_id", (st + ".%",)).fetchall()
    allret = {r[0] for r in conn.execute("SELECT retired_id FROM location_id_history")}
    return len(rows), hashlib.sha256(json.dumps([list(r) for r in rows]).encode()).hexdigest(), allret


def members(conn, ids):
    ids, out = set(ids), Counter()
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'users'").fetchone():
        return out
    for p, b in conn.execute("SELECT present_location_json, birth_location_json FROM users"):
        hit = set()
        for raw in (p, b):
            try:
                loc = json.loads(raw) if raw else None
            except (TypeError, ValueError):
                loc = None
            if isinstance(loc, dict):
                hit |= {n.get("id") for n in loc.values() if isinstance(n, dict)} & ids
        for i in hit:
            out[i] += 1
    return out



STATES = ["CS.AS", "SS.KA", "WS.GJ", "WS.MP", "SS.TS", "SS.AP", "WS.MH"]
RETIRE_INTO = {"WS.MH.1B": "WS.MH.35", "WS.MH.1F": "WS.MH.34"}   # Mumbai North West -> Suburban, Mumbai South -> City
KEEP_AS = {}
MUMBAI_CITY = "WS.MH.34"
_MUMBAI_LOCAL = ["WS.MH.1F." + x for x in ("3", "6", "7", "8", "9", "A", "B", "C", "D", "E", "F")]
_MUMBAI_SEATS = ["WS.MH.1F." + x for x in ("1", "2", "4", "5")]
HELD_FIXED = {**{i: "owner 2026-12-20: Mumbai locality unit, held for Phase E, moves to Mumbai City" for i in _MUMBAI_LOCAL},
              **{i: "owner 2026-12-20: South Mumbai seat (evidence target Borivali is in Mumbai Suburban), held, moves to Mumbai City"
                 for i in _MUMBAI_SEATS}}
HELD_DEST = {i: MUMBAI_CITY for i in _MUMBAI_LOCAL + _MUMBAI_SEATS}
TD_OVERRIDE = {"WS.MH.1B.3": "WS.MH.35"}         # Goregaon (Mumbai) -> Mumbai Suburban, not Gondia
COPIES_EXPECTED = {"SS.KA": 41, "SS.TS": 3, "SS.AP": 6, "WS.MH": 13}   # KA/TS revised by owner after the prod dry run (twin sides are not counted here)
COPIES_LISTED = {}
SEAT_COPIES_HELD = {"SS.KA": 31}   # revised by owner after the prod dry run
SAME_NAME_TWIN_MERGE = {"CS.AS.4.18", "CS.AS.4.19", "CS.AS.B.D", "CS.AS.B.12", "SS.TS.C.14",
                        "SS.AP.A.D", "SS.AP.C.1", "SS.AP.C.6", "SS.AP.19.2B"}


def ac_districts(note):
    return {x.strip() for x in re.findall(r"\(([^()=;]+)\)=\d+", note or "")}


def main(argv):
    st, pos, it = None, [], iter(argv)
    for a in it:
        if a == "--state":
            st = next(it)
        else:
            pos.append(a)
    if st not in STATES or len(pos) < 2:
        print(__doc__)
        print(f"--state must be one of {STATES}")
        return 2
    folder = next(p for p in HERE.iterdir() if p.is_dir() and p.name.endswith("_" + st))
    master, db = pos[0], pos[1]
    out = Path(pos[2] if len(pos) > 2 else f"/tmp/qm_tier3/{st}")
    tev = list(csv.DictReader(open(folder / f"{st}_tehsils_evidence.csv", encoding="utf-8")))
    dev = list(csv.DictReader(open(folder / f"{st}_districts_evidence.csv", encoding="utf-8")))
    lgd = list(csv.DictReader(gzip.open(folder / f"{st}_lgd_villages.csv.gz", "rt", encoding="utf-8")))
    state = load_state(master, st)
    dist = {d["id"]: d for d in state.get("Districts") or []}
    teh = {t["id"]: (t, d) for d in state.get("Districts") or [] for t in d.get("tehsils") or []}
    ev = {r["tehsil_id"]: r for r in tev}
    stop = []

    def fail(msg):
        print("STOP:\n  " + "\n  ".join(msg))
        return 2
    if {k: r["our_district"].split()[0] for k, r in ev.items()} != {k: d["id"] for k, (t, d) in teh.items()}:
        stop.append("the master's tehsils (or their districts) differ from the evidence table")
    keep_as = {k: v for k, v in KEEP_AS.items() if k.startswith(st + ".")}
    alias = {v: k for k, v in keep_as.items()}                      # evidence ADD id -> our kept id
    remap = lambda did: alias.get(did, did)                          # noqa: E731
    keep_d = {r["id"] for r in dev if r["verdict"] == "KEEP"} | set(keep_as)
    add_rows = [r for r in dev if r["verdict"] == "ADD" and r["id"] not in alias]
    ret_d = {r["id"]: remap(r["crosswalk_to"].split()[0]) for r in dev if r["verdict"].startswith("RETIRE") and r["id"] not in keep_as}
    for k, v in RETIRE_INTO.items():
        if k in ret_d:
            ret_d[k] = v
    lgd_name_id = {r["lgd_name"]: remap(r["id"]) for r in dev if r["verdict"] in ("KEEP", "ADD") and r["lgd_name"]}
    final_ids = (keep_d | {r["id"] for r in add_rows})
    if set(dist) != keep_d | set(ret_d):
        stop.append(f"districts in master {sorted(dist, key=id_key)} != KEEP + RETIRE in the evidence")
    if {r["id"] for r in add_rows} & set(dist):
        stop.append("ADD ids already in the master")
    for k, v in ret_d.items():
        if v not in final_ids:
            stop.append(f"district {k}: successor {v} is not a kept or added district")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    n_other, digest, retired_ids = crosswalk_digest(conn, st)
    nvill = {i: len(t.get("villages") or []) for i, (t, _) in teh.items()}
    for i, r in ev.items():
        if i in teh and (r["villages_in_master"] == ">0") != (nvill[i] > 0):
            stop.append(f"{i}: evidence says villages {r['villages_in_master']}, master has {nvill[i]}")
    vids = [v["id"] for t, _ in teh.values() for v in t.get("villages") or []]
    mem = members(conn, list(teh) + list(dist) + vids)
    if stop:
        return fail(stop)

    def tdist(r):  # final district of a KEEP/MOVE row
        if r["tehsil_id"] in TD_OVERRIDE:
            return TD_OVERRIDE[r["tehsil_id"]]
        return remap(r["target_district"].split()[0]) if r["target_district"] else teh[r["tehsil_id"]][1]["id"]

    # LGD index (same method as _village_check_runner.py)
    by_sub, by_name, sub_name = {}, {}, {}
    for r in lgd:
        k = norm(r["village_name"])
        by_sub.setdefault(r["subdistrict_code"], set()).add(k)
        by_name.setdefault(k, set()).add(r["subdistrict_code"])
        sub_name[r["subdistrict_code"]] = (r["subdistrict_name"], r["district_name"])
    subs_by_label = {v: c for c, v in sub_name.items()}
    ours_of = {}
    for r in tev:
        if r["lgd_code"] and r["tehsil_id"] not in TD_OVERRIDE and (r["verdict"].startswith("KEEP") or r["verdict"].startswith("MOVE")):
            ours_of.setdefault(r["lgd_code"], []).append(r["tehsil_id"])
    names_of = {i: {norm(v.get("name")) for v in t.get("villages") or []} for i, (t, _) in teh.items()}
    holders = {}
    for i, ns in names_of.items():
        for k in ns:
            holders.setdefault(k, set()).add(i)
    seat = lambda i: ev[i]["kind"].startswith("assembly seat")  # noqa: E731

    held, why_held = set(), {}

    def hold(i, why):
        if i not in held:
            held.add(i)
            why_held[i] = why
    for i in sorted(set(HELD_FIXED) & set(teh), key=id_key):
        hold(i, HELD_FIXED[i])
    for i in sorted(set(HELD_FIXED) | set(TD_OVERRIDE), key=id_key):
        if i.startswith(st + ".") and i not in teh:
            stop.append(f"{i}: named by the owner but not in the master")
    for r in tev:
        if r["verdict"] == "HAND CHECK":
            hold(r["tehsil_id"], "HAND CHECK (owner 2026-12-20: held)")
        elif r["verdict"] == "RETIRE-SEAT (target needs hand check)":
            hold(r["tehsil_id"], "assembly seat, target by hand (owner 2026-12-20: held for Phase E)")
    # twins
    twins, twin_rows, same_name_twins = {}, [], set()
    for r in tev:
        if not r["verdict"].startswith("MERGE"):
            continue
        a, b = r["tehsil_id"], r["target"].split()[0]
        if b not in teh:
            stop.append(f"twin {a}: partner {b} not in the master")
            continue
        twin_rows.append((a, b))
        if a in held or b in held:
            hold(a, f"twin of {b}; one side held")
            hold(b, f"twin of {a}; one side held")
        elif nvill[a] and nvill[b] and a not in SAME_NAME_TWIN_MERGE:
            hold(a, f"twin of {b}: both sides have villages (owner: HOLD both)")
            hold(b, f"twin of {a}: both sides have villages (owner: HOLD both)")
        else:
            with_m = [x for x in (a, b) if mem[x]]
            surv = with_m[0] if len(with_m) == 1 else sorted((a, b), key=id_key)[0]
            twins[b if surv == a else a] = surv
            if a in SAME_NAME_TWIN_MERGE:
                same_name_twins.add(b if surv == a else a)
    for a in sorted(SAME_NAME_TWIN_MERGE, key=id_key):
        if a.startswith(st + ".") and not any(a in (x, y) and nvill[x] and nvill[y]
                                              and teh[x][0]["name"].strip().lower() == teh[y][0]["name"].strip().lower()
                                              for x, y in twin_rows):
            stop.append(f"{a}: listed as a same-name twin with villages on both sides, but the master differs")
    # copies (non-seat, >= 90% of names in ONE other tehsil), twins excluded
    copies = set()
    twin_ids = {x for p in twin_rows for x in p}
    for i, ns in names_of.items():
        if not ns or seat(i) or i in twin_ids:
            continue
        overlap = Counter(o for k in ns for o in holders[k] if o != i)
        if overlap and overlap.most_common(1)[0][1] / len(ns) >= 0.9:
            copies.add(i)
    if st in COPIES_LISTED:
        if copies != COPIES_LISTED[st]:
            stop.append(f"non-seat copies differ from the owner's list of {len(COPIES_LISTED[st])}: extra "
                        f"{sorted(copies - COPIES_LISTED[st], key=id_key)}, missing {sorted(COPIES_LISTED[st] - copies, key=id_key)}")
    elif st in COPIES_EXPECTED and len(copies) != COPIES_EXPECTED[st]:
        stop.append(f"non-seat copies: {len(copies)} {sorted(copies, key=id_key)} (owner reviewed {COPIES_EXPECTED.get(st, 0)})")
    for i in copies:
        hold(i, "non-seat copy of another tehsil (owner: held)")
    n_copies = len(copies)
    if st in SEAT_COPIES_HELD:
        seat_copies = set()
        for i, ns in names_of.items():
            if not ns or not seat(i) or i in twin_ids:
                continue
            overlap = Counter(o for k in ns for o in holders[k] if o != i)
            if overlap and overlap.most_common(1)[0][1] / len(ns) >= 0.9:
                seat_copies.add(i)
        if len(seat_copies) != SEAT_COPIES_HELD[st]:
            stop.append(f"seat copies: {len(seat_copies)} {sorted(seat_copies, key=id_key)} (owner reviewed {SEAT_COPIES_HELD[st]})")
        for i in seat_copies:
            hold(i, "assembly seat whose villages copy another tehsil (owner: held)")
    # VILLAGE CHECK, rule F4
    f4, review = {}, []
    for r in tev:
        i = r["tehsil_id"]
        if r["verdict"] != "VILLAGE CHECK" or i in held:
            continue
        vs = teh[i][0].get("villages") or []
        if not vs:   # nothing to check: an empty unit is held (it moves only if its district retires)
            hold(i, "VILLAGE CHECK row with no villages in the master (Phase E)")
            review.append({"tehsil_id": i, "tehsil": teh[i][0]["name"], "district": teh[i][1]["id"], "villages": 0, "members": mem[i],
                           "candidates": "", "decision": "HOLD", "into": "", "why": "no villages in the master"})
            continue
        cands = []
        for part in re.findall(r"([^/]+?) \(([^,]+), \d+ villages\)", r["note"]):
            c = subs_by_label.get((part[0].strip().replace("AMBIGUOUS: ", "").replace("SPLIT BLOCK: LGD has ", ""), part[1].strip()))
            if c:
                cands.append(c)
        if not cands:
            hits = Counter(s for v in vs for s in by_name.get(norm(v.get("name")), ()))
            cands = [c for c, _ in hits.most_common(3)]
        score = {c: sum(1 for v in vs if norm(v.get("name")) in by_sub.get(c, ())) for c in cands}
        ranked = sorted(cands, key=lambda c: (-score[c], c))
        cur = teh[i][1]["id"]
        if cur in keep_d:
            allowed = {cur}
        else:
            acd = {lgd_name_id[n] for n in ac_districts(r["note"]) if n in lgd_name_id}
            tally = next((x["note"] for x in dev if x["id"] == cur), "")
            names = [x.strip().rsplit(" ", 1)[0] for x in re.sub(r"\s*\(LGD villages.*$", "", tally).split(";") if x.strip()]
            allowed = acd or {lgd_name_id[n] for n in names if n in lgd_name_id}
        row = {"tehsil_id": i, "tehsil": teh[i][0]["name"], "district": cur, "villages": len(vs), "members": mem[i],
               "candidates": "; ".join(f"{sub_name[c][0]} ({sub_name[c][1]}) {score[c]}" + (f" [ours: {', '.join(ours_of[c])}]" if c in ours_of else " [not in master]")
                                      for c in ranked),
               "decision": "", "into": "", "why": ""}
        top = ranked[0] if ranked and score[ranked[0]] else None
        if top is None:
            row.update(decision="HOLD", why="no LGD candidate")
        elif len(ranked) > 1 and score[ranked[1]] == score[top]:
            row.update(decision="REVIEW", why=f"tie at the top ({score[top]})")
        elif top not in ours_of:
            row.update(decision="HOLD", why=f"top {sub_name[top][0]} ({sub_name[top][1]}) is not in the master (Phase E)")
        elif score[top] * 2 < len(vs):
            row.update(decision="REVIEW", why=f"top holds {score[top]} of {len(vs)} villages (under half)")
        else:
            tgt = sorted(ours_of[top], key=id_key)[0]
            td = tdist(ev[tgt])
            if tgt in held:
                row.update(decision="HOLD", into=tgt, why=f"top {tgt} is itself held ({why_held[tgt]}); stays with it for Phase E")
            elif td not in allowed:
                row.update(decision="REVIEW", into=tgt, why=f"cross-district: top {tgt} ends in {td}, unit's district(s) {sorted(allowed, key=id_key)}")
            else:
                row.update(decision="MERGE", into=tgt, why=f"F4: top {sub_name[top][0]} ({sub_name[top][1]}) {score[top]} of {len(vs)}")
                f4[i] = tgt
        if row["decision"] != "MERGE":
            hold(i, f"VILLAGE CHECK {row['decision']}: {row['why']}")
        review.append(row)
    # empty seats with an evidence target
    seat_merges = {}
    for r in tev:
        i = r["tehsil_id"]
        if r["verdict"] == "RETIRE-SEAT" and i not in held:
            if nvill[i]:
                stop.append(f"seat {i} has {nvill[i]} villages (expected 0)")
            tgt = (r["target"] or "").split()[0] if r["target"] else ""
            if not tgt:
                stop.append(f"seat {i}: no evidence target")
            seat_merges[i] = tgt
    for i, tgt in list(seat_merges.items()):
        if tgt in held and tgt in teh and seat(tgt):
            del seat_merges[i]
            hold(i, f"empty assembly seat whose evidence target {tgt} is a held assembly seat ({why_held[tgt]})")
    direct = {**twins, **f4, **seat_merges}

    def ultimate(x):
        seen = []
        while x in direct:
            seen.append(x)
            x = direct[x]
            if x in seen:
                stop.append(f"merge loop {seen}")
                return x
        return x
    all_merges = {k: ultimate(k) for k in direct}
    for ret, surv in all_merges.items():
        if surv not in teh:
            stop.append(f"merge {ret} -> {surv}: survivor not in the master")
        elif surv in held and seat(surv):
            stop.append(f"merge {ret} -> {surv}: the survivor is a held assembly seat")
        if ret in held:
            stop.append(f"merge {ret} -> {surv}: it is held")
    for r in tev:
        i = r["tehsil_id"]
        if i in all_merges or i in held:
            continue
        if not (r["verdict"].startswith("KEEP") or r["verdict"].startswith("MOVE")):
            stop.append(f"{i} '{r['tehsil']}': {r['verdict']} row without a decision")
        elif not r["target_district"]:
            stop.append(f"{i}: no destination district")
        elif tdist(r) not in final_ids:
            stop.append(f"{i}: destination {tdist(r)} is not a kept or added district")
    if stop:
        return fail(stop)

    def held_dest(tid):  # where a held unit goes when its district retires (or the owner named one)
        r = ev[tid]
        cur = teh[tid][1]["id"]
        acd = {lgd_name_id[n] for n in ac_districts(r["note"]) if n in lgd_name_id}
        hits = Counter(sub_name[c][1] for v in teh[tid][0].get("villages") or [] for c in by_name.get(norm(v.get("name")), ()))
        topd = max(sorted(hits), key=lambda d: hits[d]) if hits else None
        if tid in HELD_DEST:
            return HELD_DEST[tid], "owner 2026-12-20: Mumbai City"
        if r["target_district"] and tdist(r) in final_ids:
            return tdist(r), f"evidence district {r['target_district']}"
        if len(acd) == 1:
            return next(iter(acd)), "its assembly seat lies in this LGD district (step 1 AC overlap)"
        if topd in lgd_name_id:
            return lgd_name_id[topd], f"most of its village names are in LGD district {topd}"
        return ret_d[cur], f"no district data: its district {cur} retires into {ret_d[cur]}"

    def lands(tid):  # (final district, moves?) of a tehsil that is not merged away
        cur = teh[tid][1]["id"]
        if tid in held:
            return (held_dest(tid)[0], True) if (cur in ret_d or tid in HELD_DEST) else (cur, False)
        d = tdist(ev[tid])
        return d, d != cur
    # same-name landing (owner 2026-12-20, Mizoram rule): tehsils that would end up in one district under one
    # name (trimmed, lowercase) cannot both stay (the edit tool refuses it); they merge, survivor = members side,
    # else a unit that is not held, else the lower id. Only groups with at least one mover (static pairs stay).
    groups = {}
    for tid in teh:
        if tid in all_merges:
            continue
        d, mv = lands(tid)
        groups.setdefault((d, teh[tid][0]["name"].strip().lower()), []).append((tid, mv))
    landing = {}
    for (d, nm), g in sorted(groups.items()):
        if len(g) < 2 or not any(mv for _, mv in g):
            continue
        ids = [t for t, _ in g]
        surv = sorted(ids, key=lambda x: (not mem[x], x in held, id_key(x)))[0]
        for x in ids:
            if x != surv:
                landing[x] = surv
                all_merges[x] = surv
                direct[x] = surv
    for x, sv in landing.items():
        for k, v in list(all_merges.items()):
            if v == x:
                all_merges[k] = sv

    plan, ops = [], []
    for r in sorted(add_rows, key=lambda r: id_key(r["id"])):
        ops.append(dict(step="1", op="add", category="District", id=r["id"], name=r["lgd_name"], parent=st, new_id="", into="",
                        evidence=f"LGD district {r['lgd_name']} ({r['lgd_code']})", reason="real revenue district missing from master"))
        plan.append(f"ADD    {r['id']} '{r['lgd_name']}'")
    for k, v in keep_as.items():
        plan.append(f"KEEP   {k} '{dist[k]['name']}' = LGD {next(r['lgd_name'] for r in dev if r['id'] == v)} (owner: same id, no {v}, no crosswalk row)")
    kinds = Counter()
    for ret, surv in sorted(all_merges.items(), key=lambda x: id_key(x[0])):
        r = ev[ret]
        kind = "twin" if ret in twins else "seat" if ret in seat_merges else "land" if ret in landing else "f4"
        kinds[kind] += 1
        chain = f" (via {direct[ret]})" if direct[ret] != surv else ""
        if kind == "land":
            why = (f"same name as {surv} and both would end up in {lands(surv)[0]} (owner 2026-12-20 Mizoram rule: merge; "
                   f"survivor members side, else not held, else lower id); villages move, ids unchanged"
                   + (f"; held: {why_held[ret]}" if ret in held else ""))
        elif kind == "twin":
            why = (f"same LGD sub-district {r['lgd_subdistrict']} ({r['lgd_code']}), "
                   + ("same name, villages on both sides, would land in one district: cannot hold both (owner 2026-12-20: merge)" if ret in same_name_twins
                      else "one side empty") + f"; survivor {surv} (members side, else lower id)")
        elif kind == "seat":
            why = f"assembly seat, not a revenue unit (0 villages); evidence target {r['target']}{chain}"
        else:
            why = f"VILLAGE CHECK rule F4 (owner 2026-12-20): {next(x['why'] for x in review if x['tehsil_id'] == ret)}{chain}; villages move, ids unchanged"
        ops.append(dict(step="2", op="merge", category="Tehsil", id=ret, name=teh[ret][0]["name"], parent="", new_id="", into=surv,
                        evidence=r["note"][:300] or why, reason=why))
        plan.append(f"{kind.upper():6} {ret} '{teh[ret][0]['name']}' ({nvill[ret]} villages, {mem[ret]} members) -> {surv} '{teh[surv][0]['name']}'{chain}")
    final, next_idx = {}, {}

    def new_id(did):
        if did not in next_idx:
            used = [int(x, 16) for t in (dist[did].get("tehsils") or []) for x in [t["id"].rsplit(".", 1)[1]]
                    if re.fullmatch(r"[0-9A-F]+", x)] if did in dist else []
            next_idx[did] = max(used, default=0) + 1
        while True:
            cand = f"{did}.{next_idx[did]:X}"
            next_idx[did] += 1
            if cand not in teh and cand not in retired_ids:
                return cand
    for r in sorted(tev, key=lambda r: id_key(r["tehsil_id"])):
        tid = r["tehsil_id"]
        if tid in all_merges:
            continue
        cur = teh[tid][1]["id"]
        if tid in held:
            if cur in ret_d or tid in HELD_DEST:
                did, why = held_dest(tid)
                nid = new_id(did)
                final[tid] = nid
                ops.append(dict(step="3", op="reparent", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent=did, new_id=nid,
                                into="", evidence=why, reason=f"HELD for Phase E ({why_held[tid]}); its district retires, so it moves with its villages, no merge"))
                plan.append(f"HELD-MOVE {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid}: {why}; held: {why_held[tid]}")
            else:
                final[tid] = tid
                plan.append(f"HELD   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) stays in {cur}: {why_held[tid]}")
            continue
        did = tdist(r)
        if did == cur:
            final[tid] = tid
            plan.append(f"STAY   {tid} '{teh[tid][0]['name']}' in {cur}")
            continue
        nid = new_id(did)
        final[tid] = nid
        ops.append(dict(step="3", op="reparent", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent=did, new_id=nid, into="",
                        evidence=f"LGD sub-district {r['lgd_subdistrict']} ({r['lgd_code']}) is in LGD district {r['lgd_district']}",
                        reason="tehsil under the wrong district"))
        plan.append(f"MOVE   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid}")
    for ret, surv in all_merges.items():
        final[ret] = final[surv]
    moved = {o["id"] for o in ops if o["category"] == "Tehsil"}
    for did, tgt in sorted(ret_d.items(), key=lambda x: id_key(x[0])):
        left = [t["id"] for t in dist[did].get("tehsils") or [] if t["id"] not in moved]
        if left:
            stop.append(f"district {did}: tehsils would stay behind: {left}")
            continue
        note = next((r["note"] for r in dev if r["id"] == did), "")
        over = " (owner 2026-12-20 successor)" if did in RETIRE_INTO else ""
        ops.append(dict(step="5", op="merge", category="District", id=did, name=dist[did]["name"], parent="", new_id="", into=tgt,
                        evidence=note[:300] or f"no LGD district of this name; successor {tgt}",
                        reason=f"not an LGD revenue district; retires once empty into {tgt}{over}"))
        plan.append(f"DISTRICT {did} '{dist[did]['name']}' ({mem[did]} members) -> {tgt}{over}")
    if stop:
        return fail(stop)
    # the edit tool refuses a tehsil whose name (trimmed, lowercase) a sibling already has: replay the ops
    kids = {did: {t["id"]: t["name"].strip().lower() for t in d.get("tehsils") or []} for did, d in dist.items()}
    where = {i: d["id"] for i, (t, d) in teh.items()}
    for o in ops:
        if o["category"] != "Tehsil":
            continue
        if o["op"] == "merge":
            kids[where.pop(o["id"])].pop(o["id"])
        else:
            nm = kids[where[o["id"]]].pop(o["id"])
            sib = kids.setdefault(o["parent"], {})
            clash = [k for k, v in sib.items() if v == nm]
            if clash:
                stop.append(f"{o['id']} '{o['name']}' -> {o['parent']}: same name as {clash[0]} already there (edit tool would refuse)")
            sib[o["new_id"]] = nm
            where[o["new_id"]] = o["parent"]
    if stop:
        return fail(stop)
    c = Counter(o["op"] + "-" + o["category"].lower() for o in ops)
    n_d = len(dist) + c["add-district"] - c["merge-district"]
    n_t = len(teh) - c["merge-tehsil"]
    n_v = sum(nvill.values())
    n_x = sum(1 for o in ops if o["op"] != "add")
    n_hm = sum(1 for p in plan if p.startswith("HELD-MOVE"))
    rc = Counter(x["decision"] for x in review)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{st}_ops.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(ops)
    with open(out / f"{st}_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["tehsil_id", "tehsil", "district", "villages", "members", "decision", "into", "why", "candidates"])
        w.writeheader()
        w.writerows(review)
    before = {"state": st, "ids": sorted(state_ids(state), key=id_key), "villages": n_v,
              "other_crosswalk_rows": n_other, "other_crosswalk_digest": digest,
              "expected": {"districts": n_d, "tehsils": n_t, "crosswalk_rows": n_x}, "final": final}
    (out / f"{st}_before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")
    summary = [f"SUMMARY {st}: ops {len(ops)} (add {c['add-district']}, merge-tehsil {c['merge-tehsil']} = twin {kinds['twin']} + seat {kinds['seat']} "
               f"+ F4 {kinds['f4']} + same-name landing {kinds['land']}, reparent {c['reparent-tehsil']} incl held-move {n_hm}, merge-district {c['merge-district']}), "
               f"crosswalk {n_x}, end {n_d}/{n_t}/{n_v}",
               f"before {len(dist)} districts / {len(teh)} tehsils / {n_v} villages; villages unchanged (no village merges); "
               f"other crosswalk rows untouched: {n_other} (digest {digest[:12]})",
               f"VILLAGE CHECK {len(review)}: F4 merge {rc['MERGE']}, HOLD {rc['HOLD']}, REVIEW {rc['REVIEW']} (see {st}_review.csv); "
               f"held total {len(held)} (stay {len(held) - n_hm}, held-move {n_hm}); non-seat copies held {n_copies}"]
    clash = Counter()
    for ret, surv in all_merges.items():
        clash[surv] += len(names_of[ret] & names_of[surv])
    if any(clash.values()):
        summary.append("same-name villages now side by side in a merge survivor (kept, Phase E): "
                       + ", ".join(f"{k} {v}" for k, v in sorted(clash.items(), key=lambda x: id_key(x[0])) if v))
    for x in review:
        if x["decision"] == "REVIEW":
            summary.append(f"REVIEW {x['tehsil_id']} '{x['tehsil']}' ({x['villages']} villages, {x['members']} members): {x['why']} | {x['candidates']}")
    (out / f"{st}_plan.txt").write_text("\n".join(summary + [""] + plan) + "\n", encoding="utf-8")
    print("\n".join(plan))
    print()
    print("\n".join(summary))
    print(f"wrote {out}/{st}_ops.csv, _before.json, _plan.txt, _review.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
