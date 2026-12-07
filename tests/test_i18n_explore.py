"""Explore and Q-Map in the member's language (localization plan Step 8, first area).

Checks the pages load the page-language loader with the "explore" area and the language button,
that every T("explore.*") / data-i18n key the two pages use is in the English master, and that
Hindi has its own words for the page (not the English placeholders).

Run: python3 tests/test_i18n_explore.py   (no app or database needed)
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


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


EN, HI = table("en", "explore"), table("hi", "explore")
explore_html, qmap_html = read("templates", "explore.html"), read("templates", "qmap.html")
explore_js, qmap_js = read("static", "js", "explore.js"), read("static", "js", "qmap.js")

print("Pages load the loader and the language button")
for name, html in (("explore.html", explore_html), ("qmap.html", qmap_html)):
    check(f"{name} loads areas common + explore", 'i18n_areas="common explore"' in html)
    check(f"{name} has the language button", 'partials/_lang_picker.html' in html)

print("Every key the pages use is catalogued")
keys = set(re.findall(r'\bT\(\s*"((?:explore|search)\.[\w.]+)"', explore_js + qmap_js))
keys |= set(re.findall(r'data-i18n(?:-html)?="(explore\.[\w.]+)"', explore_html + qmap_html))
check(f"{len(keys)} keys found", len(keys) >= 100)
missing = sorted(k for k in keys if k not in EN and not k.startswith("search.") and not k.endswith("."))
check("all explore.* keys are in en/explore.json" + (f" (missing {missing[:5]})" if missing else ""), not missing)
check("staff role names are catalogued", all(f"explore.role.{r}" in EN for r in ("mentor", "manager", "council")))

print("Hindi has its own words")
for key in ("explore.page.collective_board", "explore.ex.visiting", "explore.ex.read_only", "explore.qmap.roads",
            "explore.qmap.desc", "explore.ex.nothing_open"):
    check(f"{key} is Hindi: {HI.get(key, '')[:40]!r}", re.search(r"[ऀ-ॿ]", HI.get(key, "")))
check("placeholders survive in Hindi", "{place}" in HI["explore.ex.visiting"])
check("Q-Map attribution keeps both links", HI["explore.qmap.attribution"].count("<a href=") == 2)
check("no hard-coded English left in the old banner", "You are visiting \" + p.name" not in explore_js)

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks passed.")
