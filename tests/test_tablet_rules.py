"""Shared-tablet rules (owner approved 26 Dec 2026) for the phone app on an Android tablet:
- pressing Create again after a dropped signal gives back the same account, not a second one or a
  "duplicate" error (registration_retry_core, one-time request_key from register.js);
- a signed-in page on the tablet app loads static/js/tablet_idle.js (10-minute idle sign-out).

Standalone script like the other tests here. Run with: python3 tests/test_tablet_rules.py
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
import db as dbmod  # noqa: E402
import registration_retry_core as retry  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


PHONE = "Mozilla/5.0 (Linux; Android 14; wv) Chrome/131.0 Mobile Safari/537.36 QumanityApp/2.0.0"
TABLET = "Mozilla/5.0 (Linux; Android 14; wv) Chrome/131.0 Safari/537.36 QumanityApp/2.0.0 QumanityTablet"
BROWSER = "Mozilla/5.0 (Linux; Android 14) Chrome/131.0 Mobile Safari/537.36"

seed = dbmod.get_db()
seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
seed.commit()
seed.close()
VILLAGE = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}


def form(name, key=None, **extra):
    body = {
        "name": name, "gender": "female", "dob": "1992-03-04", "tob": "07:30", "language": "English",
        "email": "", "phone": "", "pin": "12345", "assisted": False,
        "birth_location": {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")},
        "present_location": VILLAGE,
    }
    if key is not None:
        body["request_key"] = key
    body.update(extra)
    return body


def count_users():
    conn = dbmod.get_db()
    try:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()


print("1. The one-time key")
check("a UUID is accepted", retry.clean_key("0f8fad5b-d9cb-469f-a165-70867728950e"))
check("too short, odd characters or not text are refused",
      not retry.clean_key("abc") and not retry.clean_key("x" * 20 + "<") and not retry.clean_key(42)
      and not retry.clean_key("a" * 65))

print("2. Create pressed twice on your own (signal dropped after the first one)")
KEY = "0f8fad5b-d9cb-469f-a165-70867728950e"
c = appmod.app.test_client()
r1 = c.post("/api/auth/register", json=form("Retry Tester", KEY))
check("first press makes the account", r1.status_code == 201)
before = count_users()
c2 = appmod.app.test_client()  # the first answer never arrived, so no cookie either
r2 = c2.post("/api/auth/register", json=form("Retry Tester", KEY))
j1, j2 = r1.get_json() or {}, r2.get_json() or {}
check("second press answers 201", r2.status_code == 201)
check("same account comes back", j2.get("user_id") == j1.get("user_id") and j2.get("private_code") == j1.get("private_code"))
check("marked as a repeat", j2.get("replayed") is True)
check("no second account was made", count_users() == before)
check("the repeat signs the member in", c2.get("/api/me").status_code == 200)
r3 = appmod.app.test_client().post("/api/auth/register", json=form("Someone New", "11111111-2222-3333-4444-555555555555"))
check("a new key makes a new account", r3.status_code == 201 and (r3.get_json() or {}).get("user_id") != j1.get("user_id"))
r4 = appmod.app.test_client().post("/api/auth/register", json=form("No Key Person"))
check("no key still works as before", r4.status_code == 201 and not (r4.get_json() or {}).get("replayed"))

print("3. A helper registering someone else")
helper = appmod.app.test_client()
hr = helper.post("/login", json={"private_id": j1["private_code"], "pin": "12345"})
check("helper signs in", hr.status_code == 200)
AKEY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
a1 = helper.post("/api/auth/register", json=form("Assisted Person", AKEY, assisted=True))
a1j = a1.get_json() or {}
check("helper's first press makes the account", a1.status_code == 201)
before = count_users()
a2 = helper.post("/api/auth/register", json=form("Assisted Person", AKEY, assisted=True))
a2j = a2.get_json() or {}
check("helper's repeat gives the same account", a2.status_code == 201 and a2j.get("user_id") == a1j.get("user_id"))
check("helper's repeat stays assisted", a2j.get("assisted") is True and a2j.get("replayed") is True)
check("no second account", count_users() == before)
me = (helper.get("/api/me").get_json() or {})
me_id = me.get("user_id") or (me.get("user") or {}).get("id") or me.get("id")
check("helper is still signed in as the helper", me_id in (None, j1.get("user_id")) and helper.get("/api/me").status_code == 200)
stranger = appmod.app.test_client()
s = stranger.post("/api/auth/register", json=form("Assisted Person", AKEY))
check("someone else with the same key gets no copy of that account",
      not ((s.get_json() or {}).get("replayed")) or (s.get_json() or {}).get("user_id") != a1j.get("user_id"))

print("4. The key expires after 30 minutes")
conn = dbmod.get_db()
conn.execute("UPDATE registration_requests SET created_at = datetime('now', '-31 minutes')")
conn.commit()
conn.close()
r5 = appmod.app.test_client().post("/api/auth/register", json=form("Retry Tester", KEY))
check("an old key is not replayed", not (r5.get_json() or {}).get("replayed"))

print("5. The 10-minute sign-out script")


def page(ua, client):
    return client.get("/dashboard", headers={"User-Agent": ua}, follow_redirects=True).get_data(as_text=True)


tab = appmod.app.test_client()
tab.post("/login", json={"private_id": j1["private_code"], "pin": "12345"}, headers={"User-Agent": TABLET})
html = page(TABLET, tab)
check("tablet app, signed in: script added once", html.count("js/tablet_idle.js") == 1)
check("script sits just before </body>", "tablet_idle.js\" defer></script></body>" in html)
ph = appmod.app.test_client()
ph.post("/login", json={"private_id": j1["private_code"], "pin": "12345"}, headers={"User-Agent": PHONE})
check("phone app: no script", "tablet_idle.js" not in page(PHONE, ph))
br = appmod.app.test_client()
br.post("/login", json={"private_id": j1["private_code"], "pin": "12345"}, headers={"User-Agent": BROWSER})
check("browser: no script", "tablet_idle.js" not in page(BROWSER, br))
anon = appmod.app.test_client()
check("signed out on the tablet: no script", "tablet_idle.js" not in anon.get("/", headers={"User-Agent": TABLET}).get_data(as_text=True))
api = tab.get("/api/me", headers={"User-Agent": TABLET}).get_data(as_text=True)
check("JSON answers are untouched", "tablet_idle.js" not in api)
check("the script file is served", tab.get("/static/js/tablet_idle.js").status_code == 200)

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("\nAll shared-tablet checks passed.")
