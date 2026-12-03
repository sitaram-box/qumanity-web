"""Edit Profile add-vs-change (2026-12-03, owner decisions 1-4) and the Admin Queue's Profile
Changes source: adding a missing value saves at once (unverified), changing or clearing a saved
one queues one PC- ticket for a Mentor, mixed saves split, unchanged fields are ignored, email and
phone must be unique, approval is blocked when stale, and the feed/detail/decide routes work and
stay Mentor-only.

Standalone script like the other tests here. Run with: python3 tests/test_profile_add_vs_change.py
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



admin = register("Mentor", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = admin["private_code"]
member = register("Member", VILLAGE_A)
other = register("Other", VILLAGE_A)
head_m = register("HeadM", VILLAGE_A)
head_f = register("HeadF", VILLAGE_A)
def seat_council(village_id, male_id, female_id, cycle_id):
    import datetime as dt
    today = dt.date.today()
    raw_exec(
        "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, "
        "nomination_end, voting_start, voting_end, status) VALUES (?, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
        (cycle_id, village_id,
         (today - dt.timedelta(days=20)).isoformat(), (today - dt.timedelta(days=15)).isoformat(),
         (today - dt.timedelta(days=10)).isoformat(), (today - dt.timedelta(days=1)).isoformat()),
    )
    raw_exec(
        "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
        "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, ?, ?, ?, ?)",
        (village_id, male_id, female_id, cycle_id, today.isoformat(), (today + dt.timedelta(days=30)).isoformat()),
    )


seat_council(VID_A, head_m["user_id"], head_f["user_id"], 900)
mid = member["user_id"]

print("\n1. Adding missing values saves now")
login(member["private_code"])
st = client.get("/api/profile/save").get_json()
check("GET returns empty email/phone", st["values"]["email"] == "" and st["values"]["phone"] == "")
res = client.post("/api/profile/save", json={"email": "member@example.com", "phone": "+91 98765 43210"})
j = res.get_json()
check("200 on pure additions", res.status_code == 200)
check("both reported saved, nothing queued", j["saved"] == ["email", "phone"] and j["queued"] == [] and j["ref"] is None)
u = user_row(mid)
check("email and phone written to users", u["email"] == "member@example.com" and u["phone"] == "+91 98765 43210")
check("new contact is unverified", u["email_verified_at"] is None and u["phone_verified_at"] is None)
check("no ticket created", raw("SELECT COUNT(*) c FROM profile_change_requests WHERE user_id = ?", (mid,))["c"] == 0)

print("\n2. Unchanged fields are ignored")
res = client.post("/api/profile/save", json={"name": u["name"], "email": "MEMBER@example.com", "phone": "+919876543210"})
check("400 Nothing to change", res.status_code == 400 and res.get_json()["error"] == "Nothing to change")

print("\n3. Changing needs a reason, then queues")
res = client.post("/api/profile/save", json={"email": "new@example.com"})
check("change without reason refused", res.status_code == 400 and "why" in res.get_json()["error"])
res = client.post("/api/profile/save", json={"email": "new@example.com", "middle_name": "Kumar", "reason": "Old inbox closed"})
j = res.get_json()
check("mixed save splits: middle name saved, email queued", j["saved"] == ["middle_name"] and j["queued"] == ["email"])
check("ref looks like PC-000001", bool(j["ref"]) and j["ref"].startswith("PC-") and len(j["ref"]) == 9)
u = user_row(mid)
check("old email still live", u["email"] == "member@example.com")
check("middle name applied", u["middle_name"] == "Kumar")
check("state shows pending", j["state"]["pending"]["fields"] == {"email": "new@example.com"})
ref1 = j["ref"]

print("\n4. A second change merges into the same ticket; clearing counts as a change")
res = client.post("/api/profile/save", json={"phone": "", "reason": "No phone now"})
j = res.get_json()
check("clear phone queued, same ref", j["queued"] == ["phone"] and j["ref"] == ref1)
check("one pending ticket", raw("SELECT COUNT(*) c FROM profile_change_requests WHERE user_id = ? AND status = 'pending'", (mid,))["c"] == 1)
t = raw("SELECT * FROM profile_change_requests WHERE user_id = ? AND status = 'pending'", (mid,))
check("fields merged", json.loads(t["fields_json"]) == {"email": "new@example.com", "phone": None})
check("old values kept", json.loads(t["old_values_json"]) == {"email": "member@example.com", "phone": "+91 98765 43210"})
check("phone still live", user_row(mid)["phone"] == "+91 98765 43210")
res = client.post("/api/profile/save", json={"name": "", "reason": "x"})
check("name can't be cleared", res.status_code == 400 and "empty" in res.get_json()["error"])

print("\n5. Uniqueness")
logout(); login(other["private_code"])
res = client.post("/api/profile/save", json={"email": "Member@Example.com"})
check("email used by another account refused", res.status_code == 400 and "already used" in res.get_json()["error"])
res = client.post("/api/profile/save", json={"phone": "9876543210"})
check("same phone written differently refused", res.status_code == 400 and "already used" in res.get_json()["error"])
res = client.post("/api/profile/save", json={"email": "bad-address"})
check("invalid email refused", res.status_code == 400)
check("nothing written after refusals", user_row(other["user_id"])["email"] in (None, ""))

print("\n6. Legacy route uses the same rule")
res = client.post("/api/dashboard/edit-request", json={"name": user_row(other["user_id"])["name"], "email": "other@example.com", "phone": "", "reason": ""})
j = res.get_json()
check("legacy add saved, not queued", res.status_code == 200 and j["status"] == "saved" and j["saved"] == ["email"])
check("legacy blank phone ignored (not a clear)", user_row(other["user_id"])["phone"] in (None, ""))

print("\n7. Admin Queue: feed, detail, scope")
logout(); login(head_m["private_code"])
feed = client.get("/api/admin/panel/feed").get_json()
check("council head's feed has no profile_change items", not any(i["source"] == "profile_change" for i in feed["items"]))
check("council head gets 404 on the ticket", client.get(f"/api/admin/profile-changes/{t['id']}").status_code == 404)
check("council head can't decide it", client.post(f"/api/admin/profile-changes/{t['id']}/decide", json={"approve": True}).status_code == 404)
logout(); login(admin["private_code"])
feed = client.get("/api/admin/panel/feed").get_json()
pcs = [i for i in feed["items"] if i["source"] == "profile_change"]
check("Mentor feed lists the ticket", len(pcs) == 1 and pcs[0]["ref"] == ref1 and "Email" in pcs[0]["title"])
d = client.get(f"/api/admin/profile-changes/{t['id']}").get_json()
rows = {r["field"]: r for r in d["rows"]}
check("detail shows was/requested", rows["email"]["was"] == "member@example.com" and rows["email"]["requested"] == "new@example.com")
check("detail: cleared phone requested empty", rows["phone"]["requested"] == "")
check("detail not stale", d["stale"] == [])

print("\n8. Stale ticket is blocked; reject works with a note")
raw_exec("UPDATE users SET email = 'moved@example.com' WHERE id = ?", (mid,))
d = client.get(f"/api/admin/profile-changes/{t['id']}").get_json()
check("detail flags stale email", d["stale"] == ["Email"])
res = client.post(f"/api/admin/profile-changes/{t['id']}/decide", json={"approve": True})
check("approve refused with 409", res.status_code == 409)
check("ticket still pending", raw("SELECT status FROM profile_change_requests WHERE id = ?", (t["id"],))["status"] == "pending")
res = client.post(f"/api/admin/profile-changes/{t['id']}/decide", json={"approve": False, "note": "Please resend"})
r = raw("SELECT status, decision_note FROM profile_change_requests WHERE id = ?", (t["id"],))
check("rejected with note", res.status_code == 200 and r["status"] == "rejected" and r["decision_note"] == "Please resend")

print("\n9. Approve applies and resets verification")
raw_exec("UPDATE users SET email_verified_at = '2026-12-01', phone_verified_at = '2026-12-01' WHERE id = ?", (mid,))
logout(); login(member["private_code"])
j = client.post("/api/profile/save", json={"email": "fresh@example.com", "reason": "New job"}).get_json()
check("new ticket gets a new ref", j["ref"] and j["ref"] != ref1)
tid = raw("SELECT id FROM profile_change_requests WHERE user_id = ? AND status = 'pending'", (mid,))["id"]
logout(); login(admin["private_code"])
res = client.post(f"/api/admin/profile-changes/{tid}/decide", json={"approve": True})
u = user_row(mid)
check("approved email applied", res.status_code == 200 and u["email"] == "fresh@example.com")
check("email verification reset, phone kept", u["email_verified_at"] is None and u["phone_verified_at"] == "2026-12-01")

print("\n10. Cancel own pending request")
logout(); login(member["private_code"])
client.post("/api/profile/save", json={"name": "Renamed Person", "reason": "Spelling"})
res = client.post("/api/profile/save/cancel")
check("cancelled", res.status_code == 200 and res.get_json()["state"]["pending"] is None)
check("second cancel is 404", client.post("/api/profile/save/cancel").status_code == 404)

print("\n" + "=" * 70)
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
