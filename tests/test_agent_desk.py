"""Agent desk (2026-12-04, Back Office plan step 8): /agent folded into /office. The Agent
sidebar (My cases, Unclaimed here, Compass, History, Supplier directory), claiming a case in a
place they work (a Tehsil Agent covers its villages), replying in Case Chat, marking in progress
and resolved, Compass tasks, adding a Supplier, the member's case history, Agents not escalating,
and every Agent action landing in the audit log.

Standalone script like the other tests here. Run with: python3 tests/test_agent_desk.py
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




def actions_for(cid):
    st, d = detail(cid)
    return st, (d or {}).get("agent_actions"), d


def audit_actions(uid):
    conn = dbmod.get_db()
    rows = conn.execute("SELECT action, target_type, target_id FROM staff_actions WHERE actor_user_id = ? ORDER BY id", (uid,)).fetchall()
    conn.close()
    return [(r["action"], r["target_type"], str(r["target_id"])) for r in rows]


conn = dbmod.get_db()
case_core.register_supplier(conn, member_b["user_id"], "Plumbing", VID_A, "village", description="Pipes and pumps", price_list="Visit 200")
case_core.register_supplier(conn, plain["user_id"], "Tankers", VID_X, "village")
old_case = case_core.create_case(conn, member["user_id"], "service_request", VID_A, "Old pothole")["id"]
conn.execute("UPDATE qumanity_cases SET status = 'resolved' WHERE id = ?", (old_case,))
conn.commit()
conn.close()

print("=" * 70)
print("1. /agent folds into /office; the Agent sidebar")
print("=" * 70)
login(agent["private_code"])
res = client.get("/agent")
check("/agent redirects to the Back Office", res.status_code == 302 and res.headers["Location"].endswith("/office"))
m = client.get("/api/office/me").get_json()
check("Agent sees My cases, Unclaimed here, Compass and History",
      {"case_mine", "case_unclaimed", "compass", "case_history"} <= set(keys(m)))
check("Agent has the Supplier directory tool and no old /agent link",
      any(t["key"] == "suppliers" for t in m["tools"]) and not any(t.get("href") == "/agent" for t in m["tools"]))
check("Agent sees no Manager or Mentor queues", not ({"case_unassigned", "profile_change", "case"} & set(keys(m))))
st, ids = queue("case_unclaimed")
check("village Agent: only village A's new case is unclaimed here", ids == [case_a])
logout()
login(agent_t["private_code"])
st, ids = queue("case_unclaimed")
check("Tehsil Agent sees both villages' new cases", set(ids) == {case_a, case_b})
logout()
login(agent_x["private_code"])
st, ids = queue("case_unclaimed")
check("far Agent sees only their own village's case", ids == [case_x])
logout()

print("\n2. Claim")
login(agent["private_code"])
st, aa, _ = actions_for(case_a)
check("unclaimed case offers Claim", st == 200 and aa and aa["can_claim"] is True and aa["mine"] is False)
check("village Agent can't open village B's case (404)", detail(case_b)[0] == 404)
res = client.post(f"/api/office/cases/{case_b}/claim")
check("village Agent can't claim village B's case (404)", res.status_code == 404)
res = client.post(f"/api/office/cases/{case_a}/claim")
check("claim village A's case (200)", res.status_code == 200 and res.get_json()["case_status"] == "agent_assigned")
check("case A is now the village Agent's",
      raw("SELECT agent_user_id FROM qumanity_cases WHERE id = ?", (case_a,))["agent_user_id"] == agent["user_id"])
st, ids = queue("case_mine")
check("it moved to My cases", case_a in ids)
st, ids = queue("case_unclaimed")
check("and left Unclaimed here", case_a not in ids)
logout()
login(agent_t["private_code"])
res = client.post(f"/api/office/cases/{case_a}/claim")
check("another Agent can't take it any more (404)", res.status_code == 404)
logout()
login(member["private_code"])
logs = client.get(f"/api/cases/{case_a}/logs").get_json()["logs"]
check("member sees that an Agent picked it up", any("picked up" in (l["message"] or "") for l in logs))
logout()

print("\n3. Work the case: reply, in progress, Compass, resolve")
login(agent["private_code"])
st, aa, d = actions_for(case_a)
check("own case: can reply, next step is in progress only, can't resolve yet",
      aa["mine"] and aa["can_reply"] and aa["next_statuses"] == ["in_progress"] and aa["can_resolve"] is False)
check("the member's other cases here show in the history", [h["id"] for h in d["member_history"]] == [old_case])
check("no Manager tools for an Agent", d["can_assign"] is False and d["can_escalate"] is False)
res = client.post(f"/api/agent/cases/{case_a}/message", json={"message": "Tanker driver called, coming at 4pm"})
check("reply in Case Chat (200)", res.status_code == 200 and res.get_json()["author_role"] == "agent")
res = client.post(f"/api/agent/cases/{case_a}/resolve", json={"outcome_note": "x"})
check("can't resolve before in progress (400)", res.status_code == 400)
res = client.post(f"/api/agent/cases/{case_a}/status", json={"status": "escalated"})
check("Agent can't escalate (403)", res.status_code == 403)
check("status unchanged after refused escalate",
      raw("SELECT status FROM qumanity_cases WHERE id = ?", (case_a,))["status"] == "agent_assigned")
res = client.post(f"/api/agent/cases/{case_a}/status", json={"status": "in_progress"})
check("mark in progress (200)", res.status_code == 200)
st, aa, _ = actions_for(case_a)
check("now resolvable", aa["can_resolve"] is True)
res = client.post(f"/api/agent/cases/{case_a}/compass", json={"note": "Check tanker came", "due_at": "2026-12-06"})
check("add Compass task (200)", res.status_code == 200)
task_id = res.get_json()["id"]
st, items = client.get("/api/office/queue/compass").status_code, client.get("/api/office/queue/compass").get_json()["items"]
check("Compass queue shows it with its case", st == 200 and len(items) == 1 and items[0]["extra"]["case_id"] == case_a
      and items[0]["extra"]["due_at"] == "2026-12-06")
res = client.post(f"/api/agent/compass/{task_id}/done")
check("mark Compass task done (200)", res.status_code == 200)
check("Compass queue empty again", client.get("/api/office/queue/compass").get_json()["items"] == [])
res = client.post(f"/api/agent/cases/{case_a}/resolve", json={"outcome_note": "Tanker delivered 4pm"})
check("mark resolved (200)", res.status_code == 200 and res.get_json()["status"] == "resolved")
st, ids = queue("case_history")
check("resolved case is in History", case_a in ids)
st, ids = queue("case_mine")
check("and out of My cases", case_a not in ids)
st, aa, d = actions_for(case_a)
check("closed case still opens, with no actions left",
      st == 200 and aa["mine"] and not aa["can_reply"] and aa["next_statuses"] == [] and not aa["can_resolve"])
logout()
login(member["private_code"])
logs = client.get(f"/api/cases/{case_a}/logs").get_json()["logs"]
msgs = [l["message"] for l in logs]
check("member sees the reply and the outcome", "Tanker driver called, coming at 4pm" in msgs and "Tanker delivered 4pm" in msgs)
check("member doesn't see the Compass note", "Check tanker came" not in msgs)
logout()

print("\n4. Supplier directory and a commerce case")
login(agent["private_code"])
sup = client.get("/api/office/suppliers").get_json()["suppliers"]
check("directory lists the village A Supplier with Karma", [s["user_id"] for s in sup] == [member_b["user_id"]] and "karma" in sup[0])
conn = dbmod.get_db()
c_com = case_core.create_case(conn, member["user_id"], "commerce", VID_A, "Need a plumber")["id"]
conn.close()
res = client.post(f"/api/office/cases/{c_com}/claim")
check("claim a commerce case (200)", res.status_code == 200)
st, aa, _ = actions_for(c_com)
check("commerce case offers Supplier steps and Add a Supplier",
      "supplier_contacted" in aa["next_statuses"] and aa["can_supplier"] is True and "escalated" not in aa["next_statuses"])
res = client.post(f"/api/agent/cases/{c_com}/add-supplier", json={"supplier_user_id": member_b["user_id"]})
check("add the Supplier (200)", res.status_code == 200)
st, _, d = actions_for(c_com)
check("case shows the Supplier's name", d["case"]["supplier_name"] == user_row(member_b["user_id"])["name"])
logout()
login(plain["private_code"])
check("non-Agent directory refused (403)", client.get("/api/office/suppliers").status_code == 403)
logout()

print("\n5. Audit")
acts = audit_actions(agent["user_id"])
for action, ttype, tid in [("claim", "case", case_a), ("reply", "case", case_a), ("status", "case", case_a),
                           ("compass_task", "case", case_a), ("done", "compass_task", task_id),
                           ("resolve", "case", case_a), ("claim", "case", c_com), ("add_supplier", "case", c_com)]:
    check(f"audit has {action} on {ttype} {tid}", (action, ttype, str(tid)) in acts)
check("refused actions aren't audited", ("status", "case", str(case_a)) in acts and acts.count(("resolve", "case", str(case_a))) == 1)

print("\n6. Manager view of an Agent's case")
login(manager["private_code"])
st, aa, d = actions_for(case_a)
check("Manager opens it, with no Agent actions", st == 200 and aa is None)
logout()

print()
print("=" * 70)
print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
for f in FAILS:
    print("  -", f)
os.unlink(_DB_PATH)
sys.exit(1 if FAILS else 0)
