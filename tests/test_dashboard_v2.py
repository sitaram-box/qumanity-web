"""Dashboard v2 look (owner approved the v2 mockups, 26 Dec 2026): one-row header with labelled
round icons, almanac strip, line-icon bottom bar with Global first and Private last, level strip
without emoji, and the Road to activation frame in the side panel. Layout lives in
static/css/dashboard_v2.css (theme on only); this checks the page and the strings it needs.

Standalone script like the other tests here. Run with: python3 tests/test_dashboard_v2.py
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
os.environ.pop("QM_VEDIC_THEME", None)

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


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
c = appmod.app.test_client()
r = c.post("/api/auth/register", json={
    "name": "Dash Tester", "gender": "female", "dob": "1990-06-15", "tob": "06:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "assisted": False,
    "birth_location": {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")},
    "present_location": VILLAGE,
})
if r.status_code != 201:
    sys.exit(f"REGISTER FAILED: {r.status_code} {r.get_data(as_text=True)[:300]}")
page = c.get("/dashboard", follow_redirects=True).get_data(as_text=True)

print("1. Header and almanac strip")
check("the new stylesheet is loaded after the theme's", page.find("css/dashboard_v2.css") > page.find("css/vedic_dashboard.css") > 0)
check("search, notifications and sign out carry a visible name", all(k in page for k in (
    'data-i18n="dash.v2.search"', 'data-i18n="dash.notif_wrap.notifications"', 'data-i18n="dash.v2.sign_out"')))
check("the language button shows अA with the current language's name under it",
      'class="qm-lang-icon"' in page and '<span class="qm-lang-under"><span class="qm-lang-current">' in page)
check("each level tab keeps the place name in its own span (hidden on phones; the board heading names the place)",
      page.count('class="qm-lvl-name"') >= 6)
_css = open(os.path.join(ROOT, "static", "css", "dashboard_v2.css"), encoding="utf-8").read()
check("the open level tab: black ground, bold white name, yellow level word",
      ".qm-panel-tab.is-active .qm-lvl-name { color: #FFFFFF; font-weight: 700; }" in _css and ".qm-panel-tab.is-active .qm-lvl { color: var(--qm-v2-yellow" in _css)
check("sign out is still the logout button", 'id="logout-btn"' in page and "qm-logout-btn" in page)
check("the strip has room for the tithi and the lunar month", 'id="tb-inline-tithi"' in page and 'id="tb-inline-maas"' in page)

print("2. Bottom bar")
nav = re.search(r'<nav[^>]*class="qm-bottom-nav qm-dock".*?</nav>', page, re.S).group(0)
tabs = re.findall(r'data-tab="(\w+)"', nav)
check("Global first and Private last", tabs[0] == "global" and tabs[-1] == "private" and len(tabs) == 4)
check("line icons, no emoji", nav.count("<svg") == 4 and not re.search("[\U0001F300-\U0001FAFF]", nav))
# Owner 27 Dec 2026 (UI/UX Phase 2): four tiles on an ocean bar, a WAI-ARIA tablist, emblems from one bindu.
check("the timelines are a tablist of four tabs, Private open",
      'role="tablist"' in nav and nav.count('role="tab"') == 4 and nav.count('aria-selected="true"') == 1
      and re.search(r'data-tab="private"[^>]*aria-selected="true"', nav))
check("each tile has an emblem with a bindu and a translated second line",
      nav.count('class="qm-dock-bindu"') == 4 and all(f'data-i18n="dash.dock.sub_{k}"' in nav for k in ("global", "public", "personal", "private")))
_v2 = open(os.path.join(ROOT, "static", "css", "dashboard_v2.css"), encoding="utf-8").read()
check("the open tile is paper white with a gold edge and a red bindu, above ocean_accents.css",
      ".qm-bottom-nav-btn.is-active:not(#qm-none) {" in _v2 and "background: #FBFAF6 !important" in _v2 and "border: 1.5px solid #F2B705 !important" in _v2
      and ".is-active .qm-dock-em .qm-dock-bindu { fill: #A52019; }" in _v2)
_js = open(os.path.join(ROOT, "static", "js", "dashboard.js"), encoding="utf-8").read()
check("tabs keep aria-selected in step and arrow keys move between them", 'setAttribute("aria-selected"' in _js and "ArrowRight" in _js and "ArrowLeft" in _js)

print("3. Level strip and side panel")
row = re.search(r'id="public-root-tabs".*?</div>', page, re.S).group(0)
check("level names in small caps, no emoji", 'class="qm-lvl"' in row and not re.search("[\U0001F300-\U0001FAFF]", row))
check("Road to activation frame in the side panel", 'id="qm-dp-stats-road"' in page and 'id="qm-dp-stats-road-fill"' in page)

print("4. Strings")
for lang in ("en", "hi", "or"):
    d = json.load(open(os.path.join(ROOT, "static", "locales", lang, "dash.json"), encoding="utf-8"))
    keys = ("dash.v2.road_title", "dash.v2.of_goal", "dash.v2.to_go", "dash.v2.road_note", "dash.v2.sign_out", "dash.v2.search")
    check(f"{lang}: the new labels exist", all(d.get(k) for k in keys))
    if lang != "en":
        check(f"{lang}: the placeholders survive translation", "{goal}" in d["dash.v2.of_goal"] and "{n}" in d["dash.v2.to_go"])

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("\nAll dashboard v2 checks passed.")
