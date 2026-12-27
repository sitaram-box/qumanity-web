"""Owner 27 Dec 2026: the homepage shows only what is needed. The PIN boxes and Sign in appear once
9 digits are typed (no check of whether the ID exists: owner 27 Dec 06:00 IST, keep it as before);
"Remember my ID" appears once the full PIN is in; "Forgot" only after a wrong ID or PIN. In the app
(user agent QumanityApp) there are no About or Contact icons; the legal links sit behind
"Legal & help".
Run with: python3 tests/test_home_only_needed.py
"""
import os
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


import app as appmod  # noqa: E402

appmod.ensure_database_ready()
client = appmod.app.test_client()
print("No ID-existence check")
r = client.post("/api/auth/id-check", json={"private_id": "583294017"})
check("there is no /api/auth/id-check route", r.status_code in (404, 405))

print("Homepage")
js = read("static", "js", "home_signin.js")
html = read("templates", "home.html")
check("the page never asks whether an ID exists", "id-check" not in js)
check("PIN appears after 9 digits", "if (d.length === 9) revealPin(" in js)
check("Sign in is off until the PIN boxes show", "submitBtn.disabled = true" in js and "if (!idOk) return;" in js)
check("Remember shows only with ID and full PIN", "pinField.value.length === 5" in js and "rememberRow.hidden" in js)
check("Forgot hidden until a wrong ID or PIN", "forgotWrap.hidden = true" in js)
home = client.get("/").get_data(as_text=True)
check("website keeps About and Contact icons", 'class="hm-icon" href="/about"' in home and 'class="hm-icon" href="#contact"' in home)
app_home = client.get("/", headers={"User-Agent": "Mozilla/5.0 (Linux; Android 13) QumanityApp/2.0.0"}).get_data(as_text=True)
check("app: no About or Contact icons", 'class="hm-icon" href="/about"' not in app_home and 'class="hm-icon" href="#contact"' not in app_home)
check("app: About and Contact inside Legal & help", 'id="hm-foot-more"' in app_home and 'id="hm-contact-open"' in app_home and "qm-in-app" in app_home)
check("legal pages still linked", all(x in home for x in ("/privacy", "/terms", "#grievance")))

print("Owner's name (27 Dec 2026: footer and Privacy use RM)")
for path in ("/", "/about", "/privacy"):
    page = client.get(path).get_data(as_text=True)
    check(f"{path}: footer says (c) 2026 RM", path == "/privacy" or "© 2026 RM" in page)
    check(f"{path}: full name not shown", "Rohit Mudgal" not in page)

os.unlink(_DB)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASSED")
