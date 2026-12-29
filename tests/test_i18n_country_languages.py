"""Each member sees their own languages (owner decisions L1-L9, 28 Dec 2026).

A signed-in member's language menu holds English, the mother tongue and the languages of the present
and birth places (by Indian state inside the 10 Public Account countries, by country elsewhere),
each only once it has member screens; the server accepts nothing else. A visitor sees every ready
language, in two groups once world languages are ready. A member anywhere can name their real
mother tongue (the "world" group of languages.json).

Standalone script like the other tests here. Run with: python3 tests/test_i18n_country_languages.py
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

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import i18n_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def codes(langs):
    return [l["code"] for l in langs]


def menu_codes(html):
    m = re.search(r'<ul class="dq-menu qm-lang-menu" data-qm-lang-menu.*?</ul>', html, re.S)
    return re.findall(r'data-code="([a-z]+)"', m.group(0)) if m else []


def place(country_id, state_id=None):
    loc = {"continent": {"id": country_id.rsplit("_", 1)[0]}, "country": {"id": country_id}}
    if state_id:
        loc["state"] = {"id": state_id}
    return json.dumps(loc)


DATA = os.path.join(ROOT, "static", "data")
langs_file = json.load(open(os.path.join(DATA, "languages.json"), encoding="utf-8"))
loc_file = json.load(open(os.path.join(DATA, "location_languages.json"), encoding="utf-8"))
world = json.load(open(os.path.join(DATA, "global_countries.json"), encoding="utf-8"))

print("Data")
names = {l["name"] for g in i18n_core.GROUPS for l in langs_file.get(g, [])}
all_countries = [c["code"] for cont in world["continents"] for c in cont["countries"]]
check("every Global-timeline country has its languages", all(loc_file["by_country"].get(c) for c in all_countries))
check("every language named for a place is in the mother-tongue list",
      all(n in names for table in ("by_state", "by_country") for v in loc_file[table].values() for n in v))
check("the world group names Spanish, French, Arabic, German, Russian, Portuguese",
      {"Spanish", "French", "Arabic", "German", "Russian", "Portuguese"} <= {l["name"] for l in langs_file["world"]})
check("no language name appears twice", len(names) == sum(len(langs_file.get(g, [])) for g in i18n_core.GROUPS))
check("Spain speaks Spanish, Switzerland German/French/Italian, Nepal Nepali",
      loc_file["by_country"]["ESP"] == ["Spanish"] and loc_file["by_country"]["CHE"][:3] == ["German", "French", "Italian"]
      and loc_file["by_country"]["NPL"] == ["Nepali"])
check("the 12 Indian languages and English have member screens",
      all(i18n_core.screens(c) == "member" for c in ("en",) + i18n_core.INDIAN_LANGS))

print("Who sees what (i18n_core)")
delhi = {"language": "Hindi", "present_location_json": place("O_AS_IND", "CS.DL"), "birth_location_json": place("O_AS_IND", "CS.DL")}
check("Delhi, Hindi: English, Hindi, Punjabi, Urdu", codes(i18n_core.ui_languages(delhi)) == ["en", "hi", "pa", "ur"])
check("...and nothing is waiting", i18n_core.waiting_languages(delhi) == [])
usa = {"language": "Punjabi", "present_location_json": place("O_NA_USA"), "birth_location_json": place("O_AS_IND", "NS.PB")}
check("born in Punjab, lives in the USA, Punjabi: English, Punjabi, Hindi", codes(i18n_core.ui_languages(usa)) == ["en", "pa", "hi"])
check("...kinds: english, mother, place", [l["kind"] for l in i18n_core.ui_languages(usa)] == ["english", "mother", "place"])
spain = {"language": "Spanish", "present_location_json": place("O_EU_ESP"), "birth_location_json": place("O_EU_ESP")}
check("Spain, Spanish (no screens yet): English only, no Indian language", codes(i18n_core.ui_languages(spain)) == ["en"])
check("...Spanish is waiting, by its own name", [w["native"] for w in i18n_core.waiting_languages(spain)] == ["Español"])
check("...an old Hindi choice falls back to English", i18n_core.resolve_lang(dict(spain, preferred_language="hi")) == "en")
nepal = {"language": "Nepali", "present_location_json": place("O_AS_NPL"), "birth_location_json": place("O_AS_NPL")}
check("Nepal, Nepali: Nepali waits until it has member screens",
      codes(i18n_core.ui_languages(nepal)) == ["en"] and codes(i18n_core.waiting_languages(nepal)) == ["ne"])
moved = dict(delhi, present_location_json=place("O_EU_ESP"), birth_location_json=place("O_EU_ESP"), language="Spanish",
             preferred_language="pa")
check("a member who moved from Delhi to Spain loses Punjabi; the stored choice falls back to English",
      "pa" not in codes(i18n_core.ui_languages(moved)) and i18n_core.resolve_lang(moved) == "en")
check("no places at all (old rows): English and the mother tongue, as before",
      codes(i18n_core.ui_languages({"language": "Odia"})) == ["en", "or"])

print("A language appears only when its screens are ready (L5)")
saved = (dict(i18n_core.SCREENS), i18n_core.SUPPORTED)
try:
    i18n_core.SCREENS["es"] = "public"
    i18n_core.SUPPORTED = saved[1] + ("es",)
    i18n_core.reload()
    check("public screens only: visitors get Spanish", "es" in codes(i18n_core.public_languages()))
    check("...in the World group, after the Sub-continent ones",
          [l["group"] for l in i18n_core.public_languages()][-1] == "world" and i18n_core.public_languages()[0]["group"] == "subcontinent")
    check("...but the Spanish member does not yet", codes(i18n_core.ui_languages(spain)) == ["en"])
    i18n_core.SCREENS["es"] = "member"
    i18n_core.reload()
    check("member screens: the Spanish member gets English and Spanish", codes(i18n_core.ui_languages(spain)) == ["en", "es"])
    check("...and the Delhi member still never sees Spanish", "es" not in codes(i18n_core.ui_languages(delhi)))
    client = appmod.app.test_client()
    home = client.get("/").get_data(as_text=True)
    check("visitor menu shows the two group headings", "common.lang.group_subcontinent" in home and "common.lang.group_world" in home)
    check("visitor menu ends with Spanish", menu_codes(home)[-1] == "es")
finally:
    i18n_core.SCREENS.clear()
    i18n_core.SCREENS.update(saved[0])
    i18n_core.SUPPORTED = saved[1]
    i18n_core.reload()
home = appmod.app.test_client().get("/").get_data(as_text=True)
check("with no world language ready, the visitor menu has no headings (unchanged)", "qm-lang-group" not in home)

print("A member from Spain (the app)")
client = appmod.app.test_client()
SPAIN = {"continent": {"id": "O_EU", "name": "Europe"}, "country": {"id": "O_EU_ESP", "code": "ESP", "name": "Spain"}}
reg = client.post("/api/auth/register", json={
    "name": "Lucia Test", "gender": "female", "dob": "1990-05-02", "tob": "07:30", "language": "Spanish",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": SPAIN, "present_location": SPAIN,
})
check("registration accepts Spanish as the mother tongue", reg.status_code == 201)
uid = (reg.get_json() or {}).get("user_id")
bad = client.post("/api/auth/register", json={
    "name": "Nobody Test", "gender": "male", "dob": "1990-05-02", "tob": "07:30", "language": "Klingon",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": SPAIN, "present_location": SPAIN,
})
check("a language not on the list is still refused", bad.status_code == 400)
with client.session_transaction() as sess:
    sess["user_id"] = uid
dash = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("dashboard menu: English only, no Indian language", menu_codes(dash) == ["en"])
check("...with the line saying Spanish is being added", 'class="qm-lang-note"' in dash and "Español" in dash)
api = client.get("/api/user/languages").get_json()
check("GET: English only", codes(api["languages"]) == ["en"] and api["current"] == "en")
r = client.post("/api/user/languages", json={"preferred": "hi"})
check("POST Hindi: refused (the server checks, not only the menu)", r.status_code == 400 and r.get_json().get("error_code") == "lang.not_allowed")
me = client.get("/api/me").get_json() or {}
check("/api/me shows the mother tongue in its own words", me.get("mother_tongue_native") == "Español")

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
