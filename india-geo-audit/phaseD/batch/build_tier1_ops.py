"""Phase D ops lists for the Tier 1 states (2026-12-19), one state per run. READ-ONLY: reads the master,
the batch evidence of the state (NN_<state>/), its LGD village extract and the database (mode=ro);
writes only the output files below.

  python3 india-geo-audit/phaseD/batch/build_tier1_ops.py --state CS.AN <master.json> <database.db> [out dir]

Out dir default /tmp/qm_tier1/<state>: <state>_ops.csv (Phase C ops format; run with
india-geo-audit/phaseC/run_phase_c.py --ops), <state>_before.json (for verify_phase_d.py) and
<state>_plan.txt. Exit 0 when built; 2 when something does not match the evidence or a gate (STOP,
nothing written). CS.LD is a no-op (owner): the builder confirms that and writes no ops.

Owner decisions 2026-12-19 (Tier 1 village check reviewed), one block per state in CONFIG below:
  CS.AN  add Nicobars / North And Middle Andaman / South Andamans; CS.AN.1 retires into South Andamans
         (new id, crosswalk; chosen over renaming CS.AN.1 so no stale translated name stays on it);
         Nancowry twin CS.AN.1.8 -> CS.AN.1.D (owner: larger side survives) + the one-village merges
         (gate 5; the owner's named survivor overrides the evidence twin row); Kamorta, Katchal, Teressa-Chowra HELD (Katchal + Teressa = copies of Nancowry), and
         because their district retires they move to Nicobars with new ids; the rest move to their district.
  CS.CH  SDM East CS.CH.1.2 + SDM South CS.CH.1.3 -> SDM Central CS.CH.1.1 (villages move, ids unchanged).
  CS.DN  Nagar Haveli CS.DN.1.2 -> Dadra CS.DN.1.1.
  CS.DD  add Daman + Diu; the two tehsils move; CS.DD.1 retires into Daman.
  CS.PY  Mahe Taluk / Yanam Taluk -> CS.PY.1.1D / CS.PY.1.1E; CS.PY.2 + CS.PY.3 retire into CS.PY.1;
         add Karaikal, Thirunallar moves there; 6 seats with villages retire into the owner's targets;
         16 seats HELD (Karaikal North/South + Neravy move to Karaikal with new ids, owner); 3 empty seats
         retire into Villianur.
  CS.LA  add 7 districts; evidence moves; Diskit Nubra CS.LA.1.5 HELD.
  WS.GA  add Kushavati; evidence moves; HELD: every seat with villages, every VILLAGE CHECK row and the
         non-seat copies (gate 4); the 5 empty seats retire into their evidence target (listed for the owner).
  CS.SK  add 6 districts; Gangtok CS.SK.1.1B moves; every other unit HELD and, as CS.SK.1 retires, moves to
         the LGD district of its assembly seat (step 1 AC overlap), else of its top LGD village match,
         else to the successor (Gangtok); CS.SK.1 retires into Gangtok.
Rules as in the first six states: twin survivors = members side, else the lower id (unless the owner
named one); in a merged twin the surviving tehsil's village survives (owner); a held unit moves only when
its district retires or the owner named a district for it; no village moves in Phase D.

Order: 1 add districts, 2 tehsil merges (twins, owner merges, seats; into the survivor's current id),
2b village merges, 3 tehsil moves (new ids; held units of a retiring district too), 5 district retirements.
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
SK_AC = {  # step 1 assembly-constituency overlap: main LGD district (share %)
    "CS.SK.1.1": "Gyalshing", "CS.SK.1.2": "Gyalshing", "CS.SK.1.3": "Gyalshing", "CS.SK.1.4": "Gyalshing",
    "CS.SK.1.5": "Soreng", "CS.SK.1.6": "Soreng", "CS.SK.1.7": "Soreng", "CS.SK.1.8": "Soreng",
    "CS.SK.1.9": "Namchi", "CS.SK.1.A": "Namchi", "CS.SK.1.B": "Namchi", "CS.SK.1.C": "Namchi", "CS.SK.1.D": "Namchi",
    "CS.SK.1.E": "Namchi", "CS.SK.1.F": "Namchi", "CS.SK.1.11": "Gangtok", "CS.SK.1.12": "Pakyong", "CS.SK.1.13": "Pakyong",
    "CS.SK.1.14": "Pakyong", "CS.SK.1.15": "Pakyong", "CS.SK.1.17": "Gangtok", "CS.SK.1.18": "Gangtok", "CS.SK.1.19": "Gangtok",
    "CS.SK.1.1A": "Gangtok", "CS.SK.1.1C": "Gangtok", "CS.SK.1.1D": "Mangan", "CS.SK.1.1E": "Mangan", "CS.SK.1.1F": "Mangan"}
CONFIG = {
    "CS.LD": {"noop": True},
    "CS.AN": {"retire_d": {"CS.AN.1": "CS.AN.4"}, "twins": {"CS.AN.1.8": "CS.AN.1.D"}, "village_merges": {"CS.AN.1.8": 5},
              "held": {"CS.AN.1.9", "CS.AN.1.A", "CS.AN.1.B"}, "copies": {"CS.AN.1.A", "CS.AN.1.B"},
              "held_dest": {"CS.AN.1.9": "CS.AN.2", "CS.AN.1.A": "CS.AN.2", "CS.AN.1.B": "CS.AN.2"}},
    "CS.CH": {"merges": {"CS.CH.1.2": "CS.CH.1.1", "CS.CH.1.3": "CS.CH.1.1"}, "stay": {"CS.CH.1.1"}},
    "CS.DN": {"merges": {"CS.DN.1.2": "CS.DN.1.1"}, "stay": {"CS.DN.1.1"}},
    "CS.DD": {},
    "CS.PY": {"merges": {"CS.PY.1.3": "CS.PY.1.5", "CS.PY.1.6": "CS.PY.1.1F", "CS.PY.1.C": "CS.PY.1.1F",
                         "CS.PY.1.15": "CS.PY.1.17", "CS.PY.1.16": "CS.PY.1.17", "CS.PY.1.18": "CS.PY.1.19"},
              "held": {"CS.PY.1.7", "CS.PY.1.8", "CS.PY.1.9", "CS.PY.1.A", "CS.PY.1.B", "CS.PY.1.D", "CS.PY.1.E", "CS.PY.1.F",
                       "CS.PY.1.10", "CS.PY.1.11", "CS.PY.1.12", "CS.PY.1.13", "CS.PY.1.14", "CS.PY.1.1A", "CS.PY.1.1B", "CS.PY.1.1C"},
              "empty_seats": 3,
              "held_dest": {"CS.PY.1.1A": "CS.PY.4", "CS.PY.1.1B": "CS.PY.4", "CS.PY.1.1C": "CS.PY.4"}},
    "CS.LA": {"held": {"CS.LA.1.5"}},
    "WS.GA": {"hold_village_check": True, "hold_seats_with_villages": True, "copies_count": 4, "empty_seats": 5},
    "CS.SK": {"hold_village_check": True, "held": {"CS.SK.1.20"}, "ac_dest": SK_AC, "empty_seats": 0},
}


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


def main(argv):
    st, pos, it = None, [], iter(argv)
    for a in it:
        if a == "--state":
            st = next(it)
        else:
            pos.append(a)
    if st not in CONFIG or len(pos) < 2:
        print(__doc__)
        print(f"--state must be one of {sorted(CONFIG)}")
        return 2
    cfg = CONFIG[st]
    folder = next(p for p in HERE.iterdir() if p.is_dir() and p.name.endswith("_" + st))
    master, db = pos[0], pos[1]
    out = Path(pos[2] if len(pos) > 2 else f"/tmp/qm_tier1/{st}")
    tev = list(csv.DictReader(open(folder / f"{st}_tehsils_evidence.csv", encoding="utf-8")))
    dev = list(csv.DictReader(open(folder / f"{st}_districts_evidence.csv", encoding="utf-8")))
    lgd = list(csv.DictReader(gzip.open(folder / f"{st}_lgd_villages.csv.gz", "rt", encoding="utf-8")))
    state = load_state(master, st)
    dist = {d["id"]: d for d in state.get("Districts") or []}
    teh = {t["id"]: (t, d) for d in state.get("Districts") or [] for t in d.get("tehsils") or []}
    ev = {r["tehsil_id"]: r for r in tev}
    stop = []
    if {k: r["our_district"].split()[0] for k, r in ev.items()} != {k: d["id"] for k, (t, d) in teh.items()}:
        stop.append("the master's tehsils (or their districts) differ from the evidence table")
    keep_d = {r["id"] for r in dev if r["verdict"] == "KEEP"}
    add_rows = [r for r in dev if r["verdict"] == "ADD"]
    ret_d = {r["id"]: r["crosswalk_to"].split()[0] for r in dev if r["verdict"].startswith("RETIRE")}
    ret_d.update(cfg.get("retire_d", {}))
    if set(dist) != keep_d | set(ret_d):
        stop.append(f"districts in master {sorted(dist, key=id_key)} != KEEP + RETIRE in the evidence")
    if {r["id"] for r in add_rows} & set(dist):
        stop.append("ADD ids already in the master")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    n_other, digest, retired_ids = crosswalk_digest(conn, st)
    nvill = {i: len(t.get("villages") or []) for i, (t, _) in teh.items()}
    vids = [v["id"] for t, _ in teh.values() for v in t.get("villages") or []]
    mem = members(conn, list(teh) + list(dist) + vids)
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2
    if cfg.get("noop"):
        bad = [r["tehsil_id"] for r in tev if r["verdict"] != "KEEP"] + [r["id"] for r in dev if r["verdict"] != "KEEP"]
        if bad:
            print(f"STOP: {st} is a no-op by owner decision, but the evidence has non-KEEP rows: {bad}")
            return 2
        print(f"{st}: no-op (owner 2026-12-19): {len(dist)} district(s), {len(teh)} tehsils all KEEP, {sum(nvill.values())} villages; no ops written")
        return 0

    # LGD village index (top candidate for held units without AC data)
    by_name = {}
    sub_district = {}
    for r in lgd:
        by_name.setdefault(norm(r["village_name"]), set()).add(r["subdistrict_code"])
        sub_district[r["subdistrict_code"]] = r["district_name"]
    lgd_name_id = {r["lgd_name"]: r["id"] for r in dev if r["verdict"] in ("KEEP", "ADD")}

    def top_district(tid):
        hits = Counter(c for v in teh[tid][0].get("villages") or [] for c in by_name.get(norm(v.get("name")), ()))
        if not hits:
            return None
        return sub_district[max(sorted(hits), key=lambda c: hits[c])]

    # copies: non-seat tehsils whose village names are >= 90% in ONE other tehsil (same test as the village check)
    names_of = {i: {norm(v.get("name")) for v in t.get("villages") or []} for i, (t, _) in teh.items()}
    holders = {}
    for i, ns in names_of.items():
        for k in ns:
            holders.setdefault(k, set()).add(i)
    twins = dict(cfg.get("twins", {}))
    for r in tev:
        named = set(cfg.get("twins", {})) | set(cfg.get("twins", {}).values())
        if r["verdict"].startswith("MERGE") and not ({r["tehsil_id"], r["target"]} & named):
            a, b = r["tehsil_id"], r["target"]
            with_m = [x for x in (a, b) if mem[x]]
            surv = with_m[0] if len(with_m) == 1 else sorted((a, b), key=id_key)[0]
            twins[b if surv == a else a] = surv
    merges = dict(cfg.get("merges", {}))
    copies = set()
    for i, ns in names_of.items():
        if not ns or ev[i]["kind"].startswith("assembly seat") or i in twins or i in merges:
            continue
        overlap = Counter(o for k in ns for o in holders[k] if o != i)
        if overlap and overlap.most_common(1)[0][1] / len(ns) >= 0.9:
            copies.add(i)
    if "copies" in cfg and copies != cfg["copies"]:
        stop.append(f"non-seat copies {sorted(copies, key=id_key)} != owner's {sorted(cfg['copies'], key=id_key)}")
    if "copies_count" in cfg and len(copies) != cfg["copies_count"]:
        stop.append(f"non-seat copies: {len(copies)} {sorted(copies, key=id_key)} (owner reviewed {cfg['copies_count']})")

    held = set(cfg.get("held", set())) | copies
    if cfg.get("hold_village_check"):
        held |= {r["tehsil_id"] for r in tev if r["verdict"] == "VILLAGE CHECK"}
    if cfg.get("hold_seats_with_villages"):
        held |= {i for i in teh if ev[i]["kind"].startswith("assembly seat") and nvill[i]}
    stay = set(cfg.get("stay", set()))
    seat_merges = {r["tehsil_id"]: (r["target"] or "").split()[0] for r in tev
                   if r["verdict"].startswith("RETIRE-SEAT") and r["tehsil_id"] not in held and r["tehsil_id"] not in merges}
    for tid, tgt in seat_merges.items():
        if nvill[tid]:
            stop.append(f"seat {tid} has {nvill[tid]} villages (expected 0)")
        if not tgt:
            stop.append(f"seat {tid}: target needs a hand check")
    if "empty_seats" in cfg and len(seat_merges) != cfg["empty_seats"]:
        stop.append(f"empty seats retiring: {len(seat_merges)} (owner reviewed {cfg['empty_seats']})")
    all_merges = {**twins, **merges, **seat_merges}
    for ret, surv in all_merges.items():
        if surv not in teh:
            stop.append(f"merge {ret} -> {surv}: survivor not in the master")
        if surv in all_merges:
            stop.append(f"merge {ret} -> {surv}: survivor itself retires")
        if ret in held or (surv in held and ev[surv]["kind"].startswith("assembly seat")):
            stop.append(f"merge {ret} -> {surv}: {'it' if ret in held else 'the survivor (a seat)'} is held")
    for r in tev:
        tid = r["tehsil_id"]
        if tid in all_merges or tid in held or tid in stay:
            continue
        if r["verdict"] in ("VILLAGE CHECK", "HAND CHECK") or r["verdict"].startswith("RETIRE-SEAT"):
            stop.append(f"{tid} '{r['tehsil']}': {r['verdict']} row without an owner decision")
        elif not r["target_district"]:
            stop.append(f"{tid}: no destination district")
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2

    plan, ops = [], []
    for r in sorted(add_rows, key=lambda r: id_key(r["id"])):
        ops.append(dict(step="1", op="add", category="District", id=r["id"], name=r["lgd_name"], parent=st, new_id="", into="",
                        evidence=f"LGD district {r['lgd_name']} ({r['lgd_code']})", reason="real revenue district missing from master"))
        plan.append(f"ADD    {r['id']} '{r['lgd_name']}'")
    # 2. tehsil merges into the survivor's current id
    for ret, surv in sorted(all_merges.items(), key=lambda x: id_key(x[0])):
        r = ev[ret]
        kind = "twin" if ret in twins else "seat" if ret in seat_merges else "owner"
        why = {"twin": f"same LGD sub-district {r['lgd_subdistrict']} ({r['lgd_code']}); survivor {surv} ({'owner' if ret in cfg.get('twins', {}) else 'members side, else lower id'})",
               "seat": f"assembly seat, not a revenue unit (0 villages); evidence target {r['target']}",
               "owner": "owner 2026-12-19 after the village check: not a revenue unit; its villages move into the survivor, ids unchanged"}[kind]
        ops.append(dict(step="2", op="merge", category="Tehsil", id=ret, name=teh[ret][0]["name"], parent="", new_id="", into=surv,
                        evidence=r["note"][:300] or why, reason=why))
        plan.append(f"{kind.upper():6} {ret} '{teh[ret][0]['name']}' ({nvill[ret]} villages, {mem[ret]} members) -> {surv} '{teh[surv][0]['name']}'")
    # 2b. village merges inside merged twins: same name in both, ONE LGD village of that name in their sub-district
    n_vmerge, vplan = 0, []
    for ret, gate in cfg.get("village_merges", {}).items():
        surv = twins[ret]
        code = ev[surv]["lgd_code"] or ev[ret]["lgd_code"]
        lgd_count = Counter(norm(r["village_name"]) for r in lgd if r["subdistrict_code"] == code)
        a = {norm(v.get("name")): v for v in teh[ret][0].get("villages") or []}
        b = {norm(v.get("name")): v for v in teh[surv][0].get("villages") or []}
        pairs = [(a[k], b[k]) for k in sorted(set(a) & set(b)) if lgd_count[k] == 1]
        if len(pairs) != gate:
            stop.append(f"village merges {ret}+{surv}: {len(pairs)} one-LGD-village pairs (owner gate {gate})")
            continue
        for va, vb in pairs:
            sv, rv = vb, va   # owner 2026-12-19: the surviving tehsil's village survives
            ops.append(dict(step="2b", op="merge", category="Village", id=rv["id"], name=rv["name"], parent="", new_id="", into=sv["id"],
                            evidence=f"one LGD village of this name in sub-district {code}",
                            reason="same village listed in both Nancowry twins; the surviving tehsil's village survives (owner 2026-12-19)"))
            vplan.append(f"VILLAGE {rv['id']} '{rv['name']}' -> {sv['id']} '{sv['name']}'")
            n_vmerge += 1
    plan += vplan
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2
    # 3. moves
    final, next_idx = {}, {}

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
        if tid in all_merges:
            continue
        cur = teh[tid][1]["id"]
        if tid in held:
            if cur in ret_d or tid in cfg.get("held_dest", {}):
                if tid in cfg.get("held_dest", {}):
                    did, why = cfg["held_dest"][tid], "owner 2026-12-19: it lies in this LGD district"
                elif tid in cfg.get("ac_dest", {}):
                    did, why = lgd_name_id[cfg["ac_dest"][tid]], f"its assembly seat lies in LGD district {cfg['ac_dest'][tid]} (step 1 AC overlap)"
                elif top_district(tid) in lgd_name_id:
                    d = top_district(tid)
                    did, why = lgd_name_id[d], f"most of its village names are in LGD district {d}"
                else:
                    did, why = ret_d[cur], f"no AC or village data: its district {cur} retires into {ret_d[cur]}"
                nid = new_id(did)
                final[tid] = nid
                ops.append(dict(step="3", op="reparent", category="Tehsil", id=tid, name=teh[tid][0]["name"], parent=did, new_id=nid,
                                into="", evidence=why, reason="HELD for Phase E (owner 2026-12-19); moves to its LGD district with its villages, no merge"))
                plan.append(f"HELD-MOVE {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) {cur} -> {did} as {nid}: {why}")
            else:
                final[tid] = tid
                plan.append(f"HELD   {tid} '{teh[tid][0]['name']}' ({nvill[tid]} villages, {mem[tid]} members) stays in {cur} (Phase E)")
            continue
        did = cur if tid in stay else r["target_district"].split()[0]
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
    # 5. districts
    moved = {o["id"] for o in ops if o["category"] == "Tehsil"}
    for did, tgt in sorted(ret_d.items(), key=lambda x: id_key(x[0])):
        left = [t["id"] for t in dist[did].get("tehsils") or [] if t["id"] not in moved]
        if left:
            stop.append(f"district {did}: tehsils would stay behind: {left}")
            continue
        note = next((r["note"] for r in dev if r["id"] == did), "")
        ops.append(dict(step="5", op="merge", category="District", id=did, name=dist[did]["name"], parent="", new_id="", into=tgt,
                        evidence=note[:300] or f"no LGD district of this name; successor {tgt}",
                        reason="not an LGD revenue district; retires once empty (owner 2026-12-19)"))
        plan.append(f"DISTRICT {did} '{dist[did]['name']}' ({mem[did]} members) -> {tgt}")
    if stop:
        print("STOP:\n  " + "\n  ".join(stop))
        return 2
    c = Counter((o["step"], o["op"], o["category"]) for o in ops)
    n_d = len(dist) + c[("1", "add", "District")] - c[("5", "merge", "District")]
    n_t = len(teh) - c[("2", "merge", "Tehsil")]
    n_v = sum(nvill.values()) - n_vmerge
    n_x = sum(1 for o in ops if o["op"] != "add")
    clash = Counter()
    for ret, surv in all_merges.items():
        clash[surv] += len(names_of[ret] & names_of[surv])
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{st}_ops.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(ops)
    before = {"state": st, "ids": sorted(state_ids(state), key=id_key), "villages": n_v,
              "other_crosswalk_rows": n_other, "other_crosswalk_digest": digest,
              "expected": {"districts": n_d, "tehsils": n_t, "crosswalk_rows": n_x}, "final": final}
    (out / f"{st}_before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")
    summary = [f"{st}: ops {len(ops)} = " + ", ".join(f"step {s} {o} {cat} {n}" for (s, o, cat), n in sorted(c.items())),
               f"expected after: {n_d} districts, {n_t} tehsils, {n_v} villages ({sum(nvill.values())} - {n_vmerge} village merges), "
               f"{n_x} new crosswalk rows; other crosswalk rows untouched: {n_other} (digest {digest[:12]})",
               f"held (Phase E): {len(held)}, of which moved because their district retires: {sum(1 for p in plan if p.startswith('HELD-MOVE'))}"]
    if any(clash.values()):
        summary.append("same-name villages now side by side in a merge survivor (kept, Phase E): "
                       + ", ".join(f"{k} {v}" for k, v in sorted(clash.items(), key=lambda x: id_key(x[0])) if v))
    (out / f"{st}_plan.txt").write_text("\n".join(summary + [""] + plan) + "\n", encoding="utf-8")
    print("\n".join(plan))
    print()
    print("\n".join(summary))
    print(f"wrote {out / (st + '_ops.csv')}, {out / (st + '_before.json')}, {out / (st + '_plan.txt')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
