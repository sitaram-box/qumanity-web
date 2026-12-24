"""Back Office /office (2026-12-03, plan step 5): who gets in, the role-built sidebar for a
Mentor, a village Nayak, a District Manager and an Agent, each queue's rows staying inside the
viewer's scope, the read-only case view, and actions still going through the existing routes.

Standalone script like the other tests here. Run with: python3 tests/test_office.py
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

import admin_queries_core  # noqa: E402
import case_core  # noqa: E402
import local_area_core  # noqa: E402
import reports_core  # noqa: E402

today = dt.date.today()

mentor = register("Mentor", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
head = register("Head", VILLAGE_A)
manager = register("Manager", VILLAGE_A)
agent = register("Agent", VILLAGE_A)
member = register("Member", VILLAGE_A)
member_b = register("Member B", VILLAGE_B)

# A serving Nayak for village A, an Agent at village A, a Manager for the District.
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
login(mentor["private_code"])
res = client.post("/api/admin/staff/grant", json={"public_id": user_row(manager["user_id"])["public_id_12"], "location_id": "CS.DL.3"})
assert res.status_code == 201, res.get_data(as_text=True)
logout()

# One item in each queue.
raw_exec("UPDATE users SET email = 'old@example.com' WHERE id = ?", (member["user_id"],))
login(member["private_code"])
client.post("/api/profile/save", json={"email": "new@example.com", "reason": "Old one closed"})
res = client.post("/api/cases/create", json={"case_type": "service_request", "subject": "Water tanker not coming"})
case_a = res.get_json()["id"]
logout()
login(member_b["private_code"])
res = client.post("/api/cases/create", json={"case_type": "service_request", "subject": "Street light broken"})
case_b = res.get_json()["id"]
logout()
conn = dbmod.get_db()
query_id = admin_queries_core.create(conn, member["user_id"], "query", "Cannot see my wallet", "Help please")
report = reports_core.create(conn, member["user_id"], VID_A, "Drain blocked near the school", False)
conn.execute("INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
             "VALUES ('village', ?, ?, 'Road repair', 'Please fix the road', 'open', ?)",
             (VID_A, member["user_id"], dt.datetime.utcnow().isoformat()))
conn.execute("INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
             "VALUES ('village', ?, ?, 'Other village', 'Not for A', 'open', ?)",
             (VID_B, member_b["user_id"], dt.datetime.utcnow().isoformat()))
conn.commit()
local_area_core.ensure_tables(conn)
la_id = local_area_core.create_local_area(conn, mentor["user_id"], VID_A, "North block", True)
local_area_core.request_move(conn, member["user_id"], la_id, VILLAGE_A)
conn.close()
move = raw("SELECT * FROM local_area_move_requests WHERE user_id = ?", (member["user_id"],))


def me():
    res = client.get("/api/office/me")
    return res.status_code, res.get_json()


def keys(m):
    return [i["key"] for s in m["sections"] for i in s["items"]]


def tools(m):
    return [t["key"] for t in m["tools"]]


def queue(key):
    res = client.get(f"/api/office/queue/{key}")
    return res.status_code, (res.get_json() or {}).get("items", [])


print("=" * 70)
print("1. Who gets in")
print("=" * 70)
login(member["private_code"])
check("a plain member is sent back to the dashboard from /office", client.get("/office").status_code == 302)
check("a plain member gets 403 from /api/office/me", me()[0] == 403)
check("a plain member gets 403 from a queue", queue("all")[0] == 403)
html = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("a plain member's dashboard has no Admin link", 'id="qm-office-link"' not in html)
logout()

login(mentor["private_code"])
check("a Mentor opens /office (200)", client.get("/office").status_code == 200)
html = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("the Mentor's Admin button now links to /office", 'id="qm-office-link"' in html and 'href="/office"' in html)
check("the old Admin Queue pane is gone from the dashboard", 'id="ap-list"' not in html)
check("the old Explorer modal is gone (the Location Explorer is a Back Office tool)", 'id="qm-explorer-modal"' not in html and "multiview.js" not in html)
logout()

print("=" * 70)
print("2. Sidebars per role")
print("=" * 70)
login(mentor["private_code"])
code, m = me()
check("Mentor: All open + every queue",
      code == 200 and keys(m)[:1] == ["all"] and all(k in keys(m) for k in
      ("profile_change", "identity", "report", "support", "recovery", "council", "local_area", "case", "case_unassigned")))
check("Mentor: tools include Staff, Audit, Agents, Explorer, Q-Cards, Database",
      all(t in tools(m) for t in ("staff", "audit", "agents", "explorer", "q_cards", "database")))
counts = {i["key"]: i["count"] for s in m["sections"] for i in s["items"]}
check("Mentor counts: 1 profile change, 1 support, 2 council, 2 cases, 1 move",
      counts["profile_change"] == 1 and counts["support"] == 1 and counts["council"] == 2
      and counts["case"] == 2 and counts["local_area"] == 1)
code, rows = queue("all")
srcs = sorted({r["source"] for r in rows})
check("Mentor 'All open' merges every source", all(s in srcs for s in ("profile_change", "query", "report", "council", "local_area", "case")))
check("every row has the common shape with a ref",
      all(set(("queue", "source", "id", "ref", "title", "requester", "location", "status", "created_at", "assignee", "extra")) <= set(r) for r in rows)
      and all(r["ref"] for r in rows))
check("refs use their prefixes", {r["ref"][:2] for r in rows} >= {"PC", "QS", "RP", "CQ", "LA", "CS"})
logout()

login(head["private_code"])
code, m = me()
# "duplicates" (2026-12-24): a village council head reviews possible duplicate accounts in their village.
check("Nayak: only own-village queues (incl. Under-18 requests), no Mentor-only ones",
      code == 200 and set(keys(m)) == {"all", "identity", "report", "council", "local_area", "case", "duplicates", "minor"})
check("Nayak: Explorer tool, no Staff/Audit", "explorer" in tools(m) and "staff" not in tools(m) and "audit" not in tools(m))
code, rows = queue("council")
check("Nayak sees only village A's council message", code == 200 and [r["title"] for r in rows] == ["Road repair"])
code, rows = queue("case")
check("Nayak sees only village A's case", [r["id"] for r in rows] == [case_a])
check("Nayak can't open the Mentor-only Profile changes queue (403)", queue("profile_change")[0] == 403)
check("Nayak can't open Support (403)", queue("support")[0] == 403)
res = client.get(f"/api/office/cases/{case_b}")
check("Nayak can't open village B's case (404)", res.status_code == 404)
logout()

login(manager["private_code"])
code, m = me()
check("Manager: Cases (all + unassigned + escalated), Under-18 requests (stand-in), the Location Explorer and the Agents tool",
      set(keys(m)) == {"all", "case", "case_unassigned", "case_escalated", "minor"} and tools(m) == ["explorer", "agents", "stamps"])
code, rows = queue("case")
check("Manager for District CS.DL.3 sees cases in both of its villages", sorted(r["id"] for r in rows) == sorted([case_a, case_b]))
res = client.get(f"/api/office/cases/{case_a}")
check("Manager can read a case in scope", res.status_code == 200 and res.get_json()["case"]["ref"] == f"CS-{case_a:06d}")
res = client.get("/api/office/agents")
check("Manager's roster lists the village A Agent", res.status_code == 200 and [a["name"] for a in res.get_json()["agents"]] == [user_row(agent["user_id"])["name"]])
check("Manager can't see the council inbox (403)", queue("council")[0] == 403)
logout()

login(agent["private_code"])
code, m = me()
check("Agent: My cases, Unclaimed here, Compass, History and the Supplier directory",
      set(keys(m)) == {"case_mine", "case_unclaimed", "compass", "case_history"} and tools(m) == ["suppliers", "stamps"])
code, rows = queue("case_unclaimed")
check("Agent sees village A's unclaimed case only", [r["id"] for r in rows] == [case_a])
check("Agent has no 'All open' (403)", queue("all")[0] == 403)
check("Agent can't open the Agents roster (403)", client.get("/api/office/agents").status_code == 403)
res = client.get(f"/api/office/cases/{case_b}")
check("Agent can't read a case outside their village (404)", res.status_code == 404)
client.post(f"/api/agent/cases/{case_a}/assign")
code, rows = queue("case_mine")
check("after claiming, it moves to My cases", [r["id"] for r in rows] == [case_a] and rows[0]["assignee"])
logout()

print("=" * 70)
print("3. Actions still go through the existing routes")
print("=" * 70)
login(head["private_code"])
res = client.post(f"/api/local-areas/requests/{move['id']}/decide", json={"decision": "approve"})
check("Nayak approves the Local Area move from the Back Office's button route", res.status_code == 200)
check("...and it leaves the queue", queue("local_area")[1] == [])
logout()
login(mentor["private_code"])
pc = queue("profile_change")[1][0]
res = client.post(f"/api/admin/profile-changes/{pc['id']}/decide", json={"approve": False, "note": "Ask again"})
check("Mentor rejects the profile change", res.status_code == 200 and queue("profile_change")[1] == [])
check("...and it is audited", raw("SELECT COUNT(*) AS n FROM staff_actions WHERE target_type = 'profile_change' AND action = 'reject'")["n"] == 1)
res = client.get("/api/admin/panel/feed")
check("the original Admin Panel feed still answers for the phone app", res.status_code == 200 and "items" in res.get_json())
logout()

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
