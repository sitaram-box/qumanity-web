"""Birth date and time changes (owner rule 26 Dec 2026, birth_change_core.py).

  - A birth time that was never recorded (registered "I don't remember") is ADDED at once without
    approval and the member still has one free correction after it (owner 26 Dec 14:37Z) -- even
    when the real time is 12:00, the same as the noon placeholder.
  - The first change of a recorded time (date unchanged) saves at once, only after the member
    confirms it is their one free change. The next time change is a council ticket.
  - A date change is always a council ticket. The old values stay until approval.
  - One waiting change at a time; the member can withdraw it.
  - The village council decides; nobody decides their own; a village with no council falls to
    the Mentors; a stale ticket can't be approved; an approved date updates the sun sign.
  - The old phone-app routes (edit-request, identity-request) follow the same rule.

Standalone script like tests/test_identity_correction.py: python3 tests/test_birth_change.py
"""
from __future__ import annotations

import base64
import datetime as dt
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

_c = dbmod.get_db()
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1B', 'CS.DL.3.4', 'Rohini Sector 25')")
_c.commit()
_c.close()

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


client = appmod.app.test_client()


def village(vid, name):
    return {
        "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
        "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
        "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
        "village": {"id": vid, "name": name},
    }


VA, VB = village("CS.DL.3.4.1A", "Rohini Sector 24"), village("CS.DL.3.4.1B", "Rohini Sector 25")
_n = [0]


def register(prefix, loc, tob="06:00", tob_unknown=False, dob="1990-06-15"):
    _n[0] += 1
    payload = {"name": f"{prefix} {_n[0]}", "gender": "male", "dob": dob, "language": "English", "email": "",
               "phone": "", "pin": "12345", "assisted": False, "present_location": loc,
               "birth_location": {k: loc[k] for k in ("continent", "country", "zone", "state")}}
    if tob_unknown:
        payload["tob_unknown"] = True
    else:
        payload["tob"] = tob
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED {res.status_code} {res.get_data(as_text=True)[:400]}")
    return res.get_json()


def login(u):
    client.post("/logout")
    res = client.post("/login", json={"private_id": u["private_code"], "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED {res.status_code}")


def q(sql, params=()):
    c = dbmod.get_db()
    r = c.execute(sql, params).fetchone()
    c.close()
    return r


def ex(sql, params=()):
    c = dbmod.get_db()
    c.execute(sql, params)
    c.commit()
    c.close()


def seat(vid, male_id, female_id, cycle_id):
    today = dt.date.today()
    ex("INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, nomination_end, "
       "voting_start, voting_end, status) VALUES (?, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
       (cycle_id, vid, *[(today - dt.timedelta(days=d)).isoformat() for d in (20, 15, 10, 1)]))
    ex("INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, election_cycle_id, "
       "leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, ?, ?, ?, ?)",
       (vid, male_id, female_id, cycle_id, today.isoformat(), (today + dt.timedelta(days=30)).isoformat()))


admin = register("Admin", VB)
os.environ["QM_ADMIN_PRIVATE_IDS"] = admin["private_code"]
head_m, head_f = register("HeadM", VA), register("HeadF", VA)
seat("CS.DL.3.4.1A", head_m["user_id"], head_f["user_id"], 501)

print("1. No birth time recorded: adding one saves at once, even 12:00, and keeps the free correction")
nt = register("NoTime", VA, tob_unknown=True)
login(nt)
st = client.get("/api/profile/birth").get_json()
check("state: time not known, no time shown, free save available", st["birth_time_known"] is False and st["tob"] is None and st["free_time_change_left"] is True)
check("state: reviewer is the village council of Rohini Sector 24",
      st["reviewer"]["kind"] == "council" and st["reviewer"]["village_name"] == "Rohini Sector 24")
pv = client.post("/api/profile/birth", json={"preview": True, "dob": st["dob"], "tob": "12:00"}).get_json()
check("preview of 12:00 (same as the noon placeholder) is an ADD, not 'nothing'", pv["outcome"] == "add_time")
res = client.post("/api/profile/birth", json={"dob": st["dob"], "tob": "12:00"})
check("adding the time saves without approval (200, no ticket)", res.status_code == 200 and res.get_json()["ref"] is None)
row = q("SELECT tob, birth_time_known FROM users WHERE id = ?", (nt["user_id"],))
check("tob 12:00:00 and birth_time_known = 1", row["tob"] == "12:00:00" and row["birth_time_known"] == 1)
check("the free correction is still left after adding", res.get_json()["state"]["free_time_change_left"] is True)
check("log has time_added", q("SELECT action FROM birth_detail_log WHERE user_id = ?", (nt["user_id"],))["action"] == "time_added")
z = q("SELECT birth_chart FROM user_zodiac WHERE user_id = ?", (nt["user_id"],))
check("Kundali recomputed (birth chart present)", z and json.loads(z["birth_chart"]).get("ascendant"))

print("2. Registered with a time: the first correction is the free save; the next one goes to the council")
kt = register("Known", VA)
login(kt)
pv = client.post("/api/profile/birth", json={"preview": True, "tob": "05:40"}).get_json()
check("preview: free_time_change", pv["outcome"] == "free_time_change")
res = client.post("/api/profile/birth", json={"tob": "05:40", "confirm_free": True})
check("with confirm_free -> saved", res.status_code == 200 and q("SELECT tob FROM users WHERE id = ?", (kt["user_id"],))["tob"] == "05:40:00")
check("free save used up", res.get_json()["state"]["free_time_change_left"] is False)
res = client.post("/api/profile/birth", json={"tob": "05:40"})
check("same time again -> 'Nothing to change'", res.status_code == 400)

login(nt)
pv = client.post("/api/profile/birth", json={"preview": True, "dob": st["dob"], "tob": "06:50"}).get_json()
check("after adding a time, its first correction is free", pv["outcome"] == "free_time_change")
res = client.post("/api/profile/birth", json={"dob": st["dob"], "tob": "06:50"})
check("free correction without confirm_free -> 400", res.status_code == 400)
res = client.post("/api/profile/birth", json={"dob": st["dob"], "tob": "06:50", "confirm_free": True})
check("free correction with confirm_free -> saved", res.status_code == 200 and res.get_json()["state"]["free_time_change_left"] is False)
pv = client.post("/api/profile/birth", json={"preview": True, "dob": st["dob"], "tob": "07:10"}).get_json()
check("the next time change needs approval", pv["outcome"] == "needs_approval")
res = client.post("/api/profile/birth", json={"dob": st["dob"], "tob": "07:10", "confirm_free": True})
check("second change without a reason -> 400", res.status_code == 400)
mails_before = q("SELECT COUNT(*) AS n FROM qmail_messages WHERE to_user_id = ?", (nt["user_id"],))["n"]
proof = {"filename": "birth-certificate.pdf", "content_type": "application/pdf", "data": base64.b64encode(b"%PDF-1.4 test").decode()}
res = client.post("/api/profile/birth", json={"dob": st["dob"], "tob": "07:10", "reason": "hospital record", "attachment": proof})
j = res.get_json()
check("second change queued at once with a PC- reference", res.status_code == 200 and (j["ref"] or "").startswith("PC-"))
check("the proof sent with it is on the ticket", len(j["state"]["pending"]["proof"]) == 1)
check("the member got a Q-Mail about the ticket",
      q("SELECT COUNT(*) AS n FROM qmail_messages WHERE to_user_id = ?", (nt["user_id"],))["n"] > mails_before)
t2 = q("SELECT * FROM profile_change_requests WHERE id = ?", (j["request_id"],))
check("ticket is birth_change, scoped to the village", t2["request_type"] == "birth_change" and t2["location_id"] == "CS.DL.3.4.1A")
check("old time still in use while it waits", q("SELECT tob FROM users WHERE id = ?", (nt["user_id"],))["tob"] == "06:50:00")
res = client.post("/api/profile/birth", json={"dob": "1990-06-16", "reason": "x"})
check("another request while one waits -> 400", res.status_code == 400)
check("state shows the waiting change", client.get("/api/profile/birth").get_json()["pending"]["tob"] == "07:10")

print("3. Council: the village head decides; nobody decides their own; approval applies and logs")
login(head_m)
res = client.get(f"/api/admin/profile-changes/{t2['id']}")
check("village head can open it", res.status_code == 200 and res.get_json()["request_type"] == "birth_change")
res = client.post(f"/api/admin/profile-changes/{t2['id']}/note", json={"ask_proof": True})
check("head asks for proof -> note saved", res.status_code == 200 and res.get_json()["notes"][-1]["kind"] == "ask_proof")
login(nt)
st2 = client.get("/api/profile/birth").get_json()["pending"]
check("member sees the request for proof (reviewer's name hidden)", st2["proof_asked"] and st2["notes"][-1]["author"] is None)
res = client.post("/api/profile/birth/proof", json={"attachment": {"filename": "school.jpg", "content_type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8\xff").decode()}})
check("member uploads a second proof", res.status_code == 200 and len(res.get_json()["state"]["pending"]["proof"]) == 2)
res = client.post("/api/profile/birth/note", json={"body": "The certificate shows 07:10"})
check("member replies on the ticket", res.status_code == 200)
login(head_m)
res = client.post(f"/api/admin/profile-changes/{t2['id']}/decide", json={"approve": True})
check("approve without ticking 'proof checked' -> 400", res.status_code == 400)
res = client.post(f"/api/admin/profile-changes/{t2['id']}/decide", json={"approve": True, "proof_checked": True, "proof_tob": "07:15"})
check("head approves with the time shown on the proof -> 200", res.status_code == 200)
check("the proof's time (07:15) is applied, not the asked 07:10", q("SELECT tob FROM users WHERE id = ?", (nt["user_id"],))["tob"] == "07:15:00")
check("log has approved_change with the approver",
      q("SELECT decided_by FROM birth_detail_log WHERE user_id = ? AND action = 'approved_change'", (nt["user_id"],))["decided_by"] == head_m["user_id"])

# The head asks for his own date change.
login(head_m)
res = client.post("/api/profile/birth", json={"dob": "1990-09-01", "tob": "06:00", "reason": "school record"})
own = res.get_json()["request_id"]
check("a date change always needs approval (free change still unused)", res.get_json()["outcome"] == "needs_approval")
d = client.get(f"/api/admin/profile-changes/{own}").get_json()
check("detail flags it as his own request", d["own_request"] is True)
check("detail: sun sign moves Gemini -> Virgo and he is a sitting head",
      d["birth_effects"]["sign_changes"] and d["birth_effects"]["new_sun_sign"] == "Virgo" and d["birth_effects"]["sitting_head"])
res = client.post(f"/api/admin/profile-changes/{own}/decide", json={"approve": True, "proof_checked": True})
check("deciding your own change -> 403", res.status_code == 403)
check("writing a note on your own change -> 403", client.post(f"/api/admin/profile-changes/{own}/note", json={"body": "hi"}).status_code == 403)
check("dob unchanged", q("SELECT dob FROM users WHERE id = ?", (head_m["user_id"],))["dob"] == "1990-06-15")
login(head_f)
res = client.post(f"/api/admin/profile-changes/{own}/decide", json={"approve": True, "proof_checked": True, "proof_dob": "1990-09-01"})
check("the other head approves it; no time on the proof, so his chosen 06:00 stays -> 200", res.status_code == 200)
check("dob applied and sun sign recomputed",
      q("SELECT dob FROM users WHERE id = ?", (head_m["user_id"],))["dob"] == "1990-09-01"
      and q("SELECT sun_sign FROM user_zodiac WHERE user_id = ?", (head_m["user_id"],))["sun_sign"] == "Virgo")

print("4. Stale ticket, cancel, a village with no council, the old phone-app routes")
m = register("Member", VA)
login(m)
res = client.post("/api/profile/birth", json={"dob": "1991-01-02", "reason": "typo"})
tid = res.get_json()["request_id"]
ex("UPDATE users SET dob = '1991-01-03' WHERE id = ?", (m["user_id"],))
login(head_f)
res = client.post(f"/api/admin/profile-changes/{tid}/decide", json={"approve": True, "proof_checked": True})
check("stale ticket -> 409", res.status_code == 409)
login(m)
res = client.post("/api/profile/birth/cancel")
check("member withdraws it", res.status_code == 200 and res.get_json()["state"]["pending"] is None)

far = register("FarAway", VB)
login(far)
check("no council in Rohini Sector 25 -> reviewer is the Mentors", client.get("/api/profile/birth").get_json()["reviewer"]["kind"] == "mentors")
res = client.post("/api/profile/birth", json={"dob": "1990-06-20", "reason": "certificate"})
fid = res.get_json()["request_id"]
login(head_m)
check("another village's head can't see it (404)", client.get(f"/api/admin/profile-changes/{fid}").status_code == 404)
login(admin)
check("a Mentor can message the member directly", client.post(f"/api/admin/profile-changes/{fid}/note", json={"body": "Please bring your certificate to the Agent"}).status_code == 200)
check("a Mentor (global Admin) decides it, date taken from the proof",
      client.post(f"/api/admin/profile-changes/{fid}/decide", json={"approve": True, "proof_checked": True, "proof_dob": "1990-06-21"}).status_code == 200
      and q("SELECT dob FROM users WHERE id = ?", (far["user_id"],))["dob"] == "1990-06-21")
check("the member got the decision by Q-Mail",
      q("SELECT COUNT(*) AS n FROM qmail_messages WHERE to_user_id = ? AND subject LIKE '%approved%'", (far["user_id"],))["n"] == 1)

app_user = register("AppUser", VA)
login(app_user)
res = client.post("/api/dashboard/edit-request", json={"tob": "08:15"})
check("old edit-request: a time change without confirm_free -> 400 with the warning", res.status_code == 400)
res = client.post("/api/dashboard/edit-request", json={"tob": "08:15", "confirm_free": True})
check("old edit-request with confirm_free -> saved", res.status_code == 200 and res.get_json()["status"] == "saved")
res = client.post("/api/dashboard/edit-request", json={"dob": "1990-07-01", "reason": "certificate"})
check("old edit-request date change -> queued birth_change, not a Mentor-only edit ticket",
      res.status_code == 200 and q("SELECT request_type FROM profile_change_requests WHERE ref = ?", (res.get_json()["ref"],))["request_type"] == "birth_change")

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks PASSED.")
