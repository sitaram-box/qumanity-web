"""Localization plan Step 3 (2026-12-06): the public pages and the Support chat in the visitor's language.

The Homepage, About, Forgot PIN, Recover ID, Terms, Privacy and the Support widget are tagged; the
server draws every tagged English text in the visitor's language before the page is sent
(i18n_core.translate_html), Urdu text blocks get dir="rtl" (D8), Terms and Privacy carry the
"English version is legally binding" line, and the script-built text (Support bot, hero map, live
numbers, sign-in errors) has catalog keys. Most translations are still English placeholders, so
this test puts its own Odia and Urdu text into the in-memory catalog.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_public_pages.py
"""
from __future__ import annotations

import copy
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
import i18n_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def en_area(area):
    with open(os.path.join(ROOT, "static", "locales", "en", f"{area}.json"), encoding="utf-8") as f:
        return json.load(f)


client = appmod.app.test_client()
PAGES = {"/": "common home", "/about": "common home about", "/forgot-pin": "common auth",
         "/recover-id": "common auth", "/terms": "common legal", "/privacy": "common legal"}

print("English pages are sent as written")
english = {}
for path in PAGES:
    english[path] = client.get(path).get_data(as_text=True)
    check(f"{path}: no swapped text in English", "data-i18n-tr" not in english[path])

print("Every public page loads the loader with its areas and shows the language menu")
for path, areas in PAGES.items():
    html = english[path]
    check(f"{path} loads qm_i18n.js with '{areas}'", re.search(r'js/qm_i18n\.js[^"]*" data-areas="' + areas + '"', html))
    check(f"{path} has the language menu", "data-qm-lang-picker" in html)

# Odia and Urdu text for a few keys of each page (the real files mostly hold English for now).
cat = copy.deepcopy(i18n_core.catalog())
SAMPLE = {
    "auth.page.forgot_your_pin": ("ଆପଣଙ୍କ PIN ଭୁଲିଗଲେ କି?", "اپنا PIN بھول گئے؟"),
    "legal.page.terms_of_service": ("ସେବା ସର୍ତ୍ତାବଳୀ", "شرائطِ خدمت"),
    "legal.english_governs": ("ଇଂରାଜୀ ସଂସ୍କରଣ ହିଁ ଆଇନତଃ ବାଧ୍ୟତାମୂଳକ।", "انگریزی نسخہ ہی قانونی طور پر لازم ہے۔"),
    "about.page.home": ("ମୂଳ ପୃଷ୍ଠା", "ہوم"),
    "support.cat.query": ("ଏକ ପ୍ରଶ୍ନ", "ایک سوال"),
}
for key, (odia, urdu) in SAMPLE.items():
    cat["or"][key], cat["ur"][key] = odia, urdu
# Two keys forced back to English, so the "untranslated text" checks below do
# not depend on how far the real catalogs have got.
UNTRANSLATED = ("auth.page.we_ll_send_a_one", "legal.page.what_qumanity_is")
for key in UNTRANSLATED:
    for lang in ("or", "ur"):
        cat[lang][key] = cat["en"][key]
i18n_core._catalog = cat

print("Odia: tagged text is drawn in Odia before the page is sent")
fp = client.get("/forgot-pin?lang=or").get_data(as_text=True)
check("Forgot PIN heading in Odia, marked as swapped", re.search(r'<h1 data-i18n="auth.page.forgot_your_pin"[^>]*data-i18n-tr[^>]*>ଆପଣଙ୍କ PIN ଭୁଲିଗଲେ କି\?</h1>', fp))
check("an untranslated text stays English", "We'll send a one-time code to the phone or email on your account." in fp)
check("<html lang> is or, page layout stays ltr", '<html lang="or" dir="ltr">' in fp)
check("Odia text gets no rtl", 'dir="rtl"' not in fp)
terms = client.get("/terms?lang=or").get_data(as_text=True)
check("Terms title in Odia", "ସେବା ସର୍ତ୍ତାବଳୀ" in terms)
check("Terms carries the English-is-binding line in Odia", re.search(r'class="fm-para qm-legal-notice" data-i18n="legal.english_governs"[^>]*>ଇଂରାଜୀ', terms))

print("Urdu: translated text blocks run right to left, the page itself stays ltr (D8)")
ur = client.get("/terms?lang=ur").get_data(as_text=True)
check("<html> stays ltr", '<html lang="ur" dir="ltr">' in ur)
check("translated title has dir=rtl", re.search(r'<h2 data-i18n="legal.page.terms_of_service"[^>]*dir="rtl"[^>]*>شرائطِ خدمت</h2>', ur))
check("the binding-English line has dir=rtl", re.search(r'data-i18n="legal.english_governs"[^>]*dir="rtl"', ur))
check("an untranslated English paragraph gets no rtl", re.search(r'<h3 data-i18n="legal.page.what_qumanity_is" class="fm-heading">What Qumanity is</h3>', ur))
about_ur = client.get("/about?lang=ur").get_data(as_text=True)
check("About's Home button in Urdu with rtl", re.search(r'data-i18n="about.page.home"[^>]*dir="rtl"[^>]*>ہوم</a>', about_ur))
home_ur = client.get("/?lang=ur").get_data(as_text=True)
check("Support widget on the homepage is drawn too (its keys load with 'common')", '<html lang="ur"' in home_ur)

print("Pages without the loader stay wholly English")
plain = client.get("/copyright/religious-texts?lang=or").get_data(as_text=True)
check("a page without the loader is not drawn in Odia", "data-i18n-tr" not in plain)

i18n_core.reload()

print("Legal notice")
css = open(os.path.join(ROOT, "static", "css", "founders_message.css"), encoding="utf-8").read()
check("hidden when the page is English", 'html[lang="en"] .qm-legal-notice { display: none; }' in css)
for path in ("/terms", "/privacy"):
    check(f"{path} has the notice", 'data-i18n="legal.english_governs"' in english[path])
    check(f"{path} date formatted in the page's language", "data-i18n-date=" in english[path])

print("Numbers")
about = english["/about"]
check("About's 635,000+ uses data-i18n-num (Indian grouping)", '<span data-i18n-num="635000">6,35,000</span>+' in about)

print("Script-built text has catalog keys")
common, home, auth = en_area("common"), en_area("home"), en_area("auth")
for key in ("support.cat.query", "support.cat.complaint", "support.cat.proposal", "support.greeting",
            "support.ask_contact", "support.bad_contact", "support.error_generic", "support.send_failed",
            "support.sent_visitor", "signin.invalid", "signin.too_many", "signin.pin_format",
            "zodiac.sign.leo", "zodiac.element.fire"):
    check(f"common has {key}", key in common)
check("support.sent_visitor keeps the {ref} slot", "{ref}" in common.get("support.sent_visitor", ""))
for key in ("home.map.humans_n", "home.map.born_india", "home.map.load_failed", "home.fact.villages",
            "home.zone.north", "home.gender.both", "home.bd.total_india", "home.sb.members_n"):
    check(f"home has {key}", key in home)
for key in ("auth.fp.code_sent", "auth.ri.found_id", "auth.ri.request_received"):
    check(f"auth has {key}", key in auth)
odia = json.load(open(os.path.join(ROOT, "static", "locales", "or", "common.json"), encoding="utf-8"))
check("sign names seeded from zodiac_terms_i18n.json (Leo in Odia)", odia.get("zodiac.sign.leo") == "ସିଂହ")

print("No English left in the Support chat script")
src = open(os.path.join(ROOT, "static", "js", "ai_support.js"), encoding="utf-8").read()
code = re.sub(r"//[^\n]*|/\*.*?\*/", "", src, flags=re.S)
loose = [s for s in re.findall(r'"([A-Z][a-z][^"]{6,})"', code) if " " in s
         if not re.search(r'T\(\s*"[\w.]+"\s*,\s*"' + re.escape(s), code)]
check("every sentence goes through T()", not loose)

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nAll passed")
