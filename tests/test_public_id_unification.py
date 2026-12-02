"""Public ID unification (2026-12-02, Family Tree overhaul Step 1).

users.public_id_12 -- the permanent number printed on the Q-Card -- is the ONE Public ID: the
dashboard header (/api/people/me), every "enter a Public ID" lookup (find_person, family linking,
Qmail resolve, referrals) and the referral autocomplete all use it. account_ids.search_code is
still accepted as a lookup fallback until social_core.LEGACY_SEARCH_CODE_FALLBACK_UNTIL, then
never again.

Run: python3 tests/test_public_id_unification.py
"""
from __future__ import annotations

import datetime as dt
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
import family_core  # noqa: E402
import social_core  # noqa: E402

# Same india_villages seed every registering test needs (see tests/test_group_members.py).
_seed_conn = dbmod.get_db()
_seed_conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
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
VILLAGE_A_BIRTH = {k: VILLAGE_A[k] for k in ("continent", "country", "zone", "state")}
_n = [0]


def register(name_prefix, referred_by_public_id=""):
    _n[0] += 1
    payload = {
        "name": f"{name_prefix} {_n[0]}", "gender": "male", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": VILLAGE_A_BIRTH, "present_location": VILLAGE_A, "assisted": False,
        "referred_by_public_id": referred_by_public_id,
    }
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def ids_for(user_id):
    conn = dbmod.get_db()
    pid = conn.execute("SELECT public_id_12 FROM users WHERE id = ?", (user_id,)).fetchone()["public_id_12"]
    code = conn.execute("SELECT search_code FROM account_ids WHERE user_id = ? AND is_current = 1", (user_id,)).fetchone()["search_code"]
    conn.close()
    return pid, code


def spaced(code):
    return f"{code[:4]} {code[4:8]} {code[8:]}"


print("=" * 70)
print("1. /api/people/me shows the Q-Card number")
print("=" * 70)
alice = register("Alice Public")  # session is Alice's right after registering
alice_pid, alice_code = ids_for(alice["user_id"])
check("Alice has a 12-digit public_id_12", alice_pid and len(alice_pid) == 12)
check("public_id_12 and the rotating search code are different numbers", alice_pid != alice_code)
me = client.get("/api/people/me").get_json()
check("/api/people/me public_id == users.public_id_12 (the Q-Card number)", me["public_id"] == alice_pid)
check("/api/people/me search_code is now an alias of the same number", me["search_code"] == alice_pid)

print()
print("=" * 70)
print("2. Lookups resolve public_id_12, plain or spaced")
print("=" * 70)
bob = register("Bob Searcher")  # session is Bob's now
res = client.get("/api/people/search", query_string={"q": alice_pid})
check("find_person() by public_id_12 finds Alice", res.status_code == 200 and res.get_json()["user_id"] == alice["user_id"])
check("find_person() result carries public_id", res.status_code == 200 and res.get_json().get("public_id") == alice_pid)
res = client.get("/api/people/search", query_string={"q": spaced(alice_pid)})
check("find_person() by spaced public_id_12 finds Alice", res.status_code == 200 and res.get_json()["user_id"] == alice["user_id"])

conn = dbmod.get_db()
check("family_core._resolve_target_user_id() resolves public_id_12", family_core._resolve_target_user_id(conn, spaced(alice_pid)) == alice["user_id"])
try:
    family_core._resolve_target_user_id(conn, "000000000000")
    check("an unknown 12-digit ID is refused", False)
except ValueError:
    check("an unknown 12-digit ID is refused", True)
conn.close()

res = client.get("/api/qmail/resolve-public-id", query_string={"code": spaced(alice_pid)})
check("Qmail resolve accepts public_id_12 (not a 404)", res.status_code == 200)
res = client.get("/api/qmail/resolve-public-id", query_string={"code": "000000000000"})
check("Qmail resolve 404s an unknown ID", res.status_code == 404)

print()
print("=" * 70)
print("3. The old search code: accepted until the fallback date, never after")
print("=" * 70)
res = client.get("/api/people/search", query_string={"q": alice_code})
check("find_person() still accepts Alice's current search code today", res.status_code == 200 and res.get_json()["user_id"] == alice["user_id"])
conn = dbmod.get_db()
cutoff = social_core.LEGACY_SEARCH_CODE_FALLBACK_UNTIL
check("fallback date is 60 days after 2026-12-02", cutoff == dt.date(2026, 12, 2) + dt.timedelta(days=60))
check("search code resolves on the last fallback day", social_core.resolve_public_id(conn, alice_code, today=cutoff) == alice["user_id"])
after = cutoff + dt.timedelta(days=1)
check("search code no longer resolves the day after", social_core.resolve_public_id(conn, alice_code, today=after) is None)
check("public_id_12 still resolves the day after", social_core.resolve_public_id(conn, alice_pid, today=after) == alice["user_id"])
check("letters are never a Public ID", social_core.resolve_public_id(conn, "4060-2408-596X") is None)
check("11 digits are never a Public ID", social_core.resolve_public_id(conn, alice_pid[:11]) is None)
conn.close()

print()
print("=" * 70)
print("4. Referral autocomplete and registration use public_id_12")
print("=" * 70)
res = client.get("/api/public-ids/suggest", query_string={"q": alice_pid[:8]})
check("suggest returns Alice's public_id_12 for its 8-digit prefix", alice_pid in res.get_json().get("suggestions", []))
check("suggest never returns a search code", alice_code not in res.get_json().get("suggestions", []))
carol = register("Carol Referred", referred_by_public_id=spaced(alice_pid))
conn = dbmod.get_db()
row = conn.execute("SELECT referred_by_user_id FROM users WHERE id = ?", (carol["user_id"],)).fetchone()
conn.close()
check("registering with Alice's public_id_12 records Alice as referrer", row["referred_by_user_id"] == alice["user_id"])

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
