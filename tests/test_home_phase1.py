"""Verifies the UI/UX Phase 1 homepage (owner decisions D1-D11, 2026-12-25): one still black-and-white
screen that IS the sign-in, the four top-right icons, the 9-slot Private ID and 5-box PIN with the
same POST /login contract, the "Create your account" dialog (own vs someone else's) whose reward
text must match the Qoin constants in code, the forgot links, the footer legal links, and that the
old heavy homepage (Leaflet, cosmic.css, globe, support bubble) is gone.

Standalone script, same conventions as tests/test_home_stats.py.
Run with: python3 tests/test_home_phase1.py
"""
from __future__ import annotations

import json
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

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


import app as appmod  # noqa: E402
import getting_started_core  # noqa: E402
import wallet_core  # noqa: E402

client = appmod.app.test_client()
resp = client.get("/")
html = resp.get_data(as_text=True)

print("Page shell")
check("/ answers 200", resp.status_code == 200)
check("body is the homepage in the Vedic theme", re.search(r'<body class="hm qm-vedic"', html))
check("home.css and the Q v4 favicon are loaded", "css/home.css" in html and "q-v4/q-favicon-ocean.svg" in html)
check("no Leaflet, cosmic sheet, globe scripts or support bubble",
      all(s not in html.lower() for s in ("leaflet", "cosmic.css", "cosmic.js", "earth-globe.js", 'id="qs-fab"', "register.css")))
check("no HTML comments shipped (template notes are Jinja comments)", "<!--" not in html)
css = read("static", "css", "home.css")
check("home.css keeps the page to one screen", re.search(r"body\.hm\s*\{[^}]*height:\s*100dvh[^}]*overflow:\s*hidden", css))
check("short screens may scroll instead of clipping", "@media (max-height: 600px)" in css or "@media (max-height:600px)" in css)
check("the Earth background file exists", os.path.exists(os.path.join(ROOT, "static", "images", "vedic", "earth-subcontinent.svg")))

print("Header")
check("top-left lockup with the Q v4 mark", 'class="hm-lockup"' in html and "q-v4/q-mark-white.svg" in html)
icons = html[html.index('class="hm-icons"'):html.index("</nav>", html.index('class="hm-icons"'))]
check("language picker is the first icon", "qm-lang" in icons and icons.index("qm-lang") < icons.index('href="/about"'))
check("About, Statistics, Contact in that order",
      icons.index('href="/about"') < icons.index('href="#stats"') < icons.index('href="#contact"'))
check("Statistics and Contact ids for their panels", 'id="hm-stats-open"' in icons and 'id="hm-contact-open"' in icons)

print("Centre")
check("Q icon with eyes, hidden from screen readers", 'class="qe' in html and "qe-pupil" in html and 'aria-hidden="true"' in html)
check("a heading for screen readers", re.search(r'<h1 class="hm-sr-only"', html))

print("Sign-in")
check("same form and field ids", all(s in html for s in ('id="hm-login-form"', 'id="hm-field-private-id"', 'id="hm-field-pin"')))
pid = re.search(r'<input[^>]*id="hm-field-private-id"[^>]*>', html).group(0)
check("Private ID: numeric keypad, username autocomplete", 'inputmode="numeric"' in pid and 'autocomplete="username"' in pid)
pin = re.search(r'<input[^>]*id="hm-field-pin"[^>]*>', html).group(0)
check("PIN: password field, 5 characters", 'type="password"' in pin and 'maxlength="5"' in pin)
check("9 ID slots in 3 groups and 5 PIN boxes",
      html.count("<i></i>", html.index('class="hm-slots"'), html.index('id="hm-field-private-id"')) == 9
      and html.count("<i></i>", html.index('class="hm-boxes"'), html.index('id="hm-field-pin"')) == 5)
check("PIN show/hide eye (D7)", 'id="hm-pin-eye"' in html and 'aria-pressed="false"' in html)
check("forgot links go to the two recovery pages",
      'id="hm-forgot-links"' in html and 'href="/forgot-pin"' in html and 'href="/recover-id"' in html)
js = read("static", "js", "home_signin.js")
check("script posts the same JSON to /login", 'fetch("/login"' in js and "private_id" in js and "pin" in js)
check("401 and 429 open the forgot links", "401" in js and "429" in js)
check("signed-in helpers go to /register?assist=1 after sign-in", '"/register?assist=1"' in js and "qm_after_signin" in js)
check("PIN eye is hold-to-show (owner 27 Dec)", 'T("home.signin.hold_pin"' in js and '"pointerdown"' in js and '"pointerup"' in js and 'showPin = !showPin' not in js)
r = client.get("/login", follow_redirects=False)
check("GET /login still sends visitors to the homepage sign-in (D5)", r.status_code in (301, 302) and "#hm-signin-slot" in r.headers.get("Location", ""))
r = client.post("/login", json={"private_id": "123456789", "pin": "12345"})
check("a wrong ID or PIN is still a 401 that does not say which", r.status_code == 401)

print("Create your account dialog")
check("button stays a link to /register without JS", re.search(r'<a[^>]*id="hm-new-open"[^>]*href="/register"', html))
check("native dialog with both choices", all(s in html for s in ('<dialog', 'id="hm-new-own"', 'id="hm-new-other"', 'id="hm-new-guide"')))
check("someone else's: continue with the helper hint, or sign in first",
      'href="/register?helper=1"' in html and 'id="hm-new-signin"' in html)
en = json.loads(read("static", "locales", "en", "home.json"))
ref = en["home.new.reward_referrer"]
mem = en["home.new.reward_member"]
check(f"referrer reward = {wallet_core.REGISTRATION_REFERRER_QOINS} Qoin",
      f"<b>{wallet_core.REGISTRATION_REFERRER_QOINS} Qoin</b>" in ref)
check("partner reward is 10 and described as not yet open", "<b>10 Qoins</b>" in ref and "once the partner programme opens" in ref)
check(f"member: {wallet_core.REGISTRATION_SELF_QOINS} locked + {getting_started_core.WELCOME_BONUS_QOINS} welcome",
      f"<b>{wallet_core.REGISTRATION_SELF_QOINS} Qoin</b>" in mem and "first vote" in mem
      and f"<b>{getting_started_core.WELCOME_BONUS_QOINS} Qoins</b>" in mem)
check("the page text matches the catalogue", ref in html and mem in html)
check("no claim of a dashboard link that does not exist", "dashboard" not in en["home.new.signin_hint"].lower())
check("Referred by step names the Public ID", "Public ID" in en["home.new.step2"])

print("Footer")
for label, href in (("Future", "/future"), ("Privacy", "/privacy"), ("Terms", "/terms"), ("Community rules", "/community-rules"),
                    ("Grievance Officer", "/terms#grievance"), ("Copyright", "/copyright/gita-press"),
                    ("Religious texts", "/copyright/religious-texts")):
    check(f"footer links {label}", f'href="{href}"' in html[html.index('class="hm-foot"'):])
check("AGPL notice links the source", "AGPL-3.0" in html and "github.com" in html)

print("Languages")
hi = client.get("/?lang=hi").get_data(as_text=True)
check("Hindi page renders with lang=hi", '<html lang="hi"' in hi)
ur = client.get("/?lang=ur").get_data(as_text=True)
check("Urdu page renders right-to-left", '<html lang="ur"' in ur and 'dir="rtl"' in ur)
new_keys = [k for k in en if k.startswith(("home.new.", "home.signin.", "home.foot.", "home.icons."))]
check(f"{len(new_keys)} new keys present in every language's home.json",
      all(set(new_keys) <= set(json.loads(read("static", "locales", c, "home.json")))
          for c in ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as")))

print("Clock and Today's Panchang (owner 2026-12-26)")
import datetime as dt  # noqa: E402
import timebox_core  # noqa: E402
check("clock with three hands, hidden until the script fills it",
      re.search(r'<aside class="hm-time" id="hm-time" hidden', html) and all(f'data-hand="{h}"' in html for h in "hms"))
check("three icons under the clock: chart, Sun, Moon",
      all(f'id="hm-sky-{k}"' in html for k in ("chart", "sun", "moon")) and html.index('id="hm-sky-chart"') < html.index('id="hm-sky-sun"') < html.index('id="hm-sky-moon"'))
check("everything else is in the Today's Panchang pop-up",
      '<dialog class="hm-dialog hm-sky" id="hm-sky"' in html and all(f'id="hm-pan-{k}"' in html for k in
      ("day", "tithi", "cycle", "nak", "sun", "moon", "solar", "lunar", "year")) and 'id="hm-chart"' in html and 'id="hm-sky-planets"' in html)
r = client.get("/api/home/almanac")
a = r.get_json()
check("/api/home/almanac answers without sign-in and is not cached by browsers", r.status_code == 200 and r.headers.get("Cache-Control") == "no-store")
check("for New Delhi in IST", a["place"] == "New Delhi" and a["timezone"] == "Asia/Kolkata")
check("has every field the pop-up shows", all(k in a for k in (
    "now_ms", "date", "vaar", "tithi", "cycle", "next_phase", "nakshatra", "sun", "moon", "solar_month", "lunar_month", "year", "sky", "elongation")))
check("sunrise, sunset, moonrise and moonset keys", set(a["sun"]) == {"rise", "set"} and set(a["moon"]) == {"rise", "set"})
check("12 houses and 9 grahas", len(a["sky"]["houses"]) == 12 and [p["name"] for p in a["sky"]["planets"]] ==
      ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"])
check("Rahu and Ketu are always retrograde, Sun and Moon never",
      all(p["retrograde"] for p in a["sky"]["planets"] if p["name"] in ("Rahu", "Ketu"))
      and not any(p["retrograde"] for p in a["sky"]["planets"] if p["name"] in ("Sun", "Moon")))
check("universal homepage chart: House 1 Aries ... House 12 Pisces, a planet's house = its sign's number",
      [h["sign"] for h in a["sky"]["houses"]][:1] == ["Aries"] and a["sky"]["houses"][11]["sign"] == "Pisces"
      and all(p["house"] == timebox_core.SIGNS.index(p["sign"]) + 1 for p in a["sky"]["planets"]))
check("every planet has an element", all(p["element"] in ("Fire", "Earth", "Air", "Water") for p in a["sky"]["planets"]))
check("server time is current", abs(a["now_ms"] / 1000 - dt.datetime.now(dt.timezone.utc).timestamp()) < 120)
# Known dates (Swiss Ephemeris, Lahiri), checked against published Panchangs.
k = timebox_core.home_almanac(dt.datetime(2026, 12, 25, 18, 30, tzinfo=dt.timezone.utc))  # 26 Dec 2026, 00:00 IST
check("26 Dec 2026: Krishna paksha, Sun in Dhanu (Sagittarius)", k["tithi"]["paksha"] == "Krishna" and k["solar_month"]["rashi"] == "Dhanu")
_sk = {p["name"]: p for p in k["sky"]["planets"]}
check("26 Dec 2026: Sun in House 9 (Sagittarius), Moon in House 4 (Cancer)", _sk["Sun"]["house"] == 9 and _sk["Moon"]["house"] == 4)
check("26 Dec 2026: Margashirsha Purnima to Pausha Amavasya, next Amavasya 8 Jan 2027",
      k["cycle"]["start_month"] == "Margashirsha" and k["cycle"]["end_month"] == "Pausha"
      and k["next_phase"]["phase"] == "Amavasya" and k["next_phase"]["at"].startswith("2027-01-08"))
check("26 Dec 2026: Delhi sunrise about 07:13, sunset about 17:30",
      k["sun"]["rise"] in ("07:12", "07:13", "07:14") and k["sun"]["set"] in ("17:29", "17:30", "17:31"))
check("Vikram Samvat turns at Chaitra: 2083 in Dec 2026 and Jan 2027, 2084 in late April 2027",
      k["year"]["vikram_samvat"] == 2083
      and timebox_core.home_almanac(dt.datetime(2027, 1, 20, tzinfo=dt.timezone.utc))["year"]["vikram_samvat"] == 2083
      and timebox_core.home_almanac(dt.datetime(2027, 4, 25, tzinfo=dt.timezone.utc))["year"]["vikram_samvat"] == 2084)
js = read("static", "js", "home_clock.js")
check("hands follow the server's time", "d.now_ms - Date.now()" in js and "IST_MS" in js)
check("only the chart icon opens the pop-up; Sun and Moon show a tip instead",
      '$("hm-sky-chart").addEventListener("click", open)' in js and '"hm-sky-sun", "hm-sky-moon"].forEach(function (id) { $(id).addEventListener("click", open)' not in js
      and 'id="hm-sky-sun-tip" role="tooltip"' in html and 'id="hm-sky-moon-tip" role="tooltip"' in html
      and 'aria-controls="hm-sky"' not in html[html.index('id="hm-sky-sun"') - 120:html.index('id="hm-sky-moon-tip"')])
check("Sun and Moon icons take their sign's element", 'sunBtn.setAttribute("data-el", sun.element)' in js and 'moonBtn.setAttribute("data-el", moon.element)' in js)
css = read("static", "css", "home.css")
check("element colours are the approved tattva colours (Air sage green, Water clear blue, owner 2026-12-26)", all(c in css for c in ("#D2582A", "#C9A227", "#A8D08D", "#3D7FD1")))

os.remove(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
