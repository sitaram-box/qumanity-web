"""Kinship engine (2026-12-02, Family Tree overhaul Step 2): viewer-relative names for every unit
and person, checked against the owner's own worked example family -- seen from five different
people, since the SAME unit must get a different name from each of them.

The family (built straight into the tables so every relationship is exact):

  Paternal grandparents  PGF+PGM  -> children Pardeep, Ramesh
  Maternal grandparents  MGF+MGM  -> child Neelam
  Pardeep+Neelam                  -> children Rohit, Mohit
  Ramesh+Geeta                    -> child Ravi
  Rohit+Sakshi                    -> children Shivanya, Shivank
  Mohit+Radha                     -> child Kabir         (Radha's parents: RF+RM)
  Satya+Shakuntala (Bhardwaj)     -> children Sakshi, Aman   (Satya's parents: SPGF+SPGM)
  Aman+Pooja
  Stranger+Other                  -> nobody here is related to them

Run: python3 tests/test_family_kinship.py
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
)}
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
for name in USERS:
    conn.execute("INSERT OR IGNORE INTO family_group_members (group_id, user_id, status, is_admin, created_at) "
                 "VALUES (?, ?, 'approved', 0, '2026-01-01')", (U["rohit"], USERS[name]))
conn.commit()


def unit_names(viewer):
    kin = family_kinship.kinship_for(conn, USERS[viewer])
    return {k: family_core.group_relationship_label(conn, USERS[viewer], gid, kin) for k, gid in U.items()}


def person(viewer, name):
    return family_core._relationship_label(conn, USERS[viewer], N[name])


print("=" * 70)
print("1. Rohit's view (the screenshot)")
print("=" * 70)
r = unit_names("Rohit")
eq("own unit", r["rohit"], "My Family")
eq("his parents", r["parents"], "My Parents")
eq("Sakshi's parents (was 'SAAJ-SHAJ-Bhardwaj Family')", r["bhardwaj"], "Wife's Parents")
eq("father's parents", r["pgp"], "Paternal Grandparents")
eq("mother's parents", r["mgp"], "Maternal Grandparents")
eq("wife's grandparents", r["spgp"], "Wife's Paternal Grandparents")
eq("brother's unit", r["mohit"], "My Brother's Family")
eq("wife's brother's unit", r["aman"], "Brother-in-law's Family")
eq("father's brother's unit", r["ramesh"], "Paternal Uncle's Family")
eq("brother's wife's parents", r["radhap"], "Brother's In-laws")
eq("unrelated unit falls back to first names, never the stored code", r["stranger"], "Stranger and Other's Family")
eq("Pardeep", person("Rohit", "Pardeep"), "Father")
eq("Neelam", person("Rohit", "Neelam"), "Mother")
eq("Sakshi", person("Rohit", "Sakshi"), "Wife")
eq("Satya", person("Rohit", "Satya"), "Father-in-law")
eq("Shakuntala", person("Rohit", "Shakuntala"), "Mother-in-law")
eq("PGF", person("Rohit", "PGF"), "Paternal Grandfather")
eq("MGM", person("Rohit", "MGM"), "Maternal Grandmother")
eq("SPGF", person("Rohit", "SPGF"), "Wife's Paternal Grandfather")
eq("Mohit", person("Rohit", "Mohit"), "Brother")
eq("Radha", person("Rohit", "Radha"), "Sister-in-law")
eq("Aman", person("Rohit", "Aman"), "Brother-in-law")
eq("Kabir", person("Rohit", "Kabir"), "Nephew")
eq("Ramesh", person("Rohit", "Ramesh"), "Paternal Uncle")
eq("Geeta", person("Rohit", "Geeta"), "Paternal Uncle's Wife")
eq("Ravi", person("Rohit", "Ravi"), "Paternal Cousin")
eq("Shivanya", person("Rohit", "Shivanya"), "Daughter")
eq("Shivank", person("Rohit", "Shivank"), "Son")
eq("RF", person("Rohit", "RF"), "Brother's Father-in-law")
eq("own node has no label", person("Rohit", "Rohit"), None)
eq("Stranger is not related", person("Rohit", "Stranger"), None)

print()
print("=" * 70)
print("2. Sakshi's view: the same units, named from her side")
print("=" * 70)
s = unit_names("Sakshi")
eq("own unit", s["rohit"], "My Family")
eq("her parents", s["bhardwaj"], "My Parents")
eq("Rohit's parents", s["parents"], "Husband's Parents")
eq("her father's parents", s["spgp"], "Paternal Grandparents")
eq("Rohit's paternal grandparents", s["pgp"], "Husband's Paternal Grandparents")
eq("her brother's unit", s["aman"], "My Brother's Family")
eq("Rohit's brother's unit", s["mohit"], "Brother-in-law's Family")
eq("Pardeep for Sakshi", person("Sakshi", "Pardeep"), "Father-in-law")

print()
print("=" * 70)
print("3. Shivank's view: four generations, and two units with the same label")
print("=" * 70)
k = unit_names("Shivank")
eq("parents' unit", k["rohit"], "My Parents")
eq("father's parents", k["parents"], "Paternal Grandparents")
eq("mother's parents", k["bhardwaj"], "Maternal Grandparents")
eq("great-grandparents via grandfather", k["pgp"], "Paternal Great-Grandparents (PGF)")
eq("great-grandparents via grandmother (same label, told apart by name)", k["mgp"], "Paternal Great-Grandparents (MGF)")
eq("mother's grandparents", k["spgp"], "Maternal Great-Grandparents")
eq("father's brother", k["mohit"], "Paternal Uncle's Family")
eq("mother's brother", k["aman"], "Maternal Uncle's Family")
eq("grandfather's brother", k["ramesh"], "Paternal Great-Uncle's Family")
eq("Kabir", person("Shivank", "Kabir"), "Paternal Cousin")
eq("Shivanya", person("Shivank", "Shivanya"), "Sister")

print()
print("=" * 70)
print("4. Pardeep's view: two sons, so two 'My Son's Family' told apart")
print("=" * 70)
p = unit_names("Pardeep")
eq("own unit", p["parents"], "My Family")
eq("his parents", p["pgp"], "My Parents")
eq("wife's parents", p["mgp"], "Wife's Parents")
eq("Rohit's unit", p["rohit"], "My Son's Family (Rohit)")
eq("Mohit's unit", p["mohit"], "My Son's Family (Mohit)")
eq("his brother's unit", p["ramesh"], "My Brother's Family")
eq("Rohit's wife's parents", p["bhardwaj"], "Son's In-laws (Rohit)")
eq("Mohit's wife's parents", p["radhap"], "Son's In-laws (Mohit)")
eq("Shivank", person("Pardeep", "Shivank"), "Grandson")

print()
print("=" * 70)
print("5. Limits, viewers with no node, and display call sites")
print("=" * 70)
check("MAX_UP / MAX_DOWN are 4 and 3", family_kinship.MAX_UP == 4 and family_kinship.MAX_DOWN == 3)
nobody = family_kinship.kinship_for(conn, NO_NODE_USER)
eq("a viewer with no node gets no person labels", nobody.person_label(N["Rohit"]), None)
eq("...and first-name unit names", family_core.group_relationship_label(conn, NO_NODE_USER, U["parents"]), "Pardeep and Neelam's Family")

groups = {g["id"]: g["name"] for g in family_core.my_family_groups(conn, USERS["Rohit"])}
eq("my_family_groups() uses the engine", groups.get(U["rohit"]), "My Family")
nbh = family_core.neighborhood_for_group(conn, USERS["Rohit"], U["rohit"])
side_names = {pg["side"]: pg["name"] for pg in nbh["parent_groups"]}
eq("tree card above the husband", side_names.get("husband"), "My Parents")
eq("tree card above the wife (the screenshot bug)", side_names.get("wife"), "Wife's Parents")
eq("Profile Card label on the tree", nbh["wife"]["relationship_to_viewer"], "Wife")
titles = {c["id"]: c["title"] for c in chat_core.list_my_conversations(conn, USERS["Shivank"]) if c["kind"] == "family"}
eq("chat list title is viewer-relative", titles.get(U["rohit"]), "My Parents")
header = family_core.family_messages(conn, USERS["Shivank"], U["rohit"])
eq("chat header is viewer-relative", header["name"], "My Parents")
stored = conn.execute("SELECT name FROM family_groups WHERE id = ?", (U["bhardwaj"],)).fetchone()["name"]
eq("the stored internal name is never rewritten", stored, "STORED-bhardwaj Family")

queries = []
conn.set_trace_callback(queries.append)
family_core.neighborhood_for_group(conn, USERS["Rohit"], U["rohit"])
conn.set_trace_callback(None)
walk = []
conn.set_trace_callback(walk.append)
family_kinship.kinship_for(conn, USERS["Rohit"])
conn.set_trace_callback(None)
check(f"one kinship walk over 26 people stays small ({len(walk)} queries, limit 60)", len(walk) <= 60)
check(f"a whole neighborhood view builds the walk once ({len(queries)} queries, limit 200)", len(queries) <= 200)
conn.close()

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
