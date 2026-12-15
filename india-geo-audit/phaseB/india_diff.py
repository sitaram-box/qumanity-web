"""Read-only: compare the INDIA part of two Qumanity masters, e.g. the Mac India-only master and
production's India+global master (2026-12-15). Global data is ignored (never read beyond finding
India). Writes nothing.

Lists, by state: districts, tehsils and villages present in only one file, and places whose name
or parent differs. Delhi (CS.DL) is always printed in full detail.

Usage (both files on the same machine; production's can be copied down read-only first):
  railway ssh 'cat /data/Qumanity_Master.json' > /tmp/prod_master.json    # then check its sha256
  python3 india-geo-audit/phaseB/india_diff.py ~/Desktop/0_Earth/Qumanity_Master.before_phaseB.json /tmp/prod_master.json
"""
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path


def india_places(path):
    raw = Path(path).expanduser().read_bytes()
    m = json.loads(raw)
    asia = next(c for c in m["Continents"] if c["name"] == "Asia")
    india = next(c for c in asia["Countries"] if c.get("name") == "India")
    out = {}
    for z in india.get("Zones") or []:
        for s in z.get("States") or []:
            for d in s.get("Districts") or []:
                out[d["id"]] = ("district", d["name"], s["id"], s["id"])
                for v in d.get("villages") or []:
                    out[v["id"]] = ("village", v["name"], d["id"], s["id"])
                for t in d.get("tehsils") or []:
                    out[t["id"]] = ("tehsil", t["name"], d["id"], s["id"])
                    for v in t.get("villages") or []:
                        out[v["id"]] = ("village", v["name"], t["id"], s["id"])
    return out, hashlib.sha256(raw).hexdigest(), len(raw)


def main():
    a_path, b_path = sys.argv[1], sys.argv[2]
    A, a_sha, a_len = india_places(a_path)
    B, b_sha, b_len = india_places(b_path)
    for label, p, sha, n, P in (("A", a_path, a_sha, a_len, A), ("B", b_path, b_sha, b_len, B)):
        c = defaultdict(int)
        for lvl, *_ in P.values():
            c[lvl] += 1
        print(f"{label}: {p}  {n} bytes  sha256 {sha}")
        print(f"   India: {c['district']} districts, {c['tehsil']} tehsils, {c['village']} villages")

    rows = defaultdict(list)
    for i in sorted(set(A) | set(B)):
        a, b = A.get(i), B.get(i)
        st = (a or b)[3]
        if a and not b:
            rows[st].append(f"  only in A: {a[0]:8} {i} {a[1]!r} under {a[2]}")
        elif b and not a:
            rows[st].append(f"  only in B: {b[0]:8} {i} {b[1]!r} under {b[2]}")
        elif a[:3] != b[:3]:
            rows[st].append(f"  differs:   {a[0]:8} {i}  A: {a[1]!r} under {a[2]}  |  B: {b[1]!r} under {b[2]}"
                            + ("  (level differs)" if a[0] != b[0] else ""))
    total = sum(len(v) for v in rows.values())
    print(f"\n{total} India difference(s) in {len(rows)} state(s): " + ", ".join(f"{s} {len(v)}" for s, v in sorted(rows.items())))
    for st in sorted(rows):
        print(f"\n== {st} ({len(rows[st])})")
        lines = rows[st]
        for ln in (lines if st == "CS.DL" or len(lines) <= 200 else lines[:200] + [f"  ... {len(lines) - 200} more"]):
            print(ln)
    if "CS.DL" not in rows:
        print("\n== CS.DL: no difference (Delhi is identical in both files)")
    t4a = sum(1 for v in A.values() if v[2] == "CS.DL.7.4")
    t4b = sum(1 for v in B.values() if v[2] == "CS.DL.7.4")
    print(f"\nTri Nagar CS.DL.7.4 villages: A {t4a}, B {t4b}")


if __name__ == "__main__":
    main()
