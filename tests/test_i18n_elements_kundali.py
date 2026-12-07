"""Elements dashboard and Kundali page in the member's language (localization plan Step 8, second area).

Checks both pages load the loader and the language button, every key they use is in the English
master, zodiac terms (signs, planets, elements, nakshatras, moon phases) are catalogued with Hindi
words, and the Kundali summary sentence is built from catalogue keys.

Run: python3 tests/test_i18n_elements_kundali.py   (no app or database needed)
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


EN = {a: table("en", a) for a in ("common", "dash", "explore")}
HI = {a: table("hi", a) for a in ("common", "dash", "explore")}
EN_ALL = {k: v for t in EN.values() for k, v in t.items()}
HI_ALL = {k: v for t in HI.values() for k, v in t.items()}
el_html, kv_html = read("templates", "elements.html"), read("templates", "kundali_view.html")
nf_html = read("templates", "kundali_not_found.html")
el_js, kv_js = read("static", "js", "elements-dashboard.js"), read("static", "js", "kundali-view.js")

print("Pages load the loader and the language button")
check("elements.html loads common + explore", 'i18n_areas="common explore"' in el_html)
check("kundali_view.html loads common + dash", 'i18n_areas="common dash"' in kv_html)
for name, html in (("elements.html", el_html), ("kundali_view.html", kv_html)):
    check(f"{name} has the language button", "partials/_lang_picker.html" in html)

print("Every key the pages use is catalogued")
keys = set(re.findall(r'\bT\(\s*"([\w.]+)"', el_js + kv_js))
keys |= set(re.findall(r'data-i18n(?:-html)?="([\w.]+)"', el_html + kv_html))
keys |= set(re.findall(r'\bt\(\s*"([\w.]+)"', kv_html + nf_html))
check(f"{len(keys)} keys found", len(keys) >= 35)
missing = sorted(k for k in keys if k not in EN_ALL and not k.endswith("."))
check("all keys are in the English master" + (f" (missing {missing[:5]})" if missing else ""), not missing)

print("Zodiac terms are catalogued and Hindi")
terms = json.loads(read("static", "data", "zodiac_terms_i18n.json"))
nak = [k for k in EN["common"] if k.startswith("zodiac.nakshatra.")]
phases = [k for k in EN["common"] if k.startswith("zodiac.moon_phase.")]
check(f"27 nakshatras ({len(nak)})", len(nak) == 27)
check(f"10 moon phases incl. eclipses ({len(phases)})", len(phases) == 10)
for prefix in ("zodiac.sign.", "zodiac.planet.", "zodiac.element.", "zodiac.nakshatra.", "zodiac.moon_phase."):
    ks = [k for k in EN["common"] if k.startswith(prefix)]
    english_left = [k for k in ks if not DEV.search(HI["common"].get(k, ""))]
    check(f"{prefix}* all Hindi ({len(ks)} keys)" + (f" left {english_left[:3]}" if english_left else ""),
          ks and not english_left)
check("Rohini nakshatra is रोहिणी", HI["common"]["zodiac.nakshatra.rohini"] == "रोहिणी")
check("zodiac_terms_i18n.json still the source for signs", isinstance(terms, dict) and terms)

print("Kundali page text")
for k in ("dash.kundali_page.summary_moon_nak", "dash.kundali_page.precision_note", "dash.kundali_page.chart",
          "explore.elements.title", "explore.elements.current_phase", "explore.elements.footer_note"):
    check(f"{k} is Hindi: {HI_ALL.get(k, '')[:40]!r}", DEV.search(HI_ALL.get(k, "")))
check("summary keeps its placeholders",
      all(p in HI_ALL["dash.kundali_page.summary_moon_nak"] for p in ("{sign}", "{element}", "{moon}", "{nakshatra}")))
check("Private Account stays Latin in the heading", "Private Account" in HI_ALL["dash.kundali_page.heading"])
check("summary is built from keys, not the server's English", "summary_moon_nak" in kv_js)
check("pages redraw on a language switch", "qm-lang" in kv_js and "qm-lang" in el_js)

print()
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED")
    sys.exit(1)
print("All checks passed.")
