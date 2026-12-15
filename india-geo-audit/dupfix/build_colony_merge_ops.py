"""Delhi colony duplicates (2026-12-15): builds the merge ops list. READ-ONLY: opens the master to
read and the database with mode=ro; writes only the three output files named below.

Scope (owner, Option A): Delhi only, village level only, groups of villages under ONE tehsil whose
names are IDENTICAL after normalize() and that a merge created (at least one id does not start
with its tehsil's id). Everything else is reported as held, never merged:
  - pairs equal only once spaces are dropped ("Darya Ganj" / "Daryaganj"): ward table needed;
  - same-name groups outside Delhi, at any level: Phase D, per-state LGD check.

Survivor (owner's rule): members = users whose present OR birth chain names the village id.
  exactly one side with members -> that side survives;
  two or more sides with members -> the lowest id among THOSE sides survives;
  no side with members           -> the lowest id survives.
Lowest id = segment by segment, hex segments as numbers (CS.DL.7.4.C < CS.DL.7.14.12).
A group of three gives two merge rows into the same survivor (two crosswalk rows, one per
retired id); a group of two gives one.

  "$PY" india-geo-audit/dupfix/build_colony_merge_ops.py <master.json> <database.db> [out dir]

Writes to [out dir] (default /tmp/qm_dupfix):
  colony_merge_ops.csv      the ops, in the Phase C ops format (run with run_phase_c.py --ops)
  survivors.txt             one line per group: survivor X kept (members: N); Y retired (members: M)
  delhi_villages_before.txt every Delhi village id in the master now (verify uses it: gone == mapped)
Exit 0 when built; 2 when the master/DB disagree with what the plan expects (nothing written).
"""
import csv
import json
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

STATE = "CS.DL"


def normalize(name):
    """NFKC, lowercase, every character that is not a letter/mark/digit becomes a space, runs of
    spaces collapse to one, ends trimmed. Nothing else."""
    s = unicodedata.normalize("NFKC", name or "").lower()
    s = "".join(ch if unicodedata.category(ch)[0] in "LMN" else " " for ch in s)
    return re.sub(r"\s+", " ", s).strip()


def id_key(i):
    out = []
    for seg in i.split("."):
        try:
            out.append((0, int(seg, 16), seg))
        except ValueError:
            out.append((1, 0, seg))
    return out


def chain_ids(raw):
    try:
        loc = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return set()
    if isinstance(loc, dict):
        return {n.get("id") for n in loc.values() if isinstance(n, dict) and n.get("id")}
    if isinstance(loc, list):
        return {n.get("id") for n in loc if isinstance(n, dict) and n.get("id")}
    return set()


def delhi_tehsils(master_path):
    m = json.loads(Path(master_path).read_text(encoding="utf-8"))
    india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    for z in india.get("Zones") or []:
        for s in z.get("States") or []:
            if s["id"] == STATE:
                for d in s.get("Districts") or []:
                    for t in d.get("tehsils") or []:
                        yield t
                return


def members_by_id(conn, ids):
    """{village id: distinct users whose present or birth chain names it}"""
    ids = set(ids)
    users = defaultdict(set)
    for uid, p, b in conn.execute("SELECT id, present_location_json, birth_location_json FROM users"):
        for i in (chain_ids(p) | chain_ids(b)) & ids:
            users[i].add(uid)
    return {i: len(users[i]) for i in ids}


def pick_survivor(ids, members):
    with_m = [i for i in ids if members[i] > 0]
    pool = with_m if with_m else ids
    why = ("only side with members" if len(with_m) == 1 else
           f"{len(with_m)} sides with members -> lowest id among them" if with_m else "no members on any side -> lowest id")
    return min(pool, key=id_key), why


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    master, db = argv[0], argv[1]
    out = Path(argv[2] if len(argv) > 2 else "/tmp/qm_dupfix")
    groups, held, all_ids = [], [], []
    for t in delhi_tehsils(master):
        by_key, by_sq = defaultdict(list), defaultdict(set)
        for v in t.get("villages") or []:
            all_ids.append(v["id"])
            k = normalize(v.get("name"))
            by_key[k].append(v)
            by_sq[k.replace(" ", "")].add(k)
        for k, vs in by_key.items():
            if len(vs) < 2:
                continue
            ids = sorted((v["id"] for v in vs), key=id_key)
            if all(i.startswith(t["id"] + ".") for i in ids):
                held.append(f"HELD native (not created by a merge) under {t['id']}: {' | '.join(ids)}")
                continue
            groups.append((t, k, vs))
        for sq, keys in by_sq.items():
            if len(keys) > 1:
                held.append(f"HELD spacing-only under {t['id']}: {' / '.join(sorted(keys))}")
    if not groups:
        print("STOP: no Delhi colony groups found in this master")
        return 2
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    ids = [v["id"] for _, _, vs in groups for v in vs]
    members = members_by_id(conn, ids)
    have = {r[0] for r in conn.execute(
        f"SELECT id FROM india_villages WHERE id IN ({','.join('?' * len(ids))})", ids)}
    missing = sorted(set(ids) - have, key=id_key)
    retired_already = [r[0] for r in conn.execute(
        f"SELECT retired_id FROM location_id_history WHERE retired_id IN ({','.join('?' * len(ids))})", ids)] \
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'location_id_history'").fetchone() else []
    if missing or retired_already:
        print(f"STOP: ids not in india_villages: {missing[:20]}; ids already in the crosswalk: {retired_already[:20]}")
        return 2
    out.mkdir(parents=True, exist_ok=True)
    rows, lines = [], []
    groups.sort(key=lambda g: (id_key(g[0]["id"]), g[1]))
    for t, k, vs in groups:
        gids = [v["id"] for v in vs]
        surv, why = pick_survivor(gids, members)
        name = {v["id"]: v["name"] for v in vs}
        retired = sorted((i for i in gids if i != surv), key=id_key)
        lines.append(f"{t['id']} '{t['name']}' key '{k}': survivor {surv} '{name[surv]}' kept (members: {members[surv]}); "
                     + "; ".join(f"{i} '{name[i]}' retired (members: {members[i]})" for i in retired) + f"  [{why}]")
        for i in retired:
            rows.append({"step": "1", "op": "merge", "category": "Village", "id": i, "name": name[i], "parent": "",
                         "new_id": "", "into": surv,
                         "evidence": f"same name after normalize ('{k}') under tehsil {t['id']} {t['name']}; "
                                     f"members: survivor {members[surv]}, retired {members[i]} ({why})",
                         "reason": "colony listed twice after the Phase B tehsil merge; owner rule 2026-12-15"})
    with open(out / "colony_merge_ops.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["step", "op", "category", "id", "name", "parent", "new_id", "into", "evidence", "reason"])
        w.writeheader()
        w.writerows(rows)
    (out / "survivors.txt").write_text("\n".join(lines + [""] + held) + "\n", encoding="utf-8")
    (out / "delhi_villages_before.txt").write_text("\n".join(sorted(all_ids, key=id_key)) + "\n", encoding="utf-8")
    sizes = defaultdict(int)
    for _, _, vs in groups:
        sizes[len(vs)] += 1
    print("\n".join(lines))
    print()
    print("\n".join(held))
    print(f"\ngroups to merge: {len(groups)} (" + ", ".join(f"{n} of size {s}" for s, n in sorted(sizes.items()))
          + f"); merge rows (= crosswalk rows): {len(rows)}; held: {len(held)}")
    print(f"survivor chosen by members: {sum(1 for l in lines if 'only side with members' in l or 'sides with members' in l)}; "
          f"by lowest id with no members: {sum(1 for l in lines if 'no members on any side' in l)}")
    print(f"Delhi villages now: {len(all_ids)}; after the merges: {len(all_ids) - len(rows)}")
    print(f"wrote {out / 'colony_merge_ops.csv'}, {out / 'survivors.txt'}, {out / 'delhi_villages_before.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
