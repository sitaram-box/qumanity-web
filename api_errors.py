"""API error codes and error text in the member's language (localization plan Step 9, 2026-12-07).

Every JSON error the server sends ({"error": "..."} with a 4xx/5xx status) leaves through
app.py's after_request hook, which calls localize(). That:

  1. finds the catalogue entry for the English text -- an exact match, or a match against an
     entry with {placeholders} (the message was built with an f-string), whose values it keeps;
  2. adds "error_code" (the key without its "err." prefix, e.g. "auth.pin_format") when the
     route did not already set one;
  3. swaps "error" for the same message in the request's language (g.lang), filling the
     placeholders back in. English stays exactly as the route wrote it.

So no route has to change: the English master for error text is static/locales/en/errors.json,
and scan() (run by scripts/i18n_extract.py) keeps it in step with the code by collecting every
literal error text -- {"error": "..."} in a jsonify() and raise SomethingError("...") -- from the
server's .py files. A code, once given, never changes: scan() only adds entries for new text.
Text the scan cannot see (an error built from a variable) still gets an error_code: "http.<status>".

Area "errors" is server-only: no page loads it, so it costs the browser nothing.
"""
from __future__ import annotations

import re
from pathlib import Path

import i18n_core

PREFIX = "err."
_PH_RE = re.compile(r"\{(\w+)\}")
_index = None  # (catalog_version, {english: key}, [(regex, key)])


def _build_index():
    global _index
    version = i18n_core.catalog_version() if i18n_core.catalog() else ""
    if _index is not None and _index[0] == version:
        return _index
    exact, patterns = {}, []
    for key, text in i18n_core.catalog().get("en", {}).items():
        if not key.startswith(PREFIX):
            continue
        if _PH_RE.search(text):
            parts, last, seen = [], 0, set()
            for m in _PH_RE.finditer(text):
                parts.append(re.escape(text[last:m.start()]))
                name = m.group(1)
                parts.append(f"(?P={name})" if name in seen else f"(?P<{name}>.+?)")
                seen.add(name)
                last = m.end()
            parts.append(re.escape(text[last:]))
            patterns.append((re.compile("^" + "".join(parts) + "$", re.S), key))
        else:
            exact.setdefault(text, key)
    # Longest English first, so "X not found for {id}" wins over a looser "{what} not found".
    patterns.sort(key=lambda p: -len(p[0].pattern))
    _index = (version, exact, patterns)
    return _index


def lookup(text: str):
    """(key, values) for an English error text, or (None, None)."""
    if not isinstance(text, str) or not text:
        return None, None
    _, exact, patterns = _build_index()
    key = exact.get(text)
    if key:
        return key, {}
    for rx, key in patterns:
        m = rx.match(text)
        if m:
            return key, m.groupdict()
    return None, None


def localize(payload: dict, lang: str | None, status: int) -> bool:
    """Adds error_code and translates payload["error"] in place. Returns True if it changed anything."""
    text = payload.get("error")
    if not isinstance(text, str):
        return False
    changed = False
    code = payload.get("error_code")
    key, values = lookup(text)
    if code and PREFIX + code in i18n_core.catalog().get("en", {}):
        if key != PREFIX + code:
            # The route's own code wins; take placeholder values from its English if they match.
            key = PREFIX + code
            rx_values = _values_for(key, text)
            values = rx_values if rx_values is not None else ({} if not _PH_RE.search(i18n_core.t("en", key)) else None)
    if not code:
        payload["error_code"] = key[len(PREFIX):] if key else f"http.{int(status)}"
        changed = True
    lang = i18n_core.normalize(lang) or i18n_core.DEFAULT_LANG
    if key and values is not None and lang != i18n_core.DEFAULT_LANG:
        values = {k: _level_word(v, lang) for k, v in values.items()}
        translated = i18n_core.t(lang, key, text, **values)
        if translated != text:
            payload["error"] = translated
            changed = True
    return changed


_LEVELS = {"village", "tehsil", "district", "state", "zone", "country", "continent"}


def _level_word(value, lang):
    """A place level filled into a message ("Only people living in this village...") in the
    reader's words, using the Dashboard's own level names (dash.level.*)."""
    if isinstance(value, str) and value.lower() in _LEVELS:
        return i18n_core.t(lang, "dash.level." + value.lower(), value)
    return value


def _values_for(key, text):
    english = i18n_core.t("en", key)
    if english == text:
        return {}
    _, _, patterns = _build_index()
    for rx, k in patterns:
        if k == key:
            m = rx.match(text)
            return m.groupdict() if m else None
    return None


# ---------------------------------------------------------------------------------------------
# scan(): collect error text from the code (used by scripts/i18n_extract.py)
# ---------------------------------------------------------------------------------------------

_STR = r'(?:f?"(?:[^"\\\n]|\\.)*"|f?\'(?:[^\'\\\n]|\\.)*\')'
_STRS = rf'{_STR}(?:\s*{_STR})*'
_JSON_ERR_RE = re.compile(rf'"error"\s*:\s*\(?\s*({_STRS})\s*\)?\s*(?:,\s*"error_code"\s*:\s*"([\w.]+)")?')
_RAISE_RE = re.compile(rf'raise\s+(?:[\w.]*(?:Error|Exception|Denied|Refused|Invalid|Forbidden)\w*)\(\s*({_STRS})\s*[,)]')
_ROUTE_RE = re.compile(r'@app\.route\(\s*"([^"]+)"')
_ONE_STR_RE = re.compile(_STR)
_STOP = {"the", "a", "an", "to", "of", "is", "are", "be", "your", "you", "this", "that", "for", "in", "on",
         "and", "or", "it", "its", "with", "as", "at", "by", "has", "have", "was", "were", "please", "already"}
# Not reachable by a member's request (scripts, schedulers, data builders, internal checks).
SKIP_FILES = {"api_errors.py", "demo_data.py", "folder_connector.py", "folder_sync.py", "db.py",
              "id_generator.py", "archive_writer.py", "osm_http_core.py", "osm_proximity_core.py",
              "osm_proximity_worker.py", "pipeline_core.py", "pipeline_scheduler.py", "lunar_calendar.py",
              "election_test_scheduler.py", "test_cycle_scheduler.py", "cycle_middleware.py",
              "location_history_core.py"}  # crosswalk rule errors go to the operator running a migration script, never to a member


def _literal_text(src: str) -> str | None:
    """The joined text of adjacent string literals, f-string {expr} turned into {name}."""
    out = []
    for m in _ONE_STR_RE.finditer(src):
        lit = m.group(0)
        is_f = lit.startswith("f")
        body = lit[2:-1] if is_f else lit[1:-1]
        try:
            body = bytes(body, "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
        if is_f:
            body = body.replace("{{", "\x00").replace("}}", "\x01")
            used = {}

            def _name(mm):
                name = _ph_name(mm.group(1))
                used[name] = used.get(name, 0) + 1
                return "{" + (name if used[name] == 1 else f"{name}_{used[name]}") + "}"
            body = re.sub(r"\{([^{}]+)\}", _name, body)
            body = body.replace("\x00", "{").replace("\x01", "}")
        out.append(body)
    text = " ".join("".join(out).split())
    return text or None


def _ph_name(expr: str) -> str:
    expr = re.split(r"![rsa]|:(?![^\[]*\])", expr)[0]
    names = re.findall(r"[A-Za-z_]\w*", expr)
    skip = {"len", "str", "int", "round", "float", "join", "get", "self", "e", "lower", "upper", "strip",
            "title", "capitalize", "replace", "format", "_"}
    names = [n for n in names if n not in skip]
    return (names[-1] if names else "value").lower().lstrip("_") or "value"


def _is_message(text: str) -> bool:
    letters = re.sub(r"\{\w+\}", "", text)
    return bool(re.search(r"[A-Za-z]{2,}", letters)) and " " in text.strip()


def _domain_for(path: Path, src: str, pos: int) -> str:
    if path.name != "app.py":
        stem = path.stem
        return stem[:-5] if stem.endswith("_core") else stem
    routes = [m for m in _ROUTE_RE.finditer(src, 0, pos)]
    if not routes:
        return "app"
    segs = [s for s in routes[-1].group(1).split("/") if s and not s.startswith("<")]
    if segs and segs[0] == "api" and len(segs) > 1:
        seg = segs[1]
    else:
        seg = segs[0] if segs else "app"
    return re.sub(r"\W", "_", seg.replace("-", "_")).lower()


def _slug(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", re.sub(r"\{\w+\}", " ", text.lower().replace("'", "")))
    words = [w for w in words if w not in _STOP] or words or ["error"]
    return "_".join(words[:4])


def scan(base_dir: Path, existing: dict) -> dict:
    """{key: English} for error text in the code that existing ({key: English}, en/errors.json)
    does not hold yet. Text used in more than one place gets one key (domain "common" if the
    places are in different domains)."""
    found = {}  # English -> set of domains, in first-seen order
    route_codes = {}  # English -> code a route already gives it
    for path in sorted(base_dir.glob("*.py")):
        if path.name in SKIP_FILES:
            continue
        src = path.read_text(encoding="utf-8")
        for rx in (_JSON_ERR_RE, _RAISE_RE):
            for m in rx.finditer(src):
                text = _literal_text(m.group(1))
                if not text or not _is_message(text):
                    continue
                found.setdefault(text, set()).add(_domain_for(path, src, m.start()))
                if rx is _JSON_ERR_RE and m.group(2):
                    route_codes.setdefault(text, m.group(2))
    have_text = set(existing.values())
    taken = set(existing)
    new = {}
    for text, domains in found.items():
        if text in have_text:
            continue
        if text in route_codes:
            key = PREFIX + route_codes[text]
        else:
            domain = next(iter(domains)) if len(domains) == 1 else "common"
            base = f"{PREFIX}{domain}.{_slug(text)}"
            key, n = base, 2
            while key in taken:
                key, n = f"{base}_{n}", n + 1
        if key in taken:
            continue
        taken.add(key)
        new[key] = text
        have_text.add(text)
    return new
