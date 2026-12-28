"""Zones and States for every country outside the 10 (plan "Zones and states for every country",
owner approved G0-G8 on 28 Dec 2026): static/data/world_states.json and the code that reads it.

Checks:
  1. The data: every ID unique, the right pattern, no clash with the 10 countries' IDs; zones only
     North/East/West/South/Central; Central only in the 9 big countries or a one-state country;
     no empty zone; the G5 duplicate rows and the G8 own-country territories are left out.
  2. account_core: an optional State for a place outside the 10 (G1); the Zone is filled from it;
     a wrong zone, a state of another country, and District/Tehsil/Village are refused.
  3. geography_core: country -> zones -> states and back for a foreign country.
  4. board_core: foreign Zone and State boards are read and vote only (G1b).
  5. Registration through the real route: Germany + Bavaria is stored with its zone.

Standalone script, PASS/FAIL printing, exit 1 on failure. Run: python3 tests/test_world_states.py
"""
from __future__ import annotations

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

import account_core  # noqa: E402
import board_core  # noqa: E402
import geography_core  # noqa: E402

FAILS = []


def check(label, ok):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


world = json.load(open(os.path.join(ROOT, "static", "data", "world_states.json"), encoding="utf-8"))
sub = json.load(open(os.path.join(ROOT, "static", "data", "subcontinent_states.json"), encoding="utf-8"))
countries = world["countries"]
BIG = {"O_EU_RUS", "O_AS_RUS", "O_AS_CHN", "O_NA_USA", "O_NA_CAN", "O_SA_BRA", "O_AS_KAZ", "O_AF_DZA",
       "O_AF_COD", "O_SA_ARG"}

print("1. The data")
ids = [x for c in countries for z in c["zones"] for x in [z["id"]] + [s["id"] for s in z["states"]]]
check(f"{len(countries)} countries, {sum(len(c['zones']) for c in countries)} zones, "
      f"{sum(len(z['states']) for c in countries for z in c['zones'])} states; every ID unique", len(ids) == len(set(ids)))
old = {x for c in sub["countries"] for z in c["zones"] for x in [z["id"]] + [s["id"] for s in z["states"]]}
check("no new ID equals an ID of the 10 countries", not (set(ids) & old))
check("no new state ID starts like India's zones (CS. NS. WS. SS. ES.) or a neighbour's 2-letter code",
      not any(re.match(r"^[A-Z]{2}\.", s["id"]) for c in countries for z in c["zones"] for s in z["states"]))
bad = [s["id"] for c in countries for z in c["zones"] for s in z["states"]
       if not re.match(rf"^{c['code']}\.[A-Z0-9]{{1,4}}$", s["id"])]
check("every state ID is <ISO3>.<ending>", not bad)
check("every zone ID is <ISO3>/N|E|W|S|C",
      all(re.match(rf"^{c['code']}/[NEWSC]$", z["id"]) for c in countries for z in c["zones"]))
check("no empty zone", all(z["states"] for c in countries for z in c["zones"]))
central = {c["id"] for c in countries if any(z["id"].endswith("/C") for z in c["zones"])
           and sum(len(z["states"]) for z in c["zones"]) > 1}
check(f"Central only in the big countries (has it: {sorted(central)})", central <= BIG)
by_id = {c["id"]: c for c in countries}
check("the 10 countries are not in world_states.json", not (set(by_id) & set(account_core.SUBCONTINENT_COUNTRY_IDS)))
check("G5: duplicate rows left out (O_EU_AZE, O_EU_CYP, O_NA_BES-2, O_AS_BAL)",
      not ({"O_EU_AZE", "O_EU_CYP", "O_NA_BES-2", "O_AS_BAL"} & set(by_id)))
usa = {s["id"] for z in by_id["O_NA_USA"]["zones"] for s in z["states"]}
check("USA: 50 states + DC, no Puerto Rico / Guam (own country rows)", len(usa) == 51 and "USA.PR" not in usa and "USA.GU" not in usa)
chn = {s["id"] for z in by_id["O_AS_CHN"]["zones"] for s in z["states"]}
check("China: Taiwan left out (own country row)", "CHN.TW" not in chn)
fra = {s["id"] for z in by_id["O_EU_FRA"]["zones"] for s in z["states"]}
check("G8: Guadeloupe, Réunion, Mayotte are states of France; Martinique and French Guiana are not",
      {"FRA.971", "FRA.974", "FRA.976"} <= fra and not ({"FRA.972", "FRA.973"} & fra))
check("G4: Slovenia has its 12 statistical regions", sum(len(z["states"]) for z in by_id["O_EU_SVN"]["zones"]) == 12)
check("G3: Vatican is one state in one Central zone",
      [(z["id"], [s["id"] for s in z["states"]]) for z in by_id["O_EU_VAT"]["zones"]] == [("VAT/C", ["VAT.1"])])
deu = {s["id"]: z["id"] for z in by_id["O_EU_DEU"]["zones"] for s in z["states"]}
check("Germany: Bavaria in South, Hamburg in North, Berlin in East, NRW in West",
      (deu.get("DEU.BY"), deu.get("DEU.HH"), deu.get("DEU.BE"), deu.get("DEU.NW")) == ("DEU/S", "DEU/N", "DEU/E", "DEU/W"))
dup_names = [(c["id"], n) for c in countries
             for n in {s["name"] for z in c["zones"] for s in z["states"]}
             if sum(s["name"] == n for z in c["zones"] for s in z["states"]) > 1]
check("no two states of one country share a name (city vs region pairs are named apart)", not dup_names)
irn = {s["id"]: s["name"] for z in by_id["O_AS_IRN"]["zones"] for s in z["states"]}
check("Iran follows today's ISO numbering (IRN.22 Hormozgan, IRN.00 Markazi)",
      (irn.get("IRN.22"), irn.get("IRN.00")) == ("Hormozgan", "Markazi"))
ops = json.load(open(os.path.join(ROOT, "scripts", "world_states_ops.json"), encoding="utf-8"))
check("scripts/world_states_ops.json (what world-batch adds to the master) = world_states.json ids and names",
      [(c["id"], [(z["id"], z["name"], [(s["id"], s["name"]) for s in z["states"]]) for z in c["zones"]])
       for c in ops["countries"]] ==
      [(c["id"], [(z["id"], z["name"], [(s["id"], s["name"]) for s in z["states"]]) for z in c["zones"]])
       for c in countries])

print("2. account_core")
germany = {"continent": {"id": "O_EU", "name": "Europe"}, "country": {"id": "O_EU_DEU", "name": "Germany"}}
loc = dict(germany, state={"id": "DEU.BY", "name": "whatever the client says"})
ok, reason = account_core.check_global_location(loc)
check("Germany + Bavaria accepted", ok)
check("...the zone is filled from the state", loc.get("zone", {}).get("id") == "DEU/S")
check("...the state's name comes from the data", loc["state"]["name"] == "Bavaria")
loc = dict(germany)
check("Germany alone (no state) still accepted", account_core.check_global_location(loc)[0])
loc = dict(germany, state={"id": "DEU.BY"}, zone={"id": "DEU/N"})
check("a zone that is not the state's is refused", not account_core.check_global_location(loc)[0])
loc = dict(germany, state={"id": "FRA.IDF"})
check("a state of another country is refused", not account_core.check_global_location(loc)[0])
loc = dict(germany, state={"id": "DEU.BY"}, district={"id": "DEU.BY.1"})
check("District below a foreign State is refused", not account_core.check_global_location(loc)[0])
loc = dict(germany, zone={"id": "DEU/S"})
check("a zone without its state is refused", not account_core.check_global_location(loc)[0])
ok, _ = account_core.validate_birth_location(dict(germany, state={"id": "DEU.HH"}))
check("birth abroad may carry a State too", ok)
check("a foreign member stays a Global Account", account_core.account_access_type(dict(germany, state={"id": "DEU.BY"})) == "global")

print("3. geography_core")
check("Germany's zones", sorted(geography_core.get_children(None, "country", "O_EU_DEU")) == ["DEU/E", "DEU/N", "DEU/S", "DEU/W"])
check("South Germany's states", sorted(geography_core.get_children(None, "zone", "DEU/S")) == ["DEU.BW", "DEU.BY"])
check("Bavaria's parent is South Germany", geography_core.get_parent(None, "state", "DEU.BY") == {"level": "zone", "id": "DEU/S"})
check("South Germany's parent is Germany", geography_core.get_parent(None, "zone", "DEU/S") == {"level": "country", "id": "O_EU_DEU"})
check("Bavaria has no districts", geography_core.get_children(None, "state", "DEU.BY") == [])
check("India is unchanged: Delhi's parent is still Central", geography_core.get_parent(None, "state", "CS.DL") == {"level": "zone", "id": "IND/CS"})

print("4. board_core (G1b)")
by = dict(germany, zone={"id": "DEU/S", "name": "South Germany"}, state={"id": "DEU.BY", "name": "Bavaria"})
check("no paid post on a foreign State board", not board_core.pay_post_open(by, "state"))
check("no paid post on a foreign Zone board", not board_core.pay_post_open(by, "zone"))
india = {"country": {"id": "O_AS_IND"}, "zone": {"id": "IND/CS"}, "state": {"id": "CS.DL"}}
check("India's State board keeps paid posting", board_core.pay_post_open(india, "state"))
check("chain of a Bavaria member has Zone and State boards (read and vote)",
      [g["level"] for g in board_core.chain_of(by)] == ["state", "zone", "country", "continent", "earth"])

print("5. Registration through the real route")
import app as appmod  # noqa: E402
client = appmod.app.test_client()
payload = {"name": "Anna Weber", "gender": "female", "dob": "1990-01-01", "tob": "06:00", "language": "English",
           "email": "", "phone": "", "pin": "12345", "assisted": False,
           "birth_location": dict(germany, state={"id": "DEU.HH", "name": "Hamburg"}),
           "present_location": dict(germany, state={"id": "DEU.BY", "name": "Bavaria"})}
res = client.post("/api/auth/register", json=payload)
check(f"Germany + Bavaria registers (status {res.status_code})", res.status_code == 201)
if res.status_code == 201:
    row = appmod.get_db().execute("SELECT present_location_json, birth_location_json FROM users WHERE id = ?",
                                  (res.get_json()["user_id"],)).fetchone()
    present, birth = json.loads(row[0]), json.loads(row[1])
    check("...stored with zone South Germany", present.get("zone", {}).get("id") == "DEU/S")
    check("...birth stored with zone North Germany", birth.get("zone", {}).get("id") == "DEU/N")
bad = dict(payload, name="Lena Fischer", present_location=dict(germany, state={"id": "DEU.BY"}, district={"id": "DEU.BY.1"}))
res_bad = client.post("/api/auth/register", json=bad)
check(f"a District abroad is refused (400; got {res_bad.status_code} {res_bad.get_json()})", res_bad.status_code == 400)
check("/api/world-states serves the file", len(client.get("/api/world-states").get_json()["countries"]) == len(countries))

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks PASSED.")
