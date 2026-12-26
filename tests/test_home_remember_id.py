"""Verifies "Remember my ID on this device" on the homepage sign-in (shared tablets, owner 2026-12-26):
the tick box is there and off by default, and home_signin.js only keeps or pre-fills the Private ID
when it is ticked (qm_remember_id), clearing an ID left by the old always-remember code.
Static checks; the browser flow was checked by hand with Playwright (tick, untick, next visit).
Run with: python3 tests/test_home_remember_id.py
"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_fd, _DB = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB
os.environ["QM_DISABLE_SCHEDULER"] = "1"
FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as f:
        return f.read()


html = read("templates", "home.html")
js = read("static", "js", "home_signin.js")
box = re.search(r'<input type="checkbox" id="hm-remember"[^>]*>', html)
check("tick box on the sign-in form", box and html.index('id="hm-remember"') > html.index('id="hm-login-form"'))
check("off by default", box and "checked" not in box.group(0))
check("labelled with a translatable text", 'data-i18n="home.signin.remember_id">Remember my ID on this device<' in html)
check("English key in the catalogue", '"home.signin.remember_id"' in read("static", "locales", "en", "home.json"))
check("pre-fill only when qm_remember_id is 1", 'localStorage.getItem(REMEMBER_OK_KEY) === "1"' in js)
check("an untick-free saved ID is cleared on load", "else localStorage.removeItem(REMEMBER_KEY);" in js)
check("saved only when ticked", re.search(r"if \(rememberBox && rememberBox\.checked\) \{\s*localStorage\.setItem\(REMEMBER_KEY, privateId\);", js))
check("unticking forgets the ID", re.search(r"\} else \{\s*localStorage\.removeItem\(REMEMBER_KEY\);\s*localStorage\.removeItem\(REMEMBER_OK_KEY\);", js))
check("no other place saves the ID", js.count("localStorage.setItem(REMEMBER_KEY") == 1)

print("saved members for Referred by (owner, 2026-12-26)")
ref = read("static", "js", "qm_referrers.js")
check("homepage loads qm_referrers.js before home_signin.js",
      html.index("js/qm_referrers.js") < html.index("js/home_signin.js"))
check("the card is saved only when ticked, removed when not",
      re.search(r"REMEMBER_OK_KEY, \"1\"\);[\s\S]{0,240}QMReferrers\.save\(card\)", js)
      and "window.QMReferrers.remove(card.public_id)" in js)
check("the card store keeps name, Public ID and Account ID only",
      "public_id: pid" in ref and "account_id:" in ref and "private" not in ref.split("*/", 1)[1].lower() and "pin" not in ref.split("*/", 1)[1].lower())
check("a card needs a 12-digit Public ID; at most 12 cards", "pid.length !== 12" in ref and "var MAX = 12;" in ref)

import app as appmod  # noqa: E402

conn = appmod.get_db()
conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
conn.commit()
conn.close()
LOC = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
       "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
       "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
       "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}}
BIRTH = {k: LOC[k] for k in ("continent", "country", "zone", "state")}
reg = appmod.app.test_client().post("/api/auth/register", json={
    "name": "Card Helper", "gender": "female", "dob": "1990-06-15", "tob": "06:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "birth_location": BIRTH, "present_location": LOC, "assisted": False})
member = reg.get_json() or {}
check("test member registered", reg.status_code == 201)
c = appmod.app.test_client()
body = c.post("/login", json={"private_id": member.get("private_code"), "pin": "12345", "referrer_card": True}).get_json() or {}
card = body.get("referrer_card") or {}
conn = appmod.get_db()
row = conn.execute("SELECT name, public_id_12, account_id FROM users WHERE id = ?", (member.get("user_id"),)).fetchone()
conn.close()
check("login with referrer_card returns name, Public ID and Account ID",
      row and card == {"name": row["name"], "public_id": row["public_id_12"], "account_id": row["account_id"] or ""})
check("the card never carries the Private ID or PIN",
      member.get("private_code") not in str(body) and "pin" not in card and "private" not in str(card).lower())
plain = appmod.app.test_client().post("/login", json={"private_id": member.get("private_code"), "pin": "12345"}).get_json() or {}
check("no card unless asked", "referrer_card" not in plain)
bad = appmod.app.test_client().post("/login", json={"private_id": member.get("private_code"), "pin": "99999", "referrer_card": True})
check("wrong PIN: no card", bad.status_code != 200 and "referrer_card" not in (bad.get_json() or {}))
os.unlink(_DB)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
