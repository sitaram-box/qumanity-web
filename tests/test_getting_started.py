"""Verifies the Getting started checklist and the held 9-Qoin welcome bonus (2026-12-02
registration redesign, commit 5).

  1. A new sign-up: 5 tasks, none done yet; bonus 9 Qoins "held"
  2. Confirming the welcome ticks "Save your Private ID"
  3. Guides tick "public" and "global"; any other task name is refused
  4. Adding a family member ticks "family"
  5. "Skip for now" hides it for this sign-in; {skip: false} brings it back
  6. Adding an email completes it: 9 Qoins credited once, never twice
  7. A member from before the welcome existed sees the checklist but no bonus, and gets none
  8. An assisted sign-up gets the welcome (and so the bonus) at their own first sign-in
  9. Signed out is refused

Standalone script, no test framework: throwaway DB through the real Flask app, PASS/FAIL printing,
exit 1 on failure -- same conventions as tests/test_family_recovery.py.

Run with: python3 tests/test_getting_started.py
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
import family_core  # noqa: E402
import wallet_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
JAPAN = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_JPN", "code": "JPN", "name": "Japan"}}
_n = [0]


def register(name, assisted=False):
    _n[0] += 1
    return client.post("/api/auth/register", json={
        "name": name, "gender": "female", "dob": f"199{_n[0]}-04-05", "tob": "07:00", "language": "English",
        "email": "", "phone": "", "pin": "12345", "assisted": assisted, "birth_location": JAPAN, "present_location": JAPAN,
    })


def uid_of(name):
    conn = appmod.get_db()
    uid = conn.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    conn.close()
    return uid


def balance(uid):
    conn = appmod.get_db()
    b = wallet_core.wallet_balance(conn, "user", str(uid))
    conn.close()
    return b


def done(d):
    return {t["key"]: t["done"] for t in d["tasks"]}


def sql(q, args=()):
    conn = appmod.get_db()
    conn.execute(q, args)
    conn.commit()
    conn.close()


print("1. New sign-up")
res = register("Checklist Tester")
check(f"registered (got {res.status_code})", res.status_code == 201)
uid = uid_of("Checklist Tester")
d = client.get("/api/onboarding/checklist").get_json()
check("five tasks in order", [t["key"] for t in d["tasks"]] == ["key", "family", "public", "global", "contact"])
check(f"none done (got {d['done_count']})", d["done_count"] == 0)
check("bonus 9 Qoins held", d["bonus"] == {"amount": 9, "status": "held"})
check("Global Account flagged", d["global_account"] is True)
start_balance = balance(uid)

print("2. Welcome confirmed")
client.post("/api/onboarding/welcome", json={})
check("key done", done(client.get("/api/onboarding/checklist").get_json())["key"])

print("3. Guides")
client.post("/api/onboarding/checklist", json={"seen": "public"})
d = client.post("/api/onboarding/checklist", json={"seen": "global"}).get_json()
check("public and global done", done(d)["public"] and done(d)["global"])
res = client.post("/api/onboarding/checklist", json={"seen": "contact"})
check(f"other task names refused (got {res.status_code})", res.status_code == 400)

print("4. Family member added")
conn = appmod.get_db()
family_core.ensure_tables(conn)
conn.close()
now = dt.datetime.now(dt.timezone.utc).isoformat()
sql("INSERT INTO family_nodes (created_by_user_id, display_name, created_at) VALUES (?, 'Mother', ?)", (uid, now))
d = client.get("/api/onboarding/checklist").get_json()
check("family done", done(d)["family"])
check(f"4 of 5, still held, not credited (got {d['done_count']}, {d['bonus']['status']})",
      d["done_count"] == 4 and d["bonus"]["status"] == "held" and balance(uid) == start_balance)

print("5. Skip for now")
check("skipped", client.post("/api/onboarding/checklist", json={"skip": True}).get_json()["skipped"] is True)
check("still skipped on reload", client.get("/api/onboarding/checklist").get_json()["skipped"] is True)
check("brought back", client.post("/api/onboarding/checklist", json={"skip": False}).get_json()["skipped"] is False)

print("6. Email added: complete")
sql("UPDATE users SET email = 'tester@example.org' WHERE id = ?", (uid,))
d = client.get("/api/onboarding/checklist").get_json()
check("complete", d["complete"] and d["done_count"] == 5)
check("credited now", d["credited_now"] is True and d["bonus"]["status"] == "credited")
check(f"wallet +9 (got {balance(uid) - start_balance})", balance(uid) - start_balance == 9)
d = client.get("/api/onboarding/checklist").get_json()
check("not credited again", d["credited_now"] is False and balance(uid) - start_balance == 9)
sql("UPDATE users SET email = '' WHERE id = ?", (uid,))
d = client.get("/api/onboarding/checklist").get_json()
check("removing the email later never credits twice", d["credited_now"] is False and balance(uid) - start_balance == 9)
check("and the checklist stays complete", d["complete"] is True)
sql("UPDATE users SET email = 'tester@example.org' WHERE id = ?", (uid,))
check("and re-completing doesn't either", client.get("/api/onboarding/checklist").get_json()["credited_now"] is False
      and balance(uid) - start_balance == 9)

print("7. A member from before the welcome")
client.get("/logout")
res = register("Old Member")
old = uid_of("Old Member")
sql("DELETE FROM user_onboarding WHERE user_id = ?", (old,))
d = client.get("/api/onboarding/checklist").get_json()
check("no bonus offered", d["bonus"] == {"amount": 0, "status": None})
check("key counts as done", done(d)["key"])
old_start = balance(old)
client.post("/api/onboarding/checklist", json={"seen": "public"})
client.post("/api/onboarding/checklist", json={"seen": "global"})
sql("INSERT INTO family_nodes (created_by_user_id, display_name, created_at) VALUES (?, 'Father', ?)", (old, now))
sql("UPDATE users SET phone = '+81-90-0000-0000' WHERE id = ?", (old,))
d = client.get("/api/onboarding/checklist").get_json()
check("complete with no credit", d["complete"] and d["credited_now"] is False and balance(old) == old_start)

print("8. Assisted sign-up")
res = register("Assisted Member", assisted=True)
check(f"registered by a helper (got {res.status_code})", res.status_code == 201 and res.get_json().get("assisted"))
conn = appmod.get_db()
row = conn.execute("SELECT welcome_status FROM user_onboarding WHERE user_id = ?", (uid_of("Assisted Member"),)).fetchone()
conn.close()
check("their welcome is pending", row is not None and row["welcome_status"] == "pending")

print("9. Signed out")
client.get("/logout")
res = client.get("/api/onboarding/checklist")
check(f"refused (got {res.status_code})", res.status_code in (302, 401, 403))

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s)")
    sys.exit(1)
print("ALL PASSED")
