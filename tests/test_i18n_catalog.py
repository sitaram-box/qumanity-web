"""Localization plan Step 0 (2026-12-06): the interface-text catalog.

Checks that the English master, the 12 language catalogs, the status files and the old flat files
agree with each other and with the code. No app import and no database, so it runs in a second.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_catalog.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import i18n_extract as cat  # noqa: E402

FAILS: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> None:
    print(("  ok   " if ok else "  FAIL ") + label + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILS.append(label + (f": {detail}" if detail else ""))


def load(*parts: str) -> dict:
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


def short(items) -> str:
    items = sorted(items)
    return ", ".join(items[:8]) + (f" and {len(items) - 8} more" if len(items) > 8 else "")


LOCALES = os.path.join(ROOT, "static", "locales")
VARS = re.compile(r"\{(\w+)\}")

print("Languages and files")
EXPECTED_LANGS = ["hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as", "ne", "si", "ar", "fr", "de", "pt", "ru", "es"]
check("the tool knows the 12 languages of India, Nepali, Sinhala and the six world languages", cat.LANGS == EXPECTED_LANGS)
dirs = sorted(d for d in os.listdir(LOCALES) if os.path.isdir(os.path.join(LOCALES, d)))
check("static/locales has English plus those languages, nothing else", dirs == sorted(["en"] + EXPECTED_LANGS), short(dirs))
flat = sorted(f[:-5] for f in os.listdir(LOCALES) if f.endswith(".json"))
check("one flat file per language, none for a new language", flat == sorted(EXPECTED_LANGS), short(flat))
missing_files = [f"{lang}/{a}.json" for lang in ["en"] + EXPECTED_LANGS for a in cat.AREAS
                 if not os.path.exists(os.path.join(LOCALES, lang, f"{a}.json"))]
check(f"every language has all {len(cat.AREAS)} area files", not missing_files, short(missing_files))

print("English master")
en_by_area = {a: load("static", "locales", "en", f"{a}.json") for a in cat.AREAS}
seen, dupes = {}, []
for a, table in en_by_area.items():
    for k in table:
        if k in seen:
            dupes.append(f"{k} ({seen[k]}, {a})")
        seen[k] = a
check("each key is in exactly one area", not dupes, short(dupes))
EN = {k: v for t in en_by_area.values() for k, v in t.items()}
check("every English value is non-empty text", all(isinstance(v, str) and v.strip() for v in EN.values()))
code_en, code_areas, _ = cat.scan_code()
check("every key the code uses is in the English master", set(code_areas) <= set(EN), short(set(code_areas) - set(EN)))
check("the master's English matches the code's English", all(EN[k] == v for k, v in code_en.items() if k in EN),
      short(k for k, v in code_en.items() if EN.get(k) != v))
# Plain-text values must hold "&", not "&amp;". A data-i18n-html value (Step 3) is inline HTML, where
# "&amp;" is the right spelling, so a value carrying tags is left out of this check.
check("no plain-text English value carries escaped HTML",
      not [k for k, v in EN.items() if re.search(r"&(amp|lt|gt|quot|#\d+);", v) and not re.search(r"</?[a-z]+[ >/]", v)])
check("the 209 keys missing before Step 0 are there (registration, checklist, welcome, tour)",
      {"reg_assist_banner", "gs_key", "wel_title", "tour_nav_title"} <= set(EN))

print("Language catalogs")
for lang in EXPECTED_LANGS:
    problems = []
    status = load("i18n", "status", f"{lang}.json")
    merged = {}
    for a in cat.AREAS:
        table = load("static", "locales", lang, f"{a}.json")
        if set(table) != set(en_by_area[a]):
            problems.append(f"{a}: keys differ from English ({short(set(table) ^ set(en_by_area[a]))})")
        merged.update(table)
    for k, v in merged.items():
        if not isinstance(v, str) or not v.strip():
            problems.append(f"{k} is empty")
        elif k in EN and set(VARS.findall(v)) != set(VARS.findall(EN[k])):
            problems.append(f"{k} placeholders differ")
    if set(status) != set(EN):
        problems.append("status keys differ from English")
    bad_state = [k for k, s in status.items() if s.get("state") not in cat.STATES or not s.get("en")]
    if bad_state:
        problems.append(f"bad status: {short(bad_state)}")
    wrong_todo = [k for k, s in status.items() if s.get("state") == "todo" and merged.get(k) != EN.get(k)]
    if wrong_todo:
        problems.append(f"marked todo but not English: {short(wrong_todo)}")
    flat_table = load("static", "locales", f"{lang}.json")
    if flat_table != merged:
        problems.append("flat file differs from its area files")
    check(f"{lang}: same keys as English, placeholders kept, status and flat file agree", not problems, "; ".join(problems[:3]))

print("Translations kept")
hi = load("static", "locales", "hi.json")
ta = load("static", "locales", "ta.json")
check("existing translations are untouched", hi["tab_global"] == "वैश्विक" and ta["logout"] == "வெளியேறு")
check("a split-off key keeps the translation it showed before (sign_out from logout)", hi["sign_out"] == hi["logout"])
# Since the Hindi pass, reg_assist_banner is translated; a key still in "todo" (here a brand
# name that stays Latin) keeps showing its English.
check("untranslated keys show their English", hi["dash.page.q_punch"] == EN["dash.page.q_punch"])

print("Tools")
run = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "i18n_extract.py"), "--check"], capture_output=True, text=True)
check("i18n_extract.py --check finds nothing out of date", run.returncode == 0, run.stdout.strip()[-300:])
check("build_ui_locales.py is retired (it would drop keys)",
      not os.path.exists(os.path.join(ROOT, "scripts", "build_ui_locales.py"))
      and os.path.exists(os.path.join(ROOT, "scripts", "_retired", "build_ui_locales.py")))
check("sync_ui_locale_keys.py is retired (replaced by i18n_extract.py)",
      not os.path.exists(os.path.join(ROOT, "scripts", "sync_ui_locale_keys.py")))

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
