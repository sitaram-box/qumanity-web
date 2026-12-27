"""Future page and Q-Mail in the member's language (localization plan Step 9).

Checks both pages have the language button and load the right areas, every key they use is in
the English master, the Future slide list and Q-Mail screens have Hindi words, and qmail.js has
no hard-coded English left in the text it builds.

Run: python3 tests/test_i18n_future_qmail.py   (no app or database needed)
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


EN = {**table("en", "future"), **table("en", "chat"), **table("en", "common")}
HI = {**table("hi", "future"), **table("hi", "chat"), **table("hi", "common")}
future_html, qmail_html = read("templates", "future.html"), read("templates", "qmail.html")
qmail_js = read("static", "js", "qmail.js")

print("Pages load the loader and the language button")
check("future.html loads common + future", 'i18n_areas="common future"' in future_html)
check("qmail.html loads common + chat", 'i18n_areas="common chat"' in qmail_html)
for name, html in (("future.html", future_html), ("qmail.html", qmail_html)):
    check(f"{name} has the language button", "partials/_lang_picker.html" in html)
    check(f"{name} loads lang_picker.css", "css/lang_picker.css" in html)

print("Every key the pages use is catalogued")
keys = set(re.findall(r'data-i18n(?:-html)?="([\w.]+)"', future_html + qmail_html))
keys |= {k for spec in re.findall(r'data-i18n-attr="([^"]+)"', future_html + qmail_html)
         for k in (p.split(":", 1)[1] for p in spec.split("|"))}
keys |= set(re.findall(r'\bt\(\s*"([\w.]+)"', future_html + qmail_html))
keys |= set(re.findall(r'\bT\(\s*"([\w.]+)"', qmail_js))
check(f"{len(keys)} keys found", len(keys) >= 70)
missing = sorted(k for k in keys if k not in EN)
check("all keys are in the English master" + (f" (missing {missing[:5]})" if missing else ""), not missing)

print("Hindi has its own words")
rail = [k for k in EN if k.startswith("future.rail.")]
check(f"all {len(rail)} slide-list names are Hindi", len(rail) == 10 and all(DEV.search(HI.get(k, "")) for k in rail))
qm = [k for k in EN if k.startswith("chat.qmail.")]
latin_ok = {"chat.qmail.kb", "chat.qmail.page_title", "chat.qmail.title"}  # title = the brand word Q-Mail, never translated
left = [k for k in qm if k not in latin_ok and not DEV.search(HI.get(k, ""))]
check(f"Q-Mail keys are Hindi ({len(qm)} keys)" + (f" left {left[:4]}" if left else ""), not left)
check("placeholders survive", "{who}" in HI["chat.qmail.from_meta"] and "{when}" in HI["chat.qmail.reply_admin"])

print("No hard-coded English left in qmail.js")
for s in ('"(no subject)"', '"No reply yet."', '"New Message"', '"Edit Draft"',
          '"Choose a recipient from the suggestions."', '"A message body is required."'):
    check(f"{s} only as a T() fallback", qmail_js.count(s) == len(re.findall(r'T\("chat\.[\w.]+",\s*' + re.escape(s), qmail_js)))
check("no English 'From '/'To ' or ' KB)' built by hand", '"From "' not in qmail_js and '" KB)"' not in qmail_js)
check("Q-Mail redraws on a language switch", "qm-lang" in qmail_js)

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks passed.")
