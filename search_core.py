"""Universal search (2026-12-03, Location Explorer plan step 1, revised the same day).

Finds any place we hold, Earth down to Village, by name, by a misspelt name, by an old or
alternate name, or by "name, qualifier" ("Puri, Orissa"), and returns the matches grouped by level.
Used by GET /api/search; later by the /explore page, the dashboard search icon and the Back Office
Location Explorer (plan steps 2-4).

DERIVED index, in its OWN SQLite file next to the main database (<db>.search.db, or
QM_SEARCH_INDEX_PATH), attached to a request's connection as schema "qs". Rebuilt whenever its
sources change, in a background thread, into a temporary file that then replaces the old one, so
the main database is never locked for the ~20 s a full build takes, boot is not slowed, backups of
the main database do not grow, and searches keep using the previous index until the new one is
ready. It is never a source of truth and never creates, merges or renumbers a Location ID (the
two Mangol Puri Tehsils keep their own ids):
  place_search        one row per place: id, level, name, its ancestors (as their rids)
  place_search_terms  one row per word start of every name and alternate name
                      ("mangol puri" -> "mangol puri", "puri"), with its sound-alike form. Keyed
                      (level, first word?, term) so each lookup is one short index range read
  place_search_keys   every distinct full name and alternate name, once
  place_search_fuzzy  FTS5 trigram index over place_search_keys (closest-spelling pass)
  place_search_meta   the signature of the sources the index was built from
Sources: static/data/global_countries.json, subcontinent_states.json, world_states.json,
subcontinent_districts.json, the india_villages table, and place_alt_names below.

REAL data (kept, never rebuilt):
  place_alt_names     alternate names by Location ID: former names (Orissa), new official names
                      our data does not use yet (Gurugram for Gurgaon), short forms (UP). Seeded
                      once from static/data/place_alt_names_seed.json; add_alt_name() and
                      remove_alt_name() change it later (Back Office, plan step 4) and update the
                      derived index in place, with no rebuild. The search code holds no place names.

Matching, the same at every level and for alternate names as for real names:
  tier 0  exact ID typed (Location ID, Public ID, Account ID)
  tier 1  exact name                 puri -> Puri          orissa -> Odisha (former name)
  tier 2  name starts with it        puri -> Purian Kalan
  tier 3  a later word starts        puri -> Mangol Puri
  tier 5  sounds the same            poori -> Puri, shivpuree -> Shivpuri, odisa -> Odisha
          (only when tiers 1-3 found fewer than 5)
  tier 5.5 inside a word            puri -> Janakpuri, Shivpuri (2026-12-04, plan step 6, option B)
          4 letters or more, always looked for. Found through the same trigram index as tier 6
          (place_search_fuzzy, one row per distinct name), so the index is no bigger. Ranked after
          sound-alike names ("orisa" shows Odisha before Korisapadu) and before closest spelling,
          and it never changes whether tiers 5 and 6 run. Up to INSIDE_KEYS_CAP distinct names,
          shortest first, so a longer query reaches more of them.
  tier 6  closest spelling           gopalpure -> Gopalpur, bhubneswar -> Bhubaneswar
          (only when everything above found fewer than 3, none of them exact or starts-with). Two passes: the trigram index finds
          names sharing 3-letter chunks with the query, then each is scored by edit distance
          (letters added, dropped, changed or swapped) with difflib's ratio as the tie-break.
          Up to 1 slip for 4-6 letters, 2 for 7 or more.

Qualifiers: "Puri, Orissa" matches each comma-separated part on its own (all tiers, alternate
names included), then keeps only the places named like the first part whose ancestors include a
place the other parts matched. Without a comma ("puri odisha", "odisha puri") the split points are
tried when the whole phrase finds nothing at tiers 1-3. The answer says how each qualifier was read.

Order inside a level: tier, then the searcher's own District first, then the searcher's own
State, then more members, then the shorter name, then A to Z. Groups are ordered by their best
tier, then by level (Continent before Village). Three or more same-name places at one level fold
into one "group" row ("Puri, 11 villages"), expanded with level=village&exact=1.

Privacy rules this module keeps:
  * a bare 9-digit number (the shape of a Private ID, the sign-in credential) is never looked up
    anywhere, and is answered exactly like a search that found nothing
  * people found by Public ID or Account ID come back through social_core.find_person(), so
    hide_identity masking is the same as everywhere else
  * an Account ID's location chain (Zone to Village) is returned only to staff whose role covers
    that location (owner decision #7); a member gets the masked profile only
  * people are found by name only inside the searcher's Family, Friends and Second degree
    circles (owner decision #3, see search_people()); a hidden member only by their Family
"""
from __future__ import annotations

import difflib
import functools
import hashlib
import json
import re
import os
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "static" / "data"
WORLD_FILE = DATA_DIR / "global_countries.json"
STATES_FILE = DATA_DIR / "subcontinent_states.json"
WORLD_STATES_FILE = DATA_DIR / "world_states.json"   # Zones/States outside the 10 (29 Dec 2026)
DISTRICTS_FILE = DATA_DIR / "subcontinent_districts.json"
ALT_NAMES_SEED_FILE = DATA_DIR / "place_alt_names_seed.json"


def index_path() -> Path:
    if os.environ.get("QM_SEARCH_INDEX_PATH"):
        return Path(os.environ["QM_SEARCH_INDEX_PATH"])
    import db as dbmod
    return dbmod.DB_PATH.with_name(dbmod.DB_PATH.stem + ".search.db")


def attach(conn) -> bool:
    """Attach the index file to `conn` as schema 'qs' (once per connection). False if there is no
    index file yet. Every query here names the index tables without a schema; SQLite finds them
    in 'qs' because the main database has no tables of those names."""
    if any(r[1] == "qs" for r in conn.execute("PRAGMA database_list")):
        return True
    path = index_path()
    if not path.exists():
        return False
    conn.execute("ATTACH DATABASE ? AS qs", (str(path),))
    return True

# Bump when the index layout or the normalisation rules change, so every deploy rebuilds once.
INDEX_VERSION = "3"  # 3: alternate names follow the Location ID crosswalk (2026-12-22)

LEVELS = ("earth", "continent", "country", "zone", "state", "district", "tehsil", "village")
LEVEL_RANK = {lvl: i for i, lvl in enumerate(LEVELS)}  # smaller = bigger place
GLOBAL_LEVELS = ("earth", "continent", "country")
PUBLIC_LEVELS = ("zone", "state", "district", "tehsil", "village")
CHAIN_LEVELS = ("continent", "country", "zone", "state", "district", "tehsil", "village")
QUALIFIER_LEVELS = ("continent", "country", "zone", "state", "district", "tehsil")
_ANCESTOR_COLS = ("continent_id", "country_id", "zone_id", "state_id", "district_id", "tehsil_id")
_RID_COLS = tuple(c[:-3] + "_rid" for c in _ANCESTOR_COLS)  # stored as the ancestor's rid: small ints
ALT_KINDS = ("former", "official", "short", "local")

MIN_TEXT_LEN = 2
DEFAULT_GROUP_LIMIT = 3     # rows per level in the all-levels answer
DEFAULT_LEVEL_LIMIT = 20    # rows when one level is asked for
MAX_LIMIT = 50
PER_TIER_CAP = 150          # rows read per level per tier; more than any screen shows
NEAR_CAP = 30               # extra rows read from the searcher's own District
COLLAPSE_AT = 3
VARIANT_FALLBACK_BELOW = 5
FUZZY_FALLBACK_BELOW = 3
FUZZY_CANDIDATES = 300
FUZZY_KEYS_KEPT = 25
INSIDE_MIN_LEN = 4          # "pur" inside a word would match half the villages of India
INSIDE_KEYS_CAP = 1000      # distinct names containing the query, shortest first (adds ~5-15 ms)

_MATCH = {0: "id", 1: "exact", 2: "prefix", 3: "word", 5: "variant", 6: "typo"}
INSIDE_TIER = 5.5


def _match_name(tier) -> str:
    """The "match" label for a tier (5.1-5.3 are sound-alike, 5.5 is inside a word)."""
    return "inside" if tier == INSIDE_TIER else _MATCH[int(tier)]
_RANGE_END = "\U0010ffff"

SCHEMA = """
CREATE TABLE IF NOT EXISTS place_search (
    rid INTEGER PRIMARY KEY,
    id TEXT NOT NULL,
    level TEXT NOT NULL,
    level_rank INTEGER NOT NULL,
    name TEXT NOT NULL,
    continent_rid INTEGER, country_rid INTEGER, zone_rid INTEGER, state_rid INTEGER,
    district_rid INTEGER, tehsil_rid INTEGER
);
CREATE TABLE IF NOT EXISTS place_search_terms (
    level_rank INTEGER NOT NULL,
    is_first INTEGER NOT NULL,      -- 1: the term is the whole name; 0: it starts at a later word
    term TEXT NOT NULL,
    rid INTEGER NOT NULL,
    vterm TEXT NOT NULL,
    alt_id INTEGER,                 -- place_alt_names.id when the term comes from an alternate name
    PRIMARY KEY (level_rank, is_first, term, rid)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS place_search_keys (kid INTEGER PRIMARY KEY, key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS place_search_meta (key TEXT PRIMARY KEY, value TEXT);
"""
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_place_search_id ON place_search(id);
CREATE INDEX IF NOT EXISTS idx_place_search_terms_v ON place_search_terms(level_rank, is_first, vterm);
CREATE INDEX IF NOT EXISTS idx_place_search_terms_alt ON place_search_terms(alt_id) WHERE alt_id IS NOT NULL;
"""
ALT_SCHEMA = """
CREATE TABLE IF NOT EXISTS place_alt_names (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    location_id TEXT NOT NULL,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    kind TEXT NOT NULL,              -- former | official | short | local
    note TEXT,
    source TEXT NOT NULL,            -- seed | staff
    added_by INTEGER,
    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    removed_at TEXT,
    removed_by INTEGER
);
CREATE INDEX IF NOT EXISTS idx_place_alt_names_loc ON place_alt_names(location_id);
"""


# ---- normalisation ----

def norm(text: str) -> str:
    """Lower-case, accents removed, anything that is not a letter or digit becomes one space."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return " ".join(re.sub(r"[^0-9a-z]+", " ", text).split())


_DIGRAPHS = (("ph", "f"), ("bh", "b"), ("dh", "d"), ("th", "t"), ("kh", "k"), ("gh", "g"), ("jh", "j"),
             ("ch", "c"), ("sh", "s"), ("ck", "k"), ("w", "v"), ("z", "j"), ("q", "k"), ("x", "ks"))
_VOWELS = (("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("ou", "u"))


def _variant_word(word: str) -> str:
    if word.isdigit():
        return word
    for a, b in _DIGRAPHS:
        word = word.replace(a, b)
    for a, b in _VOWELS:
        word = word.replace(a, b)
    word = re.sub(r"(ey|y)$", "i", word)
    word = re.sub(r"(.)\1+", r"\1", word)
    # Hindi/Urdu names drop the short 'a' between consonants in some spellings and keep it in
    # others (Shivapuri / Shivpuri, Ramapur / Rampur): the sound-alike form drops it everywhere
    # except at the start or end of a word, so both spellings meet.
    word = re.sub(r"(?<=[^aeiou])a(?=[^aeiou])", "", word)
    return re.sub(r"(.)\1+", r"\1", word)


def variant(text: str) -> str:
    """Sound-alike key: poori -> puri, Shivapuri and Shivpuri -> svpuri, Pury -> puri."""
    return " ".join(_variant_word(w) for w in norm(text).split())


def _terms(name_key: str):
    """(term, is_first) for every word start: 'mangol puri' -> ('mangol puri', 1), ('puri', 0)."""
    words = name_key.split()
    return [(" ".join(words[i:]), 1 if i == 0 else 0) for i in range(min(len(words), 6))]


def _trigram_ok(conn) -> bool:
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp._qm_trigram_probe USING fts5(x, tokenize='trigram')")
        conn.execute("DROP TABLE IF EXISTS temp._qm_trigram_probe")
        return True
    except sqlite3.Error:
        return False


# ---- alternate names (real data) ----

def _current_place_id(conn, location_id: str) -> str:
    """The ID a place has now: a retired ID (merged or moved place) follows the crosswalk
    (location_history_core.resolve, approved rows only); any other ID comes back unchanged."""
    import location_history_core
    try:
        return location_history_core.resolve(conn, location_id) or location_id
    except Exception:
        return location_id


def ensure_alt_names(conn) -> int:
    """Create place_alt_names and add any seed rows it has never held (a row a Mentor removed is
    never re-added, because removal only sets removed_at). A seed row on a retired Location ID is
    added on the place that ID became, and counts as held if either ID already has the name, so a
    merge never brings back a dead old-ID copy. Returns the number of rows added."""
    conn.executescript(ALT_SCHEMA)
    try:
        seed = json.loads(ALT_NAMES_SEED_FILE.read_text(encoding="utf-8")).get("names", [])
    except (OSError, ValueError):
        seed = []
    added = 0
    for entry in seed:
        loc, name, kind = entry.get("location_id"), (entry.get("name") or "").strip(), entry.get("kind")
        key = norm(name)
        if not loc or not key or kind not in ALT_KINDS:
            continue
        current = _current_place_id(conn, loc)
        if conn.execute("SELECT 1 FROM place_alt_names WHERE location_id IN (?, ?) AND name_key = ?",
                        (loc, current, key)).fetchone():
            continue
        conn.execute(
            "INSERT INTO place_alt_names (location_id, name, name_key, kind, note, source) VALUES (?, ?, ?, ?, ?, 'seed')",
            (current, name, key, kind, entry.get("note")),
        )
        added += 1
    conn.commit()
    return added


def _index_alt_name(conn, alt_id, location_id, key) -> bool:
    """Add one alternate name's terms to the derived index (if it is built), on the place the
    Location ID is now (crosswalk). False when that place is not in the index."""
    if not attach(conn) or not index_ready(conn):
        return False
    location_id = _current_place_id(conn, location_id)
    rows = conn.execute("SELECT rid, level_rank FROM place_search WHERE id = ?", (location_id,)).fetchall()
    for r in rows:
        for term, first in _terms(key):
            conn.execute("INSERT OR IGNORE INTO place_search_terms VALUES (?, ?, ?, ?, ?, ?)",
                         (r[1], first, term, r[0], variant(term), alt_id))
    if rows and conn.execute("SELECT 1 FROM qs.sqlite_master WHERE name = 'place_search_fuzzy'").fetchone():
        if not conn.execute("SELECT 1 FROM place_search_keys WHERE key = ?", (key,)).fetchone():
            cur = conn.execute("INSERT INTO place_search_keys (key) VALUES (?)", (key,))
            conn.execute("INSERT INTO place_search_fuzzy (rowid, key) VALUES (?, ?)", (cur.lastrowid, key))
    return bool(rows)


def add_alt_name(conn, location_id: str, name: str, kind: str, added_by=None, note=None) -> int:
    """Teach search another name for a place. Returns the new row id. Raises ValueError with a
    message safe to show the Mentor. Updates the derived index in place; no rebuild."""
    ensure_alt_names(conn)
    attach(conn)
    key = norm(name)
    if kind not in ALT_KINDS:
        raise ValueError("Kind must be one of: " + ", ".join(ALT_KINDS))
    if len(key) < MIN_TEXT_LEN:
        raise ValueError("The name needs at least 2 letters")
    place = place_by_id(conn, location_id)
    if not place:
        raise ValueError("No place has that Location ID")
    if place["name_key"] == key:
        raise ValueError("That is already this place's own name")
    if conn.execute("SELECT 1 FROM place_alt_names WHERE location_id = ? AND name_key = ? AND removed_at IS NULL",
                    (place["id"], key)).fetchone():
        raise ValueError("This place already has that name")
    cur = conn.execute(
        "INSERT INTO place_alt_names (location_id, name, name_key, kind, note, source, added_by) "
        "VALUES (?, ?, ?, ?, ?, 'staff', ?)",
        (place["id"], name.strip(), key, kind, note, added_by),
    )
    _index_alt_name(conn, cur.lastrowid, place["id"], key)
    conn.commit()
    return cur.lastrowid


def remove_alt_name(conn, alt_id: int, removed_by=None) -> bool:
    """Stop using an alternate name (the row is kept, marked removed). True if one was removed."""
    ensure_alt_names(conn)
    cur = conn.execute("UPDATE place_alt_names SET removed_at = datetime('now'), removed_by = ? "
                       "WHERE id = ? AND removed_at IS NULL", (removed_by, alt_id))
    if cur.rowcount and attach(conn) and index_ready(conn):
        conn.execute("DELETE FROM place_search_terms WHERE alt_id = ?", (alt_id,))
    conn.commit()
    return bool(cur.rowcount)


def tidy_alt_names(conn, apply: bool = True) -> dict:
    """One-time clean-up after a merge left alternate names on retired Location IDs, or the same
    name twice on one place (migrations/067). For every live row (removed_at IS NULL):
      - on a current ID: the first row (lowest id) per place + name stays; any later copy is
        marked removed ("duplicate");
      - on a retired ID: if the place it became already has that name, the row is marked removed
        ("same_name"); otherwise the row moves to the surviving ID ("moved").
    Rows are never deleted: removed rows keep their old location_id as history. With apply=False
    nothing is written and the report says what would change. Safe to run again: a second run
    finds nothing to do. Returns {"moved": [...], "same_name": [...], "duplicate": [...]}, each
    item (row id, name, from_id, to_id). The search index is not touched here: INDEX_VERSION 3
    makes the next ensure_index() rebuild it from the tidied rows."""
    report = {"moved": [], "same_name": [], "duplicate": []}
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'place_alt_names'").fetchone():
        return report
    rows = conn.execute("SELECT id, location_id, name, name_key FROM place_alt_names "
                        "WHERE removed_at IS NULL ORDER BY id").fetchall()
    kept, stale = {}, []
    for alt_id, loc, name, key in rows:
        current = _current_place_id(conn, loc)
        if current != loc:
            stale.append((alt_id, loc, name, key, current))
        elif (loc, key) in kept:
            report["duplicate"].append((alt_id, name, loc, loc))
        else:
            kept[(loc, key)] = alt_id
    for alt_id, loc, name, key, current in stale:
        if (current, key) in kept:
            report["same_name"].append((alt_id, name, loc, current))
        else:
            kept[(current, key)] = alt_id
            report["moved"].append((alt_id, name, loc, current))
    if apply:
        for alt_id, _name, _old, new in report["moved"]:
            conn.execute("UPDATE place_alt_names SET location_id = ? WHERE id = ? AND removed_at IS NULL", (new, alt_id))
        for alt_id, *_ in report["same_name"] + report["duplicate"]:
            conn.execute("UPDATE place_alt_names SET removed_at = datetime('now') WHERE id = ? AND removed_at IS NULL",
                         (alt_id,))
        conn.commit()
    return report


def alt_names_for(conn, location_id: str) -> list:
    ensure_alt_names(conn)
    return [dict(r) for r in conn.execute(
        "SELECT id, name, kind, note, source, added_at FROM place_alt_names "
        "WHERE location_id = ? AND removed_at IS NULL ORDER BY id", (location_id,))]


# ---- building the index ----

def _file_digest(path: Path) -> str:
    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"


def _source_signature(conn) -> str:
    row = conn.execute("SELECT COUNT(*), COALESCE(MAX(rowid), 0) FROM india_villages").fetchone()
    return "|".join([INDEX_VERSION, _file_digest(WORLD_FILE), _file_digest(STATES_FILE),
                     _file_digest(WORLD_STATES_FILE), _file_digest(DISTRICTS_FILE), f"v{row[0]}:{row[1]}"])


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _iter_places(conn):
    """Yield one dict per place, parents before children. The chain shape matches
    app._resolve_location_id(), which the old LBE and the boards already use."""
    world = _load(WORLD_FILE)
    states = _load(STATES_FILE)
    world_states = _load(WORLD_STATES_FILE)
    districts = _load(DISTRICTS_FILE)

    yield {"id": "EARTH", "level": "earth", "name": "Earth"}

    country_continent = {}
    for continent in world.get("continents", []):
        cid, cname = continent.get("id"), continent.get("name")
        if not cid or not cname:
            continue
        yield {"id": cid, "level": "continent", "name": cname, "continent_id": cid}
        for c in continent.get("countries", []):
            if not c.get("id") or not c.get("name") or c["id"] in country_continent:
                continue
            country_continent[c["id"]] = cid
            yield {"id": c["id"], "level": "country", "name": c["name"], "continent_id": cid, "country_id": c["id"]}

    state_base = {}
    for country in states.get("countries", []) + world_states.get("countries", []):
        ctry_id = country.get("id")
        if not ctry_id:
            continue
        continent_id = country_continent.get(ctry_id, "O_AS")
        zone_seen = set()
        for zone in country.get("zones", []):
            for st in zone.get("states", []):
                zone_id = st.get("zone_id", zone.get("id"))
                zone_name = st.get("zone_name", zone.get("name"))
                base = {"continent_id": continent_id, "country_id": ctry_id, "zone_id": zone_id}
                if zone_id and zone_id not in zone_seen:
                    zone_seen.add(zone_id)
                    yield {**base, "id": zone_id, "level": "zone", "name": zone_name}
                state_base[st["id"]] = {**base, "state_id": st["id"]}
                yield {**base, "id": st["id"], "level": "state", "name": st["name"], "state_id": st["id"]}

    parent = {}  # tehsil id, or district id for a district with no Tehsil tier -> ancestor ids
    for state_id, entry in (districts.get("states") or {}).items():
        base = state_base.get(state_id)
        if not base:
            continue
        for d in entry.get("districts", []):
            yield {**base, "id": d["id"], "level": "district", "name": d["name"], "district_id": d["id"]}
            parent[d["id"]] = {**base, "district_id": d["id"], "tehsil_id": None}
            for t in d.get("tehsils") or []:
                yield {**base, "id": t["id"], "level": "tehsil", "name": t["name"], "district_id": d["id"],
                       "tehsil_id": t["id"]}
                parent[t["id"]] = {**base, "district_id": d["id"], "tehsil_id": t["id"]}

    # india_villages.tehsil_id holds the district id for a district with no Tehsil tier (the same
    # dual meaning /api/india-villages/<id> relies on). A village whose parent is unknown is skipped.
    # Read in chunks by rowid so the main database is never held under a long read lock.
    last = 0
    while True:
        chunk = conn.execute("SELECT rowid, id, tehsil_id, name FROM india_villages WHERE rowid > ? "
                             "ORDER BY rowid LIMIT 20000", (last,)).fetchall()
        if not chunk:
            break
        last = chunk[-1][0]
        for row in chunk:
            p = parent.get(row[2])
            if p and row[3]:
                yield {**p, "id": row[1], "level": "village", "name": row[3]}


_build_lock = threading.Lock()
_build_state = {"running": False, "last_error": None}


def build_index(conn=None) -> int:
    """Rebuild the index into a temporary file, then swap it in. `conn` is a main-database
    connection (one is opened if not given). Returns the number of places."""
    import db as dbmod
    with _build_lock:
        started = time.time()
        own = conn is None
        main = dbmod.get_db() if own else conn
        final = index_path()
        tmp = final.with_name(final.name + f".building-{os.getpid()}-{threading.get_ident()}")
        try:
            ensure_alt_names(main)
            if tmp.exists():
                tmp.unlink()
            ix = sqlite3.connect(tmp)
            try:
                ix.execute("PRAGMA journal_mode = OFF")
                ix.execute("PRAGMA synchronous = OFF")
                ix.executescript(SCHEMA)
                rid_of = {}
                places, terms, keys = [], [], set()
                for rid, p in enumerate(_iter_places(main), start=1):
                    key = norm(p["name"])
                    if not key:
                        continue
                    rank = LEVEL_RANK[p["level"]]
                    rid_of.setdefault(p["id"], []).append((rid, rank))
                    ancestors = [None if not p.get(c) or p.get(c) == p["id"] else rid_of.get(p[c], [(None, 0)])[0][0]
                                 for c in _ANCESTOR_COLS]
                    places.append((rid, p["id"], p["level"], rank, p["name"], *ancestors))
                    keys.add(key)
                    for term, first in _terms(key):
                        terms.append((rank, first, term, rid, variant(term), None))
                alts = main.execute("SELECT id, location_id, name_key FROM place_alt_names WHERE removed_at IS NULL "
                                    "ORDER BY id").fetchall()
                for alt in alts:  # a row still on a retired ID indexes on the place that ID became
                    for rid, rank in rid_of.get(alt[1]) or rid_of.get(_current_place_id(main, alt[1]), []):
                        keys.add(alt[2])
                        for term, first in _terms(alt[2]):
                            terms.append((rank, first, term, rid, variant(term), alt[0]))
                ix.executemany("INSERT INTO place_search VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", places)
                ix.executemany("INSERT OR IGNORE INTO place_search_terms VALUES (?, ?, ?, ?, ?, ?)", terms)
                ix.executemany("INSERT INTO place_search_keys (key) VALUES (?)", ((k,) for k in sorted(keys)))
                ix.executescript(INDEXES)
                if _trigram_ok(ix):
                    ix.execute("CREATE VIRTUAL TABLE place_search_fuzzy USING fts5(key, content='place_search_keys', "
                               "content_rowid='kid', tokenize='trigram')")
                    ix.execute("INSERT INTO place_search_fuzzy (place_search_fuzzy) VALUES ('rebuild')")
                else:
                    print("[search] WARNING: this SQLite has no trigram tokenizer; closest-spelling search is off")
                ix.execute("INSERT OR REPLACE INTO place_search_meta (key, value) VALUES ('signature', ?)",
                           (_source_signature(main),))
                ix.execute("INSERT OR REPLACE INTO place_search_meta (key, value) VALUES ('built_at', datetime('now'))")
                ix.commit()
            finally:
                ix.close()
            os.replace(tmp, final)  # connections that attached the old file keep reading it until they close
        finally:
            if tmp.exists():
                tmp.unlink()
            if own:
                main.close()
        _clear_caches()
        _checked["at"] = time.time()
        print(f"[search] place index built: {len(places)} places, {len(terms)} terms, {len(keys)} names "
              f"in {time.time() - started:.1f}s -> {final}")
        return len(places)


def _build_in_background():
    if _build_state["running"] or _build_lock.locked():
        return
    _build_state["running"] = True

    def run():
        try:
            build_index()
            _build_state["last_error"] = None
        except Exception as e:  # logged, never raised: the next ensure_index() tries again
            _build_state["last_error"] = str(e)
            print(f"[search] WARNING: index build failed: {e}")
        finally:
            _build_state["running"] = False

    threading.Thread(target=run, name="search-index-build", daemon=True).start()


_checked = {"at": 0.0}
SIGNATURE_RECHECK_SECONDS = 600


def ensure_index(conn, force: bool = False, background: bool = True) -> bool:
    """Attach the index to `conn`, and rebuild it if it is missing or its sources changed (checked
    at most every 10 minutes per process). With background=True (the app) the rebuild runs in a
    thread and this returns at once; with background=False (tests, scripts) it builds before
    returning. Also adds any new seed rows of place_alt_names. Returns True if it built here."""
    attached = attach(conn)
    if not force and attached and time.time() - _checked["at"] < SIGNATURE_RECHECK_SECONDS:
        return False
    _checked["at"] = time.time()
    if ensure_alt_names(conn) and attached and index_ready(conn):
        for alt in conn.execute("SELECT id, location_id, name_key FROM place_alt_names WHERE removed_at IS NULL"
                                ).fetchall():
            if not conn.execute("SELECT 1 FROM place_search_terms WHERE alt_id = ?", (alt[0],)).fetchone():
                _index_alt_name(conn, alt[0], alt[1], alt[2])
        conn.commit()
    stale = True
    if attached and index_ready(conn):
        row = conn.execute("SELECT value FROM qs.place_search_meta WHERE key = 'signature'").fetchone()
        stale = not row or row[0] != _source_signature(conn)
    if not (force or stale):
        return False
    if background:
        _build_in_background()
        return False
    if attached:
        conn.execute("DETACH DATABASE qs")
    build_index(None if attached else conn)
    attach(conn)
    return True


def index_ready(conn) -> bool:
    try:
        return conn.execute("SELECT 1 FROM qs.place_search_meta WHERE key = 'signature'").fetchone() is not None
    except sqlite3.Error:
        return False


def _clear_caches():
    _ancestor_ids.cache_clear()
    _current_id.cache_clear()
    _name_cache.clear()
    _rid_cache.clear()


# ---- places, chains and scope ----

_rid_cache: dict = {}


def _rid_info(conn, rid):
    """(Location ID, name) of a place by its rid, cached."""
    if rid not in _rid_cache:
        if len(_rid_cache) > 50_000:
            _rid_cache.clear()
        row = conn.execute("SELECT id, name FROM place_search WHERE rid = ?", (rid,)).fetchone()
        _rid_cache[rid] = (row[0], row[1]) if row else (None, None)
    return _rid_cache[rid]


def _place_row(conn, row) -> dict:
    """A place_search row as a dict, with each ancestor as its Location ID (continent_id, ...,
    tehsil_id) and the place's own id in its own level's column, like a present_location chain."""
    d = {k: row[k] for k in row.keys()}
    d["name_key"] = norm(d["name"])
    for col, rcol in zip(_ANCESTOR_COLS, _RID_COLS):
        rid = d.pop(rcol, None)
        d[col] = _rid_info(conn, rid)[0] if rid else None
    if d["level"] != "earth":
        d[d["level"] + "_id"] = d["id"]
    return d


def _rids_for(conn, ids) -> tuple:
    ids = tuple(ids)
    if not ids:
        return ()
    qm = ",".join("?" * len(ids))
    return tuple(r[0] for r in conn.execute(f"SELECT rid FROM place_search WHERE id IN ({qm})", ids))


def place_by_id(conn, location_id: str):
    """The index row for an exact Location ID, or None. Tries the id as typed, then upper-case
    (Location IDs are stored upper-case: CS.DL.3.4.1A, ES.OR.D, O_AS_IND, IND/CS)."""
    raw = (location_id or "").strip()
    if not raw or not attach(conn):
        return None
    for candidate in dict.fromkeys((raw, raw.upper())):
        row = conn.execute("SELECT * FROM place_search WHERE id = ? ORDER BY rid LIMIT 1", (candidate,)).fetchone()
        if row:
            return _place_row(conn, row)
    # A retired ID (merged or moved place, Phase A crosswalk) still finds the place it became.
    import location_history_core
    for candidate in dict.fromkeys((raw, raw.upper())):
        current = location_history_core.resolve(conn, candidate)
        if current != candidate:
            row = conn.execute("SELECT * FROM place_search WHERE id = ? ORDER BY rid LIMIT 1", (current,)).fetchone()
            if row:
                place = _place_row(conn, row)
                place["resolved_from"] = candidate
                return place
    return None


_name_cache: dict = {}


def _name_of(conn, location_id):
    if not location_id:
        return None
    if location_id not in _name_cache:
        if len(_name_cache) > 20_000:
            _name_cache.clear()
        row = conn.execute("SELECT name FROM place_search WHERE id = ? ORDER BY rid LIMIT 1", (location_id,)).fetchone()
        _name_cache[location_id] = row[0] if row else None
    return _name_cache[location_id]


_CONTEXT = {
    "earth": (), "continent": (), "country": ("continent_id",), "zone": ("country_id",),
    "state": ("country_id",), "district": ("state_id", "country_id"),
    "tehsil": ("district_id", "state_id"), "village": ("tehsil_id", "district_id", "state_id"),
}


def context_of(conn, p: dict) -> str:
    """'Odisha, India' for Puri District; 'Puri, Odisha' for Puri Tehsil; 'Bawana, North West
    Delhi, Delhi' for a village. Built from ancestor names at answer time."""
    if p["level"] == "continent":
        return "Earth"
    names = [_name_of(conn, p.get(col)) for col in _CONTEXT[p["level"]]]
    return ", ".join(dict.fromkeys(n for n in names if n))


def chain_for(conn, location_id: str):
    """{"level", "chain"} for a Location ID, or None. The chain has the same shape as a member's
    present_location_json: {continent: {id, name}, country: ..., village: ...}."""
    p = place_by_id(conn, location_id)
    if not p:
        return None
    if p["level"] == "earth":
        return {"level": "earth", "chain": {}}
    chain = {}
    for lvl in CHAIN_LEVELS:
        aid = p["id"] if lvl == p["level"] else p.get(f"{lvl}_id")
        if aid:
            chain[lvl] = {"id": aid, "name": p["name"] if aid == p["id"] else _name_of(conn, aid)}
        if lvl == p["level"]:
            break
    return {"level": p["level"], "chain": chain}


def chain_ids(chain: dict) -> set:
    """Every Location ID in a present_location-shaped chain, plus EARTH."""
    ids = {"EARTH"}
    for value in (chain or {}).values():
        if isinstance(value, dict) and value.get("id"):
            ids.add(value["id"])
    return ids


def covers(scope_id: str, chain: dict) -> bool:
    """Does a role scoped at `scope_id` cover the place this chain ends at?

    Chain-based, so it works where Location IDs stop sharing a prefix: zone 'IND/CS' is the
    parent of state 'CS.DL', and country 'O_AS_IND' the parent of zone 'IND/CS', but neither is
    a string prefix of its child. The old prefix rule refused those scopes everything."""
    if not scope_id:
        return False
    return scope_id == "EARTH" or scope_id in chain_ids(chain)


@functools.lru_cache(maxsize=50_000)
def _ancestor_ids(location_id: str) -> tuple:
    import db as dbmod
    conn = dbmod.get_db()
    try:
        found = chain_for(conn, location_id) if attach(conn) and index_ready(conn) else None
    finally:
        conn.close()
    return tuple(sorted(chain_ids(found["chain"]))) if found else ()


@functools.lru_cache(maxsize=50_000)
def _current_id(location_id: str) -> str:
    """The current ID for a possibly retired one (location_id_history, approved rows only)."""
    import db as dbmod
    import location_history_core
    conn = dbmod.get_db()
    try:
        return location_history_core.resolve(conn, location_id) or location_id
    except Exception:
        return location_id
    finally:
        conn.close()


def covers_id(scope_id: str, target_id: str) -> bool:
    """covers() for a bare target Location ID.

    The place's real chain from the index decides (India revenue-geography plan, Phase A,
    2026-12-14). The ID's shape is NOT trusted for a place the index holds: a village keeps its ID
    when its tehsil moves to the real district (2,052 Haryana villages already carry an ID that
    starts with their OLD tehsil's ID), so "starts with the scope" would wrongly hand the old
    district's staff a village that now sits elsewhere. Retired IDs on either side are first
    resolved through the crosswalk. The prefix rule is only a fallback for an ID the index does
    not hold (a provisional village, or before the first build)."""
    if not scope_id or not target_id:
        return False
    if scope_id == "EARTH":
        return True
    scope_id, target_id = _current_id(scope_id), _current_id(target_id)
    if target_id == scope_id:
        return True
    chain = _ancestor_ids(target_id)
    if chain:
        return scope_id in chain
    return target_id.startswith(scope_id + ".")


# ---- members per place (tie-break only; never returned) ----

_member_cache = {"at": 0.0, "counts": {}}
MEMBER_CACHE_SECONDS = 600


def _member_counts(conn) -> dict:
    if time.time() - _member_cache["at"] < MEMBER_CACHE_SECONDS:
        return _member_cache["counts"]
    counts = {}
    try:
        for lvl in CHAIN_LEVELS:
            for r in conn.execute(
                f"SELECT json_extract(present_location_json, '$.{lvl}.id') AS lid, COUNT(*) FROM users "
                "WHERE is_demo = 0 AND is_removed = 0 GROUP BY lid"
            ):
                if r[0]:
                    counts[(lvl, r[0])] = r[1]
    except sqlite3.Error:
        counts = {}
    _member_cache.update(at=time.time(), counts=counts)
    return counts


# ---- matching ----

def _within_sql(conn, within):
    """SQL fragment + params keeping places that are, or sit under, one of `within` (Location IDs)."""
    if not within:
        return "", ()
    rids = _rids_for(conn, sorted(within)) or (-1,)
    qm = ",".join("?" * len(rids))
    clause = f" AND (p.rid IN ({qm}) OR " + " OR ".join(f"p.{c} IN ({qm})" for c in _RID_COLS) + ")"
    return clause, rids * (len(_RID_COLS) + 1)


def _lookup(conn, column, key, rank, first, exact, within, cap, district=None):
    """One index range read: places at one level whose term (or sound-alike term) equals, or
    starts with, `key`. Each row comes back with the alternate name it matched, if any."""
    extra, params = _within_sql(conn, within)
    if district:
        drids = _rids_for(conn, [district]) or (-1,)
        extra += " AND p.district_rid IN (" + ",".join("?" * len(drids)) + ")"
        params = (*params, *drids)
    cond = f"t.{column} = ?" if exact else f"t.{column} >= ? AND t.{column} < ?"
    cparams = (key,) if exact else (key, key + _RANGE_END)
    rows = conn.execute(
        f"""SELECT p.*, t.alt_id, t.term FROM place_search_terms t JOIN place_search p ON p.rid = t.rid
            WHERE t.level_rank = ? AND t.is_first = ? AND {cond}{extra}
            LIMIT ?""",
        (rank, first, *cparams, *params, cap),
    ).fetchall()
    return [_place_row(conn, r) for r in rows]


def _add(found, rows, tier):
    for r in rows:
        prev = found.get(r["rid"])
        if prev is None or tier < prev["tier"]:
            r["tier"] = tier
            found[r["rid"]] = r


def _tiers_1_to_3(conn, column, key, levels, within, near_district, base_tier=0.0):
    """Tiers 1, 2 and 3 on the plain terms (base_tier 0) or the sound-alike terms (base_tier 5,
    giving 5.1 / 5.2 / 5.3). Reads each level separately, so a short query like 'ra' costs a few
    short index reads, not a sort of every name starting with 'ra'."""
    found = {}
    sub = (lambda n: n) if not base_tier else (lambda n: base_tier + n / 10)
    for lvl in levels:
        rank = LEVEL_RANK[lvl]
        _add(found, _lookup(conn, column, key, rank, 1, True, within, PER_TIER_CAP), sub(1))
        _add(found, _lookup(conn, column, key, rank, 1, False, within, PER_TIER_CAP), sub(2))
        _add(found, _lookup(conn, column, key, rank, 0, False, within, PER_TIER_CAP), sub(3))
        if near_district and lvl in ("tehsil", "village"):
            # The searcher's own District is read on its own, so a nearby place is never lost to the cap.
            _add(found, _lookup(conn, column, key, rank, 1, True, within, NEAR_CAP, near_district), sub(1))
            _add(found, _lookup(conn, column, key, rank, 1, False, within, NEAR_CAP, near_district), sub(2))
    return found


def edit_distance(a: str, b: str, cap: int = 3) -> int:
    """Letters added, dropped, changed or swapped (Damerau-Levenshtein), stopping at cap + 1."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[-1]


def slips_allowed(key: str) -> int:
    n = len(key.replace(" ", ""))
    return 0 if n < 4 else 1 if n < 7 else 2


def _closest_names(conn, key: str) -> list:
    """Pass 1: names sharing 3-letter chunks with `key` (trigram index, best 300 by bm25).
    Pass 2: keep those within slips_allowed() edits, closest first, difflib ratio breaking ties.
    Returns [(name_key, distance)]."""
    cap = slips_allowed(key)
    if not cap or len(key) < 3:
        return []
    if not conn.execute("SELECT 1 FROM qs.sqlite_master WHERE name = 'place_search_fuzzy'").fetchone():
        return []
    grams = sorted({key[i:i + 3] for i in range(len(key) - 2)})
    expr = " OR ".join('"' + g.replace('"', '""') + '"' for g in grams)
    try:
        rows = conn.execute(
            "SELECT k.key FROM place_search_fuzzy f JOIN place_search_keys k ON k.kid = f.rowid "
            "WHERE place_search_fuzzy MATCH ? ORDER BY bm25(place_search_fuzzy) LIMIT ?",
            (expr, FUZZY_CANDIDATES),
        ).fetchall()
    except sqlite3.Error:
        return []
    scored = []
    for (name_key,) in rows:
        dist = edit_distance(key, name_key, cap)
        if dist <= cap:
            ratio = difflib.SequenceMatcher(None, key, name_key).ratio()
            scored.append((dist, -ratio, name_key))
    scored.sort()
    return [(k, d) for d, _r, k in scored[:FUZZY_KEYS_KEPT]]


def _inside_word_names(conn, key: str) -> list:
    """Names (and alternate names) that contain `key` somewhere other than at the start of a word:
    "puri" -> "janakpuri", "shivpuri", "kalyanpuri west". The trigram index answers "contains" for
    3 letters or more; the start-of-word ones are dropped here because tiers 1-3 already have them."""
    if len(key.replace(" ", "")) < INSIDE_MIN_LEN:
        return []
    if not conn.execute("SELECT 1 FROM qs.sqlite_master WHERE name = 'place_search_fuzzy'").fetchone():
        return []
    try:
        rows = conn.execute(
            "SELECT k.key FROM place_search_fuzzy f JOIN place_search_keys k ON k.kid = f.rowid "
            "WHERE place_search_fuzzy MATCH ? ORDER BY length(k.key), k.key LIMIT ?",
            ('"' + key.replace('"', '""') + '"', INSIDE_KEYS_CAP),
        ).fetchall()
    except sqlite3.Error:
        return []
    inside = re.compile(r"[^ ]" + re.escape(key))
    return [k for (k,) in rows if inside.search(k)]


def _inside_word(conn, key: str, levels, within, near_district=None) -> list:
    """Tier 5.5: places at `levels` whose whole name (or alternate name) is one of
    _inside_word_names(). One read per level, not one per name; like tiers 1-3, the searcher's
    own District is read on its own too, so a nearby place is never lost to the cap."""
    names = _inside_word_names(conn, key)
    if not names:
        return []
    base_extra, base_params = _within_sql(conn, within)
    marks = ",".join("?" * len(names))
    reads = [("", (), PER_TIER_CAP)]
    if near_district:
        drids = _rids_for(conn, [near_district]) or (-1,)
        reads.append((" AND p.district_rid IN (" + ",".join("?" * len(drids)) + ")", tuple(drids), NEAR_CAP))
    out = []
    for lvl in levels:
        for district_sql, district_params, cap in reads:
            if district_sql and lvl not in ("tehsil", "village"):
                continue
            rows = conn.execute(
                f"""SELECT p.*, t.alt_id, t.term FROM place_search_terms t JOIN place_search p ON p.rid = t.rid
                    WHERE t.level_rank = ? AND t.is_first = 1 AND t.term IN ({marks}){base_extra}{district_sql}
                    LIMIT ?""",
                (LEVEL_RANK[lvl], *names, *base_params, *district_params, cap),
            ).fetchall()
            out.extend(_place_row(conn, r) for r in rows)
    return out


def match(conn, text: str, levels=LEVELS, within=None, near_district=None, exact_only=False,
          inside=True) -> dict:
    """{rid: place row with "tier" and "alt_id"} for every place whose name or alternate name
    matches `text` at the given levels, inside `within` (Location IDs) when given. `inside=False`
    leaves out tier 5.5 (a qualifier like "Puri, Orissa" should name a place, not part of one)."""
    key = norm(text)
    if len(key) < MIN_TEXT_LEN:
        return {}
    found = _tiers_1_to_3(conn, "term", key, levels, within, near_district)
    if exact_only:
        return {rid: r for rid, r in found.items() if r["tier"] == 1}
    if len(found) < VARIANT_FALLBACK_BELOW:
        vkey = variant(text)
        if len(vkey) >= MIN_TEXT_LEN:
            for rid, r in _tiers_1_to_3(conn, "vterm", vkey, levels, within, near_district, 5).items():
                if rid not in found:
                    found[rid] = r
    if len(found) < FUZZY_FALLBACK_BELOW and not any(r["tier"] <= 2 for r in found.values()):
        # Closest spelling only when nothing matched the name itself or its start: "orissa" finds
        # Odisha exactly, so it should not also offer the village "Rissa".
        for name_key, dist in _closest_names(conn, key):
            for lvl in levels:
                for r in _lookup(conn, "term", name_key, LEVEL_RANK[lvl], 1, True, within, PER_TIER_CAP):
                    if r["rid"] not in found:
                        r["tier"] = 6 + dist / 10
                        found[r["rid"]] = r
    if inside:
        # Added last and only where nothing better found the place, so tiers 5 and 6 above run
        # exactly as they did before this tier existed.
        for r in _inside_word(conn, key, levels, within, near_district):
            prev = found.get(r["rid"])
            if prev is None or prev["tier"] > INSIDE_TIER:
                r["tier"] = INSIDE_TIER
                found[r["rid"]] = r
    return found


def _alt_name(conn, alt_id):
    if not alt_id:
        return None
    row = conn.execute("SELECT name, kind FROM place_alt_names WHERE id = ?", (alt_id,)).fetchone()
    return {"name": row[0], "kind": row[1]} if row else None


def _qualifier(conn, text: str):
    """What a qualifier ("Orissa", "UP", "Bareilly") can mean: (ids, read_as) at its best tier,
    or None when it matches no Continent/Country/Zone/State/District/Tehsil."""
    found = match(conn, text, QUALIFIER_LEVELS, inside=False)
    if not found:
        return None
    best = min(r["tier"] for r in found.values())
    picked = sorted((r for r in found.values() if r["tier"] == best), key=lambda r: (r["level_rank"], r["name"]))
    read_as = {"typed": text.strip(), "match": _match_name(best),
               "places": [{"id": r["id"], "level": r["level"], "name": r["name"],
                           "via": (_alt_name(conn, r.get("alt_id")) or {}).get("name")} for r in picked[:5]]}
    return {r["id"] for r in picked}, best, read_as


def _with_qualifiers(conn, name: str, quals: list, levels, near_district):
    """Places matching `name` inside every qualifier. None if a qualifier matches nothing."""
    resolved = []
    for q in quals:
        hit = _qualifier(conn, q)
        if not hit:
            return None
        resolved.append(hit)
    found = match(conn, name, levels, within=resolved[0][0], near_district=near_district)
    for ids, _tier, _read in resolved[1:]:
        found = {rid: r for rid, r in found.items()
                 if ({r["id"]} | {r.get(c) for c in _ANCESTOR_COLS}) & ids}
    qual_tier = sum(t for _ids, t, _read in resolved)
    for r in found.values():
        r["qual_tier"] = qual_tier
    return found, [read for _ids, _t, read in resolved]


def _resolve_text(conn, query: str, levels, near_district):
    """(found, read_as) for a free-text query, handling 'Puri, Orissa' and 'puri odisha'."""
    parts = [p.strip() for p in query.split(",") if p.strip()]
    if len(parts) >= 2:
        hit = _with_qualifiers(conn, parts[0], parts[1:], levels, near_district)
        return hit if hit else ({}, [{"typed": q, "match": None, "places": []} for q in parts[1:]])

    words = norm(query).split()
    whole = match(conn, query, levels, near_district=near_district) if len(words) < 2 else None
    if whole is not None:
        return whole, []
    # Several words, no comma: the whole phrase first (tiers 1-3); then each split point, the
    # qualifier last ("puri odisha") or first ("odisha puri"); then the whole phrase loosely.
    strict = {rid: r for rid, r in _tiers_1_to_3(conn, "term", norm(query), levels, None, near_district).items()}
    if strict:
        return strict, []
    best = None
    for k in range(1, len(words)):
        for name, qual in ((" ".join(words[:k]), " ".join(words[k:])), (" ".join(words[k:]), " ".join(words[:k]))):
            hit = _with_qualifiers(conn, name, [qual], levels, near_district)
            if hit and hit[0]:
                score = min(r["tier"] + r["qual_tier"] for r in hit[0].values())
                if best is None or score < best[0]:
                    best = (score, hit)
    if best:
        return best[1]
    return match(conn, query, levels, near_district=near_district), []


# ---- the answer ----

def _levels_for(tab: str):
    return GLOBAL_LEVELS if tab == "global" else PUBLIC_LEVELS if tab == "public" else LEVELS


def _place_out(conn, r: dict, near: bool) -> dict:
    out = {"type": "place", "id": r["id"], "level": r["level"], "name": r["name"],
           "context": context_of(conn, r), "match": _match_name(r.get("tier", 0)), "near": near}
    alt = _alt_name(conn, r.get("alt_id"))
    if alt:
        out["via"] = alt  # "Odisha" found through its former name "Orissa"
    return out


def search_places(conn, query: str, viewer_location: dict | None = None, tab: str = "all",
                  limit: int | None = None, level: str | None = None, exact: bool = False,
                  offset: int = 0) -> dict:
    """{"groups": [{"level", "items", "more"}], "read_as": [...]}. With `level`, one group, paged
    with limit/offset; with `exact`, only exact-name rows and no folding (expands a group row)."""
    levels = (level,) if level in LEVELS else _levels_for(tab)
    limit = max(1, min(int(limit or (DEFAULT_LEVEL_LIMIT if level else DEFAULT_GROUP_LIMIT)), MAX_LIMIT))
    vloc = viewer_location or {}
    v_district = (vloc.get("district") or {}).get("id")
    v_state = (vloc.get("state") or {}).get("id")

    if exact:
        found, read_as = match(conn, query, levels, near_district=v_district, exact_only=True), []
    else:
        found, read_as = _resolve_text(conn, query, levels, v_district)
    if not found:
        return {"groups": [], "read_as": read_as}

    members = _member_counts(conn)

    def near(r):
        return bool(v_district) and r.get("district_id") == v_district

    def sort_key(r):
        return (r["tier"] + r.get("qual_tier", 0), 0 if near(r) else 1,
                0 if v_state and r.get("state_id") == v_state else 1,
                -members.get((r["level"], r["id"]), 0), len(r["name"]), r["name"], r["id"])

    by_level = {}
    for r in sorted(found.values(), key=sort_key):
        by_level.setdefault(r["level"], []).append(r)

    groups = []
    for lvl, rows in by_level.items():
        items = []
        if exact:
            items = [_place_out(conn, r, near(r)) for r in rows]
        else:
            same = {}
            for r in rows:
                if not near(r):
                    same.setdefault((int(r["tier"]), r["name_key"]), []).append(r)
            folded = set()
            for r in rows:
                gkey = (int(r["tier"]), r["name_key"])
                if not near(r) and len(same.get(gkey, [])) >= COLLAPSE_AT:
                    if gkey in folded:
                        continue
                    folded.add(gkey)
                    if read_as:  # narrowed by a qualifier: count what was found inside it
                        total = len(same[gkey])
                    else:
                        shown = sum(1 for x in rows if near(x) and int(x["tier"]) == gkey[0] and x["name_key"] == gkey[1])
                        total = conn.execute(
                            "SELECT COUNT(*) FROM place_search_terms WHERE level_rank = ? AND is_first = 1 "
                            "AND term = ? AND alt_id IS NULL", (LEVEL_RANK[lvl], r["name_key"]),
                        ).fetchone()[0] - shown  # the nearby ones already have their own rows
                    items.append({"type": "group", "level": lvl, "name": r["name"], "count": total,
                                  "match": _match_name(r["tier"])})
                else:
                    items.append(_place_out(conn, r, near(r)))
        page = items[offset:offset + limit] if level else items[:limit]
        best = sort_key(rows[0])[0]
        groups.append({"level": lvl, "items": page,
                       "more": len(items) > (offset + limit if level else limit), "_best": best})
    groups.sort(key=lambda g: (g["_best"], LEVEL_RANK[g["level"]]))
    for g in groups:
        g.pop("_best")
    return {"groups": groups, "read_as": read_as}


# ---- people by name, inside the searcher's circles (plan step 3, owner decision #3) ----
# Family: the searcher's own Family groups (either direction) and their Family Tree units.
# Friends: the searcher's Friends groups (either direction).
# Second degree: anyone in the Family or Friends circle of someone in the searcher's own circles.
# Nobody outside these is ever found by name; anyone at all is still found by exact Public ID or
# Account ID (handled above in search()). A hidden member is found by name only by their Family.

CIRCLE_ORDER = {"family": 0, "friends": 1, "second": 2}
CIRCLE_LABEL = {"family": "Family", "friends": "Friends", "second": "Second degree"}
PEOPLE_LIMIT = 5
_MAX_TIES = 5000


def _ties(conn, user_ids, category):
    """Everyone sharing an approved Personal Group of this category with any of user_ids, plus
    (for family) everyone sharing an approved Family Tree unit with them."""
    ids = list(user_ids)[:_MAX_TIES]
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    out = set()
    sql = [
        # groups they own -> the members
        f"""SELECT m.user_id FROM personal_groups g JOIN personal_group_members m ON m.group_id = g.id
            WHERE g.category = ? AND m.status = 'approved' AND g.owner_user_id IN ({marks})""",
        # groups they belong to -> the owner
        f"""SELECT g.owner_user_id FROM personal_groups g JOIN personal_group_members m ON m.group_id = g.id
            WHERE g.category = ? AND m.status = 'approved' AND m.user_id IN ({marks})""",
        # groups they belong to -> the other members
        f"""SELECT m2.user_id FROM personal_group_members m1
            JOIN personal_groups g ON g.id = m1.group_id
            JOIN personal_group_members m2 ON m2.group_id = m1.group_id
            WHERE g.category = ? AND m1.status = 'approved' AND m2.status = 'approved' AND m1.user_id IN ({marks})""",
    ]
    for q in sql:
        try:
            out.update(r[0] for r in conn.execute(q, [category, *ids]))
        except Exception:  # noqa: BLE001 -- social tables missing on a fresh DB
            pass
    if category == "family":
        try:
            out.update(r[0] for r in conn.execute(
                f"""SELECT m2.user_id FROM family_group_members m1
                    JOIN family_group_members m2 ON m2.group_id = m1.group_id
                    WHERE m1.status = 'approved' AND m2.status = 'approved' AND m1.user_id IN ({marks})""", ids))
        except Exception:  # noqa: BLE001 -- family tables missing on a fresh DB
            pass
    return out


def circles(conn, viewer_id) -> dict:
    """{user_id: 'family' | 'friends' | 'second'} for everyone the viewer may find by name."""
    if not viewer_id:
        return {}
    family = _ties(conn, [viewer_id], "family")
    friends = _ties(conn, [viewer_id], "friends")
    out = {u: "second" for u in _ties(conn, family | friends, "family") | _ties(conn, family | friends, "friends")}
    out.update({u: "friends" for u in friends})
    out.update({u: "family" for u in family})
    out.pop(viewer_id, None)
    return out


def _name_tier(name: str, q: str, qv: str):
    """1 exact, 2 starts-with, 3 a later word starts with it, 5 sounds the same; None = no match."""
    n = norm(name)
    if not n:
        return None
    if n == q:
        return 1
    if n.startswith(q):
        return 2
    if (" " + n).find(" " + q) >= 0:
        return 3
    nv = variant(name)
    if qv and (nv.startswith(qv) or (" " + nv).find(" " + qv) >= 0):
        return 5
    return None


def search_people(conn, query: str, viewer_id, limit: int = PEOPLE_LIMIT) -> list:
    """People in the viewer's circles whose name matches. Each entry is social_core.find_person()'s
    masked profile plus {type, match, circle, circle_label}."""
    import social_core
    q = norm(query)
    if len(q) < 2 or not viewer_id:
        return []
    found = circles(conn, viewer_id)
    if not found:
        return []
    qv = variant(query)
    ids = list(found)[:_MAX_TIES]
    marks = ",".join("?" * len(ids))
    hits = []
    for r in conn.execute(f"SELECT id, name, hide_identity FROM users WHERE id IN ({marks}) "
                          "AND is_removed = 0 AND is_demo = 0", ids):
        tier = _name_tier(r["name"], q, qv)
        if tier is None:
            continue
        if r["hide_identity"] and not social_core.is_family_member(conn, r["id"], viewer_id):
            continue  # a hidden member's real name is never searchable outside their Family
        hits.append((tier, CIRCLE_ORDER[found[r["id"]]], len(r["name"]), r["name"], r["id"]))
    hits.sort()
    out = []
    for tier, _c, _l, _n, uid in hits[:max(1, min(int(limit or PEOPLE_LIMIT), 20))]:
        acc = conn.execute("SELECT account_id FROM account_ids WHERE user_id = ? AND is_current = 1", (uid,)).fetchone()
        person = social_core.find_person(conn, acc["account_id"], viewer_id) if acc else None
        if person:
            out.append({"type": "person", "match": _MATCH[tier], "you": False,
                        "circle": found[uid], "circle_label": CIRCLE_LABEL[found[uid]], **person})
    return out


# ---- the /api/search answer ----

def detect(query: str) -> str:
    """What the query looks like before any lookup: 'empty' | 'private_id' | 'public_id' | 'text'.
    Location IDs and Account IDs are free text, so they are found by exact lookup, not by shape."""
    q = (query or "").strip()
    if not q:
        return "empty"
    if re.fullmatch(r"[\d\s-]+", q):
        digits = re.sub(r"\D", "", q)
        if len(digits) == 9:
            return "private_id"
        if len(digits) == 12:
            return "public_id"
    return "text"


def _staff_chain(conn, viewer_user, target_chain: dict) -> bool:
    """True if the viewer holds a Mentor, Manager or Council role that covers the target's place.
    Agents and plain members never get the chain (owner decision #7)."""
    import staff_core
    return any(role["role"] in ("mentor", "manager", "council") and covers(role["location_id"], target_chain)
               for role in staff_core.roles_for(conn, viewer_user))


def search(conn, query: str, viewer_user=None, kind: str = "all", tab: str = "all",
           limit: int | None = None, level: str | None = None, exact: bool = False, offset: int = 0) -> dict:
    """The /api/search answer. `viewer_user` is the searcher's users row."""
    import social_core
    attach(conn)
    q = (query or "").strip()
    kind = kind if kind in ("all", "places", "people") else "all"
    tab = tab if tab in ("all", "global", "public") else "all"
    level = level if level in LEVELS else None
    offset = max(0, int(offset or 0))
    out = {"query": q, "detected": "text", "read_as": [], "groups": [], "people": []}
    shape = detect(q)
    if shape == "empty":
        out["detected"] = "empty"
        return out
    if shape == "private_id":
        return out  # never looked up; answered exactly like a text search that found nothing
    viewer_id = viewer_user["id"] if viewer_user else None

    if shape == "public_id":
        out["detected"] = "public_id"
        if kind != "places":
            person = social_core.find_person(conn, q, viewer_id)
            if person:
                out["people"].append({"type": "person", "match": "id", "you": person["user_id"] == viewer_id, **person})
        return out

    if kind != "people":
        p = place_by_id(conn, q)
        if p:  # an exact Location ID opens that one place, whatever tab is showing
            out["detected"] = "location_id"
            p["tier"] = 0
            out["groups"] = [{"level": p["level"], "items": [_place_out(conn, p, False)], "more": False}]
            return out

    row = conn.execute("SELECT user_id FROM account_ids WHERE account_id = ? AND is_current = 1", (q.upper(),)).fetchone()
    if row:
        out["detected"] = "account_id"
        if kind != "places":
            person = social_core.find_person(conn, q.upper(), viewer_id)
            if person:
                entry = {"type": "person", "match": "id", "you": person["user_id"] == viewer_id, **person}
                target = conn.execute("SELECT present_location_json, is_removed FROM users WHERE id = ?",
                                      (row["user_id"],)).fetchone()
                if target and not target["is_removed"] and viewer_user is not None:
                    chain = json.loads(target["present_location_json"] or "{}")
                    if _staff_chain(conn, viewer_user, chain):
                        entry["chain"] = {lvl: chain[lvl] for lvl in CHAIN_LEVELS if (chain.get(lvl) or {}).get("id")}
                out["people"].append(entry)
        return out

    if kind != "people":
        viewer_loc = json.loads(viewer_user["present_location_json"] or "{}") if viewer_user else {}
        found = search_places(conn, q, viewer_loc, tab=tab, limit=limit, level=level, exact=exact, offset=offset)
        out["groups"], out["read_as"] = found["groups"], found["read_as"]
    if kind != "places" and not level and not offset:
        # People by name: Family, Friends and Second degree circles only (owner decision #3).
        out["people"] = search_people(conn, q, viewer_id, limit=(limit if kind == "people" else None) or PEOPLE_LIMIT)
    return out
