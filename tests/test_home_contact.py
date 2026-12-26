"""Verifies the homepage Contact panel (UI/UX Phase 1 Step 3, 2026-12-25):

- the Contact icon points at #contact and the page carries <dialog id="hm-contact"> with name,
  email-or-phone, the three topics (query / complaint / proposal, the values the ticket route
  accepts), message, the "website" honeypot, and the Grievance Officer link; no Subject box.
- home_contact.js is loaded and posts to /api/support/ticket with page "/".
- the route it uses still answers the way the panel expects: QS- reference on success, name and
  contact required for a signed-out visitor, honeypot saves nothing.
- the floating Support bubble stays off the homepage (the panel replaces it there).

Standalone script, same conventions as tests/test_home_stats.py.
Run with: python3 tests/test_home_contact.py
"""
from __future__ import annotations

import os
import re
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
html = client.get("/").get_data(as_text=True)

print("markup")
check("Contact icon points at #contact", re.search(r'href="#contact"[^>]*id="hm-contact-open"', html))
m = re.search(r'<dialog[^>]*id="hm-contact".*?</dialog>', html, re.S)
check("contact dialog present", m)
d = m.group(0) if m else ""
check("name field", 'id="hm-c-name"' in d and 'name="name"' in d)
check("email-or-phone field", 'id="hm-c-contact"' in d and 'name="contact"' in d)
check("message field", '<textarea' in d and 'name="body"' in d)
check("three topics with the route's values", all(f'value="{v}"' in d for v in ("query", "complaint", "proposal")))
check("Question is the default topic", re.search(r'value="query" checked', d))
check("no Subject box", 'name="subject"' not in d)
check("honeypot field present", 'name="website"' in d)
check("Grievance Officer link", "#grievance" in d)
check("home_contact.js loaded", "js/home_contact.js" in html)
check("Support bubble still off the homepage", "qm-support" not in html and "_support_widget" not in html)
js = open(os.path.join(ROOT, "static/js/home_contact.js"), encoding="utf-8").read()
check("JS posts to /api/support/ticket", '"/api/support/ticket"' in js and 'method: "POST"' in js)
check("JS sends page /", 'page: "/"' in js)
check("JS fits the panel above the keyboard", "visualViewport" in js)

print("ticket route as the panel uses it")
r = client.post("/api/support/ticket", json={"name": "Asha", "contact": "asha@example.com", "body": "Hello",
                                               "category": "proposal", "page": "/", "website": ""})
j = r.get_json() or {}
check("201 with a QS- reference", r.status_code == 201 and str(j.get("ticket_ref", "")).startswith("QS-"))
conn = appmod.get_db()
row = conn.execute("SELECT category, guest_name, guest_contact FROM admin_queries ORDER BY id DESC LIMIT 1").fetchone()
conn.close()
check("saved as an Idea (proposal) with name and contact", row and row["category"] == "proposal" and row["guest_name"] == "Asha" and row["guest_contact"] == "asha@example.com")
r = client.post("/api/support/ticket", json={"name": "", "contact": "asha@example.com", "body": "Hello"})
check("name required", r.status_code == 400)
r = client.post("/api/support/ticket", json={"name": "Asha", "contact": "", "body": "Hello"})
check("contact required", r.status_code == 400)
conn = appmod.get_db()
before = conn.execute("SELECT COUNT(*) AS n FROM admin_queries").fetchone()["n"]
conn.close()
r = client.post("/api/support/ticket", json={"name": "Bot", "contact": "b@example.com", "body": "spam", "website": "x"})
conn = appmod.get_db()
after = conn.execute("SELECT COUNT(*) AS n FROM admin_queries").fetchone()["n"]
conn.close()
check("honeypot saves nothing", after == before)

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
