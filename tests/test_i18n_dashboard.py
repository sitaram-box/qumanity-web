"""Localization plan Step 6 (2026-12-06): the dashboard shell, timelines, zodiac terms, Private tab.

  - An Odia member's dashboard is drawn in Odia: gender, age category, Sun sign and element chips,
    the Locations table's level names, and the mother tongue in its own script (English on hover).
  - dashboard.js and dash_extras.js write no loose English: every word goes through T() with a key
    that the English catalog holds (console messages and code values excepted).
  - Planet, weekday and lunar-month names are seeded from static/data/zodiac_terms_i18n.json.
  - Live switching: both scripts redraw on "qm-lang"; /api/me gives the places in the new language.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_dashboard.py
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

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def catalog(lang, area):
    return json.loads(read("static", "locales", lang, f"{area}.json"))


client = appmod.app.test_client()

ASIA = {"id": "O_AS", "code": "AS", "name": "Asia"}
INDIA = {"id": "O_AS_IND", "code": "IND", "name": "India"}
PRESENT = {
    "continent": ASIA, "country": INDIA,
    "zone": {"id": "IND/CS", "name": "Central State"},
    "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"},
    "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
conn = appmod.get_db()
conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
conn.commit()
conn.close()

res = client.post("/api/auth/register", json={
    "name": "Dash Lang", "middle_name": "", "gender": "female", "dob": "1990-08-10",
    "tob": "06:30", "tob_unknown": False, "language": "Odia", "religion_belief": "hindu",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "referred_by_public_id": "",
    "birth_location": {k: PRESENT[k] for k in ("continent", "country", "zone", "state")}, "present_location": PRESENT,
})
check(f"Odia member registers (got {res.status_code})", res.status_code == 201)

print("Private tab, drawn by the server in Odia")
page = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("page is Odia", '<html lang="or"' in page)
or_dash, or_common = catalog("or", "dash"), catalog("or", "common")
check("gender chip tagged dash.gender.female", 'data-i18n="dash.gender.female"' in page)
check("age chip tagged with the age code (a2 = Yuvak)", 'data-i18n="dash.age_category.a2"' in page)
check("age number formatted by the loader", re.search(r'data-i18n-num="\d+"', page))
check("Sun sign chip: Leo, swapped to ସିଂହ", "ସିଂହ" in page and 'data-i18n="zodiac.sign.leo"' in page)
check("element chip tagged (Fire)", 'data-i18n="zodiac.element.fire"' in page)
check("mother tongue in its own script, English on hover", 'title="Odia">🗣️ ଓଡ଼ିଆ' in page)
check("religion tagged dash.religion.hindu", 'data-i18n="dash.religion.hindu"' in page)
check("Locations rows tagged per level", 'data-i18n="dash.level.village"' in page and 'data-i18n="dash.level.zone"' in page)
check("Locations cells marked for the live redraw", 'data-place-side="present" data-place-level="village"' in page)
check("date of birth formatted by the loader", 'data-i18n-date="1990-08-10"' in page)
check("Private ID button tagged", 'data-i18n="dash.pv_identity_card.show"' in page)

print("/api/me")
me = client.get("/api/me").get_json()
check("age_code sent (additive)", me.get("age_code") == "A2")
check("mother_tongue_native sent (additive)", me.get("mother_tongue_native") == "ଓଡ଼ିଆ")
check("present places carry name_local in Odia", (me.get("present_location_struct") or {}).get("state", {}).get("name_local"))
client.post("/api/user/languages", json={"preferred": "en"})
me_en = client.get("/api/me").get_json()
check("after switching to English: no name_local", "name_local" not in json.dumps(me_en.get("present_location_struct")))
client.post("/api/user/languages", json={"preferred": "or"})

print("Catalog")
en_dash, en_common = catalog("en", "dash"), catalog("en", "common")
for key in ("dash.level.village", "dash.gender.both", "dash.age_category.a1", "dash.religion.prefer_not_to_say",
            "dash.house_status.strong", "dash.stats.fewer_than_5", "dash.stats.earth_statistics",
            "dash.kundali.current_mahadasha", "dash.timebox.vedic_calendar", "dash.election.turnout"):
    check(f"en/dash.json has {key}", key in en_dash)
for kind, names in (("planet", ["sun", "moon", "rahu", "ketu", "ascendant"]),
                    ("weekday", ["monday", "sunday"]), ("lunar_month", ["kartika", "chaitra"])):
    for n in names:
        check(f"en/common.json has zodiac.{kind}.{n}", f"zodiac.{kind}.{n}" in en_common)
terms = json.loads(read("static", "data", "zodiac_terms_i18n.json"))
check("Moon in Odia seeded from zodiac_terms_i18n.json", or_common.get("zodiac.planet.moon") == terms["or"]["planets"]["Moon"])
check("Kartika in Hindi seeded", catalog("hi", "common").get("zodiac.lunar_month.kartika") == terms["hi"]["lunar_months"]["Kartika"])
check("Monday in Urdu seeded", catalog("ur", "common").get("zodiac.weekday.monday") == terms["ur"]["weekdays"]["Monday"])
status = json.loads(read("i18n", "status", "or.json"))
check("seeded terms are marked machine (still to be reviewed)", status["zodiac.planet.sun"]["state"] == "machine")

print("Scripts")
STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
CALL = re.compile(r'\b(?:T|tr|qmTr)\(\s*"[\w.]+"\s*,\s*"(?:[^"\\]|\\.)*"')
ALLOWED = ("console.", "use strict", "querySelector", "getElementById", "Location is the country's reference point")
for name in ("dashboard.js", "dash_extras.js"):
    src = read("static", "js", name)
    check(f"{name} redraws on qm-lang", 'addEventListener("qm-lang"' in src)
    loose = []
    code = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    for line in code.split("\n"):
        line = re.sub(r"^\s*//.*$", "", line)
        if any(a in line for a in ALLOWED):
            continue
        for s in STRING.findall(CALL.sub("", line)):
            # A sentence of English words (two or more, with a space) that no T() call carries.
            if re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", s) and not re.search(r"^[\w.-]+$|/api|qm-|kd-|tb-|pe-|=|#|\{\d", s):
                loose.append(s)
    check(f"{name}: no loose English sentences (found {loose[:5]})", not loose)
    for key, english in re.findall(r'\bT\(\s*"([\w.]+)"\s*,\s*"((?:[^"\\]|\\.)*)"', src):
        if key.startswith("zodiac."):
            continue
        area = en_common if key in en_common else en_dash
        if key not in area:
            check(f"{name}: {key} is in the English catalog", False)
# Collective Board shell (board.js): the strings the owner named are catalogued in the board area,
# and the dashboard loads that area.
check("dashboard loads the board, family and chat areas", 'i18n_areas="common dash explore board family chat"' in read("templates", "dashboard.html"))
en_board = catalog("en", "board")
for key in ("board.frozen_posts_n", "board.compose.placeholder", "board.compose.post", "board.score", "board.final_score",
            "board.sg.open_chat", "board.voted_range"):
    check(f"en/board.json has {key}", key in en_board)
board_src = read("static", "js", "board.js")
check("board redraws on qm-lang", board_src.count('addEventListener("qm-lang"') >= 2)
check("no hard-coded 'Frozen posts (' left in board.js", '"Frozen posts ("' not in board_src)
check("home tagline tagged", 'data-i18n="hero_chip"' in read("templates", "home.html"))
qm = read("static", "js", "qm_i18n.js")
check("qm_i18n leaves script-written text to the script (ownedByScript)", "function ownedByScript" in qm)

# Age groups (owner 2026-12-28): Balak 0-24, Yuvak 25-49, Varishth 50-75, Vridh 76+. Mentor is a
# council role only, never an age group name.
en_dash = json.load(open(os.path.join(ROOT, "static", "locales", "en", "dash.json"), encoding="utf-8"))
check("A3 (50-75) is Varishth", en_dash.get("dash.age_category.a3", "").startswith("Varishth"))
check("A4 (76+) is Vridh", en_dash.get("dash.age_category.a4", "").startswith("Vridh"))
check("no age_short.mentor key", "dash.age_short.mentor" not in en_dash)
check("dashboard maps A3 -> Varishth, A4 -> Vridh",
      'A3: "Varishth", A4: "Vridh"' in read("static", "js", "dashboard.js"))
check("server age names have no Mentor", appmod._AGE_CATEGORY_NAMES == {"A1": "Balak", "A2": "Yuvak", "A3": "Varishth", "A4": "Vridh"})
for lang in ("hi", "bn", "mr", "te", "ta", "gu", "kn", "ml", "or", "pa", "ur", "as"):
    loc = json.load(open(os.path.join(ROOT, "static", "locales", lang, "dash.json"), encoding="utf-8"))
    check(f"{lang}: no age_short.mentor, has age_short.varishth",
          "dash.age_short.mentor" not in loc and loc.get("dash.age_short.varishth", "Varishth") != "Varishth")

os.remove(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} check(s) failed")
    sys.exit(1)
print("All checks passed.")
