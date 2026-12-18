"""West Bengal Phase D ops list (2026-12-18). READ-ONLY: reads the master, the evidence CSVs and the LGD village
extract in this folder, the village check output and the database (mode=ro); writes only the output files below.

  python3 india-geo-audit/phaseD/wb/build_wb_ops.py <master.json> <database.db> [out dir]
      [--villages villages.csv]          (wb_village_check.py output, run on the SAME master)
      [--tehsils CSV] [--districts CSV]  (defaults: the evidence files in this folder)

Owner decisions applied (2026-12-18):
  - 12 LGD districts added (ES.WB.2B-36, incl. Kolkata 2D which holds only held seats: LGD Kolkata has no
    sub-districts); 31 Lok Sabha districts retire last, once empty (Srerampur -> Howrah; Dum Dum -> North 24
    Parganas, Jadavpur -> South 24 Parganas, Kolkata Dakshin/Uttar -> Kolkata by hand);
  - 14 spelling twins (one side empty in each): the side with members survives, else the LOWER id (owner);
  - 58 SPLIT BLOCK tehsils (LGD X - I / X - II) move to their LGD district now, name and villages unchanged;
    the halves are split in Phase E;
  - 30 empty seats retire into their evidence target (Chunchura, Saptagram -> Polba-Dadpur; Asansol Uttar,
    Kulti -> Salanpur; Bandwan -> Barabazar);
  - HELD for Phase E (no merge): the 46 urban seats without AC village data, Jangipur seat ES.WB.9.2, the
    26 seats that hold villages (rule F4: every top LGD block must be [not in master], else STOP), and
    Kolkata ES.WB.5.8 (in Raiganj). A held unit moves (new id) when its district retires or when its AC data
    names one other LGD district: to that district, else to its Lok Sabha district's successor; Jadavpur
    15.5 and Tollyganj 15.7 go to Kolkata (KMC wards).
No village moves (Phase E).

Order: 1 add districts, 2 twin merges, 3 tehsil moves (incl. split blocks and held units), 4 seat retirements,
5 district retirements. Phase C ops format; run with india-geo-audit/phaseC/run_phase_c.py --ops.

Writes to [out dir] (default /tmp/qm_wb_ops): wb_ops.csv, wb_before.json (for verify_phase_d.py),
wb_plan.txt, wb_units.csv (the 26 seats with villages: scores), wb_phase_e_villages.csv (with --villages).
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
STATE = "ES.WB"
AMBIGUOUS_DEST = {}
DISTRICT_NAME = {}
HELD_FIXED = {"ES.WB.9.2", "ES.WB.5.8"}             # Jangipur seat (town in Raghunathganj - I, not in master); Kolkata unit in Raiganj
HELD_DEST = {"ES.WB.15.5": "ES.WB.2D", "ES.WB.15.7": "ES.WB.2D"}   # Jadavpur, Tollyganj: Kolkata wards
KEEP_HAND = set()
HAND_SEATS = {}
HELD = set()
SEAT_TARGET = {}
EXPLICIT_MERGE = {}
N_SEATS_WITH_VILLAGES = 26
DUP_SEATS = {"ES.WB.2.2", "ES.WB.2.3", "ES.WB.C.6", "ES.WB.C.7", "ES.WB.D.3", "ES.WB.D.5", "ES.WB.D.6", "ES.WB.E.4", "ES.WB.E.5",
             "ES.WB.F.5", "ES.WB.F.6", "ES.WB.13.5", "ES.WB.13.6", "ES.WB.13.7", "ES.WB.14.7", "ES.WB.15.1", "ES.WB.15.2",
             "ES.WB.15.3", "ES.WB.15.6"}               # owner: hold both/all of each duplicate seat group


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
    out = Path(pos[2] if len(pos) > 2 else "/tmp/qm_wb_ops")
    tev = list(csv.DictReader(open(opts.get("--tehsils", HERE / "wb_tehsils_evidence.csv"), encoding="utf-8")))
    dev = list(csv.DictReader(open(opts.get("--districts", HERE / "wb_districts_evidence.csv"), encoding="utf-8")))
    state = load_state(master)
    dist = {d["id"]: d for d in state.get("Districts") or []}
    teh = {t["id"]: (t, d) for d in state.get("Districts") or [] for t in d.get("tehsils") or []}
    stop = []
    # --- evidence vs master ------------------------------------------------------------------
    ev_t = {r["tehsil_id"]: r for r in tev}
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
    # 2. twins (owner: members side survives, else the lower id; every pair has one empty side)
    retired_into, erode_rows, n_vmerge = {}, [], 0
    for r in tev:
        if not r["verdict"].startswith("MERGE"):
            continue
        a, b = r["tehsil_id"], r["target"]
        if nvill[a] and nvill[b]:
            stop.append(f"twin {a}/{b}: both have villages ({nvill[a]}/{nvill[b]}); owner reviewed one-empty-side twins only")
            continue
        with_m = [x for x in (a, b) if mem[x]]
        surv = with_m[0] if len(with_m) == 1 else sorted((a, b), key=id_key)[0]
        ret = b if surv == a else a
        retired_into[ret] = surv
        ops.append(dict(step="2", op="merge", category="Tehsil", id=ret, name=teh[ret][0]["name"], parent="", new_id="",
                        into=surv, evidence=f"same LGD sub-district {r['lgd_subdistrict']} ({r['lgd_code']}, {r['lgd_district']})",
                        reason=f"spelling twin; owner 2026-12-18: lower id survives ({surv} has {nvill[surv]} villages, {ret} has {nvill[ret]}; villages move with ids unchanged)"))
        plan.append(f"TWIN   {ret} '{teh[ret][0]['name']}' ({nvill[ret]} villages, {mem[ret]} members) -> {surv} "
                    f"'{teh[surv][0]['name']}' ({nvill[surv]} villages, {mem[surv]} members)")
    # 2c. VILLAGE CHECK units: top LGD sub-district by village names (same scoring as the village check)
    lgd = list(csv.DictReader(open(HERE / "lgd_wb_villages.csv", encoding="utf-8")))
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
        if r["verdict"] != "VILLAGE CHECK" or tid in HELD_FIXED or r["note"].startswith("SPLIT BLOCK"):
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
        if not seat:
            stop.append(f"{tid}: VILLAGE CHECK unit that is neither a seat nor a split block")
        if tgt:
            stop.append(f"seat {tid} '{teh[tid][0]['name']}': top LGD block {sub_name[top][0]} IS in the master ({tgt}); owner gate = all 26 held, halt for owner's call")
        held.add(tid)
        unit_rows.append({"tehsil_id": tid, "tehsil": teh[tid][0]["name"], "district": teh[tid][1]["id"], "seat": "yes" if seat else "no",
                          "villages": len(names), "candidates": "; ".join(f"{sub_name[c][0]} ({sub_name[c][1]}) {score[c]}"
                                                                         + (f" [ours {','.join(sorted(ours_of.get(c, []), key=id_key))}]" if ours_of.get(c) else " [not in master]") for c in cands),
                          "outcome": f"RETIRE INTO {tgt}" if tgt else "HELD", "why": why})
    if len(unit_rows) != N_SEATS_WITH_VILLAGES:
        stop.append(f"seats with villages: {len(unit_rows)} (owner reviewed {N_SEATS_WITH_VILLAGES})")
    held |= {r["tehsil_id"] for r in tev if r["verdict"] == "RETIRE-SEAT (target needs hand check)"}
    if not DUP_SEATS <= held:
        stop.append(f"duplicate seats not held: {sorted(DUP_SEATS - held, key=id_key)}")
    HELD.clear()
    HELD.update(held)
    lgd_name_id = {r["lgd_name"]: r["id"] for r in dev if r["verdict"] in ("KEEP", "ADD")}

    def held_dest(r):
        tid = r["tehsil_id"]
        if tid in HELD_DEST:
            return HELD_DEST[tid], "owner 2026-12-18: Kolkata ward seat"
        ds = {m for m in re.findall(r"\(([^()=;]+)\)=\d+", r["note"] or "")}
        if len(ds) == 1 and next(iter(ds)) in lgd_name_id:
            d = next(iter(ds))
            return lgd_name_id[d], f"its assembly seat lies in LGD district {d}"
        cur = teh[tid][1]["id"]
        if cur in ret_d:
            return ret_d[cur], f"its Lok Sabha district {cur} retires into {ret_d[cur]}"
        return cur, ""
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
        if tid in retired_into or (r["verdict"].startswith("RETIRE-SEAT") and tid not in HELD):
            continue
        if tid in HELD:
            cur = teh[tid][1]["id"]
            did, why_d = held_dest(r)
            if did != cur:
                nid = new_id(did)
                final[tid] = nid
                ops.append(dict(step="3", op="reparent", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent=did,
                                new_id=nid, into="", evidence=why_d,
                                reason="HELD for Phase E (owner 2026-12-18); moves with its villages, no merge"))
                plan.append(f"HELD-MOVE {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid} (Phase E)")
            else:
                final[tid] = tid
                plan.append(f"HELD   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) stays in {cur} (Phase E)")
            continue
        split = r["verdict"] == "VILLAGE CHECK" and r["note"].startswith("SPLIT BLOCK")
        if r["verdict"] in ("HAND CHECK", "VILLAGE CHECK") and not split:
            stop.append(f"{tid}: {r['verdict']} row left")
            continue
        did = dest_of(r).split()[0] if split else dest_of(r)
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
                                  if not split else r["note"][:300]),
                        reason=("tehsil under the wrong district" if not split else
                                "split block (owner 2026-12-18): moves to its LGD district now; the I/II halves are split in Phase E")))
        plan.append(("SPLIT  " if split else "MOVE   ") + f"{tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid}")
    for ret, surv in retired_into.items():
        final[ret] = final.get(surv, surv)
    # 4. seats
    for r in sorted(tev, key=lambda r: id_key(r["tehsil_id"])):
        tid = r["tehsil_id"]
        if tid in SEAT_TARGET:
            r = dict(r, target=SEAT_TARGET[tid], note="owner 2026-12-18: city seat retires into the city tehsil")
        elif not r["verdict"].startswith("RETIRE-SEAT") or tid in HELD:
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
                        "the master): re-run wb_village_check.py on this master")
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
    with open(out / "wb_ops.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(ops)
    before = {"state": STATE, "ids": sorted(state_ids(state), key=id_key), "villages": n_v,
              "other_crosswalk_rows": n_other, "other_crosswalk_digest": digest,
              "expected": {"districts": n_d, "tehsils": n_t, "crosswalk_rows": n_x}, "final": final}
    (out / "wb_before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")
    summary = [f"ops: {len(ops)} = " + ", ".join(f"step {s} {o} {cat} {n}" for (s, o, cat), n in sorted(c.items())),
               f"expected after: {n_d} districts, {n_t} tehsils, {n_v} villages ({sum(nvill.values())} - {n_vmerge} village merges), "
               f"{n_x} new crosswalk rows; other crosswalk rows untouched: {n_other} (digest {digest[:12]})",
               f"tehsils staying in place: {sum(1 for p in plan if p.startswith('STAY'))}"]
    summary += e_lines
    summary.append(f"held seats (Phase E): {len(HELD)}; moved with their Lok Sabha district's successor: "
                   f"{sum(1 for p in plan if p.startswith('HELD-MOVE'))}")
    with open(out / "wb_units.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(unit_rows[0]) if unit_rows else ["tehsil_id"])
        w.writeheader()
        w.writerows(unit_rows)
    summary.append(f"seats with villages (rule F4, owner gate all held): {len(unit_rows)}, held {sum(1 for u in unit_rows if u['outcome'] == 'HELD')}; "
                   f"split blocks moved/staying: {sum(1 for p in plan if p.startswith('SPLIT'))}/{sum(1 for p in plan if p.startswith('STAY') and 'split' in p)}")
    if erode_rows:
        with open(out / "wb_twin_pairs.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(erode_rows[0]))
            w.writeheader()
            w.writerows(erode_rows)
    if phase_e:
        with open(out / "wb_phase_e_villages.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(phase_e[0]))
            w.writeheader()
            w.writerows(phase_e)
        before["phase_e_villages"] = len(phase_e)
        (out / "wb_before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")
    (out / "wb_plan.txt").write_text("\n".join(summary + [""] + plan) + "\n", encoding="utf-8")
    print("\n".join(plan))
    print()
    print("\n".join(summary))
    print(f"wrote {out / 'wb_ops.csv'}, {out / 'wb_before.json'}, {out / 'wb_plan.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
