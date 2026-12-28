"""Place names in the reader's language (2026-11-30; batch resolver, localization plan Step 5, 2026-12-06).

Location names (continent/country/zone/state/district/tehsil/village) are stored in English only --
in static JSON for continent down to tehsil and in the india_villages table for villages. A
place's name in one of the 12 interface languages comes from the best source there is, highest
first (owner-approved quality ladder):

  manual   a name a person checked and fixed: location_translations rows with source='manual'
           (the hand-authored seed, static/data/location_translations_seed.json, and later the
           staff "suggest a better spelling" queue, owner decision D7)
  curated  static/data/location_names_i18n.json: continents, the Sub-continent countries, India's
           zones and states, in all 12 languages (read from the file, never copied into the table)
  official a name from an official list (e.g. India's LGD directory), source='official' rows,
           loaded by an import script; none are loaded yet
  machine  the English name written in the language's script, word by word, cached as
           source='machine' rows the first time a place is shown. Each word comes from the
           place_words table (a spelling for every word in India's place names, loaded from
           static/data/place_words/<lang>.tsv.gz -- see scripts/build_place_words.py); only a word
           in no list falls back to letter-by-letter transliteration (indic transliteration, no
           API key). Approximate by design, and the first thing a better source replaces

A lower source never overwrites a higher one (save_name). translate_many() resolves a whole list
in one read and stores every new machine name in one write, so a page of 300 villages costs two
statements, not 300 commits.

Machine names are made only for places inside a country (zone and below). A country or continent
has a real name in each language that transliterating its English name would get wrong
("Japan" is not "जपन"), so those wait for a curated or manual name and show in English until then.
Urdu (Perso-Arabic script) has no transliteration here either; its names come from the curated
file and manual rows only.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS location_translations (
    location_id TEXT NOT NULL,
    lang_code TEXT NOT NULL,
    translated_name TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'machine',   -- 'manual' | 'official' | 'machine' (see RANK)
    created_at TEXT NOT NULL,
    PRIMARY KEY (location_id, lang_code)
);
CREATE TABLE IF NOT EXISTS place_words (
    lang_code TEXT NOT NULL,
    word TEXT NOT NULL,                       -- lowercase English word, e.g. 'rohini'
    native TEXT NOT NULL,                     -- its spelling in lang_code's script, e.g. 'रोहिणी'
    PRIMARY KEY (lang_code, word)
) WITHOUT ROWID;
"""

# The quality ladder: a higher number is a better source. 'curated' lives in the JSON file only.
RANK = {"manual": 4, "curated": 3, "official": 2, "machine": 1}

_CURATED_FILE = Path(__file__).resolve().parent / "static" / "data" / "location_names_i18n.json"
PLACE_WORDS_DIR = Path(__file__).resolve().parent / "static" / "data" / "place_words"
_curated_cache = None
_CHUNK = 500  # ids per SELECT, under SQLite's bound-parameter limit


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _curated() -> dict:
    global _curated_cache
    if _curated_cache is None:
        try:
            with open(_CURATED_FILE, encoding="utf-8") as f:
                _curated_cache = json.load(f)
        except (OSError, ValueError):
            _curated_cache = {}
    return _curated_cache


# ---------- machine transliteration ----------

# The 11 languages indic_transliteration can write in their own script. Urdu is not among them.
_TRANSLITERATION_SCHEMES = {
    "hi": "DEVANAGARI", "mr": "DEVANAGARI", "bn": "BENGALI", "as": "BENGALI",
    "te": "TELUGU", "ta": "TAMIL", "gu": "GUJARATI", "kn": "KANNADA",
    "or": "ORIYA", "ml": "MALAYALAM", "pa": "GURMUKHI",
}
_VOWELS = "aeiou"


def _itrans_word(word: str) -> str:
    """An English-spelled Indian place name, re-spelled the way the ITRANS scheme reads it.
    English spelling is not phonetic, so this only fixes the common cases: c/ck/q/x/z/f/w,
    ee/oo, a final -y, a final long -a (Odisha, Bawana), and the inherent vowel a word written in
    English drops at its end (Bhubaneswar -> bhubaneswara, written without a dead-consonant mark)."""
    w = word.lower()
    w = w.replace("ck", "k").replace("q", "k").replace("x", "ks").replace("z", "j").replace("f", "ph").replace("w", "v")
    w = re.sub(r"c(?!h)(?=[eiy])", "s", w)
    w = re.sub(r"c(?!h)", "k", w)
    w = w.replace("ee", "I").replace("oo", "U")
    if len(w) > 2 and w.endswith("y") and w[-2] not in _VOWELS:
        w = w[:-1] + "I"
    if w.endswith("a"):
        w = w[:-1] + "A"
    if w and w[-1] not in _VOWELS + "AIU":
        w += "a"
    return w


# Roman numerals in a place name ("Tirur I", "Kalsi Ii") stay as Roman numerals, in capitals.
_ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"}
# Languages whose writing gives a word-final i its long form (Rohini -> रोहिणी, Puri -> पुरी).
_LONG_FINAL_I = {"hi", "mr", "gu", "pa", "or"}


def _rule_word(word: str, lang_code: str, scheme) -> str:
    """One word in no word list, letter by letter (the old rules)."""
    from indic_transliteration import sanscript
    from indic_transliteration.sanscript import transliterate
    w = _itrans_word(word)
    if lang_code in _LONG_FINAL_I and len(w) > 2 and w.endswith("i") and w[-2] not in _VOWELS:
        w = w[:-1] + "I"
    return transliterate(w, sanscript.ITRANS, scheme)


def _transliterate_fallback(english_name: str, lang_code: str, words: dict | None = None) -> str | None:
    """Best-effort, offline, no API key. `words` is {lowercase English word: spelling} from the
    place_words table (see place_words_for); a word found there is used as it is, a Roman numeral
    stays in capitals, and any other word is spelled letter by letter. Only letters change; digits
    stay 0-9 (owner decision D5) and punctuation stays as it is. Returns None (never raises) for a
    language without a script here, or if the library is missing."""
    scheme_name = _TRANSLITERATION_SCHEMES.get(lang_code)
    if not scheme_name or not english_name or not re.search(r"[A-Za-z]", english_name):
        return None
    words = words or {}
    try:
        from indic_transliteration import sanscript
        scheme = getattr(sanscript, scheme_name)
        out = []
        for p in re.split(r"([A-Za-z]+)", english_name):
            if not p.isalpha():
                out.append(p)
                continue
            low = p.lower()
            if low in words:
                out.append(words[low])
            elif low in _ROMAN and (p.isupper() or p[0].isupper()) and (len(p) > 1 or p == "I"):
                out.append(p.upper())
            else:
                out.append(_rule_word(p, lang_code, scheme))
        return "".join(out) or None
    except Exception:
        return None


# In a district's name the compass words are translated, not spelled out, as Hindi writes them
# ("North West Delhi" -> उत्तर पश्चिमी दिल्ली, "East Godavari" -> पूर्वी गोदावरी, "New Delhi" -> नई
# दिल्ली). Village and tehsil names keep the spelled-out word.
_DISTRICT_WORDS = {
    "hi": {"north": "उत्तर", "south": "दक्षिण", "east": "पूर्वी", "eastern": "पूर्वी", "west": "पश्चिमी",
           "central": "मध्य", "middle": "मध्य", "new": "नई", "and": "और"},
}


def _is_district(location_id: str) -> bool:
    """District ids have three parts (CS.DL.3); tehsils four, villages five."""
    return isinstance(location_id, str) and location_id.count(".") == 2 and not location_id.startswith("O_")


def _name_words(name: str) -> set:
    return {w.lower() for w in re.findall(r"[A-Za-z]+", name or "")}


def place_words_for(conn, words, lang_code: str) -> dict:
    """{lowercase word: spelling} from place_words for the words given, one SELECT per 500.
    {} if the table is missing (a database before migration 086) or the language has no list."""
    if conn is None or lang_code not in _TRANSLITERATION_SCHEMES:
        return {}
    ws = sorted({w.lower() for w in words if w})
    found = {}
    try:
        for i in range(0, len(ws), _CHUNK):
            chunk = ws[i:i + _CHUNK]
            marks = ",".join("?" * len(chunk))
            for r in conn.execute(
                    f"SELECT word, native FROM place_words WHERE lang_code = ? AND word IN ({marks})",
                    [lang_code, *chunk]):
                found[r[0]] = r[1]
    except Exception:
        return {}
    return found


def load_place_words(conn, lang_code: str) -> int:
    """Replaces lang_code's rows in place_words with static/data/place_words/<lang>.tsv.gz.
    Returns the number of words loaded (0 if there is no file for the language). The caller commits."""
    import gzip
    path = PLACE_WORDS_DIR / f"{lang_code}.tsv.gz"
    if not path.is_file():
        return 0
    conn.executescript(SCHEMA)
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            word, _, native = line.rstrip("\n").partition("\t")
            if word and native:
                rows.append((lang_code, word, native))
    conn.execute("DELETE FROM place_words WHERE lang_code = ?", (lang_code,))
    conn.executemany("INSERT OR REPLACE INTO place_words (lang_code, word, native) VALUES (?, ?, ?)", rows)
    return len(rows)


def _machine_allowed(location_id: str) -> bool:
    """Machine names only below country level: O_<continent> and O_<continent>_<country> ids are
    continents and countries, EARTH is Earth (see the module docstring)."""
    return bool(location_id) and not location_id.startswith("O_") and location_id != "EARTH"


# ---------- the resolver ----------

def resolve_many(conn, places, lang_code: str | None, machine: bool = True) -> dict:
    """{location id: (native name, source)} for `places`, an iterable of (location id, English
    name) pairs or a {location id: English name} dict. One SELECT per 500 ids; the machine names
    made for places with no name yet are stored in one write. machine=False only reads."""
    if not lang_code or lang_code == "en":
        return {}
    pairs = places.items() if isinstance(places, dict) else places
    wanted = {}
    for loc_id, name in pairs:
        if isinstance(loc_id, str) and loc_id and isinstance(name, str) and name:
            wanted.setdefault(loc_id, name)
    if not wanted:
        return {}

    stored = {}
    ids = list(wanted)
    try:
        for i in range(0, len(ids), _CHUNK):
            chunk = ids[i:i + _CHUNK]
            marks = ",".join("?" * len(chunk))
            for r in conn.execute(
                f"SELECT location_id, translated_name, source FROM location_translations "
                f"WHERE lang_code = ? AND location_id IN ({marks})", [lang_code, *chunk]):
                stored[r["location_id"]] = (r["translated_name"], r["source"])
    except Exception:  # table not created yet (a fresh database before migration 054)
        stored = {}

    curated = _curated().get(lang_code, {})
    lexicon = {}
    if machine:
        need = set()
        for loc_id, english in wanted.items():
            if not (stored.get(loc_id) or (None,))[0] and not curated.get(loc_id) and _machine_allowed(loc_id):
                need |= _name_words(english)
        if need:
            lexicon = place_words_for(conn, need, lang_code)
    out, new_rows = {}, []
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    for loc_id, english in wanted.items():
        best = None
        row = stored.get(loc_id)
        if row and row[0]:
            best = (row[0], row[1] if row[1] in RANK else "machine")
        if curated.get(loc_id) and (best is None or RANK["curated"] > RANK[best[1]]):
            best = (curated[loc_id], "curated")
        if best is None and machine and _machine_allowed(loc_id):
            words = lexicon
            if _is_district(loc_id) and lang_code in _DISTRICT_WORDS:
                words = {**lexicon, **_DISTRICT_WORDS[lang_code]}
            made = _transliterate_fallback(english, lang_code, words)
            if made:
                best = (made, "machine")
                new_rows.append((loc_id, lang_code, made, "machine", now))
        if best:
            out[loc_id] = best
    if new_rows:
        try:
            # OR IGNORE: if another request stored a name meanwhile, theirs stays.
            conn.executemany(
                "INSERT OR IGNORE INTO location_translations (location_id, lang_code, translated_name, source, created_at) "
                "VALUES (?, ?, ?, ?, ?)", new_rows)
            conn.commit()
        except Exception:
            pass  # a read-only or busy database: the names are still returned, just not cached
    return out


def translate_many(conn, places, lang_code: str | None, machine: bool = True) -> dict:
    """{location id: native name} -- resolve_many() without the sources."""
    return {k: v[0] for k, v in resolve_many(conn, places, lang_code, machine).items()}


def save_name(conn, location_id: str, lang_code: str, name: str, source: str) -> bool:
    """Stores a place's name from `source` ('manual', 'official' or 'machine') unless a better
    source already gave one (the quality ladder: a lower source never overwrites a higher one; the
    same source may correct itself). 'curated' names live in the JSON file, not here. Returns True
    when stored. The caller commits."""
    if source not in RANK or source == "curated" or not name or not location_id or not lang_code:
        return False
    row = conn.execute(
        "SELECT source FROM location_translations WHERE location_id = ? AND lang_code = ?",
        (location_id, lang_code)).fetchone()
    if row and RANK.get(row["source"], 1) > RANK[source]:
        return False
    conn.execute(
        "INSERT OR REPLACE INTO location_translations (location_id, lang_code, translated_name, source, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (location_id, lang_code, name, source, dt.datetime.now(dt.timezone.utc).isoformat()))
    return True


def get_or_translate_location_name(conn, location_id: str | None, english_name: str, lang_code: str | None) -> str:
    """One place's name in `lang_code`, or the English name when there is none. Kept for the
    callers written before translate_many(); prefer translate_many() for more than one place."""
    if not location_id or not english_name:
        return english_name
    return translate_many(conn, [(location_id, english_name)], lang_code).get(location_id, english_name)


# ---------- adding name_local to API answers ----------

# Location ids: continents/countries (O_AS, O_AS_IND), zones (IND/CS, NPL/NP), and every id below
# (CS.DL, CS.DL.3.4.1A, NP.BA). A person, post or group id never looks like one of these.
_LOCATION_ID_RE = re.compile(r"^(O_[A-Z]{2}(_[A-Z]{3})?|[A-Z]{3}/[A-Z]{2}|[A-Z]{2}\.[A-Za-z0-9.]+)$")


def is_location_id(value) -> bool:
    return isinstance(value, str) and bool(_LOCATION_ID_RE.match(value))


def _place_nodes(data):
    """Yields (node, id key, name key, local key) for every place inside `data`: any dict whose
    "id" is a location id and has a "name", and a board's {"group_id", "group"} pair."""
    stack = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if is_location_id(node.get("id")) and isinstance(node.get("name"), str):
                yield node, "id", "name", "name_local"
            if is_location_id(node.get("group_id")) and isinstance(node.get("group"), str):
                yield node, "group_id", "group", "group_local"
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list):
            stack.extend(v for v in node if isinstance(v, (dict, list)))


def localize(conn, data, lang_code: str | None, machine: bool = True):
    """Adds "name_local" (a board's place: "group_local") to every place inside `data` that has a
    name in `lang_code` differing from its English one -- all of them resolved in one batch.
    Changes `data` in place and returns it. Additive: a client that doesn't know the field is
    unaffected, and an English request gets `data` unchanged."""
    if not lang_code or lang_code == "en":
        return data
    nodes = list(_place_nodes(data))
    if not nodes:
        return data
    names = translate_many(conn, [(n[id_key], n[name_key]) for n, id_key, name_key, _ in nodes], lang_code, machine)
    for n, id_key, name_key, local_key in nodes:
        local = names.get(n[id_key])
        if local and local != n[name_key]:
            n[local_key] = local
    return data


def without_local_names(data):
    """A copy of `data` with every "name_local" key removed, for a location a client sends back
    to be stored (registration): the native name is shown, never saved."""
    if isinstance(data, dict):
        return {k: without_local_names(v) for k, v in data.items() if k != "name_local"}
    if isinstance(data, list):
        return [without_local_names(v) for v in data]
    return data
