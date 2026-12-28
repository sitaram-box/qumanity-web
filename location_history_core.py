"""Location ID crosswalk (India revenue-geography plan, Phase A, 2026-12-14).

When a place is merged into another (a duplicate tehsil) or moves to its real parent (a Haryana
tehsil going to its real revenue district gets a new ID under that district), its old Location ID
is RETIRED, never deleted and never reused. `location_id_history` keeps one row per retired ID
saying which ID replaced it. Every old ID stays resolvable forever: old exports, links, council
addresses and members' saved locations all lead to the current place.

Schema follows docs/location_id_crosswalk_schema.md. Rules enforced here, not left to callers:
  - an ID that was ever retired can never be retired again or handed out as a new ID;
  - no cycles (A -> B -> A);
  - both sides of a row are the same level (a Tehsil never maps to a Village);
  - only 'approved' rows are followed by resolve(); a 'proposed' row is a draft, never a redirect;
  - rows are never deleted.

This module also owns the reference catalogue: every table and column that can hold a Location ID,
and how a retirement treats it (re-point it, re-point the chain inside a JSON blob, or keep it as
history). scripts/edit_master_location.py uses it for its reference check and for re-pointing;
sweep_unlisted() finds any other column that holds the ID so nothing is missed silently.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

CATEGORIES = ("State", "District", "Tehsil", "Village")
STATUSES = ("proposed", "approved", "rejected")
MAX_CHAIN = 32

SCHEMA = """
CREATE TABLE IF NOT EXISTS location_id_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    retired_id TEXT NOT NULL UNIQUE,
    surviving_id TEXT NOT NULL,
    category TEXT NOT NULL,
    historical_name TEXT NOT NULL,
    historical_parent_id TEXT,
    surviving_parent_id TEXT,
    reason TEXT NOT NULL,
    evidence_ref TEXT,
    approval_status TEXT NOT NULL DEFAULT 'proposed',
    approved_by TEXT,
    approved_at TEXT,
    effective_at TEXT,
    reference_update_status TEXT NOT NULL DEFAULT 'pending',
    aliases_json TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_location_id_history_surviving ON location_id_history(surviving_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_location_id_history_retired ON location_id_history(retired_id);
CREATE TRIGGER IF NOT EXISTS trg_location_id_history_no_delete
BEFORE DELETE ON location_id_history
BEGIN
    SELECT RAISE(ABORT, 'location_id_history rows are permanent');
END;
"""


class CrosswalkError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_TRIGGER = """CREATE TRIGGER IF NOT EXISTS trg_location_id_history_no_delete
BEFORE DELETE ON location_id_history
BEGIN
    SELECT RAISE(ABORT, 'location_id_history rows are permanent');
END"""
_STATEMENTS = [st.strip() for st in SCHEMA.split("CREATE TRIGGER")[0].split(";") if st.strip()] + [_TRIGGER]


def ensure_table(conn) -> None:
    """Statement by statement (never executescript, which would COMMIT the caller's open
    transaction): DDL stays inside the caller's transaction and rolls back with it."""
    for st in _STATEMENTS:
        conn.execute(st)


def table_exists(conn) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'location_id_history'"
    ).fetchone() is not None


def row_for(conn, retired_id: str):
    if not retired_id or not table_exists(conn):
        return None
    cur = conn.execute("SELECT * FROM location_id_history WHERE retired_id = ?", (retired_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], tuple(row)))


def is_retired(conn, location_id: str) -> bool:
    """True when the ID appears as a retired_id in ANY status (proposed, approved or rejected).
    Used to refuse handing the ID out again: even a rejected proposal reserves it."""
    return row_for(conn, location_id) is not None


def resolve(conn, location_id: str) -> str:
    """The current ID for `location_id`, following approved rows (A -> B -> C gives C). An ID with
    no approved row is returned unchanged. Never raises on unknown input."""
    current = (location_id or "").strip()
    if not current or not table_exists(conn):
        return current
    seen = {current}
    for _ in range(MAX_CHAIN):
        row = conn.execute(
            "SELECT surviving_id FROM location_id_history WHERE retired_id = ? AND approval_status = 'approved'",
            (current,),
        ).fetchone()
        if row is None:
            return current
        nxt = row[0]
        if nxt in seen:  # cannot happen through record_retirement(); guard anyway
            raise CrosswalkError(f"cycle in location_id_history at {nxt!r}")
        seen.add(nxt)
        current = nxt
    raise CrosswalkError(f"crosswalk chain longer than {MAX_CHAIN} from {location_id!r}")


def history_for(conn, location_id: str) -> list:
    """Every approved retired ID that now resolves to `location_id` (for "formerly known as")."""
    if not location_id or not table_exists(conn):
        return []
    out, frontier = [], [location_id]
    while frontier and len(out) < 500:
        cur = frontier.pop()
        for r in conn.execute(
            "SELECT retired_id, historical_name, category, reason, effective_at FROM location_id_history "
            "WHERE surviving_id = ? AND approval_status = 'approved' ORDER BY id", (cur,)
        ):
            out.append({"retired_id": r[0], "name": r[1], "category": r[2], "reason": r[3], "effective_at": r[4]})
            frontier.append(r[0])
    return out


def record_retirement(conn, *, retired_id: str, surviving_id: str, category: str, historical_name: str,
                      reason: str, historical_parent_id: str | None = None, surviving_parent_id: str | None = None,
                      evidence_ref: str | None = None, approval_status: str = "proposed",
                      approved_by: str | None = None, notes: str | None = None,
                      surviving_category: str | None = None) -> int:
    """Insert one crosswalk row after checking every rule. Does not commit (the caller's
    transaction decides). Raises CrosswalkError on any rule break."""
    retired_id = (retired_id or "").strip()
    surviving_id = (surviving_id or "").strip()
    if not retired_id or not surviving_id:
        raise CrosswalkError("retired_id and surviving_id are required")
    if retired_id == surviving_id:
        raise CrosswalkError("an ID cannot be retired into itself")
    if category not in CATEGORIES:
        raise CrosswalkError(f"unknown category {category!r}")
    if surviving_category is not None and surviving_category != category:
        raise CrosswalkError(f"cross-level mapping refused: {category} -> {surviving_category}")
    if approval_status not in STATUSES:
        raise CrosswalkError(f"unknown approval_status {approval_status!r}")
    if not (historical_name or "").strip() or not (reason or "").strip():
        raise CrosswalkError("historical_name and reason are required")
    if historical_parent_id and surviving_parent_id and historical_parent_id != surviving_parent_id \
            and not (evidence_ref or "").strip():
        raise CrosswalkError("a mapping that changes the parent needs an evidence_ref")
    ensure_table(conn)
    if is_retired(conn, retired_id):
        raise CrosswalkError(f"{retired_id!r} is already in location_id_history; IDs are retired once")
    if is_retired(conn, surviving_id):
        raise CrosswalkError(f"surviving ID {surviving_id!r} is itself retired; point at its current ID instead")
    # cycle check: does surviving_id (through any row, any status) lead back to retired_id?
    cur, steps = surviving_id, 0
    while steps < MAX_CHAIN:
        nxt = conn.execute("SELECT surviving_id FROM location_id_history WHERE retired_id = ?", (cur,)).fetchone()
        if nxt is None:
            break
        if nxt[0] == retired_id:
            raise CrosswalkError(f"cycle: {surviving_id!r} already leads back to {retired_id!r}")
        cur, steps = nxt[0], steps + 1
    now = _now()
    cur = conn.execute(
        """INSERT INTO location_id_history (retired_id, surviving_id, category, historical_name,
               historical_parent_id, surviving_parent_id, reason, evidence_ref, approval_status,
               approved_by, approved_at, notes, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (retired_id, surviving_id, category, historical_name.strip(), historical_parent_id, surviving_parent_id,
         reason.strip(), evidence_ref, approval_status, approved_by if approval_status == "approved" else None,
         now if approval_status == "approved" else None, notes, now),
    )
    return cur.lastrowid


def mark_effective(conn, retired_id: str, status: str = "complete") -> None:
    conn.execute(
        "UPDATE location_id_history SET effective_at = ?, reference_update_status = ? WHERE retired_id = ?",
        (_now(), status, retired_id),
    )


# ---------------------------------------------------------------- reference catalogue

# (table, column, how)
#   "id"     plain column holding the bare Location ID: re-pointed to the new ID
#   "chain"  JSON blob shaped like present_location_json ({"district": {"id", "name"}, ...}):
#            the matching level is re-pointed, and for a moved Tehsil its District node too
#   "keep"   history or a permanent address: reported, never rewritten (resolved through the crosswalk)
#   "parent" india_villages.tehsil_id: children follow their tehsil
#   "self"   india_villages.id: the place's own row (a merged village's row is removed by the tool)
REFERENCE_CATALOGUE = (
    ("users", "present_location_json", "chain"),
    ("users", "birth_location_json", "chain"),
    ("account_ids", "present_location_json", "chain"),
    ("account_id_requests", "present_location_json", "chain"),
    ("board_posts", "group_id", "id"),
    ("board_posts", "chain_json", "chain"),
    ("status_posts", "village_id", "id"),      # Status (29 Dec 2026): live statuses follow the place
    ("status_posts", "chain_json", "chain"),
    ("status_rounds", "location_id", "id"),
    ("status_rewards", "location_id", "keep"),   # paid history
    ("status_counters", "scope_id", "keep"),     # counts kept for ever, read through the crosswalk
    ("volunteers", "group_id", "id"),
    ("subgroups", "location_id", "id"),
    ("subgroups", "village_id", "id"),
    ("wallets", "owner_id", "wallet"),         # a merged council wallet stays as balance-0 history (see count_references)
    ("mint_log", "owner_id", "keep"),
    ("qpunch_addresses", "location_id", "keep"),
    ("qpunch_councils", "location_id", "id"),
    ("qpunch_people_votes", "location_id", "id"),
    ("qpunch_queue_messages", "location_id", "id"),
    ("announcements", "location_id", "id"),
    ("collective_karma", "location_id", "id"),
    ("collective_karma_log", "location_id", "id"),
    ("election_cycles", "village_id", "id"),
    ("village_council", "village_id", "id"),
    ("local_areas", "village_id", "id"),
    ("local_area_move_requests", "village_id", "id"),
    ("location_elements", "location_id", "id"),
    ("location_translations", "location_id", "id"),
    ("place_alt_names", "location_id", "id"),
    ("profile_change_requests", "location_id", "id"),
    ("recognition_stars", "location_id", "id"),
    ("reports", "location_id", "id"),
    ("qumanity_cases", "location_id", "id"),
    ("qplay_news", "location_id", "id"),
    ("suppliers", "location_id", "id"),
    ("agents", "location_id", "id"),
    ("staff_roles", "location_id", "id"),
    ("temporary_location_access", "location_id", "id"),
    ("temporary_access_strikes", "decision_location_id", "id"),
    ("user_location_observations", "qumanity_verified_location_id", "id"),
    ("user_osm_proximity", "qumanity_location_id", "id"),
    ("provisional_locations", "parent_verified_tehsil_id", "id"),
    ("provisional_locations", "parent_verified_district_id", "id"),
    ("provisional_locations", "parent_verified_state_id", "id"),
    ("zone_sentiment", "zone_id", "id"),
    ("zone_sentiment_stats", "zone_id", "id"),
    ("staff_actions", "location_id", "keep"),
    ("staff_actions", "target_id", "keep"),   # audit log: target_type 'location' rows hold a Location ID (Explorer opens)
    ("admin_export_log", "location_id", "keep"),
    ("admin_location_views", "location_id", "keep"),
    ("india_villages", "tehsil_id", "parent"),
    ("india_villages", "id", "self"),
)
CATALOGUED = {(t, c) for t, c, _ in REFERENCE_CATALOGUE}
# Search index tables are rebuilt from the data, never edited; location_id_history is the crosswalk.
SWEEP_SKIP_TABLES = {"location_id_history", "place_search", "place_search_keys", "place_trigrams", "migrations"}


def _tables(conn) -> list:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _columns(conn, table) -> list:
    return [(r[1], (r[2] or "").upper()) for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _chain_hits(raw, ids: set) -> set:
    try:
        loc = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return set()
    if isinstance(loc, list):  # board_posts.chain_json is a list of {level, id, name}
        return {n.get("id") for n in loc if isinstance(n, dict) and n.get("id") in ids}
    if not isinstance(loc, dict):
        return set()
    return {n.get("id") for n in loc.values() if isinstance(n, dict) and n.get("id") in ids}


def count_references(conn, ids) -> dict:
    """{(table, column, how): {id: count}} for every catalogued column that exists in this
    database. Tables/columns missing here are listed under ("missing", ...) so a reader sees them."""
    ids = set(ids)
    out = {}
    tables = set(_tables(conn))
    for table, col, how in REFERENCE_CATALOGUE:
        if table not in tables or col not in {c for c, _ in _columns(conn, table)}:
            out[(table, col, "missing")] = {}
            continue
        counts = {}
        if how == "chain":
            for (raw,) in conn.execute(f'SELECT "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL'):
                for hit in _chain_hits(raw, ids):
                    counts[hit] = counts.get(hit, 0) + 1
        elif how == "wallet":
            # a balance-0 council wallet holding no Qoins is the retired place's kept history row
            # (absorb_wallet, owner decision 2026-12-22): resolved through the crosswalk, not counted
            for i in ids:
                n = conn.execute(f'SELECT COUNT(*), COALESCE(SUM(balance_qoins), 0) FROM "{table}" w WHERE "{col}" = ? '
                                 "AND owner_type != 'user' AND owner_type != 'case' "
                                 "AND (balance_qoins != 0 OR EXISTS (SELECT 1 FROM qoins q WHERE q.wallet_id = w.id))",
                                 (i,)).fetchone()
                if n[0]:
                    counts[i] = n[0]
        else:
            qm = ",".join("?" * len(ids))
            for i, n in conn.execute(f'SELECT "{col}", COUNT(*) FROM "{table}" WHERE "{col}" IN ({qm}) GROUP BY "{col}"',
                                     tuple(ids)):
                counts[i] = n
        out[(table, col, how)] = counts
    return out




def sweep_unlisted(conn, ids, *, json_like: bool = True) -> dict:
    """Any column NOT in the catalogue that holds one of `ids` exactly (or, for text that looks
    like JSON, as a quoted value). A non-empty result means the catalogue is incomplete for this
    database: the edit tool refuses --apply until it is extended."""
    ids = sorted(set(ids))
    found = {}
    for table in _tables(conn):
        if table in SWEEP_SKIP_TABLES:
            continue
        for col, ctype in _columns(conn, table):
            if (table, col) in CATALOGUED or ctype not in ("", "TEXT") and "CHAR" not in ctype and "CLOB" not in ctype:
                continue
            qm = ",".join("?" * len(ids))
            try:
                for i, n in conn.execute(f'SELECT "{col}", COUNT(*) FROM "{table}" WHERE "{col}" IN ({qm}) GROUP BY "{col}"',
                                         tuple(ids)):
                    found.setdefault((table, col), {})[i] = n
                if json_like:
                    for i in ids:
                        n = conn.execute(f'SELECT COUNT(*) FROM "{table}" WHERE "{col}" LIKE ? ESCAPE \'\\\'',
                                         ('%"' + i.replace("_", "\\_").replace("%", "\\%") + '"%',)).fetchone()[0]
                        if n:
                            found.setdefault((table, col), {})
                            found[(table, col)][i] = found[(table, col)].get(i, 0) + n
            except sqlite3.OperationalError:
                continue
    return found


# ---------------------------------------------------------------- re-pointing

def _repoint_chain(loc, moves: dict, parents: dict):
    """moves: old_id -> (new_id, new_name). parents: new tehsil id -> (district_id, district_name)
    for tehsils that changed district. Returns (new_loc, changed)."""
    changed = False
    if isinstance(loc, list):
        for node in loc:
            if isinstance(node, dict) and node.get("id") in moves:
                node["id"], node["name"] = moves[node["id"]][0], moves[node["id"]][1] or node.get("name")
                changed = True
        tehsil = next((n for n in loc if isinstance(n, dict) and n.get("level") == "tehsil"), None)
        if tehsil and tehsil.get("id") in parents:
            for n in loc:
                if isinstance(n, dict) and n.get("level") == "district":
                    n["id"], n["name"] = parents[tehsil["id"]]
                    changed = True
        return loc, changed
    if not isinstance(loc, dict):
        return loc, False
    for level, node in loc.items():
        if isinstance(node, dict) and node.get("id") in moves:
            new_id, new_name = moves[node["id"]]
            node["id"] = new_id
            if new_name:
                node["name"] = new_name
            changed = True
    tehsil = loc.get("tehsil")
    if isinstance(tehsil, dict) and tehsil.get("id") in parents:
        did, dname = parents[tehsil["id"]]
        district = loc.get("district") if isinstance(loc.get("district"), dict) else {}
        if district.get("id") != did:
            loc["district"] = {**district, "id": did, "name": dname}
            changed = True
    return loc, changed


def _reparent_village_chain(loc, village_id: str, tehsil: tuple, district: tuple):
    """Village keeps its id; only the tehsil/district nodes above it change. tehsil/district are
    (id, name). Returns (loc, changed)."""
    changed = False
    if isinstance(loc, list):
        if not any(isinstance(n, dict) and n.get("level") == "village" and n.get("id") == village_id for n in loc):
            return loc, False
        for n in loc:
            if isinstance(n, dict) and n.get("level") in ("tehsil", "district"):
                want = tehsil if n["level"] == "tehsil" else district
                if (n.get("id"), n.get("name")) != want:
                    n["id"], n["name"] = want
                    changed = True
        return loc, changed
    if not isinstance(loc, dict):
        return loc, False
    village = loc.get("village")
    if not (isinstance(village, dict) and village.get("id") == village_id):
        return loc, False
    for level, want in (("tehsil", tehsil), ("district", district)):
        node = loc.get(level) if isinstance(loc.get(level), dict) else {}
        if (node.get("id"), node.get("name")) != want:
            loc[level] = {**node, "id": want[0], "name": want[1]}
            changed = True
    return loc, changed


def repoint_village_parent(conn, village_id: str, tehsil: tuple, district: tuple) -> dict:
    """A village moves to another tehsil with its id UNCHANGED (no crosswalk row: nothing is
    retired). Inside the caller's transaction, never commits: india_villages.tehsil_id follows,
    and every catalogued chain whose village node is this village gets the new tehsil/district
    nodes. Plain id columns hold the village id, which does not change, so they are untouched."""
    done = {}
    tables = set(_tables(conn))
    for table, col, how in REFERENCE_CATALOGUE:
        if table not in tables or col not in {c for c, _ in _columns(conn, table)}:
            continue
        key = f"{table}.{col}"
        if how == "parent":
            done[key] = conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE id = ? AND "{col}" != ?',
                                     (tehsil[0], village_id, tehsil[0])).rowcount
        elif how == "chain":
            n = 0
            for rowid, raw in conn.execute(f'SELECT rowid, "{col}" FROM "{table}" WHERE "{col}" LIKE ?',
                                           ("%" + village_id + "%",)).fetchall():
                try:
                    loc = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                loc, changed = _reparent_village_chain(loc, village_id, tehsil, district)
                if changed:
                    conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE rowid = ?',
                                 (json.dumps(loc, ensure_ascii=False), rowid))
                    n += 1
            done[key] = n
    return done


def repoint(conn, moves: dict, parents: dict | None = None, village_parent_moves: dict | None = None) -> dict:
    """Re-point every catalogued reference inside the caller's transaction. Never commits.
    moves: old_id -> (new_id, new_name); parents: new tehsil id -> (district id, name) for moved
    tehsils; village_parent_moves: old tehsil id -> new tehsil id (india_villages.tehsil_id).
    Returns {"table.column": rows_changed}. Raises sqlite3.IntegrityError on a unique clash (the
    caller rolls back)."""
    parents = parents or {}
    village_parent_moves = village_parent_moves or {}
    done = {}
    tables = set(_tables(conn))
    for table, col, how in REFERENCE_CATALOGUE:
        if table not in tables or col not in {c for c, _ in _columns(conn, table)}:
            continue
        key = f"{table}.{col}"
        if how in ("keep", "self"):
            continue
        if how == "parent":
            n = 0
            for old, new in village_parent_moves.items():
                n += conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE "{col}" = ?', (new, old)).rowcount
            for old, (new, _name) in moves.items():
                if old not in village_parent_moves:
                    n += conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE "{col}" = ?', (new, old)).rowcount
            done[key] = n
        elif how == "chain":
            watch = set(moves) | set(parents)
            n = 0
            rows = conn.execute(f'SELECT rowid, "{col}" FROM "{table}" WHERE "{col}" IS NOT NULL').fetchall()
            for rowid, raw in rows:
                if not raw or not any(w in raw for w in watch):
                    continue
                try:
                    loc = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                # a member saved under an OLD tehsil id: move tehsil first so parents (keyed by new id) apply
                loc, changed = _repoint_chain(loc, moves, parents)
                if changed:
                    conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE rowid = ?',
                                 (json.dumps(loc, ensure_ascii=False), rowid))
                    n += 1
            done[key] = n
        elif how == "wallet":
            n = 0
            for old, (new, _name) in moves.items():
                old_w = conn.execute(f'SELECT id, balance_qoins, owner_type FROM "{table}" WHERE "{col}" = ? '
                                     "AND owner_type NOT IN ('user', 'case')", (old,)).fetchall()
                for wid, bal, otype in old_w:
                    has_new = conn.execute(f'SELECT id FROM "{table}" WHERE owner_type = ? AND "{col}" = ?',
                                           (otype, new)).fetchone()
                    if has_new:
                        # both places have a council wallet: the retired one's Qoins move to the
                        # survivor's wallet; the retired row stays as a balance-0 history row with
                        # its own past ledger and mint log (single ledger, A0, 2026-12-22)
                        import wallet_core
                        try:
                            moved = wallet_core.absorb_wallet(conn, wid, has_new[0])
                        except ValueError as e:
                            raise sqlite3.IntegrityError(f"wallet {otype}:{old}: {e}") from e
                        n += 1 if moved else 0
                    else:
                        # same wallet, same balance and ledger: only its owner label follows the place
                        n += conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE id = ?', (new, wid)).rowcount
            done[key] = n
        else:
            keys = _unique_keys(conn, table, col)
            if not keys:
                n = 0
                for old, (new, _name) in moves.items():
                    n += conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE "{col}" = ?', (new, old)).rowcount
                done[key] = n
            else:
                done[key] = _repoint_with_collisions(conn, table, col, keys, moves)
    return done


# What to do when a retired place's row would collide with the survivor's row on a UNIQUE key
# (owner-approved 2026-12-15, after production's Phase B dry run hit location_translations and
# location_elements). A table with a unique key on the place column but no rule here stops the run.
#   rank_source   location_translations: the better source wins (manual > curated > official >
#                 machine > NULL/unknown, which ranks lowest); on a tie the survivor's row wins.
#   sum:<cols>    counters: add the retired row's values into the survivor's row, then delete the
#                 retired row; updated_at (if the table has it) is set to now, since the counts changed.
#   drop_retired  the same person already holds the same role/access at the survivor: drop the copy.
SOURCE_RANK = {"manual": 4, "curated": 3, "official": 2, "machine": 1}
COLLISION_RULES = {
    "location_translations": "rank_source",
    "location_elements": "sum:fire_count,earth_count,air_count,water_count,space_count,total_users,birth_users",
    "collective_karma": "sum:points",
    "staff_roles": "drop_retired",
    "temporary_location_access": "drop_retired",
}


def _unique_keys(conn, table: str, col: str) -> list:
    """Every UNIQUE index / primary key of `table` that includes `col`: [(other columns, partial
    WHERE clause or None)]. Read from the database itself, so a new unique key is never missed."""
    out = []
    for idx in conn.execute(f'PRAGMA index_list("{table}")').fetchall():
        name, unique, partial = idx[1], idx[2], idx[4] if len(idx) > 4 else 0
        if not unique:
            continue
        cols = [r[2] for r in conn.execute(f'PRAGMA index_info("{name}")').fetchall()]
        if col not in cols or None in cols:
            continue
        where = None
        if partial:
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?", (name,)).fetchone()[0]
            upper = sql.upper()
            where = sql[upper.rindex(" WHERE ") + 7:].strip()
        out.append(([c for c in cols if c != col], where))
    return out


def _repoint_with_collisions(conn, table: str, col: str, keys: list, moves: dict):
    """Re-point row by row; a row that would clash with the survivor's row follows COLLISION_RULES.
    Returns an int (rows re-pointed) when nothing clashed, else a one-line summary."""
    tcols = {c for c, _ in _columns(conn, table)}
    rule = COLLISION_RULES.get(table)
    moved = clashed = surv_kept = ret_kept = deleted = 0
    for old, (new, _name) in moves.items():
        for (rowid,) in conn.execute(f'SELECT rowid FROM "{table}" WHERE "{col}" = ?', (old,)).fetchall():
            hit = None
            for others, where in keys:
                pred = f" AND ({where})" if where else ""
                if where and not conn.execute(f'SELECT 1 FROM "{table}" WHERE rowid = ?{pred}', (rowid,)).fetchone():
                    continue
                vals = ()
                if others:
                    sel = ", ".join(f'"{c}"' for c in others)
                    vals = tuple(conn.execute(f'SELECT {sel} FROM "{table}" WHERE rowid = ?', (rowid,)).fetchone())
                cond = "".join(f' AND "{c}" IS ?' for c in others)
                hit = conn.execute(f'SELECT rowid FROM "{table}" WHERE "{col}" = ?{cond}{pred}',
                                   (new, *vals)).fetchone()
                if hit:
                    break
            if not hit:
                conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE rowid = ?', (new, rowid))
                moved += 1
                continue
            surv = hit[0]
            clashed += 1
            if rule is None:
                raise sqlite3.IntegrityError(
                    f"{table}: a row for {old} clashes with {new}'s row on a unique key and this table has no "
                    "merge rule (location_history_core.COLLISION_RULES); a person must decide")
            if rule == "rank_source":
                r_src, s_src = conn.execute(f'SELECT (SELECT source FROM "{table}" WHERE rowid = ?), '
                                            f'(SELECT source FROM "{table}" WHERE rowid = ?)', (rowid, surv)).fetchone()
                if SOURCE_RANK.get(r_src, 0) > SOURCE_RANK.get(s_src, 0):
                    conn.execute(f'DELETE FROM "{table}" WHERE rowid = ?', (surv,))
                    conn.execute(f'UPDATE "{table}" SET "{col}" = ? WHERE rowid = ?', (new, rowid))
                    ret_kept += 1
                else:
                    conn.execute(f'DELETE FROM "{table}" WHERE rowid = ?', (rowid,))
                    surv_kept += 1
                deleted += 1
            elif rule.startswith("sum:"):
                cols = [c for c in rule[4:].split(",") if c in tcols]
                sets = ", ".join(f'"{c}" = COALESCE("{c}", 0) + COALESCE((SELECT "{c}" FROM "{table}" WHERE rowid = ?), 0)'
                                 for c in cols)
                if "updated_at" in tcols:
                    sets += ", updated_at = CURRENT_TIMESTAMP"
                conn.execute(f'UPDATE "{table}" SET {sets} WHERE rowid = ?', (*([rowid] * len(cols)), surv))
                conn.execute(f'DELETE FROM "{table}" WHERE rowid = ?', (rowid,))
                surv_kept += 1
                deleted += 1
            elif rule == "drop_retired":
                conn.execute(f'DELETE FROM "{table}" WHERE rowid = ?', (rowid,))
                surv_kept += 1
                deleted += 1
            else:
                raise sqlite3.IntegrityError(f"{table}: unknown merge rule {rule!r}")
    if not clashed:
        return moved
    how = " (counters summed into the survivor)" if rule.startswith("sum:") else ""
    return (f"{moved} re-pointed, {clashed} clashed (survivor kept {surv_kept}, retired kept {ret_kept}, "
            f"deleted {deleted}){how}")
