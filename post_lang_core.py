"""Which language a member's post is written in (board translation plan, Step 2, owner decision B4).

Every one of Qumanity's languages is written in a script of its own, except these groups:

    Devanagari  Hindi, Marathi or Nepali        Bengali script  Bengali or Assamese
    Arabic      Urdu or Arabic                  Latin           English, Spanish, French, ...

So detect() counts the letters of each script in the text (URLs, numbers, punctuation and
markup ignored) and takes the script with the most letters:

  * a script used by one language names it (Kannada script -> kn, Sinhala script -> si,
    Cyrillic -> ru, the only Cyrillic language with screens);
  * Bengali script with ৰ or ৱ is Assamese -- Bengali has neither letter;
  * Arabic script with ٹ ڈ ڑ ں ے is Urdu, and with ة ي ك (Arabic forms Urdu does not use) is Arabic;
  * otherwise a shared script goes to the author's mother tongue when it is one of the group and
    has screens, and to Hindi / Bengali / Urdu / English when it is not;
  * no letters at all (only numbers, links or emoji) gives None: the language is unknown and the
    translation engine is told to detect it.

Latin letters mean English unless the author's mother tongue is a Latin-script language with
screens, so a Hindi post typed in Latin letters ("Hinglish") is read as English; the compose box shows what was detected and the author can change it, which is
then kept as lang_source='author'. Detection is local and free: no call to any service.
"""
from __future__ import annotations

import re

import i18n_core

# (first, last) code point -> script name
_RANGES = [
    (0x0900, 0x097F, "deva"), (0xA8E0, 0xA8FF, "deva"),
    (0x0980, 0x09FF, "beng"),
    (0x0A00, 0x0A7F, "guru"),
    (0x0A80, 0x0AFF, "gujr"),
    (0x0B00, 0x0B7F, "orya"),
    (0x0B80, 0x0BFF, "taml"),
    (0x0C00, 0x0C7F, "telu"),
    (0x0C80, 0x0CFF, "knda"),
    (0x0D00, 0x0D7F, "mlym"),
    (0x0D80, 0x0DFF, "sinh"),
    (0x0400, 0x04FF, "cyrl"), (0x0500, 0x052F, "cyrl"),
    (0x0600, 0x06FF, "arab"), (0x0750, 0x077F, "arab"), (0xFB50, 0xFDFF, "arab"), (0xFE70, 0xFEFF, "arab"),
    (0x0041, 0x005A, "latn"), (0x0061, 0x007A, "latn"), (0x00C0, 0x024F, "latn"),
]
SCRIPT_LANG = {"guru": "pa", "gujr": "gu", "orya": "or", "taml": "ta", "telu": "te", "knda": "kn",
               "mlym": "ml", "sinh": "si", "cyrl": "ru"}
SHARED = {"deva": ("hi", "mr", "ne"), "beng": ("bn", "as"), "arab": ("ur", "ar"),
          "latn": ("en", "es", "fr", "pt", "de")}
ASSAMESE_ONLY = ("ৰ", "ৱ")   # ৰ ৱ
URDU_ONLY = ("ٹ", "ڈ", "ڑ", "ں", "ے")   # ٹ ڈ ڑ ں ے
ARABIC_ONLY = ("ة", "ي", "ك")         # ة ي ك (Urdu writes ی and ک)
SOURCES = ("author", "detected", "backfill")

_URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)


def _script(ch: str) -> str | None:
    cp = ord(ch)
    for lo, hi, name in _RANGES:
        if lo <= cp <= hi:
            return name
    return None


def script_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in _URL.sub(" ", text or ""):
        if not ch.isalpha() and not ("ऀ" <= ch <= "෿"):   # Indic vowel signs are not isalpha()
            continue
        s = _script(ch)
        if s:
            counts[s] = counts.get(s, 0) + 1
    return counts


def detect(text: str, mother_tongue: str | None = None) -> str | None:
    """The language code of `text`, or None when it has no letters. mother_tongue is the author's
    code (i18n_core.mother_tongue_code), used only to tell apart the languages that share a
    script (see SHARED)."""
    counts = script_counts(text)
    if not counts:
        return None
    script = max(sorted(counts), key=lambda s: counts[s])   # sorted: a tie picks the same script every time
    if script in SCRIPT_LANG:
        return SCRIPT_LANG[script]
    pair = SHARED[script]
    if script == "beng" and any(ch in (text or "") for ch in ASSAMESE_ONLY):
        return "as"
    if script == "arab":
        if any(ch in (text or "") for ch in URDU_ONLY):
            return "ur"
        if any(ch in (text or "") for ch in ARABIC_ONLY):
            return "ar"
    if mother_tongue in pair and mother_tongue in i18n_core.SUPPORTED:
        return mother_tongue
    return pair[0]


def post_text(title: str | None, content: str | None) -> str:
    return f"{title or ''}\n{content or ''}"


def author_mother_tongue(conn, user_id) -> str | None:
    row = conn.execute("SELECT language FROM users WHERE id = ?", (user_id,)).fetchone()
    return i18n_core.mother_tongue_code(row) if row else None


def resolve(conn, user_id, title, content, lang_code=None, previous=None) -> tuple[str | None, str]:
    """(lang_code, lang_source) to store for a post being created or edited.

    lang_code given by the author -> it is checked and kept as 'author'. Not given -> on an edit
    of a post whose language the author chose before, that choice stays; otherwise it is detected.
    previous is the post's current row (or a dict with lang_code / lang_source) on an edit."""
    if lang_code not in (None, ""):
        code = i18n_core.normalize(lang_code)
        if not code:
            raise ValueError("Choose one of the listed languages")
        return code, "author"
    if previous is not None and _get(previous, "lang_source") == "author" and _get(previous, "lang_code"):
        return _get(previous, "lang_code"), "author"
    return detect(post_text(title, content), author_mother_tongue(conn, user_id)), "detected"


def _get(row, key):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def describe(code: str | None) -> dict | None:
    """{code, name, native} for the compose chip, or None for an unknown language."""
    return i18n_core.language_info(code) if code else None


def choices() -> list[dict]:
    """Every language with finished screens, for the chip's "change" list."""
    return i18n_core.public_languages()
