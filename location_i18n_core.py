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
