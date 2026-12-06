"""Family Tree in the viewer's language (localization Step 7): the kinship names of the owner's
worked example family (tests/test_family_kinship.py) in Hindi, built from the kinship path, so a
Hindi reader gets दादी, साला, भाभी, चचेरा भाई instead of word-by-word English. English stays exactly
as test_family_kinship.py checks it.

Run: python3 tests/test_i18n_family_kinship.py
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



def hi_units(viewer):
    kin = family_kinship.kinship_for(conn, USERS[viewer], "hi")
    return {k: kin.unit_label(gid) for k, gid in U.items()}


def hi_person(viewer, name):
    return family_kinship.kinship_for(conn, USERS[viewer], "hi").person_label(N[name])


print("1. Rohit's family in Hindi")
r = hi_units("Rohit")
eq("own unit", r["rohit"], "मेरा परिवार")
eq("his parents", r["parents"], "मेरे माता-पिता")
eq("wife's parents", r["bhardwaj"], "पत्नी के माता-पिता")
eq("father's parents", r["pgp"], "दादा-दादी")
eq("mother's parents", r["mgp"], "नाना-नानी")
eq("brother's unit", r["mohit"], "मेरे भाई का परिवार")
eq("wife's brother's unit (oblique साले)", r["aman"], "साले का परिवार")
eq("father's brother's unit", r["ramesh"], "चाचा का परिवार")
eq("brother's wife's parents", r["radhap"], "भाई के ससुराल वाले")
eq("unrelated unit has no kinship name", r["stranger"], None)
eq("its first-names fallback", family_kinship.fallback_unit_name(conn, U["stranger"], "hi"), "Stranger और Other का परिवार")
for name, want in (("Pardeep", "पिता"), ("Neelam", "माँ"), ("Sakshi", "पत्नी"), ("Satya", "ससुर"),
                   ("Shakuntala", "सास"), ("PGF", "दादा"), ("MGM", "नानी"), ("SPGF", "पत्नी के दादा"),
                   ("Mohit", "भाई"), ("Radha", "भाभी"), ("Aman", "साला"), ("Kabir", "भतीजा"),
                   ("Ramesh", "चाचा"), ("Geeta", "चाची"), ("Ravi", "चचेरा भाई"), ("Shivanya", "बेटी"),
                   ("Shivank", "बेटा"), ("RF", "भाई के ससुर")):
    eq(name, hi_person("Rohit", name), want)

print("2. Sakshi, Shivank and Pardeep in Hindi")
s = hi_units("Sakshi")
eq("Rohit's parents for Sakshi", s["parents"], "पति के माता-पिता")
eq("Rohit's brother's unit for Sakshi", s["mohit"], "देवर/जेठ का परिवार")
eq("Pardeep for Sakshi", hi_person("Sakshi", "Pardeep"), "ससुर")
eq("Mohit for Sakshi", hi_person("Sakshi", "Mohit"), "देवर/जेठ")
k = hi_units("Shivank")
eq("mother's brother", k["aman"], "मामा का परिवार")
eq("mother's parents", k["bhardwaj"], "नाना-नानी")
eq("great-grandparents, told apart by name", k["pgp"], "परदादा-परदादी (PGF)")
eq("Kabir for Shivank", hi_person("Shivank", "Kabir"), "चचेरा भाई")
eq("Aman for Shivank", hi_person("Shivank", "Aman"), "मामा")
p = hi_units("Pardeep")
eq("Rohit's unit", p["rohit"], "मेरे बेटे का परिवार (Rohit)")
eq("Rohit's wife's parents", p["bhardwaj"], "बेटे के ससुराल वाले (Rohit)")
eq("Shivank for Pardeep", hi_person("Pardeep", "Shivank"), "पोता")
eq("Sakshi for Pardeep", hi_person("Pardeep", "Sakshi"), "बहू")
eq("Satya for Pardeep", hi_person("Pardeep", "Satya"), "समधी")

print("3. English is unchanged, and a request in Hindi gets Hindi")
eq("English kinship_for", family_kinship.kinship_for(conn, USERS["Rohit"], "en").person_label(N["Radha"]), "Sister-in-law")
with appmod.app.test_request_context("/"):
    from flask import g
    g.lang = "hi"
    eq("request language is used", family_core.group_relationship_label(conn, USERS["Rohit"], U["parents"]), "मेरे माता-पिता")
    eq("fallback name in Hindi", family_kinship.fallback_unit_name(conn, U["stranger"]), "Stranger और Other का परिवार")
eq("outside a request: English", family_core.group_relationship_label(conn, USERS["Rohit"], U["parents"]), "My Parents")
conn.close()

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
