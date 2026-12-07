"""Back Office (/office) in the staff member's language (localization plan Step 10).

Checks office.html has the language button and loads the office area, every key office.js and
office.html use is in the English master, the sidebar, queue labels, statuses and buttons have
Hindi words, and office_core builds its sidebar labels and row titles in the reader's language.

Run: python3 tests/test_i18n_office.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAILS = []
DEV = re.compile(r"[ऀ-ॿ]")


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def table(lang, area):
    return json.loads(read("static", "locales", lang, f"{area}.json"))


EN = {**table("en", "office"), **table("en", "common")}
HI = {**table("hi", "office"), **table("hi", "common")}
html, js = read("templates", "office.html"), read("static", "js", "office.js")

print("Back Office loads the loader and the language button")
check("office.html loads common + office", 'i18n_areas="common office"' in html)
check("office.html has the language button", "partials/_lang_picker.html" in html)
check("office.html loads lang_picker.css", "css/lang_picker.css" in html)
check("office.js redraws on qm-lang", '"qm-lang"' in js)

for name in ("admin_q_cards.html", "admin_database.html"):
    page = read("templates", name)
    check(f"{name} loads common + office", 'i18n_areas="common office"' in page)
    check(f"{name} has the language button", "partials/_lang_picker.html" in page)
    html += page
js += read("static", "js", "admin_database.js")

print("Every key the page uses is catalogued")
keys = set(re.findall(r'data-i18n(?:-html)?="([\w.]+)"', html))
keys |= {k for spec in re.findall(r'data-i18n-attr="([^"]+)"', html)
         for k in (p.split(":", 1)[1] for p in spec.split("|"))}
keys |= set(re.findall(r"\bt\(\s*[\"']([\w.]+)[\"']", html))
keys |= set(re.findall(r'\bT\(\s*"([\w.]+)"', js))
keys |= set(re.findall(r'\bT\(\s*"([\w.]+)"', html))
check(f"{len(keys)} keys found", len(keys) >= 250)
keys = {k for k in keys if not k.endswith(".")}  # prefix + value, listed in office_i18n.KEYS
missing = sorted(k for k in keys if k not in EN)
check("all keys are in the English master" + (f" (missing {missing[:5]})" if missing else ""), not missing)

import office_i18n  # noqa: E402

dyn_missing = sorted(k for k in office_i18n.KEYS if k not in EN)
check("office_i18n.KEYS are all in the English master", not dyn_missing)

print("Hindi has its own words for the sidebar, queues, statuses and buttons")
for prefix in ("office.queue.", "office.section.", "office.status.", "office.btn.", "office.case_status.",
               "office.source.", "office.level.", "office.qc.status.", "office.db."):
    ks = [k for k in EN if k.startswith(prefix)]
    latin = [k for k in ks if k != "office.queue.compass" and not DEV.search(HI.get(k, ""))]
    check(f"{prefix}* ({len(ks)}) in Devanagari" + (f" (not: {latin[:3]})" if latin else ""), ks and not latin)
check("Admin is written एडमिन", "एडमिन" in HI["office.role.mentor_admin"])
check("Private ID stays Latin", "Private ID" in HI["office.ar.reveal"])
for k, v in HI.items():
    if k.startswith("office.") and set(re.findall(r"\{(\w+)\}", EN[k])) != set(re.findall(r"\{(\w+)\}", v)):
        check(f"{k} keeps its placeholders", False)

print("office_core builds labels in the reader's language")
_fd, _db = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _db
os.environ["QM_DISABLE_SCHEDULER"] = "1"
import app as appmod  # noqa: E402
import office_core  # noqa: E402
from flask import g  # noqa: E402

with appmod.app.test_request_context("/office"):
    g.lang = "hi"
    check("queue label in Hindi", office_core._t("office.queue.profile_change") == HI["office.queue.profile_change"])
    check("row title fills values", office_core._t("office.row.move_to", place="X") == HI["office.row.move_to"].replace("{place}", "X"))
    check("field label in Hindi", office_core._field_label("dob") == HI["office.field.dob"])
    g.lang = "en"
    check("English stays English", office_core._t("office.queue.profile_change") == "Profile changes")
check("outside a request it is English", office_core._t("office.nav.all_open") == "All open")

os.remove(_db)
print(f"\n{len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
