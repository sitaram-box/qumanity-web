"""Verifies the birth-location shape the /register form sends (2026-12-02 hotfix).

Since 2026-11-19, account_core.validate_birth_location() accepts a Sub-continent birth place only
down to Zone + State and rejects District/Tehsil/Village. The website form kept asking for a birth
Village and sent all five levels, and for someone born in India but living abroad it sent no State
at all -- both were rejected, so India-born members could not register on the website.
static/js/register.js now sends Continent + Country + Zone + State for a Sub-continent birth.

Posts real sign-ups through POST /api/auth/register, in exactly the shapes the fixed form sends:
  1. born in India, living in an Indian village       -> accepted (Public Account)
  2. born in India, living in Japan                   -> accepted (Global Account)
  3. born in Japan, living in an Indian village       -> accepted
And the two shapes the old form sent, which must stay rejected:
  4. birth with District/Tehsil/Village               -> 400
  5. India birth with no State                        -> 400

Standalone script, no test framework: throwaway DB through the real Flask app, PASS/FAIL printing,
exit 1 on failure -- same conventions as tests/test_family_recovery.py.

Run with: python3 tests/test_register_birth_location.py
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

_seed = appmod.get_db()
_seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
ASIA = {"id": "O_AS", "code": "AS", "name": "Asia"}
INDIA = {"id": "O_AS_IND", "code": "IND", "name": "India"}
JAPAN_LOC = {"continent": ASIA, "country": {"id": "O_AS_JPN", "code": "JPN", "name": "Japan"}}
INDIA_VILLAGE = {
    "continent": ASIA, "country": INDIA,
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
# What the fixed form sends for a birth in India: stops at State.
INDIA_BIRTH = {k: INDIA_VILLAGE[k] for k in ("continent", "country", "zone", "state")}
_n = [0]


def register(birth, present):
    _n[0] += 1
    with client.session_transaction() as sess:
        sess.clear()
    return client.post("/api/auth/register", json={
        "name": f"Birth Test {_n[0]}", "middle_name": "", "gender": "female", "dob": f"198{_n[0]}-07-07",
        "tob": "06:30", "tob_unknown": False, "language": "Hindi", "religion_belief": "",
        "email": "", "phone": "", "pin": "12345", "assisted": False, "referred_by_public_id": "",
        "birth_location": birth, "present_location": present,
    })


def stored_birth(res):
    conn = appmod.get_db()
    row = conn.execute("SELECT birth_location_json FROM users WHERE private_id_9digit = ?",
                       (res.get_json()["private_code"],)).fetchone()
    conn.close()
    return json.loads(row["birth_location_json"]) if row else {}


print("1. Born in India, living in an Indian village")
res = register(INDIA_BIRTH, INDIA_VILLAGE)
check(f"accepted (got {res.status_code})", res.status_code == 201)
if res.status_code == 201:
    b = stored_birth(res)
    check("stored birth place stops at State", b.get("state", {}).get("id") == "CS.DL" and "village" not in b)
    check("9-digit Private ID issued", len(res.get_json().get("private_code", "")) == 9)

print("2. Born in India, living in Japan (Global Account)")
res = register(INDIA_BIRTH, JAPAN_LOC)
check(f"accepted (got {res.status_code})", res.status_code == 201)

print("3. Born in Japan, living in an Indian village")
res = register(JAPAN_LOC, INDIA_VILLAGE)
check(f"accepted (got {res.status_code})", res.status_code == 201)

print("4. Old form shape: birth with District/Tehsil/Village")
res = register(INDIA_VILLAGE, INDIA_VILLAGE)
check(f"rejected with 400 (got {res.status_code})", res.status_code == 400)
check("explains that birth no longer collects them", "no longer collects" in (res.get_json() or {}).get("error", ""))

print("5. Old form shape: India birth with no State (living abroad)")
res = register({"continent": ASIA, "country": INDIA}, JAPAN_LOC)
check(f"rejected with 400 (got {res.status_code})", res.status_code == 400)

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s)")
    sys.exit(1)
print("ALL PASSED")
