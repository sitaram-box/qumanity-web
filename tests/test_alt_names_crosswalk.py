"""Old city names follow merged places (2026-12-22).

1. Every row of the LIVE static/data/place_alt_names_seed.json names a current place in the live
   place files (a retired ID is gone from them), with no name twice on one place. A geography
   apply that retires a seeded ID fails this check until the seed row is re-pointed.
2. search_core follows the crosswalk (location_history_core.resolve) for alternate names: a seed
   row on a retired ID is added on the surviving place, never on the dead ID, and a row still on a
   retired ID is searchable on the survivor.
3. migrations/067 (search_core.tidy_alt_names): a row on a retired ID is removed when the
   survivor already has the name, otherwise moved; duplicate copies on one place are removed;
   preview writes nothing; a second run changes nothing.

Synthetic districts fixture (tests/fixtures/search/) for parts 2-3. Standalone script like the
other tests here. Run with: python3 tests/test_alt_names_crosswalk.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_tmp = tempfile.mkdtemp(prefix="qm_altnames_")
os.environ["QM_DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["QM_SEARCH_INDEX_PATH"] = os.path.join(_tmp, "test.search.db")
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import db as dbmod  # noqa: E402
import location_history_core as lhc  # noqa: E402
import search_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


class _NoVillages:
    """Stands in for a database with an empty india_villages table."""
    def execute(self, *_a):
        class _R:
            def fetchall(self):
                return []
        return _R()


print("1. The live seed file names current places only")
LIVE_SEED = json.loads((search_core.DATA_DIR / "place_alt_names_seed.json").read_text(encoding="utf-8"))["names"]
places = {p["id"]: p for p in search_core._iter_places(_NoVillages())}
missing = [(e["location_id"], e["name"]) for e in LIVE_SEED if e["location_id"] not in places]
check(f"every seed location_id is a current place ({len(LIVE_SEED)} rows; not current: {missing})", not missing)
pairs = [(e["location_id"], search_core.norm(e["name"])) for e in LIVE_SEED]
dups = sorted({p for p in pairs if pairs.count(p) > 1})
check(f"no name twice on one place (duplicates: {dups})", not dups)
own = [(e["location_id"], e["name"]) for e in LIVE_SEED
       if e["location_id"] in places and search_core.norm(places[e["location_id"]]["name"]) == search_core.norm(e["name"])]
check(f"no seed name is the place's own name ({own})", not own)
check("every seed kind is known", all(e.get("kind") in search_core.ALT_KINDS for e in LIVE_SEED))

# ---- parts 2-3: synthetic places and crosswalk ----
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "search")
search_core.DISTRICTS_FILE = search_core.Path(FIXTURES) / "subcontinent_districts.json"
STALE_SEED = search_core.Path(_tmp) / "stale_seed.json"
STALE_SEED.write_text(json.dumps({"names": [
    {"location_id": "WS.MH.1A", "name": "Bombay", "kind": "former", "note": "old district"},
    {"location_id": "WS.MH.1F", "name": "Bombay", "kind": "former", "note": "old district"},
    {"location_id": "ES.OR.E.7", "name": "Khordha", "kind": "official", "note": "old tehsil"},
]}), encoding="utf-8")
search_core.ALT_NAMES_SEED_FILE = STALE_SEED

conn = dbmod.get_db()
conn.execute("CREATE TABLE IF NOT EXISTS india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT)")
for old, new, cat in (("WS.MH.1A", "WS.MH.35", "District"), ("WS.MH.1F", "WS.MH.34", "District"),
                      ("ES.OR.E.7", "ES.OR.D.1", "Tehsil")):
    lhc.record_retirement(conn, retired_id=old, surviving_id=new, category=cat, historical_name=old,
                          reason="test merge", approval_status="approved", approved_by="test")
conn.commit()


def live_rows():
    return [tuple(r) for r in conn.execute("SELECT location_id, name_key FROM place_alt_names "
                                           "WHERE removed_at IS NULL ORDER BY location_id, name_key")]


def found(q):
    r = search_core.search_places(conn, q)
    return {i.get("id") for g in r.get("groups", []) for i in g["items"] if i.get("type") == "place"}


print("\n2a. A seed row on a retired ID is added on the surviving place")
added = search_core.ensure_alt_names(conn)
check("3 seed rows added", added == 3)
check("on WS.MH.35, WS.MH.34 and ES.OR.D.1, none on a retired ID",
      live_rows() == [("ES.OR.D.1", "khordha"), ("WS.MH.34", "bombay"), ("WS.MH.35", "bombay")])
check("a second run adds nothing", search_core.ensure_alt_names(conn) == 0)

print("\n2b. A row still on a retired ID is found on the survivor")
conn.execute("DELETE FROM place_alt_names")
conn.executemany("INSERT INTO place_alt_names (id, location_id, name, name_key, kind, source) "
                 "VALUES (?, ?, ?, ?, ?, 'seed')", [
    (1, "WS.MH.35", "Bombay", "bombay", "former"),   # re-pointed by the geography apply
    (2, "WS.MH.35", "Bombay", "bombay", "former"),   # a second re-pointed copy (two districts merged)
    (3, "WS.MH.1A", "Bombay", "bombay", "former"),   # dead copy: survivor has the name -> removed
    (4, "WS.MH.1F", "Bombay", "bombay", "former"),   # survivor WS.MH.34 lacks it -> moved
    (5, "ES.OR.E.7", "Khordha", "khordha", "official"),  # -> moved
])
conn.execute("INSERT INTO place_alt_names (id, location_id, name, name_key, kind, source, removed_at) "
             "VALUES (6, 'WS.MH.1A', 'Old Bombay', 'old bombay', 'former', 'staff', datetime('now'))")  # removed earlier
conn.commit()
search_core.ensure_index(conn, force=True, background=False)
check("'Khordha' finds ES.OR.D.1 while its row is still on ES.OR.E.7", "ES.OR.D.1" in found("Khordha"))
check("'Bombay' finds Mumbai (WS.MH.34) through the dead WS.MH.1F row", "WS.MH.34" in found("Bombay"))
check("ensure_alt_names with the stale seed adds no dead copy", search_core.ensure_alt_names(conn) == 0)

print("\n3. migrations/067 tidies the rows")
spec = importlib.util.spec_from_file_location("m067", os.path.join(ROOT, "migrations", "067_alt_names_follow_crosswalk.py"))
m067 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m067)
before = [tuple(r) for r in conn.execute("SELECT * FROM place_alt_names ORDER BY id")]
preview = m067.run(conn, apply=False)
check("preview writes nothing", [tuple(r) for r in conn.execute("SELECT * FROM place_alt_names ORDER BY id")] == before)
report = m067.run(conn)
check("moved: #4 Bombay -> WS.MH.34, #5 Khordha -> ES.OR.D.1",
      report["moved"] == [(4, "Bombay", "WS.MH.1F", "WS.MH.34"), (5, "Khordha", "ES.OR.E.7", "ES.OR.D.1")])
check("removed as already on the survivor: #3", [r[0] for r in report["same_name"]] == [3])
check("removed as a duplicate: #2 (lowest id #1 stays)", [r[0] for r in report["duplicate"]] == [2])
check("preview said the same as the real run", preview == report)
check("live rows: one per place and name, none on a retired ID",
      live_rows() == [("ES.OR.D.1", "khordha"), ("WS.MH.34", "bombay"), ("WS.MH.35", "bombay")])
check("removed rows are kept (6 rows), with their old IDs",
      conn.execute("SELECT COUNT(*) FROM place_alt_names").fetchone()[0] == 6
      and conn.execute("SELECT location_id FROM place_alt_names WHERE id = 3").fetchone()[0] == "WS.MH.1A")
check("the earlier removed row is untouched",
      conn.execute("SELECT location_id FROM place_alt_names WHERE id = 6").fetchone()[0] == "WS.MH.1A")
again = m067.run(conn)
check("a second run changes nothing", again == {"moved": [], "same_name": [], "duplicate": []})
check("ensure_alt_names still adds nothing after the tidy", search_core.ensure_alt_names(conn) == 0)
search_core.ensure_index(conn, force=True, background=False)
check("after the rebuild 'Bombay' finds both Mumbai districts", {"WS.MH.34", "WS.MH.35"} <= found("Bombay"))
check("and 'Khordha' finds ES.OR.D.1", "ES.OR.D.1" in found("Khordha"))
conn.close()

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
