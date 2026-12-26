"""Phone app 2.0.0 shell (app_shell_core.py, owner 26 Dec 2026: the app works exactly like the
website). The app shows the website's own pages and adds "QumanityApp/<version>" (plus
" QumanityTablet" on tablets) to the WebView's user agent. A phone stays signed in between app
launches (a permanent session cookie, 30 days); a browser and a shared tablet keep the usual
browser-session cookie.

Standalone script like the other tests here. Run with: python3 tests/test_app_shell.py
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
import app_shell_core as shell  # noqa: E402
import db as dbmod  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


PHONE = "Mozilla/5.0 (Linux; Android 14; wv) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36 QumanityApp/2.0.0"
TABLET = "Mozilla/5.0 (Linux; Android 14; wv) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 QumanityApp/2.0.0 QumanityTablet"
BROWSER = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"

print("1. Telling the app apart")
check("phone shell is the app", shell.is_app(PHONE) and not shell.is_app_tablet(PHONE))
check("tablet shell is the app on a tablet", shell.is_app(TABLET) and shell.is_app_tablet(TABLET))
check("a browser is not the app", not shell.is_app(BROWSER) and not shell.is_app(""))
check("a version is required", not shell.is_app("QumanityApp/") and not shell.is_app("QumanityAppX/2.0"))
check("only a phone stays signed in", shell.keep_signed_in(PHONE) and not shell.keep_signed_in(TABLET)
      and not shell.keep_signed_in(BROWSER) and not shell.keep_signed_in(None))
check("permanent sessions last 30 days", appmod.app.permanent_session_lifetime.days == 30)

# One member to sign in with.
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
reg_client = appmod.app.test_client()
res = reg_client.post("/api/auth/register", json={
    "name": "Shell Tester", "gender": "male", "dob": "1990-06-15", "tob": "06:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "assisted": False,
    "birth_location": {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")},
    "present_location": VILLAGE,
})
if res.status_code != 201:
    sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
CODE = res.get_json()["private_code"]


def session_cookie(resp):
    for h in resp.headers.getlist("Set-Cookie"):
        if h.startswith(appmod.app.config["SESSION_COOKIE_NAME"] + "="):
            return h
    return None


def sign_in(ua):
    c = appmod.app.test_client()
    r = c.post("/login", json={"private_id": CODE, "pin": "12345"}, headers={"User-Agent": ua})
    return c, r


print("2. Signing in")
c, r = sign_in(PHONE)
cookie = session_cookie(r) or ""
check("phone app: sign-in works", r.status_code == 200)
check("phone app: the session cookie has an expiry (stays signed in)", "Expires=" in cookie)
c, r = sign_in(TABLET)
cookie = session_cookie(r) or ""
check("tablet app: sign-in works", r.status_code == 200)
check("tablet app: browser-session cookie (signs out when the app closes)", cookie and "Expires=" not in cookie)
c, r = sign_in(BROWSER)
cookie = session_cookie(r) or ""
check("browser: browser-session cookie as before", cookie and "Expires=" not in cookie)

print("3. Signed-out visitors")
anon = appmod.app.test_client()
r = anon.get("/healthz", headers={"User-Agent": PHONE})
check("the app gets no session cookie before signing in", "Expires=" not in (session_cookie(r) or ""))

print("4. A phone sign-in that later arrives as a browser goes back to a browser cookie")
c, r = sign_in(PHONE)
r2 = c.get("/healthz", headers={"User-Agent": BROWSER})
cookie = session_cookie(r2) or ""
check("cookie re-issued without an expiry", cookie and "Expires=" not in cookie)

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("\nAll app shell checks passed.")
