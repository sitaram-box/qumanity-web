"""Verifies "Can't find it?" on the /register Your places step (2026-12-02 redesign, commit 2).

A new member is not signed in yet, so the form can't call POST /api/locations/provisional (it is
@login_required and records the signed-in member as the place's creator). The sign-up instead
sends the typed names as present_location.new_places, and api_auth_register creates the
provisional Tehsil/Village once the account exists:
  1. POST /api/locations/provisional while signed out is refused (why the form can't use it)
  2. new village under a listed tehsil       -> 201, stored as a PROV- id, member joined to it
  3. same new village name again             -> 201, reuses the first one (no duplicate)
  4. new tehsil + new village                -> 201, village hangs from the new tehsil
  5. new tehsil name AND a listed tehsil id  -> 400
  6. new village with no tehsil at all       -> 400
  7. new_places on a Global Account          -> 400
  8. name too short                          -> 400 and no account created

Standalone script, no test framework: throwaway DB through the real Flask app, PASS/FAIL printing,
exit 1 on failure -- same conventions as tests/test_family_recovery.py.

Run with: python3 tests/test_register_new_places.py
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
os.environ.pop("QM_ALLOW_PROVISIONAL_LOCATIONS", None)

import app as appmod  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
ASIA = {"id": "O_AS", "code": "AS", "name": "Asia"}
INDIA = {"id": "O_AS_IND", "code": "IND", "name": "India"}
BASE = {  # Delhi / North West Delhi, as the form sends it
    "continent": ASIA, "country": INDIA,
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"},
}
BAWANA = {"id": "CS.DL.3.4", "name": "Bawana"}
BIRTH = {k: BASE[k] for k in ("continent", "country", "zone", "state")}
_n = [0]


def register(present):
    _n[0] += 1
    with client.session_transaction() as sess:
        sess.clear()
    return client.post("/api/auth/register", json={
        "name": f"New Place {_n[0]}", "middle_name": "", "gender": "male", "dob": f"197{_n[0] % 10}-03-0{1 + _n[0] % 9}",
        "tob": "06:30", "tob_unknown": False, "language": "Hindi", "religion_belief": "",
        "email": "", "phone": "", "pin": "12345", "assisted": False, "referred_by_public_id": "",
        "birth_location": BIRTH, "present_location": present,
    })


def stored(res):
    conn = appmod.get_db()
    row = conn.execute("SELECT id, account_id, present_location_json FROM users WHERE private_id_9digit = ?",
                       (res.get_json()["private_code"],)).fetchone()
    conn.close()
    return row


def prov(pid):
    conn = appmod.get_db()
    row = conn.execute("SELECT * FROM provisional_locations WHERE id = ?", (int(pid.split("-")[1]),)).fetchone()
    conn.close()
    return row


def members(pid):
    conn = appmod.get_db()
    n = conn.execute("SELECT COUNT(*) FROM provisional_location_members WHERE provisional_location_id = ? AND left_at IS NULL",
                     (int(pid.split("-")[1]),)).fetchone()[0]
    conn.close()
    return n


def user_count():
    conn = appmod.get_db()
    n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    conn.close()
    return n


print("1. The old route can't be used before the account exists")
with client.session_transaction() as sess:
    sess.clear()
res = client.post("/api/locations/provisional", json={"location_type": "village", "name": "X", "state_id": "CS.DL",
                                                       "district_id": "CS.DL.3", "verified_tehsil_id": "CS.DL.3.4"})
check(f"signed-out POST /api/locations/provisional is refused (got {res.status_code})", res.status_code in (302, 401, 403))

print("2. New village under a listed tehsil")
res = register(dict(BASE, tehsil=BAWANA, new_places={"village": "  Naya   Gaon "}))
check(f"accepted (got {res.status_code}: {res.get_json().get('error', '')})", res.status_code == 201)
first_village = None
if res.status_code == 201:
    row = stored(res)
    loc = json.loads(row["present_location_json"])
    first_village = loc.get("village", {}).get("id", "")
    check("stored village is a PROV- id", first_village.startswith("PROV-"))
    check("stored name is tidied to 'Naya Gaon'", loc["village"]["name"] == "Naya Gaon")
    check("new_places itself is not stored", "new_places" not in loc)
    p = prov(first_village)
    check("provisional village hangs from Bawana", p["parent_verified_tehsil_id"] == "CS.DL.3.4" and p["created_by_user_id"] == row["id"])
    check("the new member is counted as living there", members(first_village) == 1)

print("3. The same new village again reuses it")
res = register(dict(BASE, tehsil=BAWANA, new_places={"village": "naya gaon"}))
check(f"accepted (got {res.status_code})", res.status_code == 201)
if res.status_code == 201 and first_village:
    loc = json.loads(stored(res)["present_location_json"])
    check("same PROV- id as the first", loc["village"]["id"] == first_village)
    check("two members now", members(first_village) == 2)

print("4. New tehsil and new village")
res = register(dict(BASE, new_places={"tehsil": "Nayi Tehsil", "village": "Pehla Gaon"}))
check(f"accepted (got {res.status_code}: {res.get_json().get('error', '')})", res.status_code == 201)
if res.status_code == 201:
    loc = json.loads(stored(res)["present_location_json"])
    t_id, v_id = loc["tehsil"]["id"], loc["village"]["id"]
    check("both are PROV- ids", t_id.startswith("PROV-") and v_id.startswith("PROV-"))
    check("village hangs from the new tehsil", prov(v_id)["parent_provisional_tehsil_id"] == int(t_id.split("-")[1]))

print("5. A new tehsil name and a listed tehsil together")
res = register(dict(BASE, tehsil=BAWANA, new_places={"tehsil": "Other"}))
check(f"rejected with 400 (got {res.status_code})", res.status_code == 400)

print("6. A new village with no tehsil")
res = register(dict(BASE, new_places={"village": "Lonely Gaon"}))
check(f"rejected with 400 (got {res.status_code})", res.status_code == 400)

print("7. new_places on a Global Account")
res = register({"continent": ASIA, "country": {"id": "O_AS_JPN", "code": "JPN", "name": "Japan"}, "new_places": {"village": "Kyoto"}})
check(f"rejected with 400 (got {res.status_code})", res.status_code == 400)

print("8. Too-short name")
before = user_count()
res = register(dict(BASE, tehsil=BAWANA, new_places={"village": "A"}))
check(f"rejected with 400 (got {res.status_code})", res.status_code == 400)
check("no account was created", user_count() == before)

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s)")
    sys.exit(1)
print("ALL PASSED")
