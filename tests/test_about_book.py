"""Verifies the About page as a black-and-white book (UI/UX Phase 1 Step 4, 2026-12-25):

- 10 chapters in the approved order, each in the chapter list, with the Founder's Message last
  at #founder, drawn from founder_core in the page language (English fallback).
- every old section id is still on the page, so old links and the dashboard's "?" help icons
  (#qoins, #q-punch, #family-tree) still land; the old "stop" ids still exist too.
- the About Login popup is retired (no about_signin.js, no ab-login-popup); /login stays a redirect.
- the header has the homepage's four icons (Language, About as current, Statistics -> /#stats,
  Contact -> /#contact); the new blocks (tattvas, Open by design, Future card) are present.
- /founders-message redirects (301) to /about#founder, keeping ?lang=.

Standalone script, same conventions as tests/test_home_stats.py.
Run with: python3 tests/test_about_book.py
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
import founder_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
r = client.get("/about")
html = r.get_data(as_text=True)

print("chapters")
check("About answers 200", r.status_code == 200)
ids = re.findall(r'<section class="ab-ch[^"]*" id="ch-(\d+)"', html)
check("10 chapters in order", ids == [str(n) for n in range(1, 11)])
titles = re.findall(r'<h2 id="ch-\d+-t" data-i18n="about\.book\.ch\d+">([^<]+)</h2>', html)
check("approved chapter titles", titles == ["What Qumanity is", "The inner architecture", "Village to Earth", "Your identity",
                                            "How we govern", "Qoins and Karma", "Open by design", "Roadmap and the Future",
                                            "Questions", "Founder&#39;s message"])
toc = re.findall(r'<li><a href="#ch-(\d+)">', html)
check("chapter list links every chapter", toc == [str(n) for n in range(1, 11)])
check("chapter list has a button for narrow screens", 'id="ab-toc-btn"' in html and 'aria-controls="ab-toc"' in html)

print("old links still land")
old = ["overview", "why", "triune", "karma", "safeguards", "philosophy", "quantum-qualities", "boxes", "account",
       "technology", "q-card", "timelines", "family-tree", "qoins", "services", "punch", "q-punch", "today", "qmail",
       "join", "roadmap", "vision", "books", "people", "faq"] + [f"stop-{n}" for n in range(1, 7)]
missing = [i for i in old if f'id="{i}"' not in html]
check("every old section id is present" + (f" (missing {missing})" if missing else ""), not missing)
check("each old id appears once", all(html.count(f'id="{i}"') == 1 for i in old))
order = [html.index(f'id="{i}"') for i in ("ch-1", "overview", "ch-2", "philosophy", "ch-4", "account", "ch-5", "q-punch",
                                          "ch-6", "qoins", "ch-8", "roadmap", "ch-9", "faq", "ch-10", "founder")]
check("sections sit in their chapters", order == sorted(order))
check("dashboard help pill kept", 'id="ab-back-dashboard"' in html)

print("login popup retired, header icons")
check("no About login popup", "ab-login-popup" not in html and "about_signin.js" not in html and "ab-login-trigger" not in html)
check("about_signin.js removed", not os.path.exists(os.path.join(ROOT, "static", "js", "about_signin.js")))
check("/login still redirects to the homepage", client.get("/login").status_code in (301, 302))
check("About icon is current", re.search(r'class="ab-icon is-current" href="/about" aria-current="page"', html))
check("Statistics goes to /#stats", 'href="/#stats"' in html)
check("Contact goes to /#contact", 'href="/#contact"' in html)
check("language picker present", "qm-lang" in html)
check("no cosmic sheet, Q v4 favicon", "cosmic.css" not in html and "q-v4/q-favicon-ocean.svg" in html)

print("new blocks")
check("five tattvas", all(f"ab-t-{t}" in html for t in ("prithvi", "jala", "agni", "vayu", "akasha")))
check("Open by design: AGPL-3.0 and CC BY 4.0", "AGPL-3.0" in html and "CC BY 4.0" in html and "data-india-2026.12.21" in html)
check("Explore the Future card", 'class="ab-future" href="/future"' in html)

print("Founder's Message")
conn = appmod.get_db()
msg = founder_core.get_message(conn, "en")
conn.close()
check("a message is seeded", msg)
if msg:
    first = msg["full_text"].split("\n\n")[0].split("\n")[0]
    check("title shown at #founder", 'id="founder"' in html and msg["title"] in html)
    check("full text shown", first[:40] in html)
hi = client.get("/about?lang=hi").get_data(as_text=True)
check("Hindi page still renders the message (English fallback when not translated)", 'id="founder"' in hi and (msg is None or msg["title"] in hi or "ab-founder-title" in hi))
r = client.get("/founders-message")
check("/founders-message -> 301 /about#founder", r.status_code == 301 and r.headers["Location"].endswith("/about#founder"))
r = client.get("/founders-message?lang=hi")
check("?lang= kept on the redirect", r.status_code == 301 and "lang=hi" in r.headers["Location"] and r.headers["Location"].endswith("#founder"))

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
