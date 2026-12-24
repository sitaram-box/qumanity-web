"""Family Tree: the Nuclear Family Node architecture (2026-10-20 restructure).

A `family_groups` row is now a NUCLEAR FAMILY UNIT (a marriage), not a generic container -- the
tree is built out of marriage pairs, not individual people. `family_nodes` stays exactly what it
was: a person reference (claimed or empty, is_deceased-aware). A unit names its two founders
directly (husband_node_id, wife_node_id); the "lineage vs marital" split from the previous pass
dissolves, since activate_timeline()'s "parents' group" and marry_timeline()'s "my own group" are
now literally the same operation (find-or-create a couple-unit) applied to different pairs.

  - family_nodes / family_parent_links: unchanged. A node is a person; a parent_link is a raw
    genealogical fact (X is a parent of Y), independent of which unit currently organizes the tree.
  - family_spouse_links: DEPRECATED, no longer written by new code (kept, historical rows only --
    a marriage is now the unit itself: family_groups.husband_node_id/wife_node_id). tree_for_group()
    synthesizes an equivalent spouse-link entry from a unit's own founder pair, so the (unchanged
    this pass) D3 frontend's spouse-connector still renders for marriages created under the new model.
  - family_groups: now a unit. husband_node_id/wife_node_id are its two founders (one may be an
    empty, not-yet-claimed node). husband_parent_group_id/wife_parent_group_id each point at the
    founder's OWN birth unit, if the tree already knows it -- a unit can have 0, 1 or 2 parent
    units, which is exactly why this was never renderable as a single d3.tree() hierarchy across
    multiple generations: a married couple has two ancestries, almost always two separate,
    unrelated families, meeting only at this one marriage. The D3 side's answer (approved) is to
    render one unit's own immediate neighborhood at a time -- see GET .../neighborhood.
  - family_group_members: a unit's own chat roster -- "just the parents and their children," per
    spec. is_admin is no longer derived from a spouse edge; it's set directly from being a founder
    (husband_node_id/wife_node_id) at creation, or granted the moment an empty founder slot is
    claimed (see link_node_to_user()). A join-request from anyone else is always a plain member,
    never admin -- founders are the only admins, full stop.
  - family_group_nodes: still needed for UNMARRIED children -- a couple's kids who haven't founded
    their own unit are individual family_nodes rows tracked here, not units themselves. Married
    children show up instead as their OWN family_groups row, linked back via
    husband_parent_group_id/wife_parent_group_id.

Dormancy (computed live, never stored, same house style as _node_display_name()/_node_dob()
refusing to trust a stale snapshot once a node is claimed): a unit is dormant once NEITHER founder
slot is a filled, alive node. Admin authority for a dormant unit's own chat doesn't move -- a
founder's own admin row is historical fact -- but authority to act on the unit's CHILD units
(rename/link/mark-deceased reaching a dormant ancestor) passes up through EITHER parent-group
chain, deliberately with no patrilineal/matrilineal default: any reachable active ancestor on
either side is an equally valid authority. See _is_admin_of_group().

One schema addition beyond the four columns on family_groups: people_requests.target_node_id.
Needed because the old admin-derivation-via-spouse_links this module's PREVIOUS pass built has no
source of truth left to derive from once family_spouse_links is deprecated -- a spousal join now
means "let me claim this unit's still-empty founder slot," which is a *request to be linked*
(self-initiated, approval-gated), not the admin-initiated, instant link_node_to_user(). Recording
which node the requester means to become, on the request itself, is the explicit, simple way to
thread that through social_core.decide_request()'s existing accept flow without re-deriving intent
from an edge table that no longer exists for new marriages.

Real-world family structure (2026-10-26): the paragraph above still describes the generic
self-service join (a parent/grandparent placeholder a child's activation wizard matched, still
approval-gated via request_join_group()/decide_request()). A MARRIAGE is no longer this -- the
founder's ruling is that a declared mutual fact between two people doesn't need a third party's
sign-off, unlike every other join here. marry_timeline()'s two founder-slot-claiming branches call
_claim_founder_slot() directly instead (the exact same re-pointing mechanics add_member()'s accept
branch already used, just invoked synchronously instead of behind an approval queue), and the
other founder gets a courtesy notification (_notify_marriage()), never a blocking request. Active
unit membership (family_group_members -- never the tree itself) is now a live-computed function of
the tree shape and marital status, not a one-off grant made at the moment a wizard runs -- see
_sync_family_membership(), called at the end of activate_timeline(), every marry_timeline() exit
path, add_member()'s founder-slot claim, and link_node_to_user().
"""
from __future__ import annotations

import datetime as dt
import json
import re

import cycle_middleware

SCHEMA = """
CREATE TABLE IF NOT EXISTS family_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claimed_user_id INTEGER,              -- NULL = empty/unclaimed
    created_by_user_id INTEGER NOT NULL,
    display_name TEXT NOT NULL,           -- authoritative while empty; once claimed, users.name wins (see _node_display_name)
    gender TEXT,
    dob_approx TEXT,                      -- only meaningful while empty; once claimed, users.dob wins (see _node_dob)
    status TEXT NOT NULL DEFAULT 'empty', -- empty | claimed
    is_deceased INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    claimed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_family_nodes_claimed_user ON family_nodes(claimed_user_id) WHERE claimed_user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_family_nodes_created_by ON family_nodes(created_by_user_id);
CREATE INDEX IF NOT EXISTS idx_family_nodes_display_name ON family_nodes(display_name);

CREATE TABLE IF NOT EXISTS family_parent_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_node_id INTEGER NOT NULL,
    child_node_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active', -- active | deceased -- describes the PARENT, not the edge
    created_by_user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (parent_node_id, child_node_id)
);
CREATE INDEX IF NOT EXISTS idx_family_parent_links_child ON family_parent_links(child_node_id);
CREATE INDEX IF NOT EXISTS idx_family_parent_links_parent ON family_parent_links(parent_node_id);

-- Deprecated (2026-10-20): kept for historical rows only. A marriage is now the unit itself
-- (family_groups.husband_node_id/wife_node_id); see this module's docstring.
CREATE TABLE IF NOT EXISTS family_spouse_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_lo_id INTEGER NOT NULL,
    node_hi_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'active', -- active | separated | deceased
    created_by_user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (node_lo_id, node_hi_id)
);
CREATE INDEX IF NOT EXISTS idx_family_spouse_links_lo ON family_spouse_links(node_lo_id);
CREATE INDEX IF NOT EXISTS idx_family_spouse_links_hi ON family_spouse_links(node_hi_id);

CREATE TABLE IF NOT EXISTS family_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_by_user_id INTEGER NOT NULL,   -- historical/audit only -- NOT the permission-check column
    kind TEXT NOT NULL DEFAULT 'unit',     -- historical ('lineage'|'marital') on old rows; always 'unit' going forward
    husband_node_id INTEGER,               -- FK family_nodes -- one of this unit's two founders
    wife_node_id INTEGER,                  -- FK family_nodes -- the other founder
    husband_parent_group_id INTEGER,       -- FK family_groups -- husband's OWN birth unit, if known
    wife_parent_group_id INTEGER,          -- FK family_groups -- wife's OWN birth unit, if known
    marriage_status TEXT NOT NULL DEFAULT 'active',  -- active | separated | dissolved (no mutator route built yet)
    eldest_node_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_family_groups_creator ON family_groups(created_by_user_id);

CREATE TABLE IF NOT EXISTS family_group_members (
    group_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'approved',  -- approved | left | pending (re-invited after leaving/removal)
    is_admin INTEGER NOT NULL DEFAULT 0,
    invited_by INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (group_id, user_id)
);

CREATE TABLE IF NOT EXISTS family_group_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_family_group_messages ON family_group_messages(group_id, id);

CREATE TABLE IF NOT EXISTS family_group_nodes (
    group_id INTEGER NOT NULL,
    node_id INTEGER NOT NULL,
    added_by_user_id INTEGER NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (group_id, node_id)
);
"""

MAX_MESSAGE_CHARS = 1000
MAX_NODE_NAME_CHARS = 80  # matches the registration/activation forms' own name-field limit


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)

    user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    if "timeline_activated_at" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN timeline_activated_at TEXT")

    node_cols = {r["name"] for r in conn.execute("PRAGMA table_info(family_nodes)")}
    if "is_deceased" not in node_cols:
        conn.execute("ALTER TABLE family_nodes ADD COLUMN is_deceased INTEGER NOT NULL DEFAULT 0")
    # 2026-11-01 (Phase 2, the Unclaimed Profile Card editor's "Approximate Age" field): nullable,
    # additive, same lazy ALTER pattern as every other column above -- NOT a reuse of dob_approx,
    # which is a (never actually wired to any UI) approximate DATE OF BIRTH; this is a plain
    # integer number of years, since fabricating a birth date from an age was explicitly ruled out.
    # Only ever meaningful for an unclaimed node -- a claimed one's age always comes live from
    # users.dob instead (see _person_summary()/_node_age()).
    if "approximate_age" not in node_cols:
        conn.execute("ALTER TABLE family_nodes ADD COLUMN approximate_age INTEGER")
    # 2026-11-18 (Phase 1 Item 3, Family Tree sibling ordering): nullable, additive, same lazy
    # ALTER pattern as approximate_age above. A manual override only -- see _sort_people_by_birth()
    # for how this combines with a real/approximate DOB, which wins whenever either is known.
    if "birth_order" not in node_cols:
        conn.execute("ALTER TABLE family_nodes ADD COLUMN birth_order INTEGER")

    member_cols = {r["name"] for r in conn.execute("PRAGMA table_info(family_group_members)")}
    if "is_admin" not in member_cols:
        conn.execute("ALTER TABLE family_group_members ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")

    group_cols = {r["name"] for r in conn.execute("PRAGMA table_info(family_groups)")}
    if "owner_user_id" in group_cols and "created_by_user_id" not in group_cols:
        conn.execute("ALTER TABLE family_groups RENAME COLUMN owner_user_id TO created_by_user_id")
        group_cols = {r["name"] for r in conn.execute("PRAGMA table_info(family_groups)")}
    if "kind" not in group_cols:
        conn.execute("ALTER TABLE family_groups ADD COLUMN kind TEXT NOT NULL DEFAULT 'unit'")
    for col, ddl in (
        ("husband_node_id", "INTEGER"), ("wife_node_id", "INTEGER"),
        ("husband_parent_group_id", "INTEGER"), ("wife_parent_group_id", "INTEGER"),
        ("marriage_status", "TEXT NOT NULL DEFAULT 'active'"),
    ):
        if col not in group_cols:
            conn.execute(f"ALTER TABLE family_groups ADD COLUMN {col} {ddl}")
    # Indexed here, not in SCHEMA's CREATE TABLE block -- on an already-existing family_groups
    # table, CREATE TABLE IF NOT EXISTS is a no-op, so an index on these columns would run before
    # the ALTERs above ever add them.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_family_groups_husband_parent ON family_groups(husband_parent_group_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_family_groups_wife_parent ON family_groups(wife_parent_group_id)")

    # people_requests is social_core.py's own table -- this is the same lazy, defensive
    # cross-module ALTER pattern identity_core.py already uses on `users` (a table db/schema.sql
    # owns). Needed because the spouse-join request now means "let me claim this specific empty
    # founder node," and family_spouse_links -- the OLD way to derive that intent -- is deprecated.
    pr_cols = {r["name"] for r in conn.execute("PRAGMA table_info(people_requests)")}
    if pr_cols and "target_node_id" not in pr_cols:
        conn.execute("ALTER TABLE people_requests ADD COLUMN target_node_id INTEGER")

    conn.commit()


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---- Node helpers: a claimed node's name/dob always resolve live from `users`, never from the
# node's own (possibly stale) snapshot columns, which only matter while the node is still empty ----

def _node_display_name(conn, node_id: int):
    row = conn.execute("SELECT claimed_user_id, display_name FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        return None
    if row["claimed_user_id"]:
        u = conn.execute("SELECT name FROM users WHERE id = ?", (row["claimed_user_id"],)).fetchone()
        return u["name"] if u else row["display_name"]
    return row["display_name"]


def _node_dob(conn, node_id: int):
    row = conn.execute("SELECT claimed_user_id, dob_approx FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        return None
    if row["claimed_user_id"]:
        u = conn.execute("SELECT dob FROM users WHERE id = ?", (row["claimed_user_id"],)).fetchone()
        return u["dob"] if u else None
    return row["dob_approx"]


def _node_is_deceased(conn, node_id: int) -> bool:
    row = conn.execute("SELECT is_deceased FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    return bool(row and row["is_deceased"])


def _claimed_user_for_node(conn, node_id):
    if not node_id:
        return None
    row = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    return row["claimed_user_id"] if row else None


def create_node(conn, created_by_user_id: int, display_name: str, gender=None, dob_approx=None,
                 claimed_user_id=None, is_deceased=False, approximate_age=None) -> int:
    display_name = (display_name or "").strip()
    if not display_name:
        raise ValueError("A name is required")
    now = _now()
    cur = conn.execute(
        """INSERT INTO family_nodes (claimed_user_id, created_by_user_id, display_name, gender, dob_approx,
                                      status, is_deceased, approximate_age, created_at, claimed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (claimed_user_id, created_by_user_id, display_name, gender, dob_approx,
         "claimed" if claimed_user_id else "empty", 1 if is_deceased else 0, approximate_age,
         now, now if claimed_user_id else None),
    )
    return cur.lastrowid


# ---- Dormancy and admin authority (2026-10-20): a unit is dormant once NEITHER founder slot is a
# filled, alive node -- computed live, never stored. Authority to act on a dormant unit's own
# descendant units passes up through EITHER parent-group chain -- deliberately no default side. ----

def _group_is_dormant(conn, group_id) -> bool:
    row = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not row:
        return False

    def alive(node_id):
        if not node_id:
            return False
        n = conn.execute("SELECT is_deceased FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
        return bool(n) and not n["is_deceased"]

    return not (alive(row["husband_node_id"]) or alive(row["wife_node_id"]))


def _founder_alive_match(conn, user_id: int, group_id: int) -> bool:
    """True if user_id IS one of this group's two founders, and that founder is currently alive."""
    row = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not row:
        return False
    for node_id in (row["husband_node_id"], row["wife_node_id"]):
        if not node_id:
            continue
        n = conn.execute("SELECT claimed_user_id, is_deceased FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
        if n and n["claimed_user_id"] == user_id and not n["is_deceased"]:
            return True
    return False


def _is_admin_of_group(conn, user_id: int, group_id: int, _visited=None) -> bool:
    """True if user_id currently has administrative authority over group_id: a living founder (or,
    failing that, any approved is_admin=1 membership row -- the same check, generalized) of this
    unit if it's still active; if the unit has gone dormant (both founders deceased), authority is
    inherited from ANY reachable active ancestor on EITHER the husband's or the wife's parent-group
    chain -- no patrilineal/matrilineal default. _visited guards a pathological cycle."""
    _visited = _visited if _visited is not None else set()
    if group_id in _visited:
        return False
    _visited.add(group_id)

    if _founder_alive_match(conn, user_id, group_id):
        return True
    if not _group_is_dormant(conn, group_id):
        return bool(conn.execute(
            "SELECT 1 FROM family_group_members WHERE group_id = ? AND user_id = ? AND is_admin = 1 AND status = 'approved'",
            (group_id, user_id),
        ).fetchone())

    row = conn.execute(
        "SELECT husband_parent_group_id, wife_parent_group_id FROM family_groups WHERE id = ?", (group_id,)
    ).fetchone()
    if not row:
        return False
    return any(
        pid and _is_admin_of_group(conn, user_id, pid, _visited)
        for pid in (row["husband_parent_group_id"], row["wife_parent_group_id"])
    )


def _resolve_group_admin_user_id(conn, group_id: int, _visited=None) -> int | None:
    """Finds ONE real user_id who currently holds admin authority over group_id -- the same
    authority _is_admin_of_group() checks for, resolved instead of merely tested against a
    candidate. Used by request_join_group() (2026-11-18 fix) to address a join request to an actual
    admin instead of family_groups.created_by_user_id, which this module's own schema comment
    already documents as historical/audit only, never the permission-check column -- the exact
    anti-pattern create_group()'s own creator-admin grant was just removed for.

    Mirrors _is_admin_of_group()'s own resolution order: any current, approved is_admin=1 row first
    (deterministic tie-break by user_id if more than one -- e.g. both founders have claimed and are
    admins -- since people_requests addresses exactly one to_user_id); failing that, dormant-ancestor
    succession through either parent-group chain. Returns None if nobody currently holds admin
    authority at all (e.g. both founder slots are still unclaimed placeholders) -- a real,
    user-facing state the caller must handle, not something to silently route around."""
    _visited = _visited if _visited is not None else set()
    if group_id in _visited:
        return None
    _visited.add(group_id)

    row = conn.execute(
        "SELECT user_id FROM family_group_members WHERE group_id = ? AND is_admin = 1 AND status = 'approved' "
        "ORDER BY user_id LIMIT 1",
        (group_id,),
    ).fetchone()
    if row:
        return row["user_id"]

    if not _group_is_dormant(conn, group_id):
        return None

    group = conn.execute(
        "SELECT husband_parent_group_id, wife_parent_group_id FROM family_groups WHERE id = ?", (group_id,)
    ).fetchone()
    if not group:
        return None
    for pid in (group["husband_parent_group_id"], group["wife_parent_group_id"]):
        if pid:
            found = _resolve_group_admin_user_id(conn, pid, _visited)
            if found:
                return found
    return None


def _is_admin_of_node_group(conn, user_id: int, node_id: int) -> bool:
    """True if user_id has administrative authority (see _is_admin_of_group, including dormant
    ancestor succession) over AT LEAST ONE unit this node belongs to -- the shared check
    mark_deceased()/rename_node()/link_node_to_user() all need. A node can be in more than one
    unit; any one of them being admin-accessible is enough."""
    group_ids = [r["group_id"] for r in conn.execute("SELECT group_id FROM family_group_nodes WHERE node_id = ?", (node_id,))]
    return any(_is_admin_of_group(conn, user_id, gid) for gid in group_ids)


def mark_deceased(conn, user_id: int, node_id: int, is_deceased: bool = True) -> None:
    """Toggles a node's deceased flag. Any admin (including one who inherited authority from a
    dormant ancestor unit) of a group this node belongs to may do this -- purely a tree-display
    attribute, never touching the real users row or that account's login capability even for a
    claimed node (a real, separate, far more sensitive admin action)."""
    if not conn.execute("SELECT 1 FROM family_nodes WHERE id = ?", (node_id,)).fetchone():
        raise LookupError("Node not found")
    if not _is_admin_of_node_group(conn, user_id, node_id):
        raise PermissionError("Only an admin of a group this person belongs to can change this")
    conn.execute("UPDATE family_nodes SET is_deceased = ? WHERE id = ?", (1 if is_deceased else 0, node_id))
    conn.commit()


def rename_node(conn, user_id: int, node_id: int, new_name) -> None:
    """Renames an EMPTY node's display name -- never a claimed one. A claimed node's visible name
    always comes live from users.name (see _node_display_name()), so renaming the snapshot column
    here would silently do nothing visible -- refusing outright is less confusing than a no-op.
    Any admin of a group this node belongs to may do this."""
    row = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        raise LookupError("Node not found")
    if row["claimed_user_id"]:
        raise ValueError("This person has a real Qumanity account -- their name can only be changed on their own profile")
    if not _is_admin_of_node_group(conn, user_id, node_id):
        raise PermissionError("Only an admin of a group this person belongs to can change this")
    new_name = (new_name or "").strip()
    if not new_name:
        raise ValueError("A name is required")
    if len(new_name) > MAX_NODE_NAME_CHARS:
        raise ValueError(f"Name is too long (max {MAX_NODE_NAME_CHARS} characters)")
    conn.execute("UPDATE family_nodes SET display_name = ? WHERE id = ?", (new_name, node_id))
    conn.commit()


def update_node_details(conn, user_id: int, node_id: int, name=None, gender=None, approximate_age=None) -> None:
    """The Unclaimed Profile Card editor's 'Save' action (Phase 2, 2026-11-01): updates an EMPTY
    node's name, gender and/or approximate age together in one call -- never a claimed one, same
    refusal and reasoning as rename_node() (whose name-only path this supersedes for the Profile
    Card specifically; rename_node() itself is untouched and still used by the Add/Edit flows that
    only ever touch a name). Each argument is applied ONLY when explicitly passed (not None) -- a
    partial edit (e.g. just correcting the approximate age) never resets the others to blank,
    satisfying the work order's "do not silently discard an existing [detail] when a user edits
    one field." Updates the existing row in place: never creates a second node, never touches
    family_parent_links/family_group_nodes -- this node's identity and every existing relationship
    survive untouched."""
    row = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        raise LookupError("Node not found")
    if row["claimed_user_id"]:
        raise ValueError("This person has a real Qumanity account -- their details can only be changed on their own profile")
    if not _is_admin_of_node_group(conn, user_id, node_id):
        raise PermissionError("Only an admin of a group this person belongs to can change this")
    sets, vals = [], []
    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("A name is required")
        if len(name) > MAX_NODE_NAME_CHARS:
            raise ValueError(f"Name is too long (max {MAX_NODE_NAME_CHARS} characters)")
        sets.append("display_name = ?"); vals.append(name)
    if gender is not None:
        if gender not in VALID_NODE_GENDERS:
            raise ValueError("Unknown gender")
        sets.append("gender = ?"); vals.append(gender)
    if approximate_age is not None:
        try:
            approximate_age = int(approximate_age)
        except (TypeError, ValueError):
            raise ValueError("Approximate age must be a number")
        if approximate_age < 0 or approximate_age > 130:
            raise ValueError("Approximate age must be between 0 and 130")
        sets.append("approximate_age = ?"); vals.append(approximate_age)
    if not sets:
        return
    vals.append(node_id)
    conn.execute(f"UPDATE family_nodes SET {', '.join(sets)} WHERE id = ?", vals)
    conn.commit()


def set_birth_order(conn, user_id: int, node_id: int, birth_order) -> None:
    """Sets node_id's manual birth_order override (2026-11-18, Phase 1 Item 3) -- the sort key
    _sort_people_by_birth() falls back to once neither a real nor an approximate date of birth is
    known. Unlike rename_node()/update_node_details(), this is NOT refused for a claimed node:
    birth_order has no live equivalent on `users` to defer to (a claimed node's name/gender/age all
    come live from there instead -- see _node_display_name()/_node_dob()/_person_summary() -- but
    nothing about a person's own account records where they fall among their siblings), so setting
    it here never risks the silent no-op renaming a claimed node's snapshot column would. Any admin
    of a group this node belongs to may set it -- same authority bar as mark_deceased(). Passing
    None clears the override (falling back to created_at once no DOB is known either)."""
    if not conn.execute("SELECT 1 FROM family_nodes WHERE id = ?", (node_id,)).fetchone():
        raise LookupError("Node not found")
    if not _is_admin_of_node_group(conn, user_id, node_id):
        raise PermissionError("Only an admin of a group this person belongs to can change this")
    if birth_order is not None:
        try:
            birth_order = int(birth_order)
        except (TypeError, ValueError):
            raise ValueError("Birth order must be a number")
        if birth_order < 0:
            raise ValueError("Birth order must be zero or positive")
    conn.execute("UPDATE family_nodes SET birth_order = ? WHERE id = ?", (birth_order, node_id))
    conn.commit()


def _resolve_target_user_id(conn, raw) -> int:
    """Accepts the 12-digit Public Search ID only -- spaces and dashes are stripped before
    matching, so '4060 2408 5969' and '4060-2408-5969' both normalize to the same 12 digits (a
    real bug this fixed, 2026-10-20: the previous version had NO path for a search code at all --
    an all-digit string was treated as a raw family_nodes/users primary key, which a real 12-digit
    code never is, so every correctly-typed Public ID was silently rejected as 'not found').
    Looked up the same way social_core.find_person() resolves one (see the 2026-12-02 note
    below -- this used to read account_ids.search_code directly). Raises ValueError if it isn't a valid 12-digit code or doesn't
    resolve to a real user -- never leaks which case failed, same as every other identity lookup
    in this project.

    2026-12-02 (Public ID unification): resolves the permanent users.public_id_12 -- the Q-Card
    number -- via social_core.resolve_public_id(), which still accepts a current
    account_ids.search_code until its 60-day fallback date. The digit-count check below stays
    here so a wrong-length entry keeps its own clearer message."""
    import social_core
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) != 12:
        raise ValueError("Enter a 12-digit Public ID")
    user_id = social_core.resolve_public_id(conn, digits)
    if not user_id:
        raise ValueError("No member found with that Public ID")
    return user_id


def _grant_founder_admin_if_applicable(conn, node_id: int, newly_claimed_user_id: int) -> None:
    """If node_id is a FOUNDER slot (husband_node_id or wife_node_id) of any unit, the newly-linked
    real person becomes that unit's co-admin immediately -- the natural consequence of founder
    status, not a new privilege being smuggled in via linking. A node that's just a plain
    child-member of a unit grants nothing extra here."""
    for g in conn.execute("SELECT id FROM family_groups WHERE husband_node_id = ? OR wife_node_id = ?", (node_id, node_id)):
        conn.execute(
            """INSERT INTO family_group_members (group_id, user_id, status, is_admin, invited_by, created_at)
               VALUES (?, ?, 'approved', 1, NULL, ?)
               ON CONFLICT(group_id, user_id) DO UPDATE SET status = 'approved', is_admin = 1""",
            (g["id"], newly_claimed_user_id, _now()),
        )


def _repoint_founder_slot(conn, group_id: int, old_node_id: int, new_node_id: int) -> None:
    """Swaps which node fills ONE unit's husband_node_id/wife_node_id -- just that column.
    family_group_nodes and family_parent_links are handled uniformly by _swap_node_references(),
    called alongside this, never by this function, so the two compose instead of overlapping."""
    group = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        return
    slot_col = "husband_node_id" if group["husband_node_id"] == old_node_id else "wife_node_id"
    conn.execute(f"UPDATE family_groups SET {slot_col} = ? WHERE id = ?", (new_node_id, group_id))


def _swap_node_references(conn, old_node_id: int, new_node_id: int, acted_by_user_id: int) -> None:
    """Re-points every family_group_nodes and family_parent_links row that references an
    unclaimed placeholder node to a real person's own existing node instead -- needed whenever
    that real person already has a node elsewhere, so the placeholder can never be claimed
    directly (family_nodes.claimed_user_id is globally unique). Row-by-row INSERT-then-DELETE,
    not a bulk UPDATE: a row that would collide with one new_node_id already has (either table's
    own UNIQUE constraint) is silently skipped (INSERT OR IGNORE) rather than crashing the whole
    swap. Global, not scoped to one group -- a placeholder being linked may already carry its own
    family_parent_links (e.g. a father placeholder linked as a parent during activate_timeline()),
    and those must move too, not just the founder-slot column a caller may separately update via
    _repoint_founder_slot(). The placeholder node itself is left in the database afterwards, just
    unreferenced by anything."""
    for row in conn.execute("SELECT group_id, added_by_user_id FROM family_group_nodes WHERE node_id = ?", (old_node_id,)).fetchall():
        conn.execute(
            "INSERT OR IGNORE INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
            (row["group_id"], new_node_id, row["added_by_user_id"], _now()),
        )
    conn.execute("DELETE FROM family_group_nodes WHERE node_id = ?", (old_node_id,))

    for row in conn.execute("SELECT child_node_id, created_by_user_id FROM family_parent_links WHERE parent_node_id = ?", (old_node_id,)).fetchall():
        conn.execute(
            "INSERT OR IGNORE INTO family_parent_links (parent_node_id, child_node_id, created_by_user_id, created_at) VALUES (?, ?, ?, ?)",
            (new_node_id, row["child_node_id"], row["created_by_user_id"], _now()),
        )
    for row in conn.execute("SELECT parent_node_id, created_by_user_id FROM family_parent_links WHERE child_node_id = ?", (old_node_id,)).fetchall():
        conn.execute(
            "INSERT OR IGNORE INTO family_parent_links (parent_node_id, child_node_id, created_by_user_id, created_at) VALUES (?, ?, ?, ?)",
            (row["parent_node_id"], new_node_id, row["created_by_user_id"], _now()),
        )
    conn.execute("DELETE FROM family_parent_links WHERE parent_node_id = ? OR child_node_id = ?", (old_node_id, old_node_id))


def _claim_founder_slot(conn, target_node_id: int, user_id: int) -> None:
    """Instantly claims an unclaimed founder-slot placeholder (target_node_id) as user_id's own
    self-node -- re-points whichever unit's husband_node_id/wife_node_id column holds it, swaps
    every other reference to the placeholder onto the real node, and grants founder-admin. Shared
    by add_member()'s approval-gated 'claim this slot' accept branch and marry_timeline()'s
    automatic, unapproved marriage-join path (2026-10-26 ruling: marriage is a declared mutual
    fact, not a claim needing a third party's sign-off, unlike every other join in this module --
    see this module's docstring). Caller's responsibility: confirm target_node_id is actually
    still unclaimed before calling."""
    self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    if not self_node:
        raise ValueError("Activate your Family Timeline before joining a Family Group")
    group = conn.execute(
        "SELECT id FROM family_groups WHERE husband_node_id = ? OR wife_node_id = ?", (target_node_id, target_node_id)
    ).fetchone()
    if group:
        _repoint_founder_slot(conn, group["id"], target_node_id, self_node["id"])
    _swap_node_references(conn, target_node_id, self_node["id"], user_id)
    _grant_founder_admin_if_applicable(conn, self_node["id"], user_id)


def _relink_placeholder_to_user(conn, placeholder_node_id: int, target_user_id: int, acted_by_user_id: int) -> dict:
    """The repoint-then-cascade mechanics shared by link_node_to_user() (admin-initiated, never
    consent-gated) and accept_relation_invite() (consent-initiated -- see notify_to_activate()):
    placeholder_node_id is still empty -> claim it directly as target_user_id's own self-node;
    target_user_id already has a self-node elsewhere -> re-point every reference onto THAT node
    instead, since family_nodes.claimed_user_id staying globally unique means the placeholder can
    never be claimed a second time (see _swap_node_references()'s own docstring). Either way,
    grants founder-admin if placeholder_node_id was a unit's founder slot, then cascades
    target_user_id's own pre-existing family into active membership
    (_cascade_relatives_after_link()). Caller's responsibility: confirm placeholder_node_id is
    still unclaimed before calling -- both current callers already do, in their own way. Extracted
    2026-11-16 from link_node_to_user()'s own body, unchanged, so accept_relation_invite() doesn't
    need a second implementation of this same delicate swap."""
    existing_self_node = conn.execute(
        "SELECT id FROM family_nodes WHERE claimed_user_id = ?", (target_user_id,)
    ).fetchone()
    if existing_self_node:
        real_node_id = existing_self_node["id"]
        founder_groups = conn.execute(
            "SELECT id FROM family_groups WHERE husband_node_id = ? OR wife_node_id = ?",
            (placeholder_node_id, placeholder_node_id),
        ).fetchall()
        for g in founder_groups:
            _repoint_founder_slot(conn, g["id"], placeholder_node_id, real_node_id)
        _swap_node_references(conn, placeholder_node_id, real_node_id, acted_by_user_id)
        if founder_groups:
            _grant_founder_admin_if_applicable(conn, real_node_id, target_user_id)
        return _cascade_relatives_after_link(conn, target_user_id)

    conn.execute(
        "UPDATE family_nodes SET claimed_user_id = ?, status = 'claimed', claimed_at = ? WHERE id = ?",
        (target_user_id, _now(), placeholder_node_id),
    )
    _grant_founder_admin_if_applicable(conn, placeholder_node_id, target_user_id)
    return _cascade_relatives_after_link(conn, target_user_id)


def link_node_to_user(conn, user_id: int, node_id: int, target) -> dict:
    """Links an EMPTY node to a real user -- an admin unilaterally identifying who this person
    really is. If that node is a unit's founder slot, the newly-linked person becomes that unit's
    co-admin (see _grant_founder_admin_if_applicable); otherwise this deliberately does NOT touch
    family_group_members at all -- adding a stranger into a group's chat without their own
    request/consent would reverse the join-then-approve model used everywhere else in this
    project. The linked person can still separately request to join if they want to.

    Only ever claims a node that is still empty -- a placeholder someone else already claimed
    stays refused outright, same as before.

    2026-10-25: a target who ALREADY has their own self-node elsewhere (they registered and
    activated independently, e.g. a parent who joined Qumanity before their child's activation
    wizard tried to link them) is no longer blocked with "already has their own profile node
    elsewhere". family_nodes.claimed_user_id staying globally unique means the placeholder can
    never be claimed a second time, so instead every reference to the placeholder is re-pointed
    to the target's own real node -- the exact mechanism the spousal-join flow (add_member()'s
    target_node_id path) already uses for the identical situation one role over. A founder-slot
    placeholder (husband_node_id/wife_node_id of some unit) also re-points that column and grants
    founder-admin, same as any fresh founder claim; a plain child-member placeholder only needs
    _swap_node_references(). The target is sent the same courtesy ping notify_to_activate()
    already sends for any other identity match; this is never consent-gated, consistent with
    every other admin-initiated link in this module.

    2026-11-XX: the target's own PRE-EXISTING family (their founded unit's full roster, or their
    birth unit's full roster) is now automatically cascaded into active membership too -- see
    _cascade_relatives_after_link() -- instead of leaving them to be individually re-found. Return
    value is now that cascade's own auditable dict (additive: the caller's previous `None` return
    is now this dict instead; api_family_link_node's response grows a "cascade" field, nothing
    existing changes)."""
    row = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        raise LookupError("Node not found")
    if row["claimed_user_id"]:
        raise ValueError("This node is already linked to a member")
    if not _is_admin_of_node_group(conn, user_id, node_id):
        raise PermissionError("Only an admin of a group this person belongs to can change this")
    target_user_id = _resolve_target_user_id(conn, target)

    # Checked up front, purely to decide whether to send the courtesy ping below -- the actual
    # repoint-or-claim logic re-derives this itself inside _relink_placeholder_to_user().
    had_existing_self_node = bool(conn.execute(
        "SELECT 1 FROM family_nodes WHERE claimed_user_id = ?", (target_user_id,)
    ).fetchone())
    cascade_result = _relink_placeholder_to_user(conn, node_id, target_user_id, user_id)
    # Members under 18 (2026-12-24): a link made without the person agreeing is recorded, so it
    # never counts as proof of close family when a minor picks a guardian (minor_core).
    import minor_core
    minor_core.record_unilateral_link(conn, target_user_id, user_id, node_id)
    if had_existing_self_node:
        _notify_linked(conn, user_id, target_user_id)
    conn.commit()
    return cascade_result


# ---- Link Member: invite and confirm (2026-12-03, Back Office/Tree plan step 6, owner decision
# "Link Member = invite + confirm"). An admin of the placeholder's unit names the person by Public
# ID; nothing in the tree changes until THAT person says "Yes, that's me" from their own requests
# inbox -- the existing kind='family_relation_invite' request, accepted by
# social_core.decide_request() -> accept_relation_invite(). link_node_to_user() above (instant,
# admin-only) stays for the phone app and older callers; the website no longer offers it. ----

def _invite_group_for_node(conn, node_id: int):
    """The unit an invite for node_id belongs to: the unit it founds if any, else the first unit
    it is a member of. None for a node in no unit."""
    row = conn.execute(
        "SELECT id FROM family_groups WHERE husband_node_id = ? OR wife_node_id = ? ORDER BY id LIMIT 1",
        (node_id, node_id),
    ).fetchone()
    if row:
        return row["id"]
    row = conn.execute("SELECT group_id FROM family_group_nodes WHERE node_id = ? ORDER BY group_id LIMIT 1", (node_id,)).fetchone()
    return row["group_id"] if row else None


def pending_link_invite(conn, node_id: int):
    """The waiting family_relation_invite for this placeholder, or None."""
    return conn.execute(
        """SELECT * FROM people_requests WHERE target_node_id = ? AND kind = 'family_relation_invite'
           AND status IN ('pending', 'waiting') ORDER BY id DESC LIMIT 1""",
        (node_id,),
    ).fetchone()


def send_link_invite(conn, user_id: int, node_id: int, target) -> dict:
    """Asks the member with Public ID `target` to confirm they are placeholder node_id. Any approved
    member (or admin) of a unit this node is in may ask. One waiting request per
    placeholder: asking the same person again is a no-op, asking someone else needs the first
    request cancelled. Never touches the tree itself."""
    row = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        raise LookupError("Node not found")
    if row["claimed_user_id"]:
        raise ValueError("This person is already linked to a member")
    # Any approved member of a unit this person is in may ASK (not only an admin): nothing changes
    # until the member confirms, and a child who added placeholder parents is a member, not an
    # admin, of that unit, so admin-only would leave most placeholders unlinkable.
    if not (_is_admin_of_node_group(conn, user_id, node_id) or _is_member_of_node_group(conn, user_id, node_id)):
        raise PermissionError("Only a member of this person's family unit can send this request")
    target_user_id = _resolve_target_user_id(conn, target)
    if target_user_id == user_id:
        raise ValueError("That is your own Public ID")
    group_id = _invite_group_for_node(conn, node_id)
    if group_id is None:
        raise ValueError("This person isn't part of a family unit yet")
    already_in = conn.execute(
        """SELECT 1 FROM family_group_nodes fgn JOIN family_nodes fn ON fn.id = fgn.node_id
           WHERE fgn.group_id = ? AND fn.claimed_user_id = ?""",
        (group_id, target_user_id),
    ).fetchone() or conn.execute(
        """SELECT 1 FROM family_groups g JOIN family_nodes fn ON fn.id IN (g.husband_node_id, g.wife_node_id)
           WHERE g.id = ? AND fn.claimed_user_id = ?""",
        (group_id, target_user_id),
    ).fetchone()
    if already_in:
        raise ValueError("They are already in this family unit")
    waiting = pending_link_invite(conn, node_id)
    if waiting:
        if waiting["to_user_id"] == target_user_id:
            return {"status": "invited", "already": True}
        raise ValueError("A request for this person is already waiting. Cancel it first to ask someone else.")
    label = _relationship_label(conn, user_id, node_id) or "Family member"
    notify_to_activate(conn, user_id, target_user_id, node_id, group_id, label)
    if pending_link_invite(conn, node_id) is None:
        # notify_to_activate() skips silently when this sender already has a request waiting with
        # this member for another person in the same unit.
        conn.rollback()
        raise ValueError("You already sent this member a request for someone else in this family unit.")
    conn.commit()
    return {"status": "invited", "already": False}


def cancel_link_invite(conn, user_id: int, node_id: int) -> int:
    """Withdraws the waiting request for this placeholder: its sender or a unit admin. Returns
    how many were withdrawn (0 when none was waiting)."""
    if not conn.execute("SELECT 1 FROM family_nodes WHERE id = ?", (node_id,)).fetchone():
        raise LookupError("Node not found")
    waiting = pending_link_invite(conn, node_id)
    if not (_is_admin_of_node_group(conn, user_id, node_id)
            or (waiting and waiting["from_user_id"] == user_id)
            or (not waiting and _is_member_of_node_group(conn, user_id, node_id))):
        raise PermissionError("Only the person who sent this request or a unit admin can cancel it")
    cur = conn.execute(
        """UPDATE people_requests SET status = 'cancelled', decided_at = ?
           WHERE target_node_id = ? AND kind = 'family_relation_invite' AND status IN ('pending', 'waiting')""",
        (_now(), node_id),
    )
    conn.commit()
    return cur.rowcount


def link_parent(conn, parent_node_id: int, child_node_id: int, created_by_user_id: int) -> None:
    conn.execute(
        """INSERT OR IGNORE INTO family_parent_links (parent_node_id, child_node_id, created_by_user_id, created_at)
           VALUES (?, ?, ?, ?)""",
        (parent_node_id, child_node_id, created_by_user_id, _now()),
    )


# ---- Naming (2026-10-20): '[HusbandCode]-[WifeCode]-[Surname] Family', both founders
# contributing -- not just whichever is eldest-and-alive, the old _group_name_from() rule this
# replaces. _pick_unit_eldest() below is a SEPARATE, still-needed concept (it picks which founder
# fills family_groups.eldest_node_id, unused by naming) and is untouched. ----

def _split_name_parts(full_name: str, explicit_middle: str = None) -> tuple:
    """(first, middle, last) tokens from a free-text name. `explicit_middle` -- a claimed user's
    own users.middle_name -- wins outright when given; otherwise any tokens strictly between the
    first and last word of `full_name` fill that role, so a name typed as one string ("A P J
    Abdul Kalam") still yields a sensible middle ("P J Abdul") without ever touching a dedicated
    middle-name field -- the only form an unclaimed placeholder node's name can take at all,
    since family_nodes has no middle_name column of its own."""
    tokens = (full_name or "").split()
    if not tokens:
        return "", "", ""
    first = tokens[0]
    last = tokens[-1] if len(tokens) > 1 else ""
    middle = (explicit_middle or "").strip() or " ".join(tokens[1:-1])
    return first, middle, last


def _name_parts_for_node(conn, node_id) -> tuple:
    """(first, middle, last) for a family_nodes.id -- live from `users` (name + middle_name) once
    claimed, same live-resolution rule as _node_display_name(); an unclaimed placeholder has no
    middle_name column at all, so its Middle comes purely from _split_name_parts()'s
    between-tokens fallback on its single display_name string."""
    if not node_id:
        return "", "", ""
    row = conn.execute("SELECT claimed_user_id, display_name FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        return "", "", ""
    if row["claimed_user_id"]:
        u = conn.execute("SELECT name, middle_name FROM users WHERE id = ?", (row["claimed_user_id"],)).fetchone()
        if u:
            return _split_name_parts(u["name"], u["middle_name"])
    return _split_name_parts(row["display_name"])


def _name_code(first: str, middle: str, last: str, fallback_last: str = "") -> str:
    """The 4-letter per-founder code, verified against the founder's own worked examples:
      "A"/"P J Abdul"/"Kalam" -> APAM | "Vishal"/-/"Kumar" -> VIAR
      "Sakshi"/no last (fallback="Kumar") -> SAAR (the "crucial rule": no surname of her own
      borrows the husband's) | "Amit"/no last/no fallback -> AMIT (self-pads from its own pool)

    `pool` is First+Middle run together (spaces stripped); its first 2 characters are the code's
    initials (First's own letters first, reaching into Middle only once First alone is shorter
    than 2 characters). The last 2 characters come from Last's own last 2 letters, or --  only
    when this side has no last name at all -- fallback_last's, or, failing both, the NEXT 2
    characters of the same pool (indices [2:4]), so a bare single name still yields a stable
    4-character code from itself alone. A pool/last shorter than 2 characters yields a shorter-
    than-4 code rather than padding with anything invented."""
    pool = (first or "") + (middle or "").replace(" ", "")
    initials = pool[:2].upper()
    effective_last = last or fallback_last
    tail = (effective_last[-2:] if effective_last else pool[2:4]).upper()
    return initials + tail


def _group_name_from_couple(conn, husband_node_id, wife_node_id) -> str:
    """'[HusbandCode]-[WifeCode]-[Surname] Family'. Surname is the husband's last name, or the
    wife's if he has none, or omitted entirely if neither does. When both have a last name and
    they DIFFER, the surname is '[HusbandLast] & [WifeLast]' rather than picking one silently.
    Falls back to 'Family Group' if neither founder is known yet (mirrors the old function's
    behavior for a not-yet-fully-formed unit)."""
    h_first, h_middle, h_last = _name_parts_for_node(conn, husband_node_id)
    w_first, w_middle, w_last = _name_parts_for_node(conn, wife_node_id)
    if not h_first and not w_first:
        return "Family Group"

    h_code = _name_code(h_first, h_middle, h_last) if h_first else ""
    w_code = _name_code(w_first, w_middle, w_last, fallback_last=h_last) if w_first else ""
    codes = "-".join(c for c in (h_code, w_code) if c)

    if h_last and w_last:
        surname = h_last if h_last.lower() == w_last.lower() else f"{h_last} & {w_last}"
    else:
        surname = h_last or w_last
    return f"{codes}-{surname} Family" if surname else f"{codes} Family"


def _pick_unit_eldest(conn, husband_node_id, wife_node_id):
    """Only ALIVE candidates are eligible (an admin must be alive); among those, earliest DOB
    wins. Falls back to earliest family_nodes.created_at if nobody is alive (shouldn't normally
    happen -- whoever is CREATING this unit must themselves be alive) so this never returns None
    for a unit with at least one founder."""
    candidates = [nid for nid in (husband_node_id, wife_node_id) if nid]
    alive = []
    for nid in candidates:
        if _node_is_deceased(conn, nid):
            continue
        alive.append((_node_dob(conn, nid) or "9999-99-99", nid))
    if alive:
        alive.sort()
        return alive[0][1]
    if not candidates:
        return None
    dated = []
    for nid in candidates:
        row = conn.execute("SELECT created_at FROM family_nodes WHERE id = ?", (nid,)).fetchone()
        dated.append((row["created_at"] if row else "", nid))
    dated.sort()
    return dated[0][1]


def _generate_unit_name(conn, husband_node_id, wife_node_id):
    eldest_id = _pick_unit_eldest(conn, husband_node_id, wife_node_id)
    name = _group_name_from_couple(conn, husband_node_id, wife_node_id)
    return name, eldest_id


VALID_MARRIAGE_STATUSES = ("active", "separated", "dissolved")


def create_group(conn, created_by_user_id: int, name: str, eldest_node_id, husband_node_id, wife_node_id,
                  member_node_ids, husband_parent_group_id=None, wife_parent_group_id=None,
                  marriage_status: str = "active") -> int:
    """The low-level mechanics: inserts the unit row, then grants family_group_nodes (tree
    visibility) and -- for whichever of husband/wife/member_node_ids is CURRENTLY a real, claimed
    user -- family_group_members (chat access), is_admin=1 for the two founders. An unclaimed
    founder slot grants admin automatically once link_node_to_user() later claims it.

    marriage_status (2026-10-20): active | separated | dissolved -- the tree's own record of this
    unit's marriage, independent of users.relationship_status (a different, 3-value legacy enum --
    see activate_timeline()'s own relationship-sync, which is deliberately a separate mapping for a
    separate column). A widowed founder's unit stays 'active' -- the SURVIVING founder is still
    alive, it's their deceased spouse's own is_deceased flag that records the loss, not this column.

    The creator is NOT automatically granted admin here (2026-11-18 fix) unless they themselves
    fill a founder slot -- that falls out of the loop below the same as any other claimed member.
    A PREVIOUS version of this function also granted created_by_user_id an unconditional is_admin=1
    row, on the reasoning that a unit founded with both slots still unclaimed placeholders
    (e.g. a child activating with parents who haven't registered) would otherwise have no admin at
    all to fix a typo or link a slot once that person signs up. That reasoning produced a real bug:
    a child who builds their PARENTS' unit became, and permanently remained, that unit's admin too
    -- additive to, never revoked by, the parent's own founder-admin once they actually registered
    (see _grant_founder_admin_if_applicable(), which only ever adds a co-admin, never removes one).
    The corrected rule (per the Founder's own ruling) is unconditional: a user is an admin of the
    one unit they actually found, never a unit they merely created on someone else's behalf. A
    unit with two unclaimed founder placeholders and no other admin yet is an accepted, deliberate
    gap, not an oversight -- its founders' admin rights exist conceptually, waiting to be claimed
    the moment either of them registers (_grant_founder_admin_if_applicable()); nobody, including
    the creator, can rename or edit its placeholders in the meantime. created_by_user_id itself
    (see family_groups' own schema comment) was already documented as historical/audit only, never
    the permission-check column -- this fix makes the actual behavior match that documentation."""
    if marriage_status not in VALID_MARRIAGE_STATUSES:
        raise ValueError("Unknown marriage status")
    cur = conn.execute(
        """INSERT INTO family_groups (name, created_by_user_id, kind, husband_node_id, wife_node_id,
                                       husband_parent_group_id, wife_parent_group_id, marriage_status,
                                       eldest_node_id, created_at)
           VALUES (?, ?, 'unit', ?, ?, ?, ?, ?, ?, ?)""",
        (name, created_by_user_id, husband_node_id, wife_node_id,
         husband_parent_group_id, wife_parent_group_id, marriage_status, eldest_node_id, _now()),
    )
    group_id = cur.lastrowid

    founder_ids = {husband_node_id, wife_node_id}
    all_node_ids = {nid for nid in (founder_ids | set(member_node_ids or [])) if nid}
    for nid in all_node_ids:
        conn.execute(
            "INSERT OR IGNORE INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
            (group_id, nid, created_by_user_id, _now()),
        )
        member_user_id = _claimed_user_for_node(conn, nid)
        if member_user_id:
            conn.execute(
                """INSERT INTO family_group_members (group_id, user_id, status, is_admin, invited_by, created_at)
                   VALUES (?, ?, 'approved', ?, NULL, ?)
                   ON CONFLICT(group_id, user_id) DO UPDATE SET status = 'approved', is_admin = MAX(is_admin, excluded.is_admin)""",
                (group_id, member_user_id, 1 if nid in founder_ids else 0, _now()),
            )
    return group_id


def _find_or_create_couple_group(conn, created_by_user_id: int, husband_node_id, wife_node_id,
                                  member_node_ids=None, husband_parent_group_id=None, wife_parent_group_id=None,
                                  marriage_status: str = "active"):
    """Finds an existing unit already founded by this exact pair, or by EITHER side alone (that
    side may already have been entered into a unit from someone else's earlier activation/
    marriage -- e.g. a sibling who activated first), or creates a new one. If both sides
    independently match two DIFFERENT existing units, the husband's side wins -- a documented,
    simplifying tie-break for a genuine data conflict that would need a human to resolve properly
    anyway, not a silent guess dressed up as correct. Returns (group_id, created: bool).

    marriage_status is only used when a NEW unit is created here -- an EXISTING unit's own recorded
    status is never overwritten just because someone else's activation/marriage call happens to
    reuse it (e.g. activate_timeline()'s own parents'-unit lookup always passes the 'active'
    default, regardless of the activating child's own relationship status).

    Deliberately does NOT add member_node_ids to an EXISTING unit found here -- if the caller
    reached it via a 'join' action on a slot, request_join_group() already queued a request to its
    owner inside _resolve_slot(); the requester's own node is only ever added once that request is
    approved (see add_member()), never bypassed here."""
    member_node_ids = member_node_ids or []
    existing = conn.execute(
        """SELECT id FROM family_groups
           WHERE (husband_node_id = ? AND wife_node_id = ?) OR husband_node_id = ? OR wife_node_id = ?
           ORDER BY (husband_node_id = ? AND wife_node_id = ?) DESC, id ASC LIMIT 1""",
        (husband_node_id, wife_node_id, husband_node_id, wife_node_id, husband_node_id, wife_node_id),
    ).fetchone()
    if existing:
        return existing["id"], False
    name, eldest_id = _generate_unit_name(conn, husband_node_id, wife_node_id)
    group_id = create_group(conn, created_by_user_id, name, eldest_id, husband_node_id, wife_node_id,
                             member_node_ids, husband_parent_group_id, wife_parent_group_id, marriage_status)
    return group_id, True


def _find_parents_group_for_node(conn, node_id):
    """The unit where node_id is a plain CHILD-member (not a founder) -- that person's own birth
    unit, if the tree already knows it. None if they haven't been entered as anyone's child yet."""
    if not node_id:
        return None
    row = conn.execute(
        """SELECT fgn.group_id FROM family_group_nodes fgn JOIN family_groups fg ON fg.id = fgn.group_id
           WHERE fgn.node_id = ?
             AND (fg.husband_node_id IS NULL OR fg.husband_node_id != ?)
             AND (fg.wife_node_id IS NULL OR fg.wife_node_id != ?)
           ORDER BY fgn.added_at LIMIT 1""",
        (node_id, node_id, node_id),
    ).fetchone()
    return row["group_id"] if row else None


def add_member(conn, group_id: int, user_id: int, invited_by=None, target_node_id=None) -> dict | None:
    """Approves user_id into the group's chat membership as a PLAIN member (never admin -- only a
    unit's two named founders are ever admins, granted directly at creation or the moment an empty
    founder slot is claimed; see create_group()/link_node_to_user()).

    target_node_id (2026-10-20): set when this request was a self-service "let me claim this
    specific empty founder slot as me" (see request_join_group()'s target_node_id and
    social_core.decide_request()'s family_group_join branch). Request_join_group() only ever
    accepts this request from a user who has ALREADY activated -- so user_id already has their
    OWN self-node, and family_nodes.claimed_user_id is globally unique (one node per real person,
    not just per group). Claiming the placeholder node directly would collide with that. Instead,
    this re-points the GROUP's founder slot at the joiner's own existing self-node (swapping out
    the placeholder, which stays in the DB, just no longer referenced by anything -- see
    _claim_founder_slot(), shared with link_node_to_user()'s identical 2026-10-25 case and
    marry_timeline()'s automatic marriage-join) and grants founder-admin -- the approval itself IS
    the authorization a third-party admin-initiated link_node_to_user() would otherwise need.

    2026-11-XX: this branch now also cascades the joiner's own pre-existing family (see
    _cascade_relatives_after_link()), returning its auditable dict -- both current callers
    (social_core.decide_request()) already discard add_member()'s return value, so this is a
    purely additive change; None is still returned on the plain-member path below, unchanged."""
    if target_node_id:
        node = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (target_node_id,)).fetchone()
        self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
        if node and not node["claimed_user_id"] and self_node:
            _claim_founder_slot(conn, target_node_id, user_id)
            return _cascade_relatives_after_link(conn, user_id)

    conn.execute(
        """INSERT INTO family_group_members (group_id, user_id, status, is_admin, invited_by, created_at) VALUES (?, ?, 'approved', 0, ?, ?)
           ON CONFLICT(group_id, user_id) DO UPDATE SET status = 'approved'""",
        (group_id, user_id, invited_by, _now()),
    )
    self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    if self_node:
        conn.execute(
            "INSERT OR IGNORE INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
            (group_id, self_node["id"], user_id, _now()),
        )
    return None


def request_join_group(conn, user_id: int, group_id: int, target_node_id=None) -> dict:
    """Queues a join request for one of the group's ACTUAL ADMINS to approve -- via the same
    people_requests table social_core.py already uses for group invites/rejoins (kind=
    'family_group_join', group_id repurposed to hold family_groups.id, same overloading convention
    'rejoin' already uses for private_chats.id). target_node_id (optional): this request is
    specifically "let me claim this empty founder slot," not just "let me join as a plain member"
    -- see add_member(). social_core.decide_request() has the matching accept-side branch.

    2026-11-18 fix: this used to address the request to family_groups.created_by_user_id -- the
    exact same anti-pattern create_group()'s own creator-admin grant was just removed for (this
    module's own schema comment already documents created_by_user_id as historical/audit only,
    never the permission-check column). Now resolved via _resolve_group_admin_user_id(), the same
    authority _is_admin_of_group() itself checks for (a current admin, or dormant-ancestor
    succession) -- if more than one admin currently exists, one is picked deterministically since
    people_requests addresses exactly one to_user_id, not every eligible approver (a known
    simplification, same as before). If NOBODY currently holds admin authority over this unit (e.g.
    both founder slots are still unclaimed placeholders -- the accepted gap create_group()'s own
    fix left behind), this raises a clear error rather than silently addressing nobody; see the
    "genuine errors" paragraph below for how a caller inside activate_timeline()/marry_timeline()
    already handles that without aborting the rest of the call.

    Returns {"request_id": int | None, "status": "created" | "already_pending" | "already_member"}.

    2026-11-01 (the activation-blocker fix -- see docs/family_tree/PHASE_1_BACKEND_REPAIR_REPORT.md):
    this used to raise ValueError("A join request is already waiting") for an exact duplicate
    pending request, and ValueError("You are already a member...") if already approved. Both were
    reasonable as a direct, standalone call (and the caller below still gets a clear error for them
    today, just via the returned status instead of an exception) -- but the SAME function is also
    called from deep inside _resolve_slot()'s "join" action, itself called from
    activate_timeline()/marry_timeline()/add_parents_to_group(), none of which commit anything
    until their own single, final conn.commit(). Raising here aborted THAT ENTIRE call -- unrelated
    self-node creation, parent linking, everything -- any time the matched unit already had a
    pending (or fulfilled) request from this user, including one created moments earlier by the
    exact same activation attempt being retried after an unrelated failure. Reusing/reporting the
    existing state instead of raising makes every caller of this function naturally idempotent: a
    retried activate_timeline()/marry_timeline() call now finds the same request/membership again
    and proceeds, rather than failing identically forever. Genuine errors (not activated yet, no
    such group, you own it, you previously left and need an admin to invite you back, or nobody
    currently holds admin authority over this unit) still raise -- those aren't states a retry can
    recover from on its own.

    2026-10-26 (the rejoin rule): a user whose status here is 'left' CANNOT self-request back in
    -- rejoin after a leave or a removal is admin-initiated only (see invite_to_group()); this
    keeps that a deliberate decision by the group's admin, not something the ex-member can just
    undo themselves. A user who was never a member at all is unaffected."""
    if not conn.execute("SELECT 1 FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone():
        raise ValueError("Activate your Family Timeline before joining a Family Group")
    group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        raise LookupError("Family Group not found")
    if group["created_by_user_id"] == user_id:
        raise ValueError("You already own this group")
    existing = conn.execute(
        "SELECT status FROM family_group_members WHERE group_id = ? AND user_id = ?", (group_id, user_id)
    ).fetchone()
    if existing and existing["status"] == "approved":
        return {"request_id": None, "status": "already_member"}
    if existing and existing["status"] == "left":
        raise ValueError("You previously left this group — ask an admin to invite you back")
    admin_user_id = _resolve_group_admin_user_id(conn, group_id)
    if admin_user_id is None:
        raise ValueError("This group has no admin yet to approve join requests")
    existing_request = conn.execute(
        "SELECT id FROM people_requests WHERE from_user_id=? AND to_user_id=? AND kind='family_group_join' "
        "AND group_id=? AND target_node_id IS ? AND status='pending'",
        (user_id, admin_user_id, group_id, target_node_id),
    ).fetchone()
    if existing_request:
        return {"request_id": existing_request["id"], "status": "already_pending"}
    cur = conn.execute(
        "INSERT INTO people_requests (from_user_id, to_user_id, kind, group_id, target_node_id, created_at, cycle_id) VALUES (?, ?, 'family_group_join', ?, ?, ?, ?)",
        (user_id, admin_user_id, group_id, target_node_id, _now(), cycle_middleware.get_active_cycle_id(conn)),
    )
    return {"request_id": cur.lastrowid, "status": "created"}


def invite_to_group(conn, admin_user_id: int, group_id: int, target_user_id: int) -> int:
    """An admin invites a specific real user to join this unit as a plain member -- the
    admin-initiated counterpart to request_join_group()'s self-initiated "let me join." Takes an
    already-resolved target_user_id, not a raw Public ID: the caller (the frontend's "Add Member
    by Public ID" box) always resolves the ID via /api/people/search first, so the admin confirms
    a real name/avatar before inviting -- matching social_core.send_group_invite()'s own
    signature exactly, not link_node_to_user()'s (which takes a raw Public ID because it has no
    separate confirm-first search step). Queues a people_requests row (kind='family_group_invite')
    the target must accept; nothing is APPROVED until they do, the same join-then-approve model
    as every other group invite in this project.

    2026-10-26 (the rejoin rule): if the target previously left (or was removed from) this group,
    their family_group_members row moves from 'left' to 'pending' right here, at invite time --
    not silently left at 'left' until they accept. 'pending' is a visibility marker only (a
    re-invite is in flight); add_member()'s own accept-time upsert already overwrites ANY prior
    status with 'approved', so this needs no change there. A target with NO row yet (never a
    member before) is untouched -- still no family_group_members row until they accept, same as
    today. Returns the new request's id."""
    if not _is_admin_of_group(conn, admin_user_id, group_id):
        raise PermissionError("Only an admin of this group can invite members")
    group = conn.execute("SELECT 1 FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        raise LookupError("Family Group not found")
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (target_user_id,)).fetchone():
        raise LookupError("Member not found")
    if target_user_id == admin_user_id:
        raise ValueError("You can't invite yourself")
    if conn.execute(
        "SELECT 1 FROM family_group_members WHERE group_id = ? AND user_id = ? AND status = 'approved'",
        (group_id, target_user_id),
    ).fetchone():
        raise ValueError("They are already a member of this group")
    if conn.execute(
        "SELECT 1 FROM people_requests WHERE from_user_id = ? AND to_user_id = ? AND group_id = ? AND kind = 'family_group_invite' AND status = 'pending'",
        (admin_user_id, target_user_id, group_id),
    ).fetchone():
        raise ValueError("An invitation is already waiting for them")
    conn.execute(
        "UPDATE family_group_members SET status = 'pending' WHERE group_id = ? AND user_id = ? AND status = 'left'",
        (group_id, target_user_id),
    )
    cur = conn.execute(
        "INSERT INTO people_requests (from_user_id, to_user_id, kind, group_id, created_at, cycle_id) VALUES (?, ?, 'family_group_invite', ?, ?, ?)",
        (admin_user_id, target_user_id, group_id, _now(), cycle_middleware.get_active_cycle_id(conn)),
    )
    return cur.lastrowid


def _unclaimed_member_row(conn, node_id: int) -> dict:
    """The Members modal's row shape for a cascade member nobody has claimed yet -- same keys as
    social_core.member_display_row() so the frontend renders both uniformly, just with no
    account behind the name: no user_id, no profile/location (there's no account to carry them),
    always role='member' (an empty node holds no admin rights for anyone to have), you=False
    (a placeholder can never be the viewer). is_deceased (2026-11-16) comes straight off
    family_nodes -- the same source _person_summary()/_founder_is_deceased() already read for the
    Family Tree card's own (correctly working) marker; a claimed row never needed this fix since
    member_display_row() never renders a placeholder at all (see group_members_for())."""
    node = conn.execute("SELECT gender, is_deceased FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    return {
        "user_id": None, "node_id": node_id, "name": _node_display_name(conn, node_id),
        "gender": node["gender"] if node else None, "age_group": None, "present_location": None,
        "profile_picture_url": None, "is_admin": False, "role": "member", "you": False, "claimed": False,
        "is_deceased": bool(node["is_deceased"]) if node else False,
    }


def group_members_for(conn, viewer_user_id: int, group_id: int):
    """The unit's FULL recursive cascade roster for its own Members modal (2026-11-16) -- every
    family_nodes.id recursive_member_node_ids() reaches from this unit (founders, sons' households
    recursively via the Daughter Rule, and unmarried daughters), claimed or not -- so this list's
    length always matches recursive_member_count() on the SAME group_id, the number the Family
    Tree screen's own unit card already shows. Previously this returned only family_group_members'
    flat chat roster (approved, claimed accounts who had actually joined that specific unit's
    chat), which could be a small fraction of the cascade and silently disagreed with that card --
    e.g. a card reading "8 members" whose own Members sheet showed only 3.

    Each row is social_core.member_display_row()'s shape for a claimed node, or
    _unclaimed_member_row()'s for one nobody has claimed yet; name/present_location are masked for
    a hide_identity member exactly like everywhere else a stranger might see them
    (member_display_row() -> display_identity()).

    `role` ('admin'|'member', 2026-11-16): 'admin' only when _is_admin_of_group() says so for THIS
    group specifically -- replaces the old three-way 'founder'/'admin'/'member' label, which showed
    "Founder" for any husband/wife regardless of whether they actually held admin rights over this
    particular unit (confusing in practice: a unit's founder showing the same "Founder" badge in a
    DIFFERENT unit they're merely a plain child or in-law member of). None if the group doesn't
    exist or the viewer isn't an approved member, same 404-not-403 convention as
    neighborhood_for_group()/tree_for_group()."""
    import social_core
    if not conn.execute("SELECT 1 FROM family_groups WHERE id = ?", (group_id,)).fetchone():
        return None
    if not _is_approved_member(conn, group_id, viewer_user_id):
        return None
    out = []
    for node_id in recursive_member_node_ids(conn, group_id):
        node = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
        if not node:
            continue
        if node["claimed_user_id"]:
            is_admin = _is_admin_of_group(conn, node["claimed_user_id"], group_id)
            row = social_core.member_display_row(conn, node["claimed_user_id"], viewer_user_id, is_admin)
        else:
            row = _unclaimed_member_row(conn, node_id)
        if row:
            out.append(row)
    out.sort(key=lambda m: (m["role"] != "admin", (m["name"] or "").lower()))
    return out


def _classify_membership(conn, self_node_id: int, group_id: int) -> str:
    """'founder' | 'birth' | 'other' -- how self_node_id relates to group_id, the single
    classification leave_group()/remove_member() both key their rules off (2026-10-26, the three
    real-world exit rules). 'other' covers an in-laws unit, a grandparent unit, or any other plain
    membership not earned by birth -- those carry no special exit restriction at all."""
    group = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if group and self_node_id in (group["husband_node_id"], group["wife_node_id"]):
        return "founder"
    if _find_parents_group_for_node(conn, self_node_id) == group_id:
        return "birth"
    return "other"


def leave_group(conn, user_id: int, group_id: int) -> None:
    """Leaves a unit's chat membership (status='left', never a hard delete -- same convention as
    social_core.leave_chat()). Three real-world exit rules (2026-10-26), keyed off
    _classify_membership():
      - FOUNDER: never allowed -- it's the unit their marriage literally founded, not something
        they joined and could unjoin from. The only people who can never leave at all.
      - BIRTH unit: blocked if the user's own node has a parent OR a child who is still an
        approved member of THIS SAME unit -- leaving would otherwise orphan an active family
        relationship inside the very group meant to represent it. While unmarried this is
        effectively always true (their parents are definitionally active in their own birth
        unit), which is exactly how "cannot leave while unmarried" falls out of this check without
        a separate marriage test. Once married, _sync_family_membership() has already auto-left
        this membership UNLESS it's a creator-admin row (deliberately preserved, see that
        function) -- a married creator-admin may still choose to leave by hand; nothing locks them
        in beyond the founder rule above.
      - Anything else (in-laws unit, grandparent unit, ...): always allowed, no check at all --
        this is the fix for the real bug this same check used to cause: a wife auto-joined to her
        in-laws' unit, whose own child was LATER also auto-joined there as a grandchild, could not
        voluntarily leave her in-laws' unit, because the old unscoped check saw her child as an
        "active relative in this same group" and blocked her -- even though this was never her
        birth unit at all."""
    member_row = conn.execute(
        "SELECT 1 FROM family_group_members WHERE group_id = ? AND user_id = ? AND status = 'approved'",
        (group_id, user_id),
    ).fetchone()
    if not member_row:
        raise LookupError("You are not a member of this group")

    self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    if self_node:
        classification = _classify_membership(conn, self_node["id"], group_id)
        if classification == "founder":
            raise ValueError("You cannot leave your own family group.")
        if classification == "birth":
            blocking = conn.execute(
                """SELECT 1 FROM family_parent_links fpl
                   JOIN family_nodes fn ON fn.id = (CASE WHEN fpl.parent_node_id = ? THEN fpl.child_node_id ELSE fpl.parent_node_id END)
                   JOIN family_group_members fgm ON fgm.user_id = fn.claimed_user_id AND fgm.group_id = ?
                   WHERE (fpl.parent_node_id = ? OR fpl.child_node_id = ?) AND fgm.status = 'approved'""",
                (self_node["id"], group_id, self_node["id"], self_node["id"]),
            ).fetchone()
            if blocking:
                raise ValueError("You cannot leave this group because your parents/children are active members.")

    conn.execute("UPDATE family_group_members SET status = 'left' WHERE group_id = ? AND user_id = ?", (group_id, user_id))
    conn.commit()


def remove_member(conn, admin_user_id: int, group_id: int, target_user_id: int) -> None:
    """Admin-initiated removal (2026-10-26, the in-laws-unit "the father-in-law can remove her"
    rule, generalized): sets the target's membership to 'left', same column, same convention as a
    voluntary leave_group(). Deliberately NOT scoped to in-laws units only -- _is_admin_of_group()
    is checked generically, so a birth unit's admin can remove a plain (non-founder) member too
    (e.g. a father removing an adult son's active chat membership); the son's node stays in the
    tree, only his active membership is revoked. A FOUNDER can never be removed -- removing one
    isn't a membership action, it's dissolving the marriage, out of scope here, same boundary
    leave_group() draws for the founder themselves."""
    if not _is_admin_of_group(conn, admin_user_id, group_id):
        raise PermissionError("Only an admin of this group can remove members")
    if target_user_id == admin_user_id:
        raise ValueError("Use Leave Group to remove yourself")
    target_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (target_user_id,)).fetchone()
    if target_node and _classify_membership(conn, target_node["id"], group_id) == "founder":
        raise ValueError("A founder cannot be removed from their own family group.")
    if not conn.execute(
        "SELECT 1 FROM family_group_members WHERE group_id = ? AND user_id = ? AND status = 'approved'", (group_id, target_user_id)
    ).fetchone():
        raise LookupError("That member isn't in this group")
    conn.execute("UPDATE family_group_members SET status = 'left' WHERE group_id = ? AND user_id = ?", (group_id, target_user_id))
    conn.commit()


# ---- Family unit chat (2026-10-26): the unit's own message board, readable and writable by its
# APPROVED members only -- the same roster the Members list shows (family_group_members). Anyone
# who left or was removed loses both at once. Non-members get the scoped 404 used throughout this
# module, never a 403 that would confirm the unit exists. ----

FAMILY_MESSAGE_MAX_CHARS = 4000


def _is_approved_member(conn, group_id: int, user_id: int) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM family_group_members WHERE group_id = ? AND user_id = ? AND status = 'approved'",
        (group_id, user_id),
    ).fetchone())


def family_messages(conn, viewer_user_id: int, group_id: int):
    """The unit's last 200 messages, oldest first, plus its member list -- the same shape as a
    personal group's /messages (social_core.group_messages) so one chat screen can show both.
    None if the unit doesn't exist or the viewer isn't an approved member."""
    import social_core
    group = conn.execute("SELECT id, name FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group or not _is_approved_member(conn, group_id, viewer_user_id):
        return None
    rows = list(reversed(conn.execute(
        """SELECT m.id, m.user_id, m.text, m.created_at FROM family_group_messages m
           WHERE m.group_id = ? ORDER BY m.id DESC LIMIT 200""", (group_id,)).fetchall()))
    who = {}
    for r in rows:
        if r["user_id"] not in who:
            ident = social_core.display_identity(conn, r["user_id"], viewer_user_id) or {}
            who[r["user_id"]] = ident
    return {
        # 2026-12-02: the viewer-relative name, same as the tree and the chat list -- never the
        # stored surname-code name.
        "id": group["id"], "name": group_relationship_label(conn, viewer_user_id, group_id) or group["name"],
        "is_admin": _is_admin_of_group(conn, viewer_user_id, group_id),
        "members": group_members_for(conn, viewer_user_id, group_id),
        "messages": [{
            "id": r["id"], "user_id": r["user_id"], "mine": r["user_id"] == viewer_user_id,
            "who": who[r["user_id"]].get("name") or "Member", "gender": who[r["user_id"]].get("gender"),
            "profile_picture_url": _profile_picture_url(r["user_id"]) if who[r["user_id"]].get("has_picture") and not who[r["user_id"]].get("hidden") else None,
            "text": r["text"], "at": r["created_at"],
        } for r in rows],
    }


def post_family_message(conn, user_id: int, group_id: int, text: str) -> int:
    """Approved members only (LookupError -> 404 otherwise, same as reading). Returns the new id."""
    if not conn.execute("SELECT 1 FROM family_groups WHERE id = ?", (group_id,)).fetchone() or not _is_approved_member(conn, group_id, user_id):
        raise LookupError("Family Group not found")
    text = (text or "").strip()
    if not text or len(text) > FAMILY_MESSAGE_MAX_CHARS:
        raise ValueError(f"Write a message (up to {FAMILY_MESSAGE_MAX_CHARS} characters)")
    cur = conn.execute("INSERT INTO family_group_messages (group_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
                       (group_id, user_id, text, _now()))
    conn.commit()
    return cur.lastrowid


def notify_to_activate(conn, from_user_id: int, to_user_id: int, placeholder_node_id: int,
                        group_id: int, relationship_label: str | None = None) -> None:
    """2026-11-16 rewrite: a STRUCTURED family request, not a plain chat message -- the product gap
    this closes is that the old version (social_core.send_message_request(), a one-time-message
    request accepted by just opening a chat) gave the recipient no way to formally approve or
    refuse the family LINK itself, only the chat. Queues a people_requests row, kind=
    'family_relation_invite': to_user_id is a real Qumanity account the sender's Family Tree
    wizard matched by name to placeholder_node_id (a FRESH, still-unclaimed node _resolve_slot()'s
    'notify' action creates for this slot regardless of the match -- see that function's own
    docstring for why the real node is never touched here). group_id is the unit placeholder_
    node_id just became part of (its founder slot, or a plain family_group_nodes membership).

    Accepting (social_core.decide_request(), kind='family_relation_invite' -> this module's own
    accept_relation_invite()) is the ONLY thing that ever repoints placeholder_node_id onto
    to_user_id's own real node. Declining just marks the request declined -- placeholder_node_id
    stays exactly as it was, an ordinary unclaimed node in the sender's tree, same as if the name
    had never matched anyone at all. It claims or links nothing by itself, either way.

    first_message is overloaded to carry relationship_label (e.g. 'Father', 'Spouse', 'Child') for
    the recipient's inbox card -- the same column-reuse convention this table's kind='group'/
    'rejoin' rows already use for group_id (see social_core.inbox()'s own JOIN comment).

    Never raises; a pending invite already queued from this sender to this recipient for this same
    group_id is silently skipped rather than duplicated -- the same idempotent-on-retry style
    request_join_group() uses elsewhere in this module."""
    if conn.execute(
        "SELECT 1 FROM people_requests WHERE from_user_id = ? AND to_user_id = ? AND group_id = ? "
        "AND kind = 'family_relation_invite' AND status = 'pending'",
        (from_user_id, to_user_id, group_id),
    ).fetchone():
        return
    conn.execute(
        "INSERT INTO people_requests (from_user_id, to_user_id, kind, group_id, target_node_id, "
        "first_message, created_at, cycle_id) VALUES (?, ?, 'family_relation_invite', ?, ?, ?, ?, ?)",
        (from_user_id, to_user_id, group_id, placeholder_node_id, relationship_label, _now(),
         cycle_middleware.get_active_cycle_id(conn)),
    )


def _flush_pending_notifies(conn, results: dict, from_user_id: int, group_id: int) -> None:
    """Sends the structured family_relation_invite for every slot _resolve_slot()'s 'notify' action
    queued (into results['_pending_notifies']) during this call, now that group_id -- the unit
    those placeholders just became part of -- is finally known. Can't happen inline inside
    _resolve_slot() itself: that function runs before the caller has created/found the group these
    placeholders belong to (see notify_to_activate()'s own group_id requirement). Pops the queue,
    so it never leaks into the JSON results every caller here eventually returns. A no-op when
    nothing was queued."""
    for entry in results.pop("_pending_notifies", []):
        notify_to_activate(conn, from_user_id, entry["user_id"], entry["node_id"], group_id, entry["label"])
        results["notified"].append({"label": entry["label"], "name": entry["name"], "user_id": entry["user_id"]})


def _notify_linked(conn, admin_user_id: int, target_user_id: int) -> None:
    """Tells target_user_id an admin just linked them into a Family Group -- informational only,
    same as _notify_marriage() below. link_node_to_user()'s own admin-initiated link is never
    consent-gated (see that function's docstring) -- the link already happened by the time this is
    sent, so unlike notify_to_activate()'s structured invite there is nothing left here to accept
    or decline, just a courtesy ping via the same plain message-request every other first contact
    in this project uses."""
    import social_core
    name = conn.execute("SELECT name FROM users WHERE id = ?", (admin_user_id,)).fetchone()["name"]
    text = f"{name} added you to a Family Group on Qumanity."
    try:
        social_core.send_message_request(conn, admin_user_id, target_user_id, text)
    except ValueError:
        pass  # already connected, or a request is already pending -- the link already happened regardless


def accept_relation_invite(conn, placeholder_node_id: int, target_user_id: int) -> dict:
    """social_core.decide_request()'s accept-side handler for kind='family_relation_invite' (see
    notify_to_activate()). Shares its repoint-then-cascade mechanics with link_node_to_user() via
    _relink_placeholder_to_user() -- the only difference is WHO authorized this: here, the person
    being linked, by accepting; there, an admin, unilaterally. If placeholder_node_id was already
    claimed by the time this runs (e.g. an admin's own link_node_to_user() got there first, or a
    different pending request for the same slot was accepted first), this is silently a no-op --
    the request itself still gets marked accepted either way (social_core.decide_request() does
    that regardless of this return value), matching request_join_group()'s own already-pending/
    already-member idempotent-on-retry style rather than raising for a state a retry can't fix."""
    node = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (placeholder_node_id,)).fetchone()
    if not node or node["claimed_user_id"]:
        return {}
    return _relink_placeholder_to_user(conn, placeholder_node_id, target_user_id, target_user_id)


def _notify_marriage(conn, new_spouse_user_id: int, other_founder_user_id: int) -> None:
    """Tells the OTHER founder their spouse just auto-joined their unit -- informational only,
    never gates the join itself (2026-10-26 ruling: marriage is automatic, see this module's
    docstring and marry_timeline()'s instant-join branches). Same plain-message-request mechanism
    notify_to_activate() already established for every other identity-match courtesy ping here."""
    import social_core
    name = conn.execute("SELECT name FROM users WHERE id = ?", (new_spouse_user_id,)).fetchone()["name"]
    text = f"{name} has joined your family unit as your spouse."
    try:
        social_core.send_message_request(conn, new_spouse_user_id, other_founder_user_id, text)
    except ValueError:
        pass  # already connected, or a request is already pending -- the notification isn't the point, the join already happened


# ---- Search: the three-way suggestion logic (Section A of the approved architecture) ----

def search_suggestions(conn, viewer_user_id: int, name: str) -> list[dict]:
    name = (name or "").strip()
    if len(name) < 2:
        return []
    pattern = f"%{name}%"
    results = []
    seen_groups = {r["group_id"] for r in conn.execute(
        "SELECT group_id FROM family_group_members WHERE user_id = ? AND status = 'approved'", (viewer_user_id,)
    )}

    for r in conn.execute(
        """SELECT DISTINCT fgn.group_id, fg.name AS group_name, fg.kind AS group_kind, fn.id AS node_id,
                  COALESCE(u.name, fn.display_name) AS matched_name
           FROM family_nodes fn
           JOIN family_group_nodes fgn ON fgn.node_id = fn.id
           JOIN family_groups fg ON fg.id = fgn.group_id
           LEFT JOIN users u ON u.id = fn.claimed_user_id
           WHERE COALESCE(u.name, fn.display_name) LIKE ? COLLATE NOCASE""",
        (pattern,),
    ):
        if r["group_id"] in seen_groups:
            continue
        seen_groups.add(r["group_id"])
        member_count = conn.execute(
            "SELECT COUNT(*) FROM family_group_members WHERE group_id = ? AND status = 'approved'", (r["group_id"],)
        ).fetchone()[0]
        founders = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (r["group_id"],)).fetchone()
        role = "husband" if founders["husband_node_id"] == r["node_id"] else "wife" if founders["wife_node_id"] == r["node_id"] else "child"
        partner_node_id = founders["wife_node_id"] if role == "husband" else founders["husband_node_id"] if role == "wife" else None
        results.append({
            "type": "group", "group_id": r["group_id"], "group_name": r["group_name"], "group_kind": r["group_kind"],
            "matched_node_id": r["node_id"], "matched_name": r["matched_name"], "member_count": member_count,
            # 2026-10-26: units can share a name (e.g. a person's parents' unit and their own), so
            # say who founded each one, and how the matched person sits in it. A spouse may only
            # join a unit the matched person FOUNDED, into the partner slot nobody has claimed yet.
            "husband_name": _node_display_name(conn, founders["husband_node_id"]) if founders["husband_node_id"] else None,
            "wife_name": _node_display_name(conn, founders["wife_node_id"]) if founders["wife_node_id"] else None,
            "matched_role": role,
            "partner_slot_open": role != "child" and (partner_node_id is None or not _claimed_user_for_node(conn, partner_node_id)),
        })

    for r in conn.execute(
        """SELECT id, name, gender, profile_picture IS NOT NULL AS has_picture FROM users
           WHERE name LIKE ? COLLATE NOCASE AND timeline_activated_at IS NULL AND id != ?""",
        (pattern, viewer_user_id),
    ):
        results.append({
            "type": "unactivated_user", "user_id": r["id"], "name": r["name"], "gender": r["gender"],
            "profile_picture_url": _profile_picture_url(r["id"]) if r["has_picture"] else None,
        })

    # 2026-10-20: real, ALREADY-ACTIVATED members nearby, by name -- a third, different discovery
    # path from the two above (which only ever surface existing family_nodes placeholders, or
    # users who haven't activated at all). This is for "I don't know which of my relatives already
    # has a Qumanity account -- help me find them by name and roughly where they live," distinct
    # from the Activation wizard's own father/mother/spouse/child slot-matching. hide_identity
    # users are excluded outright (not masked) unless already an established family_member --
    # consistent with is_family_member()'s own "the one relationship that still sees a hidden
    # identity's real name" rule, which doesn't apply here since searcher and candidate aren't yet
    # connected (that's the whole point of this search).
    import social_core
    viewer_row = conn.execute("SELECT present_location_json FROM users WHERE id = ?", (viewer_user_id,)).fetchone()
    viewer_location = json.loads(viewer_row["present_location_json"] or "{}") if viewer_row and viewer_row["present_location_json"] else {}
    viewer_district_id = (viewer_location.get("district") or {}).get("id")
    viewer_tehsil_id = (viewer_location.get("tehsil") or {}).get("id")

    if viewer_district_id:
        my_group_ids = {r["group_id"] for r in conn.execute(
            "SELECT group_id FROM family_group_members WHERE user_id = ? AND status = 'approved'", (viewer_user_id,)
        )}
        for r in conn.execute(
            """SELECT id, name, gender, hide_identity, present_location_json, profile_picture IS NOT NULL AS has_picture
               FROM users WHERE name LIKE ? COLLATE NOCASE AND id != ? AND timeline_activated_at IS NOT NULL
                 AND is_demo = 0 AND is_removed = 0""",
            (pattern, viewer_user_id),
        ):
            if r["hide_identity"] and not social_core.is_family_member(conn, r["id"], viewer_user_id):
                continue
            candidate_location = json.loads(r["present_location_json"] or "{}") if r["present_location_json"] else {}
            candidate_district_id = (candidate_location.get("district") or {}).get("id")
            if candidate_district_id != viewer_district_id:
                continue
            candidate_tehsil_id = (candidate_location.get("tehsil") or {}).get("id")
            candidate_group_rows = conn.execute(
                """SELECT fgm.group_id, (fg.husband_node_id IS NOT NULL AND fn.claimed_user_id = ?)
                          OR (fg.wife_node_id IS NOT NULL AND fn2.claimed_user_id = ?) AS is_founder
                   FROM family_group_members fgm JOIN family_groups fg ON fg.id = fgm.group_id
                   LEFT JOIN family_nodes fn ON fn.id = fg.husband_node_id
                   LEFT JOIN family_nodes fn2 ON fn2.id = fg.wife_node_id
                   WHERE fgm.user_id = ? AND fgm.status = 'approved' ORDER BY is_founder DESC""",
                (r["id"], r["id"], r["id"]),
            ).fetchall()
            if not candidate_group_rows:
                continue  # activated but belongs to no unit yet (shouldn't normally happen) -- nothing to join
            candidate_group_ids = {g["group_id"] for g in candidate_group_rows}
            mutual_group_ids = my_group_ids & candidate_group_ids
            mutual_group_name = None
            if mutual_group_ids:
                mutual_row = conn.execute(
                    "SELECT name FROM family_groups WHERE id = ?", (next(iter(mutual_group_ids)),)
                ).fetchone()
                mutual_group_name = mutual_row["name"] if mutual_row else None
            # The join-request target: the candidate's own founded unit if they have one (most
            # relevant for "let's connect our families"), else whichever unit they're first found
            # in -- candidate_group_rows is already ordered founder-first.
            target_group_id = candidate_group_rows[0]["group_id"]
            target_group_name = conn.execute("SELECT name FROM family_groups WHERE id = ?", (target_group_id,)).fetchone()["name"]
            results.append({
                "type": "real_user", "user_id": r["id"], "name": r["name"], "gender": r["gender"],
                "profile_picture_url": _profile_picture_url(r["id"]) if r["has_picture"] else None,
                "location": _location_display_brief(candidate_location),
                "same_tehsil": candidate_tehsil_id is not None and candidate_tehsil_id == viewer_tehsil_id,
                "mutual_group_name": mutual_group_name,
                "group_id": target_group_id, "group_name": target_group_name,
            })

    if not results:
        results.append({"type": "none"})
    return results


def _profile_picture_url(user_id: int) -> str:
    """The one URL form every caller uses for a user's profile picture -- never built ad hoc,
    so a path change only happens here. Unconditional: the serving route itself (GET
    /api/users/<id>/profile-picture) is what enforces the hide_identity gate, returning 404 for a
    viewer who isn't family -- an <img> tag just shows nothing on a 404, no different from any
    other broken-image fallback already needed for "no picture uploaded" at all."""
    return f"/api/users/{user_id}/profile-picture"


def _location_display_brief(location: dict) -> str:
    """'Village, Tehsil, District' (whatever levels are present) -- display-only, for a search
    result card; never the full chain, and never used for anything access-control related."""
    parts = [location.get(level, {}).get("name") for level in ("village", "tehsil", "district")]
    return ", ".join(p for p in parts if p)


# ---- Relation slot resolution: shared by activate_timeline() (father/mother) and
# marry_timeline() (spouse/children) ----

VALID_NODE_GENDERS = ("male", "female", "both")  # same 3 values registration offers (templates/register.html) -- never a different vocabulary for the same concept


def _finalize_results(results: dict) -> dict:
    """Called right before every activate_timeline()/marry_timeline()/add_parents_to_group() return
    (2026-11-01, Phase 2 preflight -- see docs/family_tree/PHASE_2_BACKEND_PREFLIGHT.md section 2.1).
    _resolve_slot()'s 'join' branch records a genuine, non-recoverable request_join_group() error
    (not activated, no such group, already own it, previously left) as a status='error' entry
    inside results['joined_requests'] rather than aborting the whole call -- correct, since the rest
    of the tree this call built is still valid and already committed. But a caller checking only the
    HTTP status code (always 2xx here) would never see that one slot failed unless it inspects every
    entry of that list itself. This adds one top-level, impossible-to-miss boolean so Phase 2's
    frontend (and tests) can check it directly instead of scanning the array by hand."""
    results["has_join_errors"] = any(e.get("status") == "error" for e in results["joined_requests"])
    return results


def _resolve_gender(entry: dict, default_gender):
    """entry.get("gender") wins when the caller supplied one (the wizard's own explicit Son/
    Daughter/Child selection for a child slot) -- default_gender is only a role-based fallback
    (activate_timeline() passes 'male' for father, 'female' for mother; nothing else does)."""
    gender = entry.get("gender") or default_gender
    if gender is not None and gender not in VALID_NODE_GENDERS:
        raise ValueError("Unknown gender")
    return gender


def _resolve_slot(conn, user_id: int, entry: dict, fresh_node_ids: list, results: dict, label: str, default_gender=None):
    """One relation entry -- {"name", "action": "create"|"join"|"notify", "is_deceased"?, "gender"?,
    ...}. Returns the family_nodes.id this entry ends up representing (always non-None once a name
    was given -- 'notify' still creates a normal empty node; the structural outcome for THIS slot
    is always the same fresh placeholder, never the real matched user's own node, whether or not
    they already have one (2026-11-16: see notify_to_activate()'s own docstring for why -- in
    short, nothing may be claimed on a name match alone, only on that person's own later accept).
    The caller must still flush the queued invite once it knows which group this placeholder ended
    up in -- see _flush_pending_notifies()."""
    if not entry or not (entry.get("name") or "").strip():
        return None
    action = entry.get("action", "create")
    name = entry["name"].strip()
    gender = _resolve_gender(entry, default_gender)

    if action == "join":
        group_id, matched_node_id = entry.get("group_id"), entry.get("matched_node_id")
        if not group_id or not matched_node_id:
            raise ValueError(f"Missing group/node to join for {label}")
        # 2026-11-01 (the activation-blocker fix): request_join_group() itself no longer raises for
        # a duplicate/already-satisfied request (see its own docstring) -- but it can still raise
        # for a genuine, unrecoverable-by-retry error (not activated, no such group, previously
        # left). That must NOT abort the whole activate_timeline()/marry_timeline() call just
        # because ONE slot's join couldn't be queued; the matched person's node id is still valid
        # and the rest of the tree (this slot's own name/placeholder, every other slot, the
        # self-node, relationship sync) should still be built and committed. Recorded as a
        # status="error" entry instead, same results["joined_requests"] list Phase 2 already reads.
        try:
            join_result = request_join_group(conn, user_id, group_id)
        except ValueError as e:
            results["joined_requests"].append({"label": label, "name": name, "group_id": group_id,
                                                 "status": "error", "error": str(e)})
            return matched_node_id
        results["joined_requests"].append({
            "label": label, "name": name, "group_id": group_id,
            "status": join_result["status"], "request_id": join_result["request_id"],
        })
        return matched_node_id

    if action == "notify":
        target_user_id = entry.get("user_id")
        node_id = create_node(conn, user_id, name, gender=gender)
        fresh_node_ids.append(node_id)
        results["created_node_ids"].append({"label": label, "node_id": node_id, "name": name})
        if target_user_id:
            # Queued, not sent -- notify_to_activate() needs this slot's own group_id, which isn't
            # known yet here (the caller hasn't created/found the group this placeholder belongs
            # to). See _flush_pending_notifies(), which every caller of this function runs once
            # that group_id exists, before its own final conn.commit().
            results.setdefault("_pending_notifies", []).append(
                {"label": label, "name": name, "user_id": target_user_id, "node_id": node_id}
            )
        return node_id

    node_id = create_node(conn, user_id, name, gender=gender, is_deceased=bool(entry.get("is_deceased")))
    fresh_node_ids.append(node_id)
    results["created_node_ids"].append({"label": label, "node_id": node_id, "name": name, "is_deceased": bool(entry.get("is_deceased"))})
    return node_id


def _resolve_relative_slot(conn, admin_user_id: int, entry: dict, results: dict, label: str, default_gender=None):
    """Resolves one Profile Card 'Add family member' slot to the family_nodes.id the new
    relationship should attach -- the same {"name", "action": "create"|"join"|"notify", ...} shape
    _resolve_slot() reads, but WITHOUT that function's 'join' side effect (request_join_group()
    requests admin_user_id's OWN membership in the matched group, which has no meaning here: the
    person being resolved is someone else's relative, not the acting admin's own slot). Used by
    add_sibling_to_node()/add_child_to_node()/add_spouse_to_node() (2026-11-18, Phase 1 Item 1 --
    the Profile Card's own add-relative flow was the one place left that always called create_node()
    unconditionally, silo-ing a new placeholder even when the name matched someone already in the
    tree or already on Qumanity). add_parents_to_group() needs no equivalent: it already goes
    through _resolve_slot() itself via _link_known_parents_group(), and there the self-join side
    effect IS correct -- a parent slot is the founder the acting admin's OWN unit descends from.

    create: unchanged -- a fresh, unclaimed placeholder (create_node()).

    notify: unchanged -- ALWAYS a fresh placeholder, never the real matched node, exactly like
    _resolve_slot()'s own 'notify' branch and for the same reason (see notify_to_activate()'s
    docstring): nothing may be claimed on a name match alone, only on that person's own later
    accept. The caller must still flush the queued invite once this slot's group_id is known -- see
    _flush_pending_notifies(), unchanged.

    join: reuses entry['matched_node_id'] directly instead of creating anything, but ONLY when
    that node is still UNCLAIMED. A match that's already a real account must go through 'notify'
    instead (consent-gated via that person's own accept) -- silently attaching an already-claimed
    stranger's node into a brand-new relationship without asking them is exactly what
    link_node_to_user()'s own docstring says this project never does outside an admin identifying
    an EMPTY placeholder they already have. Raises ValueError for a missing, nonexistent, or
    already-claimed matched_node_id -- a real, actionable state for the caller (switch to 'notify'),
    not something to silently route around."""
    if not entry or not (entry.get("name") or "").strip():
        return None
    action = entry.get("action", "create")
    name = entry["name"].strip()
    gender = _resolve_gender(entry, default_gender)

    if action == "join":
        matched_node_id = entry.get("matched_node_id")
        if not matched_node_id:
            raise ValueError(f"Missing matched person to join for {label}")
        node = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (matched_node_id,)).fetchone()
        if not node:
            raise ValueError(f"Matched person not found for {label}")
        if node["claimed_user_id"]:
            raise ValueError("This person already has a Qumanity account -- use 'notify' to ask them, not 'join'")
        results.setdefault("matched_existing", []).append({"label": label, "name": name, "node_id": matched_node_id})
        return matched_node_id

    if action == "notify":
        target_user_id = entry.get("user_id")
        node_id = create_node(conn, admin_user_id, name, gender=gender)
        results["created_node_ids"].append({"label": label, "node_id": node_id, "name": name})
        if target_user_id:
            results.setdefault("_pending_notifies", []).append(
                {"label": label, "name": name, "user_id": target_user_id, "node_id": node_id}
            )
        return node_id

    node_id = create_node(conn, admin_user_id, name, gender=gender, is_deceased=bool(entry.get("is_deceased")))
    results["created_node_ids"].append({"label": label, "node_id": node_id, "name": name, "is_deceased": bool(entry.get("is_deceased"))})
    return node_id


# ---- Activation: father + mother -> find-or-create THEIR couple-unit, with the activating user
# added as one of its (unmarried) child-members. ----

# The Activation wizard's own 5-way relationship question (2026-10-20) -> users.relationship_status,
# a separate, older, 3-value enum (app.py's RELATIONSHIP_STATUSES) read elsewhere for Qoins/Kundali
# eligibility. Deliberately a different mapping from marriage_status (family_groups' own, richer
# 3-value enum, set by marry_timeline()) -- same wizard answer, two different destination columns
# with two different vocabularies, not one shared value reused twice.
_RELATIONSHIP_TO_PROFILE_STATUS = {
    "single": "single",
    "married": "married",
    "separated": "divorced_widowed",
    "divorced": "divorced_widowed",
    "widowed": "divorced_widowed",
}


def _link_known_parents_group(conn, user_id: int, child_node_id: int, group_id: int, side_column: str,
                               father_entry, mother_entry, results: dict, father_label: str, mother_label: str):
    """Shared by activate_timeline() (linking the user's own parents' unit to grandparents' units)
    and marry_timeline() (linking the user's own unit to the spouse's parents' unit) -- resolves an
    optional (father, mother) pair into a couple-unit with child_node_id as their child-member, and
    fills side_column ('husband_parent_group_id' | 'wife_parent_group_id') on group_id ONLY if it's
    currently unset -- never overwrites an already-known link (e.g. a sibling who activated earlier
    and already supplied this same grandparent pair). Returns the grandparents'/spouse-parents' own
    group_id, or None if neither entry had a name."""
    assert side_column in ("husband_parent_group_id", "wife_parent_group_id")
    if not father_entry and not mother_entry:
        return None
    father_id = _resolve_slot(conn, user_id, father_entry or {}, [], results, father_label, default_gender="male")
    mother_id = _resolve_slot(conn, user_id, mother_entry or {}, [], results, mother_label, default_gender="female")
    if not father_id and not mother_id:
        return None
    known_group_id, _ = _find_or_create_couple_group(
        conn, user_id, husband_node_id=father_id, wife_node_id=mother_id, member_node_ids=[child_node_id],
    )
    _flush_pending_notifies(conn, results, user_id, known_group_id)
    current = conn.execute(f"SELECT {side_column} FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if current and not current[side_column]:
        conn.execute(f"UPDATE family_groups SET {side_column} = ? WHERE id = ?", (known_group_id, group_id))
    return known_group_id


# ---- Explicit tree growth (2026-10-20): the D3 neighborhood view's own "+Add" buttons, for
# growing the tree by hand instead of only through the Activation/Marriage wizards. ----

def add_parents_to_group(conn, user_id: int, group_id: int, side: str, father_entry, mother_entry) -> dict:
    """The '+ Add Father's/Mother's Family' (husband side) / '+ Add Mother's Family' (wife side)
    button: a thin wrapper around _link_known_parents_group(), the exact same mechanism the
    wizards use one generation at a time -- one code path for "known at activation" and "added
    later by hand," not two. Raises ValueError if that side already has a parents' unit (additive
    only, never an overwrite) or if the side's founder slot isn't filled yet, and PermissionError
    if user_id isn't an admin of group_id."""
    if side not in ("husband", "wife"):
        raise ValueError("Unknown side")
    if not _is_admin_of_group(conn, user_id, group_id):
        raise PermissionError("Only an admin of this group can grow the tree here")
    group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        raise LookupError("Family Group not found")
    side_column = "husband_parent_group_id" if side == "husband" else "wife_parent_group_id"
    founder_node_id = group["husband_node_id"] if side == "husband" else group["wife_node_id"]
    if not founder_node_id:
        raise ValueError("That side's founder isn't known yet")
    if group[side_column]:
        raise ValueError("This side's family is already added")
    if not (father_entry and (father_entry.get("name") or "").strip()) and \
       not (mother_entry and (mother_entry.get("name") or "").strip()):
        raise ValueError("Enter at least one parent's name")
    results = {"joined_requests": [], "notified": [], "created_node_ids": []}
    parent_group_id = _link_known_parents_group(
        conn, user_id, founder_node_id, group_id, side_column,
        father_entry, mother_entry, results, "father", "mother",
    )
    conn.commit()
    results["parent_group_id"] = parent_group_id
    return _finalize_results(results)


def _attach_child_node(conn, group_id: int, node_id: int, admin_user_id: int) -> None:
    """Links node_id as a plain child-member of group_id's two founders -- the shared tail of
    add_child_to_group() and (2026-11-18, Phase 1 Item 1) the person-centric add_sibling_to_node()/
    add_child_to_node(), which now also reach this with an already-EXISTING node_id (a 'join'
    match) rather than always one create_node() just minted. Grants family_group_nodes (tree
    visibility) only, same as every other freshly-created placeholder elsewhere in this module --
    nobody has consented to family_group_members (chat access) here, claimed or not. Safe to call
    with a node_id already attached elsewhere -- INSERT OR IGNORE, link_parent() likewise -- the
    caller is responsible for any cross-unit conflict check (see add_sibling_to_node()'s/
    add_child_to_node()'s own 'join' branch)."""
    group = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    for parent_node_id in (group["husband_node_id"], group["wife_node_id"]):
        if parent_node_id:
            link_parent(conn, parent_node_id, node_id, admin_user_id)
    conn.execute(
        "INSERT OR IGNORE INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
        (group_id, node_id, admin_user_id, _now()),
    )


def add_child_to_group(conn, user_id: int, group_id: int, name: str, gender=None, is_deceased: bool = False) -> dict:
    """The '+ Add Child' AND '+ Add Sibling' buttons -- one primitive, not two: both create a plain,
    unclaimed family_nodes placeholder and link it as a child-member of group_id's two founders.
    'Add Child' passes the viewer's own unit as group_id; 'Add Sibling' (an in-law -- structurally a
    child of the SPOUSE'S parents' unit, not a peer of the viewer) passes THAT unit's group_id
    instead. Unclaimed, so this only grants family_group_nodes (tree visibility), never
    family_group_members (chat access) -- nobody has consented to anything, same as every other
    freshly-created placeholder elsewhere in this module.

    group_id is echoed back in the result (2026-11-01, Phase 2 preflight): the person-centric
    wrappers below (add_sibling_to_node()/add_child_to_node()) resolve this internally from an
    arbitrary node_id, so the caller doesn't otherwise learn which unit the placeholder actually
    landed in -- needed to target the right neighborhood refresh."""
    if not _is_admin_of_group(conn, user_id, group_id):
        raise PermissionError("Only an admin of this group can grow the tree here")
    if not conn.execute("SELECT 1 FROM family_groups WHERE id = ?", (group_id,)).fetchone():
        raise LookupError("Family Group not found")
    name = (name or "").strip()
    if not name:
        raise ValueError("A name is required")
    if gender is not None and gender not in VALID_NODE_GENDERS:
        raise ValueError("Unknown gender")
    node_id = create_node(conn, user_id, name, gender=gender, is_deceased=bool(is_deceased))
    _attach_child_node(conn, group_id, node_id, user_id)
    conn.commit()
    return {"node_id": node_id, "name": name, "group_id": group_id}


# ---- Real-world family membership (2026-10-26): which units a person should ACTIVELY belong to
# (family_group_members) is now a live-computed function of the tree shape + marital status, same
# "computed live, never stored" philosophy this module already uses for dormancy -- not a set of
# one-off grants hand-threaded into each mutation. See _sync_family_membership(). ----

def _direct_roster_of_group(conn, group_id):
    """The user_ids of every CLAIMED person directly represented in family_groups row group_id:
    its two founders (husband_node_id/wife_node_id, if claimed) and every family_group_nodes(
    group_id, *) entry (if claimed) -- exactly the set create_group()/add_parents_to_group()/
    add_child_to_group() put there. Nothing inferred, no further traversal into units founded BY
    these people. Unclaimed placeholders are excluded by construction (claimed_user_id IS NOT
    NULL) -- never converted, never counted (2026-11-XX, Family Tree full direct-roster cascade)."""
    if not group_id:
        return []
    group = conn.execute(
        "SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)
    ).fetchone()
    if not group:
        return []
    node_ids = {group["husband_node_id"], group["wife_node_id"]} - {None}
    for row in conn.execute(
        "SELECT node_id FROM family_group_nodes WHERE group_id = ?", (group_id,)
    ).fetchall():
        node_ids.add(row["node_id"])
    if not node_ids:
        return []
    placeholders = ",".join("?" * len(node_ids))
    rows = conn.execute(
        f"SELECT claimed_user_id FROM family_nodes WHERE id IN ({placeholders}) "
        f"AND claimed_user_id IS NOT NULL",
        tuple(node_ids),
    ).fetchall()
    return [r["claimed_user_id"] for r in rows]


GRANDPARENT_BACKFILL_MAX_GENERATIONS = 2  # strictly capped -- see _backfill_parent_group_links()'s own docstring


def _backfill_parent_group_links(conn, start_group_id: int, max_additional_hops: int, _visited: set) -> list[dict]:
    """Option B of the Family Tree cascade (2026-11, approved after the privacy/consent review
    this module's own evidence doc -- docs/dpg_evidence/12_family_tree_evidence.md -- said Option
    A's own grandparent-backfill omission was deferred pending): discovers and writes
    husband_parent_group_id/wife_parent_group_id wherever it is currently NULL but a real link can
    be established, starting from start_group_id and walking UP TO max_additional_hops MORE hops
    above it -- a breadth-first walk by hop count, never deeper. This is the ONE thing Option A
    explicitly never did; everything else about the cascade (direct-roster-only per group, no
    recursion into a linked child's own further-married units, idempotency) is unchanged.

    PRIVACY NOTE (the review this feature was waiting on): backfilling this link does not, by
    itself, grant anyone NEW ad-hoc membership or chat access beyond what _direct_roster_of_group()
    already exposes for each newly-reached group -- the same bounded, direct-roster rule every
    other cascade call in this module uses. What it DOES change is _is_admin_of_group()'s own
    dormant-ancestor-succession reach: once a link is backfilled, an admin of a now-connected
    ancestor group gains succession authority over the newly-linked DESCENDANT group once it goes
    dormant (see that function's own docstring) -- this is the real, documented consequence a
    future deeper review should keep watching, not a new vulnerability introduced silently here.

    Returns every group reached, each tagged with its own hop distance from start_group_id (hop 0
    = start_group_id itself, already known), for the caller to cascade each one's own direct
    roster. _visited is the caller's own set, shared across all of ONE _cascade_relatives_after_link
    call so a group reached from two different starting points is only processed once.

    Cycle-safe (a group can never be visited twice, even across a pathological loop in the data).
    No commit here -- runs inside the caller's existing transaction, same convention as every
    other helper in this cascade."""
    if start_group_id in _visited:
        return []
    _visited.add(start_group_id)
    reached = [{"group_id": start_group_id, "hop": 0}]
    frontier = [start_group_id]
    hop = 0
    while hop < max_additional_hops and frontier:
        hop += 1
        next_frontier = []
        for gid in frontier:
            group = conn.execute(
                "SELECT husband_node_id, wife_node_id, husband_parent_group_id, wife_parent_group_id "
                "FROM family_groups WHERE id = ?", (gid,),
            ).fetchone()
            if not group:
                continue
            for node_col, parent_col in (("husband_node_id", "husband_parent_group_id"),
                                          ("wife_node_id", "wife_parent_group_id")):
                node_id = group[node_col]
                parent_group_id = group[parent_col]
                if parent_group_id is None and node_id:
                    discovered = _find_parents_group_for_node(conn, node_id)
                    if discovered and discovered != gid:
                        conn.execute(
                            f"UPDATE family_groups SET {parent_col} = ? WHERE id = ?", (discovered, gid)
                        )
                        parent_group_id = discovered
                if parent_group_id and parent_group_id not in _visited:
                    _visited.add(parent_group_id)
                    reached.append({"group_id": parent_group_id, "hop": hop})
                    next_frontier.append(parent_group_id)
        frontier = next_frontier
    return reached


def _cascade_relatives_after_link(conn, user_id: int) -> dict:
    """After user_id's real node is newly connected into a group (link_node_to_user()'s
    existing_self_node branch, or _claim_founder_slot()'s callers -- add_member()'s
    target_node_id branch, marry_timeline()'s two "join an existing unit" branches), re-syncs
    EVERY directly represented member of user_id's own PRE-EXISTING source group(s) -- not just
    user_id -- so they are not individually re-found/re-added one at a time (2026-11-XX, Family
    Tree full direct-roster cascade -- approved as Option A: complete direct source-group roster,
    non-recursive; supersedes an earlier one-hop, spouse-only version of this function).

    Up to two independent source groups are handled, since _sync_family_membership()'s own Rule
    1/Rule 2 already treat them independently per person:
      (a) a unit user_id FOUNDS (is married) -- cascades that unit's full direct roster (the
          other founder, plus every child represented via family_group_nodes).
      (b) user_id's own BIRTH unit (a plain child-member there, found via
          _find_parents_group_for_node()) -- cascades ITS full direct roster (both parents, plus
          every sibling represented via family_group_nodes).

    Deliberately bounded to each source group's OWN direct roster -- NEVER that group's own
    further married-out children's OWN units (a grandchild-generation hop) and NEVER a group the
    Admin merely also happens to administer unrelated to user_id's own tree position -- matching
    every other traversal in this module's documented "bounded by construction" rule
    (cascade_for_node(), _relationship_label(), _sync_family_membership() itself). No recursion
    anywhere in this function, so a cycle in the relationship graph cannot cause an infinite loop
    -- each source group is read with exactly one bounded pair of queries.

    Ambiguity (ties directly to Section 3.2's "multiple active units" requirement): skips (never
    guesses) the founder side entirely when user_id founds more than one ACTIVE marital unit at
    once -- the same already-accepted multi-marriage ambiguity add_spouse_to_node() documents.
    This does not affect the birth-unit side, which is unambiguous by construction (a node has at
    most one recorded birth unit).

    Idempotent: _sync_family_membership() already is, called only on claimed users already
    resolvable via family_nodes.claimed_user_id. Transactional: performs no commit of its own --
    runs inside the caller's existing single-commit transaction, so a failure anywhere in this
    function propagates uncaught and the whole calling operation rolls back on conn.close(),
    exactly as before this function existed. Auditable: returns {"source_groups": [...],
    "synced_user_ids": [...], "skipped": [...]} for the caller to fold into its own result."""
    self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    out = {"source_groups": [], "synced_user_ids": [], "skipped": []}
    if not self_node:
        return out
    node_id = self_node["id"]

    source_group_ids = []
    founder_groups = conn.execute(
        """SELECT id FROM family_groups
           WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'""",
        (node_id, node_id),
    ).fetchall()
    if len(founder_groups) > 1:
        out["skipped"].append({
            "reason": "user_id founds more than one active marital unit -- ambiguous which is "
                      "'the' source group to cascade (see add_spouse_to_node()'s own documented "
                      "multi-marriage limitation); no automatic cascade on the founder side",
        })
    elif founder_groups:
        source_group_ids.append(founder_groups[0]["id"])

    birth_unit_id = _find_parents_group_for_node(conn, node_id)
    if birth_unit_id:
        source_group_ids.append(birth_unit_id)

    _sync_family_membership(conn, user_id)
    synced = {user_id}
    for group_id in source_group_ids:
        roster = _direct_roster_of_group(conn, group_id)
        out["source_groups"].append({"group_id": group_id, "member_count": len(roster)})
        for member_user_id in roster:
            if member_user_id in synced:
                continue
            _sync_family_membership(conn, member_user_id)
            synced.add(member_user_id)

    # Option B, grandparent-group backfill (2026-11, approved -- see _backfill_parent_group_links()'s
    # own docstring for the privacy note this was waiting on). Each source group's own direct
    # roster is already cascaded above (hop 0); this walks up to 2 MORE hops above each source
    # group, backfilling husband_parent_group_id/wife_parent_group_id wherever a real link can now
    # be established, and cascades each newly-reached ancestor group's own direct roster too --
    # never recursing into any group's DESCENDANT units, only its own parent chain, and never past
    # the 2-hop cap.
    out["backfilled_links"] = []
    out["ancestor_groups"] = []
    visited_for_backfill = set()  # shared across source groups so a common ancestor is only processed once
    for group_id in source_group_ids:
        reached = _backfill_parent_group_links(
            conn, group_id, GRANDPARENT_BACKFILL_MAX_GENERATIONS, visited_for_backfill
        )
        for entry in reached:
            if entry["hop"] == 0:
                continue  # the source group itself -- already cascaded above, not an ancestor
            ancestor_group_id = entry["group_id"]
            out["backfilled_links"].append(entry)
            roster = _direct_roster_of_group(conn, ancestor_group_id)
            out["ancestor_groups"].append({"group_id": ancestor_group_id, "hop": entry["hop"], "member_count": len(roster)})
            for member_user_id in roster:
                if member_user_id in synced:
                    continue
                _sync_family_membership(conn, member_user_id)
                synced.add(member_user_id)

    out["synced_user_ids"] = sorted(synced)
    return out


def _sync_family_membership(conn, user_id: int) -> None:
    """Recomputes and applies this person's correct set of ACTIVE family unit memberships from the
    tree's current shape -- the single place that decides "which units does X actively belong to,"
    called at the end of activate_timeline(), marry_timeline() (all three of its exit paths),
    add_member()'s founder-slot claim, and link_node_to_user() -- every point a person's node
    identity or marital status can change. Idempotent and safe to call repeatedly; never demotes an
    existing admin, never touches the TREE itself (family_group_nodes/family_parent_links) -- only
    chat membership (family_group_members) moves.

    Bounded to exactly the three rules the founder has signed off on (2026-10-26), not a general
    recursive walk of arbitrary tree depth:
      1. FOUNDER units (any unit where this person is husband_node_id/wife_node_id) -> admin
         member. Re-confirms _grant_founder_admin_if_applicable()'s own grant; harmless to repeat.
      2. BIRTH unit (_find_parents_group_for_node() -- the unit where this person is a plain
         child-member) -> plain member, UNLESS this person is a WIFE founder of at least one
         marital unit (the Daughter Rule, Family Tree cascade rewrite 2026-11-15: she's founded
         her own marital unit, i.e. she's married OUT), in which case this membership moves to
         'left' instead. A HUSBAND founder (a married son) is explicitly NOT moved to 'left' here
         any more -- the Cascade Rule (same rewrite): his entire household is automatically part
         of his father's unit by default, never opt-in, so his own birth-unit membership stays
         'approved'. Marriage_status of a past/dissolved marriage isn't distinguished here for
         either rule -- once a WIFE founder has founded any unit, her birth-unit chat has moved,
         full stop; reverting that on a later divorce isn't handled and would need a separate pass.
      3. GRANDPARENT units -- the birth unit's OWN husband_parent_group_id/wife_parent_group_id,
         one generation further up -- same member-or-left rule as #2 (including the same
         wife-founder-only trigger), for the same reason (a married-out daughter has moved out of
         her whole birth lineage's active chats, not just her parents' own unit; a married son's
         grandparent-unit membership stays active for the same cascade reason as #2).
      4. IN-LAWS, patrilocal only (2026-10-26 ruling -- matches this schema's existing
         husband/wife-shaped columns and this project's real-world context; not configurable): if
         this person is the WIFE founder of an ACTIVE marital unit, that unit's
         husband_parent_group_id (her father-in-law's unit) -> plain member. Nothing extra for a
         husband founder -- he's already a member of that same unit from his own birth/activation,
         and now (rule 2's fix) continues to be.
    """
    self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    if not self_node:
        return
    node_id = self_node["id"]

    def _ensure_member(group_id) -> None:
        if not group_id:
            return
        conn.execute(
            """INSERT INTO family_group_members (group_id, user_id, status, is_admin, invited_by, created_at)
               VALUES (?, ?, 'approved', 0, NULL, ?)
               ON CONFLICT(group_id, user_id) DO UPDATE SET status = 'approved'""",
            (group_id, user_id, _now()),
        )

    def _ensure_left(group_id) -> None:
        if not group_id:
            return
        # is_admin = 0 guard is load-bearing: a birth unit's own creator (e.g. the activating user,
        # when their parents hadn't registered yet) is ALSO unconditionally admin there per
        # create_group()'s creator-admin grant, additive to founder-admin -- a real administrative
        # role, not a side effect of being a plain child-member. Marrying moves plain CHILD
        # membership out; it must never silently strip an unrelated admin grant on the same row.
        conn.execute(
            "UPDATE family_group_members SET status = 'left' WHERE group_id = ? AND user_id = ? AND status = 'approved' AND is_admin = 0",
            (group_id, user_id),
        )

    # Rule 1: founder units -> admin.
    founder_groups = conn.execute(
        """SELECT id, husband_node_id, wife_node_id, husband_parent_group_id, marriage_status
           FROM family_groups WHERE husband_node_id = ? OR wife_node_id = ?""",
        (node_id, node_id),
    ).fetchall()
    for g in founder_groups:
        conn.execute(
            """INSERT INTO family_group_members (group_id, user_id, status, is_admin, invited_by, created_at)
               VALUES (?, ?, 'approved', 1, NULL, ?)
               ON CONFLICT(group_id, user_id) DO UPDATE SET status = 'approved', is_admin = 1""",
            (g["id"], user_id, _now()),
        )
    # Family Tree cascade rewrite (2026-11-15): the "leaves the birth lineage on marriage" trigger
    # is now keyed on being a WIFE founder specifically (the Daughter Rule), not merely "founded
    # any unit" -- a married SON (a husband founder) no longer leaves; he cascades (the Cascade
    # Rule). Deliberately still marriage_status-agnostic, same as the prior behavior this
    # replaces -- see the docstring above.
    is_married_out = any(g["wife_node_id"] == node_id for g in founder_groups)

    # Rules 2 & 3: birth unit, then its own two parent (grandparent) units.
    birth_unit_id = _find_parents_group_for_node(conn, node_id)
    (_ensure_left if is_married_out else _ensure_member)(birth_unit_id)
    if birth_unit_id:
        birth_unit = conn.execute(
            "SELECT husband_parent_group_id, wife_parent_group_id FROM family_groups WHERE id = ?", (birth_unit_id,)
        ).fetchone()
        for grandparent_group_id in (birth_unit["husband_parent_group_id"], birth_unit["wife_parent_group_id"]):
            (_ensure_left if is_married_out else _ensure_member)(grandparent_group_id)

    # Rule 4: patrilocal in-laws -- wife founder of an active unit joins her husband's parents' unit.
    for g in founder_groups:
        if g["wife_node_id"] == node_id and g["marriage_status"] == "active":
            _ensure_member(g["husband_parent_group_id"])


def linked_with_parents(conn, user_id: int) -> bool:
    """True when a relative already placed this member in a tree WITH parents (their claimed node
    has parent links) -- they need no activation wizard; see activate_timeline()."""
    return bool(conn.execute(
        """SELECT 1 FROM family_nodes fn JOIN family_parent_links pl ON pl.child_node_id = fn.id
           WHERE fn.claimed_user_id = ? LIMIT 1""", (user_id,)).fetchone())


def activate_timeline(conn, user_id: int, payload: dict) -> dict:
    """The one-time Activation gate. Raises ValueError for bad input (already activated, missing
    required fields) and LookupError if the user doesn't exist. Commits internally, same shape as
    api_auth_register.

    payload["relationship"] (optional, 2026-10-20): one of _RELATIONSHIP_TO_PROFILE_STATUS's keys --
    the wizard's Step 2 answer. Synced to users.relationship_status here, in THIS transaction,
    because activate_timeline() is the one call every wizard run always makes (a 'single' answer
    never reaches marry_timeline() at all, so syncing there would silently drop it). Omitted
    entirely (None) by any caller that predates this field -- no sync attempted, not an error.

    payload["father_father"]/["father_mother"]/["mother_father"]/["mother_mother"] (optional,
    2026-10-20): grandparents, each shaped like father/mother. Links the newly found/created
    parents' unit to its own two parent units (the paternal and maternal grandparents' units) --
    the same husband_parent_group_id/wife_parent_group_id mechanism marry_timeline() already uses
    one generation up, just run here one generation further."""
    ensure_tables(conn)
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        raise LookupError("User not found")
    if user["timeline_activated_at"]:
        raise ValueError("Family Timeline is already activated")

    # Linked into a tree WITH parents by a relative (e.g. a parent linked their child by Public ID):
    # their place, parents and memberships already exist, and the wizard could never add a second
    # set of parents -- so they are simply activated now and shown their tree (2026-10-26; this used
    # to be a 400 that locked them out for good). A linked node WITHOUT parents (e.g. a spouse
    # linked into their partner's unit) still goes through the wizard below, which reuses the node
    # and adds their own parents.
    if linked_with_parents(conn, user_id):
        conn.execute("UPDATE users SET timeline_activated_at = ? WHERE id = ?", (_now(), user_id))
        _sync_family_membership(conn, user_id)
        conn.commit()
        return _finalize_results({"already_activated": True, "groups": my_family_groups(conn, user_id),
                                   "joined_requests": [], "notified": [], "created_node_ids": []})

    relationship = payload.get("relationship")
    if relationship is not None and relationship not in _RELATIONSHIP_TO_PROFILE_STATUS:
        raise ValueError("Unknown relationship status")

    results = {"joined_requests": [], "notified": [], "created_node_ids": []}
    # The member may ALREADY own a node before activating: someone else's tree can contain them
    # (e.g. a spouse added them and then linked that node to their account, or approved their
    # join). family_nodes.claimed_user_id is UNIQUE, so creating a second node crashed with an
    # IntegrityError (a 500) -- reuse the existing one instead (2026-10-26, found by the app).
    existing_self = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    if existing_self:
        self_node_id = existing_self["id"]  # has no parents yet (linked_with_parents() handled that above)
    else:
        self_node_id = create_node(conn, user_id, user["name"], gender=user["gender"], claimed_user_id=user_id)
    results["self_node_id"] = self_node_id

    father = payload.get("father")
    if not father or not (father.get("name") or "").strip():
        raise ValueError("Father's name is required")
    father_node_id = _resolve_slot(conn, user_id, father, [], results, "father", default_gender="male")
    link_parent(conn, father_node_id, self_node_id, user_id)

    mother = payload.get("mother")
    if not mother or not (mother.get("name") or "").strip():
        raise ValueError("Mother's name is required")
    mother_node_id = _resolve_slot(conn, user_id, mother, [], results, "mother", default_gender="female")
    link_parent(conn, mother_node_id, self_node_id, user_id)

    parents_group_id, _ = _find_or_create_couple_group(
        conn, user_id, husband_node_id=father_node_id, wife_node_id=mother_node_id,
        member_node_ids=[self_node_id],
    )
    results["parents_group_id"] = parents_group_id
    results["parents_group_name"] = conn.execute("SELECT name FROM family_groups WHERE id = ?", (parents_group_id,)).fetchone()["name"]
    _flush_pending_notifies(conn, results, user_id, parents_group_id)
    if existing_self:
        # A reused node may already be a founder of a couple unit someone else created (e.g. the
        # spouse's); hang that unit under these newly known parents so the tree stays connected.
        # Only fills an EMPTY link -- never overwrites a parent unit someone already set.
        conn.execute("UPDATE family_groups SET husband_parent_group_id = ? WHERE husband_node_id = ? AND husband_parent_group_id IS NULL",
                     (parents_group_id, self_node_id))
        conn.execute("UPDATE family_groups SET wife_parent_group_id = ? WHERE wife_node_id = ? AND wife_parent_group_id IS NULL",
                     (parents_group_id, self_node_id))

    _link_known_parents_group(conn, user_id, father_node_id, parents_group_id, "husband_parent_group_id",
                               payload.get("father_father"), payload.get("father_mother"), results,
                               "father_father", "father_mother")
    _link_known_parents_group(conn, user_id, mother_node_id, parents_group_id, "wife_parent_group_id",
                               payload.get("mother_father"), payload.get("mother_mother"), results,
                               "mother_father", "mother_mother")

    if relationship is not None:
        conn.execute("UPDATE users SET relationship_status = ? WHERE id = ?",
                     (_RELATIONSHIP_TO_PROFILE_STATUS[relationship], user_id))

    conn.execute("UPDATE users SET timeline_activated_at = ? WHERE id = ?", (_now(), user_id))
    _sync_family_membership(conn, user_id)
    conn.commit()
    return _finalize_results(results)


# ---- Marriage: self + spouse -> find-or-create THEIR OWN couple-unit, with children added as its
# (unmarried) child-members, and husband_parent_group_id/wife_parent_group_id set from whichever
# side already has a known birth unit. Callable any time after activation. ----

def _attach_children_to_group(conn, user_id: int, group_id: int, husband_node_id, wife_node_id,
                               children_payload, results: dict) -> list[int]:
    """Resolves each {"name", "gender"?, ...} entry in children_payload into a family_nodes
    placeholder, links it as a child of both husband_node_id/wife_node_id, and grants
    family_group_nodes (tree visibility) in group_id. Used by marry_timeline()'s two instant
    marriage-join branches (2026-10-26), which previously couldn't attach children at all -- there
    was nothing yet to attach them to before the join became instant. The main (non-join)
    marry_timeline() path still resolves children inline before group_id exists, since it needs
    their node ids UP FRONT to pass as _find_or_create_couple_group()'s member_node_ids."""
    child_node_ids = []
    for i, child in enumerate(children_payload or []):
        if not child or not (child.get("name") or "").strip():
            continue
        label = f"child_{i + 1}"
        child_node_id = _resolve_slot(conn, user_id, child, [], results, label)
        child_node_ids.append(child_node_id)
        if husband_node_id:
            link_parent(conn, husband_node_id, child_node_id, user_id)
        if wife_node_id:
            link_parent(conn, wife_node_id, child_node_id, user_id)
        conn.execute(
            "INSERT OR IGNORE INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
            (group_id, child_node_id, user_id, _now()),
        )
    _flush_pending_notifies(conn, results, user_id, group_id)
    return child_node_ids


def marry_timeline(conn, user_id: int, payload: dict) -> dict:
    ensure_tables(conn)
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        raise LookupError("User not found")
    self_node = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()
    if not self_node:
        raise ValueError("Activate your Family Timeline before adding a spouse")
    self_node_id = self_node["id"]
    # 'divorced_widowed' is also allowed (not just 'married'): the Activation wizard's Step 2 can
    # map a Separated/Divorced/Widowed answer to this same profile bucket (see
    # activate_timeline()'s _RELATIONSHIP_TO_PROFILE_STATUS) and still needs to record that ex- or
    # late spouse, plus any children, in the tree -- this call isn't exclusively for an ongoing
    # marriage any more.
    if user["relationship_status"] not in ("married", "divorced_widowed"):
        raise ValueError("Set your relationship status to married first")

    if conn.execute(
        "SELECT 1 FROM family_groups WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'",
        (self_node_id, self_node_id),
    ).fetchone():
        raise ValueError("You already have an active marriage recorded")

    spouse = payload.get("spouse")
    if not spouse or not (spouse.get("name") or "").strip():
        raise ValueError("Spouse's name is required")

    marriage_status = payload.get("marriage_status", "active")
    if marriage_status not in VALID_MARRIAGE_STATUSES:
        raise ValueError("Unknown marriage status")

    results = {"joined_requests": [], "notified": [], "created_node_ids": []}

    if spouse.get("action") == "join":
        # 2026-10-26 ruling: a marriage is a declared MUTUAL fact, not a claim on someone else's
        # unit that needs a third party's sign-off -- unlike every other join in this module (see
        # this module's docstring). Claims the empty founder slot immediately via
        # _claim_founder_slot() instead of queuing a people_requests row for the group's creator to
        # approve; the other founder is notified afterward, never blocked.
        group_id = spouse.get("group_id")
        group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()
        if not group:
            raise ValueError("That Family Group doesn't exist")
        # Never "whichever founder slot is empty" (2026-10-26: matching a man inside his PARENTS'
        # unit, where he is a child, made his wife claim his father's slot). The matched node must
        # be one of this unit's founders, and there are two legitimate cases: (a) it is the SPOUSE
        # -> claim the partner place next to them; (b) it is an unclaimed placeholder that already
        # stands for THIS member (their spouse entered them first) -> claim that placeholder.
        matched = spouse.get("matched_node_id")
        if matched not in (group["husband_node_id"], group["wife_node_id"]) or not matched:
            raise ValueError("You can only join as the spouse of one of that family unit's two founders")
        partner_node_id = group["wife_node_id"] if matched == group["husband_node_id"] else group["husband_node_id"]
        if partner_node_id and not _claimed_user_for_node(conn, partner_node_id):
            target_node_id = partner_node_id
        elif not _claimed_user_for_node(conn, matched):
            target_node_id = matched
        else:
            raise ValueError("That person's partner place in their family unit is already taken")
        other_founder_node_id = group["husband_node_id"] if target_node_id == group["wife_node_id"] else group["wife_node_id"]
        other_founder_user_id = _claimed_user_for_node(conn, other_founder_node_id)
        _claim_founder_slot(conn, target_node_id, user_id)
        group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()  # re-read: the slot just moved
        # 2026-11-XX: cascades user_id's own pre-existing family (their own founded unit or birth
        # unit's full direct roster), not just user_id themself -- see _cascade_relatives_after_link().
        results["cascade"] = _cascade_relatives_after_link(conn, user_id)
        if other_founder_user_id:
            _notify_marriage(conn, user_id, other_founder_user_id)
        results["auto_joined"] = {"label": "spouse", "name": spouse["name"].strip(), "group_id": group_id}
        _attach_children_to_group(conn, user_id, group_id, group["husband_node_id"], group["wife_node_id"],
                                   payload.get("children"), results)
        conn.commit()
        return _finalize_results(results)

    spouse_node_id = _resolve_slot(conn, user_id, spouse, [], results, "spouse")

    # 2026-10-26: the spouse may be an EXISTING person (e.g. found by Public ID) who already founds
    # an active marriage. Creating or reusing a unit here either duplicated that marriage or
    # silently "succeeded" without adding this member. Instead: if their partner place is still an
    # unclaimed placeholder, claim it immediately (same automatic, unapproved marriage-join as the
    # "join" action above -- on claim this member becomes that unit's founder-admin); if it is
    # claimed, refuse.
    their_marriage = conn.execute(
        "SELECT * FROM family_groups WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'",
        (spouse_node_id, spouse_node_id),
    ).fetchone()
    if their_marriage:
        partner_node_id = their_marriage["wife_node_id"] if their_marriage["husband_node_id"] == spouse_node_id else their_marriage["husband_node_id"]
        if partner_node_id and _claimed_user_for_node(conn, partner_node_id):
            raise ValueError(f"{spouse['name'].strip()} already has a recorded marriage in another family unit")
        if not partner_node_id:
            raise ValueError("That person's family unit has no partner place to claim")
        other_founder_user_id = _claimed_user_for_node(conn, spouse_node_id)
        _claim_founder_slot(conn, partner_node_id, user_id)
        group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (their_marriage["id"],)).fetchone()
        # 2026-11-XX: cascades user_id's own pre-existing family's full direct roster -- see
        # _cascade_relatives_after_link().
        results["cascade"] = _cascade_relatives_after_link(conn, user_id)
        if other_founder_user_id:
            _notify_marriage(conn, user_id, other_founder_user_id)
        results["auto_joined"] = {"label": "spouse", "name": spouse["name"].strip(), "group_id": their_marriage["id"]}
        _attach_children_to_group(conn, user_id, their_marriage["id"], group["husband_node_id"], group["wife_node_id"],
                                   payload.get("children"), results)
        conn.commit()
        return _finalize_results(results)

    child_node_ids = []
    for i, child in enumerate(payload.get("children") or []):
        if not child or not (child.get("name") or "").strip():
            continue
        label = f"child_{i + 1}"
        child_node_id = _resolve_slot(conn, user_id, child, [], results, label)
        child_node_ids.append(child_node_id)
        link_parent(conn, self_node_id, child_node_id, user_id)
        link_parent(conn, spouse_node_id, child_node_id, user_id)

    if user["gender"] == "female":
        husband_node_id, wife_node_id = spouse_node_id, self_node_id
    else:
        # 'male', or anything else -- a known, named limitation of the husband/wife-shaped schema
        # this architecture itself specifies, not a judgement this code makes; see HANDOVER.md.
        husband_node_id, wife_node_id = self_node_id, spouse_node_id

    husband_parent_group_id = _find_parents_group_for_node(conn, husband_node_id)
    wife_parent_group_id = _find_parents_group_for_node(conn, wife_node_id)

    group_id, created = _find_or_create_couple_group(
        conn, user_id, husband_node_id, wife_node_id, member_node_ids=child_node_ids,
        husband_parent_group_id=husband_parent_group_id, wife_parent_group_id=wife_parent_group_id,
        marriage_status=marriage_status,
    )
    results["marital_group_id"] = group_id
    results["marital_group_name"] = conn.execute("SELECT name FROM family_groups WHERE id = ?", (group_id,)).fetchone()["name"]
    _flush_pending_notifies(conn, results, user_id, group_id)

    spouse_parent_side = "wife_parent_group_id" if spouse_node_id == wife_node_id else "husband_parent_group_id"
    _link_known_parents_group(conn, user_id, spouse_node_id, group_id, spouse_parent_side,
                               payload.get("spouse_father"), payload.get("spouse_mother"), results,
                               "spouse_father", "spouse_mother")

    _sync_family_membership(conn, user_id)
    conn.commit()
    return _finalize_results(results)


# ---- Reading: listing a user's units, one unit's own immediate neighborhood (not a multi-
# ancestor fan chart -- see this module's docstring for why), and the legacy whole-group view the
# (unchanged this pass) D3 frontend still calls. ----

def my_family_groups(conn, user_id: int) -> list[dict]:
    """The chat group list -- deliberately narrower than "every unit this node appears in"
    (that's what the D3 neighborhood view is for). Two rules, both 2026-10-20:
      - Dormant units (both founders deceased -- see _group_is_dormant()) are excluded entirely.
        They still render in the D3 tree, faded, as root ancestors -- just not as a chat to open.
      - is_founder tags each row so the frontend can tell "My Family" (the viewer's own founded
        unit) apart from "Joined Family" (approved into someone else's, e.g. their parents' unit)
        -- unrelated to `role` below; a creator-admin is never a founder, but still reads 'admin'
        there, so this stays its own, separate field rather than being folded into role.
      - `role` (2026-11-16): 'admin'|'member', straight from _is_admin_of_group() for THIS group
        specifically. Retired the old three-way 'founder'|'admin'|'member' label (2026-10-27-
        2026-11-16) -- see group_members_for()'s own docstring for why: it showed "Founder" for a
        husband/wife regardless of whether they actually held admin rights over this particular
        unit, which is exactly what confused this row's own badge in practice."""
    rows = conn.execute(
        """SELECT fg.id, fg.name, fg.kind, m.is_admin,
                  (fg.husband_node_id = sn.id OR fg.wife_node_id = sn.id) AS is_founder,
                  (SELECT COUNT(*) FROM family_group_members m2 WHERE m2.group_id = fg.id AND m2.status = 'approved') AS members
           FROM family_group_members m
           JOIN family_groups fg ON fg.id = m.group_id
           LEFT JOIN family_nodes sn ON sn.claimed_user_id = m.user_id
           WHERE m.user_id = ? AND m.status = 'approved' ORDER BY fg.id""",
        (user_id,),
    ).fetchall()
    out = []
    kin = _kin(conn, user_id)  # one kinship walk for the whole list (2026-12-02)
    for r in rows:
        if _group_is_dormant(conn, r["id"]):
            continue
        role = "admin" if _is_admin_of_group(conn, user_id, r["id"]) else "member"
        # Dynamic, viewer-relative name -- see group_relationship_label()'s own docstring. `user_id`
        # IS the viewer here (this whole function is "groups FOR this user").
        name = group_relationship_label(conn, user_id, r["id"], kin) or r["name"]
        out.append({**dict(r), "is_founder": bool(r["is_founder"]), "role": role, "name": name})
    return out


# ---- Relationship-to-viewer labels: people (the Profile Card's "Relationship to viewer") and
# family GROUPS (unit titles everywhere a signed-in member sees one). Both come from ONE walk of
# the family graph per request -- family_kinship.Kinship (2026-12-02, Family Tree overhaul Step 2),
# which replaced the fixed 3-hop _relationship_bucket() walk this section used to hold (2026-11-01
# / 2026-12-01). Every reader below takes an optional `kin` so a caller showing many people or
# groups builds the walk ONCE and passes it down, instead of one walk per card. family_groups.name
# (the stored surname-code name) is never shown to a signed-in member any more -- it stays the
# internal/audit label (search_suggestions(), admin tooling). ----

def _kin(conn, viewer_user_id, kin=None):
    import family_kinship
    return kin if kin is not None else family_kinship.kinship_for(conn, viewer_user_id)


def _relationship_label(conn, viewer_user_id, node_id, kin=None):
    """'Father', 'Paternal Grandmother', 'Sister-in-law', 'Wife's Paternal Uncle'... relative to
    the viewer, or None for the viewer's own node, a viewer with no node yet, or anyone the
    kinship walk doesn't reach within its limits (see family_kinship's own docstring) -- shown as
    a neutral label by the frontend, never a guess."""
    if not node_id:
        return None
    return _kin(conn, viewer_user_id, kin).person_label(node_id)


def group_relationship_label(conn, viewer_user_id, group_id, kin=None):
    """The viewer-relative name for one family GROUP (a unit): "My Family" for a unit the viewer
    founds, else a name from its closest founder's relation -- "My Parents", "Spouse's Parents"
    ("Wife's Parents" when gender is known), "Paternal Grandparents", "My Brother's Family
    (Mohit)"... (see family_kinship._unit_phrase()). A unit the walk doesn't reach gets its
    founders' first names ("Pardeep and Neelam's Family") -- never the stored surname code. Always
    returns a string for an existing group; None only if the group doesn't exist."""
    import family_kinship
    label = _kin(conn, viewer_user_id, kin).unit_label(group_id)
    return label or family_kinship.fallback_unit_name(conn, group_id)


def _node_age(conn, node_id):
    """(years, is_approx) for a Profile Card's Age field, or (None, False) if unknown. A claimed
    node's age is computed live from users.dob (exact) -- the same arithmetic
    social_core._age_group() already uses for its own age-RANGE label, just returning the number
    itself here instead of a bucket. An unclaimed node's age is whatever approximate_age was
    entered for it: already a plain integer, never a fabricated birth date (the work order's
    explicit instruction not to invent a DOB from an age)."""
    row = conn.execute("SELECT claimed_user_id, approximate_age FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not row:
        return None, False
    if row["claimed_user_id"]:
        u = conn.execute("SELECT dob FROM users WHERE id = ?", (row["claimed_user_id"],)).fetchone()
        if not u or not u["dob"]:
            return None, False
        dob = dt.date.fromisoformat(u["dob"])
        today = dt.date.today()
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        return age, False
    return row["approximate_age"], True


def _sort_people_by_birth(conn, node_ids) -> list:
    """Orders a list of sibling/child node_ids oldest-first (2026-11-18, Phase 1 Item 3): a known
    date of birth -- real, for a claimed node, or approximate, for an unclaimed one; _node_dob()'s
    own existing claimed/unclaimed merge -- always wins; failing that, the manual birth_order an
    admin set by hand for when neither DOB is known; failing that, created_at, so two undated,
    unordered placeholders still sort consistently rather than arbitrarily.

    Python-level, not a SQL ORDER BY: a single SQL expression can't express _node_dob()'s own
    claimed-vs-unclaimed merge (a claimed node's DOB lives on `users`, an unclaimed one's on
    `family_nodes.dob_approx`) without duplicating that merge as a correlated subquery everywhere
    this is needed -- same 'compute live, never trust one column alone' house style _node_dob()
    and _pick_unit_eldest() already use."""
    def key(node_id):
        dob = _node_dob(conn, node_id)
        row = conn.execute("SELECT birth_order, created_at FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
        return (
            0 if dob else 1,
            dob or "",
            row["birth_order"] if row and row["birth_order"] is not None else 2**31,
            row["created_at"] if row else "",
        )
    return sorted(node_ids, key=key)


def _person_summary(conn, node_id, viewer_user_id, kin=None):
    """Gender, like name and DOB elsewhere in this module (_node_display_name()/_node_dob()),
    resolves live from `users.gender` once a node is claimed -- never trusting the stale snapshot
    typed in at placeholder-creation time. Matters in practice: a node created with a guessed or
    unknown gender (or none at all) must show the real person's own registered gender -- including
    'both' (third gender) -- the instant they're claimed, not whatever `family_nodes.gender` still
    says.

    2026-11-01 (Phase 2, the Profile Card): also returns account_id (claimed only -- the existing,
    already-public account identifier `users.account_id`, NEVER `private_id_9digit`/the PIN -- see
    display_identity()'s own identical choice of account_id as the one safe-to-show identifier for
    a hidden member), age_years/age_is_approx (see _node_age()), the raw approximate_age (so the
    Unclaimed Profile Card editor can pre-fill its own field without a second round trip), and
    relationship_to_viewer (see _relationship_label() above).

    2026-11-18 (Phase 1 Item 3 follow-up): also returns birth_order and dob_approx -- the same two
    inputs (alongside a claimed node's own users.dob, used internally but NOT re-exposed here) that
    _sort_people_by_birth() itself sorts by, so a client rendering a sorted list (e.g. the Whole
    Tree's sibling row) can tell WHY that order was chosen, and a reordering UI has the existing
    manual override to write back via set_birth_order() -- without this, every person in a sorted
    list looked identical to the client, and a sibling reorder had nothing to persist against.
    dob_approx is the unclaimed-only estimate (see this module's schema comment); never a claimed
    node's real users.dob, which stays as private here as everywhere else _person_summary() already
    reveals only a computed age_years, never the raw birth date, for a real account.

    2026-12-02 (Family Tree overhaul Step 3): also returns public_id (claimed only --
    users.public_id_12, the permanent Q-Card number, see social_core.resolve_public_id()) and
    `masked`. Extended-tree units are now visible read-only to anyone the kinship walk reaches
    (see _can_view_group()), so a hide_identity account can appear to a viewer who shares no unit
    with them: the same masking display_identity() applies everywhere else -- name replaced by
    their Account ID, picture and Public ID dropped -- unless the viewer shares a unit with that person
    (_is_member_of_node_group()) or is in their own Family circle (social_core.is_family_member())."""
    if not node_id:
        return None
    row = conn.execute(
        """SELECT fn.id, fn.claimed_user_id, fn.gender AS node_gender, fn.status, fn.is_deceased,
                  fn.approximate_age, fn.birth_order, fn.dob_approx, COALESCE(u.name, fn.display_name) AS name,
                  u.gender AS user_gender, u.account_id, u.public_id_12, u.hide_identity,
                  u.profile_picture IS NOT NULL AS has_picture
           FROM family_nodes fn LEFT JOIN users u ON u.id = fn.claimed_user_id WHERE fn.id = ?""",
        (node_id,),
    ).fetchone()
    if not row:
        return None
    claimed_uid = row["claimed_user_id"]
    masked = bool(claimed_uid and row["hide_identity"] and claimed_uid != viewer_user_id
                  and not _is_member_of_node_group(conn, viewer_user_id, node_id)
                  and not _social().is_family_member(conn, claimed_uid, viewer_user_id))
    age_years, age_is_approx = _node_age(conn, node_id)
    return {
        "id": row["id"], "name": row["account_id"] if masked else row["name"], "masked": masked,
        "gender": row["user_gender"] if claimed_uid else row["node_gender"],
        "status": row["status"], "claimed": bool(claimed_uid), "is_deceased": bool(row["is_deceased"]),
        "is_viewer": claimed_uid == viewer_user_id,
        "profile_picture_url": _profile_picture_url(claimed_uid) if claimed_uid and row["has_picture"] and not masked else None,
        "account_id": row["account_id"] if claimed_uid else None,
        "public_id": row["public_id_12"] if claimed_uid and not masked else None,
        "age_years": age_years, "age_is_approx": age_is_approx, "approximate_age": row["approximate_age"],
        "birth_order": row["birth_order"], "dob_approx": row["dob_approx"] if not row["claimed_user_id"] else None,
        "relationship_to_viewer": _relationship_label(conn, viewer_user_id, node_id, kin),
        # 2026-12-03 (Link Member): a confirmation request is waiting for this placeholder. Only
        # the fact, never who was asked.
        "invite_pending": (not claimed_uid) and pending_link_invite(conn, node_id) is not None,
    }


def _social():
    import social_core
    return social_core


def _member_count(conn, group_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM family_group_members WHERE group_id = ? AND status = 'approved'", (group_id,)
    ).fetchone()[0]


def recursive_member_count(conn, group_id: int, _visited: set | None = None) -> int:
    """Family Tree cascade rewrite (2026-11-15), Rule 4: the TOTAL size of this unit's entire
    male-line household -- founders + every son's own household, recursively + every unmarried
    child -- NOT the flat chat-roster count _member_count() above returns (that function, and
    every existing caller of it, is untouched by this; this is a new, additive, separate concept).

    Deliberately reads only family_groups/family_group_nodes -- never family_group_members (the
    chat roster) -- so this total can never drift out of sync with who's actually in which chat,
    and vice versa; the two are unrelated by construction.

    Verified by hand against the founder's own worked example: Pardeep+Neelam (2) + Rohit&Sakshi's
    own household recursively (Rohit+Sakshi=2, their unmarried daughter Shivanya=1, their
    unmarried son Shivank=1, total 4) + Mohit&Radha's own household (2) = 8.

    Counts a founder slot regardless of alive/deceased status (Rule 3: "membership does not
    shrink" when the root dies) -- same precedent as _generate_unit_name()'s own naming, which
    already combines both founders' codes "regardless of alive/deceased status."

    The recursion is deliberately UNBOUNDED (no generation cap) -- unlike
    _backfill_parent_group_links()'s own deliberate 2-generation cap (a different function, for a
    different purpose: discovering missing *_parent_group_id links, not counting people), Rule 1
    itself is written as "his son's households... recursively," with no stated depth limit. Only a
    _visited cycle guard bounds this, same pattern as _backfill_parent_group_links()'s own."""
    _visited = _visited if _visited is not None else set()
    if group_id in _visited:
        return 0
    _visited.add(group_id)

    group = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        return 0

    count = (1 if group["husband_node_id"] else 0) + (1 if group["wife_node_id"] else 0)

    founder_ids = {group["husband_node_id"], group["wife_node_id"]}
    child_group_rows = conn.execute(
        "SELECT id, husband_node_id, wife_node_id, husband_parent_group_id FROM family_groups "
        "WHERE husband_parent_group_id = ? OR wife_parent_group_id = ?",
        (group_id, group_id),
    ).fetchall()
    # Same married-child exclusion as neighborhood_for_group()'s own unmarried_children filter --
    # a married child is a founder of their OWN unit now, never double-counted as a plain,
    # unmarried family_group_nodes entry of THIS unit too.
    married_child_ids = {r["husband_node_id"] for r in child_group_rows} | {r["wife_node_id"] for r in child_group_rows}
    for r in conn.execute("SELECT node_id FROM family_group_nodes WHERE group_id = ?", (group_id,)):
        if r["node_id"] not in founder_ids and r["node_id"] not in married_child_ids:
            count += 1

    # The entire Daughter Rule (Rule 2/4: "a daughter's married household is NOT counted in her
    # father's unit") falls out of this one asymmetry: recurse via husband_parent_group_id (a SON's
    # own unit, raised here) only -- NEVER via wife_parent_group_id (a DAUGHTER's own married unit,
    # raised here but married OUT). No separate daughter-exclusion check is needed anywhere else.
    for r in child_group_rows:
        if r["husband_parent_group_id"] == group_id:
            count += recursive_member_count(conn, r["id"], _visited)

    return count


def recursive_member_node_ids(conn, group_id: int, _visited: set | None = None) -> set:
    """Q-Card Stage 3 (2026-11-15): the same cascade traversal as recursive_member_count() above --
    identical recursion key (husband_parent_group_id only, never wife_parent_group_id -- the
    Daughter Rule), identical founder-regardless-of-alive/deceased counting, identical
    married-child exclusion -- but returning the set of family_nodes.id values themselves rather
    than a count, since a free-eligibility check needs to ask "is THIS specific person in the
    set," not merely "how many people are in the set."

    Added as a sibling function, not a refactor of recursive_member_count() into calling this one,
    to avoid touching a function already covered by 211+115 passing checks across
    tests/test_family_tree.py and tests/test_family_tree_cascade.py for a change neither test
    suite asked for. tests/test_q_cards.py's own Stage 3 section cross-checks the two can never
    drift apart: len(recursive_member_node_ids(group_id)) == recursive_member_count(group_id) on
    every group in the worked example.

    This is additive to family_core.py, not a change to any existing function's behavior -- the
    only two callers of this cascade (recursive_member_count's own call sites, both display-only)
    are untouched."""
    _visited = _visited if _visited is not None else set()
    if group_id in _visited:
        return set()
    _visited.add(group_id)

    group = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        return set()

    node_ids = set()
    if group["husband_node_id"]:
        node_ids.add(group["husband_node_id"])
    if group["wife_node_id"]:
        node_ids.add(group["wife_node_id"])

    founder_ids = {group["husband_node_id"], group["wife_node_id"]}
    child_group_rows = conn.execute(
        "SELECT id, husband_node_id, wife_node_id, husband_parent_group_id FROM family_groups "
        "WHERE husband_parent_group_id = ? OR wife_parent_group_id = ?",
        (group_id, group_id),
    ).fetchall()
    married_child_ids = {r["husband_node_id"] for r in child_group_rows} | {r["wife_node_id"] for r in child_group_rows}
    for r in conn.execute("SELECT node_id FROM family_group_nodes WHERE group_id = ?", (group_id,)):
        if r["node_id"] not in founder_ids and r["node_id"] not in married_child_ids:
            node_ids.add(r["node_id"])

    for r in child_group_rows:
        if r["husband_parent_group_id"] == group_id:
            node_ids |= recursive_member_node_ids(conn, r["id"], _visited)

    return node_ids


def _founder_is_deceased(conn, group_id) -> dict:
    """{"husband": bool, "wife": bool} -- per-founder, live, same _node_is_deceased() source of
    truth _group_is_dormant() already reads, exposed as its own additive field (Rule 3's "visible
    indicator" requirement) rather than folded into is_dormant, whose own trigger condition is
    explicitly unchanged by this rewrite (Phase 1 decision: kept gender-symmetric, both founders
    dead -- see _group_is_dormant()'s own docstring, untouched)."""
    row = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not row:
        return {"husband": False, "wife": False}
    return {
        "husband": _node_is_deceased(conn, row["husband_node_id"]) if row["husband_node_id"] else False,
        "wife": _node_is_deceased(conn, row["wife_node_id"]) if row["wife_node_id"] else False,
    }


def _group_brief(conn, group_id, viewer_user_id, kin=None):
    if not group_id:
        return None
    g = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not g:
        return None
    kin = _kin(conn, viewer_user_id, kin)
    return {
        "group_id": g["id"], "name": group_relationship_label(conn, viewer_user_id, group_id, kin) or g["name"],
        "husband": _person_summary(conn, g["husband_node_id"], viewer_user_id, kin),
        "wife": _person_summary(conn, g["wife_node_id"], viewer_user_id, kin),
        "is_dormant": _group_is_dormant(conn, group_id),
        "is_member": _is_approved_member(conn, group_id, viewer_user_id),
        "members": _member_count(conn, group_id),
        "recursive_member_count": recursive_member_count(conn, group_id),
        "founder_is_deceased": _founder_is_deceased(conn, group_id),
    }


def _can_view_group(conn, viewer_user_id: int, group_id: int, kin) -> tuple[bool, bool]:
    """(can_view, is_member) for the read-only tree views. An approved member always sees the unit;
    since 2026-12-02 (Family Tree overhaul Step 3, owner decision) so does anyone whose kinship walk
    reaches one of its founders -- grandparents, uncles, in-laws -- read-only, with hide_identity
    masking (see _person_summary()). Chat, the Members list and every mutation stay member/admin-
    only exactly as before; this widens what the tree can DRAW, nothing else."""
    is_member = _is_approved_member(conn, group_id, viewer_user_id)
    return (is_member or kin.unit_label(group_id) is not None), is_member


def neighborhood_for_group(conn, viewer_user_id: int, group_id: int):
    """One unit's own immediate neighborhood: the unit itself, its up-to-two parent units, its
    unmarried child-members, and its own child units (its children's marriages, if any). None if
    the group doesn't exist or the viewer can't see it -- same 404-not-403 convention as
    tree_for_group(). Since 2026-12-02 a viewer the kinship walk connects to this unit sees it too,
    read-only (`is_member` False -- see _can_view_group()). This is the Family Tree's Focus mode."""
    group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        return None
    kin = _kin(conn, viewer_user_id)  # one kinship walk for every card in this view (2026-12-02)
    can_view, is_member = _can_view_group(conn, viewer_user_id, group_id, kin)
    if not can_view:
        return None

    founder_ids = {group["husband_node_id"], group["wife_node_id"]}
    child_group_rows = conn.execute(
        "SELECT id, husband_node_id, wife_node_id FROM family_groups WHERE husband_parent_group_id = ? OR wife_parent_group_id = ?",
        (group_id, group_id),
    ).fetchall()
    # A married child is structurally BOTH a plain child-member here AND a founder of their own
    # unit below -- excluding them from unmarried_children too (not just founder_ids above) avoids
    # showing the same person as two separate cards in the neighborhood view.
    married_child_ids = {r["husband_node_id"] for r in child_group_rows} | {r["wife_node_id"] for r in child_group_rows}
    unmarried_child_ids = [
        r["node_id"] for r in conn.execute("SELECT node_id FROM family_group_nodes WHERE group_id = ?", (group_id,))
        if r["node_id"] not in founder_ids and r["node_id"] not in married_child_ids
    ]
    unmarried_children = [_person_summary(conn, nid, viewer_user_id, kin) for nid in _sort_people_by_birth(conn, unmarried_child_ids)]
    child_groups = [_group_brief(conn, r["id"], viewer_user_id, kin) for r in child_group_rows]

    # "side" tags which founder's own birth unit this is -- a plain list position would silently
    # shift if only one side is known (e.g. husband's is missing but wife's exists would land at
    # index 0), which the frontend can't tell apart from "this IS the husband's side" without it.
    parent_groups = []
    for side, parent_group_id in (("husband", group["husband_parent_group_id"]), ("wife", group["wife_parent_group_id"])):
        pg = _group_brief(conn, parent_group_id, viewer_user_id, kin)
        if pg:
            pg["side"] = side
            parent_groups.append(pg)

    return {
        "group_id": group_id,
        "name": group_relationship_label(conn, viewer_user_id, group_id, kin) or group["name"],
        "husband": _person_summary(conn, group["husband_node_id"], viewer_user_id, kin),
        "wife": _person_summary(conn, group["wife_node_id"], viewer_user_id, kin),
        "is_dormant": _group_is_dormant(conn, group_id),
        "is_member": is_member,
        "is_admin": is_member and _is_admin_of_group(conn, viewer_user_id, group_id),
        "members": _member_count(conn, group_id),
        "recursive_member_count": recursive_member_count(conn, group_id),
        "founder_is_deceased": _founder_is_deceased(conn, group_id),
        "unmarried_children": unmarried_children,
        "parent_groups": parent_groups,
        "child_groups": child_groups,
    }


# ---- The Full Tree (2026-12-02, Family Tree overhaul Step 3): every unit and person the viewer's
# kinship walk reaches, in ONE response, each tagged with the generation and lane the frontend's
# layout places it by -- so grandparents on both sides, uncles, cousins and in-laws all show at
# once instead of one unit's three-row neighborhood at a time. Read-only, same masking as every
# other tree read (_person_summary()). ----

def _path_generation(path) -> int:
    """Generations above the viewer (negative = below). Spouse steps don't change generation."""
    return sum(1 for s in path if s[0] == "P") - sum(1 for s in path if s[0] == "C")


def _path_lane(path) -> str:
    """Which side of the viewer a unit or person hangs off, for the layout's left/right order:
    'self' (the viewer's own line: parents, siblings, children), 'paternal'/'maternal' (from
    grandparents up, and everyone down from them: uncles, aunts, cousins), 'spouse' (the spouse's
    family). From the walk's own path, never from names."""
    if not path:
        return "self"
    if path[0][0] == "S":
        return "spouse"
    blood = []
    for step in path:
        if step[0] == "S":
            break
        blood.append(step)
    ups = sum(1 for s in blood if s[0] == "P")
    if ups >= 2 and blood[0][0] == "P":
        return "paternal" if blood[0][3] == "father" else "maternal"
    return "self"


def full_tree_for_viewer(conn, viewer_user_id: int):
    """{viewer_node_id, center_group_id, units[], people[], edges[]} for the whole reachable tree,
    or None if the viewer has no node yet (Family Timeline not activated).

    units[]: every unit with a founder the kinship walk reaches (family_kinship's limits: 4
      generations up, 3 down, 6 steps). generation = the closest founder's generations above the
      viewer (the viewer's own unit is 0, parents +1, grandparents +2, children's units -1);
      lane = see _path_lane(); distance = that founder's path length (the layout places nearer
      units first). parent_group_ids = each founder's own birth unit when that unit is also in the
      tree; has_parents says whether each founder has a birth unit at all (False = the "+ Add
      Father's/Mother's Family" slot). is_member/is_admin say what the viewer may DO there (chat, Members, Leave, add) --
      seeing it never requires membership.
    people[]: every plain (non-founder) member of a unit in the tree who doesn't found a unit of
      their own in the tree -- unmarried children, including the viewer themself when unmarried.
      parent_group_id is their birth unit; generation is one below it.
    edges[]: {"from": parent unit, "to": child unit, "kind": "unit", "side": "husband"|"wife"} and
      {"from": parent unit, "to": person node, "kind": "person"}; "order" = that child's birth order
      among ALL the parent unit's children, married or not (_sort_people_by_birth()).
    center_group_id: the viewer's active founded unit, else their birth unit -- the layout's centre.
    """
    kin = _kin(conn, viewer_user_id)
    if not kin.self_node:
        return None
    g = kin.g
    labels = kin.unit_labels()
    unit_ids = sorted(labels)
    g.load_unit_members(unit_ids)
    all_member_ids = {n for gid in unit_ids for n in g.unit_members.get(gid, [])}
    g.load_nodes(all_member_ids)
    unit_set = set(unit_ids)

    founders_in_tree = {}
    for gid in unit_ids:
        for f in g.founders(gid):
            if f:
                founders_in_tree.setdefault(f, []).append(gid)

    def closest_founder_path(gid):
        best = None
        h, w = g.founders(gid)
        for f in (h, w):
            if f in kin.paths:
                p = kin.paths[f]
                key = (len(p), sum(1 for s in p if s[0] == "S"), 0 if f == h else 1)
                if best is None or key < best[0]:
                    best = (key, p)
        return best[1] if best else ()

    viewer_member_of = {r["group_id"] for r in conn.execute(
        "SELECT group_id FROM family_group_members WHERE user_id = ? AND status = 'approved'", (viewer_user_id,)
    )}

    units, edges, unit_gen, unit_lane = [], [], {}, {}
    unit_path = {gid: closest_founder_path(gid) for gid in unit_ids}
    for gid in unit_ids:
        unit_gen[gid] = _path_generation(unit_path[gid])
        unit_lane[gid] = _path_lane(unit_path[gid])
    for gid in unit_ids:
        u = g.units[gid]
        path = unit_path[gid]
        gen = unit_gen[gid]
        parent_ids, has_parents = {}, {}
        for side, col in (("husband", "husband_node_id"), ("wife", "wife_node_id")):
            founder = u[col]
            # The unit's own parent-group link first (the same link family_kinship's
            # _infer_from_links() names units from), else the founder's birth-unit membership --
            # and only ever an edge UP a generation, so a stray membership (a parent listed as a
            # plain member of their own child's unit) can never draw an upside-down line.
            link = u[side + "_parent_group_id"]
            bu = link if link in unit_set else (g.birth_unit(founder) if founder else None)
            has_parents[side] = bool(link or (g.birth_unit(founder) if founder else None))
            if bu in unit_set and bu != gid and unit_gen[bu] > gen:
                parent_ids[side] = bu
                edges.append({"from": bu, "to": gid, "kind": "unit", "side": side})
        is_member = gid in viewer_member_of
        rel = kin.relation(path[-1][1]) if path else None
        units.append({
            "group_id": gid, "name": labels[gid],
            "relation": rel["label"] if rel else None,
            "inferred": bool(rel and rel.get("inferred")),
            "generation": gen, "lane": unit_lane[gid], "distance": len(path),
            "marriage_status": u["marriage_status"],
            "husband": _person_summary(conn, u["husband_node_id"], viewer_user_id, kin),
            "wife": _person_summary(conn, u["wife_node_id"], viewer_user_id, kin),
            "parent_group_ids": parent_ids, "has_parents": has_parents,
            "is_member": is_member,
            "is_admin": is_member and _is_admin_of_group(conn, viewer_user_id, gid),
            "is_dormant": _group_is_dormant(conn, gid),
            "members": _member_count(conn, gid),
            "founder_is_deceased": _founder_is_deceased(conn, gid),
        })

    # Every child of a unit -- married (their own unit's edge) or not (a person card) -- gets one
    # birth-order index, so the layout can keep a family's children in order across both kinds.
    unit_edge = {(e["from"], e["to"]): e for e in edges}
    people = []
    for gid in unit_ids:
        h, w = g.founders(gid)
        child_ids = [n for n in g.unit_members.get(gid, []) if n not in (h, w) and g.birth_unit(n) == gid]
        for order, nid in enumerate(_sort_people_by_birth(conn, child_ids)):
            if nid in founders_in_tree:
                for child_gid in founders_in_tree[nid]:
                    if (gid, child_gid) in unit_edge:
                        unit_edge[(gid, child_gid)]["order"] = order
                continue
            summary = _person_summary(conn, nid, viewer_user_id, kin)
            if not summary:
                continue
            path = kin.paths.get(nid)
            summary.update({
                "parent_group_id": gid, "sibling_index": order,
                "generation": _path_generation(path) if path is not None else unit_gen[gid] - 1,
                "lane": _path_lane(path) if path is not None else unit_lane[gid],
            })
            people.append(summary)
            edges.append({"from": gid, "to": nid, "kind": "person", "order": order})

    active_own = [gid for gid in founders_in_tree.get(kin.self_node, []) if g.units[gid]["marriage_status"] == "active"]
    birth = g.birth_unit(kin.self_node)
    center = min(active_own) if active_own else (birth if birth in unit_set else None)

    return {
        "viewer_node_id": kin.self_node, "center_group_id": center,
        "units": units, "people": people, "edges": edges,
    }


def tree_for_group(conn, viewer_user_id: int, group_id: int):
    """LEGACY whole-group view -- kept, unchanged in shape, because the D3 frontend (not touched
    this pass) still calls it. Synthesizes a spouse_links entry from the unit's own founder pair
    (family_spouse_links is deprecated and no longer written by new marriages) so the existing
    composite-couple rendering still sees a connector. None if the group doesn't exist or the
    viewer isn't an approved member -- 404-not-403, same convention as neighborhood_for_group()."""
    group = conn.execute("SELECT * FROM family_groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        return None
    member_row = conn.execute(
        "SELECT is_admin FROM family_group_members WHERE group_id = ? AND user_id = ? AND status = 'approved'",
        (group_id, viewer_user_id),
    ).fetchone()
    if not member_row:
        return None

    node_rows = conn.execute(
        """SELECT fn.id, fn.claimed_user_id, fn.gender, fn.status, fn.is_deceased, COALESCE(u.name, fn.display_name) AS name
           FROM family_group_nodes fgn JOIN family_nodes fn ON fn.id = fgn.node_id
           LEFT JOIN users u ON u.id = fn.claimed_user_id
           WHERE fgn.group_id = ?""",
        (group_id,),
    ).fetchall()
    node_ids = [r["id"] for r in node_rows]
    nodes = [{
        "id": r["id"], "name": r["name"], "gender": r["gender"], "status": r["status"],
        "is_deceased": bool(r["is_deceased"]), "claimed": bool(r["claimed_user_id"]),
        "is_viewer": r["claimed_user_id"] == viewer_user_id,
    } for r in node_rows]

    parent_links, spouse_links = [], []
    if node_ids:
        placeholders = ",".join("?" * len(node_ids))
        parent_links = [dict(r) for r in conn.execute(
            f"""SELECT parent_node_id, child_node_id, status FROM family_parent_links
                WHERE parent_node_id IN ({placeholders}) AND child_node_id IN ({placeholders})""",
            node_ids + node_ids,
        )]
        spouse_links = [dict(r) for r in conn.execute(
            f"""SELECT node_lo_id, node_hi_id, status FROM family_spouse_links
                WHERE node_lo_id IN ({placeholders}) AND node_hi_id IN ({placeholders})""",
            node_ids + node_ids,
        )]
        if group["husband_node_id"] and group["wife_node_id"]:
            lo, hi = sorted((group["husband_node_id"], group["wife_node_id"]))
            if not any(s["node_lo_id"] == lo and s["node_hi_id"] == hi for s in spouse_links):
                spouse_links.append({"node_lo_id": lo, "node_hi_id": hi, "status": "active"})

    return {
        "group_id": group_id, "group_name": group_relationship_label(conn, viewer_user_id, group_id) or group["name"], "kind": group["kind"],
        "created_by_user_id": group["created_by_user_id"], "is_admin": bool(member_row["is_admin"]),
        "nodes": nodes, "parent_links": parent_links, "spouse_links": spouse_links,
    }


# ---- Cascading discovery (Phase 1, 2026-11-01): "the whole family rule" -- once an existing
# member is linked into the viewer's tree (link_node_to_user() / _claim_founder_slot() /
# add_member()'s founder-slot claim), surface whatever the tree ALREADY knows about that person's
# own family, so the viewer never has to re-enter people Qumanity already has on record. ----

def _is_member_of_node_group(conn, viewer_user_id: int, node_id: int) -> bool:
    """True if the viewer is an APPROVED member of at least one unit node_id belongs to (as a
    plain member OR a founder) -- the authorization bar cascade_for_node() sets. Deliberately
    looser than _is_admin_of_node_group() (admin-only, used by every MUTATION in this module):
    this is read-only discovery, and the viewer calling it has, by construction, just linked this
    very node into one of their OWN units -- that shared unit alone is reason enough to also see
    the rest of what the tree already knows about this person (their own parents, siblings,
    spouse, children), the entire point of the feature."""
    node_group_ids = {r["group_id"] for r in conn.execute("SELECT group_id FROM family_group_nodes WHERE node_id = ?", (node_id,))}
    node_group_ids |= {r["id"] for r in conn.execute(
        "SELECT id FROM family_groups WHERE husband_node_id = ? OR wife_node_id = ?", (node_id, node_id)
    )}
    if not node_group_ids:
        return False
    viewer_group_ids = {r["group_id"] for r in conn.execute(
        "SELECT group_id FROM family_group_members WHERE user_id = ? AND status = 'approved'", (viewer_user_id,)
    )}
    return bool(node_group_ids & viewer_group_ids)


def cascade_for_node(conn, viewer_user_id: int, node_id: int):
    """Everything the tree already knows about node_id's OWN family: their parents (+ which unit
    that is), siblings (other child-members of that same birth unit), their own two grandparent
    units, their current spouse and unmarried children (if they've founded their own unit), and
    that unit's own child units. Read-only -- never creates, links, claims, or overwrites anything;
    purely a wider read than neighborhood_for_group() gives for a single unit, anchored on a PERSON
    instead of a unit, for exactly the moment Phase 2's Profile Card needs it (right after a
    successful Public-ID link).

    Bounded by construction, not a visited-set: this is five fixed relationship categories read
    directly off node_id's own rows (its birth unit, that unit's two parent units one generation up,
    its own founder unit(s), and that unit's unmarried children/child units one generation down) --
    there is no recursive walk here, so there's no cycle or unbounded-depth risk to guard against.
    Both parental lineages stay distinguishable throughout (grandparent_groups is tagged
    'paternal'/'maternal', never flattened into one list) -- see this module's docstring on why a
    unit can have two separate, unrelated parent units.

    Returns None (404-not-403, same convention as every other read in this module) if node_id
    doesn't exist or the viewer isn't authorized -- see _is_member_of_node_group()."""
    node = conn.execute("SELECT 1 FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not node or not _is_member_of_node_group(conn, viewer_user_id, node_id):
        return None

    kin = _kin(conn, viewer_user_id)  # one kinship walk for every person in this view (2026-12-02)
    birth_group_id = _find_parents_group_for_node(conn, node_id)
    parents, siblings, grandparent_groups = None, [], []
    if birth_group_id:
        birth_row = conn.execute(
            "SELECT husband_node_id, wife_node_id, husband_parent_group_id, wife_parent_group_id "
            "FROM family_groups WHERE id = ?", (birth_group_id,),
        ).fetchone()
        parents = {
            "father": _person_summary(conn, birth_row["husband_node_id"], viewer_user_id, kin),
            "mother": _person_summary(conn, birth_row["wife_node_id"], viewer_user_id, kin),
        }
        birth_founder_ids = {birth_row["husband_node_id"], birth_row["wife_node_id"]}
        sibling_ids = [
            r["node_id"] for r in conn.execute("SELECT node_id FROM family_group_nodes WHERE group_id = ?", (birth_group_id,))
            if r["node_id"] != node_id and r["node_id"] not in birth_founder_ids
        ]
        siblings = [_person_summary(conn, nid, viewer_user_id, kin) for nid in _sort_people_by_birth(conn, sibling_ids)]
        for side, parent_group_id in (("paternal", birth_row["husband_parent_group_id"]), ("maternal", birth_row["wife_parent_group_id"])):
            pg = _group_brief(conn, parent_group_id, viewer_user_id, kin)
            if pg:
                pg["side"] = side
                grandparent_groups.append(pg)

    own_group = conn.execute(
        "SELECT * FROM family_groups WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'",
        (node_id, node_id),
    ).fetchone()
    marital_group_id, spouse, children, child_groups = None, None, [], []
    if own_group:
        marital_group_id = own_group["id"]
        spouse_node_id = own_group["wife_node_id"] if own_group["husband_node_id"] == node_id else own_group["husband_node_id"]
        spouse = _person_summary(conn, spouse_node_id, viewer_user_id, kin)
        own_founder_ids = {own_group["husband_node_id"], own_group["wife_node_id"]}
        child_group_rows = conn.execute(
            "SELECT id FROM family_groups WHERE husband_parent_group_id = ? OR wife_parent_group_id = ?",
            (marital_group_id, marital_group_id),
        ).fetchall()
        married_child_ids = set()
        for r in child_group_rows:
            cg = conn.execute("SELECT husband_node_id, wife_node_id FROM family_groups WHERE id = ?", (r["id"],)).fetchone()
            married_child_ids |= {cg["husband_node_id"], cg["wife_node_id"]}
        child_ids = [
            r["node_id"] for r in conn.execute("SELECT node_id FROM family_group_nodes WHERE group_id = ?", (marital_group_id,))
            if r["node_id"] not in own_founder_ids and r["node_id"] not in married_child_ids
        ]
        children = [_person_summary(conn, nid, viewer_user_id, kin) for nid in _sort_people_by_birth(conn, child_ids)]
        child_groups = [_group_brief(conn, r["id"], viewer_user_id, kin) for r in child_group_rows]

    return {
        "node": _person_summary(conn, node_id, viewer_user_id, kin),
        "birth_group_id": birth_group_id, "parents": parents, "siblings": siblings,
        "grandparent_groups": grandparent_groups,
        "marital_group_id": marital_group_id, "spouse": spouse,
        "children": children, "child_groups": child_groups,
    }


# ---- Relationship-creation primitives, person-centric (Phase 1, 2026-11-01): the backend Phase 2's
# Profile Card "+ Add Sibling"/"+ Add Child"/"+ Add Spouse" buttons call -- each resolves which
# GROUP the action actually belongs to from an arbitrary person's node_id, then delegates to the
# existing group-centric primitive (add_child_to_group(), already shared by both Add Sibling and
# Add Child -- see its own docstring) or, for Add Spouse, the same founder-slot mechanics
# marry_timeline()'s non-join branch already uses, generalized off session-user to an arbitrary
# node. None of these bypass the admin check every other tree-growth mutation in this module
# enforces. ----

def add_sibling_to_node(conn, user_id: int, node_id: int, name: str, gender=None, is_deceased: bool = False,
                         action: str = "create", matched_node_id: int | None = None,
                         target_user_id: int | None = None) -> dict:
    """'+ Add Sibling' on node_id's Profile Card: a placeholder in node_id's OWN birth unit -- an
    uncle/aunt from the viewer's perspective if node_id is their parent, never a child of node_id.
    Raises ValueError (not a fabricated parent pair) if node_id has no identifiable birth unit yet
    -- e.g. a freshly-created placeholder nobody has linked any parents to.

    2026-11-18 (Phase 1 Item 1 -- the Profile Card silo fix): action ('create'|'join'|'notify',
    mirroring the Activation wizard's own search_suggestions()-driven resolution) lets this reuse
    an existing unclaimed placeholder (join, matched_node_id) or ask an existing Qumanity account
    for consent (notify, target_user_id) instead of ALWAYS minting a brand-new, disconnected
    placeholder -- see _resolve_relative_slot(). A 'join' whose matched person already has a
    DIFFERENT birth unit recorded is refused outright (not silently re-parented)."""
    if not conn.execute("SELECT 1 FROM family_nodes WHERE id = ?", (node_id,)).fetchone():
        raise LookupError("Person not found")
    birth_group_id = _find_parents_group_for_node(conn, node_id)
    if not birth_group_id:
        raise ValueError("This person's own parents aren't known yet — add their parents first")
    if not _is_admin_of_group(conn, user_id, birth_group_id):
        raise PermissionError("Only an admin of this group can grow the tree here")
    name = (name or "").strip()
    if not name:
        raise ValueError("A name is required")
    if gender is not None and gender not in VALID_NODE_GENDERS:
        raise ValueError("Unknown gender")
    results = {"joined_requests": [], "notified": [], "created_node_ids": [], "matched_existing": []}
    entry = {"name": name, "action": action, "is_deceased": is_deceased, "gender": gender,
             "matched_node_id": matched_node_id, "user_id": target_user_id}
    sibling_node_id = _resolve_relative_slot(conn, user_id, entry, results, "sibling")
    if action == "join":
        existing_birth_group = _find_parents_group_for_node(conn, sibling_node_id)
        if existing_birth_group and existing_birth_group != birth_group_id:
            raise ValueError("This person's parents are already recorded differently in the tree")
    _attach_child_node(conn, birth_group_id, sibling_node_id, user_id)
    _flush_pending_notifies(conn, results, user_id, birth_group_id)
    conn.commit()
    return _finalize_results({**results, "node_id": sibling_node_id, "name": name, "group_id": birth_group_id})


def add_child_to_node(conn, user_id: int, node_id: int, name: str, gender=None, is_deceased: bool = False,
                       group_id=None, action: str = "create", matched_node_id: int | None = None,
                       target_user_id: int | None = None) -> dict:
    """'+ Add Child' on node_id's Profile Card: a placeholder in node_id's OWN active marital unit
    -- a nephew/niece from the viewer's perspective if node_id is their sibling. Raises ValueError
    if node_id hasn't founded any unit yet (unmarried, or no spouse recorded) -- add a spouse
    first, same as marry_timeline() requires for the signed-in user themself.

    group_id (optional): disambiguates which unit when node_id is a founder of MORE than one
    active unit at once -- a real, architecturally-permitted state (2026-11-01, found while
    testing this very function): link_node_to_user() can re-point an unrelated viewer's OWN
    placeholder founder slot at this same real person without ever unifying it with their
    pre-existing marital unit elsewhere (see that function's own docstring -- "a deliberately
    separate, harder decision"), so the same node can legitimately be husband_node_id/wife_node_id
    of two different family_groups rows that were never reconciled into one marriage. Silently
    guessing which one the caller meant (e.g. "whichever was created most recently") risks adding
    a child to the WRONG one -- Phase 2's Profile Card always has a definite unit already in view
    (the neighborhood/group the card was opened from), so it passes that group_id explicitly
    instead. Without it, this still succeeds unambiguously whenever there's exactly one match.

    2026-11-18 (Phase 1 Item 1): action adds 'join'/'notify', same as add_sibling_to_node() -- see
    _resolve_relative_slot()."""
    if not conn.execute("SELECT 1 FROM family_nodes WHERE id = ?", (node_id,)).fetchone():
        raise LookupError("Person not found")
    own_groups = conn.execute(
        "SELECT id FROM family_groups WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'",
        (node_id, node_id),
    ).fetchall()
    if not own_groups:
        raise ValueError("This person doesn't have a spouse recorded yet — add a spouse first")
    if group_id is not None:
        if not any(g["id"] == group_id for g in own_groups):
            raise ValueError("That isn't one of this person's own active marital units")
        target_group_id = group_id
    elif len(own_groups) == 1:
        target_group_id = own_groups[0]["id"]
    else:
        raise ValueError(
            "This person has more than one family unit on record — specify which one with group_id"
        )
    if not _is_admin_of_group(conn, user_id, target_group_id):
        raise PermissionError("Only an admin of this group can grow the tree here")
    name = (name or "").strip()
    if not name:
        raise ValueError("A name is required")
    if gender is not None and gender not in VALID_NODE_GENDERS:
        raise ValueError("Unknown gender")
    results = {"joined_requests": [], "notified": [], "created_node_ids": [], "matched_existing": []}
    entry = {"name": name, "action": action, "is_deceased": is_deceased, "gender": gender,
             "matched_node_id": matched_node_id, "user_id": target_user_id}
    child_node_id = _resolve_relative_slot(conn, user_id, entry, results, "child")
    if action == "join":
        existing_birth_group = _find_parents_group_for_node(conn, child_node_id)
        if existing_birth_group and existing_birth_group != target_group_id:
            raise ValueError("This person's parents are already recorded differently in the tree")
    _attach_child_node(conn, target_group_id, child_node_id, user_id)
    _flush_pending_notifies(conn, results, user_id, target_group_id)
    conn.commit()
    return _finalize_results({**results, "node_id": child_node_id, "name": name, "group_id": target_group_id})


def add_spouse_to_node(conn, user_id: int, node_id: int, name: str, gender=None, is_deceased: bool = False,
                        action: str = "create", matched_node_id: int | None = None,
                        target_user_id: int | None = None) -> dict:
    """'+ Add Spouse' on node_id's Profile Card: resolves a placeholder founder and finds-or-
    creates the couple's own unit, generalizing marry_timeline()'s own non-join, non-session-user
    branch to an arbitrary node_id. Preserves node_id's own birth-unit link on whichever side
    column matches its gender. Raises ValueError if node_id already has an ACTIVE marriage
    recorded -- never a second, conflicting unit (the same check marry_timeline() runs for the
    session user).

    2026-11-18 (Phase 1 Item 1): action adds 'join'/'notify' -- see _resolve_relative_slot(). A
    'join' match (an existing unclaimed placeholder) that already has its OWN active marriage
    recorded elsewhere is refused -- never silently turned into a second spouse for them. 'join'
    otherwise composes for free with _find_or_create_couple_group()'s own existing "reuse a unit
    this node already founds" behavior (see that function's docstring) -- reusing an already-
    claimed match goes through 'notify' instead, same consent reasoning as add_sibling_to_node().

    Inherited limitation, not introduced here: _find_or_create_couple_group() treats "node_id is
    already a founder of SOME unit" as reason to reuse that unit outright, without checking whether
    its OTHER founder slot is even open -- correct for activate_timeline()'s one-birth-unit case,
    but it means a node_id with a DORMANT/separated/dissolved (not active) marriage to someone else
    entirely would silently reuse that old, already-fully-occupied unit instead of founding a new
    one for this second marriage, leaving the freshly created placeholder here unattached.
    marry_timeline() has this exact same gap for the session user today; fixing it (real multiple-
    marriage support) is a separate, larger data-model decision outside this sprint's scope -- see
    docs/family_tree/PHASE_1_BACKEND_REPAIR_REPORT.md."""
    node = conn.execute("SELECT gender FROM family_nodes WHERE id = ?", (node_id,)).fetchone()
    if not node:
        raise LookupError("Person not found")
    if not _is_admin_of_node_group(conn, user_id, node_id):
        raise PermissionError("Only an admin of a group this person belongs to can change this")
    if conn.execute(
        "SELECT 1 FROM family_groups WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'",
        (node_id, node_id),
    ).fetchone():
        raise ValueError("This person already has an active marriage recorded")
    name = (name or "").strip()
    if not name:
        raise ValueError("A name is required")
    if gender is not None and gender not in VALID_NODE_GENDERS:
        raise ValueError("Unknown gender")

    results = {"joined_requests": [], "notified": [], "created_node_ids": [], "matched_existing": []}
    entry = {"name": name, "action": action, "is_deceased": is_deceased, "gender": gender,
             "matched_node_id": matched_node_id, "user_id": target_user_id}
    spouse_node_id = _resolve_relative_slot(conn, user_id, entry, results, "spouse")
    if action == "join" and conn.execute(
        "SELECT 1 FROM family_groups WHERE (husband_node_id = ? OR wife_node_id = ?) AND marriage_status = 'active'",
        (spouse_node_id, spouse_node_id),
    ).fetchone():
        raise ValueError("This person already has an active marriage recorded elsewhere")

    node_gender = node["gender"]
    if node_gender == "female":
        husband_node_id, wife_node_id = spouse_node_id, node_id
    else:
        # Same named limitation as marry_timeline() -- see HANDOVER.md -- for 'male'/'both'/unknown.
        husband_node_id, wife_node_id = node_id, spouse_node_id

    husband_parent_group_id = _find_parents_group_for_node(conn, husband_node_id)
    wife_parent_group_id = _find_parents_group_for_node(conn, wife_node_id)
    group_id, created = _find_or_create_couple_group(
        conn, user_id, husband_node_id, wife_node_id,
        husband_parent_group_id=husband_parent_group_id, wife_parent_group_id=wife_parent_group_id,
    )
    _flush_pending_notifies(conn, results, user_id, group_id)
    conn.commit()
    return _finalize_results({**results, "node_id": spouse_node_id, "name": name, "group_id": group_id, "created_group": created})
