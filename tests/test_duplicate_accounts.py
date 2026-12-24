"""Possible duplicate accounts (2026-12-24, owner rule "one person = one account"; duplicate_core.py).

Checks: registration is never refused; a pair is flagged only when name AND date of birth match
plus one more signal (village, phone/email, time of birth); twins with different first names,
common names with different birth dates, and a family sharing one phone are not flagged; a day/month
swap and a small spelling slip are; the flag shows to the village council head and Mentors only,
with signal names but no phone, email or device value; "Same person" needs a note and goes to a
Mentor; only a Mentor keeps one account and retires the other (sign-in then refused); "Different
people" clears the pair and a rescan does not reopen it; scan_all's report saves nothing; every
decision is audit-logged.

Standalone script like the other tests here. Run with: python3 tests/test_duplicate_accounts.py
"""
from __future__ import annotations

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
os.environ.pop("QM_ADMIN_PRIVATE_IDS", None)

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import duplicate_core  # noqa: E402

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def raw(sql, params=()):
    c = dbmod.get_db()
    try:
        return c.execute(sql, params).fetchall()
    finally:
        c.close()


def raw_exec(sql, params=()):
    c = dbmod.get_db()
    c.execute(sql, params)
    c.commit()
    c.close()


raw_exec("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
raw_exec("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1B', 'CS.DL.3.4', 'Rohini Sector 25')")


def place(vid, vname):
    return {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
            "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
            "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
            "village": {"id": vid, "name": vname}}


A = place("CS.DL.3.4.1A", "Rohini Sector 24")
B = place("CS.DL.3.4.1B", "Rohini Sector 25")
client = appmod.app.test_client()
STATUS = []


def register(name, dob, where=A, tob="06:00", phone="", email="", gender="male"):
    cl = appmod.app.test_client()  # each person on their own phone (so a device signal, if any, never matches)
    res = cl.post("/api/auth/register", json={
        "name": name, "gender": gender, "dob": dob, "tob": tob, "language": "English", "email": email, "phone": phone,
        "pin": "12345", "birth_location": {k: where[k] for k in ("continent", "country", "zone", "state")},
        "present_location": where, "assisted": False, "confirm_new_account_despite_duplicate": True,
    })
    STATUS.append(res.status_code)
    return res.get_json()


def login(u):
    client.get("/logout")
    return client.post("/login", json={"private_id": u["private_code"], "pin": "12345"})


def pair(a, b):
    lo, hi = sorted((a["user_id"], b["user_id"]))
    rows = raw("SELECT * FROM duplicate_flags WHERE user_low = ? AND user_high = ?", (lo, hi))
    return rows[0] if rows else None


mentor = register("Meera Mentor", "1970-01-01", B)
head = register("Harish Head", "1971-02-02", A)
other_head = register("Om Head", "1972-03-03", B)
member = register("Plain Member", "1973-04-04", A)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
today = dt.date.today()
raw_exec("INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, nomination_end, "
         "voting_start, voting_end, status) VALUES (99, 'CS.DL.3.4.1A', 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
         ((today - dt.timedelta(days=60)).isoformat(), (today - dt.timedelta(days=50)).isoformat(),
          (today - dt.timedelta(days=45)).isoformat(), (today - dt.timedelta(days=35)).isoformat()))
for vid, uid, cid in (("CS.DL.3.4.1A", head["user_id"], 99), ("CS.DL.3.4.1B", other_head["user_id"], 99)):
    raw_exec("INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
             "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, NULL, ?, ?, ?)",
             (vid, uid, cid, (today - dt.timedelta(days=5)).isoformat(), (today + dt.timedelta(days=20)).isoformat()))

print("Flagging")
ram1 = register("Ram Kumar", "2000-05-10", A, phone="9876500001")
ram2 = register("Shri Ram Kumar.", "2000-05-10", A, phone="+91 98765 00001")
f12 = pair(ram1, ram2)
check("same name (title and dot ignored) + DOB + village + phone -> flagged", f12 is not None)
check("two extra signals = strong", f12 is not None and f12["strength"] == "strong")
check("signals stored as names, not values", f12 is not None and "98765" not in f12["signals_json"]
      and set(json.loads(f12["signals_json"])) >= {"name", "date_of_birth", "village", "phone_or_email"})
shyam = register("Shyam Kumar", "2000-05-10", A, phone="9876500001")
check("twin with a different first name, same DOB, village and phone -> not flagged",
      pair(ram1, shyam) is None and pair(ram2, shyam) is None)
ram_other_dob = register("Ram Kumar", "1995-01-01", A)
check("same name in the same village, different birth date -> not flagged", pair(ram1, ram_other_dob) is None)
ram_far = register("Ram Kumar", "2000-05-10", B, tob="18:30")
check("same name + DOB but nothing else in common -> not flagged", pair(ram1, ram_far) is None)
radha = register("Radha Devi", "1990-07-07", B, phone="9000000009", gender="female")
meena = register("Meena Devi", "1990-07-07", B, phone="9000000009", gender="female")
check("a family sharing one phone (different first names) -> not flagged", pair(radha, meena) is None)
ravi = register("Ravi Sharma", "1988-03-04", B)
rabi = register("Rabi Sharmaa", "1988-04-03", B)
check("small spelling slip + day/month swapped + same village -> flagged", pair(ravi, rabi) is not None)
check("registration was never refused", all(s == 201 for s in STATUS))

print("Who sees it")
login(member)
check("a plain member cannot open the queue", client.get("/api/office/queue/duplicates").status_code == 403)
check("a plain member cannot open a flag", client.get(f"/api/office/duplicate/{f12['id']}").status_code in (403, 404))
login(other_head)
ids = [i["id"] for i in (client.get("/api/office/queue/duplicates").get_json() or {}).get("items", [])]
check("another village's council head does not see village A's pair", f12["id"] not in ids)
check("... and cannot open it", client.get(f"/api/office/duplicate/{f12['id']}").status_code == 404)
login(head)
items = client.get("/api/office/queue/duplicates").get_json()["items"]
check("village A's council head sees the pair", any(i["id"] == f12["id"] and i["source"] == "duplicate" for i in items))
detail = client.get(f"/api/office/duplicate/{f12['id']}").get_json()["flag"]
blob = json.dumps(detail)
check("detail shows both people and the signals", len(detail["people"]) == 2 and "village" in detail["signals"])
check("detail never carries the phone number or the full birth date", "98765" not in blob and "2000-05-10" not in blob)

print("Deciding")
res = client.post(f"/api/office/duplicate/{f12['id']}/decide", json={"decision": "same"})
check("Same person without a note is refused", res.status_code == 400)
res = client.post(f"/api/office/duplicate/{f12['id']}/decide", json={"decision": "same", "note": "Same father, same house"})
check("council head marks Same person", res.status_code == 200 and res.get_json()["status"] == "same_person")
res = client.post(f"/api/office/duplicate/{f12['id']}/decide", json={"decision": "keep", "keep_user_id": ram1["user_id"], "note": "x"})
check("a council head cannot retire an account", res.status_code == 403)
check("nothing was retired by the council's decision", raw("SELECT is_removed FROM users WHERE id = ?", (ram2["user_id"],))[0][0] == 0)
login(mentor)
res = client.post(f"/api/office/duplicate/{f12['id']}/decide", json={"decision": "keep", "keep_user_id": ram1["user_id"]})
check("Mentor must write what the member said", res.status_code == 400)
res = client.post(f"/api/office/duplicate/{f12['id']}/decide",
                  json={"decision": "keep", "keep_user_id": ram1["user_id"], "note": "Ram says he made a second account by mistake"})
check("Mentor keeps one account", res.status_code == 200 and res.get_json()["status"] == "resolved")
check("the other is retired, the kept one is not",
      raw("SELECT is_removed FROM users WHERE id = ?", (ram2["user_id"],))[0][0] == 1
      and raw("SELECT is_removed FROM users WHERE id = ?", (ram1["user_id"],))[0][0] == 0)
check("the retired account can no longer sign in", login(ram2).status_code != 200)
fr = pair(ravi, rabi)
login(other_head)
res = client.post(f"/api/office/duplicate/{fr['id']}/decide", json={"decision": "different"})
check("council head clears Different people", res.status_code == 200 and res.get_json()["status"] == "cleared")
conn = dbmod.get_db()
duplicate_core.scan_user(conn, rabi["user_id"])
conn.close()
check("a rescan with no new signal does not reopen a cleared pair", pair(ravi, rabi)["status"] == "cleared")
audit = raw("SELECT action FROM staff_actions WHERE target_type = 'duplicate_flag' ORDER BY id")
check("every decision is audit-logged", [a[0] for a in audit] == ["same", "keep", "different"])

print("Switch-on report")
conn = dbmod.get_db()
before = conn.execute("SELECT COUNT(*) FROM duplicate_flags").fetchone()[0]
conn.execute("DELETE FROM duplicate_flags WHERE id = ?", (fr["id"],))
conn.commit()
report = duplicate_core.scan_all(conn, apply=False)
after = conn.execute("SELECT COUNT(*) FROM duplicate_flags").fetchone()[0]
conn.close()
check("report finds the pair again", report["flags_opened"] >= 1 and report["accounts_checked"] > 10)
check("report saves nothing", after == before - 1)

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("\nAll checks passed.")
