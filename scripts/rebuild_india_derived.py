#!/usr/bin/env python3
"""Check, and on --apply rewrite, the India part of the two derived geography files from
Qumanity_Master.json (India revenue-geography plan, 2026-12-15).

  static/data/india_districts_tehsils.json   states -> districts -> tehsils (id, name)
  static/data/subcontinent_districts.json    the same India states, plus the 8 other countries

Only the 37 India states are touched; the other countries' entries in subcontinent_districts.json
are left byte-for-byte as they are. Villages are not in these files (they live in india_villages,
which scripts/edit_master_location.py keeps in step with the master in the same transaction).

Default (no flags): read-only equality check. Prints every difference between the master and each
file -- district/tehsil added, removed, renamed or under another parent -- and exits 1 if there is
any, 0 if the master and both files agree. Order-only differences are counted separately and do
not fail the check.

--apply: writes both files (India states in master order, same compact format), after a backup of
each, then re-runs the check. Run it AFTER a batch of edit_master_location.py changes, then commit
the two files; the search index rebuilds itself when their digest changes.

Usage:
    python3 scripts/rebuild_india_derived.py --master ~/Desktop/0_Earth/Qumanity_Master.json
    python3 scripts/rebuild_india_derived.py --master ~/Desktop/0_Earth/Qumanity_Master.json --apply
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "static" / "data"
FILES = (DATA / "india_districts_tehsils.json", DATA / "subcontinent_districts.json")


def india_states_from_master(master: dict) -> dict:
    asia = next(c for c in master["Continents"] if c["name"] == "Asia")
    india = next(c for c in asia["Countries"] if c.get("name") == "India")
    states = {}
    for zone in india.get("Zones", []):
        for st in zone.get("States", []):
            states[st["id"]] = {"id": st["id"], "name": st["name"], "districts": [
                {"id": d["id"], "name": d["name"],
                 "tehsils": [{"id": t["id"], "name": t["name"]} for t in d.get("tehsils") or []]}
                for d in st.get("Districts") or []]}
    return states


def _flat(states: dict) -> dict:
    """id -> (level, name, parent_id) for every district and tehsil."""
    out = {}
    for sid, st in states.items():
        for d in st.get("districts") or []:
            out[d["id"]] = ("district", d["name"], sid)
            for t in d.get("tehsils") or []:
                out[t["id"]] = ("tehsil", t["name"], d["id"])
    return out


def compare(want: dict, have: dict, india_ids) -> tuple[list, int]:
    have_india = {k: v for k, v in have.items() if k in india_ids}
    lines = []
    for sid in sorted(set(want) - set(have_india)):
        lines.append(f"  state {sid} {want[sid]['name']!r} missing from the file")
    for sid in sorted(set(have_india) - set(want)):
        lines.append(f"  state {sid} in the file but not in the master")
    a, b = _flat(want), _flat(have_india)
    for i in sorted(set(a) - set(b)):
        lines.append(f"  + {a[i][0]} {i} {a[i][1]!r} under {a[i][2]} (in master, not in file)")
    for i in sorted(set(b) - set(a)):
        lines.append(f"  - {b[i][0]} {i} {b[i][1]!r} under {b[i][2]} (in file, not in master)")
    for i in sorted(set(a) & set(b)):
        if a[i][1] != b[i][1]:
            lines.append(f"  ~ {a[i][0]} {i} name: file {b[i][1]!r} -> master {a[i][1]!r}")
        if a[i][2] != b[i][2]:
            lines.append(f"  ~ {a[i][0]} {i} parent: file {b[i][2]} -> master {a[i][2]}")
    for sid in set(want) & set(have_india):
        if want[sid]["name"] != have_india[sid].get("name"):
            lines.append(f"  ~ state {sid} name: file {have_india[sid].get('name')!r} -> master {want[sid]['name']!r}")
    order = sum(1 for sid in set(want) & set(have_india) if want[sid] != have_india[sid]) if not lines else 0
    return lines, order


def check(want: dict) -> int:
    bad = 0
    for f in FILES:
        have = json.loads(f.read_text(encoding="utf-8"))["states"]
        lines, order = compare(want, have, set(want) | (set(have) if f.name.startswith("india_") else set()))
        status = "AGREES with the master" if not lines else f"{len(lines)} difference(s)"
        print(f"{f.relative_to(ROOT)}: {status}" + (f" ({order} state(s) differ only in order)" if order else ""))
        for ln in lines:
            print(ln)
        bad += len(lines)
    return bad


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--master", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    master_path = Path(args.master).expanduser()
    want = india_states_from_master(json.loads(master_path.read_text(encoding="utf-8")))
    print(f"Master: {master_path} ({len(want)} India states)\n")
    bad = check(want)
    if not args.apply:
        print(f"\nCheck only (no --apply). {'Master and derived files agree.' if not bad else f'{bad} difference(s).'}")
        return 1 if bad else 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for f in FILES:
        doc = json.loads(f.read_text(encoding="utf-8"))
        backup = f.with_name(f"{f.stem}.before_rebuild_india_derived_{stamp}{f.suffix}")
        shutil.copy2(f, backup)
        # keep the file's own key order; replace India states, drop India states the master no
        # longer has (india_ file only holds India), append new ones; other countries untouched
        india_only = f.name.startswith("india_")
        new_states = {}
        for k, v in doc["states"].items():
            if k in want:
                new_states[k] = want[k]
            elif not india_only:
                new_states[k] = v
        for k in want:
            new_states.setdefault(k, want[k])
        doc["states"] = new_states
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(f)
        print(f"Wrote {f.relative_to(ROOT)} (backup {backup.name})")
    print("\nAfter writing:")
    bad = check(want)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
