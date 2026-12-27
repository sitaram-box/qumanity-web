"""The three dashboard v2 mockup parts added on 26 Dec 2026, after the first build:

1. Support / Neutral / Oppose on post cards. The server still decides who may vote: can_vote is
   false for a member under 18 (owner's age ladder), and with the open-before-vote rule on a first
   vote on a post not yet opened is refused, so the card opens the post first.
2. "Who lives here" in the side panel, from the same (suppressed, rounded) stats answer.
3. "Where members live": a country's states via /api/location/stats/country/<id>?children=state,
   every count through the same small-count suppression ("<5").

Standalone script like the other tests here. Run with: python3 tests/test_dashboard_mockup_parts.py
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ.pop("QM_VEDIC_THEME", None)
os.environ.pop("QM_BOARD_STRICT_OPEN", None)   # strict open-before-vote is on by default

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


def member(name, gender="female"):
    c = appmod.app.test_client()
    r = c.post("/api/auth/register", json={
        "name": name, "gender": gender, "dob": "1990-06-15", "tob": "06:00", "language": "English",
        "email": "", "phone": "", "pin": "12345", "assisted": False,
        "birth_location": {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")},
        "present_location": VILLAGE,
    })
    if r.status_code != 201:
        sys.exit(f"REGISTER FAILED: {r.status_code} {r.get_data(as_text=True)[:300]}")
    return c, r.get_json()["user_id"]


author, _ = member("Post Author")
adult, _ = member("Adult Voter", "male")
teen, teen_id = member("Teen Reader")
conn = dbmod.get_db()
fifteen = (dt.date.today() - dt.timedelta(days=15 * 366)).isoformat()
conn.execute("UPDATE users SET dob = ? WHERE id = ?", (fifteen, teen_id))
conn.commit()
conn.close()

r = author.post("/api/board/post", json={"title": "Water tank cleaning", "content": "Sunday 7 AM, bring a bucket."})
check("the author can post in the village", r.status_code == 201)
post_id = r.get_json()["id"]


def card(client):
    posts = (client.get("/api/board/village").get_json() or {}).get("posts", [])
    return next((p for p in posts if p["id"] == post_id), None)


print("1. Support / Neutral / Oppose on post cards")
a = card(adult)
check("an adult neighbour gets the vote buttons (can_vote)", a and a["can_vote"])
check("with open-before-vote on, the card hides the body until the post is opened", a and a["locked_body"] and a["content"] is None)
r = adult.post("/api/board/vote", json={"post_id": post_id, "value": 1})
check("a vote from the card before opening the post is refused (open first)", r.status_code == 403)
adult.post(f"/api/board/{post_id}/open", json={})
r = adult.post("/api/board/vote", json={"post_id": post_id, "value": 1})
check("after opening, the vote counts", r.status_code == 200)
a = card(adult)
check("then the card shows the vote and lets it be changed from the card", a and a["my_vote"] == 1 and not a["locked_body"])
r = adult.post("/api/board/vote", json={"post_id": post_id, "value": -1})
check("changing a vote from the card needs no new open", r.status_code == 200)
t = card(teen)
check("a member under 18 sees the post but no vote buttons (can_vote false)", t and t["can_vote"] is False)
check("and is never locked out of the body", t and not t["locked_body"])
check("the author gets no vote buttons on their own post", card(author)["can_vote"] is False)
js = open(os.path.join(ROOT, "static", "js", "board.js"), encoding="utf-8").read()
check("board.js: card buttons only when the server says can_vote", 'if (p.status === "active" && p.can_vote)' in js)
check("board.js: a locked post opens for reading instead of voting", "if (p.locked_body) { openReadModal(p, v); return; }" in js)

css = open(os.path.join(ROOT, "static", "css", "dashboard_v2.css"), encoding="utf-8").read()
check("owner 26 Dec: Support green, Neutral yellow, Oppose red (card, read view, popup)",
      ".bd-vp-btn.is-support) { border-color: var(--qm-v2-green)" in css and ".bd-vp-btn.is-neutral) { border-color: #E8A200" in css
      and ".bd-vp-btn.is-oppose) { border-color: var(--qm-v2-red)" in css)
check("owner 26 Dec: black buttons carry bold bright-yellow text (Service Request, Kundali...)",
      ".bd-contact-agent" in css and "color: var(--qm-v2-yellow); font-weight: 700;" in css)
bpage = adult.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("owner 26 Dec: a Live / Frozen switch under the heading bar on both boards, Live first and on",
      bpage.count('class="bd-switch"') == 2 and bpage.count('class="bd-switch-btn is-active" data-bd-view="live"') == 2)
check("the old Frozen posts button at the bottom is gone", 'class="bd-foot"' not in bpage and 'class="bd-toggle"' not in bpage)
check("owner 26 Dec 07:10: no black boxes - the open tab and filled buttons are yellow with red text",
      "--qm-v2-hi-bg: var(--qm-v2-yellow, #F2B705);" in css and "--qm-v2-hi-fg: var(--qm-v2-red, #B3261E);" in css
      and ".qm-panel-tab.is-active :is(.qm-lvl, .qm-lvl-name) { color: var(--qm-v2-hi-fg)" in css)
check("UI/UX pass: red on yellow meets AA (4.9:1) and one read-first reminder per list",
      "--qm-v2-hi-fg: #7B1E1E;" in css and '"bd-feed-hint"' in js and '"bd-card-vote-hint"' not in js)
check("owner 26 Dec 07:35: newest post on top; name ocean blue (27 Dec 21:44; 09:37: header white again)",
      "live.forEach(function (p) { feed.appendChild(" in js and "feed.scrollTop = 0;" in js
      and ".qm-header { background: var(--v-paper)" in css and ".qm-header .qm-dash-brand-name { color: var(--qm-ocean, #0C2D52)" in css)
check("owner 27 Dec (Phase 2, replaces 26 Dec 07:39 yellow): the open bottom tile is paper white on the ocean dock",
      ".qm-bottom-nav-btn.is-active:not(#qm-none) {" in css and "background: #FBFAF6 !important" in css)
print("2. Who lives here and 3. Where members live")
page = adult.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("the side panel has the Who lives here card", 'id="qm-dp-stats-who"' in page and 'data-i18n="dash.v2.who_lives_here"' in page)
check("the Global panel has the Where members live card", 'id="qm-dg-stats-where"' in page and 'data-i18n="dash.v2.where_members_live"' in page)
d = adult.get("/api/location/stats/country/O_AS_IND?basis=present&children=state").get_json()
kids = d.get("children") or []
check("a country can list its states", [k["level"] for k in kids] == ["state"] and kids[0]["id"] == "CS.DL")
check("a state with 1-4 members shows <5, never the number", kids[0]["count"] == "<5")
d1 = adult.get("/api/location/stats/country/O_AS_IND?basis=present&children=1").get_json()
check("children=1 still means the next level (zones)", [k["level"] for k in d1.get("children") or []] == ["zone"])
r = adult.get("/api/location/stats/state/CS.DL?children=country")
check("asking for a level above is refused", r.status_code == 400)
check("children=0 means none", "children" not in adult.get("/api/location/stats/country/O_AS_IND?children=0").get_json())
djs = open(os.path.join(ROOT, "static", "js", "dashboard.js"), encoding="utf-8").read()
check("the map shades <5 without a number", 'isSuppressed(n) ? "#DEDAD1"' in djs)

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("\nAll mockup-part checks passed.")
