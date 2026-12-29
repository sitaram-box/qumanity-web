"""UI/UX Phase 2 (owner approved 27 Dec 2026): the Public side column and the composer.

Six headings (At a glance, Who lives here, Q-Punch council, <place> statistics, Announcements,
Report Inbox), one open at a time, long sections scroll in their own box, a bottom sheet below
1100 px; the triangle says "Report a concern" and a deep ocean Send button sits beside it.
Run: python3 tests/test_public_accordion.py
"""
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
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


import app as appmod  # noqa: E402

_c = appmod.get_db()
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_c.commit()
_c.close()
_loc = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
        "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
        "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
        "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}}
r = appmod.app.test_client().post("/api/auth/register", json={
    "name": "Asha Verma", "gender": "female", "dob": "1990-06-15", "tob": "06:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "present_location": _loc,
    "birth_location": {k: _loc[k] for k in ("continent", "country", "zone", "state")}})
c = appmod.app.test_client()
c.post("/login", json={"private_id": r.get_json()["private_code"], "pin": "12345"})
page = c.get("/dashboard", follow_redirects=True).get_data(as_text=True)
pub = page[page.index('id="qm-dash-public"'):]
glob_ = page[page.index('id="qm-dash-global"'):page.index('id="qm-dash-public"')] if 'id="qm-dash-global"' in page else ""

print("1. Six headings in the Public side column")
side = pub[pub.index('class="qm-stats-col qm-pub-side"'):]
side = side[:side.index('id="qm-stats-modal"')] if 'id="qm-stats-modal"' in side else side
keys = re.findall(r'data-pa-item="(\w+)"', side)
# "Places I can view" (owner 29 Dec 2026) comes first: the member's subscription and its dates.
check("headings in the approved order", keys == ["places", "map", "glance", "who", "council", "stats", "announce", "inbox"])
check("Public opens with Who lives here open", 'data-pa-open="who"' in side)
check("each heading is a button that controls its own box", all(
    f'id="qm-dp-stats-pa-{k}-btn" aria-expanded="false" aria-controls="qm-dp-stats-pa-{k}"' in side
    and f'id="qm-dp-stats-pa-{k}" role="region"' in side for k in keys))
council = side[side.index('data-pa-item="council"'):side.index('data-pa-item="stats"')]
check("the council card sits under the Q-Punch council heading", 'id="qm-elections-card"' in council)
check("Road to activation under At a glance", 'id="qm-dp-stats-road"' in side[side.index('data-pa-item="glance"'):side.index('data-pa-item="who"')])
inbox = side[side.index('data-pa-item="inbox"'):]
check("Report Inbox heading has a count badge", 'id="qm-dp-stats-pa-inbox-count"' in inbox and 'id="qm-dp-stats-reportinbox-section"' in inbox)
check("the stats heading carries the place name label", 'id="qm-dp-stats-pa-stats-label"' in side)
check("bottom sheet head with Close (shown below 1100 px)", 'class="pa-sheet-head"' in side and "dash.pa.close" in side)
check("every Public id is still on the page once", all(page.count(f'id="{i}"') == 1 for i in (
    "qm-elections-card", "qp5-details-toggle", "qm-dp-stats-road", "qm-dp-stats-who", "qm-dp-stats-announce-list", "qm-dp-stats-reportinbox-list")))
gside = glob_[glob_.index('class="qm-stats-col qm-pub-side"'):] if 'class="qm-stats-col qm-pub-side"' in glob_ else ""
check("Global side column has the same headings, map first (owner 28 Dec 2026)",
      re.findall(r'data-pa-item="(\w+)"', gside)[:1] == ["map"] and 'id="qm-dg-stats-where"' in gside
      and 'id="qm-dg-stats-pa-map-btn"' in gside and 'id="qm-dg-stats-sheet-title"' in gside)
check("Global opens with the map and Who lives here open", 'data-pa-open="map who"' in gside)
_stats_sheet = page.split('id="qm-stats-modal"', 1)[-1].split('id="qp-modal"', 1)[0]
check("the stats window is the board Statistics sheet, without the side-panel headings",
      page.count('data-pa-item="glance"') == 2 and 'class="dq-modal bsh" id="qm-stats-modal"' in page
      and 'data-pa-item=' not in _stats_sheet)
check("the heading script is loaded", "js/pub_acc.js" in page)

print("2. One open at a time, scrolling in its own box")
js = open(os.path.join(ROOT, "static", "js", "pub_acc.js"), encoding="utf-8").read()
check("one open, the others close; open one cannot be closed to nothing", 'x.classList.toggle("is-open", on)' in js and 'if (it.classList.contains("is-open") && chosen) return;' in js)
check("a heading hides when all its blocks are hidden", "it.hidden = !kids.some(" in js)
check("defaults open together until the member opens a heading; then one at a time",
      'root.getAttribute("data-pa-open")' in js and "if (!chosen)" in js and 'root.classList.toggle("pa--multi"' in js)
djs = open(os.path.join(ROOT, "static", "js", "dashboard.js"), encoding="utf-8").read()
check("continent map (Asia) in Where members live, kept in one piece past 180°",
      'cont = level === "continent"' in djs and "x < -30 ? x + 360 : x" in djs and "world_borders.geojson" in djs)
hjs = open(os.path.join(ROOT, "static", "js", "home_stats.js"), encoding="utf-8").read()
check("homepage Statistics Asia map: wrapped past 180° and framed on Asia", "wrap: cont === \"AS\"" in hjs and "asiaBox" in hjs)
check("arrow, Home and End move between headings", all(k in js for k in ('"ArrowDown"', '"ArrowUp"', '"Home"', '"End"')))
css = open(os.path.join(ROOT, "static", "css", "dashboard_v2.css"), encoding="utf-8").read()
check("open heading is deep ocean with white words", ".pa-item.is-open:not(#qm-none) > .pa-h .pa-btn { background: var(--qm-ocean, #0C2D52); color: #FFFFFF; }" in css)
check("the open box scrolls inside", ".pa-body { padding: 12px 14px 14px; border-top: 1px solid var(--v-grey-light); overflow-y: auto;" in css)
check("below 1100 px the column is a bottom sheet above the timeline bar", "@media (max-width: 1099.98px)" in css
      and "bottom: var(--qm-dock-h, 88px); z-index: 140;" in css)

print("3. Under the board: only Send (owner 27 Dec 2026); reports from the Private account")
check("no Report a concern button under any board", 'bd-report-btn' not in page)
check("one Send control per board: the old Share box is gone", 'class="bd-compose-open"' not in page
      and page.count('class="bd-send-btn"') == page.count('class="bd-compose-bar"') >= 2)
check("Send is deep ocean with white words", "background: linear-gradient(180deg, #14406F 0%, #0C2D52 55%, #082342 100%);" in css
      and "color: #FFFFFF; font: 700 1rem/1 var(--v-font-body)" in css)
bjs = open(os.path.join(ROOT, "static", "js", "board.js"), encoding="utf-8").read()
check("Send opens the compose window and shows the price for a paid post",
      'sendBtn.addEventListener("click", function () { if (lastView) openComposeModal(lastView, level, load); });' in bjs
      and 'T("board.send_price", "Send · {price}"' in bjs)
check("the board is fitted above the timeline bar", "function fitBoards()" in js and "window.innerHeight - top - dockH" in js)
rep = page[page.index('id="pv-panel-reports"'):page.index('id="pv-panel-removed"')]
check("Private > Reports has Report a concern, opening the report form", 'id="pv-report-new"' in rep
      and 'pvReportNew.addEventListener("click", openReportSubmit)' in bjs and 'id="report-new-modal"' in page)
check("each post keeps its own Report / Block", "Report / Block (P0-2)" in bjs)

print("4. Words in every language")
for lang in ("en", "hi", "bn", "as", "gu", "kn", "ml", "mr", "or", "pa", "ta", "te", "ur"):
    d = json.load(open(os.path.join(ROOT, "static", "locales", lang, "dash.json"), encoding="utf-8"))
    ok = all(k in d for k in ("dash.pa.council", "dash.pa.announcements", "dash.pa.inbox", "dash.pa.close",
                              "dash.pv.report_new", "dash.compose.send", "dash.compose.send_post"))
    check(f"[{lang}] words present, place name kept", ok and "{place}" in d.get("dash.pa.place_statistics", ""))

print()
if FAILS:
    print(f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("All Public heading checks passed.")
