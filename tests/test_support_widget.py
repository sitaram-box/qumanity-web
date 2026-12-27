"""Verifies the floating Qumanity Support chat (2026-12-02, homepage redesign Step 1):
POST /api/support/ticket's new rules (signed-out visitors must give a name and an email or phone;
the honeypot; the "Support: ..." ticket title), the QS-000123 ticket reference, the founder email
(right address, reference in subject and body, HTML-escaped, Public ID only for members, never a
Private ID), that a mail failure never loses the ticket, and that the widget renders on the public
pages and nowhere on the Dashboard.

Standalone script, no test framework (none installed in this project): throwaway DB built through
the real Flask app and its real routes, PASS/FAIL printing, exit 1 on failure -- same conventions
as tests/test_account_recovery_fallback.py. Mocks email_core._send, so no real email is sent.

Run with: python3 tests/test_support_widget.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ["QM_QMAP_ENABLED"] = "1"  # Q-Map is hidden by default (27 Dec 2026); these checks cover it switched on
os.environ["SENDGRID_API_KEY"] = "test-key-not-real"
os.environ.pop("SUPPORT_NOTIFY_EMAIL", None)

import app as appmod  # noqa: E402
import admin_queries_core  # noqa: E402
import email_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
_ip = [0]


def post_ticket(payload, c=None):
    """Each call from its own fake IP, so the 10-per-hour limit never interferes."""
    _ip[0] += 1
    return (c or client).post("/api/support/ticket", json=payload,
                              headers={"X-Forwarded-For": f"10.9.0.{_ip[0]}"})


def ticket_row(ticket_id):
    conn = appmod.get_db()
    row = conn.execute("SELECT * FROM admin_queries WHERE id = ?", (ticket_id,)).fetchone()
    conn.close()
    return row


print("ticket_ref format")
check("1 -> QS-000001", admin_queries_core.ticket_ref(1) == "QS-000001")
check("123 -> QS-000123", admin_queries_core.ticket_ref(123) == "QS-000123")
check("1234567 keeps all digits", admin_queries_core.ticket_ref(1234567) == "QS-1234567")

print("Signed-out validation")
base = {"category": "complaint", "body": "The map won't load", "name": "Asha", "contact": "asha@example.com", "page": "/about"}
with patch.object(email_core, "_send") as sent:
    r = post_ticket({**base, "contact": ""})
    check("missing contact -> 400", r.status_code == 400)
    r = post_ticket({**base, "contact": "my id is 12345"})
    check("non-email, non-phone contact -> 400", r.status_code == 400)
    r = post_ticket({**base, "name": " "})
    check("missing name -> 400", r.status_code == 400)
    r = post_ticket({**base, "body": "   "})
    check("empty message -> 400", r.status_code == 400)
    check("no email sent for rejected tickets", sent.call_count == 0)

print("Signed-out ticket with email contact")
with patch.object(email_core, "_send") as sent:
    r = post_ticket({**base, "body": "The map <b>won't</b> load on my phone, and the stats are empty too. Please check it."})
    check("201", r.status_code == 201)
    j = r.get_json()
    tid = j["ticket_id"]
    check("ticket_ref returned in QS-000000 format", j["ticket_ref"] == f"QS-{tid:06d}")
    check("message names the reference", j["ticket_ref"] in j["message"])
    row = ticket_row(tid)
    check("saved as an open admin_queries ticket", row and row["status"] == "open" and row["user_id"] is None)
    check("guest name + contact stored", row["guest_name"] == "Asha" and row["guest_contact"] == "asha@example.com")
    check("subject is 'Support: ' + start of the message", row["subject"].startswith("Support: The map <b>won't</b> load") and row["subject"].endswith("…"))
    check("category kept", row["category"] == "complaint")
    check("founder emailed once", sent.call_count == 1)
    to_addr, subject, html_body = sent.call_args.args[:3]
    check("sent to founder@qumanity.in by default", to_addr == "founder@qumanity.in")
    check("subject carries the reference", subject.startswith(f"[{j['ticket_ref']}]") and "complaint" in subject and "Asha" in subject)
    check("body carries the reference", j["ticket_ref"] in html_body)
    check("body has reply-to contact and page", "asha@example.com" in html_body and "/about" in html_body)
    check("visitor text is HTML-escaped", "&lt;b&gt;won" in html_body and "<b>won't" not in html_body)

print("Phone contact accepted; SUPPORT_NOTIFY_EMAIL override")
with patch.object(email_core, "_send") as sent, patch.dict(os.environ, {"SUPPORT_NOTIFY_EMAIL": "help@example.org"}):
    r = post_ticket({**base, "contact": "+91 98765 43210", "category": "nonsense"})
    check("201 with a phone number", r.status_code == 201)
    check("unknown category falls back to query", ticket_row(r.get_json()["ticket_id"])["category"] == "query")
    check("override address used", sent.call_args.args[0] == "help@example.org")

print("Mail failure never loses the ticket")
with patch.object(email_core, "_send", side_effect=RuntimeError("SendGrid down")):
    r = post_ticket(base)
    check("still 201", r.status_code == 201)
    check("ticket saved", ticket_row(r.get_json()["ticket_id"]) is not None)

print("No SendGrid key -> no email attempt, ticket still saved")
with patch.object(email_core, "_send") as sent, patch.dict(os.environ, {"SENDGRID_API_KEY": ""}):
    r = post_ticket(base)
    check("201", r.status_code == 201 and sent.call_count == 0)

print("Honeypot")
conn = appmod.get_db()
before = conn.execute("SELECT COUNT(*) AS n FROM admin_queries").fetchone()["n"]
conn.close()
with patch.object(email_core, "_send") as sent:
    r = post_ticket({**base, "website": "http://spam.example"})
    conn = appmod.get_db()
    after = conn.execute("SELECT COUNT(*) AS n FROM admin_queries").fetchone()["n"]
    conn.close()
    check("looks accepted (201)", r.status_code == 201)
    check("nothing saved", after == before)
    check("no email", sent.call_count == 0)

print("Signed-in member: no name/contact needed, Public ID only")
conn = appmod.get_db()
conn.execute(
    """INSERT INTO users (name, gender, dob, tob, private_id_9digit, public_id_12, birth_location_json,
       present_location_json, is_demo, is_removed)
       VALUES ('Meera Test', 'female', '1991-01-01', '06:00', '583294017', 'Q12345678901', '{}', '{}', 0, 0)"""
)
conn.commit()
uid = conn.execute("SELECT id FROM users WHERE private_id_9digit = '583294017'").fetchone()
conn.close()
if uid is None:
    check("could seed a member row (schema changed?)", False)
else:
    member_client = appmod.app.test_client()
    with member_client.session_transaction() as sess:
        sess["user_id"] = uid["id"]
    with patch.object(email_core, "_send") as sent:
        r = post_ticket({"category": "proposal", "body": "Add Hindi labels"}, c=member_client)
        check("201 without name/contact", r.status_code == 201)
        row = ticket_row(r.get_json()["ticket_id"])
        check("linked to the member", row["user_id"] == uid["id"] and row["guest_contact"] is None)
        html_body = sent.call_args.args[2]
        check("email shows the Public ID", "Q12345678901" in html_body and "Meera Test" in html_body)
        check("email never shows the Private ID", "583294017" not in html_body)

print("Widget on public pages, not on the Dashboard")
for path in ("/about", "/register", "/privacy", "/terms", "/copyright/gita-press",
             "/copyright/religious-texts", "/forgot-pin", "/recover-id", "/future", "/elements", "/qmap",
             "/india-map", "/location-select"):
    r = client.get(path)
    html = r.get_data(as_text=True)
    check(f"{path} has the chat button", r.status_code == 200 and 'id="qs-fab"' in html and html.count('id="qs-fab"') == 1)
r = client.get("/founders-message", follow_redirects=False)
check("/founders-message now redirects to the end of About (UI/UX Phase 1 Step 4)", r.status_code == 301 and r.headers["Location"].endswith("/about#founder"))
r = client.get("/", follow_redirects=False)
html = r.get_data(as_text=True)
check("/ has no chat button (UI/UX Phase 1 D4: the Contact icon replaces it on the homepage only)", 'id="qs-fab"' not in html and "_support_widget" not in open(os.path.join(ROOT, "templates", "home.html"), encoding="utf-8").read())
check("/ no longer has the old modal", 'id="hm-support-modal"' not in html)
check("/ old icon row (About / Contact Support / Statistics) is gone", "hm-actions-section" not in html and "hm-action-support" not in html)
for tpl in ("dashboard", "admin_database", "admin_q_cards", "agent", "qmail", "kundali_view"):
    with open(os.path.join(ROOT, "templates", f"{tpl}.html"), encoding="utf-8") as fh:
        check(f"{tpl}.html does not include the widget", "_support_widget" not in fh.read())

os.remove(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASSED")
