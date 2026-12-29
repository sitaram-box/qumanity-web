"""Localization plan Step 1 (2026-12-06): the server language core.

i18n_core.t() / resolve_lang() / ui_languages(), and app.py's hooks: g.lang on every request, the
qm_lang cookie, the Jinja t() global and lang/dir on every page's <html> tag.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_core.py
"""
from __future__ import annotations

import glob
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
from flask import g, render_template_string  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


print("t(): text, fallback, placeholders")
check("English text from the master", i18n_core.t("en", "tab_global") == "Global")
check("a translated key in Hindi", i18n_core.t("hi", "tab_global") == "वैश्विक")
# Any key still marked "todo" for Odia (the catalog fills it with the English text). Picked from the
# status file so the check keeps working as more areas get translated.
import json as _json  # noqa: E402
with open(os.path.join(ROOT, "i18n", "status", "or.json"), encoding="utf-8") as _f:
    _todo_or = sorted(k for k, v in _json.load(_f).items() if v.get("state") == "todo")
check("an Odia key still marked todo exists", bool(_todo_or))
check("a key not translated yet falls back to English",
      bool(_todo_or) and i18n_core.t("or", _todo_or[0]) == i18n_core.t("en", _todo_or[0]))
check("an unknown language falls back to English", i18n_core.t("ja", "tab_global") == "Global")
check("an unknown key returns the default, else the key", i18n_core.t("hi", "zz.none", "Hello") == "Hello" and i18n_core.t("hi", "zz.none") == "zz.none")
check("placeholders are filled", i18n_core.t("en", "future.slide_of", n=2, total=12) == "Slide 2 of 12")
check("a placeholder with no value stays as it is", i18n_core.t("en", "future.slide_of", n=2) == "Slide 2 of {total}")

print("Languages")
check("English, the 12 languages of India, then the finished foreign ones (Nepali, Sinhala, Arabic, French, German, Portuguese, Russian, Spanish)", i18n_core.SUPPORTED == ("en", "hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as", "ne", "si", "ar", "fr", "de", "pt", "ru", "es"))
check("normalize keeps a supported code, drops anything else", i18n_core.normalize(" OR ") == "or" and i18n_core.normalize("ps") is None and i18n_core.normalize(None) is None)
check("the signed-out list has 21 entries, English first", [l["code"] for l in i18n_core.public_languages()][:2] == ["en", "hi"] and len(i18n_core.public_languages()) == 21)
check("Urdu text runs right to left, other text left to right", i18n_core.text_dir("ur") == "rtl" and i18n_core.text_dir("hi") == "ltr")
check("the page layout stays left to right for now (D8)", i18n_core.page_dir("ur") == "ltr")

print("ui_languages(): the 2-language rule")
check("Odia speaker: English and Odia", [l["code"] for l in i18n_core.ui_languages({"language": "Odia"})] == ["en", "or"])
check("the mother tongue entry carries its own name", i18n_core.ui_languages({"language": "Odia"})[1]["native"] == "ଓଡ଼ିଆ")
check("English speaker: English only", [l["code"] for l in i18n_core.ui_languages({"language": "English"})] == ["en"])
check("a mother tongue with no interface text (Pashto): English only", [l["code"] for l in i18n_core.ui_languages({"language": "Pashto"})] == ["en"])
check("the old third (daily) language is never offered", [l["code"] for l in i18n_core.ui_languages({"language": "Tamil", "daily_language": "Hindi"})] == ["en", "ta"])

print("resolve_lang(): the order")
R = i18n_core.resolve_lang
check("signed out, nothing set: English", R(None) == "en")
check("signed out: ?lang= wins over the cookie", R(None, "or", "hi") == "or")
check("signed out: the cookie when there is no ?lang=", R(None, None, "hi") == "hi")
check("signed out: an unsupported ?lang= falls to the cookie, then English", R(None, "ps", "hi") == "hi" and R(None, "ps", None) == "en")
check("signed in: their preferred language", R({"language": "Odia", "preferred_language": "or"}, "hi", "hi") == "or")
check("signed in, never chose: English, whatever the link or cookie says", R({"language": "Odia", "preferred_language": None}, "or", "or") == "en")
check("signed in, preference no longer allowed (old daily language): mother tongue", R({"language": "Odia", "preferred_language": "hi"}) == "or")
check("signed in, English speaker with an old daily preference: English", R({"language": "English", "preferred_language": "hi"}) == "en")

print("Pages: <html lang dir> and the cookie")
client = appmod.app.test_client()


def html_tag(path, **kw):
    res = client.get(path, **kw)
    m = re.search(r"<html[^>]*>", res.get_data(as_text=True))
    return res, (m.group(0) if m else "")


res, tag = html_tag("/")
check("homepage in English by default", 'lang="en"' in tag and 'dir="ltr"' in tag)
check("no cookie set without ?lang=", "qm_lang" not in (res.headers.get("Set-Cookie") or ""))
res, tag = html_tag("/?lang=or")
check("?lang=or: the page says lang=\"or\"", 'lang="or"' in tag)
check("?lang=or: the qm_lang cookie is set for a year, readable by the page", "qm_lang=or" in (res.headers.get("Set-Cookie") or "")
      and "Max-Age=31536000" in res.headers.get("Set-Cookie", "") and "HttpOnly" not in res.headers.get("Set-Cookie", ""))
res, tag = html_tag("/about")
check("the cookie carries to the next page (About)", 'lang="or"' in tag)
res, tag = html_tag("/register")
check("and to registration", 'lang="or"' in tag)
res, tag = html_tag("/about?lang=ur")
check("Urdu: lang=\"ur\", layout still dir=\"ltr\"", 'lang="ur"' in tag and 'dir="ltr"' in tag)
res, tag = html_tag("/about?lang=xx")
check("an unsupported ?lang= keeps the cookie's language and sets no cookie", 'lang="ur"' in tag and "qm_lang" not in (res.headers.get("Set-Cookie") or ""))
client.delete_cookie("qm_lang")
res, tag = html_tag("/about")
check("cookie gone: English again", 'lang="en"' in tag)

print("Signed in")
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
check("an Odia-speaking member registers", reg.status_code == 201)
uid = (reg.get_json() or {}).get("user_id")
with client.session_transaction() as sess:
    sess["user_id"] = uid


def set_pref(code):
    conn = dbmod.get_db()
    conn.execute("UPDATE users SET preferred_language = ? WHERE id = ?", (code, uid))
    conn.commit()
    conn.close()


set_pref(None)
client.set_cookie("qm_lang", "hi")
res, tag = html_tag("/privacy?lang=bn")
check("never chose: English, ignoring ?lang= and the cookie", 'lang="en"' in tag)
check("no cookie is written for a signed-in member", "qm_lang" not in (res.headers.get("Set-Cookie") or ""))
set_pref("or")
res, tag = html_tag("/privacy")
check("chose Odia: lang=\"or\"", 'lang="or"' in tag)
set_pref("hi")
res, tag = html_tag("/privacy")
check("Hindi, one of Delhi's languages (the member lives in Delhi): lang=\"hi\"", 'lang="hi"' in tag)
set_pref("ta")
res, tag = html_tag("/privacy")
check("an old preference outside the member's languages (Tamil): Odia, the mother tongue", 'lang="or"' in tag)

print("Jinja t() and g.lang")
with appmod.app.test_request_context("/?lang=hi"):
    appmod.app.preprocess_request()
    check("g.lang is set before the view runs", g.lang == "hi")
    check("{{ t('tab_global') }} renders in the request's language", render_template_string("{{ t('tab_global') }}") == "वैश्विक")
    check("t() with a default and a placeholder", render_template_string("{{ t('zz.none', 'Hi {name}', name='Asha') }}") == "Hi Asha")
    check("t() output is escaped like any other value", "&lt;" in render_template_string("{{ t('zz.none', '<b>') }}"))
with appmod.app.test_request_context("/api/me"):
    appmod.app.preprocess_request()
    check("API requests get g.lang too", g.lang == "en")

print("Templates")
missing = [os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "templates", "*.html"))
           if "<html" in open(p, encoding="utf-8").read() and '<html lang="{{ lang }}" dir="{{ html_dir }}"' not in open(p, encoding="utf-8").read()]
check("every full page has <html lang dir> from the request", not missing)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
