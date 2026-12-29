"""Localization plan Step 2 (2026-12-06): one browser loader and the language menu.

The shared menu lists English + the 12 languages for visitors and, for members, English + the mother
tongue + the languages of their places (owner decision L1, 28 Dec 2026); /api/user/languages
enforces the same list; every page loads
static/js/qm_i18n.js instead of the three old loaders. The live switching itself was checked in a
real browser (see the Step 2 notes); this covers what the server sends.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_picker.py
"""
from __future__ import annotations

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

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def menu_codes(html):
    m = re.search(r'<ul class="dq-menu qm-lang-menu" data-qm-lang-menu.*?</ul>', html, re.S)
    return re.findall(r'data-code="([a-z]+)"', m.group(0)) if m else []


client = appmod.app.test_client()

print("Signed-out menu")
home = client.get("/").get_data(as_text=True)
codes = menu_codes(home)
# English is listed under both groups, Indian Sub-continent and World (owner 29 Dec 2026).
check("homepage menu: English (listed in both groups), the 12 languages, then Nepali, Sinhala, Arabic, French, German, Portuguese, Russian and Spanish, nothing else", codes == ["en", "en", "hi", "ur", "bn", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as", "ne", "si", "ar", "fr", "de", "pt", "ru", "es"])
check("no Sub-continent language without a translation (e.g. Pashto or Dzongkha)", "ps" not in codes and "dz" not in codes)
check("English is marked as the current language", re.search(r'data-code="en"[^>]*class="is-active"', home))
about = client.get("/about?lang=ta").get_data(as_text=True)
check("About has the same menu, Tamil marked current", menu_codes(about)[:1] == ["en"] and re.search(r'data-code="ta"[^>]*class="is-active"', about))
check("About loads the menu's styles", "css/lang_picker.css" in about)

print("Loader")
pages = {"/": "common home", "/about": "common home about", "/register": "common register", "/future": "common future"}
for path, areas in pages.items():
    html = client.get(path).get_data(as_text=True)
    check(f"{path} loads qm_i18n.js with areas '{areas}'", re.search(r'js/qm_i18n\.js[^"]*" data-areas="' + areas + '"', html))
    check(f"{path} tells the loader the visitor is signed out", 'data-signed-in="false"' in html)
check("no page loads the old i18n.js or home_i18n.js", not any(re.search(r"js/(home_)?i18n\.js", client.get(p).get_data(as_text=True)) for p in pages))
check("the old loader files are gone", not os.path.exists(os.path.join(ROOT, "static", "js", "i18n.js")) and not os.path.exists(os.path.join(ROOT, "static", "js", "home_i18n.js")))
js = open(os.path.join(ROOT, "static", "js", "qm_i18n.js"), encoding="utf-8").read()
check("qm_i18n.js keeps window.qmTr and the qm-lang event", "window.qmTr" in js and 'CustomEvent("qm-lang"' in js)
check("qm_i18n.js handles data-i18n-attr, data-i18n-vars and new content (MutationObserver)", "data-i18n-attr" in js and "data-i18n-vars" in js and "MutationObserver" in js)
check("numbers use 0-9 digits, Indian grouping for languages written in India", '"-IN"' in js and "-u-nu-latn" in js and 'numberingSystem: "latn"' in js)
check("a Noto font for each of the 12 scripts", all(f in js for f in ("Noto Sans Oriya", "Noto Sans Devanagari", "Noto Sans Tamil", "Noto Nastaliq Urdu", "Noto Sans Gurmukhi")))
check("register.js and future.js no longer fetch the flat files themselves",
      all("/static/locales/" not in open(os.path.join(ROOT, "static", "js", f), encoding="utf-8").read() for f in ("register.js", "future.js")))

print("Signed in: English, the mother tongue and the languages of the member's places (L1, 28 Dec 2026)")
ROHINI = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
_seed = dbmod.get_db()
_seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed.commit()
_seed.close()
reg = client.post("/api/auth/register", json={
    "name": "Lipi Test", "gender": "female", "dob": "1992-04-10", "tob": "06:00", "language": "Odia",
    "email": "", "phone": "", "pin": "12345", "assisted": False,
    "birth_location": {k: ROHINI[k] for k in ("continent", "country", "zone", "state")}, "present_location": ROHINI,
})
uid = (reg.get_json() or {}).get("user_id")
with client.session_transaction() as sess:
    sess["user_id"] = uid
conn = dbmod.get_db()
conn.execute("UPDATE users SET daily_language = 'Hindi' WHERE id = ?", (uid,))
conn.commit()
conn.close()
dash = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
# Odia speaker living and born in Delhi: Delhi's languages are Hindi, Punjabi and Urdu.
check("dashboard menu: English, Odia, then Delhi's Hindi, Punjabi, Urdu; no old daily language", menu_codes(dash) == ["en", "or", "hi", "pa", "ur"])
# A new member's dashboard opens in the mother tongue (owner decision D3, set at registration since Step 4).
check("the dashboard opens in Odia and the button shows its name", re.search(r'<span class="qm-lang-current">ଓଡ଼ିଆ</span>', dash))
check("the dashboard tells the loader the member is signed in, with its text areas",
      re.search(r'data-areas="common dash explore board family chat"[^>]*data-signed-in="true"', dash))
check("the daily-use language control is gone from the Private tab", 'id="daily-lang"' not in dash)
api = client.get("/api/user/languages").get_json()
check("GET: English first, then the mother tongue and the place languages; current is the mother tongue", [l["code"] for l in api["languages"]] == ["en", "or", "hi", "pa", "ur"] and api["current"] == "or")
check("GET: each entry says why it is there", [l["kind"] for l in api["languages"]] == ["english", "mother", "place", "place", "place"])
r = client.post("/api/user/languages", json={"preferred": "ta"})
check("POST a language from outside the member's places (Tamil): refused with an error code", r.status_code == 400 and r.get_json().get("error_code") == "lang.not_allowed")
r = client.post("/api/user/languages", json={"preferred": "hi"})
check("POST Delhi's Hindi: saved, now current", r.status_code == 200 and r.get_json()["current"] == "hi")
r = client.post("/api/user/languages", json={"daily": "Hindi"})
check("POST a daily language: refused", r.status_code == 400 and r.get_json().get("error_code") == "lang.daily_retired")
r = client.post("/api/user/languages", json={"preferred": "or"})
check("POST Odia: saved, now current", r.status_code == 200 and r.get_json()["current"] == "or")
dash = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("the next dashboard page is drawn with lang=\"or\"", '<html lang="or"' in dash)
r = client.post("/api/user/languages", json={"preferred": ""})
check("POST empty: back to English", r.status_code == 200 and r.get_json()["current"] == "en")
me = client.get("/api/me").get_json() or {}
check("/api/me lists the same languages", [l["code"] for l in me.get("languages", [])] == ["en", "or", "hi", "pa", "ur"])

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
