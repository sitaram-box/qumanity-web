"""The Vedic black-and-white theme (plan approved 2026-12-22): the on/off switch and its fonts.

A page turns black-and-white by including templates/partials/_vedic_head.html after its own
stylesheets and adding `qm-vedic` to its <body> class (see static/css/vedic.css). Home and About
never do, so they keep their own look until the owner decides on them.

QM_VEDIC_THEME (default on): set it to 0/false/off and every page renders without the theme, the
same way QM_BOARD_STRICT_OPEN works, so the theme can be turned off without a code change.

Fonts (all SIL Open Font License 1.1, loaded from Google Fonts like the existing Fraunces link):
headings and buttons use a Tiro Indic face where one exists for the script, Noto Serif otherwise;
body text uses Noto Serif for the script; IDs use Noto Sans Mono. Each page loads the Latin set plus
the current language's set; qm_i18n.js loads another language's set when the reader switches live.
"""
from __future__ import annotations

import os

_GOOGLE_CSS = "https://fonts.googleapis.com/css2?"
_TIRO = ":ital@0;1"
_NOTO = ":wght@400..700"

# Always loaded: English headings (Tiro Devanagari Sanskrit's Latin), body, IDs.
LATIN_FAMILIES = (
    "Tiro+Devanagari+Sanskrit" + _TIRO,
    "Noto+Serif:ital,wght@0,400..700;1,400..700",
    "Noto+Sans+Mono:wght@400;600",
)

# Per language: the families its headings and body need beyond the Latin set. The 12 Indian
# languages plus the later non-Latin ones; Gujarati, Odia and Malayalam have no Tiro cut, so Noto Serif serves both roles.
LANG_FAMILIES: dict[str, tuple[str, ...]] = {
    "hi": ("Tiro+Devanagari+Hindi" + _TIRO, "Noto+Serif+Devanagari" + _NOTO),
    "mr": ("Tiro+Devanagari+Marathi" + _TIRO, "Noto+Serif+Devanagari" + _NOTO),
    "bn": ("Tiro+Bangla" + _TIRO, "Noto+Serif+Bengali" + _NOTO),
    "as": ("Tiro+Bangla" + _TIRO, "Noto+Serif+Bengali" + _NOTO),
    "pa": ("Tiro+Gurmukhi" + _TIRO, "Noto+Serif+Gurmukhi" + _NOTO),
    "kn": ("Tiro+Kannada" + _TIRO, "Noto+Serif+Kannada" + _NOTO),
    "ta": ("Tiro+Tamil" + _TIRO, "Noto+Serif+Tamil" + _NOTO),
    "te": ("Tiro+Telugu" + _TIRO, "Noto+Serif+Telugu" + _NOTO),
    "gu": ("Noto+Serif+Gujarati" + _NOTO,),
    "or": ("Noto+Serif+Oriya" + _NOTO,),
    "ml": ("Noto+Serif+Malayalam" + _NOTO,),
    "ur": ("Noto+Nastaliq+Urdu" + _NOTO,),
    # Languages added by owner decision L4 (28 Dec 2026). Spanish, French, Portuguese, German and
    # Russian are covered by the Latin set (Noto Serif includes Cyrillic).
    "ne": ("Tiro+Devanagari+Hindi" + _TIRO, "Noto+Serif+Devanagari" + _NOTO),
    "si": ("Noto+Serif+Sinhala" + _NOTO,),
    "ar": ("Noto+Naskh+Arabic" + _NOTO,),
}


def enabled() -> bool:
    """The switch. On unless QM_VEDIC_THEME is 0, false, no or off."""
    return os.environ.get("QM_VEDIC_THEME", "1").strip().lower() not in {"0", "false", "no", "off"}


def _url(families) -> str:
    return _GOOGLE_CSS + "&".join("family=" + f for f in families) + "&display=swap"


def latin_font_url() -> str:
    return _url(LATIN_FAMILIES)


def lang_font_url(lang: str | None) -> str | None:
    """The extra stylesheet for a language's script, or None for English / an unknown code."""
    families = LANG_FAMILIES.get((lang or "").lower())
    return _url(families) if families else None


def all_lang_font_urls() -> dict[str, str]:
    """{lang: url} for qm_i18n.js's live switch."""
    return {code: _url(fams) for code, fams in LANG_FAMILIES.items()}
