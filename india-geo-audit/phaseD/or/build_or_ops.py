"""Odisha Phase D ops list (2026-12-18). READ-ONLY: reads the master, the evidence CSVs and the LGD village
extract in this folder, the village check output and the database (mode=ro); writes only the output files below.

  python3 india-geo-audit/phaseD/or/build_or_ops.py <master.json> <database.db> [out dir]
      --twins twins.csv [--villages villages.csv]   (odisha_village_check.py output, run on the SAME master)
      [--tehsils CSV] [--districts CSV]              (defaults: the evidence files in this folder)

Owner decisions applied (2026-12-18):
  - 12 LGD districts added (ES.OR.16-21), three with English names: 16 Angul, 18 Deogarh, 1E Nayagarh;
    3 Lok Sabha districts retire last, once empty (Berhampur ES.OR.10 -> Gajapati);
  - 6 twins, the lower id survives (all hold villages), then each pair's same-name villages: LGD = ONE
    village -> merge (members side survives, else lower id), 2+ -> keep both, not in LGD -> hold.
    Expected per pair (any other split stops): Bargarh 0, Rengali 1 hold, Baripada 0, Jajapur 2 merge +
    3 keep, Kendrapara 0, Khordha Sadar 2 keep;
  - empty seats retire into their evidence target, except Barabati-Cuttack ES.OR.A.4 -> Cuttack Sadar A.6;
  - 4 one-village units retire into the city tehsil: Raurkela P S -> Rourkela 2.5, Cuttack P S -> Cuttack
    Sadar A.6, Saheednagar -> Bhubaneswar E.D, Arjyapalli Marine -> Chhatrapur 10.1;
  - HELD for Phase E: Jankia E.10, Nuagaon ES.OR.15.1F (Nuagaon 15.13 stays: K. Nuagaon); Jatani E.5 is a
    real LGD sub-district and only moves with its LGD district (no merge into or out of it);
  - every other VILLAGE CHECK unit (F4): its top LGD sub-district by village names (as in the village
    check: the 3 sub-districts most of its names are found in, scored by names found in each) ->
      our tehsil for that sub-district exists -> the unit retires into it (its villages move with ids
      unchanged; same-name villages are counted and reported, never merged here);
      a seat whose top tehsil is in another district -> its evidence target (same district) instead;
      no tehsil of ours for it (one of the 64 missing) or the target is held -> HELD for Phase E;
    a held unit inside a retiring Lok Sabha district moves to that district's successor (new id).
Villages: only the twin one-village merges; no village moves on its own (Phase E).

Order: 1 add districts, 2 twin merges + their village merges, 3 tehsil moves, 4 seat retirements + unit
retirements, 5 district retirements. Phase C ops format; run with india-geo-audit/phaseC/run_phase_c.py --ops.

Writes to [out dir] (default /tmp/qm_or_ops): or_ops.csv, or_before.json (for verify_phase_d.py),
or_plan.txt, or_twin_pairs.csv, or_units.csv (every VILLAGE CHECK unit: scores and outcome),
or_phase_e_villages.csv (with --villages).
Exit 0 when built; 2 when something does not match the evidence (nothing useful written).
"""
import csv
import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = "ES.OR"
AMBIGUOUS_DEST = {}
DISTRICT_NAME = {"ES.OR.16": "Angul", "ES.OR.18": "Deogarh", "ES.OR.1E": "Nayagarh"}  # owner: English, not LGD Odia
HELD_FIXED = {"ES.OR.E.10", "ES.OR.15.1F"}            # Jankia, Nuagaon (Kandhamal) 15.1F
KEEP_HAND = {"ES.OR.15.13"}                          # Nuagaon 15.13 = LGD K. Nuagaon, stays
HAND_SEATS = {}
HELD = set()                                         # filled in main(): HELD_FIXED + F4 held units
SEAT_TARGET = {"ES.OR.A.4": "ES.OR.A.6"}             # Barabati-Cuttack -> Cuttack Sadar (owner)
EXPLICIT_MERGE = {"ES.OR.2.1B": "ES.OR.2.5", "ES.OR.A.B": "ES.OR.A.6", "ES.OR.E.17": "ES.OR.E.D", "ES.OR.F.8": "ES.OR.10.1"}
FORCED_TWIN = {"ES.OR.1.A": "ES.OR.1.3", "ES.OR.3.2": "ES.OR.1.19", "ES.OR.5.B": "ES.OR.5.6",
               "ES.OR.8.9": "ES.OR.8.5", "ES.OR.B.B": "ES.OR.B.4", "ES.OR.E.12": "ES.OR.E.7"}
TWIN_EXPECT = {"ES.OR.1.A": {}, "ES.OR.3.2": {"hold": 1}, "ES.OR.5.B": {}, "ES.OR.8.9": {"merge": 2, "keep": 3},
               "ES.OR.B.B": {}, "ES.OR.E.12": {"keep": 2}}


def norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s)
    return re.sub(r"\s+", " ", s).strip()
FIELDS = ["step", "op", "category", "id", "name", "parent", "new_id", "into", "evidence", "reason"]


def id_key(i):
    return [(0, int(s, 16), s) if re.fullmatch(r"[0-9A-F]+", s) else (1, 0, s) for s in i.split(".")]


def load_state(master_path):
    m = json.loads(Path(master_path).read_text(encoding="utf-8"))
    india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    for z in india.get("Zones") or []:
        for s in z.get("States") or []:
            if s["id"] == STATE:
                return s
    raise SystemExit(f"STOP: {STATE} not in the master")


def state_ids(state):
    ids = {state["id"]}
    for d in state.get("Districts") or []:
        ids.add(d["id"])
        for t in d.get("tehsils") or []:
            ids.add(t["id"])
            ids.update(v["id"] for v in t.get("villages") or [])
    return ids


def crosswalk_digest(conn, exclude_prefix):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'location_id_history'").fetchone():
        return 0, hashlib.sha256(b"").hexdigest(), set()
    rows = conn.execute("SELECT retired_id, surviving_id, approval_status FROM location_id_history "
                        "WHERE retired_id NOT LIKE ? ORDER BY retired_id", (exclude_prefix + "%",)).fetchall()
    allret = {r[0] for r in conn.execute("SELECT retired_id FROM location_id_history")}
    return len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest(), allret


def members(conn, ids):
    """{id: users whose present or birth chain names it}"""
    ids = set(ids)
    out = Counter()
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


def main(argv):
    opts, pos = {}, []
    it = iter(argv)
    for a in it:
        if a in ("--tehsils", "--districts", "--villages", "--twins"):
            opts[a] = next(it)
        else:
            pos.append(a)
    if len(pos) < 2:
        print(__doc__)
        return 2
    master, db = pos[0], pos[1]
    out = Path(pos[2] if len(pos) > 2 else "/tmp/qm_or_ops")
    tev = list(csv.DictReader(open(opts.get("--tehsils", HERE / "odisha_tehsils_evidence.csv"), encoding="utf-8")))
    dev = list(csv.DictReader(open(opts.get("--districts", HERE / "odisha_districts_evidence.csv"), encoding="utf-8")))
    state = load_state(master)
    dist = {d["id"]: d for d in state.get("Districts") or []}
    teh = {t["id"]: (t, d) for d in state.get("Districts") or [] for t in d.get("tehsils") or []}
    stop = []
    # --- evidence vs master ------------------------------------------------------------------
    ev_t = {r["tehsil_id"]: r for r in tev}
    if "--twins" not in opts:
        stop.append("--twins <up_village_check twins.csv> is required (twin village pairs)")
    if set(ev_t) != set(teh):
        stop.append(f"tehsils in master but not in evidence: {sorted(set(teh) - set(ev_t))[:10]}; "
                    f"in evidence but not in master: {sorted(set(ev_t) - set(teh))[:10]}")
    keep_d = {r["id"] for r in dev if r["verdict"] == "KEEP"}
    add_d = {r["lgd_name"]: r["id"] for r in dev if r["verdict"] == "ADD"}
    ret_d = {r["id"]: r["crosswalk_to"].split()[0] for r in dev if r["verdict"].startswith("RETIRE")}
    lgd_to_id = {r["lgd_name"]: r["id"] for r in dev if r["verdict"] in ("KEEP", "ADD")}
    if set(dist) != keep_d | set(ret_d):
        stop.append(f"districts in master {sorted(dist, key=id_key)} != KEEP+RETIRE in evidence")
    if set(add_d.values()) & set(dist):
        stop.append(f"ADD ids already in the master: {sorted(set(add_d.values()) & set(dist))}")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    n_other, digest, retired_ids = crosswalk_digest(conn, STATE + ".")
    vids = [v["id"] for t, _ in teh.values() for v in t.get("villages") or []]
    mem = members(conn, list(teh) + list(dist) + vids)
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2

    def dest_of(r):
        if r["tehsil_id"] in AMBIGUOUS_DEST:
            return lgd_to_id[AMBIGUOUS_DEST[r["tehsil_id"]]]
        return r["target_district"].split()[0] if r["target_district"] else ""

    nvill = {i: len(t.get("villages") or []) for i, (t, _) in teh.items()}
    plan = []
    ops = []
    # 1. districts
    for r in sorted((r for r in dev if r["verdict"] == "ADD"), key=lambda r: id_key(r["id"])):
        ops.append(dict(step="1", op="add", category="District", id=r["id"], name=DISTRICT_NAME.get(r["id"], r["lgd_name"]), parent=STATE,
                        new_id="", into="", evidence=f"LGD district {r['lgd_name']} ({r['lgd_code']})",
                        reason="real revenue district missing from master"))
    # 2. twins
    retired_into = {}
    for r in tev:
        if not r["verdict"].startswith("MERGE"):
            continue
        a, b = r["tehsil_id"], r["target"]
        if FORCED_TWIN.get(a) == b:
            surv, ret = b, a
        elif nvill[a] and nvill[b]:
            stop.append(f"twin {a}/{b}: both have villages ({nvill[a]}/{nvill[b]})")
            continue
        else:
            surv, ret = (a, b) if nvill[a] else (b, a) if nvill[b] else tuple(sorted((a, b), key=id_key))
        if FORCED_TWIN.get(a) != b:
            stop.append(f"twin {a}/{b}: not one of the 6 owner-reviewed pairs")
            continue
        if mem[ret] and not mem[surv] and ret not in FORCED_TWIN:
            stop.append(f"twin {surv}/{ret}: the empty side {ret} has {mem[ret]} member(s), the survivor none")
            continue
        retired_into[ret] = surv
        ops.append(dict(step="2", op="merge", category="Tehsil", id=ret, name=teh[ret][0]["name"], parent="", new_id="",
                        into=surv, evidence=f"same LGD sub-district {r['lgd_subdistrict']} ({r['lgd_code']}, {r['lgd_district']})",
                        reason=(f"spelling twin; {surv} has {nvill[surv]} villages, {ret} has {nvill[ret]}" if ret not in FORCED_TWIN else
                                f"one LGD sub-district; owner 2026-12-18: {ret} retires into {surv} (lower id), its {nvill[ret]} villages move with ids unchanged")))
        plan.append(f"TWIN   {ret} '{teh[ret][0]['name']}' ({nvill[ret]} villages, {mem[ret]} members) -> {surv} "
                    f"'{teh[surv][0]['name']}' ({nvill[surv]} villages, {mem[surv]} members)")
    # 2b. twin same-name village pairs (after the tehsil merge both sit under the survivor)
    erode_rows, n_vmerge = [], 0
    if "--twins" in opts:
        trows = list(csv.DictReader(open(opts["--twins"], encoding="utf-8")))
        allv = {v["id"]: v for t, _ in teh.values() for v in t.get("villages") or []}
        acts = {k: Counter() for k in FORCED_TWIN}
        for r in trows:
            if FORCED_TWIN.get(r["tehsil"]) != r["twin"]:
                continue
            va, vb = r["village_a"], r["village_b"]
            if va not in allv or vb not in allv:
                stop.append(f"twin pair {va}/{vb}: not in this master (twins.csv from another master?)")
                continue
            n_lgd = int(r["lgd_villages_with_this_name"] or 0)
            kind = "merge" if n_lgd == 1 else "keep" if n_lgd >= 2 else "hold"
            acts[r["tehsil"]][kind] += 1
            surv = ret = ""
            if kind == "merge":
                with_m = [v for v in (va, vb) if mem[v]]
                surv = with_m[0] if len(with_m) == 1 else sorted((va, vb), key=id_key)[0]
                ret = vb if surv == va else va
                n_vmerge += 1
                ops.append(dict(step="2", op="merge", category="Village", id=ret, name=allv[ret]["name"], parent="", new_id="",
                                into=surv, evidence=f"the LGD sub-district has ONE village named '{r['name']}' ({r['lgd_codes']})",
                                reason=f"same village twice after the twin merge {r['tehsil']} -> {r['twin']}; members side survives, else lower id"))
            erode_rows.append({"twin": f"{r['tehsil']} -> {r['twin']}", "name": r["name"], "village_retiring_tehsil": va, "village_surviving_tehsil": vb, "members_a": mem[va], "members_b": mem[vb],
                               "lgd_villages_with_this_name": n_lgd, "lgd_codes": r["lgd_codes"], "action": kind,
                               "survivor": surv, "retired": ret})
        for k, act in acts.items():
            if dict(act) != TWIN_EXPECT[k]:
                stop.append(f"twin {k} -> {FORCED_TWIN[k]} village pairs: {dict(act)} != owner-reviewed {TWIN_EXPECT[k]}")
            plan.append(f"PAIRS  {k} -> {FORCED_TWIN[k]}: {act['merge']} merge, {act['keep']} keep both, {act['hold']} held")
    # 2c. VILLAGE CHECK units: top LGD sub-district by village names (same scoring as the village check)
    lgd = list(csv.DictReader(open(HERE / "lgd_odisha_villages.csv", encoding="utf-8")))
    sub_name = {r["subdistrict_code"]: (r["subdistrict_name"], r["district_name"]) for r in lgd}
    by_name, by_sub = {}, {}
    for r in lgd:
        k = norm(r["village_name"])
        by_name.setdefault(k, set()).add(r["subdistrict_code"])
        by_sub.setdefault(r["subdistrict_code"], set()).add(k)
    ours_of = {}
    for r in tev:
        if r.get("lgd_code") and r["verdict"].split(" (")[0] in ("KEEP", "MOVE", "MERGE"):
            ours_of.setdefault(r["lgd_code"], []).append(r["tehsil_id"])
    held = set(HELD_FIXED)
    unit_into, unit_rows = {}, []
    for r in sorted(tev, key=lambda r: id_key(r["tehsil_id"])):
        tid = r["tehsil_id"]
        if r["verdict"] != "VILLAGE CHECK" or tid in EXPLICIT_MERGE or tid in HELD_FIXED:
            continue
        names = [norm(v.get("name")) for v in teh[tid][0].get("villages") or []]
        hits = Counter(c for k in names for c in by_name.get(k, ()))
        cands = [c for c, _ in sorted(hits.items(), key=lambda x: (-x[1], x[0]))[:3]]
        score = {c: sum(1 for k in names if k in by_sub.get(c, ())) for c in cands}
        top = max(cands, key=lambda c: score[c]) if cands else ""
        ours = sorted(ours_of.get(top, []), key=id_key)
        seat = r["kind"].startswith("assembly seat")
        tgt, why = "", ""
        if not top:
            why = "no village name found in LGD"
        elif not ours:
            why = f"top LGD sub-district {sub_name[top][0]} ({sub_name[top][1]}) is not in the master (Phase E)"
        else:
            tgt = ours[0]
            if seat and teh[tgt][1]["id"] != teh[tid][1]["id"]:
                fb = (r["target"] or "").split()[0] if r["target"] else ""
                tgt, why = (fb, f"seat: top {ours[0]} is in another district; evidence target {fb}") if fb else ("", "seat: top is in another district and no evidence target")
            if tgt and tgt in held:
                tgt, why = "", f"target {tgt} is held"
        if tgt:
            unit_into[tid] = tgt
        else:
            held.add(tid)
        unit_rows.append({"tehsil_id": tid, "tehsil": teh[tid][0]["name"], "district": teh[tid][1]["id"], "seat": "yes" if seat else "no",
                          "villages": len(names), "candidates": "; ".join(f"{sub_name[c][0]} ({sub_name[c][1]}) {score[c]}"
                                                                         + (f" [ours {','.join(sorted(ours_of.get(c, []), key=id_key))}]" if ours_of.get(c) else " [not in master]") for c in cands),
                          "outcome": f"RETIRE INTO {tgt}" if tgt else "HELD", "why": why})
    HELD.clear()
    HELD.update(held)
    # 3. moves (new ids)
    final = {}
    next_idx = {}

    def new_id(did):
        if did not in next_idx:
            used = [int(t["id"].rsplit(".", 1)[1], 16) for t in (dist[did].get("tehsils") or [])] if did in dist else []
            next_idx[did] = max(used, default=0) + 1
        while True:
            cand = f"{did}.{next_idx[did]:X}"
            next_idx[did] += 1
            if cand not in teh and cand not in retired_ids:
                return cand

    for r in sorted(tev, key=lambda r: id_key(r["tehsil_id"])):
        tid = r["tehsil_id"]
        if r["verdict"].startswith("RETIRE-SEAT") or tid in retired_into:
            continue
        if tid in HAND_SEATS or tid in unit_into or tid in EXPLICIT_MERGE:
            continue
        if tid in HELD:
            cur = teh[tid][1]["id"]
            if cur in ret_d:
                did = ret_d[cur]
                nid = new_id(did)
                final[tid] = nid
                ops.append(dict(step="3", op="reparent", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent=did,
                                new_id=nid, into="", evidence=f"its Lok Sabha district {cur} retires into {did}",
                                reason="unit HELD for Phase E (owner 2026-12-18); moves with its villages so the district can retire"))
                plan.append(f"HELD-MOVE {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid} (Phase E)")
            else:
                final[tid] = tid
                plan.append(f"HELD   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) stays in {cur} (Phase E)")
            continue
        if r["verdict"] in ("HAND CHECK", "VILLAGE CHECK") and tid not in AMBIGUOUS_DEST and tid not in KEEP_HAND:
            stop.append(f"{tid}: {r['verdict']} row left")
            continue
        did = dest_of(r)
        if not did:
            stop.append(f"{tid}: no destination district")
            continue
        cur = teh[tid][1]["id"]
        if did == cur:
            final[tid] = tid
            plan.append(f"STAY   {tid} '{teh[tid][0]['name']}' in {cur}")
            continue
        nid = new_id(did)
        final[tid] = nid
        ops.append(dict(step="3", op="reparent", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent=did,
                        new_id=nid, into="",
                        evidence=(f"LGD sub-district {r['lgd_subdistrict']} ({r['lgd_code']}) is in LGD district {r['lgd_district']}"
                                  if tid not in AMBIGUOUS_DEST else
                                  f"village check 2026-12-15: most villages are in LGD {AMBIGUOUS_DEST[tid]}'s sub-district"),
                        reason="tehsil under the wrong district"))
        plan.append(f"MOVE   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid}")
    for ret, surv in retired_into.items():
        final[ret] = final.get(surv, surv)
    # 4. seats
    for r in sorted(tev, key=lambda r: id_key(r["tehsil_id"])):
        tid = r["tehsil_id"]
        if tid in SEAT_TARGET:
            r = dict(r, target=SEAT_TARGET[tid], note="owner 2026-12-18: city seat retires into the city tehsil")
        elif not r["verdict"].startswith("RETIRE-SEAT"):
            continue
        if nvill[tid]:
            stop.append(f"seat {tid} has {nvill[tid]} villages (expected 0)")
            continue
        tgt_old = (r["target"] or "").split()[0] if r["target"] else ""
        if not tgt_old or tgt_old not in final:
            stop.append(f"seat {tid}: target {r['target']!r} not resolvable")
            continue
        tgt = final[tgt_old]
        final[tid] = tgt
        ops.append(dict(step="4", op="merge", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent="", new_id="",
                        into=tgt, evidence=r["note"], reason="assembly seat, not a revenue unit (0 villages)"))
        plan.append(f"SEAT   {tid} '{teh[tid][0]['name']}' ({mem[tid]} members) -> {tgt} (was {tgt_old})")
    # 4b. units with villages retire into a tehsil (villages move with ids unchanged)
    have = {}
    for tid in sorted(list(EXPLICIT_MERGE) + list(unit_into), key=id_key):
        tgt_old = EXPLICIT_MERGE.get(tid) or unit_into[tid]
        if tgt_old not in final:
            stop.append(f"unit {tid}: target {tgt_old} has no final id (retired or held?)")
            continue
        tgt = final[tgt_old]
        final[tid] = tgt
        if tgt not in have:
            have[tgt] = {norm(v.get("name")) for t, _ in teh.values() if final.get(t["id"]) == tgt for v in t.get("villages") or []}
        mine = [norm(v.get("name")) for v in teh[tid][0].get("villages") or []]
        clash = sum(1 for k in mine if k in have[tgt])
        have[tgt] |= set(mine)
        why = ("owner 2026-12-18: one-village unit (not in LGD) retires into the city tehsil" if tid in EXPLICIT_MERGE else
               next(u["candidates"] for u in unit_rows if u["tehsil_id"] == tid))
        ops.append(dict(step="4", op="merge", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent="", new_id="",
                        into=tgt, evidence=why[:300], reason="police-station / non-LGD unit; its villages move with ids unchanged (owner rule F4)"))
        plan.append(f"UNIT   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) -> {tgt} (was {tgt_old}); "
                    f"{clash} same-name villages already there (Phase E)")
    # 5. Lok Sabha districts
    for did, tgt in sorted(ret_d.items(), key=lambda x: id_key(x[0])):
        left = [t["id"] for t in dist[did].get("tehsils") or [] if t["id"] not in {o["id"] for o in ops}]
        if left:
            stop.append(f"district {did}: tehsils would stay behind: {left}")
            continue
        ops.append(dict(step="5", op="merge", category="District", id=did, name=dist[did]["name"], parent="", new_id="",
                        into=tgt, evidence=next(r["note"] for r in dev if r["id"] == did) or f"Lok Sabha seat, not an LGD district; successor {tgt}",
                        reason="Lok Sabha seat, not a revenue district; retires once empty"))
        plan.append(f"LS-DISTRICT {did} '{dist[did]['name']}' ({mem[did]} members) -> {tgt}")
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2
    phase_e, e_lines = [], []
    if "--villages" in opts:
        vrows = list(csv.DictReader(open(opts["--villages"], encoding="utf-8")))
        master_v = {v["id"] for t, _ in teh.values() for v in t.get("villages") or []}
        listed = {r["village_id"] for r in vrows}
        if listed != master_v:
            stop.append(f"--villages file does not match this master ({len(listed)} villages listed, {len(master_v)} in "
                        "the master): re-run odisha_village_check.py on this master")
        for r in vrows:
            if r["status"] != "HOME" or r["tehsil_id"] in HELD:
                phase_e.append({"village_id": r["village_id"], "village": r["village"], "status": r["status"] + (" (held seat)" if r["tehsil_id"] in HELD else ""),
                                "tehsil_now": r["tehsil_id"], "tehsil_after_phase_d": final.get(r["tehsil_id"], ""),
                                "lgd_subdistrict": r["lgd_subdistrict"], "lgd_subdistrict_code": r["lgd_subdistrict_code"],
                                "lgd_village_code": r["lgd_village_code"]})
        sc = Counter(r["status"] for r in phase_e)
        e_lines.append("Phase E tracking (no village moves in Phase D): " + ", ".join(f"{k} {v}" for k, v in sorted(sc.items())))
        for tid in sorted(AMBIGUOUS_DEST, key=id_key):
            other = Counter(r["lgd_subdistrict"] for r in phase_e if r["tehsil_now"] == tid and r["status"] == "ELSEWHERE")
            if other:
                e_lines.append(f"  {tid} '{teh[tid][0]['name']}' -> {final.get(tid)}: stays with "
                               + ", ".join(f"{n} villages of LGD {k}" for k, n in other.most_common(3)) + " until Phase E")
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2
    c = Counter((o["step"], o["op"], o["category"]) for o in ops)
    n_d = len(dist) + c[("1", "add", "District")] - c[("5", "merge", "District")]
    n_t = len(teh) - c[("2", "merge", "Tehsil")] - c[("4", "merge", "Tehsil")]
    n_v = sum(nvill.values()) - n_vmerge
    n_x = sum(1 for o in ops if o["op"] != "add")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "or_ops.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(ops)
    before = {"state": STATE, "ids": sorted(state_ids(state), key=id_key), "villages": n_v,
              "other_crosswalk_rows": n_other, "other_crosswalk_digest": digest,
              "expected": {"districts": n_d, "tehsils": n_t, "crosswalk_rows": n_x}, "final": final}
    (out / "or_before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")
    summary = [f"ops: {len(ops)} = " + ", ".join(f"step {s} {o} {cat} {n}" for (s, o, cat), n in sorted(c.items())),
               f"expected after: {n_d} districts, {n_t} tehsils, {n_v} villages ({sum(nvill.values())} - {n_vmerge} twin merges), "
               f"{n_x} new crosswalk rows; other crosswalk rows untouched: {n_other} (digest {digest[:12]})",
               f"tehsils staying in place: {sum(1 for p in plan if p.startswith('STAY'))}"]
    summary += e_lines
    summary.append(f"held seats (Phase E): {len(HELD)}; moved with their Lok Sabha district's successor: "
                   f"{sum(1 for p in plan if p.startswith('HELD-MOVE'))}")
    with open(out / "or_units.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(unit_rows[0]) if unit_rows else ["tehsil_id"])
        w.writeheader()
        w.writerows(unit_rows)
    summary.append(f"VILLAGE CHECK units by rule F4: {sum(1 for u in unit_rows if u['outcome'] != 'HELD')} retire into a tehsil, "
                   f"{sum(1 for u in unit_rows if u['outcome'] == 'HELD')} held; plus {len(EXPLICIT_MERGE)} owner-named one-village units")
    if erode_rows:
        with open(out / "or_twin_pairs.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(erode_rows[0]))
            w.writeheader()
            w.writerows(erode_rows)
    if phase_e:
        with open(out / "or_phase_e_villages.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(phase_e[0]))
            w.writeheader()
            w.writerows(phase_e)
        before["phase_e_villages"] = len(phase_e)
        (out / "or_before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")
    (out / "or_plan.txt").write_text("\n".join(summary + [""] + plan) + "\n", encoding="utf-8")
    print("\n".join(plan))
    print()
    print("\n".join(summary))
    print(f"wrote {out / 'or_ops.csv'}, {out / 'or_before.json'}, {out / 'or_plan.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
