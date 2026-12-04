"""Back Office roles foundation (2026-12-03, plan step 4): staff_roles, roles_for() merging
founders + staff_roles + current council terms + active agents, Mentor-only Manager grant/revoke,
and the staff_actions audit log (explicit rows for profile changes and role changes, the
after-request hook for every other staff write).

Standalone script like the other tests here. Run with: python3 tests/test_staff_roles.py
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

# Location IDs typed by staff (Manager grants) resolve through the place index since 2026-12-04;
# build it up front instead of racing the app's background build.
import search_core  # noqa: E402
_idx = dbmod.get_db()
search_core.ensure_index(_idx, force=True, background=False)
_idx.close()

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




import datetime as dt  # noqa: E402

import staff_core  # noqa: E402

today = dt.date.today()

mentor = register("Mentor", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
manager = register("Manager", VILLAGE_A)
member = register("Member", VILLAGE_A)
head = register("Head", VILLAGE_A)
agent = register("Agent", VILLAGE_A)
pub = {u["user_id"]: user_row(u["user_id"])["public_id_12"] for u in (mentor, manager, member, head, agent)}


def roles_of(user_id):
    conn = dbmod.get_db()
    try:
        return staff_core.roles_for(conn, conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
    finally:
        conn.close()


def audit_rows(**where):
    conn = dbmod.get_db()
    try:
        return staff_core.list_actions(conn, limit=200, **where)
    finally:
        conn.close()


print("=" * 70)
print("1. Tables and roles_for() sources")
print("=" * 70)
check("migration 059 created staff_roles and staff_actions",
      raw("SELECT COUNT(*) AS n FROM sqlite_master WHERE name IN ('staff_roles','staff_actions')")["n"] == 2)
check("a plain member has no roles", roles_of(member["user_id"]) == [])
r = roles_of(mentor["user_id"])
check("a founder is the root Mentor at Earth, not revocable",
      len(r) == 1 and r[0]["role"] == "mentor" and r[0]["location_id"] == "EARTH" and r[0]["revocable"] is False)

raw_exec(
    "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, "
    "nomination_end, voting_start, voting_end, status) VALUES (99, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
    (VID_A, (today - dt.timedelta(days=60)).isoformat(), (today - dt.timedelta(days=50)).isoformat(),
     (today - dt.timedelta(days=45)).isoformat(), (today - dt.timedelta(days=35)).isoformat()),
)
raw_exec(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
    "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, NULL, 99, ?, ?)",
    (VID_A, head["user_id"], (today - dt.timedelta(days=5)).isoformat(), (today + dt.timedelta(days=20)).isoformat()),
)
r = roles_of(head["user_id"])
check("a serving village male head is a council role titled Nayak for that village",
      len(r) == 1 and r[0]["role"] == "council" and r[0]["title"] == "Nayak" and r[0]["location_id"] == VID_A)
raw_exec("UPDATE village_council SET leadership_end = ? WHERE male_head_user_id = ?",
         ((today - dt.timedelta(days=1)).isoformat(), head["user_id"]))
check("a head whose term ended has no council role", roles_of(head["user_id"]) == [])
raw_exec("UPDATE village_council SET leadership_end = ? WHERE male_head_user_id = ?",
         ((today + dt.timedelta(days=20)).isoformat(), head["user_id"]))

conn = dbmod.get_db()
import case_core  # noqa: E402
case_core.ensure_tables(conn)
conn.close()
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)",
         (agent["user_id"], VID_A))
r = roles_of(agent["user_id"])
check("an active agents row is an agent role at its village", len(r) == 1 and r[0]["role"] == "agent" and r[0]["location_id"] == VID_A)

print("=" * 70)
print("2. Granting the Manager role")
print("=" * 70)
login(member["private_code"])
check("a member can't see the staff list (403)", client.get("/api/admin/staff").status_code == 403)
check("a member can't grant (403)",
      client.post("/api/admin/staff/grant", json={"public_id": pub[member["user_id"]], "location_id": "CS.DL.3"}).status_code == 403)
check("a member can't read the audit log (403)", client.get("/api/admin/audit").status_code == 403)
res = client.get("/api/staff/me")
check("/api/staff/me answers an empty list for a member", res.status_code == 200 and res.get_json()["roles"] == [])
logout()

login(head["private_code"])
check("a council head can't grant either (403)",
      client.post("/api/admin/staff/grant", json={"public_id": pub[member["user_id"]], "location_id": "CS.DL.3"}).status_code == 403)
res = client.get("/api/staff/me")
check("/api/staff/me labels a head 'Nayak'", res.get_json()["roles"][0]["label"] == "Nayak")
logout()

login(mentor["private_code"])
res = client.post("/api/admin/staff/grant", json={"public_id": "000000000000", "location_id": "CS.DL.3"})
check("an unknown Public ID is refused (400)", res.status_code == 400 and "Public ID" in res.get_json()["error"])
res = client.post("/api/admin/staff/grant", json={"public_id": pub[manager["user_id"]], "location_id": "NOPE.1"})
check("an unknown Location ID is refused (400)", res.status_code == 400 and "No location" in res.get_json()["error"])
res = client.post("/api/admin/staff/grant", json={"public_id": pub[manager["user_id"]], "location_id": "CS.DL.3", "role": "mentor"})
check("only Manager can be granted (Mentor refused, 400)", res.status_code == 400)

res = client.post("/api/admin/staff/grant", json={"public_id": pub[manager["user_id"]], "location_id": "CS.DL.3", "preview": True})
p = res.get_json()
check("preview names the person and the District without writing",
      res.status_code == 200 and p["preview"] and p["level"] == "district" and p["location_name"]
      and raw("SELECT COUNT(*) AS n FROM staff_roles")["n"] == 0)

res = client.post("/api/admin/staff/grant", json={"public_id": pub[manager["user_id"]], "location_id": "CS.DL.3", "note": "First district"})
g = res.get_json()
check("grant creates a Manager role (201)", res.status_code == 201 and g["role"] == "manager" and g["location_id"] == "CS.DL.3")
row = raw("SELECT * FROM staff_roles WHERE id = ?", (g["id"],))
check("staff_roles keeps location, granted_by and no revoked_at",
      row["location_level"] == "district" and row["granted_by"] == mentor["user_id"] and row["revoked_at"] is None)
res = client.post("/api/admin/staff/grant", json={"public_id": pub[manager["user_id"]], "location_id": "CS.DL.3"})
check("granting the same role twice is refused (400)", res.status_code == 400 and "already" in res.get_json()["error"])
r = roles_of(manager["user_id"])
check("roles_for now includes the Manager role, revocable", len(r) == 1 and r[0]["role"] == "manager" and r[0]["revocable"])
check("location_covers: District covers its villages", staff_core.location_covers("CS.DL.3", VID_A))
check("location_covers: no partial-prefix match", not staff_core.location_covers("CS.DL.3", "CS.DL.30.1"))

res = client.get("/api/admin/staff")
d = res.get_json()
check("staff list shows the founder (not revocable) and the Manager",
      any(f["user_id"] == mentor["user_id"] for f in d["founders"]) and any(x["id"] == g["id"] for x in d["roles"]))

print("=" * 70)
print("3. Audit log")
print("=" * 70)
a = audit_rows(action="grant_role")
check("the grant is audited with the Mentor as actor",
      len(a) == 1 and a[0]["actor_user_id"] == mentor["user_id"] and a[0]["actor_role"] == "mentor"
      and a[0]["after"]["location_id"] == "CS.DL.3" and a[0]["note"] == "First district")
check("a refused grant writes no audit row", len(audit_rows(target_type="staff_role")) == 1)

# Profile change approve/reject carries before/after.
logout()
login(member["private_code"])
raw_exec("UPDATE users SET email = 'old@example.com' WHERE id = ?", (member["user_id"],))
res = client.post("/api/profile/save", json={"email": "new@example.com", "reason": "Old one closed"})
check("member queues an email change", res.status_code == 200 and res.get_json()["queued"] == ["email"])
ticket = raw("SELECT id, ref FROM profile_change_requests WHERE user_id = ? AND status = 'pending'", (member["user_id"],))
logout()
login(mentor["private_code"])
res = client.post(f"/api/admin/profile-changes/{ticket['id']}/decide", json={"approve": True, "note": "Checked"})
check("Mentor approves it", res.status_code == 200)
a = audit_rows(target_type="profile_change")
check("approval audited with ref, before and after",
      len(a) == 1 and a[0]["action"] == "approve" and a[0]["target_ref"] == ticket["ref"]
      and a[0]["before"] == {"email": "old@example.com"} and a[0]["after"] == {"email": "new@example.com"}
      and a[0]["note"] == "Checked")

# Generic hook: an Agent claiming a Case is an 'assign'; a refused call is not logged.
logout()
login(member["private_code"])
res = client.post("/api/cases/create", json={"case_type": "service_request", "subject": "Water tanker not coming"})
case_id = res.get_json()["id"]
logout()
login(member["private_code"])
res = client.post(f"/api/agent/cases/{case_id}/assign")
check("a non-agent can't claim the case", res.status_code >= 400)
check("...and nothing is audited for the refused call", audit_rows(target_type="case") == [])
logout()
login(agent["private_code"])
res = client.post(f"/api/agent/cases/{case_id}/assign")
check("the Agent claims the case", res.status_code == 200)
res = client.post(f"/api/agent/cases/{case_id}/message", json={"message": "On my way"})
check("the Agent replies in Case Chat", res.status_code == 200)
a = audit_rows(target_type="case")
check("assign and reply are both audited with actor_role agent",
      sorted(x["action"] for x in a) == ["assign", "reply"] and all(x["actor_role"] == "agent" for x in a)
      and all(x["target_id"] == str(case_id) for x in a))
check("the reply text is kept", any((x["after"] or {}).get("message") == "On my way" for x in a))
logout()

conn = dbmod.get_db()
staff_core.log_action(conn, mentor["user_id"], "mentor", "reset_pin", "account_recovery", 1,
                      after={"pin": "1234", "new_private_code": "x", "note": "ok"})
conn.close()
a = audit_rows(action="reset_pin")
check("secret-looking keys are dropped from the audit copy", a and a[0]["after"] == {"note": "ok"})

print("=" * 70)
print("4. Revoking")
print("=" * 70)
login(mentor["private_code"])
res = client.post(f"/api/admin/staff/{g['id']}/revoke", json={"note": "Moved away"})
check("Mentor removes the Manager role", res.status_code == 200 and res.get_json()["revoked_at"])
check("roles_for drops it straight away", roles_of(manager["user_id"]) == [])
res = client.post(f"/api/admin/staff/{g['id']}/revoke", json={})
check("revoking twice is a 404", res.status_code == 404)
a = audit_rows(action="revoke_role")
check("the revoke is audited with what was removed", len(a) == 1 and a[0]["before"]["location_id"] == "CS.DL.3" and a[0]["note"] == "Moved away")
res = client.post("/api/admin/staff/grant", json={"public_id": pub[manager["user_id"]], "location_id": "CS.DL.3"})
check("the same role can be granted again after removal", res.status_code == 201)
res = client.get("/api/admin/audit?limit=2")
check("audit API pages newest first", res.status_code == 200 and len(res.get_json()["actions"]) == 2
      and res.get_json()["actions"][0]["action"] == "grant_role")
res = client.get("/api/admin/staff?all=1")
check("?all=1 includes removed roles", any(x["revoked_at"] for x in res.get_json()["roles"]))
logout()

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
