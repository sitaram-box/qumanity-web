"""Interface language for every page and API response (localization plan Step 1, 2026-12-06).

No Flask imports: app.py calls these with what it already has (the signed-in user's row, the
?lang= value, the qm_lang cookie), so the same rules can be tested, and later reused by email and
the phone-app API, without a request.

Text comes from the catalog scripts/i18n_extract.py maintains:
  static/locales/en/<area>.json      the English master
  static/locales/<lang>/<area>.json  the 12 languages (a key not translated yet holds the English)
The catalog is read once, the first time it is needed, and kept in memory; reload() re-reads it.

Which language a request gets (owner decisions, 2026-12-06; the member list since 28 Dec 2026):
  signed in   users.preferred_language, if it is one of ui_languages(user): English, the mother
              tongue, and the languages of the member's present and birth places (by Indian state
              inside the 10 Public Account countries, by country elsewhere), each only once it has
              member screens. If the stored choice is no longer allowed (the member moved, or the
              retired third "daily" language), the mother tongue when allowed, else English. If it
              was never set, English. ?lang= and the cookie are ignored, so a shared link can't
              switch a member out of their own choice.
  signed out  ?lang=<code>, then the qm_lang cookie, then English. The browser's own language
              setting is not used: English is the default for every visitor.
Which languages have screens is data: the "screens" field of static/data/languages.json
("member": every member page; "public": public pages only, offered to visitors; "draft": being
written, offered to no one). Owner decision L1-L9 (28 Dec 2026) added languages beyond the 12;
each new one still needs the owner's approval before it gets a "screens" value.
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

LOCATION_LANGUAGES_FILE = BASE_DIR / "static" / "data" / "location_languages.json"

DEFAULT_LANG = "en"
# The groups of languages.json, in menu order. "world" holds every official language of the
# Global-timeline countries (scripts/build_country_languages.py), so anyone can name a mother tongue.
GROUPS = ("common", "indian", "subcontinent", "world")
SHOWN = ("public", "member")   # "screens" values that put a language in a menu
INDIAN_LANGS = ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as")


def _screens_from_file() -> dict:
    """{code: screens} for every language that has a catalogue (English included)."""
    try:
        with open(LANGUAGES_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    out = {}
    for group in GROUPS:
        for entry in data.get(group, []) if isinstance(data, dict) else []:
            if isinstance(entry, dict) and entry.get("code") and entry.get("screens"):
                out.setdefault(entry["code"], entry["screens"])
    return out


SCREENS = _screens_from_file()
# Every language with a catalogue, the 12 Indian ones first in their long-standing order, then the
# others in languages.json order (drafts included, so scripts/i18n_extract.py keeps their files).
LANGS = INDIAN_LANGS + tuple(c for c in SCREENS if c != DEFAULT_LANG and c not in INDIAN_LANGS)
# What a request may be drawn in: English and every language with public or member screens.
SUPPORTED = (DEFAULT_LANG,) + tuple(c for c in LANGS if SCREENS.get(c, "member" if c in INDIAN_LANGS else None) in SHOWN)
COOKIE_NAME = "qm_lang"
COOKIE_MAX_AGE = 365 * 24 * 3600

# Urdu and Arabic are written right to left. Owner decision D8: text blocks get dir="rtl" now
# (text_dir()); the page layout itself is mirrored only once that is built and approved.
RTL_LANGS = frozenset({"ur", "ar", "fa", "ps", "prs", "sd", "dv", "bal", "skr", "he"})
MIRRORED_LAYOUT_LANGS: frozenset = frozenset()

_VAR_RE = re.compile(r"\{(\w+)\}")
_lock = threading.Lock()
_catalog: dict | None = None
_languages: dict | None = None
_all_languages: dict | None = None
_place_table: dict | None = None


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
    global _catalog, _languages, _all_languages, _place_table
    with _lock:
        _catalog, _languages, _all_languages, _place_table = None, None, None, None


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


def _every_language() -> dict:
    """{English name: {code, name, native, group}} for every language in static/data/languages.json,
    with or without screens (the mother-tongue list)."""
    global _all_languages
    if _all_languages is None:
        data = _read_json(LANGUAGES_FILE)
        out = {}
        for group in GROUPS:
            for entry in data.get(group, []):
                if isinstance(entry, dict) and entry.get("name") and entry["name"] not in out:
                    out[entry["name"]] = {"code": entry.get("code"), "name": entry["name"],
                                          "native": entry.get("native") or entry["name"], "group": group}
        _all_languages = out
    return _all_languages


def _language_list() -> dict:
    """{English name: {code, name, native}} for the languages a page can be drawn in (SUPPORTED)."""
    global _languages
    if _languages is None:
        _languages = {name: {"code": l["code"], "name": name, "native": l["native"]}
                      for name, l in _every_language().items() if l["code"] in SUPPORTED}
    return _languages


def screens(code) -> str | None:
    """How far a language's screens reach: "member", "public", "draft" or None. English: "member"."""
    code = (code or "").strip().lower()
    if code == DEFAULT_LANG:
        return "member"
    return SCREENS.get(code) or ("member" if code in INDIAN_LANGS else None)


def language_info(code: str) -> dict | None:
    code = normalize(code)
    return next((dict(l) for l in _language_list().values() if l["code"] == code), None)


def named_language(name) -> dict | None:
    """Any language of the mother-tongue list by its English name, screens or not."""
    entry = _every_language().get(name) if name else None
    return dict(entry) if entry else None


def mother_tongue_code(user) -> str | None:
    """The code of the member's mother tongue (users.language holds its English NAME, e.g.
    "Odia"), or None when it is English or a language with no interface text."""
    name = _row_get(user, "language")
    entry = _language_list().get(name) if name else None
    if not entry or entry["code"] == DEFAULT_LANG:
        return None
    return entry["code"]


def _places() -> dict:
    global _place_table
    if _place_table is None:
        data = _read_json(LOCATION_LANGUAGES_FILE)
        _place_table = {"by_state": data.get("by_state") or {}, "by_country": data.get("by_country") or {}}
    return _place_table


def _as_location(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            data = json.loads(value)
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}
    return {}


def languages_of_place(location) -> list[str]:
    """English names of the languages spoken where `location` is (a birth/present location dict or
    its JSON text): the Indian state's own list when there is one, else the country's."""
    loc = _as_location(location)
    table = _places()
    state_id = (loc.get("state") or {}).get("id") if isinstance(loc.get("state"), dict) else None
    if state_id and table["by_state"].get(state_id):
        return list(table["by_state"][state_id])
    country = loc.get("country") if isinstance(loc.get("country"), dict) else {}
    code = (country.get("code") or (country.get("id") or "").rsplit("_", 1)[-1] or "").upper()
    return list(table["by_country"].get(code) or [])


def own_language_names(user) -> list[str]:
    """The member's own languages, by English name, without repeats: the mother tongue, then the
    languages of the present place, then of the birth place (owner decision L1, 28 Dec 2026)."""
    names = []
    for name in ([_row_get(user, "language")] + languages_of_place(_row_get(user, "present_location_json"))
                 + languages_of_place(_row_get(user, "birth_location_json"))):
        if name and name not in names:
            names.append(name)
    return names


def ui_languages(user) -> list[dict]:
    """The languages a signed-in member may switch between: English first, then their own languages
    (own_language_names) that have member screens. Indian languages reach a member only through
    their mother tongue or their places, so a member from Spain is never offered Hindi.
    Each entry: {code, name, native, kind}, kind = "english" | "mother" | "place"."""
    out = [dict(language_info(DEFAULT_LANG) or {"code": "en", "name": "English", "native": "English"}, kind="english")]
    seen = {DEFAULT_LANG}
    mother = _row_get(user, "language")
    for name in own_language_names(user):
        entry = _every_language().get(name)
        code = entry and entry["code"]
        if not code or code in seen or screens(code) != "member" or code not in SUPPORTED:
            continue
        seen.add(code)
        out.append(dict(language_info(code), kind="mother" if name == mother else "place"))
    return out


def waiting_languages(user) -> list[dict]:
    """The member's own languages that have no member screens yet ({code, name, native}), for the
    one-line "being added" note under the menu (owner decision L9). English never waits."""
    offered = {l["code"] for l in ui_languages(user)}
    out = []
    for name in own_language_names(user):
        entry = _every_language().get(name)
        if not entry or entry["code"] in offered or entry["code"] == DEFAULT_LANG:
            continue
        if entry["code"] not in {l["code"] for l in out}:
            out.append({"code": entry["code"], "name": entry["name"], "native": entry["native"]})
    return out


def public_languages() -> list[dict]:
    """Everything a signed-out visitor may pick: English and every language with public or member
    screens, in languages.json order. Each entry also says its menu group: "subcontinent" (English,
    the Indian and other Sub-continent languages) or "world" (owner decision L2)."""
    return [dict(l, group="world" if _every_language()[name]["group"] == "world" else "subcontinent")
            for name, l in _language_list().items()]


def resolve_lang(user=None, param=None, cookie=None) -> str:
    """The language for one request. `user` is the signed-in member's users row (or a dict with
    the same keys), None when signed out. See the module docstring for the order."""
    if user is not None:
        allowed = [l["code"] for l in ui_languages(user)]
        preferred = normalize(_row_get(user, "preferred_language"))
        if preferred in allowed:
            return preferred
        if _row_get(user, "preferred_language"):
            mother = mother_tongue_code(user)
            return mother if mother in allowed else DEFAULT_LANG
        return DEFAULT_LANG
    return normalize(param) or normalize(cookie) or DEFAULT_LANG


def _row_get(row, key):
    if row is None:
        return None
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


# ---------- Drawing a page in its language (localization plan Step 3, 2026-12-06) ----------
# Templates keep their English text and mark it with data-i18n attributes (the same marks
# static/js/qm_i18n.js uses to switch language live). translate_html() runs over a rendered page
# before it is sent and swaps each marked text for its translation, so a visitor sees their own
# language from the first paint, with no English flash. It only swaps text that still reads
# exactly as the English master says: anything a template filled in from data stays as it is.
#   data-i18n="key"        the element's text (an element with no child elements)
#   data-i18n-html="key"   the element's content, which may hold <b>, <em>, <a> and similar
#   data-i18n-attr="placeholder:key|title:key"   attribute values
# A swapped element gets data-i18n-tr (so the page script knows its English is in the catalog,
# not in the page) and, for Urdu, dir="rtl" (owner decision D8: text blocks only).

_MARKED_TAG_RE = re.compile(r"<([a-zA-Z][\w-]*)(\s[^<>]*?\bdata-i18n(?:-html|-attr)?=[^<>]*?)(/?)>")
_ATTR_RE = re.compile(r'([^\s=/>]+)(?:\s*=\s*("[^"]*"|\'[^\']*\'|[^\s"\'=<>`]+))?')
INLINE_TAGS = frozenset({"b", "strong", "em", "i", "br", "a", "small", "u", "mark", "abbr", "sup", "sub"})
_SAFE_ATTRS = {"class", "title", "href", "target", "rel"}


def _attrs(raw: str) -> list:
    """[(name, value as written -- entities still escaped -- or None, the attribute's own text)]"""
    out = []
    for m in _ATTR_RE.finditer(raw):
        value = m.group(2)
        if value is not None and value[:1] in "\"'":
            value = value[1:-1]
        out.append((m.group(1), value, m.group(0)))
    return out


def _norm(text: str) -> str:
    return " ".join(text.split())


def inner_end(src: str, pos: int, tag: str) -> int | None:
    """Where the element whose start tag ends at `pos` closes (the index of its "</tag"), counting
    nested elements of the same name. None if it never closes."""
    open_re = re.compile(r"<(/?)" + re.escape(tag) + r"\b[^>]*?(/?)>", re.I)
    depth = 1
    for m in open_re.finditer(src, pos):
        if m.group(1):
            depth -= 1
            if depth == 0:
                return m.start()
        elif not m.group(2):
            depth += 1
    return None


def sanitize_inline(markup: str, allowed_hrefs=()) -> str:
    """Translated inline markup, cut down to INLINE_TAGS with class/title attributes and, on <a>,
    only an href the English text itself had. Everything else is kept as escaped text."""
    from html.parser import HTMLParser
    import html as _html
    out = []
    hrefs = set(allowed_hrefs)

    class _P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in INLINE_TAGS:
                return
            keep = []
            for k, v in attrs:
                if k not in _SAFE_ATTRS or v is None:
                    continue
                if k == "href" and v not in hrefs:
                    continue
                keep.append(f' {k}="{_html.escape(v, quote=True)}"')
            out.append(f"<{tag}{''.join(keep)}>")

        def handle_endtag(self, tag):
            if tag in INLINE_TAGS and tag != "br":
                out.append(f"</{tag}>")

        def handle_data(self, data):
            out.append(_html.escape(data, quote=False))

    p = _P(convert_charrefs=True)
    p.feed(markup)
    p.close()
    return "".join(out)


def translate_html(page: str, lang: str | None) -> str:
    """The rendered page with every marked English text swapped for `lang`'s translation (see above)."""
    import html as _html
    lang = normalize(lang)
    if not lang or lang == DEFAULT_LANG or "data-i18n" not in page:
        return page
    cat = catalog()
    own, en = cat.get(lang, {}), cat[DEFAULT_LANG]
    rtl = lang in RTL_LANGS

    def translation(key):
        text = own.get(key)
        return text if text and key in en and text != en[key] else None

    out, pos = [], 0
    for m in _MARKED_TAG_RE.finditer(page):
        if m.start() < pos:
            continue  # inside content already replaced
        tag, raw_attrs, selfclose = m.group(1).lower(), m.group(2), m.group(3)
        attrs = _attrs(raw_attrs)
        names = {k for k, _, _ in attrs}
        changed, new_attrs = False, []
        attr_map = {}
        for k, v, _ in attrs:
            if k == "data-i18n-attr" and v:
                for pair in v.split("|"):
                    name, _, key = pair.partition(":")
                    if name.strip() and key.strip():
                        attr_map[name.strip()] = key.strip()
        for k, v, written in attrs:
            if k in attr_map and v is not None:
                key = attr_map[k]
                tr = translation(key)
                if tr and _norm(_html.unescape(v)) == _norm(en[key]):
                    written = f'{k}="{_html.escape(tr, quote=True)}"'
                    changed = True
            new_attrs.append(written)

        body_key = next((v for k, v, _ in attrs if k == "data-i18n" and v), None)
        html_key = next((v for k, v, _ in attrs if k == "data-i18n-html" and v), None)
        content_start, content_end, new_content = m.end(), None, None
        if not selfclose and (body_key or html_key):
            if body_key:
                lt = page.find("<", content_start)
                if lt != -1 and page[lt:lt + 2 + len(tag)].lower() == f"</{tag}":
                    inner = page[content_start:lt]
                    tr = translation(body_key)
                    if tr and _norm(_html.unescape(inner)) == _norm(en[body_key]):
                        content_end, new_content = lt, _html.escape(tr, quote=False)
            else:
                end = inner_end(page, content_start, tag)
                if end is not None:
                    inner = page[content_start:end]
                    tr = translation(html_key)
                    if tr and _norm(inner) == _norm(en[html_key]):
                        hrefs = [_html.unescape(v) for k, v, _ in _attrs(" ".join(re.findall(r"<a\b([^>]*)>", inner))) if k == "href" and v]
                        content_end, new_content = end, sanitize_inline(tr, hrefs)

        if not changed and new_content is None:
            continue
        if new_content is not None:
            new_attrs.append("data-i18n-tr")
            if rtl and "dir" not in names:
                new_attrs.append('dir="rtl"')
        rebuilt = "<" + m.group(1) + "".join(" " + a for a in new_attrs) + (" /" if selfclose else "") + ">"
        out.append(page[pos:m.start()])
        out.append(rebuilt)
        if new_content is not None:
            out.append(new_content)
            pos = content_end
        else:
            pos = m.end()
    out.append(page[pos:])
    return "".join(out)
