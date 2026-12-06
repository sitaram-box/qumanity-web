"""Interface language for every page and API response (localization plan Step 1, 2026-12-06).

No Flask imports: app.py calls these with what it already has (the signed-in user's row, the
?lang= value, the qm_lang cookie), so the same rules can be tested, and later reused by email and
the phone-app API, without a request.

Text comes from the catalog scripts/i18n_extract.py maintains:
  static/locales/en/<area>.json      the English master
  static/locales/<lang>/<area>.json  the 12 languages (a key not translated yet holds the English)
The catalog is read once, the first time it is needed, and kept in memory; reload() re-reads it.

Which language a request gets (owner decisions, 2026-12-06):
  signed in   users.preferred_language, if it is one of ui_languages(user) (English or the mother
              tongue). If it is set but no longer allowed (e.g. the retired third "daily"
              language), the mother tongue. If it was never set, English. ?lang= and the cookie
              are ignored, so a shared link can't switch a member out of their own choice.
  signed out  ?lang=<code>, then the qm_lang cookie, then English. The browser's own language
              setting is not used: English is the default for every visitor.
Only English and the 12 languages below exist. Do not add one without the owner's decision.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOCALES_DIR = BASE_DIR / "static" / "locales"
LANGUAGES_FILE = BASE_DIR / "static" / "data" / "languages.json"

DEFAULT_LANG = "en"
LANGS = ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as")
SUPPORTED = (DEFAULT_LANG,) + LANGS
COOKIE_NAME = "qm_lang"
COOKIE_MAX_AGE = 365 * 24 * 3600

# Urdu is written right to left. Owner decision D8: text blocks get dir="rtl" now (text_dir());
# the page layout itself is mirrored only once that is built and approved -- add "ur" here then.
RTL_LANGS = frozenset({"ur"})
MIRRORED_LAYOUT_LANGS: frozenset = frozenset()

_VAR_RE = re.compile(r"\{(\w+)\}")
_lock = threading.Lock()
_catalog: dict | None = None
_languages: dict | None = None


def _read_json(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


_version = ""


def _load_catalog() -> dict:
    global _version
    catalog, stamp = {}, hashlib.sha1()
    for lang in SUPPORTED:
        table = {}
        folder = LOCALES_DIR / lang
        if folder.is_dir():
            for path in sorted(folder.glob("*.json")):
                table.update({k: v for k, v in _read_json(path).items() if isinstance(v, str)})
                st = path.stat()
                stamp.update(f"{lang}/{path.name}:{st.st_size}:{st.st_mtime_ns};".encode())
        catalog[lang] = table
    _version = stamp.hexdigest()[:10]
    return catalog


def catalog_version() -> str:
    """A short fingerprint of the catalog files, for the ?v= on the browser's requests for them,
    so a deploy with new text is never hidden behind a cached copy."""
    catalog()
    return _version


def catalog() -> dict:
    global _catalog
    if _catalog is None:
        with _lock:
            if _catalog is None:
                _catalog = _load_catalog()
    return _catalog


def reload() -> None:
    """Re-read the catalog and the language list from disk (tests; a running server reads them once)."""
    global _catalog, _languages
    with _lock:
        _catalog, _languages = None, None


def normalize(code) -> str | None:
    """The code if it is English or one of the 12 languages, else None."""
    if not isinstance(code, str):
        return None
    code = code.strip().lower()
    return code if code in SUPPORTED else None


def t(lang: str | None, key: str, default: str | None = None, **values) -> str:
    """The text for `key` in `lang`, falling back to the English master, then to `default`, then
    to the key itself (so a missing key is visible, never a blank). {name} placeholders are
    filled from `values`; a placeholder with no value is left as it is."""
    cat = catalog()
    lang = normalize(lang) or DEFAULT_LANG
    text = cat.get(lang, {}).get(key) or cat[DEFAULT_LANG].get(key) or default or key
    if values:
        text = _VAR_RE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
    return text


def text_dir(lang: str | None) -> str:
    return "rtl" if normalize(lang) in RTL_LANGS else "ltr"


def page_dir(lang: str | None) -> str:
    """The <html dir> value: right to left only for a language whose layout mirroring is approved."""
    return "rtl" if normalize(lang) in MIRRORED_LAYOUT_LANGS else "ltr"


def _language_list() -> dict:
    """{English name: {code, name, native}} from static/data/languages.json, for the supported codes only."""
    global _languages
    if _languages is None:
        data = _read_json(LANGUAGES_FILE)
        out = {}
        for group in ("common", "indian", "subcontinent"):
            for entry in data.get(group, []):
                if isinstance(entry, dict) and entry.get("code") in SUPPORTED:
                    out[entry["name"]] = {"code": entry["code"], "name": entry["name"], "native": entry.get("native") or entry["name"]}
        _languages = out
    return _languages


def language_info(code: str) -> dict | None:
    code = normalize(code)
    return next((dict(l) for l in _language_list().values() if l["code"] == code), None)


def mother_tongue_code(user) -> str | None:
    """The code of the member's mother tongue (users.language holds its English NAME, e.g.
    "Odia"), or None when it is English or a language with no interface text."""
    name = _row_get(user, "language")
    entry = _language_list().get(name) if name else None
    if not entry or entry["code"] == DEFAULT_LANG:
        return None
    return entry["code"]


def ui_languages(user) -> list[dict]:
    """The languages a signed-in member may switch between: English, plus their mother tongue
    when it is one of the 12 (owner decision, the 2-language rule). Each entry: {code, name,
    native, kind}, kind = "english" | "mother"."""
    out = [dict(language_info(DEFAULT_LANG) or {"code": "en", "name": "English", "native": "English"}, kind="english")]
    mother = mother_tongue_code(user)
    if mother:
        out.append(dict(language_info(mother), kind="mother"))
    return out


def public_languages() -> list[dict]:
    """Everything a signed-out visitor may pick: English and the 12 languages, in languages.json order."""
    return [dict(l) for l in _language_list().values()]


def resolve_lang(user=None, param=None, cookie=None) -> str:
    """The language for one request. `user` is the signed-in member's users row (or a dict with
    the same keys), None when signed out. See the module docstring for the order."""
    if user is not None:
        allowed = [l["code"] for l in ui_languages(user)]
        preferred = normalize(_row_get(user, "preferred_language"))
        if preferred in allowed:
            return preferred
        if _row_get(user, "preferred_language"):
            return allowed[-1]
        return DEFAULT_LANG
    return normalize(param) or normalize(cookie) or DEFAULT_LANG


def _row_get(row, key):
    if row is None:
        return None
    try:
        return row[key]
    except (KeyError, IndexError):
        return None
