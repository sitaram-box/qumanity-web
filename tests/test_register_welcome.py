"""Verifies the first-day welcome flag (2026-12-02 registration redesign, commit 3).

  1. A new sign-up starts with welcome "pending" (the Dashboard opens the welcome)
  2. POST /api/onboarding/welcome marks it "done"
  3. A member who joined before the welcome existed (no onboarding row) gets null, never the welcome
  4. The tour still records separately (POST /api/onboarding/tour)
  5. POST /api/onboarding/welcome needs a signed-in member

Standalone script, no test framework: throwaway DB through the real Flask app, PASS/FAIL printing,
exit 1 on failure -- same conventions as tests/test_family_recovery.py.

Run with: python3 tests/test_register_welcome.py
"""
from __future__ import annotations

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

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
JAPAN = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_JPN", "code": "JPN", "name": "Japan"}}

print("1. New sign-up")
res = client.post("/api/auth/register", json={
    "name": "Welcome Tester", "gender": "female", "dob": "1991-04-05", "tob": "07:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": JAPAN, "present_location": JAPAN,
})
check(f"registered (got {res.status_code})", res.status_code == 201)
status = client.get("/api/onboarding").get_json()
check(f"welcome is pending (got {status.get('welcome')})", status.get("welcome") == "pending")
check("tour not yet taken", status.get("tour") is None)

print("2. Welcome finished")
status = client.post("/api/onboarding/welcome", json={}).get_json()
check(f"welcome is done (got {status.get('welcome')})", status.get("welcome") == "done")

print("3. A member from before the welcome existed")
conn = appmod.get_db()
uid = conn.execute("SELECT id FROM users WHERE name = 'Welcome Tester'").fetchone()["id"]
conn.execute("DELETE FROM user_onboarding WHERE user_id = ?", (uid,))
conn.commit()
conn.close()
status = client.get("/api/onboarding").get_json()
check(f"welcome is null (got {status.get('welcome')})", status.get("welcome") is None)

print("4. Tour still records on its own")
status = client.post("/api/onboarding/tour", json={"status": "done"}).get_json()
check("tour done, welcome untouched", status.get("tour") == "done" and status.get("welcome") is None)

print("5. Signed out")
client.get("/logout")
res = client.post("/api/onboarding/welcome", json={})
check(f"refused (got {res.status_code})", res.status_code in (302, 401, 403))

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s)")
    sys.exit(1)
print("ALL PASSED")
