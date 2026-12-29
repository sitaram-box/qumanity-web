"""Localization plan Step 4 (2026-12-06): registration in the visitor's language.

  - The place APIs add name_local (the place's own name in the visitor's language) for a non-English
    visitor: a hand-checked row in location_translations, then the curated
    static/data/location_names_i18n.json, then a transliteration (cached once, see Step 5's
    tests/test_i18n_location_resolver.py). English requests are unchanged.
  - name_local is only for showing: a registration that sends it back stores the place without it.
  - A new member whose mother tongue has interface text gets it as preferred_language (owner
    decision D3), so the dashboard opens in it; English or a language without text stays unset.
  - /register is tagged, the script-managed labels are not, and the new script text has keys.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_registration.py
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
import location_i18n_core as loc_i18n  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


now = dt.datetime.now(dt.timezone.utc).isoformat()
conn = appmod.get_db()
loc_i18n.ensure_tables(conn)
conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
conn.execute("DELETE FROM location_translations WHERE location_id IN ('CS.DL.3', 'CS.DL.3.4.1A', 'NS.PB') AND lang_code = 'or'")
conn.execute("INSERT INTO location_translations VALUES ('CS.DL.3', 'or', 'ଉତ୍ତର ପଶ୍ଚିମ ଦିଲ୍ଲୀ', 'manual', ?)", (now,))
conn.execute("INSERT INTO location_translations VALUES ('CS.DL.3.4.1A', 'or', 'ରୋହିଣୀ', 'machine', ?)", (now,))
# A machine guess for a state the curated file covers: the curated name must win.
conn.execute("INSERT INTO location_translations VALUES ('NS.PB', 'or', 'ପୁନଜାବ (machine)', 'machine', ?)", (now,))
conn.commit()
rows_before = conn.execute("SELECT COUNT(*) FROM location_translations").fetchone()[0]
conn.close()

client = appmod.app.test_client()


def find(data, loc_id):
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("id") == loc_id:
                return node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return None


print("Place lists carry the native name")
sub_or = client.get("/api/subcontinent?lang=or").get_json()
odisha = find(sub_or, "ES.OR")
check("Odisha's native name is the PLACE name ଓଡ଼ିଶା (not the language ଓଡ଼ିଆ)", odisha and odisha.get("name_local") == "ଓଡ଼ିଶା")
check("English name unchanged", odisha and odisha["name"] == "Odisha")
check("zone gets one too (East India)", (find(sub_or, "IND/ES") or {}).get("name_local"))
check("curated name beats a cached machine guess (Punjab)", (find(sub_or, "NS.PB") or {}).get("name_local") == "ପଞ୍ଜାବ")
world_hi = client.get("/api/world-data?lang=hi").get_json()
check("country in Hindi: India / भारत", (find(world_hi, "O_AS_IND") or {}).get("name_local") == "भारत")
check("continent in Hindi: Asia / एशिया", (find(world_hi, "O_AS") or {}).get("name_local") == "एशिया")
dist = client.get("/api/subcontinent/districts?lang=or").get_json()
check("district from a hand-checked row", (find(dist, "CS.DL.3") or {}).get("name_local") == "ଉତ୍ତର ପଶ୍ଚିମ ଦିଲ୍ଲୀ")
check("a district with no checked name gets a machine name (Step 5)", (find(dist, "CS.DL.1") or {}).get("name_local"))
vil = client.get("/api/india-villages/CS.DL.3.4?lang=or").get_json()
check("village from a cached transliteration", vil["villages"][0].get("name_local") == "ରୋହିଣୀ")
ur = client.get("/api/subcontinent?lang=ur").get_json()
check("Urdu native name present (Odisha)", (find(ur, "ES.OR") or {}).get("name_local"))
client.set_cookie("qm_lang", "en")
en = client.get("/api/subcontinent?lang=en").get_data(as_text=True)
check("English request: no name_local anywhere", "name_local" not in en)
conn = appmod.get_db()
# Since Step 5 a place with no name yet gets a machine name, cached once; nothing better is replaced.
check("the hand-checked and curated names were not replaced",
      conn.execute("SELECT source FROM location_translations WHERE location_id = 'CS.DL.3' AND lang_code = 'or'").fetchone()[0] == "manual")
conn.close()

print("Registration stores places without native names; D3 first language")
ASIA = {"id": "O_AS", "code": "AS", "name": "Asia", "name_local": "ଏସିଆ"}
INDIA = {"id": "O_AS_IND", "code": "IND", "name": "India", "name_local": "ଭାରତ"}
VILLAGE = {
    "continent": ASIA, "country": INDIA,
    "zone": {"id": "IND/CS", "name": "Central State", "name_local": "x"},
    "state": {"id": "CS.DL", "name": "Delhi", "name_local": "ଦିଲ୍ଲୀ"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi", "name_local": "ଉତ୍ତର ପଶ୍ଚିମ ଦିଲ୍ଲୀ"},
    "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24", "name_local": "ରୋହିଣୀ"},
}
BIRTH = {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")}
_n = [0]


def register(language):
    _n[0] += 1
    with client.session_transaction() as sess:
        sess.clear()
    return client.post("/api/auth/register", json={
        "name": f"Lang Test {_n[0]}", "middle_name": "", "gender": "female", "dob": f"199{_n[0]}-03-03",
        "tob": "06:30", "tob_unknown": False, "language": language, "religion_belief": "",
        "email": "", "phone": "", "pin": "12345", "assisted": False, "referred_by_public_id": "",
        "birth_location": BIRTH, "present_location": VILLAGE,
    })


def stored(res):
    conn = appmod.get_db()
    row = conn.execute("SELECT birth_location_json, present_location_json, preferred_language FROM users WHERE private_id_9digit = ?",
                       (res.get_json()["private_code"],)).fetchone()
    conn.close()
    return row


res = register("Odia")
check(f"Odia speaker registers (got {res.status_code})", res.status_code == 201)
if res.status_code == 201:
    row = stored(res)
    check("no name_local stored in either place", "name_local" not in row["birth_location_json"] + row["present_location_json"])
    check("English names stored as before", json.loads(row["present_location_json"])["village"]["name"] == "Rohini Sector 24")
    check("preferred_language = or (dashboard opens in Odia, D3)", row["preferred_language"] == "or")
    dash = client.get("/dashboard", follow_redirects=True)
    check("the new member's dashboard is drawn in Odia", '<html lang="or"' in dash.get_data(as_text=True))
res = register("English")
if res.status_code == 201:
    check("English speaker: preferred_language left unset", stored(res)["preferred_language"] is None)
res = register("Pashto")
if res.status_code == 201:
    check("language without interface text (Pashto): left unset", stored(res)["preferred_language"] is None)
res = register("Nepali")
if res.status_code == 201:
    check("Nepali, now finished: stored as the interface language", stored(res)["preferred_language"] == "ne")

print("/register page")
client.set_cookie("qm_lang", "or")
with client.session_transaction() as sess:
    sess.clear()
page = client.get("/register").get_data(as_text=True)
check("opens in the cookie's language (no English first paint)", '<html lang="or"' in page)
check("loads the loader with common + register", 'data-areas="common register"' in page)
check("religion options tagged", 'data-i18n="register.field_religion.hindu"' in page)
check("script-managed labels are not tagged (State/District/...)",
      all(f'<label class="qm-f-label" for="present-{lv}" id="present-{lv}-label">' in page for lv in ("district", "tehsil", "village")))
check("compact stepper is not tagged (register.js writes it)", '<span id="qm-stepper-compact-text">' in page)
check("no placeholder tagged twice", "data-i18n-attr=\"placeholder:" not in page or 'data-i18n-ph="reg_type_search"' not in page.split('data-i18n-attr="placeholder:')[1][:200])

print("Catalog")
with open(os.path.join(ROOT, "static", "locales", "en", "register.json"), encoding="utf-8") as f:
    reg = json.load(f)
for key in ("reg_level_province", "reg_level_dzongkhag", "reg_level_state_region", "reg_tp_cancel", "reg_tp_hint_hour",
            "reg_gps_denied", "reg_map_click", "reg_hide_pin", "reg_failed", "reg_new_village_ph"):
    check(f"register has {key}", key in reg)

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASSED")
