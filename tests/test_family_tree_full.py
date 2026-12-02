"""The Full Tree (2026-12-02, Family Tree overhaul Step 3): GET /api/family/tree/full returns
every unit and person the viewer's kinship walk reaches, with generation, lane and edges, and the
read-only visibility rule lets a viewer open (Focus mode) any unit the walk reaches -- with
hide_identity masking for people they share no unit with.

Same family as tests/test_family_kinship.py:

  Paternal grandparents  PGF+PGM  -> children Pardeep, Ramesh
  Maternal grandparents  MGF+MGM  -> child Neelam
  Pardeep+Neelam                  -> children Rohit, Mohit
  Ramesh+Geeta                    -> child Ravi
  Rohit+Sakshi                    -> children Shivanya, Shivank
  Mohit+Radha                     -> child Kabir         (Radha's parents: RF+RM)
  Satya+Shakuntala (Bhardwaj)     -> children Sakshi, Aman   (Satya's parents: SPGF+SPGM)
  Aman+Pooja
  Stranger+Other                  -> nobody here is related to them

Satya has a claimed account with hide_identity set.

Run: python3 tests/test_family_tree_full.py
"""
from __future__ import annotations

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
import chat_core  # noqa: E402
import db as dbmod  # noqa: E402
import family_core  # noqa: E402
import family_kinship  # noqa: E402

_seed = dbmod.get_db()
_seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def eq(label, got, want):
    check(f"{label}: {got!r}" + ("" if got == want else f" (want {want!r})"), got == want)


client = appmod.app.test_client()
VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}


def register(name, gender):
    res = client.post("/api/auth/register", json={
        "name": name, "gender": gender, "dob": "1990-06-15", "tob": "06:00", "language": "English",
        "email": "", "phone": "", "pin": "12345", "assisted": False, "present_location": VILLAGE_A,
        "birth_location": {k: VILLAGE_A[k] for k in ("continent", "country", "zone", "state")},
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:300]}")
    return res.get_json()["user_id"]


USERS = {name: register(f"{name} Kin", g) for name, g in (
    ("Rohit", "male"), ("Sakshi", "female"), ("Pardeep", "male"), ("Shivank", "male"), ("Mohit", "male"),
    ("Satya", "male"),
)}
# Satya hides his identity (users.hide_identity, like the Founder's own account).
_c = dbmod.get_db()
_c.execute("UPDATE users SET hide_identity = 1 WHERE id = ?", (USERS["Satya"],))
_c.commit()
_c.close()
NO_NODE_USER = register("Nobody Kin", "female")

conn = dbmod.get_db()
family_core.ensure_tables(conn)
N = {}
GENDER = {
    "PGF": "male", "PGM": "female", "MGF": "male", "MGM": "female", "Pardeep": "male", "Neelam": "female",
    "Ramesh": "male", "Geeta": "female", "Ravi": "male", "Rohit": "male", "Sakshi": "female",
    "Mohit": "male", "Radha": "female", "Kabir": "male", "RF": "male", "RM": "female",
    "Shivanya": "female", "Shivank": "male", "Satya": "male", "Shakuntala": "female", "Aman": "male",
    "Pooja": "female", "SPGF": "male", "SPGM": "female", "Stranger": "male", "Other": "female",
}
for name, gender in GENDER.items():
    cur = conn.execute(
        "INSERT INTO family_nodes (claimed_user_id, created_by_user_id, display_name, gender, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, '2026-01-01T00:00:00+00:00')",
        (USERS.get(name), USERS["Rohit"], f"{name} Kin", gender, "claimed" if name in USERS else "empty"),
    )
    N[name] = cur.lastrowid

U = {}
_clock = [0]


def unit(key, husband, wife, children=(), hpg=None, wpg=None):
    cur = conn.execute(
        "INSERT INTO family_groups (name, created_by_user_id, kind, husband_node_id, wife_node_id, "
        "husband_parent_group_id, wife_parent_group_id, marriage_status, created_at) "
        "VALUES (?, ?, 'unit', ?, ?, ?, ?, 'active', '2026-01-01T00:00:00+00:00')",
        (f"STORED-{key} Family", USERS["Rohit"], N[husband], N[wife], U.get(hpg), U.get(wpg)),
    )
    U[key] = cur.lastrowid
    for name in (husband, wife) + tuple(children):
        _clock[0] += 1
        conn.execute("INSERT INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
                     (U[key], N[name], USERS["Rohit"], f"2026-01-01T00:00:{_clock[0]:02d}+00:00"))


# Oldest generation first, so every child's birth unit is added before its own marriage.
unit("pgp", "PGF", "PGM", ("Pardeep", "Ramesh"))
unit("mgp", "MGF", "MGM", ("Neelam",))
unit("spgp", "SPGF", "SPGM", ("Satya",))
unit("radhap", "RF", "RM", ("Radha",))
unit("parents", "Pardeep", "Neelam", ("Rohit", "Mohit"), hpg="pgp", wpg="mgp")
unit("ramesh", "Ramesh", "Geeta", ("Ravi",), hpg="pgp")
unit("bhardwaj", "Satya", "Shakuntala", ("Sakshi", "Aman"), hpg="spgp")
unit("rohit", "Rohit", "Sakshi", ("Shivanya", "Shivank"), hpg="parents", wpg="bhardwaj")
unit("mohit", "Mohit", "Radha", ("Kabir",), hpg="parents", wpg="radhap")
unit("aman", "Aman", "Pooja", (), hpg="bhardwaj")
unit("stranger", "Stranger", "Other")
for name in ("Rohit", "Sakshi", "Pardeep", "Shivank", "Mohit"):
    conn.execute("INSERT OR IGNORE INTO family_group_members (group_id, user_id, status, is_admin, created_at) "
                 "VALUES (?, ?, 'approved', 0, '2026-01-01')", (U["rohit"], USERS[name]))
conn.commit()




def login(name):
    with client.session_transaction() as sess:
        sess["user_id"] = USERS[name]


def full(name):
    login(name)
    res = client.get("/api/family/tree/full")
    assert res.status_code == 200, res.get_data(as_text=True)[:300]
    return res.get_json()


GID = {gid: key for key, gid in U.items()}
NID = {nid: name for name, nid in N.items()}


def by_key(tree):
    return {GID[u["group_id"]]: u for u in tree["units"]}


def people_by_name(tree):
    return {NID[p["id"]]: p for p in tree["people"]}


def edge_set(tree):
    return {(GID[e["from"]], GID[e["to"]] if e["kind"] == "unit" else NID[e["to"]], e.get("side")) for e in tree["edges"]}


print("=" * 70)
print("1. Rohit's full tree: grandparents on both sides, in-laws, uncles")
print("=" * 70)
t = full("Rohit")
u = by_key(t)
eq("centre is Rohit's own unit", GID.get(t["center_group_id"]), "rohit")
eq("viewer node", NID.get(t["viewer_node_id"]), "Rohit")
eq("units in the tree", sorted(u), sorted(["pgp", "mgp", "spgp", "radhap", "parents", "ramesh", "bhardwaj", "rohit", "mohit", "aman"]))
check("the unrelated Stranger unit is not in the tree", "stranger" not in u)
for key, gen, lane, name in (
    ("rohit", 0, "self", "My Family"),
    ("parents", 1, "self", "My Parents"),
    ("pgp", 2, "paternal", "Paternal Grandparents"),
    ("mgp", 2, "maternal", "Maternal Grandparents"),
    ("ramesh", 1, "paternal", "Paternal Uncle's Family"),
    ("bhardwaj", 1, "spouse", "Wife's Parents"),
    ("spgp", 2, "spouse", "Wife's Paternal Grandparents"),
    ("mohit", 0, "self", "My Brother's Family"),
    ("aman", 0, "spouse", "Brother-in-law's Family"),
    ("radhap", 1, "self", "Brother's In-laws"),
):
    eq(f"{key}: generation", u[key]["generation"], gen)
    eq(f"{key}: lane", u[key]["lane"], lane)
    eq(f"{key}: name", u[key]["name"], name)
eq("Rohit is a member of his own unit only", sorted(k for k, x in u.items() if x["is_member"]), ["rohit"])
check("nobody is admin of a unit they aren't a member of", all(not x["is_admin"] for x in u.values() if not x["is_member"]))

e = edge_set(t)
for want in (("pgp", "parents", "husband"), ("mgp", "parents", "wife"), ("parents", "rohit", "husband"),
             ("bhardwaj", "rohit", "wife"), ("spgp", "bhardwaj", "husband"), ("pgp", "ramesh", "husband"),
             ("parents", "mohit", "husband"), ("radhap", "mohit", "wife"), ("bhardwaj", "aman", "husband")):
    check(f"edge {want[0]} -> {want[1]} ({want[2]})", want in e)
eq("parents' parent_group_ids", {k: GID[v] for k, v in u["parents"]["parent_group_ids"].items()}, {"husband": "pgp", "wife": "mgp"})
eq("grandparents have no known parents", u["pgp"]["has_parents"], {"husband": False, "wife": False})

p = people_by_name(t)
eq("unmarried people in the tree", sorted(p), sorted(["Shivanya", "Shivank", "Ravi", "Kabir"]))
check("married people are drawn in their own unit, not as a loose card", not ({"Rohit", "Mohit", "Pardeep", "Sakshi", "Aman"} & set(p)))
eq("Shivank: generation", p["Shivank"]["generation"], -1)
eq("Shivank: parent unit", GID[p["Shivank"]["parent_group_id"]], "rohit")
eq("Shivank: label", p["Shivank"]["relationship_to_viewer"], "Son")
eq("Ravi: generation / lane", (p["Ravi"]["generation"], p["Ravi"]["lane"]), (0, "paternal"))
eq("Ravi: label", p["Ravi"]["relationship_to_viewer"], "Paternal Cousin")
eq("Kabir: generation", p["Kabir"]["generation"], -1)
want_order = [NID[n] for n in family_core._sort_people_by_birth(conn, [N["Shivanya"], N["Shivank"]])]
eq("siblings are indexed in _sort_people_by_birth() order", sorted(["Shivanya", "Shivank"], key=lambda n: p[n]["sibling_index"]), want_order)
check("edge rohit -> Shivank", ("rohit", "Shivank", None) in e)
orders = {(GID[x["from"]], GID[x["to"]]): x.get("order") for x in t["edges"] if x["kind"] == "unit"}
check("married children's unit edges carry a birth order (parents -> rohit, mohit)",
      sorted([orders[("parents", "rohit")], orders[("parents", "mohit")]]) == [0, 1])

print()
print("=" * 70)
print("2. Public ID on every claimed person; hide_identity masking")
print("=" * 70)
pid = conn.execute("SELECT public_id_12, account_id FROM users WHERE id = ?", (USERS["Pardeep"],)).fetchone()
eq("Pardeep's card carries his Q-Card Public ID", u["parents"]["husband"]["public_id"], pid["public_id_12"])
eq("an unclaimed person has no Public ID", u["parents"]["wife"]["public_id"], None)
satya = conn.execute("SELECT account_id FROM users WHERE id = ?", (USERS["Satya"],)).fetchone()["account_id"]
sh = u["bhardwaj"]["husband"]
check("Satya (hidden) is masked for Rohit, who shares no unit with him", sh["masked"])
eq("masked name is his Account ID", sh["name"], satya)
check("masked: no picture, no Public ID", sh["profile_picture_url"] is None and sh["public_id"] is None)
eq("masked person still gets a relationship label", sh["relationship_to_viewer"], "Father-in-law")
conn.execute("INSERT INTO family_group_members (group_id, user_id, status, is_admin, created_at) VALUES (?, ?, 'approved', 0, '2026-01-01')",
             (U["bhardwaj"], USERS["Sakshi"]))
conn.commit()
sh2 = by_key(full("Sakshi"))["bhardwaj"]["husband"]
check("Satya is NOT masked for Sakshi, who shares his unit", not sh2["masked"] and sh2["name"] == "Satya Kin")
check("an unhidden person is never masked", not u["parents"]["husband"]["masked"])

print()
print("=" * 70)
print("3. Shivank (unmarried): centred on his parents' unit, four generations")
print("=" * 70)
k = full("Shivank")
ku = by_key(k)
eq("centre is his birth unit", GID.get(k["center_group_id"]), "rohit")
kp = people_by_name(k)
check("Shivank himself is a person card, is_viewer", kp["Shivank"]["is_viewer"] and kp["Shivank"]["generation"] == 0)
eq("great-grandparents are generation 3, paternal", (ku["pgp"]["generation"], ku["pgp"]["lane"]), (3, "paternal"))
eq("mother's grandparents are generation 3, maternal", (ku["spgp"]["generation"], ku["spgp"]["lane"]), (3, "maternal"))
eq("mother's parents: maternal side", (ku["bhardwaj"]["generation"], ku["bhardwaj"]["lane"], ku["bhardwaj"]["name"]), (2, "maternal", "Maternal Grandparents"))

print()
print("=" * 70)
print("4. Focus mode visibility, 404s, query cost")
print("=" * 70)
login("Rohit")
res = client.get(f"/api/family/node/{U['pgp']}/neighborhood")
check("Rohit can open his grandparents' unit (read-only)", res.status_code == 200 and res.get_json()["is_member"] is False)
check("read-only Focus view is never admin", res.status_code == 200 and res.get_json()["is_admin"] is False)
res = client.get(f"/api/family/node/{U['rohit']}/neighborhood")
check("his own unit: is_member true", res.status_code == 200 and res.get_json()["is_member"] is True)
res = client.get(f"/api/family/node/{U['stranger']}/neighborhood")
eq("an unrelated unit still 404s", res.status_code, 404)
res = client.get(f"/api/family-groups/{U['pgp']}/members")
check("Members list stays member-only", res.status_code in (403, 404))
res = client.get(f"/api/family-groups/{U['pgp']}/messages")
check("chat stays member-only", res.status_code in (403, 404))
with client.session_transaction() as sess:
    sess["user_id"] = NO_NODE_USER
eq("no family node yet: 404", client.get("/api/family/tree/full").status_code, 404)
client.get("/api/auth/logout")
with client.session_transaction() as sess:
    sess.clear()
check("signed out: refused", client.get("/api/family/tree/full").status_code in (302, 401))

queries = []
conn.set_trace_callback(queries.append)
family_core.full_tree_for_viewer(conn, USERS["Rohit"])
conn.set_trace_callback(None)
check(f"whole tree for Rohit costs {len(queries)} queries (bounded, < 400)", len(queries) < 400)

print()
print("=" * 70)
print("5. Broken birth link: grandparents still named from the parents' unit's own link")
print("=" * 70)
# The production shape (2026-12-02 screenshot): the parents' unit links to the paternal
# grandparents (husband_parent_group_id), but Pardeep's EARLIEST plain membership is some other
# unit -- here his own son's -- so the walk takes that as his birth unit and never reaches PGF/PGM.
conn.execute("INSERT INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, '2025-01-01T00:00:00+00:00')",
             (U["rohit"], N["Pardeep"], USERS["Rohit"]))
conn.commit()
eq("the walk now misreads Pardeep's birth unit", family_core._find_parents_group_for_node(conn, N["Pardeep"]), U["rohit"])
kin = family_kinship.kinship_for(conn, USERS["Rohit"])
eq("grandparents' unit: named from the link, not the founders' names", kin.unit_label(U["pgp"]), "Paternal Grandparents")
eq("grandfather's person label", kin.person_label(N["PGF"]), "Paternal Grandfather")
check("...and flagged as inferred", kin.relation(N["PGF"])["inferred"])
eq("uncle reached down from the inferred grandparents", kin.person_label(N["Ramesh"]), "Paternal Uncle")
eq("uncle's unit", kin.unit_label(U["ramesh"]), "Paternal Uncle's Family")
eq("cousin, linked only by membership, reached by the resumed walk", kin.person_label(N["Ravi"]), "Paternal Cousin")
eq("maternal side unchanged", kin.unit_label(U["mgp"]), "Maternal Grandparents")
eq("parents unchanged", kin.unit_label(U["parents"]), "My Parents")
check("a walked relation is not flagged inferred", not kin.relation(N["Pardeep"])["inferred"])
t5 = full("Rohit")
u5 = by_key(t5)
eq("full tree: grandparents' unit generation / lane / name",
   (u5["pgp"]["generation"], u5["pgp"]["lane"], u5["pgp"]["name"], u5["pgp"]["inferred"]), (2, "paternal", "Paternal Grandparents", True))
e5 = edge_set(t5)
check("full tree: grandparents -> parents edge from the link", ("pgp", "parents", "husband") in e5)
check("full tree: no upside-down edge from the stray membership", ("rohit", "parents", "husband") not in e5)
check("full tree: Pardeep is not drawn as a loose child card", "Pardeep" not in people_by_name(t5))
conn.execute("DELETE FROM family_group_nodes WHERE group_id = ? AND node_id = ?", (U["rohit"], N["Pardeep"]))
conn.commit()

# A unit nothing links to at all still falls back to its founders' first names.
eq("an unlinked, unreached unit keeps the first-names fallback",
   family_core.group_relationship_label(conn, USERS["Rohit"], U["stranger"]), "Stranger and Other's Family")

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
