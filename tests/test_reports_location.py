"""Citizen Reports location fix (2026-12-03): a new report saves the village it was filed in
(reports_core.create used to write the literal 'village'), migration 060 repairs old rows from
their escalation trail or holder without guessing, and the Back Office shows the filed village.

Standalone script like the other tests here. Run with: python3 tests/test_reports_location.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402

# 2026-11-08 (Phase 1 corrective task): registration now verifies a real (non-provisional)
# Village against india_villages, the same way profile-change already does -- every throwaway
# test DB starts with that table empty, so any test registering a real village through the real
# /api/auth/register route must seed its row here first (same pattern as
# tests/test_global_account.py's section 16/18).
_seed_conn = dbmod.get_db()
_seed_conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed_conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1B', 'CS.DL.3.4', 'Rohini Sector 25')")
_seed_conn.commit()
_seed_conn.close()


FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()

VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
VILLAGE_B = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"},
}
VID_A, VID_B = VILLAGE_A["village"]["id"], VILLAGE_B["village"]["id"]
JAPAN_LOC = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_JPN", "name": "Japan"}}

_n = [0]


def register(name_prefix, birth_location, present_location=None, tob="06:00", tob_unknown=False):
    _n[0] += 1
    # Birth location now stops at State (2026-11-19); present_location (defaulting to the same
    # village the caller passed) still needs the full chain, so it's captured BEFORE
    # birth_location is trimmed down for registration's own payload. A village-level
    # birth_location (the "legacy" shape this file's own tests need) can only be simulated
    # afterward via a direct DB write -- see raw_exec() calls below.
    full_present = present_location or birth_location
    birth_payload = {k: birth_location[k] for k in ("continent", "country", "zone", "state") if k in birth_location}
    payload = {
        "name": f"{name_prefix} {_n[0]}", "gender": "male", "dob": "1990-06-15",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": birth_payload, "present_location": full_present,
        "assisted": False,
    }
    if tob_unknown:
        payload["tob_unknown"] = True
    else:
        payload["tob"] = tob
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def login(private_code, pin="12345"):
    res = client.post("/login", json={"private_id": private_code, "pin": pin})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")


def logout():
    client.post("/logout")


def raw(sql, params=()):
    conn = dbmod.get_db()
    row = conn.execute(sql, params).fetchone()
    conn.close()
    return row


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


def user_row(user_id):
    conn = dbmod.get_db()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row)




import importlib.util  # noqa: E402
import json  # noqa: E402

import office_core  # noqa: E402

member = register("Reporter", VILLAGE_A)
login(member["private_code"])

print("=" * 70)
print("1. New reports save the village they were filed in")
print("=" * 70)
res = client.post("/api/reports", json={"body": "Drain blocked near the school"})
rid = res.get_json()["id"]
row = raw("SELECT * FROM reports WHERE id = ?", (rid,))
check("location_id is the village ID, not the word 'village'", row["location_id"] == VID_A)
check("location_level is still 'village' and the holder is the same village",
      row["location_level"] == "village" and row["current_holder_level"] == "village" and row["current_holder_id"] == VID_A)
res = client.get(f"/api/reports/{rid}")
check("the report's own page shows the real village", res.status_code == 200 and res.get_json()["location_id"] == VID_A)
logout()

print("=" * 70)
print("2. Migration 060 repairs the old rows")
print("=" * 70)
uid = str(member["user_id"])
never = raw_exec(
    "INSERT INTO reports (user_id, location_id, location_level, body, current_holder_level, current_holder_id) "
    "VALUES (?, 'village', 'village', 'old, never escalated', 'village', ?)", (uid, VID_A))
escalated = raw_exec(
    "INSERT INTO reports (user_id, location_id, location_level, body, current_holder_level, current_holder_id, escalation_path, status) "
    "VALUES (?, 'village', 'village', 'old, escalated', 'tehsil', 'CS.DL.3.4', ?, 'escalated')",
    (uid, json.dumps([{"level": "village", "id": VID_B, "at": "2026-11-01T00:00:00", "outcome": "escalated"}])))
unknown = raw_exec(
    "INSERT INTO reports (user_id, location_id, location_level, body, current_holder_level, current_holder_id, status) "
    "VALUES (?, 'village', 'village', 'old, no trail', 'tehsil', 'CS.DL.3.4', 'escalated')", (uid,))
spec = importlib.util.spec_from_file_location("m060", os.path.join(ROOT, "migrations", "060_reports_location_id.py"))
m060 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m060)
conn = dbmod.get_db()
m060.run(conn)
m060.run(conn)  # running it twice changes nothing more
conn.close()
check("a never-escalated report gets its holder village", raw("SELECT location_id FROM reports WHERE id = ?", (never,))["location_id"] == VID_A)
check("an escalated report gets the village it started in, not the Tehsil",
      raw("SELECT location_id FROM reports WHERE id = ?", (escalated,))["location_id"] == VID_B)
check("a row with no village on record is left alone, not guessed",
      raw("SELECT location_id FROM reports WHERE id = ?", (unknown,))["location_id"] == "village")
check("the new report from section 1 is untouched", raw("SELECT location_id FROM reports WHERE id = ?", (rid,))["location_id"] == VID_A)

print("=" * 70)
print("3. Back Office shows the filed village, and the holder once escalated")
print("=" * 70)
conn = dbmod.get_db()
rows = {r["id"]: r for r in office_core._reports(conn, {"mentor": True, "village_heads": []})}
conn.close()
check("filed and still at village level", rows[rid]["location"] == f"Village {VID_A}")
check("escalated shows both", rows[escalated]["location"] == f"Village {VID_B} (now with Tehsil CS.DL.3.4)")

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
