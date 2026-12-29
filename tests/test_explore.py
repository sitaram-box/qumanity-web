"""The /explore/<Location ID> page (2026-12-04, Search plan step 2): any place's Collective Board,
read-only, with the breadcrumb, the Public/Global level chain, the statistics sidebar, and the
visitor privacy rules (hidden members as "Private member", counts of 1-4 as "<5").

Standalone script like the other tests here. Run with: python3 tests/test_explore.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import app as appmod  # noqa: E402
import board_core  # noqa: E402
import db as dbmod  # noqa: E402
import search_core  # noqa: E402

VILLAGES = [
    ("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"),
    ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25"),
    ("ES.OR.D.1.1", "ES.OR.D.1", "Puri"),
]
_seed = dbmod.get_db()
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", VILLAGES)
_seed.commit()
search_core.ensure_index(_seed, force=True, background=False)
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()

VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
VILLAGE_B = dict(VILLAGE_A, village={"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"})
_n = [0]


def register(name_prefix, present):
    _n[0] += 1
    birth = {k: present[k] for k in ("continent", "country", "zone", "state")}
    res = client.post("/api/auth/register", json={
        "name": f"{name_prefix} {_n[0]}", "gender": "female", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": present, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def login(private_code):
    res = client.post("/login", json={"private_id": private_code, "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")


def logout():
    client.get("/logout")


def raw(sql, params=()):
    conn = dbmod.get_db()
    row = conn.execute(sql, params).fetchone()
    conn.close()
    return row


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


def uid(reg):
    return raw("SELECT id FROM users WHERE private_id_9digit = ?", (reg["private_code"],))[0]


def explore(location_id):
    res = client.get("/api/explore/" + location_id)
    return res.status_code, res.get_json()


def add_post(author_id, level, group_id, content, status="active", post_kind="member", title=None):
    now = dt.datetime.now(dt.timezone.utc)
    end = now + (dt.timedelta(days=3) if status == "active" else dt.timedelta(days=-1))
    return raw_exec(
        """INSERT INTO board_posts (author_id, level, group_id, group_name, content, title, status, score,
               voting_start, voting_end, chain_json, created_at, post_kind, is_test, is_demo_post)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '[]', ?, ?, ?, 0)""",
        (author_id, level, group_id, group_id, content, title, status, now.isoformat(), end.isoformat(),
         now.isoformat(), post_kind, 1 if post_kind == "test" else 0),
    )


visitor = register("Visitor", VILLAGE_A)       # lives in Rohini Sector 24
resident = register("Resident", VILLAGE_B)     # lives in Rohini Sector 25
hidden = register("Hidden", VILLAGE_B)         # lives in Rohini Sector 25, identity hidden
raw_exec("UPDATE users SET hide_identity = 1 WHERE id = ?", (uid(hidden),))

conn = dbmod.get_db()
board_core.ensure_tables(conn)
board_core.ensure_sub_tables(conn)
conn.close()

p_open = add_post(uid(resident), "village", "CS.DL.3.4.1B", "Fix the street lights", title="Street lights")
p_hidden = add_post(uid(hidden), "village", "CS.DL.3.4.1B", "Clean the pond")
p_frozen = add_post(uid(resident), "village", "CS.DL.3.4.1B", "Plant trees", status="freeze")
raw_exec("INSERT INTO board_comments (post_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
         (p_frozen, uid(hidden), "Count me in", dt.datetime.now(dt.timezone.utc).isoformat()))
p_test = add_post(uid(resident), "village", "CS.DL.3.4.1B", "Admin test post", post_kind="test")
add_post(uid(resident), "tehsil", "CS.DL.3.4", "A tehsil post")

print("Signed out")
logout()
res = client.get("/explore/CS.DL.3.4.1B")
check("page redirects to sign-in", res.status_code == 302 and "/login" in res.headers["Location"])
res = client.get("/api/explore/CS.DL.3.4.1B")
check("API redirects to sign-in", res.status_code == 302)

print("A member who does not live there: statistics only, the Board stays closed (owner, 28 Dec 2026)")
login(visitor["private_code"])
status, d = explore("CS.DL.3.4.1B")
check("200 with the place and its statistics", status == 200 and d["place"]["id"] == "CS.DL.3.4.1B" and "total_humans" in d["stats"])
check("no Board for an outsider at village level", d["board"] is None and d["access"]["mode"] == "none")
check("village is closed to outsiders, nothing to buy", d["access"]["closed"] == "closed_level" and d["access"]["plans"] is None)
check("no post text leaks", "Fix the street lights" not in json.dumps(d) and "Clean the pond" not in json.dumps(d))
check("header count rounded", d["summary"]["members"] == "<5")

# The visitor checks below read the Board as staff (the Back Office Location Explorer embeds this
# page): the visitor privacy rules still apply to anyone who does not live there.
os.environ["QM_ADMIN_PRIVATE_IDS"] = visitor["private_code"]
print("Staff opens another village")
posts_before = raw("SELECT COUNT(*) FROM board_posts")[0]
votes_before = raw("SELECT COUNT(*) FROM board_votes")[0]
status, d = explore("CS.DL.3.4.1B")
check("staff reads the Board", d["access"]["mode"] == "staff")
check("200", status == 200)
check("place is the village", d["place"] == {"id": "CS.DL.3.4.1B", "level": "village", "name": "Rohini Sector 25", "label": "Village"})
check("not a resident", d["resident"] is False)
check("Public tab first", d["tab"] == "public")
crumbs = [(c["level"], c["id"]) for c in d["breadcrumb"]]
check("breadcrumb runs Earth to the village", crumbs == [
    ("earth", "EARTH"), ("continent", "O_AS"), ("country", "O_AS_IND"), ("zone", "IND/CS"), ("state", "CS.DL"),
    ("district", "CS.DL.3"), ("tehsil", "CS.DL.3.4"), ("village", "CS.DL.3.4.1B")])
b = d["board"]
check("board is read-only", b["readonly"] and not b["can_post"] and not b["can_pay_post"])
check("no post can be voted, commented, edited or deleted",
      all(not (p["can_vote"] or p["can_comment"] or p["can_edit"] or p["can_delete"]) for p in b["posts"]))
check("no 'be the first' prompt for a visitor", b["empty_prompt"] is None)
check("no stars list", "stars" not in b)
check("member count 2 shows as <5", b["members"] == "<5")
by_id = {p["id"]: p for p in b["posts"]}
check("open post shown with real author", by_id[p_open]["author"].startswith("Resident") and by_id[p_open]["author_public_id"])
hp = by_id[p_hidden]
check("hidden author is 'Private member'", hp["author"] == "Private member" and hp.get("author_private") is True)
check("hidden author has no Public ID, photo, gender or user id",
      hp["author_public_id"] is None and hp["author_profile_picture_url"] is None and hp["author_gender"] is None and hp["author_id"] is None)
hc = by_id[p_frozen]["comments"][0]
check("hidden commenter is 'Private member'", hc["who"] == "Private member" and hc["user_id"] is None and hc.get("private") is True)
check("hidden member's name appears nowhere in the answer", "Hidden " not in json.dumps(d))
check("an active test post stays hidden from a visitor", p_test not in by_id)
check("other levels' posts not mixed in", all(p["content"] != "A tehsil post" for p in b["posts"]))
check("stats total 2 shows as <5", d["stats"]["total_humans"] == "<5")
check("stats gender count shows as <5", d["stats"]["gender"]["female"] == "<5")
check("stats leave out the wallet sum", "qoins_wallet_balance" not in d["stats"])
check("stats leave out karma for a place under 5", "karma_total" not in d["stats"])
check("viewing wrote no posts or votes",
      raw("SELECT COUNT(*) FROM board_posts")[0] == posts_before and raw("SELECT COUNT(*) FROM board_votes")[0] == votes_before)

print("Voting is still refused for a visitor")
res = client.post("/api/board/vote", json={"post_id": p_open, "value": 1})
check("vote on another village refused", res.status_code == 403)
check("no vote stored", raw("SELECT COUNT(*) FROM board_votes WHERE post_id = ?", (p_open,))[0] == 0)

print("Empty village: no Founder seed from a visit")
status, d = explore("ES.OR.D.1.1")
check("Puri village opens", status == 200 and d["place"]["name"] == "Puri")
check("no post was seeded", raw("SELECT COUNT(*) FROM board_posts WHERE group_id = 'ES.OR.D.1.1'")[0] == 0)
check("stats total is a true 0", d["stats"]["total_humans"] == 0)
check("member count is a true 0", d["board"]["members"] == 0)

print("Other levels")
status, d = explore("IND/CS")
check("zone id with a slash opens", status == 200 and d["place"]["level"] == "zone" and d["tab"] == "public")
check("visitor lives in this zone", d["resident"] is True)
status, d = explore("O_AS_IND")
check("country opens on the Global tab", status == 200 and d["tab"] == "global")
check("country breadcrumb", [c["id"] for c in d["breadcrumb"]] == ["EARTH", "O_AS", "O_AS_IND"])
status, d = explore("EARTH")
check("Earth opens, everyone is a resident", status == 200 and d["place"]["level"] == "earth" and d["resident"] is True)
check("Earth breadcrumb is Earth alone", [c["id"] for c in d["breadcrumb"]] == ["EARTH"])
check("Earth stats are suppressed too", d["stats"]["total_humans"] == "<5")
status, d = explore("NO.SUCH.PLACE")
check("unknown Location ID is a 404", status == 404 and "NO.SUCH.PLACE" in d["error"])

print("Pages")
res = client.get("/explore/CS.DL.3.4.1B")
html = res.get_data(as_text=True)
check("page renders", res.status_code == 200 and 'data-location-id="CS.DL.3.4.1B"' in html and "Rohini Sector 25" in html)
check("page has no compose or vote controls", "bd-compose" not in html and "bd-vote" not in html)
res = client.get("/explore/cs.dl.3.4.1b")
check("lower-case id redirects to the stored id", res.status_code == 302 and res.headers["Location"].endswith("/explore/CS.DL.3.4.1B"))
res = client.get("/explore")
check("/explore opens your own village", res.status_code == 302 and res.headers["Location"].endswith("/explore/CS.DL.3.4.1A"))

print("Resident of the village")
os.environ.pop("QM_ADMIN_PRIVATE_IDS", None)
logout()
login(resident["private_code"])
status, d = explore("CS.DL.3.4.1B")
check("resident flag", d["resident"] is True)
check("resident sees the exact member count", d["board"]["members"] == 2)
check("still read-only for a resident", not d["board"]["can_post"] and all(not p["can_vote"] for p in d["board"]["posts"]))
check("statistics keep the <5 rule for a resident too", d["stats"]["total_humans"] == "<5")

logout()
os.unlink(_DB_PATH)
for extra in (search_core.index_path(),):
    try:
        os.unlink(extra)
    except OSError:
        pass

print()
if FAILS:
    print(f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("ALL PASS")
