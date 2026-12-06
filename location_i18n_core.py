"""Lazy location-name translation (2026-11-30).

Location names (continent/country/state/district/tehsil/village) are stored in English only --
in static JSON for continent down to state/zone (static/data/subcontinent_states.json etc.) and
in the india_villages table for villages. There is no per-name translation column anywhere.

get_or_translate_location_name() is the one function every location display goes through once a
user has a non-English preferred_language: a cache hit (location_translations) returns instantly;
a miss falls back to algorithmic transliteration for the 11 Brahmic-script languages it can
support at all (see _TRANSLITERATION_SCHEMES) and caches the result so the next viewer of that
same location, in that same language, never recomputes it -- "lazy", per the feature's own name.
Anything it can't produce (an unsupported language, or a transliteration failure) returns the
English name unchanged rather than guessing.

A small hand-authored seed (source='manual', static/data/location_translations_seed.json --
India's 34 mapped states + all 10 country names, in Hindi and each state's own regional
language) is loaded once by scripts/seed_location_translations.py so the names users see most
are correct from the first request, never approximated. See that seed file's own _comment for
why it stops there -- the remaining script families (Urdu, and every non-Indian country's own
provinces) have no verified reference source yet and are deliberately left in English rather
than shipped as unverified "manual" entries.
"""
from __future__ import annotations

import datetime as dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS location_translations (
    location_id TEXT NOT NULL,
    lang_code TEXT NOT NULL,
    translated_name TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'machine',   -- 'manual' (hand-seeded) | 'machine' (transliterated on a cache miss)
    created_at TEXT NOT NULL,
    PRIMARY KEY (location_id, lang_code)
);
"""


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


# The 11 languages indic_transliteration can render into a native Brahmic script at all. Urdu
# (Perso-Arabic) and every "subcontinent" group language (Pashto, Sindhi, Nepali, Burmese,
# Sinhala, Dari, Balochi, Dzongkha, Dhivehi) use script families this library doesn't cover --
# get_or_translate_location_name() returns the English name unchanged for those rather than
# attempting a transliteration that would just be wrong.
_TRANSLITERATION_SCHEMES = {
    "hi": "DEVANAGARI", "mr": "DEVANAGARI", "bn": "BENGALI", "as": "BENGALI",
    "te": "TELUGU", "ta": "TAMIL", "gu": "GUJARATI", "kn": "KANNADA",
    "or": "ORIYA", "ml": "MALAYALAM", "pa": "GURMUKHI",
}


def _transliterate_fallback(english_name: str, lang_code: str) -> str | None:
    """Best-effort, offline, no API key -- approximate by design (see module docstring). Returns
    None (never raises) for an unsupported language or if the library itself is unavailable."""
    scheme_name = _TRANSLITERATION_SCHEMES.get(lang_code)
    if not scheme_name or not english_name:
        return None
    try:
        from indic_transliteration import sanscript
        from indic_transliteration.sanscript import transliterate
        scheme = getattr(sanscript, scheme_name)
        # Lowercased first: indic_transliteration's ITRANS parser treats capital letters as
        # retroflex-consonant markers (e.g. "T"/"D"/"N"), so an English proper noun's own
        # capitalisation badly corrupts the output otherwise.
        result = transliterate(english_name.lower(), sanscript.ITRANS, scheme)
        return result or None
    except Exception:
        return None


def get_or_translate_location_name(conn, location_id: str | None, english_name: str, lang_code: str | None) -> str:
    """The one hook every location display should call. English (or an unset language, or a
    location with no id to key the cache on) is always a no-op, returning english_name as-is."""
    if not lang_code or lang_code == "en" or not location_id or not english_name:
        return english_name
    row = conn.execute(
        "SELECT translated_name FROM location_translations WHERE location_id = ? AND lang_code = ?",
        (location_id, lang_code),
    ).fetchone()
    if row:
        return row["translated_name"]
    translated = _transliterate_fallback(english_name, lang_code)
    if not translated:
        return english_name
    conn.execute(
        "INSERT OR REPLACE INTO location_translations (location_id, lang_code, translated_name, source, created_at) "
        "VALUES (?, ?, ?, 'machine', ?)",
        (location_id, lang_code, translated, dt.datetime.now(dt.timezone.utc).isoformat()),
    )
    conn.commit()
    return translated


# ---- Native names for place lists (localization plan Step 4, 2026-12-06) ----
# Registration and the other place menus show "English / native" (owner decision D6). The native
# name comes from the best source there is, never invented on the spot:
#   1. a hand-checked row in location_translations (source='manual')
#   2. the curated table static/data/location_names_i18n.json (continents, Sub-continent countries,
#      India's zones and states, in all 12 languages)
#   3. a transliteration already cached in location_translations (source='machine')
# Reading never writes: a place with none of these simply has no native name yet. Filling the rest
# (official names, machine fallback, "suggest a better spelling") is localization plan Step 5.
import json as _json
from pathlib import Path as _Path

_CURATED_FILE = _Path(__file__).resolve().parent / "static" / "data" / "location_names_i18n.json"
_curated_cache = None


def _curated() -> dict:
    global _curated_cache
    if _curated_cache is None:
        try:
            with open(_CURATED_FILE, encoding="utf-8") as f:
                _curated_cache = _json.load(f)
        except (OSError, ValueError):
            _curated_cache = {}
    return _curated_cache


def local_names(conn, lang_code: str | None) -> dict:
    """{location id: native name} for every place that has one in `lang_code`. One query: the
    translations table is small (only names someone has looked at), and the curated file is
    read once per process."""
    if not lang_code or lang_code == "en":
        return {}
    machine, manual = {}, {}
    try:
        rows = conn.execute(
            "SELECT location_id, translated_name, source FROM location_translations WHERE lang_code = ?",
            (lang_code,),
        ).fetchall()
    except Exception:  # table not created yet (a fresh database before migration 054)
        rows = []
    for r in rows:
        (manual if r["source"] == "manual" else machine)[r["location_id"]] = r["translated_name"]
    names = dict(machine)
    names.update(_curated().get(lang_code, {}))
    names.update(manual)
    return {k: v for k, v in names.items() if v}


def add_name_local(data, names: dict):
    """Adds "name_local" to every {"id", "name"} object inside `data` (dicts and lists, any depth)
    that has a native name differing from its English one. Changes `data` in place and returns it;
    the field is additive, so a client that doesn't know it is unaffected."""
    if not names:
        return data
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            loc_id, name = node.get("id"), node.get("name")
            if isinstance(loc_id, str) and isinstance(name, str):
                local = names.get(loc_id)
                if local and local != name:
                    node["name_local"] = local
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list):
            stack.extend(v for v in node if isinstance(v, (dict, list)))
    return data


def without_local_names(data):
    """A copy of `data` with every "name_local" key removed, for a location a client sends back
    to be stored (registration): the native name is shown, never saved."""
    if isinstance(data, dict):
        return {k: without_local_names(v) for k, v in data.items() if k != "name_local"}
    if isinstance(data, list):
        return [without_local_names(v) for v in data]
    return data
