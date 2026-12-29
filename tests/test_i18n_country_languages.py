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
check("Spain, Spanish (finished): English and Spanish, nothing waiting",
      codes(i18n_core.ui_languages(spain)) == ["en", "es"] and i18n_core.waiting_languages(spain) == [])
france = {"language": "French", "present_location_json": place("O_EU_FRA"), "birth_location_json": place("O_EU_FRA")}
check("France, French (finished): English and French, nothing waiting",
      codes(i18n_core.ui_languages(france)) == ["en", "fr"] and i18n_core.waiting_languages(france) == [])
egypt = {"language": "Arabic", "present_location_json": place("O_AF_EGY"), "birth_location_json": place("O_AF_EGY")}
check("Egypt, Arabic (finished): English and Arabic, nothing waiting",
      codes(i18n_core.ui_languages(egypt)) == ["en", "ar"] and i18n_core.waiting_languages(egypt) == [])
check("...and Arabic text runs right to left, with the page layout handled like Urdu", i18n_core.text_dir("ar") == "rtl" and i18n_core.page_dir("ar") == i18n_core.page_dir("ur"))
brazil = {"language": "Portuguese", "present_location_json": place("O_SA_BRA"), "birth_location_json": place("O_SA_BRA")}
check("Brazil, Portuguese (finished): English and Portuguese, nothing waiting",
      codes(i18n_core.ui_languages(brazil)) == ["en", "pt"] and i18n_core.waiting_languages(brazil) == [])
russia = {"language": "Russian", "present_location_json": place("O_AS_RUS"), "birth_location_json": place("O_AS_RUS")}
check("Russia, Russian (finished): English and Russian, nothing waiting",
      codes(i18n_core.ui_languages(russia)) == ["en", "ru"] and i18n_core.waiting_languages(russia) == [])
swiss = {"language": "German", "present_location_json": place("O_EU_CHE"), "birth_location_json": place("O_EU_CHE")}
check("Switzerland: English, German and French, Italian waiting",
      codes(i18n_core.ui_languages(swiss)) == ["en", "de", "fr"] and "it" in codes(i18n_core.waiting_languages(swiss)))
germany = {"language": "German", "present_location_json": place("O_EU_DEU"), "birth_location_json": place("O_EU_DEU")}
check("Germany, German (finished): English and German, nothing waiting",
      codes(i18n_core.ui_languages(germany)) == ["en", "de"] and i18n_core.waiting_languages(germany) == [])
japan = {"language": "Japanese", "present_location_json": place("O_AS_JPN"), "birth_location_json": place("O_AS_JPN")}
check("Japan, Japanese (no screens yet): English only, no Indian language", codes(i18n_core.ui_languages(japan)) == ["en"])
check("...Japanese is waiting, by its own name", [w["native"] for w in i18n_core.waiting_languages(japan)] == ["日本語"])
check("...an old Hindi choice falls back to English", i18n_core.resolve_lang(dict(japan, preferred_language="hi")) == "en")
nepal = {"language": "Nepali", "present_location_json": place("O_AS_NPL"), "birth_location_json": place("O_AS_NPL")}
check("Nepal, Nepali: English and Nepali, nothing waiting",
      codes(i18n_core.ui_languages(nepal)) == ["en", "ne"] and codes(i18n_core.waiting_languages(nepal)) == [])
lanka = {"language": "Sinhala", "present_location_json": place("O_AS_LKA"), "birth_location_json": place("O_AS_LKA")}
check("Sri Lanka, Sinhala: English and Sinhala come first, nothing waiting",
      codes(i18n_core.ui_languages(lanka))[:2] == ["en", "si"] and codes(i18n_core.waiting_languages(lanka)) == [])
moved = dict(delhi, present_location_json=place("O_AS_JPN"), birth_location_json=place("O_AS_JPN"), language="Japanese",
             preferred_language="pa")
check("a member who moved from Delhi to Japan loses Punjabi; the stored choice falls back to English",
      "pa" not in codes(i18n_core.ui_languages(moved)) and i18n_core.resolve_lang(moved) == "en")
check("no places at all (old rows): English and the mother tongue, as before",
      codes(i18n_core.ui_languages({"language": "Odia"})) == ["en", "or"])

print("A language appears only when its screens are ready (L5)")
saved = (dict(i18n_core.SCREENS), i18n_core.SUPPORTED)
try:
    i18n_core.SCREENS["ja"] = "public"
    i18n_core.SUPPORTED = saved[1] + ("ja",)
    i18n_core.reload()
    check("public screens only: visitors get Japanese", "ja" in codes(i18n_core.public_languages()))
    check("...in the World group, after the Sub-continent ones",
          [l["group"] for l in i18n_core.public_languages()][-1] == "world" and i18n_core.public_languages()[0]["group"] == "subcontinent")
    check("...but the Japanese member does not yet", codes(i18n_core.ui_languages(japan)) == ["en"])
    i18n_core.SCREENS["ja"] = "member"
    i18n_core.reload()
    check("member screens: the Japanese member gets English and Japanese", codes(i18n_core.ui_languages(japan)) == ["en", "ja"])
    check("...and the Delhi member still never sees Japanese", "ja" not in codes(i18n_core.ui_languages(delhi)))
    client = appmod.app.test_client()
    home = client.get("/").get_data(as_text=True)
    check("visitor menu shows the two group headings", "common.lang.group_subcontinent" in home and "common.lang.group_world" in home)
    check("visitor menu has Japanese with Spanish in the World part, after the Sub-continent ones",
          {"es", "ja"} <= set(menu_codes(home)[-4:]) and "ja" in menu_codes(home))
finally:
    i18n_core.SCREENS.clear()
    i18n_core.SCREENS.update(saved[0])
    i18n_core.SUPPORTED = saved[1]
    i18n_core.reload()
home = appmod.app.test_client().get("/").get_data(as_text=True)
check("Spanish is ready, so the visitor menu has the World heading and ends with Spanish",
      "common.lang.group_world" in home and menu_codes(home)[-1] == "es")
check("visitor menu opens on two choices: Indian Sub-continent and World (owner 29 Dec)",
      re.findall(r'data-qm-lang-tab="([a-z]+)"', home) == ["subcontinent", "world"])
_menu = re.search(r'<ul class="dq-menu qm-lang-menu" data-qm-lang-menu.*?</ul>', home, re.S).group(0)
check("...every language waits hidden under its group until one is chosen",
      _menu.count("data-qm-lang-in=") == len(menu_codes(home)) and _menu.count(" hidden><button") == len(menu_codes(home)))
check("...English is in both groups; Hindi under Sub-continent, Spanish under World",
      re.findall(r'data-qm-lang-in="([a-z]+)" hidden><button type="button" role="option" data-code="en"', _menu) == ["subcontinent", "world"]
      and 'data-qm-lang-in="subcontinent" hidden><button type="button" role="option" data-code="hi"' in _menu
      and 'data-qm-lang-in="world" hidden><button type="button" role="option" data-code="es"' in _menu)

print("A member from Spain (the app)")
SPAIN = {"continent": {"id": "O_EU", "name": "Europe"}, "country": {"id": "O_EU_ESP", "code": "ESP", "name": "Spain"}}
sp = appmod.app.test_client()
reg = sp.post("/api/auth/register", json={
    "name": "Lucia Test", "gender": "female", "dob": "1990-05-02", "tob": "07:30", "language": "Spanish",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": SPAIN, "present_location": SPAIN,
})
check("registration accepts Spanish as the mother tongue", reg.status_code == 201)
with sp.session_transaction() as sess:
    sess["user_id"] = (reg.get_json() or {}).get("user_id")
check("dashboard menu: English and Spanish", menu_codes(sp.get("/dashboard", follow_redirects=True).get_data(as_text=True)) == ["en", "es"])
check("POST Spanish: accepted", sp.post("/api/user/languages", json={"preferred": "es"}).status_code == 200)

print("A member from Egypt (the app)")
EGYPT = {"continent": {"id": "O_AF", "name": "Africa"}, "country": {"id": "O_AF_EGY", "code": "EGY", "name": "Egypt"}}
eg = appmod.app.test_client()
reg = eg.post("/api/auth/register", json={
    "name": "Layla Test", "gender": "female", "dob": "1991-03-04", "tob": "06:15", "language": "Arabic",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": EGYPT, "present_location": EGYPT,
})
check("registration accepts Arabic as the mother tongue", reg.status_code == 201)
with eg.session_transaction() as sess:
    sess["user_id"] = (reg.get_json() or {}).get("user_id")
check("dashboard menu: English and Arabic", menu_codes(eg.get("/dashboard", follow_redirects=True).get_data(as_text=True)) == ["en", "ar"])
check("POST Arabic: accepted", eg.post("/api/user/languages", json={"preferred": "ar"}).status_code == 200)
page = eg.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("...and the dashboard then comes in Arabic", 'lang="ar"' in page and "لوحة التحكم" in page)

print("A member from Brazil (the app)")
BRAZIL = {"continent": {"id": "O_SA", "name": "South America"}, "country": {"id": "O_SA_BRA", "code": "BRA", "name": "Brazil"}}
br = appmod.app.test_client()
reg = br.post("/api/auth/register", json={
    "name": "Ana Test", "gender": "female", "dob": "1992-07-09", "tob": "09:40", "language": "Portuguese",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": BRAZIL, "present_location": BRAZIL,
})
check("registration accepts Portuguese as the mother tongue", reg.status_code == 201)
with br.session_transaction() as sess:
    sess["user_id"] = (reg.get_json() or {}).get("user_id")
check("dashboard menu: English and Portuguese", menu_codes(br.get("/dashboard", follow_redirects=True).get_data(as_text=True)) == ["en", "pt"])
check("POST Portuguese: accepted", br.post("/api/user/languages", json={"preferred": "pt"}).status_code == 200)
page = br.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("...and the dashboard then comes in Portuguese", 'lang="pt"' in page and "Pessoal" in page)

print("A member from Russia (the app)")
RUSSIA = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_RUS", "code": "RUS", "name": "Russia"}}
ru = appmod.app.test_client()
reg = ru.post("/api/auth/register", json={
    "name": "Olga Test", "gender": "female", "dob": "1988-03-14", "tob": "11:15", "language": "Russian",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": RUSSIA, "present_location": RUSSIA,
})
check("registration accepts Russian as the mother tongue", reg.status_code == 201)
with ru.session_transaction() as sess:
    sess["user_id"] = (reg.get_json() or {}).get("user_id")
check("dashboard menu: English and Russian", menu_codes(ru.get("/dashboard", follow_redirects=True).get_data(as_text=True)) == ["en", "ru"])
check("POST Russian: accepted", ru.post("/api/user/languages", json={"preferred": "ru"}).status_code == 200)
page = ru.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("...and the dashboard then comes in Russian", 'lang="ru"' in page and "Личное" in page)

print("A member from Germany (the app)")
GERMANY = {"continent": {"id": "O_EU", "name": "Europe"}, "country": {"id": "O_EU_DEU", "code": "DEU", "name": "Germany"}}
de = appmod.app.test_client()
reg = de.post("/api/auth/register", json={
    "name": "Anna Test", "gender": "female", "dob": "1991-10-21", "tob": "06:50", "language": "German",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": GERMANY, "present_location": GERMANY,
})
check("registration accepts German as the mother tongue", reg.status_code == 201)
with de.session_transaction() as sess:
    sess["user_id"] = (reg.get_json() or {}).get("user_id")
check("dashboard menu: English and German", menu_codes(de.get("/dashboard", follow_redirects=True).get_data(as_text=True)) == ["en", "de"])
check("POST German: accepted", de.post("/api/user/languages", json={"preferred": "de"}).status_code == 200)
page = de.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("...and the dashboard then comes in German", 'lang="de"' in page and "Persönlich" in page)

print("A member from Japan (the app)")
client = appmod.app.test_client()
SPAIN = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_JPN", "code": "JPN", "name": "Japan"}}
reg = client.post("/api/auth/register", json={
    "name": "Yuki Test", "gender": "female", "dob": "1990-05-02", "tob": "07:30", "language": "Japanese",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "birth_location": SPAIN, "present_location": SPAIN,
})
check("registration accepts Japanese as the mother tongue", reg.status_code == 201)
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
check("...with the line saying Japanese is being added", 'class="qm-lang-note"' in dash and "日本語" in dash)
api = client.get("/api/user/languages").get_json()
check("GET: English only", codes(api["languages"]) == ["en"] and api["current"] == "en")
r = client.post("/api/user/languages", json={"preferred": "hi"})
check("POST Hindi: refused (the server checks, not only the menu)", r.status_code == 400 and r.get_json().get("error_code") == "lang.not_allowed")
me = client.get("/api/me").get_json() or {}
check("/api/me shows the mother tongue in its own words", me.get("mother_tongue_native") == "日本語")

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
