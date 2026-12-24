#!/usr/bin/env python3
"""India revenue-geography plan, Phase A (2026-12-14): the Location ID crosswalk, the resolver,
scripts/edit_master_location.py reparent/merge, and scope checks that follow the real chain.

Part 1  location_id_history rules (no reuse, no cycles, same level, approved-only, never deleted).
Part 2  The live prefix bug, on pre-Phase-B data (frozen snapshot): Panipat Rural (NS.HR.I.2) holds villages whose ids
        start with NS.HR.3.6 (Karnal's old tehsil). Karnal's staff must NOT cover them.
Part 3  Bahadurgarh end to end: tehsil NS.HR.8.5 moves from Rohtak (NS.HR.8) to Jhajjar (NS.HR.C)
        as NS.HR.C.3 through the edit tool (dry run first, then apply, then re-run). Its villages
        keep their ids. Afterwards search and staff coverage follow the new chain, the old id
        still resolves, members' saved locations carry the new tehsil AND district.
Part 4  merge (a Tri Nagar-style duplicate tehsil and a duplicate village), and the refusals:
        retired ids are never reused, unknown columns block --apply, wallets with Qoins on both
        sides block --apply.

Never touches the real Qumanity_Master.json or any real database: fixture master files and
throwaway SQLite databases only. Standalone script like the other tests here:
    python3 tests/test_location_crosswalk.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import app as appmod  # noqa: E402,F401  (creates the schema in the throwaway database)
import db as dbmod  # noqa: E402
import location_history_core as lhc  # noqa: E402
import search_core  # noqa: E402
import staff_core  # noqa: E402

TOOL = ROOT / "scripts" / "edit_master_location.py"
FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_tool(*args):
    res = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, cwd=str(ROOT))
    return res.returncode, res.stdout + res.stderr


# ------------------------------------------------------------------ Part 1
print("\nPart 1: crosswalk rules")
mem = sqlite3.connect(":memory:", isolation_level=None)
mem.execute("BEGIN")
lhc.ensure_table(mem)
mem.execute("ROLLBACK")
check("ensure_table inside a transaction rolls back with it", not lhc.table_exists(mem))
lhc.ensure_table(mem)
lhc.record_retirement(mem, retired_id="T.1.1", surviving_id="T.1.2", category="Tehsil", historical_name="Old",
                      reason="duplicate", approval_status="approved", approved_by="owner")
lhc.record_retirement(mem, retired_id="T.1.2", surviving_id="T.2.1", category="Tehsil", historical_name="Mid",
                      reason="moved", historical_parent_id="T.1", surviving_parent_id="T.2",
                      evidence_ref="LGD 1", approval_status="approved", approved_by="owner")
check("resolve follows a chain (T.1.1 -> T.1.2 -> T.2.1)", lhc.resolve(mem, "T.1.1") == "T.2.1")
check("history_for lists both retired ids", {h["retired_id"] for h in lhc.history_for(mem, "T.2.1")} == {"T.1.1", "T.1.2"})
check("unknown id resolves to itself", lhc.resolve(mem, "T.9.9") == "T.9.9")


def refused(**kw):
    base = dict(category="Tehsil", historical_name="X", reason="r")
    base.update(kw)
    try:
        lhc.record_retirement(mem, **base)
        return False
    except lhc.CrosswalkError:
        return True


check("an id is retired only once", refused(retired_id="T.1.1", surviving_id="T.3.1"))
check("a retired id cannot be a survivor", refused(retired_id="T.4.1", surviving_id="T.1.2"))
check("no cycle back to the start", refused(retired_id="T.2.1", surviving_id="T.1.1"))
check("no cross-level mapping", refused(retired_id="T.5.1", surviving_id="T.5.2", surviving_category="Village"))
check("a parent change needs evidence", refused(retired_id="T.6.1", surviving_id="T.7.1",
                                                historical_parent_id="T.6", surviving_parent_id="T.7"))
lhc.record_retirement(mem, retired_id="T.8.1", surviving_id="T.8.2", category="Tehsil", historical_name="P",
                      reason="draft")  # proposed
check("a proposed row is not followed", lhc.resolve(mem, "T.8.1") == "T.8.1")
check("a proposed row still reserves the id", lhc.is_retired(mem, "T.8.1"))
try:
    mem.execute("DELETE FROM location_id_history")
    deleted = True
except sqlite3.DatabaseError:
    deleted = False
check("rows can never be deleted", not deleted)

# ------------------------------------------------------------------ shared fixtures
# Parts 2-3 replay the Phase A scenario on Haryana as it was before Phase B/C, from a frozen snapshot.
# The live derived file has since been rewritten by Phase C (Bahadurgarh really moved), so reading it here
# would run the "before" half of the scenario on "after" data.
PRE_PHASE_B = ROOT / "tests" / "fixtures" / "geography" / "haryana_pre_phase_b.json"
DISTRICTS = json.loads(PRE_PHASE_B.read_text(encoding="utf-8"))
hr = DISTRICTS["states"]["NS.HR"]["districts"]
check("pre-Phase-B snapshot: Bahadurgarh NS.HR.8.5 sits under Rohtak NS.HR.8",
      any(t["id"] == "NS.HR.8.5" for d in hr if d["id"] == "NS.HR.8" for t in d["tehsils"]))
check("pre-Phase-B snapshot: Jhajjar NS.HR.C exists and has no NS.HR.C.3",
      any(d["id"] == "NS.HR.C" and all(t["id"] != "NS.HR.C.3" for t in d["tehsils"]) for d in hr))

# Today's live data, after Phase C: Bahadurgarh is NS.HR.C.3 under Jhajjar and NS.HR.8.5 is gone.
live_hr = json.loads(Path(search_core.DISTRICTS_FILE).read_text(encoding="utf-8"))["states"]["NS.HR"]["districts"]
check("today's data (post-Phase-C): Bahadurgarh NS.HR.C.3 sits under Jhajjar NS.HR.C",
      any(t["id"] == "NS.HR.C.3" and t["name"] == "Bahadurgarh" for d in live_hr if d["id"] == "NS.HR.C" for t in d["tehsils"]))
check("today's data (post-Phase-C): NS.HR.8.5 no longer exists anywhere in Haryana",
      all(t["id"] != "NS.HR.8.5" for d in live_hr for t in d["tehsils"]))

BAHADURGARH_VILLAGES = [("NS.HR.8.5.1", "Asanda"), ("NS.HR.8.5.2", "Kasar"), ("NS.HR.8.5.3", "Lagarpur")]
PANIPAT_RURAL_VILLAGES = [("NS.HR.3.6.1", "Adiyana"), ("NS.HR.3.6.30", "Mahmadpur")]

conn = dbmod.get_db()
conn.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                 [(v, "NS.HR.8.5", n) for v, n in BAHADURGARH_VILLAGES] +
                 [(v, "NS.HR.I.2", n) for v, n in PANIPAT_RURAL_VILLAGES])
conn.commit()


def rebuild_index(districts_file):
    search_core.DISTRICTS_FILE = Path(districts_file)
    c = dbmod.get_db()
    search_core.ensure_index(c, force=True, background=False)
    c.close()
    search_core._clear_caches()


rebuild_index(PRE_PHASE_B)

# ------------------------------------------------------------------ Part 2
print("\nPart 2: the prefix bug on pre-Phase-B data (Panipat Rural villages carry Karnal-style ids)")
check("Panipat district NS.HR.I covers Adiyana NS.HR.3.6.1", staff_core.location_covers("NS.HR.I", "NS.HR.3.6.1"))
check("Karnal district NS.HR.3 does NOT cover Adiyana (prefix shortcut fixed)",
      not staff_core.location_covers("NS.HR.3", "NS.HR.3.6.1"))
check("Haryana state still covers it", staff_core.location_covers("NS.HR", "NS.HR.3.6.1"))
check("zone and EARTH still cover it", staff_core.location_covers("IND/NS", "NS.HR.3.6.1")
      and staff_core.location_covers("EARTH", "NS.HR.3.6.1"))
check("an id the index does not hold still uses the prefix fallback",
      staff_core.location_covers("NS.HR.8.5", "NS.HR.8.5.99"))
check("before the move, Rohtak covers Bahadurgarh's village", staff_core.location_covers("NS.HR.8", "NS.HR.8.5.1"))

# ------------------------------------------------------------------ Part 3
print("\nPart 3: Bahadurgarh NS.HR.8.5 -> NS.HR.C.3 through the edit tool")
tmpdir = Path(tempfile.mkdtemp())
master = {"name": "Earth", "id": "O", "Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{
    "name": "India", "id": "O_AS_IND", "Zones": [{"name": "Northern Subcontinent", "id": "IND/NS", "States": [{
        "name": "Haryana", "id": "NS.HR", "Districts": [
            {"name": "Rohtak", "id": "NS.HR.8", "tehsils": [
                {"name": "Rohtak", "id": "NS.HR.8.3", "villages": [{"id": "NS.HR.8.3.1", "name": "Bohar"}]},
                {"name": "Bahadurgarh", "id": "NS.HR.8.5",
                 "villages": [{"id": v, "name": n} for v, n in BAHADURGARH_VILLAGES]}]},
            {"name": "Jhajjar", "id": "NS.HR.C", "tehsils": [
                {"name": "Jhajjar", "id": "NS.HR.C.1", "villages": [{"id": "NS.HR.8.7.1", "name": "Dighal"}]}]},
        ]}]}]}]}]}
master_path = tmpdir / "Qumanity_Master.json"
master_path.write_text(json.dumps(master), encoding="utf-8")

ROHTAK_CHAIN = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
                "zone": {"id": "IND/NS", "name": "Northern Subcontinent"}, "state": {"id": "NS.HR", "name": "Haryana"},
                "district": {"id": "NS.HR.8", "name": "Rohtak"}, "tehsil": {"id": "NS.HR.8.5", "name": "Bahadurgarh"},
                "village": {"id": "NS.HR.8.5.1", "name": "Asanda"}}
uid = conn.execute(
    "INSERT INTO users (name, gender, dob, tob, present_location_json, birth_location_json, is_demo, is_removed) "
    "VALUES ('Fixture Member', 'male', '1990-01-01', '06:00', ?, ?, 0, 0)",
    (json.dumps(ROHTAK_CHAIN), json.dumps({k: ROHTAK_CHAIN[k] for k in ("continent", "country", "zone", "state", "district", "tehsil")})),
).lastrowid
conn.execute("INSERT INTO staff_actions (actor_user_id, actor_role, action, target_type, location_id) "
             "VALUES (1, 'manager', 'open_board', 'location', 'NS.HR.8.5')")
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins) VALUES ('tehsil', 'NS.HR.8.5', 7)")
conn.commit()

code, out = run_tool("reparent", "--category", "Tehsil", "--id", "NS.HR.8.5", "--parent", "NS.HR.C",
                     "--new-id", "NS.HR.C.3", "--evidence", "LGD subdistrict 408 (Jhajjar, district 64)",
                     "--master", str(master_path), "--db-path", _DB_PATH)
print("    --- dry run output ---\n    " + out.strip().replace("\n", "\n    "))
check("dry run exits 0", code == 0)
check("dry run leaves the master untouched", json.loads(master_path.read_text()) == master)
check("dry run leaves no crosswalk table or row", not lhc.table_exists(conn) or
      conn.execute("SELECT COUNT(*) FROM location_id_history").fetchone()[0] == 0)
check("dry run leaves the member's location untouched",
      json.loads(conn.execute("SELECT present_location_json FROM users WHERE id = ?", (uid,)).fetchone()[0])["tehsil"]["id"] == "NS.HR.8.5")
check("dry run reports the member and the village rows it would re-point",
      "users.present_location_json=1" in out and "india_villages.tehsil_id=3" in out)

code, out = run_tool("reparent", "--category", "Tehsil", "--id", "NS.HR.8.5", "--parent", "NS.HR.C",
                     "--new-id", "NS.HR.C.3", "--evidence", "LGD subdistrict 408", "--master", str(master_path),
                     "--db-path", _DB_PATH, "--apply")
check("apply without --approved-by is refused", code != 0 and "--approved-by is required" in out)

before = sha(master_path)
code, out = run_tool("reparent", "--category", "Tehsil", "--id", "NS.HR.8.5", "--parent", "NS.HR.C",
                     "--new-id", "NS.HR.C.3", "--evidence", "LGD subdistrict 408 (Jhajjar, district 64)",
                     "--reason", "real revenue district", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
print("    --- apply output ---\n    " + out.strip().replace("\n", "\n    "))
check("apply exits 0", code == 0)
check("master changed and a byte-identical backup exists",
      sha(master_path) != before and any(sha(p) == before for p in tmpdir.glob("*.before_edit_master_location_*")))
m2 = json.loads(master_path.read_text())
dist = {d["id"]: d for d in m2["Continents"][0]["Countries"][0]["Zones"][0]["States"][0]["Districts"]}
moved = next((t for t in dist["NS.HR.C"]["tehsils"] if t["id"] == "NS.HR.C.3"), None)
check("master: NS.HR.C.3 Bahadurgarh under Jhajjar", moved is not None and moved["name"] == "Bahadurgarh")
check("master: no NS.HR.8.5 under Rohtak", all(t["id"] != "NS.HR.8.5" for t in dist["NS.HR.8"]["tehsils"]))
check("master: its 3 villages keep their ids", moved and [v["id"] for v in moved["villages"]] == [v for v, _ in BAHADURGARH_VILLAGES])
row = conn.execute("SELECT surviving_id, approval_status, historical_parent_id, surviving_parent_id, evidence_ref, "
                   "reference_update_status FROM location_id_history WHERE retired_id = 'NS.HR.8.5'").fetchone()
check("crosswalk row NS.HR.8.5 -> NS.HR.C.3, approved, parents and evidence recorded",
      row is not None and tuple(row)[:4] == ("NS.HR.C.3", "approved", "NS.HR.8", "NS.HR.C") and row[4] and row[5] == "complete")
pres = json.loads(conn.execute("SELECT present_location_json FROM users WHERE id = ?", (uid,)).fetchone()[0])
birth = json.loads(conn.execute("SELECT birth_location_json FROM users WHERE id = ?", (uid,)).fetchone()[0])
check("member's present location: tehsil NS.HR.C.3 and district Jhajjar NS.HR.C, village unchanged",
      pres["tehsil"]["id"] == "NS.HR.C.3" and pres["district"] == {"id": "NS.HR.C", "name": "Jhajjar"}
      and pres["village"]["id"] == "NS.HR.8.5.1")
check("member's birth location (tehsil level) re-pointed the same way",
      birth["tehsil"]["id"] == "NS.HR.C.3" and birth["district"]["id"] == "NS.HR.C")
check("india_villages: the 3 villages now hang off NS.HR.C.3",
      conn.execute("SELECT COUNT(*) FROM india_villages WHERE tehsil_id = 'NS.HR.C.3'").fetchone()[0] == 3)
check("staff_actions history kept as written",
      conn.execute("SELECT COUNT(*) FROM staff_actions WHERE location_id = 'NS.HR.8.5'").fetchone()[0] == 1)
check("the tehsil wallet follows the place with the same balance",
      conn.execute("SELECT balance_qoins FROM wallets WHERE owner_type = 'tehsil' AND owner_id = 'NS.HR.C.3'").fetchone()[0] == 7)

# Search index rebuilt from derived data showing the move (what regenerating the derived files gives).
moved_districts = copy.deepcopy(DISTRICTS)
for d in moved_districts["states"]["NS.HR"]["districts"]:
    if d["id"] == "NS.HR.8":
        d["tehsils"] = [t for t in d["tehsils"] if t["id"] != "NS.HR.8.5"]
    if d["id"] == "NS.HR.C":
        d["tehsils"].append({"id": "NS.HR.C.3", "name": "Bahadurgarh"})
moved_file = tmpdir / "subcontinent_districts_moved.json"
moved_file.write_text(json.dumps(moved_districts), encoding="utf-8")
rebuild_index(moved_file)

c2 = dbmod.get_db()
search_core.attach(c2)
p_new = search_core.place_by_id(c2, "NS.HR.C.3")
p_old = search_core.place_by_id(c2, "NS.HR.8.5")
chain = search_core.chain_for(c2, "NS.HR.8.5.1")
c2.close()
check("index: NS.HR.C.3 is a Jhajjar tehsil", p_new and p_new["level"] == "tehsil" and p_new.get("district_id") == "NS.HR.C")
check("old id NS.HR.8.5 still finds Bahadurgarh, marked as resolved",
      p_old and p_old["id"] == "NS.HR.C.3" and p_old.get("resolved_from") == "NS.HR.8.5")
check("village NS.HR.8.5.1 chain: tehsil NS.HR.C.3, district NS.HR.C",
      chain and chain["chain"]["tehsil"]["id"] == "NS.HR.C.3" and chain["chain"]["district"]["id"] == "NS.HR.C")
check("Jhajjar staff cover the village NS.HR.8.5.1", staff_core.location_covers("NS.HR.C", "NS.HR.8.5.1"))
check("Rohtak staff no longer cover it, although its id starts with NS.HR.8",
      not staff_core.location_covers("NS.HR.8", "NS.HR.8.5.1"))
check("a scope saved with the old id NS.HR.8.5 still covers its villages",
      staff_core.location_covers("NS.HR.8.5", "NS.HR.8.5.2"))
check("Jhajjar covers the old tehsil id through the crosswalk", staff_core.location_covers("NS.HR.C", "NS.HR.8.5"))

client = appmod.app.test_client()
with client.session_transaction() as s:
    s["user_id"] = uid
appmod._RATE_LIMIT_HITS.clear()
res = client.get("/api/search", query_string={"q": "Bahadurgarh", "level": "tehsil"})
items = [i for g in (res.get_json() or {}).get("groups", []) for i in g.get("items", [])]
hit = next((i for i in items if i.get("id") == "NS.HR.C.3"), None)
check("/api/search finds Bahadurgarh as NS.HR.C.3 with Jhajjar in its context",
      res.status_code == 200 and hit is not None and "Jhajjar" in (hit.get("context") or ""))
check("/api/search no longer offers NS.HR.8.5", all(i.get("id") != "NS.HR.8.5" for i in items))

before = sha(master_path)
code, out = run_tool("reparent", "--category", "Tehsil", "--id", "NS.HR.8.5", "--parent", "NS.HR.C",
                     "--new-id", "NS.HR.C.3", "--evidence", "LGD 408", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
check("re-running the same move changes nothing", code != 0 and sha(master_path) == before and "not found" in out)
code, out = run_tool("add", "--category", "Tehsil", "--id", "NS.HR.8.5", "--name", "New place", "--parent", "NS.HR.8",
                     "--master", str(master_path), "--db-path", _DB_PATH)
check("add refuses the retired id NS.HR.8.5", code != 0 and "retired id" in out)

# ------------------------------------------------------------------ Part 4
print("\nPart 4: merge, and the refusals")
m3 = json.loads(master_path.read_text())
delhi = {"name": "Delhi", "id": "CS.DL", "Districts": [{"name": "Chandni Chowk", "id": "CS.DL.7", "tehsils": [
    {"name": "Tri Nagar", "id": "CS.DL.7.4", "villages": [{"id": "CS.DL.7.4.1", "name": "Raja Enclave"},
                                                          {"id": "CS.DL.7.4.C", "name": "Ganesh Pura Tri Nagar"}]},
    {"name": "Tri Nagar", "id": "CS.DL.7.14", "villages": [{"id": "CS.DL.7.14.1", "name": "Onkar Nagar"},
                                                           {"id": "CS.DL.7.14.12", "name": "Ganesh Pura, Tri Nagar"}]}]}]}
m3["Continents"][0]["Countries"][0]["Zones"].append({"name": "Central Subcontinent", "id": "IND/CS", "States": [delhi]})
master_path.write_text(json.dumps(m3), encoding="utf-8")
conn.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                 [("CS.DL.7.4.1", "CS.DL.7.4", "Raja Enclave"), ("CS.DL.7.4.C", "CS.DL.7.4", "Ganesh Pura Tri Nagar"),
                  ("CS.DL.7.14.1", "CS.DL.7.14", "Onkar Nagar"), ("CS.DL.7.14.12", "CS.DL.7.14", "Ganesh Pura, Tri Nagar")])
conn.execute("INSERT INTO board_posts (author_id, level, group_id, group_name, content, voting_start, voting_end, chain_json, created_at) "
             "VALUES (?, 'tehsil', 'CS.DL.7.14', 'Tri Nagar', 'hello', '2026-01-01', '2026-01-02', ?, '2026-01-01')",
             (uid, json.dumps([{"level": "tehsil", "id": "CS.DL.7.14", "name": "Tri Nagar"},
                               {"level": "district", "id": "CS.DL.7", "name": "Chandni Chowk"}])))
conn.commit()

code, out = run_tool("merge", "--category", "Tehsil", "--id", "CS.DL.7.14", "--into", "CS.DL.7.4",
                     "--evidence", "same assembly seat imported twice", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
check("tehsil merge applies", code == 0)
check("the Ganesh Pura name clash is reported, not merged silently",
      "CS.DL.7.14.12" in out and "NOT merged here" in out)
m4 = json.loads(master_path.read_text())
tri = [t for z in m4["Continents"][0]["Countries"][0]["Zones"] for s in z["States"] for d in s["Districts"]
       for t in d["tehsils"] if t["name"] == "Tri Nagar"]
check("one Tri Nagar left, holding all 4 places with their ids",
      len(tri) == 1 and tri[0]["id"] == "CS.DL.7.4" and len(tri[0]["villages"]) == 4)
check("board post re-pointed (group and chain)",
      conn.execute("SELECT group_id, chain_json FROM board_posts WHERE group_name = 'Tri Nagar'").fetchone()[0] == "CS.DL.7.4")
code, out = run_tool("merge", "--category", "Village", "--id", "CS.DL.7.4.C", "--into", "CS.DL.7.14.12",
                     "--evidence", "same colony", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
check("village merge applies (Ganesh Pura one village)", code == 0)
if code != 0:
    print("    " + out.replace("\n", "\n    "))
check("merged village row removed, survivor kept",
      conn.execute("SELECT COUNT(*) FROM india_villages WHERE id IN ('CS.DL.7.4.C', 'CS.DL.7.14.12')").fetchone()[0] == 1)
c3 = dbmod.get_db()
check("CS.DL.7.4.C resolves to CS.DL.7.14.12", lhc.resolve(c3, "CS.DL.7.4.C") == "CS.DL.7.14.12")
c3.close()

conn.execute("CREATE TABLE IF NOT EXISTS mystery_table (place TEXT)")
conn.execute("INSERT INTO mystery_table VALUES ('NS.HR.8.3')")
conn.commit()
code, out = run_tool("reparent", "--category", "Tehsil", "--id", "NS.HR.8.3", "--parent", "NS.HR.C",
                     "--new-id", "NS.HR.C.6", "--evidence", "test", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
check("a column the catalogue does not know blocks --apply", code != 0 and "mystery_table.place" in out)
check("... and nothing was recorded", not lhc.is_retired(conn, "NS.HR.8.3"))
conn.execute("DELETE FROM mystery_table")
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins) VALUES ('tehsil', 'NS.HR.8.3', 5)")
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins) VALUES ('tehsil', 'NS.HR.C.1', 9)")
conn.commit()
code, out = run_tool("merge", "--category", "Tehsil", "--id", "NS.HR.8.3", "--into", "NS.HR.C.1",
                     "--evidence", "test", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
# Single ledger (A0, 2026-12-22): council wallets on both sides now merge -- the retired place's
# Qoins join the survivor's wallet and the retired row stays as balance-0 history -- but only when the retired wallet's
# balance matches the Qoins it holds. These two were written straight into balance_qoins with no Qoins behind them (the
# pre-A0 drift), so the merge must stop and touch nothing.
check("a wallet whose balance has no Qoins behind it blocks a merge", code != 0 and "ledger check" in out)
check("... and both balances are untouched",
      [r[0] for r in conn.execute("SELECT balance_qoins FROM wallets WHERE owner_id IN ('NS.HR.8.3', 'NS.HR.C.1') ORDER BY owner_id")] == [5, 9])
import qoin_core  # noqa: E402
for owner, bal in (("NS.HR.8.3", 5), ("NS.HR.C.1", 9)):
    wid = conn.execute("SELECT id FROM wallets WHERE owner_type = 'tehsil' AND owner_id = ?", (owner,)).fetchone()[0]
    for d in qoin_core.to_qoins(bal):
        conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, '2026-12-22T00:00:00+00:00')", (wid, d))
conn.commit()
old_wid = conn.execute("SELECT id FROM wallets WHERE owner_type = 'tehsil' AND owner_id = 'NS.HR.8.3'").fetchone()[0]
conn.execute("INSERT INTO wallet_transactions (wallet_id, amount_qoins, reason, locked) VALUES (?, 5, 'donation_location', 0)", (old_wid,))
conn.commit()
code, out = run_tool("merge", "--category", "Tehsil", "--id", "NS.HR.8.3", "--into", "NS.HR.C.1",
                     "--evidence", "test", "--approved-by", "owner (test)",
                     "--master", str(master_path), "--db-path", _DB_PATH, "--apply")
check("with Qoins behind both balances the merge applies", code == 0)
if code != 0:
    print("    " + out.replace("\n", "\n    "))
c4 = dbmod.get_db()
bals = {r[0]: r[1] for r in c4.execute("SELECT owner_id, balance_qoins FROM wallets WHERE owner_id IN ('NS.HR.8.3', 'NS.HR.C.1')")}
held = c4.execute("""SELECT COALESCE(SUM(q.denomination), 0) FROM qoins q JOIN wallets w ON w.id = q.wallet_id
                     WHERE w.owner_type = 'tehsil' AND w.owner_id = 'NS.HR.C.1'""").fetchone()[0]
check("... the survivor holds both councils' Qoins (5 + 9 = 14)", bals.get("NS.HR.C.1") == 14 and held == 14)
check("... the retired wallet row is kept as balance-0 history, holding no Qoins",
      bals.get("NS.HR.8.3") == 0
      and c4.execute("SELECT COUNT(*) FROM qoins WHERE wallet_id = ?", (old_wid,)).fetchone()[0] == 0)
check("... its past ledger row stays on it (history not rewritten) and the move is recorded on both sides",
      [tuple(r) for r in c4.execute("SELECT amount_qoins, reason FROM wallet_transactions WHERE wallet_id = ? ORDER BY id", (old_wid,))]
      == [(5, "donation_location"), (-5, "location_merge_out")]
      and c4.execute("""SELECT COUNT(*) FROM wallet_transactions t JOIN wallets w ON w.id = t.wallet_id
                        WHERE w.owner_id = 'NS.HR.C.1' AND t.reason = 'location_merge_in' AND t.amount_qoins = 5""").fetchone()[0] == 1)
import wallet_core  # noqa: E402
check("... and the ledger check passes for both wallets",
      not [b for b in wallet_core.ledger_check(c4) if b["owner_id"] in ("NS.HR.8.3", "NS.HR.C.1")])
c4.close()
# ------------------------------------------------------------------ Part 5
print("\nPart 5: village reparent (id unchanged), e.g. Panipat Rural -> Matlauda")
pm = {"name": "Earth", "id": "O", "Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{
    "name": "India", "id": "O_AS_IND", "Zones": [{"name": "Northern Subcontinent", "id": "IND/NS", "States": [{
        "name": "Haryana", "id": "NS.HR", "Districts": [
            {"name": "Panipat", "id": "NS.HR.I", "tehsils": [
                {"name": "Panipat", "id": "NS.HR.I.1", "villages": [{"id": "NS.HR.I.1.1", "name": "Jatol"}]},
                {"name": "Panipat Rural", "id": "NS.HR.I.2", "villages": [
                    {"id": "NS.HR.3.6.2", "name": "Ahmadpur Majra"}, {"id": "NS.HR.3.6.3", "name": "Ali Asgharpur"},
                    {"id": "NS.HR.3.6.22", "name": "Jatol"}]},
                {"name": "Matlauda", "id": "NS.HR.I.5", "villages": []}]},
            {"name": "Karnal", "id": "NS.HR.3", "tehsils": [{"name": "Karnal", "id": "NS.HR.3.1", "villages": []}]},
        ]}]}]}]}]}
pm_path = tmpdir / "panipat_master.json"
pm_path.write_text(json.dumps(pm), encoding="utf-8")
for vid, t, n in (("NS.HR.3.6.2", "NS.HR.I.2", "Ahmadpur Majra"), ("NS.HR.3.6.3", "NS.HR.I.2", "Ali Asgharpur"),
                  ("NS.HR.3.6.22", "NS.HR.I.2", "Jatol")):
    conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", (vid, t, n))
PCHAIN = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
          "zone": {"id": "IND/NS", "name": "Northern Subcontinent"}, "state": {"id": "NS.HR", "name": "Haryana"},
          "district": {"id": "NS.HR.I", "name": "Panipat"}, "tehsil": {"id": "NS.HR.I.2", "name": "Panipat Rural"},
          "village": {"id": "NS.HR.3.6.2", "name": "Ahmadpur Majra"}}
NEIGHBOUR = {**PCHAIN, "village": {"id": "NS.HR.3.6.3", "name": "Ali Asgharpur"}}
pu = conn.execute("INSERT INTO users (name, gender, dob, tob, present_location_json, birth_location_json, is_demo, is_removed) "
                  "VALUES ('Panipat Member', 'male', '1990-01-01', '06:00', ?, '{}', 0, 0)", (json.dumps(PCHAIN),)).lastrowid
nu = conn.execute("INSERT INTO users (name, gender, dob, tob, present_location_json, birth_location_json, is_demo, is_removed) "
                  "VALUES ('Neighbour', 'male', '1990-01-01', '06:00', ?, '{}', 0, 0)", (json.dumps(NEIGHBOUR),)).lastrowid
conn.commit()
VARGS = ("reparent", "--category", "Village", "--id", "NS.HR.3.6.2", "--parent", "NS.HR.I.5",
         "--evidence", "LGD village 59425, subdistrict Matlauda 6412", "--master", str(pm_path), "--db-path", _DB_PATH)
code, out = run_tool(*VARGS)
print("    --- dry run output ---\n    " + out.strip().replace("\n", "\n    "))
check("village dry run exits 0, says id unchanged and no crosswalk row",
      code == 0 and "village id unchanged" in out and "Crosswalk row: none" in out)
check("village dry run reports the member and the india_villages row it would change",
      "users.present_location_json=1" in out and "india_villages.tehsil_id=1" in out)
check("village dry run changes nothing", json.loads(pm_path.read_text()) == pm and
      conn.execute("SELECT tehsil_id FROM india_villages WHERE id = 'NS.HR.3.6.2'").fetchone()[0] == "NS.HR.I.2")
code, out = run_tool(*VARGS, "--new-id", "NS.HR.I.5.1")
check("a new id for a village is refused", code != 0 and "keeps its id" in out)
code, out = run_tool("reparent", "--category", "Village", "--id", "NS.HR.3.6.22", "--parent", "NS.HR.I.1",
                     "--evidence", "test", "--master", str(pm_path), "--db-path", _DB_PATH)
check("same-name village already under the target tehsil is refused (merge or separate first)",
      code != 0 and "already exists under" in out)
code, out = run_tool(*VARGS, "--approved-by", "owner (test)", "--apply")
print("    --- apply output ---\n    " + out.strip().replace("\n", "\n    "))
check("village apply exits 0", code == 0)
pm2 = json.loads(pm_path.read_text())
pt = {t["id"]: t for t in pm2["Continents"][0]["Countries"][0]["Zones"][0]["States"][0]["Districts"][0]["tehsils"]}
check("master: NS.HR.3.6.2 now under Matlauda NS.HR.I.5, same id and name",
      pt["NS.HR.I.5"]["villages"] == [{"id": "NS.HR.3.6.2", "name": "Ahmadpur Majra"}])
check("master: Panipat Rural keeps its other villages",
      [v["id"] for v in pt["NS.HR.I.2"]["villages"]] == ["NS.HR.3.6.3", "NS.HR.3.6.22"])
check("india_villages: parent changed, id unchanged",
      conn.execute("SELECT tehsil_id FROM india_villages WHERE id = 'NS.HR.3.6.2'").fetchone()[0] == "NS.HR.I.5")
pres = json.loads(conn.execute("SELECT present_location_json FROM users WHERE id = ?", (pu,)).fetchone()[0])
check("member's location: tehsil Matlauda NS.HR.I.5, district Panipat, village id unchanged",
      pres["tehsil"] == {"id": "NS.HR.I.5", "name": "Matlauda"} and pres["district"]["id"] == "NS.HR.I"
      and pres["village"]["id"] == "NS.HR.3.6.2")
check("neighbour in another village of the same tehsil untouched",
      json.loads(conn.execute("SELECT present_location_json FROM users WHERE id = ?", (nu,)).fetchone()[0]) == NEIGHBOUR)
check("no crosswalk row for a moved village", not lhc.is_retired(conn, "NS.HR.3.6.2"))
code, out = run_tool("reparent", "--category", "Village", "--id", "NS.HR.3.6.2", "--parent", "NS.HR.3.1",
                     "--evidence", "test (cross-district)", "--approved-by", "owner (test)",
                     "--master", str(pm_path), "--db-path", _DB_PATH, "--apply")
pres = json.loads(conn.execute("SELECT present_location_json FROM users WHERE id = ?", (pu,)).fetchone()[0])
check("cross-district village move also updates the member's district",
      code == 0 and pres["tehsil"]["id"] == "NS.HR.3.1" and pres["district"] == {"id": "NS.HR.3", "name": "Karnal"})
# The owner's case: Ali Asgharpur NS.HR.3.6.3 -> Panipat NS.HR.I.1, then search and coverage must
# show it under Panipat, not Panipat Rural (the tool rebuilds the index itself after --apply).
rebuild_index(ROOT / "static" / "data" / "subcontinent_districts.json")
c4 = dbmod.get_db(); search_core.attach(c4)
before_chain = search_core.chain_for(c4, "NS.HR.3.6.3"); c4.close()
check("before: the index puts Ali Asgharpur under Panipat Rural NS.HR.I.2",
      before_chain and before_chain["chain"]["tehsil"]["id"] == "NS.HR.I.2")
code, out = run_tool("reparent", "--category", "Village", "--id", "NS.HR.3.6.3", "--parent", "NS.HR.I.1",
                     "--evidence", "LGD village 59450, subdistrict Panipat 375", "--approved-by", "owner (test)",
                     "--master", str(pm_path), "--db-path", _DB_PATH, "--apply")
print("    --- apply output ---\n    " + out.strip().replace("\n", "\n    "))
check("apply rebuilt the search index", code == 0 and "search index rebuilt" in out)
search_core._clear_caches()
c4 = dbmod.get_db(); search_core.attach(c4)
after_chain = search_core.chain_for(c4, "NS.HR.3.6.3"); c4.close()
check("index: Ali Asgharpur NS.HR.3.6.3 now under Panipat NS.HR.I.1",
      after_chain and after_chain["chain"]["tehsil"]["id"] == "NS.HR.I.1")
appmod._RATE_LIMIT_HITS.clear()
res = client.get("/api/search", query_string={"q": "Ali Asgharpur", "level": "village"})
items = [i for g in (res.get_json() or {}).get("groups", []) for i in g.get("items", [])]
hit = next((i for i in items if i.get("id") == "NS.HR.3.6.3"), None)
print(f"    /api/search hit: {hit and hit.get('context')!r}")
check("/api/search finds NS.HR.3.6.3 with Panipat (not Panipat Rural) in its context",
      hit is not None and "Panipat Rural" not in (hit.get("context") or "") and "Panipat" in (hit.get("context") or ""))
check("staff coverage: tehsil NS.HR.I.1 covers it, NS.HR.I.2 no longer does",
      staff_core.location_covers("NS.HR.I.1", "NS.HR.3.6.3") and not staff_core.location_covers("NS.HR.I.2", "NS.HR.3.6.3"))
conn.close()

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1)
print("ALL PASSED")
