"""Universal search (2026-12-03, Location Explorer plan step 1, revised): the derived place index,
results grouped by level, exact / starts-with / word / sounds-the-same / closest-spelling matching
at every level, alternate names from place_alt_names, "Puri, Orissa" qualifiers, nearby places
first, same-name folding, Location ID / Public ID / Account ID detection, the 9-digit Private ID
rule, the Global/Public tabs, and the chain-based scope check that fixes Zone and Country scopes.

Standalone script like the other tests here. Run with: python3 tests/test_search.py
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import account_core  # noqa: E402
import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import provisional_location_core  # noqa: E402
import search_core  # noqa: E402
import staff_core  # noqa: E402

# A small SYNTHETIC districts file and alternate-names seed (tests/fixtures/search/), not the live
# static/data files: geography applies renumber live districts and tehsils, which used to break the
# names and ids below. Countries, zones and states still come from the live world/states files,
# which those applies do not change. Swapped in before the first read of either file.
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "search")
FIXTURE_DISTRICTS = search_core.Path(FIXTURES) / "subcontinent_districts.json"
FIXTURE_ALT_SEED = search_core.Path(FIXTURES) / "place_alt_names_seed.json"
search_core.DISTRICTS_FILE = FIXTURE_DISTRICTS
search_core.ALT_NAMES_SEED_FILE = FIXTURE_ALT_SEED
account_core.SUBCONTINENT_DISTRICTS_FILE = FIXTURE_DISTRICTS
appmod.SUBCONTINENT_DISTRICTS_FILE = FIXTURE_DISTRICTS
provisional_location_core.SUBCONTINENT_DISTRICTS_FILE = FIXTURE_DISTRICTS
FIXTURE_SEED_ROWS = len(__import__("json").loads(FIXTURE_ALT_SEED.read_text(encoding="utf-8"))["names"])

# Villages under Tehsil ids from the synthetic districts fixture.
VILLAGES = [
    ("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"),
    ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25"),
    ("CS.DL.3.4.9", "CS.DL.3.4", "Rampur"),          # in the searcher's own District
    ("NS.HP.2.10.1", "NS.HP.2.10", "Rampur"),
    ("WS.CT.9.4.2", "WS.CT.9.4", "Rampur"),
    ("ES.BH.24.D.3", "ES.BH.24.D", "Rampur"),
    ("ES.OR.D.1.1", "ES.OR.D.1", "Puri"),
    ("ES.OR.14.11.5", "ES.OR.14.11", "Puri"),
    ("NS.UP.8.4.7", "NS.UP.8.4", "Puri"),
    ("NS.PB.1.7.115", "NS.PB.1.7", "Purian Kalan"),
]
_seed = dbmod.get_db()
# Importing app already seeded place_alt_names from the live seed file into this throwaway database
# (app's boot-time index check); start it again from the fixture seed only.
_seed.execute("DELETE FROM place_alt_names")
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", VILLAGES)
_seed.commit()
started = time.time()
search_core.ensure_index(_seed, force=True, background=False)
build_seconds = time.time() - started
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
        "name": f"{name_prefix} {_n[0]}", "gender": "male", "dob": "1990-06-15", "tob": "06:00",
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


def search(**params):
    appmod._RATE_LIMIT_HITS.clear()  # these checks run far faster than a person types (10/s limit, step 6)
    res = client.get("/api/search", query_string=params)
    return res.status_code, res.get_json()


mentor = register("Mentor", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
member = register("Member", VILLAGE_A)
member_b = register("Hidden", VILLAGE_B)
zone_council = register("Zonal", VILLAGE_A)
other_zone_council = register("Northern", VILLAGE_A)
raw_exec("UPDATE users SET hide_identity = 1 WHERE id = ?", (member_b["user_id"],))
b_row = raw("SELECT public_id_12, account_id FROM users WHERE id = ?", (member_b["user_id"],))

today = dt.date.today()
for uid, zone in ((zone_council["user_id"], "IND/CS"), (other_zone_council["user_id"], "IND/NS")):
    cid = raw_exec(
        "INSERT INTO qpunch_councils (location_id, level, term_start, term_end) VALUES (?, 'zone', ?, ?)",
        (zone, (today - dt.timedelta(days=5)).isoformat(), (today + dt.timedelta(days=30)).isoformat()),
    )
    raw_exec("INSERT INTO qpunch_council_members (council_id, user_id, gender, element) VALUES (?, ?, 'male', 'Fire')",
             (cid, uid))

print(f"\nIndex built in {build_seconds:.2f}s")


def group(r, level):
    return next((g for g in r["groups"] if g["level"] == level), None)


def items(r, level):
    g = group(r, level)
    return g["items"] if g else []


def levels(r):
    return [g["level"] for g in r["groups"]]


def first(r):
    return r["groups"][0]["items"][0] if r["groups"] and r["groups"][0]["items"] else {}


print("\n1. Sign-in required")
logout()  # registration signs the newest member in
res = client.get("/api/search?q=puri")
check("signed out -> not served", res.status_code in (302, 401))

login(member["private_code"])

print("\n2. 'puri' (the screenshot's failing search): grouped by level")
code, r = search(q="puri")
check("200 and detected text", code == 200 and r["detected"] == "text")
check("groups: district, tehsil, village (best match first, then bigger place first)",
      levels(r)[:3] == ["district", "tehsil", "village"])
d = items(r, "district")
check("District: Puri ES.OR.D, exact, context 'Odisha, India'",
      d and d[0]["id"] == "ES.OR.D" and d[0]["match"] == "exact" and d[0]["context"] == "Odisha, India")
check("Tehsil: Puri ES.OR.D.1 first, context 'Puri, Odisha'",
      items(r, "tehsil")[0]["id"] == "ES.OR.D.1" and items(r, "tehsil")[0]["context"] == "Puri, Odisha")
check("Mangol Puri is in the Tehsil group as a word match (searcher lives in that District)",
      any(i.get("name") == "Mangol Puri" and i["match"] == "word" for i in items(r, "tehsil"))
      or group(r, "tehsil")["more"])
v = items(r, "village")
check("Village: the 3 villages named Puri fold into one group row", v and v[0]["type"] == "group" and v[0]["count"] == 3)
check("Village: Purian Kalan next, as starts-with", len(v) > 1 and v[1].get("id") == "NS.PB.1.7.115" and v[1]["match"] == "prefix")
check("3 rows per level by default", all(len(g["items"]) <= 3 for g in r["groups"]))

print("\n3. Expanding a group and paging one level")
code, r = search(q="puri", level="village", exact="1")
check("exact=1 lists all 3 villages named Puri, no group rows",
      sorted(i["id"] for i in items(r, "village")) == ["ES.OR.14.11.5", "ES.OR.D.1.1", "NS.UP.8.4.7"]
      and all(i["type"] == "place" for i in items(r, "village")))
check("village context is Tehsil, District, State (a repeated name shown once)", any(i["context"] == "Puri, Odisha" for i in items(r, "village"))
      and any(i["context"] == "Rampur, Bolangir, Odisha" for i in items(r, "village")))
code, r = search(q="puri", level="tehsil", limit=1, offset=1)
check("level=tehsil&limit=1&offset=1 -> the second Tehsil, more=true", len(items(r, "tehsil")) == 1
      and items(r, "tehsil")[0]["id"] != "ES.OR.D.1" and group(r, "tehsil")["more"] is True)

print("\n4. 'rampur': nearby first inside each level")
code, r = search(q="rampur")
v = items(r, "village")
check("Village group starts with the Rampur in the searcher's own District", v and v[0].get("id") == "CS.DL.3.4.9" and v[0]["near"])
check("then the other Rampur villages fold (3)", len(v) > 1 and v[1]["type"] == "group" and v[1]["count"] == 3)
check("District group: Rampur NS.UP.8", items(r, "district")[0]["id"] == "NS.UP.8")
check("Tehsil group: the 5 Rampur Tehsils fold into one row", items(r, "tehsil")[0]["type"] == "group"
      and items(r, "tehsil")[0]["count"] == 5)
code, r = search(q="ramp")
check("'ramp' still puts the nearby village first in its group", items(r, "village")[0].get("id") == "CS.DL.3.4.9")

print("\n5. Sounds-the-same and closest spelling, at every level")
code, r = search(q="poori")
check("'poori' -> Puri District, match 'variant'", first(r).get("id") == "ES.OR.D" and first(r)["match"] == "variant")
check("variant() rules", search_core.variant("Shivapuri") == search_core.variant("shivpuri")
      and search_core.variant("Pury") == "puri" and search_core.variant("Ramapur") == search_core.variant("Rampur"))
code, r = search(q="puri")
check("no sound-alike rows when exact/prefix found 5 or more",
      all(i["match"] != "variant" for g in r["groups"] for i in g["items"]))
for typed, want in (("Odisa", "Odisha"), ("Odissa", "Odisha"), ("Mahrashtra", "Maharashtra"),
                    ("Rajasthn", "Rajasthan"), ("Karanatka", "Karnataka"), ("Telengana", "Telangana")):
    code, r = search(q=typed)
    check(f"'{typed}' -> {want}", first(r).get("name") == want)
code, r = search(q="Purain Kalan")
check("closest spelling reaches villages too: 'Purain Kalan' -> Purian Kalan (typo)",
      first(r).get("id") == "NS.PB.1.7.115" and first(r)["match"] in ("typo", "variant"))
check("edit_distance counts a swap as one slip", search_core.edit_distance("karanatka", "karnataka") <= 2
      and search_core.edit_distance("ab", "ba") == 1)

print("\n5b. Alternate names come from place_alt_names (data, not code)")
for typed in ("Orissa", "orisa", "Orrisa"):
    code, r = search(q=typed)
    check(f"'{typed}' -> Odisha State, reached through 'Orissa'", first(r).get("id") == "ES.OR"
          and first(r).get("via", {}).get("name") == "Orissa")
code, r = search(q="orissa")
check("'orissa' is an exact hit", first(r)["match"] == "exact")
code, r = search(q="bombay")
names = {i.get("name") for g in r["groups"] for i in g["items"]}
check("'bombay' -> Maharashtra (state) and Mumbai districts", "Maharashtra" in names
      and any(n and n.startswith("Mumbai") for n in names))
code, r = search(q="gurugram")
check("'gurugram' -> Gurgaon (our data uses the older name)", first(r).get("name") == "Gurgaon")
code, r = search(q="UP")
check("'UP' -> Uttar Pradesh first", first(r).get("name") == "Uttar Pradesh")
conn = dbmod.get_db()
seeded = conn.execute("SELECT COUNT(*) FROM place_alt_names WHERE source = 'seed'").fetchone()[0]
check("the seed file filled place_alt_names (every seed row loaded)", seeded == FIXTURE_SEED_ROWS)
new_id = search_core.add_alt_name(conn, "NS.UP.8", "Zorbaville", "former", added_by=mentor["user_id"])
check("add_alt_name: searchable at once, no rebuild",
      first(search_core.search(conn, "Zorbaville", None))["id"] == "NS.UP.8")
for bad, args in (("unknown id", ("ZZ.99", "Foo", "former")), ("own name", ("NS.UP.8", "Rampur", "former")),
                  ("bad kind", ("NS.UP.8", "Foo", "nickname")), ("duplicate", ("NS.UP.8", "Zorbaville", "former"))):
    try:
        search_core.add_alt_name(conn, *args)
        check(f"add_alt_name refuses {bad}", False)
    except ValueError:
        check(f"add_alt_name refuses {bad}", True)
check("remove_alt_name: gone from search at once", search_core.remove_alt_name(conn, new_id)
      and not search_core.search(conn, "Zorbaville", None)["groups"])
search_core.ensure_alt_names(conn)
conn.execute("UPDATE place_alt_names SET removed_at = datetime('now') WHERE name = 'Burma'")
conn.commit()
check("ensure_alt_names does not bring back a removed seed row", search_core.ensure_alt_names(conn) == 0)
conn.close()

print("\n5c. 'Puri, Orissa': each part matched, then intersected")
code, r = search(q="Puri, Orissa")
check("Puri District then Puri Tehsil", levels(r)[:2] == ["district", "tehsil"]
      and items(r, "district")[0]["id"] == "ES.OR.D" and items(r, "tehsil")[0]["id"] == "ES.OR.D.1")
all_ids = [i.get("id") for g in r["groups"] for i in g["items"] if i["type"] == "place"]
check("only places inside Odisha (no Puri village in Uttar Pradesh)",
      all_ids and all(i.startswith("ES.OR") for i in all_ids))
check("Odisha's two Puri villages fold only when 3+, so both show", sorted(i["id"] for i in items(r, "village")
      if i["type"] == "place" and i["name"] == "Puri") == ["ES.OR.14.11.5", "ES.OR.D.1.1"])
check("read_as says 'Orissa' was read as Odisha (State) via its former name",
      r["read_as"] and r["read_as"][0]["places"][0]["id"] == "ES.OR" and r["read_as"][0]["places"][0]["via"] == "Orissa")
for typed in ("puri odisha", "odisha puri", "Puri, Odisa", "puri, orisa"):
    code, r = search(q=typed)
    check(f"'{typed}' -> Puri District first", first(r).get("id") == "ES.OR.D")
code, r = search(q="Rampur, Bihar")
check("'Rampur, Bihar' -> only the Bihar Rampur Tehsil", [i["id"] for g in r["groups"] for i in g["items"]] == ["ES.BH.24.D"]
      or all(i["id"].startswith("ES.BH") for g in r["groups"] for i in g["items"] if i["type"] == "place"))
# "Atlantis" was the made-up place here until 29 Dec 2026; the world states made it one letter away
# from Atlántida (Honduras), a real State, so the typo match is now right. Use a name nothing is near.
code, r = search(q="Puri, Xyzzyquorn")
check("unknown qualifier -> nothing, and read_as says so", r["groups"] == [] and r["read_as"][0]["places"] == [])

print("\n6. Location IDs")
for typed, want, level in (("es.or.d", "ES.OR.D", "district"), ("IND/CS", "IND/CS", "zone"),
                           ("O_AS_IND", "O_AS_IND", "country"), ("EARTH", "EARTH", "earth"),
                           ("CS.DL.3.4.9", "CS.DL.3.4.9", "village")):
    code, r = search(q=typed)
    check(f"{typed} -> {want} ({level})", r["detected"] == "location_id" and len(r["groups"]) == 1
          and first(r).get("id") == want and first(r)["level"] == level and first(r)["match"] == "id")
code, r = search(q="O_AS_IND", tab="public")
check("an exact ID ignores the tab", first(r).get("id") == "O_AS_IND")
conn = dbmod.get_db()
found = search_core.chain_for(conn, "CS.DL.3.4.9")
conn.close()
check("chain_for(village) gives Asia > India > Central State > Delhi > North West Delhi > Bawana > Rampur",
      found and [found["chain"][k]["id"] for k in ("continent", "country", "zone", "state", "district", "tehsil", "village")]
      == ["O_AS", "O_AS_IND", "IND/CS", "CS.DL", "CS.DL.3", "CS.DL.3.4", "CS.DL.3.4.9"])

print("\n7. Global and Public tabs")
code, r = search(q="india", tab="global")
check("Global: only Earth/Continent/Country groups", r["groups"] and set(levels(r)) <= {"earth", "continent", "country"})
check("Global: India first", first(r).get("id") == "O_AS_IND")
code, r = search(q="india", tab="public")
check("Public: only Zone..Village groups", r["groups"] and set(levels(r)) <= {"zone", "state", "district", "tehsil", "village"})
code, r = search(q="asia")
check("continents are searchable", any(g["level"] == "continent" for g in r["groups"]))
code, r = search(q="puri", kind="people")
check("kind=people skips places (people by name arrives in step 3)", r["groups"] == [] and r["people"] == [])

print("\n8. Public ID and the masked profile")
spaced = " ".join([b_row["public_id_12"][:4], b_row["public_id_12"][4:8], b_row["public_id_12"][8:]])
code, r = search(q=spaced)
person = r["people"][0] if r["people"] else {}
check("spaced Public ID -> that person", r["detected"] == "public_id" and person.get("user_id") == member_b["user_id"])
check("hidden member stays masked (Account ID as name, no photo)", person.get("hidden") is True
      and person.get("name") == b_row["account_id"] and person.get("profile_picture_url") is None)
check("no chain for a plain member", "chain" not in person)
code, r = search(q="000000000000")
check("unknown Public ID -> nothing", r["people"] == [] and r["groups"] == [])

print("\n9. The 9-digit Private ID is never looked up")
member_private = raw("SELECT private_id_9digit FROM users WHERE id = ?", (member_b["user_id"],))[0]
for typed in (member_private, "123456789", "123 456 789"):
    code, r = search(q=typed)
    check(f"'{typed}' -> answered like no match", code == 200 and r["detected"] == "text"
          and r["groups"] == [] and r["people"] == [])

print("\n10. Account ID: masked profile for members, chain for covering staff")
code, r = search(q=b_row["account_id"].lower())
person = r["people"][0] if r["people"] else {}
check("member: Account ID (any case) -> masked profile", r["detected"] == "account_id" and person.get("hidden") is True)
check("member: no chain", "chain" not in person)
logout()
login(mentor["private_code"])
code, r = search(q=b_row["account_id"])
person = r["people"][0] if r["people"] else {}
check("Mentor: chain Zone..Village", person.get("chain", {}).get("village", {}).get("id") == "CS.DL.3.4.1B"
      and person["chain"]["zone"]["id"] == "IND/CS")
logout()
login(zone_council["private_code"])
code, r = search(q=b_row["account_id"])
person = r["people"][0] if r["people"] else {}
check("Zone council IND/CS: covers a Delhi village -> chain (the old prefix rule refused this)", "chain" in person)
logout()
login(other_zone_council["private_code"])
code, r = search(q=b_row["account_id"])
person = r["people"][0] if r["people"] else {}
check("Zone council IND/NS: outside its zone -> no chain", person and "chain" not in person)
logout()

print("\n11. Chain-based scope check")
check("zone IND/CS covers state CS.DL", staff_core.location_covers("IND/CS", "CS.DL"))
check("zone IND/CS covers village CS.DL.3.4.1A", staff_core.location_covers("IND/CS", "CS.DL.3.4.1A"))
check("country O_AS_IND covers zone IND/CS", staff_core.location_covers("O_AS_IND", "IND/CS"))
check("continent O_AS covers district ES.OR.D", staff_core.location_covers("O_AS", "ES.OR.D"))
check("zone IND/NS does not cover CS.DL.3", not staff_core.location_covers("IND/NS", "CS.DL.3"))
check("District still covers its villages", staff_core.location_covers("CS.DL.3", "CS.DL.3.4.1A"))
check("no partial-prefix match", not staff_core.location_covers("CS.DL.3", "CS.DL.30.1"))
check("EARTH covers everything", staff_core.location_covers("EARTH", "NS.UP.8.4.7"))
check("unknown id falls back to the prefix rule", staff_core.location_covers("CS.DL.3", "CS.DL.3.4.PROV1")
      and not staff_core.location_covers("IND/CS", "XX.UNKNOWN"))

print("\n12. Short and empty queries")
login(member["private_code"])
code, r = search(q="p")
check("1 letter -> nothing", r["groups"] == [])
code, r = search(q="  ")
check("blank -> detected empty", r["detected"] == "empty")
code, r = search(q="puri", limit="x")
check("bad limit -> 400", code == 400)

print("\n13. Index rebuilds only when its sources change")
conn = dbmod.get_db()
search_core._checked["at"] = 0
check("unchanged sources -> no rebuild", search_core.ensure_index(conn, background=False) is False)
check("the index lives in its own file, not in the main database",
      search_core.index_path().exists() and not conn.execute(
          "SELECT 1 FROM main.sqlite_master WHERE name = 'place_search'").fetchone())
conn.execute("INSERT INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.9Z', 'CS.DL.3.4', 'Newgaon')")
conn.commit()
search_core._checked["at"] = 0
check("a new village -> rebuild", search_core.ensure_index(conn, background=False) is True)
check("the rebuild keeps alternate names", search_core.search(conn, "orissa", None)["groups"][0]["items"][0]["id"] == "ES.OR")
check("and it is searchable", search_core.place_by_id(conn, "CS.DL.3.4.9Z") is not None)
conn.close()
logout()

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
