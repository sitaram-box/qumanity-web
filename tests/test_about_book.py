"""Verifies the About page, third edition (owner 27 Dec 2026):

- 11 chapters in the approved order, each in the chapter list, with the Founder's Message last
  at #founder. The Founder's Message is catalog text (about.v3.fm_*), so it is translated like
  every other chapter.
- the anchors other pages link to still land (#qoins, #q-punch, #family-tree from the dashboard
  help icons, #founder from /founders-message) together with the other kept section ids.
- the About Login popup stays retired; /login stays a redirect.
- the header has the homepage's four icons (Language, About as current, Statistics -> /#stats,
  Contact -> /#contact); the five tattvas, open licences and the Future card are present.
- the Hindi page carries the Hindi words for the four timelines and the Founder's Message.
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
check("11 chapters in order", ids == [str(n) for n in range(1, 12)])
titles = re.findall(r'<h2 id="ch-\d+-t" data-i18n="about\.v3\.ch\d+">([^<]+)</h2>', html)
check("approved chapter titles", titles == ["What Qumanity is", "The inner architecture", "Village to Earth", "Your four keys",
                                            "The four timelines", "How we govern", "Qoins and Karma",
                                            "Trust, privacy and openness", "Today and tomorrow", "Questions",
                                            "Founder's Message"])
toc = re.findall(r'<li><a href="#ch-(\d+)">', html)
check("chapter list links every chapter", toc == [str(n) for n in range(1, 12)])
check("chapter list has a button for narrow screens", 'id="ab-toc-btn"' in html and 'aria-controls="ab-toc"' in html)
check("every chapter opens with an In short panel", html.count('class="a3-short"') >= 9)

print("links from other pages still land")
kept = ["overview", "why", "philosophy", "triune", "karma", "tattvas", "quantum-qualities", "boxes", "account", "q-card",
        "timelines", "family-tree", "punch", "q-punch", "qoins", "safeguards", "open", "today", "roadmap", "vision",
        "join", "faq", "founder"]
missing = [i for i in kept if f'id="{i}"' not in html]
check("every kept section id is present" + (f" (missing {missing})" if missing else ""), not missing)
check("each kept id appears once", all(html.count(f'id="{i}"') == 1 for i in kept))
order = [html.index(f'id="{i}"') for i in ("overview", "ch-1", "ch-2", "philosophy", "ch-3", "boxes", "ch-4", "account",
                                          "ch-5", "timelines", "ch-6", "q-punch", "ch-7", "qoins", "ch-8", "open",
                                          "ch-9", "roadmap", "ch-10", "faq", "ch-11", "founder")]
check("sections sit in their chapters", order == sorted(order))
check("dashboard help pill kept", 'id="ab-back-dashboard"' in html)
check("no hidden Q-Map link", "/qmap" not in html)

print("login popup retired, header icons")
check("no About login popup", "ab-login-popup" not in html and "about_signin.js" not in html and "ab-login-trigger" not in html)
check("about_signin.js removed", not os.path.exists(os.path.join(ROOT, "static", "js", "about_signin.js")))
check("/login still redirects to the homepage", client.get("/login").status_code in (301, 302))
check("About icon is current", re.search(r'class="ab-icon is-current" href="/about" aria-current="page"', html))
check("Statistics goes to /#stats", 'href="/#stats"' in html)
check("Contact goes to /#contact", 'href="/#contact"' in html)
check("language picker present", "qm-lang" in html)
check("no cosmic sheet, Q v4 favicon", "cosmic.css" not in html and "q-v4/q-favicon-ocean.svg" in html)
check("third-edition stylesheet", "css/about_v3.css" in html)

print("blocks")
check("five tattvas", all(f"ab-t-{t}" in html for t in ("prithvi", "jala", "agni", "vayu", "akasha")))
check("Open by design: AGPL-3.0 and CC BY 4.0", "AGPL-3.0" in html and "CC BY 4.0" in html and "data-india-2026.12.21" in html)
check("Explore the Future card", 'class="ab-future" href="/future"' in html)

print("Founder's Message")
check("title shown at #founder", 'id="founder"' in html and 'data-i18n="about.v3.fm_title"' in html)
check("ten paragraphs from the catalog", all(f'data-i18n="about.v3.fm_p{n}"' in html for n in range(1, 11)))
hi = client.get("/about?lang=hi").get_data(as_text=True)
check("Hindi Founder's Message is translated", "Qumanity की कहानी" in hi)
check("Hindi timelines use Hindi words", all(w in hi for w in ("निजी", "व्यक्तिगत", "सार्वजनिक", "वैश्विक")))
check("no Hinglish timeline words on the Hindi page", not any(w in hi for w in ("प्राइवेट", "पर्सनल", "पब्लिक", "ग्लोबल")))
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
