#!/usr/bin/env python3
"""Adds the Future page's future.* keys and the dashboard search's search.* keys to the 12
static/locales/<code>.json files, with the English text as the value (2026-12-04, Search plan
step 6, owner decision #13: English first).

    python3 scripts/sync_ui_locale_keys.py            # add missing keys
    python3 scripts/sync_ui_locale_keys.py --check    # exit 1 if any key is missing

Where the keys come from:
  future.*  every data-i18n="future..." element in templates/future.html (its English text),
            plus the few keys static/js/future.js builds itself (FUTURE_JS_KEYS below).
  search.*  every T("search...", "English") call in static/js/search.js, plus the keys it builds
            from a level, match or gender name (SEARCH_DYNAMIC_KEYS below).

Only MISSING keys are added. A value already in a file is never changed, so once a translator
replaces the English in, say, hi.json, running this again keeps that translation. When the English
on the page changes, the old English stays in the files until someone edits or removes it there.

This is separate from scripts/build_ui_locales.py, which rewrites the files from its own table
and no longer holds every key that is in them (20 keys were added to the files by hand since).
Running that script would drop those keys and these; don't run it without merging first.
"""
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOCALES = BASE_DIR / "static" / "locales"
LANGS = ["hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"]

FUTURE_JS_KEYS = {"future.slide_of": "Slide {n} of {total}"}

SEARCH_DYNAMIC_KEYS = {
    "search.levels.earth": "Earth", "search.levels.continent": "Continents", "search.levels.country": "Countries",
    "search.levels.zone": "Zones", "search.levels.state": "States", "search.levels.district": "Districts",
    "search.levels.tehsil": "Tehsils", "search.levels.village": "Villages",
    "search.level.earth": "Earth", "search.level.continent": "Continent", "search.level.country": "Country",
    "search.level.zone": "Zone", "search.level.state": "State", "search.level.district": "District",
    "search.level.tehsil": "Tehsil", "search.level.village": "Village",
    "search.match.inside": "part of the name", "search.match.variant": "sounds like", "search.match.typo": "closest spelling",
    "search.gender.male": "Male", "search.gender.female": "Female", "search.gender.both": "Other",
}


def _js_string(raw: str) -> str:
    """The text of a double-quoted JS string literal's body (only the escapes search.js uses)."""
    return raw.replace('\\"', '"').replace("\\\\", "\\")


def future_keys() -> dict:
    html = (BASE_DIR / "templates" / "future.html").read_text(encoding="utf-8")
    keys = {}
    for key, text in re.findall(r'data-i18n="(future\.[^"]+)"[^>]*>([^<]*)<', html):
        text = " ".join(text.split())
        if key in keys and keys[key] != text:
            sys.exit(f"{key} has two different English texts in future.html: {keys[key]!r} / {text!r}")
        keys[key] = text
    keys.update(FUTURE_JS_KEYS)
    return keys


def search_keys() -> dict:
    js = (BASE_DIR / "static" / "js" / "search.js").read_text(encoding="utf-8")
    keys = {}
    for key, text in re.findall(r'T\("(search\.[a-z_.]+)",\s*"((?:[^"\\]|\\.)*)"', js):
        text = _js_string(text)
        if key in keys and keys[key] != text:
            sys.exit(f"{key} has two different English texts in search.js: {keys[key]!r} / {text!r}")
        keys[key] = text
    keys.update(SEARCH_DYNAMIC_KEYS)
    return keys


def main() -> int:
    check = "--check" in sys.argv[1:]
    wanted = {**future_keys(), **search_keys()}
    missing_total = 0
    for lang in LANGS:
        path = LOCALES / f"{lang}.json"
        table = json.loads(path.read_text(encoding="utf-8"))
        missing = {k: v for k, v in wanted.items() if k not in table}
        missing_total += len(missing)
        if check or not missing:
            continue
        table.update(missing)
        path.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{lang}.json: added {len(missing)} keys ({len(table)} now)")
    if check:
        print(f"{len(wanted)} future.*/search.* keys; {missing_total} missing across {len(LANGS)} files")
        return 1 if missing_total else 0
    if not missing_total:
        print(f"all {len(wanted)} future.*/search.* keys already present in {len(LANGS)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
