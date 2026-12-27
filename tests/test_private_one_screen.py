"""UI/UX Phase 2 (owner approved 27 Dec 2026): the Private account on one screen.

Checks the profile column (photo, Public ID with Copy, Karma and Qoins boxes, the box says "Karma"),
the tabs (Identity, Q-Mail, Locations, Reports, Removed, Settings; Admin only for the Admin),
Election history and Recent Activities gone, and Delete on removed posts: the post leaves the
member's list at once, stays sealed for 180 days, then purge_discarded() wipes it.
Run: python3 tests/test_private_one_screen.py
"""
import datetime as dt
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


import app as appmod  # noqa: E402
import board_core  # noqa: E402

_c = appmod.get_db()
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_c.commit()
_c.close()
_loc = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
        "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
        "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
        "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}}


def member(name):
    r = appmod.app.test_client().post("/api/auth/register", json={
        "name": name, "gender": "female", "dob": "1990-06-15", "tob": "06:00", "language": "English",
        "email": "", "phone": "", "pin": "12345", "assisted": False, "present_location": _loc,
        "birth_location": {k: _loc[k] for k in ("continent", "country", "zone", "state")}})
    c = appmod.app.test_client()
    c.post("/login", json={"private_id": r.get_json()["private_code"], "pin": "12345"})
    return c, r.get_json()


asha, _ = member("Asha Verma")
ravi, _ = member("Ravi Kumar")
page = asha.get("/dashboard", follow_redirects=True).get_data(as_text=True)
priv = page[page.index('id="qm-dash-private"'):page.index('{% macro') if '{% macro' in page else page.index('id="qm-dash-public"')]

print("1. One screen: the member on the left, tabs on the right")
check("profile column and tab area", 'class="pv-layout"' in priv and 'class="pv-me"' in priv and 'class="pv-tablist" role="tablist"' in priv)
tabs = re.findall(r'data-pv-tab="(\w+)"', priv)
check("tabs in order, no Admin for a member", tabs == ["identity", "qmail", "locations", "reports", "removed", "settings"])
check("every tab controls its own panel", all(f'id="pv-panel-{t}"' in priv and f'aria-controls="pv-panel-{t}"' in priv for t in tabs))
me = priv[priv.index('class="pv-me"'):priv.index('class="pv-tabs"')]
check("Public ID with Copy, Karma and Qoins in the profile column",
      'id="pv-search-code"' in me and 'id="pv-pid-copy"' in me and 'id="qm-karma-card"' in me and 'id="qm-wallet-card"' in me)
check('the box says "Karma", not "Your Karma"', "dash.qm_karma_card.your" not in page)
check("Election history and Recent Activities are not shown", 'id="election-history-card"' not in page and 'data-i18n="activities"' not in page)
check("the Removed list is always there, with an empty line and the 180-day note",
      'id="removed-card">' in priv and 'id="removed-empty"' in priv and "dash.removed.delete_note" in priv)
check("admin tools are absent for a member", 'id="qm-testcycle-card"' not in page and 'id="qm-memberexport-card"' not in page)
check("the tabs script is loaded", "js/pv_tabs.js" in page)
src = open(os.path.join(ROOT, "templates", "dashboard.html"), encoding="utf-8").read()
check("the Admin tab exists for the Admin only", '{% if is_admin %}' in src and 'data-pv-tab="admin"' in src
      and src.index('{% if is_admin %}', src.index('class="pv-tablist"')) < src.index('data-pv-tab="admin"'))
css = open(os.path.join(ROOT, "static", "css", "dashboard_v2.css"), encoding="utf-8").read()
check("big cover photo (136 px) and panels that scroll in their own box",
      "width: 136px; height: 136px" in css and "background-size: cover" in css and ".pv-panels { flex: 1 1 auto; min-height: 0; overflow-y: auto;" in css)

print("2. Delete on removed posts")
c = appmod.get_db()
board_core.ensure_tables(c)
uid = c.execute("SELECT id FROM users WHERE name = 'Asha Verma'").fetchone()[0]
other = c.execute("SELECT id FROM users WHERE name = 'Ravi Kumar'").fetchone()[0]


def returned(author, text):
    cur = c.execute("""INSERT INTO board_posts (author_id, level, group_id, content, status, score, voting_start, voting_end, chain_json, created_at)
                       VALUES (?, 'village', 'CS.DL.3.4.1A', ?, 'returned_to_author', -1, '2026-12-01T00:00:00Z', '2026-12-02T00:00:00Z', '{}', '2026-12-01T00:00:00Z')""",
                    (author, text))
    c.commit()
    return cur.lastrowid


p1, p2 = returned(uid, "First returned post"), returned(uid, "Second returned post")
p3 = returned(other, "Someone else's post")
lst = asha.get("/api/board/removed").get_json()["posts"]
check("both returned posts are listed", {p["id"] for p in lst} == {p1, p2})
check("another member cannot delete my post", ravi.post(f"/api/board/{p1}/discard", json={}).status_code == 404)
check("I cannot delete someone else's post", asha.post(f"/api/board/{p3}/discard", json={}).status_code == 404)
r = asha.post(f"/api/board/{p1}/discard", json={})
check("delete answers ok", r.status_code == 200 and r.get_json().get("status") == "ok")
lst = asha.get("/api/board/removed").get_json()["posts"]
check("the deleted post leaves my list at once", [p["id"] for p in lst] == [p2])
row = c.execute("SELECT content, discarded_at FROM board_posts WHERE id = ?", (p1,)).fetchone()
check("the row is kept, sealed, with the time it was deleted", row and row["content"] == "First returned post" and row["discarded_at"])
check("deleting twice is refused", asha.post(f"/api/board/{p1}/discard", json={}).status_code == 404)
check("the second returned post can be deleted too", asha.post(f"/api/board/{p2}/discard", json={}).status_code == 200)
now = dt.datetime.now(dt.timezone.utc)
check("nothing is wiped before 180 days", board_core.purge_discarded(c, now + dt.timedelta(days=179)) == 0
      and c.execute("SELECT COUNT(*) FROM board_posts WHERE id IN (?, ?)", (p1, p2)).fetchone()[0] == 2)
check("after 180 days both are wiped, the other member's post stays",
      board_core.purge_discarded(c, now + dt.timedelta(days=181)) == 2
      and c.execute("SELECT COUNT(*) FROM board_posts WHERE id IN (?, ?)", (p1, p2)).fetchone()[0] == 0
      and c.execute("SELECT COUNT(*) FROM board_posts WHERE id = ?", (p3,)).fetchone()[0] == 1)
c.execute("UPDATE board_posts SET status = 'active' WHERE id = ?", (p3,))
c.commit()
check("an active post is never deleted by discard", ravi.post(f"/api/board/{p3}/discard", json={}).status_code == 404)
c.close()

print("3. Words in every language")
import json  # noqa: E402
for lang in ("en", "hi", "or", "ur"):
    words = {}
    for area in ("dash", "board", "common"):
        words.update(json.load(open(os.path.join(ROOT, "static", "locales", lang, f"{area}.json"), encoding="utf-8")))
    check(f"[{lang}] tab names, Delete and the 180-day note", all(k in words for k in (
        "dash.pv.reports", "dash.pv.removed", "dash.pv.admin", "dash.pv.copy", "dash.pv.copied",
        "dash.removed.delete", "dash.removed.delete_confirm", "dash.removed.delete_note", "dash.removed.none")))

print()
if FAILS:
    print(f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("All Private one-screen checks passed.")
