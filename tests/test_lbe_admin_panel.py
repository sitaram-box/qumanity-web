"""Verifies the Admin Queue's five-source feed (including the Identity source) for the Founder and
a serving council head. The Location Board Explorer half of this file (POST /api/admin/lbe/resolve,
/api/admin/lbe/log-event, /api/admin/viewable-locations) was removed with those routes on
2026-12-04 (Search plan step 4); the Back Office Location Explorer that replaced them is covered by
tests/test_office_explorer.py.

Standalone script, no test framework (none installed in this project): throwaway DB built through
the real Flask app and its real migrations (same convention as tests/test_election_winner_tally.py
and tests/test_global_account.py), PASS/FAIL printing, exit 1 on failure.

Run with: python3 tests/test_lbe_admin_panel.py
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
os.environ["QM_ADMIN_PRIVATE_IDS"] = "719341677"  # the Founder's own real Private ID, per the owner's report

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import zodiac_core  # noqa: E402

FAILS = []


def _dob_for_current_sign() -> str:
    """A 1990 DOB landing inside whichever zodiac sign's window is active on the real day this
    test happens to run, so the council head below is always inside their own zodiac month (the
    sign-month rule still gates council actions)."""
    today = dt.date.today()
    md = (today.month, today.day)
    for z in zodiac_core.ZODIAC_RANGES:
        sm, sd = (int(p) for p in z["start"].split("-"))
        em, ed = (int(p) for p in z["end"].split("-"))
        in_range = (sm, sd) <= md <= (em, ed) if (sm, sd) <= (em, ed) else (md >= (sm, sd) or md <= (em, ed))
        if in_range:
            return dt.date(1990, sm, sd).isoformat()
    raise RuntimeError("Could not match today's date to any zodiac range")


COUNCIL_HEAD_DOB = _dob_for_current_sign()


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


ROHINI = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
OTHER_TEHSIL_VILLAGE = {**ROHINI, "tehsil": {"id": "CS.DL.3.5", "name": "Narela"}, "village": {"id": "CS.DL.3.5.1A", "name": "Narela Village"}}

conn = dbmod.get_db()
conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.5.1A', 'CS.DL.3.5', 'Narela Village')")
conn.commit()
conn.close()

client = appmod.app.test_client()


def register(name, private_id_override=None, location=None, pin="12345", dob="1990-10-01"):
    payload = {
        "name": name, "gender": "male", "dob": dob, "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": pin,
        "birth_location": {k: (location or ROHINI)[k] for k in ("continent", "country", "zone", "state")},
        "present_location": location or ROHINI, "assisted": False,
    }
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    uid = res.get_json()["user_id"]
    if private_id_override:
        conn2 = dbmod.get_db()
        conn2.execute("UPDATE users SET private_id_9digit = ? WHERE id = ?", (private_id_override, uid))
        conn2.commit()
        conn2.close()
    return uid


def login_as(uid):
    client.get("/logout")
    conn2 = dbmod.get_db()
    private_id = conn2.execute("SELECT private_id_9digit FROM users WHERE id = ?", (uid,)).fetchone()["private_id_9digit"]
    conn2.close()
    with client.session_transaction() as sess:
        sess["user_id"] = uid
    return private_id


print("=" * 70)
print("1. Seed one real pending item in each of the five Admin Queue sources")
print("=" * 70)

admin_uid = register("Founder Test", private_id_override="719341677")
reporter_uid = register("Reporter Resident")
other_uid = register("Other Resident")

conn = dbmod.get_db()
now = dt.datetime.now(dt.timezone.utc).isoformat()
conn.execute(
    "INSERT INTO reports (user_id, location_id, location_level, body, status, sla_deadline, created_at) "
    "VALUES (?, 'CS.DL.3.4.1A', 'village', 'The hand-pump is broken.', 'open', ?, ?)",
    (str(reporter_uid), now, now),
)
conn.execute(
    "INSERT INTO id_recovery_requests (name, dob, mailing_address, status, created_at) "
    "VALUES ('Jane Claimant', '1985-05-05', '123 Main St', 'pending', ?)", (now,),
)
conn.execute(
    "INSERT INTO admin_queries (user_id, category, subject, body, status, created_at) "
    "VALUES (?, 'query', 'How do Qoins work?', 'Can you explain?', 'open', ?)", (reporter_uid, now),
)
conn.execute(
    "INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
    "VALUES ('village', 'CS.DL.3.4.1A', ?, 'Streetlight out', 'Please fix.', 'open', ?)", (reporter_uid, now),
)
conn.commit()
conn.close()

# An identity-correction ticket -- profile_change_requests with request_type != 'edit'
appmod._ensure_profile_change_table(dbmod.get_db())
conn = dbmod.get_db()
conn.execute(
    "INSERT INTO profile_change_requests (user_id, fields_json, reason, status, created_at, request_type, location_level, location_id) "
    "VALUES (?, '{}', 'Birth time was wrong', 'pending', ?, 'birth_time_correction', 'village', 'CS.DL.3.4.1A')",
    (other_uid, now),
)
conn.commit()
conn.close()

print()
print("=" * 70)
print("2. Admin (global scope) sees all five sources in one feed")
print("=" * 70)

login_as(admin_uid)

feed = client.get("/api/admin/panel/feed").get_json()
sources_seen = {it["source"] for it in feed["items"]}
check("Feed is non-empty", len(feed["items"]) > 0)
check("Citizen Report appears", "report" in sources_seen)
check("ID Recovery appears", "id_recovery" in sources_seen)
check("Query appears", "query" in sources_seen)
check("Council Queue item appears", "council" in sources_seen)
check("Identity ticket appears", "identity" in sources_seen)
check("All five sources combined in one response", sources_seen == {"report", "id_recovery", "query", "council", "identity"})

print()
print("=" * 70)
print("3. A council head (location scope) never sees the three global-only sources")
print("=" * 70)

council_uid = register("Council Head", location=ROHINI, dob=COUNCIL_HEAD_DOB)
conn = dbmod.get_db()
today = dt.date.today()
cur = conn.execute(
    "INSERT INTO election_cycles (village_id, zodiac_sign, element, year, nomination_start, nomination_end, "
    "voting_start, voting_end, status) VALUES ('CS.DL.3.4.1A', 'Libra', 'Air', ?, ?, ?, ?, ?, 'closed')",
    (today.year, today.isoformat(), today.isoformat(), today.isoformat(), today.isoformat()),
)
cycle_id = cur.lastrowid
conn.execute(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, election_cycle_id, "
    "leadership_start, leadership_end) VALUES ('CS.DL.3.4.1A', 'Libra', ?, ?, ?, ?, ?)",
    (today.year, council_uid, cycle_id, (today - dt.timedelta(days=5)).isoformat(), (today + dt.timedelta(days=5)).isoformat()),
)
conn.commit()
conn.close()

login_as(council_uid)

council_feed = client.get("/api/admin/panel/feed").get_json()
council_sources = {it["source"] for it in council_feed["items"]}
check("Council head's feed has no 'report' source (global-only, by design)", "report" not in council_sources)
check("Council head's feed has no 'id_recovery' source (global-only, by design)", "id_recovery" not in council_sources)
check("Council head's feed has no 'query' source (global-only, by design)", "query" not in council_sources)
check("Council head's feed DOES include their own village's council queue", "council" in council_sources)

print()
print("=" * 70)
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
