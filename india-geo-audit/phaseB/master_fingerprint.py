"""Read-only fingerprint of a Qumanity_Master.json, so the Mac master and production's
/data/Qumanity_Master.json can be compared without moving 120 MB around (2026-12-15).

Prints: file size and sha256; whether it is pretty-printed; a CANONICAL sha256 (keys sorted, no
whitespace) that is equal for two files holding the same data in different formatting; a digest
per country and per India state, with district/tehsil/village counts. Run it on both machines and
compare the lines: equal digests = same data. For a state whose digest differs, --dump STATE writes
every district/tehsil/village of that state (id, level, name, parent) to stdout for a line diff.

Usage, from the repo folder:
  "$PY" india-geo-audit/phaseB/master_fingerprint.py <master.json>
  "$PY" india-geo-audit/phaseB/master_fingerprint.py <master.json> --dump CS.DL > /tmp/CS.DL.tsv
  "$PY" india-geo-audit/phaseB/master_fingerprint.py <master.json> --check-db <database.db> --state CS.DL
"""
import hashlib
import json
import sys
from pathlib import Path


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:16]


path = Path(sys.argv[1]).expanduser()
raw = path.read_bytes()
master = json.loads(raw)
if "--check-db" in sys.argv:
    # does this database's india_villages agree with this master for one state? (read-only)
    import sqlite3
    db = sys.argv[sys.argv.index("--check-db") + 1]
    st = sys.argv[sys.argv.index("--state") + 1]
    want = {}
    for cont in master["Continents"]:
        for c in cont.get("Countries") or []:
            for z in c.get("Zones") or []:
                for s in z.get("States") or []:
                    if s["id"] == st:
                        for d in s.get("Districts") or []:
                            for v in d.get("villages") or []:
                                want[v["id"]] = (d["id"], v["name"])
                            for t in d.get("tehsils") or []:
                                for v in t.get("villages") or []:
                                    want[v["id"]] = (t["id"], v["name"])
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    have = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, tehsil_id, name FROM india_villages WHERE id LIKE ?", (st + ".%",))}
    only_m, only_db = sorted(set(want) - set(have)), sorted(set(have) - set(want))
    diff = sorted(i for i in set(want) & set(have) if want[i] != have[i])
    print(f"{st}: master villages {len(want)}, india_villages rows {len(have)}; only in master {len(only_m)}, "
          f"only in DB {len(only_db)}, different parent/name {len(diff)}")
    for label, ids in (("only in master", only_m), ("only in DB", only_db), ("differs", diff)):
        for i in ids[:15]:
            print(f"  {label}: {i} master={want.get(i)} db={have.get(i)}")
    sys.exit(0 if not (only_m or only_db or diff) else 1)
if "--dump" in sys.argv:
    want = sys.argv[sys.argv.index("--dump") + 1]
    for cont in master["Continents"]:
        for c in cont.get("Countries") or []:
            for z in c.get("Zones") or []:
                for s in z.get("States") or []:
                    if s["id"] != want:
                        continue
                    for d in s.get("Districts") or []:
                        print(f"{d['id']}\tdistrict\t{d['name']}\t{s['id']}")
                        for v in d.get("villages") or []:
                            print(f"{v['id']}\tvillage\t{v['name']}\t{d['id']}")
                        for t in d.get("tehsils") or []:
                            print(f"{t['id']}\ttehsil\t{t['name']}\t{d['id']}")
                            for v in t.get("villages") or []:
                                print(f"{v['id']}\tvillage\t{v['name']}\t{t['id']}")
    sys.exit(0)

print(f"file:      {path}")
nl = raw.count(b"\n")
print(f"size:      {len(raw)} bytes, {nl} newlines ({'pretty-printed' if nl > 1000 else 'compact'})")
print(f"sha256:    {hashlib.sha256(raw).hexdigest()}")
print(f"canonical: {digest(master)}  (same value = same data, whatever the formatting)")
print(f"top keys:  {sorted(master)}")
for cont in master["Continents"]:
    for c in cont.get("Countries") or []:
        states = [s for z in c.get("Zones") or [] for s in z.get("States") or []]
        nd = sum(len(s.get("Districts") or []) for s in states)
        print(f"country {c.get('id')} {c.get('name')}: digest {digest(c)} states {len(states)} districts {nd}")
        if c.get("name") != "India":
            continue
        tot = [0, 0, 0]
        for s in sorted(states, key=lambda s: s["id"]):
            ds = s.get("Districts") or []
            nt = sum(len(d.get("tehsils") or []) for d in ds)
            nv = sum(len(t.get("villages") or []) for d in ds for t in d.get("tehsils") or []) + \
                sum(len(d.get("villages") or []) for d in ds)
            tot = [tot[0] + len(ds), tot[1] + nt, tot[2] + nv]
            print(f"  state {s['id']:6} digest {digest(s)}  districts {len(ds):3}  tehsils {nt:4}  villages {nv:6}  {s['name']}")
        print(f"  India total: districts {tot[0]} tehsils {tot[1]} villages {tot[2]}")
