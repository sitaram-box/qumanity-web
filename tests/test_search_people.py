"""Dashboard search, people (2026-12-04, Search plan step 3): people are found by name only in
the searcher's Family, Friends and Second degree circles; anyone by exact Public ID or Account ID;
a hidden member by name only by their own Family; /card never shows a hidden member's real name
outside their Family; and the dashboard header carries the search icon.

Standalone script like the other tests here. Run with: python3 tests/test_search_people.py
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
import social_core  # noqa: E402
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
        "name": name_prefix, "gender": "female", "dob": "1990-06-15", "tob": "06:00",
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


def public_id(reg):
    return raw("SELECT public_id_12 FROM users WHERE id = ?", (uid(reg),))[0]


def account_id(reg):
    return raw("SELECT account_id FROM account_ids WHERE user_id = ? AND is_current = 1", (uid(reg),))[0]


NOW = dt.datetime.now(dt.timezone.utc).isoformat()


def group(owner, category, members, name=None):
    gid = raw_exec("INSERT INTO personal_groups (owner_user_id, category, name, created_at) VALUES (?, ?, ?, ?)",
                   (uid(owner), category, name or category.title(), NOW))
    for m in members:
        raw_exec("INSERT INTO personal_group_members (group_id, user_id, status, created_at) VALUES (?, ?, 'approved', ?)",
                 (gid, uid(m), NOW))
    return gid


def people(q, **extra):
    appmod._RATE_LIMIT_HITS.clear()  # these checks run far faster than a person types (10/s limit, step 6)
    res = client.get("/api/search", query_string=dict(q=q, **extra))
    body = res.get_json()
    return res.status_code, body, [p["name"] for p in (body or {}).get("people", [])]


viewer = register("Vikram Viewer", VILLAGE_A)
family = register("Asha Kumari", VILLAGE_B)            # in the viewer's Family group
friend = register("Bharat Singh", VILLAGE_B)           # the viewer is in Bharat's Friends group
second = register("Chandni Seeta", VILLAGE_B)          # in Asha's Friends group: second degree
stranger = register("Asha Stranger", VILLAGE_B)        # nobody's circle
hidden_friend = register("Deepa Hidden", VILLAGE_B)    # viewer's friend, identity hidden
hidden_kin = register("Esha Hidden", VILLAGE_B)        # hidden, and has the viewer in HER Family
cousin = register("Farhan Tree", VILLAGE_B)            # shares a Family Tree unit with the viewer
for r in (hidden_friend, hidden_kin):
    raw_exec("UPDATE users SET hide_identity = 1 WHERE id = ?", (uid(r),))

conn = dbmod.get_db()
social_core.ensure_tables(conn)
conn.close()
group(viewer, "family", [family])
group(friend, "friends", [viewer, hidden_friend])
group(family, "friends", [second])
group(hidden_kin, "family", [viewer])
try:
    import family_core
    conn = dbmod.get_db()
    family_core.ensure_tables(conn)
    conn.close()
    for u in (viewer, cousin):
        raw_exec("INSERT INTO family_group_members (group_id, user_id, status, created_at) VALUES (9001, ?, 'approved', ?)", (uid(u), NOW))
    has_tree = True
except Exception as e:  # noqa: BLE001
    print("  (family tree tables unavailable:", e, ")")
    has_tree = False

logout()
login(viewer["private_code"])

print("Circles")
conn = dbmod.get_db()
c = search_core.circles(conn, uid(viewer))
conn.close()
check("family group member is Family", c.get(uid(family)) == "family")
check("owner of a Friends group I'm in is Friends", c.get(uid(friend)) == "friends")
check("co-member of that Friends group is Friends", c.get(uid(hidden_friend)) == "friends")
check("a Family member's friend is Second degree", c.get(uid(second)) == "second")
check("owner of a Family group I'm in is Family", c.get(uid(hidden_kin)) == "family")
if has_tree:
    check("Family Tree unit member is Family", c.get(uid(cousin)) == "family")
check("stranger is in no circle", uid(stranger) not in c)
check("I am not in my own circles", uid(viewer) not in c)

print("By name")
status, body, names = people("asha")
check("200", status == 200)
check("finds Family 'Asha Kumari'", "Asha Kumari" in names)
check("never finds stranger 'Asha Stranger' by name", "Asha Stranger" not in names)
p = next(x for x in body["people"] if x["name"] == "Asha Kumari")
check("labelled Family circle", p["circle"] == "family" and p["circle_label"] == "Family")
check("carries Public ID, not the Private ID", p["public_id"] == public_id(family) and "private" not in json.dumps(p).lower().replace("private_", "x"))
_, _, names = people("singh")
check("later word matches: 'singh' finds Bharat Singh (Friends)", names == ["Bharat Singh"])
_, body, names = people("chandni")
check("Second degree found by name", names == ["Chandni Seeta"] and body["people"][0]["circle_label"] == "Second degree")
_, _, names = people("sita")
check("sounds-alike: 'sita' finds Chandni Seeta", names == ["Chandni Seeta"])
_, _, names = people("deepa")
check("hidden friend never found by name", names == [])
_, _, names = people("hidden")
check("hidden kin (I'm in her Family) found by name, with real name", "Esha Hidden" in names and "Deepa Hidden" not in names)
_, _, names = people("vikram")
check("you are not a result of your own name search", names == [])
_, _, names = people("a")
check("one letter finds no people", names == [])
_, body, _ = people("asha", kind="places")
check("kind=places returns no people", body["people"] == [])
_, body, names = people("asha", kind="people")
check("kind=people still finds by name", "Asha Kumari" in names and body["groups"] == [])

print("By exact ID (anyone)")
_, body, _ = people(public_id(stranger))
check("stranger found by exact Public ID", len(body["people"]) == 1 and body["people"][0]["name"] == "Asha Stranger")
check("ID match has no circle", "circle" not in body["people"][0] and body["people"][0]["match"] == "id")
_, body, _ = people(public_id(hidden_friend))
hp = body["people"][0]
check("hidden member by Public ID is masked", hp["hidden"] is True and "Deepa" not in hp["name"] and hp["profile_picture_url"] is None)
_, body, _ = people(account_id(stranger))
check("stranger found by Account ID", len(body["people"]) == 1 and body["people"][0]["user_id"] == uid(stranger))

print("Q-Card page masking")
logout()
html = client.get("/card/" + public_id(hidden_friend)).get_data(as_text=True)
check("signed out: hidden member shows 'Private member'", "Private member" in html and "Deepa" not in html)
html = client.get("/card/" + public_id(family)).get_data(as_text=True)
check("signed out: visible member shows their name", "Asha Kumari" in html)
login(viewer["private_code"])
html = client.get("/card/" + public_id(hidden_kin)).get_data(as_text=True)
check("their Family sees the real name", "Esha Hidden" in html)
html = client.get("/card/" + public_id(hidden_friend)).get_data(as_text=True)
check("a friend (not Family) still sees 'Private member'", "Private member" in html and "Deepa" not in html)

print("Dashboard header")
html = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("search icon present", 'id="qs-btn"' in html)
check("search icon sits before the language selector", -1 < html.find('id="qs-btn"') < html.find('data-qm-lang-picker'))
check("search.js and search.css loaded", "js/search.js" in html and "css/search.css" in html)

logout()
os.unlink(_DB_PATH)
try:
    os.unlink(search_core.index_path())
except OSError:
    pass

print()
if FAILS:
    print(f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("ALL PASS")
