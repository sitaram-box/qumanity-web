"""Manager desk (2026-12-03, Back Office plan step 7): a District Manager's case queues
(service requests, unassigned, escalated) inside their Location ID prefix, assigning and moving a
case to an Agent working in the case's area, escalating with a reason (Managers and the village
council head; the member never sees the reason), the read-only Agent roster, and the audit log.

Standalone script like the other tests here. Run with: python3 tests/test_manager_desk.py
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




import datetime as dt  # noqa: E402

import case_core  # noqa: E402

today = dt.date.today()
VID_X = "CS.DL.4.1.1A"   # a village outside the Manager's District CS.DL.3

mentor = register("Mentor", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
head = register("Head", VILLAGE_A)
manager = register("Manager", VILLAGE_A)
agent = register("Agent", VILLAGE_A)       # works in village A
agent_t = register("Tehsil Agent", VILLAGE_A)  # works across Tehsil CS.DL.3.4
agent_x = register("Far Agent", VILLAGE_B)    # works in VID_X, outside the Manager's District
member = register("Member", VILLAGE_A)
member_b = register("Member B", VILLAGE_B)
plain = register("Plain", VILLAGE_A)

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
conn = dbmod.get_db()
case_core.ensure_tables(conn)
conn.close()
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)", (agent["user_id"], VID_A))
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, 'CS.DL.3.4', 'tehsil', 1)", (agent_t["user_id"],))
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)", (agent_x["user_id"], VID_X))
login(mentor["private_code"])
res = client.post("/api/admin/staff/grant", json={"public_id": user_row(manager["user_id"])["public_id_12"], "location_id": "CS.DL.3"})
assert res.status_code == 201, res.get_data(as_text=True)
logout()

login(member["private_code"])
case_a = client.post("/api/cases/create", json={"case_type": "service_request", "subject": "Water tanker not coming"}).get_json()["id"]
logout()
login(member_b["private_code"])
case_b = client.post("/api/cases/create", json={"case_type": "service_request", "subject": "Street light broken"}).get_json()["id"]
logout()
conn = dbmod.get_db()
case_x = case_core.create_case(conn, member_b["user_id"], "service_request", VID_X, "Far away pothole")["id"]
conn.close()


def keys(m):
    return [i["key"] for s in m["sections"] for i in s["items"]]


def queue(key):
    res = client.get(f"/api/office/queue/{key}")
    return res.status_code, [r["id"] for r in (res.get_json() or {}).get("items", [])]


def detail(cid):
    res = client.get(f"/api/office/cases/{cid}")
    return res.status_code, res.get_json()


def assign(cid, uid, note=None):
    return client.post(f"/api/office/cases/{cid}/assign", json={"agent_user_id": uid, "note": note})


def escalate(cid, reason):
    return client.post(f"/api/office/cases/{cid}/escalate", json={"reason": reason})


print("=" * 70)
print("1. Manager sidebar and queues")
print("=" * 70)
login(manager["private_code"])
m = client.get("/api/office/me").get_json()
check("Manager sees Service requests, Unassigned and Escalated",
      {"case", "case_unassigned", "case_escalated"} <= set(keys(m)))
check("Manager has the Agents tool", any(t["key"] == "agents" for t in m["tools"]))
check("Manager does not see Mentor-only queues", "profile_change" not in keys(m) and "support" not in keys(m))
st, ids = queue("case_unassigned")
check("Unassigned has both District cases, not the far one", st == 200 and set(ids) == {case_a, case_b})
st, _ = detail(case_x)
check("far case hidden from the Manager (404)", st == 404)

print("\n2. Agent roster")
agents = client.get("/api/office/agents").get_json()["agents"]
names = {a["user_id"] for a in agents}
check("roster lists the village and Tehsil Agents", {agent["user_id"], agent_t["user_id"]} <= names)
check("roster leaves out the Agent outside the District", agent_x["user_id"] not in names)
check("roster rows carry counts and Public ID", all("open_cases" in a and "resolved_cases" in a and a.get("public_id") for a in agents))

print("\n3. Assign")
st, d = detail(case_a)
check("Manager can assign on village A case", st == 200 and d["can_assign"] is True)
eligible = [a["user_id"] for a in d["agents"]]
check("village A case offers the village A Agent and the Tehsil Agent", set(eligible) == {agent["user_id"], agent_t["user_id"]})
st, d_b = detail(case_b)
check("village B case offers only the Tehsil Agent", [a["user_id"] for a in d_b["agents"]] == [agent_t["user_id"]])
res = assign(case_b, agent["user_id"])
check("village A Agent refused for a village B case (400)", res.status_code == 400)
res = assign(case_a, plain["user_id"])
check("someone who isn't an Agent refused (400)", res.status_code == 400)
res = assign(case_a, None)
check("no Agent chosen refused (400)", res.status_code == 400)
res = assign(case_a, agent["user_id"], note="Call the member first")
check("assign case A to the village Agent (200)", res.status_code == 200 and res.get_json()["case_status"] == "agent_assigned")
row = raw("SELECT agent_user_id, status FROM qumanity_cases WHERE id = ?", (case_a,))
check("case A now with the village Agent", row["agent_user_id"] == agent["user_id"] and row["status"] == "agent_assigned")
st, ids = queue("case_unassigned")
check("case A left Unassigned", case_a not in ids and case_b in ids)
st, d = detail(case_a)
check("log names the Manager", any(l["author_role"] == "manager" and "Agent assigned" in (l["message"] or "") for l in d["logs"]))
check("Manager's note is staff only", any(l["visibility"] == "internal" and l["message"] == "Call the member first" for l in d["logs"]))
res = assign(case_a, agent["user_id"])
check("same Agent again refused (400)", res.status_code == 400)
res = assign(case_a, agent_t["user_id"])
check("move case A to the Tehsil Agent before work starts (200)", res.status_code == 200 and res.get_json()["previous_agent_user_id"] == agent["user_id"])
audit = raw("SELECT * FROM staff_actions WHERE action = 'assign' AND target_type = 'case' ORDER BY id DESC LIMIT 1")
check("assign written to the audit log", audit and audit["actor_user_id"] == manager["user_id"] and str(audit["target_id"]) == str(case_a))
raw_exec("UPDATE qumanity_cases SET status = 'in_progress' WHERE id = ?", (case_a,))
st, d = detail(case_a)
check("once work started, no assign box", d["can_assign"] is False)
res = assign(case_a, agent["user_id"])
check("moving an in-progress case refused (400)", res.status_code == 400)

print("\n4. Escalate")
res = escalate(case_a, "  ")
check("escalate needs a reason (400)", res.status_code == 400)
res = escalate(case_a, "Agent not answering for 3 days")
check("Manager escalates an in-progress case (200)", res.status_code == 200)
check("case A is escalated", raw("SELECT status FROM qumanity_cases WHERE id = ?", (case_a,))["status"] == "escalated")
st, ids = queue("case_escalated")
check("Escalated queue shows it", case_a in ids)
st, ids = queue("case_unassigned")
check("escalated case that still has an Agent is not in Unassigned", case_a not in ids)
res = escalate(case_a, "again")
check("escalating twice refused (400)", res.status_code == 400)
st, d = detail(case_a)
check("escalated case can be given to another Agent", d["can_assign"] is True)
res = escalate(case_b, "Needs the electricity board")
check("Manager escalates a new case (200)", res.status_code == 200)
st, ids = queue("case_unassigned")
check("escalated case with no Agent stays in Unassigned", case_b in ids)
audit = raw("SELECT * FROM staff_actions WHERE action = 'escalate' ORDER BY id DESC LIMIT 1")
check("escalate written to the audit log", audit and str(audit["target_id"]) == str(case_b))
logout()

login(member["private_code"])
logs = client.get(f"/api/cases/{case_a}/logs").get_json()
logs = logs.get("logs", logs) if isinstance(logs, dict) else logs
msgs = [l["message"] for l in logs]
check("member sees 'Passed up for senior review'", any("Passed up for senior review" in (x or "") for x in msgs))
check("member does not see the reason or the staff note",
      not any("not answering" in (x or "") or "Call the member" in (x or "") for x in msgs))
logout()

print("\n5. Council head: view and escalate, never assign")
login(head["private_code"])
m = client.get("/api/office/me").get_json()
check("head has no Unassigned queue or Agents tool", "case_unassigned" not in keys(m) and not any(t["key"] == "agents" for t in m["tools"]))
login_conn = dbmod.get_db()
c_new = case_core.create_case(login_conn, member["user_id"], "service_request", VID_A, "Broken hand pump")["id"]
login_conn.close()
st, d = detail(c_new)
check("head sees a village case, cannot assign, can escalate", st == 200 and d["can_assign"] is False and d["can_escalate"] is True and d["agents"] == [])
res = assign(c_new, agent["user_id"])
check("head assign refused (403)", res.status_code == 403)
check("head roster refused (403)", client.get("/api/office/agents").status_code == 403)
res = escalate(c_new, "Needs the Tehsil")
check("head escalates their village case (200)", res.status_code == 200)
st, _ = detail(case_b)
check("head can't open a village B case (404)", st == 404)
logout()

print("\n6. Agent and plain member")
c_own = raw_exec("INSERT INTO qumanity_cases (case_type, member_user_id, agent_user_id, location_id, location_level, subject, status) "
                 "VALUES ('service_request', ?, ?, ?, 'village', 'Ration card', 'agent_assigned')",
                 (member["user_id"], agent_t["user_id"], VID_A))
login(agent_t["private_code"])
check("the Agent can open their own case", detail(c_own)[0] == 200)
res = assign(c_own, agent["user_id"])
check("an Agent can't assign through the Back Office (403)", res.status_code == 403)
res = escalate(c_own, "x")
check("an Agent can't escalate here (403)", res.status_code == 403)
res = assign(case_b, agent_t["user_id"])
check("an Agent can't assign a case they could claim either (403)", res.status_code == 403)
logout()
login(plain["private_code"])
check("plain member gets 404 on a case", detail(case_a)[0] == 404)
check("plain member assign 404", assign(case_b, agent_t["user_id"]).status_code == 404)
logout()

print("\n7. Mentor")
login(mentor["private_code"])
st, ids = queue("case_unassigned")
check("Mentor sees the far case too", case_x in ids)
check("Mentor roster includes every Agent",
      {agent["user_id"], agent_t["user_id"], agent_x["user_id"]} <= {a["user_id"] for a in client.get("/api/office/agents").get_json()["agents"]})
st, d = detail(case_x)
check("Mentor can assign the far case to its own Agent", d["can_assign"] and [a["user_id"] for a in d["agents"]] == [agent_x["user_id"]])
res = assign(case_x, agent_x["user_id"])
check("Mentor assigns (200)", res.status_code == 200)
st, d = detail(case_x)
check("log names the Mentor", any(l["author_role"] == "mentor" for l in d["logs"]))
logout()

login(agent_x["private_code"])
st, d = detail(case_x)
check("the assigned Agent can open their case", st == 200 and d["case"]["is_my_case"] is True)
check("the Agent's own case lists it", case_x in [c["id"] for c in client.get("/api/agent/cases").get_json().get("cases", [])])
logout()

print()
print("=" * 70)
print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
for f in FAILS:
    print("  -", f)
os.unlink(_DB_PATH)
sys.exit(1 if FAILS else 0)
