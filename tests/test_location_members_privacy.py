"""Village member list privacy (P0-4, owner rule 2026-12-24): GET /api/location/members/village/<id>.

  - signed out -> 401, no list;
  - a local viewer (lives in the village, in the same tehsil, or in a listed neighbour village)
    sees names; a hide_identity member is "Private member" with no id, gender or age, except to
    themselves and their own Family; a village of 1-4 members is count "<5" with no list, except
    to its own residents, who still see each other's names;
  - any other signed-in viewer gets the count only, never names.

Standalone script like the other tests here. Run with: python3 tests/test_location_members_privacy.py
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

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402

VILLAGES = [
    ("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"),
    ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25"),
    ("CS.DL.3.4.1C", "CS.DL.3.4", "Small Village"),
    ("CS.DL.3.5.1A", "CS.DL.3.5", "Far Village"),
    ("CS.DL.3.5.1B", "CS.DL.3.5", "Neighbour Village"),
]
_seed = dbmod.get_db()
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", VILLAGES)
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()

BIG = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"},
}
SMALL = dict(BIG, village={"id": "CS.DL.3.4.1C", "name": "Small Village"})
SAME_TEHSIL = dict(BIG, village={"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"})
OTHER_TEHSIL = {"id": "CS.DL.3.5", "name": "Other Tehsil"}
FAR = dict(BIG, tehsil=OTHER_TEHSIL, village={"id": "CS.DL.3.5.1A", "name": "Far Village"})
NEIGHBOUR = dict(BIG, tehsil=OTHER_TEHSIL, village={"id": "CS.DL.3.5.1B", "name": "Neighbour Village"})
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


def login(reg):
    res = client.post("/login", json={"private_id": reg["private_code"], "pin": "12345"})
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


def members(village_id):
    res = client.get("/api/location/members/village/" + village_id)
    return res.status_code, res.get_json()


# Rohini Sector 25 (tehsil CS.DL.3.4): 5 open members + 1 hidden = 6 members.
open_members = [register("Open", BIG) for _ in range(5)]
hidden = register("Hidden", BIG)
raw_exec("UPDATE users SET hide_identity = 1 WHERE id = ?", (uid(hidden),))
hidden_row = raw("SELECT name, account_id FROM users WHERE id = ?", (uid(hidden),))
open_names = {raw("SELECT name FROM users WHERE id = ?", (uid(r),))[0] for r in open_members}
# Small Village (same tehsil): 2 members.
small = [register("Small", SMALL) for _ in range(2)]
# Viewers: same tehsil, same tehsil + the hidden member's Family, another tehsil, a neighbour.
same_tehsil = register("SameTehsil", SAME_TEHSIL)
family_local = register("FamilyLocal", SAME_TEHSIL)
far = register("Far", FAR)
family_far = register("FamilyFar", FAR)
neighbour = register("Neighbour", NEIGHBOUR)
now = dt.datetime.now(dt.timezone.utc).isoformat()
gid = raw_exec("INSERT INTO personal_groups (owner_user_id, category, name, created_at) VALUES (?, 'family', 'Family', ?)",
               (uid(hidden), now))
for fam in (family_local, family_far):
    raw_exec("INSERT INTO personal_group_members (group_id, user_id, status, created_at) VALUES (?, ?, 'approved', ?)",
             (gid, uid(fam), now))

COUNT_ONLY_BIG = {"members": [], "count": 5, "names_shown": False}  # 6 members, rounded to the nearest 5 (owner, 2026-12-26)
LT5 = {"members": [], "count": "<5", "names_shown": False}
PRIVATE = {"id": None, "name": "Private member", "gender": None, "age_category": None, "private": True}


def names_of(body):
    return [m["name"] for m in body["members"]]


def as_viewer(reg):
    logout()
    login(reg)


print("Signed out")
logout()
code, body = members("CS.DL.3.4.1B")
check("signed out -> 401", code == 401)
check("signed out -> no member list", not (body or {}).get("members"))

print("Resident")
as_viewer(open_members[0])
code, body = members("CS.DL.3.4.1B")
check("resident -> 200, names shown, count 6", code == 200 and body["names_shown"] is True and body["count"] == 6)
check("resident sees 6 rows", len(body["members"]) == 6)
check("resident sees every open name", open_names <= set(names_of(body)))
check("resident sees the hidden member as Private member only", body["members"].count(PRIVATE) == 1)
check("resident never sees the hidden name or Account ID",
      hidden_row["name"] not in names_of(body) and hidden_row["account_id"] not in names_of(body))
check("open rows carry gender + age", all(m["gender"] and m["age_category"] for m in body["members"] if not m.get("private")))
code, body = members("CS.DL.3.4.1C")
check("same-tehsil 2-member village -> '<5', no list", code == 200 and body == LT5)

print("Hidden member themselves")
as_viewer(hidden)
code, body = members("CS.DL.3.4.1B")
check("hidden member sees own name, no Private member",
      hidden_row["name"] in names_of(body) and not any(m.get("private") for m in body["members"]))

print("Same tehsil")
as_viewer(same_tehsil)
code, body = members("CS.DL.3.4.1B")
check("same tehsil -> names shown", code == 200 and body["names_shown"] is True and open_names <= set(names_of(body)))
check("same tehsil -> hidden is Private member", body["members"].count(PRIVATE) == 1)

print("Same tehsil, hidden member's Family")
as_viewer(family_local)
code, body = members("CS.DL.3.4.1B")
check("local Family sees the hidden member's name", hidden_row["name"] in names_of(body))

print("Small Village resident")
as_viewer(small[0])
code, body = members("CS.DL.3.4.1C")
check("resident of a 2-member village sees both names (owner, 2026-12-24)",
      code == 200 and body["names_shown"] is True and body["count"] == "<5" and len(body["members"]) == 2)

print("Visitor from another tehsil")
as_viewer(far)
code, body = members("CS.DL.3.4.1B")
check("visitor -> count only, no names", code == 200 and body == COUNT_ONLY_BIG)
code, body = members("CS.DL.3.4.1C")
check("visitor: 2-member village -> '<5'", code == 200 and body == LT5)
code, body = members("CS.DL.9.9.9Z")
check("visitor: empty village -> count 0", code == 200 and body == {"members": [], "count": 0, "names_shown": False})

print("Visitor from another tehsil in the hidden member's Family")
as_viewer(family_far)
code, body = members("CS.DL.3.4.1B")
check("far Family still gets count only", code == 200 and body == COUNT_ONLY_BIG)

print("Neighbour village")
as_viewer(neighbour)
code, body = members("CS.DL.3.4.1B")
check("no neighbours list yet -> count only", code == 200 and body == COUNT_ONLY_BIG)
raw_exec("CREATE TABLE location_neighbours (village_a TEXT, village_b TEXT, added_by INTEGER, added_at TEXT, source TEXT)")
raw_exec("INSERT INTO location_neighbours (village_a, village_b, added_at, source) VALUES ('CS.DL.3.5.1B', 'CS.DL.3.4.1B', ?, 'test')", (now,))
code, body = members("CS.DL.3.4.1B")
check("listed neighbour (either direction) -> names shown", code == 200 and body["names_shown"] is True and open_names <= set(names_of(body)))
code, body = members("CS.DL.3.4.1C")
check("neighbour of one village is not local to another", code == 200 and body == LT5)
logout()
as_viewer(far)
code, body = members("CS.DL.3.4.1B")
check("a village in the neighbour's tehsil that is not listed still gets count only", code == 200 and body == COUNT_ONLY_BIG)
logout()

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASSED")
