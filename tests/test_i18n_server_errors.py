"""Server text in the member's language (localization plan Step 9, 2026-12-07).

Checks that API errors carry an error_code and come back in the request's language (English
stays exactly as the route wrote it), that a route's own error_code is kept, that messages built
with values ({placeholders}) are matched and filled, that support tickets store the language they
are written in (shown to the Admin, used for the reply email), and that member emails are in the
recipient's language while the founder's emails stay English.

Standalone script, throwaway DB through the real Flask app, email_core._send mocked.
Run with: python3 tests/test_i18n_server_errors.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ["SENDGRID_API_KEY"] = "test-key-not-real"

import app as appmod  # noqa: E402
import api_errors  # noqa: E402
import email_core  # noqa: E402
import i18n_core  # noqa: E402

FAILS = []
DEV = re.compile(r"[ऀ-ॿ]")


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


_ip = [0]


def post(path, payload, lang=None):
    _ip[0] += 1
    c = appmod.app.test_client()
    if lang:
        c.set_cookie(i18n_core.COOKIE_NAME, lang)
    return c.post(path, json=payload, headers={"X-Forwarded-For": f"10.8.0.{_ip[0]}"})


print("API errors get a code and the reader's language")
r = post("/api/support/ticket", {"body": "hello", "contact": "a@b.co"})
j = r.get_json()
check(f"English: text unchanged ({j.get('error')!r})", j.get("error") == "Your name is required")
check(f"English: error_code added ({j.get('error_code')!r})", j.get("error_code") == "common.name_required")
r = post("/api/support/ticket", {"body": "hello", "contact": "a@b.co"}, lang="hi")
j = r.get_json()
check(f"Hindi: {j.get('error')!r}", j.get("error") == "आपका नाम ज़रूरी है")
check("Hindi: same error_code", j.get("error_code") == "common.name_required")
check("status code unchanged (400)", r.status_code == 400)
r = post("/login", {"private_id": "123456789", "pin": "12345"}, lang="hi")
j = r.get_json() or {}
check(f"sign-in failure in Hindi: {j.get('error')!r}", DEV.search(j.get("error") or ""))
check(f"sign-in failure has a code ({j.get('error_code')!r})", j.get("error_code"))

print("Messages with values, and routes' own codes")
key, values = api_errors.lookup("Posting here costs 9 Qoins and your wallet has 3")
check(f"f-string message matched ({key})", key == "err.board.posting_here_costs_qoins" and values == {"price": "9", "balance": "3"})
p = {"error": "Posting here costs 9 Qoins and your wallet has 3"}
api_errors.localize(p, "hi", 400)
check(f"values filled into Hindi: {p['error']!r}", "9 Qoins" in p["error"] and "3" in p["error"] and DEV.search(p["error"]))
p = {"error": "Only people living in this village can ask to join"}
api_errors.localize(p, "hi", 403)
check(f"place level translated too: {p['error']!r}", "गाँव" in p["error"])
p = {"error": "Choose English or your mother tongue.", "error_code": "lang.not_allowed"}
api_errors.localize(p, "hi", 400)
check("a route's own error_code is kept", p["error_code"] == "lang.not_allowed")
check(f"...and its text translated: {p['error']!r}", DEV.search(p["error"]))
p = {"error": "Something only a variable knew"}
api_errors.localize(p, "hi", 500)
check("unknown text: left as is, code http.500", p["error"] == "Something only a variable knew" and p["error_code"] == "http.500")

print("Catalogue")
en = json.load(open(os.path.join(ROOT, "static/locales/en/errors.json"), encoding="utf-8"))
hi = json.load(open(os.path.join(ROOT, "static/locales/hi/errors.json"), encoding="utf-8"))
check(f"{len(en)} error texts catalogued", len(en) >= 400)
done = sum(1 for k in en if DEV.search(hi.get(k, "")))
check(f"{done} have Hindi (internal/developer-only ones stay English)", done >= 400)
check("scan finds nothing new (catalogue in step with the code)", not api_errors.scan(__import__("pathlib").Path(ROOT), en))

print("Support tickets remember their language")
sent = []
with patch.object(email_core, "_send", side_effect=lambda to, subj, body, operation="": sent.append((to, subj, body, operation))):
    r = post("/api/support/ticket", {"name": "राम", "contact": "ram@example.com", "body": "मेरा गाँव सूची में नहीं है"}, lang="hi")
tid = r.get_json().get("ticket_id")
conn = appmod.get_db()
row = conn.execute("SELECT language FROM admin_queries WHERE id = ?", (tid,)).fetchone()
conn.close()
check(f"ticket stored language {row['language']!r}", row["language"] == "hi")
founder = [s for s in sent if s[3] == "support_ticket"]
check("founder email still English, says 'Written in: Hindi'",
      founder and "Written in:</b> Hindi" in founder[0][2] and "A new Qumanity Support" in founder[0][2])
with patch.object(email_core, "_send"):
    r = post("/api/support/ticket", {"name": "Ram", "contact": "ram@example.com", "body": "My village is missing"}, lang="hi")
conn = appmod.get_db()
row = conn.execute("SELECT language FROM admin_queries WHERE id = ?", (r.get_json()["ticket_id"],)).fetchone()
conn.close()
check("English text on a Hindi page is stored as en", row["language"] == "en")

print("Member emails in the recipient's language")
html_hi = email_core.ticket_reply_html(12, "आपका गाँव जोड़ दिया गया <b>", "hi")
check("ticket reply in Hindi", "जवाब आया है" in html_hi and "QS-000012" in html_hi and 'lang="hi"' in html_hi)
check("reply text escaped", "&lt;b&gt;" in html_hi)
check("ticket reply in English by default", "There's a reply to your Qumanity Support ticket" in email_core.ticket_reply_html(12, "x"))
html_id = email_core.id_change_html("<Asha>", "123456789", "hi")
check("Private ID email in Hindi", "आपकी नई Private ID है: 123456789" in html_id and "&lt;Asha&gt;" in html_id)
with patch.object(email_core, "_send", side_effect=lambda to, subj, body, operation="": sent.append((to, subj, body, operation))):
    email_core.send_ticket_reply("ram@example.com", 7, "s", "m", lang="hi")
check(f"reply subject in Hindi: {sent[-1][1]!r}", DEV.search(sent[-1][1]) and "QS-000007" in sent[-1][1])

print()
os.unlink(_DB_PATH)
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks passed.")
