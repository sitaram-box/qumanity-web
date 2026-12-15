"""Read-only: before production's India is replaced by the Mac's (splice), list every India id that
exists in production's master but NOT in the Mac master, and count the database references to each
(same catalogue the edit tool uses, plus any column outside it). Any reference here would be left
pointing at a place the new master no longer has: it needs a crosswalk row and re-pointing BEFORE
the splice. Also lists ids that are new in the Mac master (no references possible). Writes nothing.

Usage (on production, after the Mac master is uploaded next to production's):
  "$PY" india-geo-audit/phaseB/refs_for_removed_ids.py /data/Qumanity_Master.json /data/qm_work/mac_pre_phaseB.json "$DB"
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import location_history_core as lhc  # noqa: E402

from india_diff import india_places  # noqa: E402

OLD, _, _ = india_places(sys.argv[1])
NEW, _, _ = india_places(sys.argv[2])
gone = sorted(set(OLD) - set(NEW))
added = sorted(set(NEW) - set(OLD))
print(f"ids only in {sys.argv[1]} (would disappear): {len(gone)}; ids only in {sys.argv[2]} (new): {len(added)}")
conn = sqlite3.connect(f"file:{sys.argv[3]}?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
refs = {}
if gone:
    for (t, c, how), v in lhc.count_references(conn, gone).items():
        if how == "missing":
            continue
        for i, n in v.items():
            if n:
                refs.setdefault(i, []).append(f"{t}.{c}={n}")
    for (t, c), v in lhc.sweep_unlisted(conn, gone).items():
        for i, n in v.items():
            refs.setdefault(i, []).append(f"{t}.{c}(outside catalogue)={n}")
for i in gone:
    lvl, name, parent, st = OLD[i]
    print(f"  GONE  {lvl:8} {i} {name!r} under {parent}  references: {', '.join(refs.get(i, [])) or 'none'}")
for i in added:
    lvl, name, parent, st = NEW[i]
    print(f"  NEW   {lvl:8} {i} {name!r} under {parent}")
n_ref = sum(1 for i in gone if refs.get(i))
print(f"\n{n_ref} disappearing id(s) still referenced in the database" + (" -- STOP: crosswalk + re-point first" if n_ref else " -- safe to splice"))
sys.exit(1 if n_ref else 0)
