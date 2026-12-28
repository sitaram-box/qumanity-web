"""Personal timeline: Family / Friends / Business / two Custom group chats, private one-to-one chats,
friend-style requests, and the 12-digit public search code people use to find each other.

Every "present location stay" a user has ever had keeps its own Account ID forever (see
`account_ids`); the newest one is `is_current`. Each Account ID gets its own 12-digit search code,
generated once and never reused. The Public profile shows only the CURRENT one.
"""
from __future__ import annotations

import datetime as dt
import secrets

import account_core
import cycle_middleware
import notify_core
import safety_core
import minor_core

CATEGORIES = ("private", "family", "friends", "business", "custom")  # "private" has no groups of its own -- it's the 1:1 chat list
GROUP_CATEGORIES = ("family", "friends", "business", "custom")
# Family/Friends/Business are pre-defined only -- 2026-09-28: create_group() now only accepts
# 'custom' (the single "+" icon on the Personal timeline); a custom group can still be MOVED into
# any category afterwards (move_group()). Spouse-Family dropped from the defaults for now (kept in
# a comment, not deleted, since docs/personal_timeline_and_social.md ties it to a user's future
# relationship-status field once that's wired up here too).
# Family's own two defaults (Paternal, Maternal) were dropped 2026-11-25 -- ensure_defaults() no
# longer auto-creates any Family sub-group, matching Business's own "none unless admin" baseline.
DEFAULT_FRIENDS_GROUP = "All Friends"  # was "Friends"
ADMIN_BUSINESS_GROUP = "Qumanity Team"
MAX_MESSAGE_CHARS = 1000

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_ids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    account_id TEXT NOT NULL UNIQUE,
    search_code TEXT NOT NULL UNIQUE,
    present_location_json TEXT NOT NULL,
    is_current INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_account_ids_user ON account_ids(user_id);

CREATE TABLE IF NOT EXISTS personal_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    category TEXT NOT NULL,         -- family | friends | business | custom (see GROUP_CATEGORIES)
    name TEXT NOT NULL,
    business_name TEXT, business_sector TEXT, business_services TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_personal_groups_owner ON personal_groups(owner_user_id, category);
CREATE TABLE IF NOT EXISTS personal_group_members (
    group_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'approved',  -- invites land 'approved' only once accepted
    invited_by INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS personal_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_personal_messages ON personal_messages(group_id, id);

CREATE TABLE IF NOT EXISTS people_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_user_id INTEGER NOT NULL,
    to_user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,             -- message | group
    group_id INTEGER,               -- set when kind = group
    first_message TEXT,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | accepted | declined | waiting
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_people_requests_to ON people_requests(to_user_id, status);

CREATE TABLE IF NOT EXISTS private_chats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_lo INTEGER NOT NULL, user_hi INTEGER NOT NULL,
    name TEXT,                                    -- optional; falls back to the other person's name
    user_lo_status TEXT NOT NULL DEFAULT 'active', -- active | left -- both users are admins (2026-09-28)
    user_hi_status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    UNIQUE (user_lo, user_hi)
);
CREATE TABLE IF NOT EXISTS private_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_private_messages ON private_messages(chat_id, id);
"""


def ensure_tables(conn):
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(private_chats)")}
    for col, ddl in (("name", "TEXT"), ("user_lo_status", "TEXT NOT NULL DEFAULT 'active'"), ("user_hi_status", "TEXT NOT NULL DEFAULT 'active'")):
        if col not in cols:
            conn.execute(f"ALTER TABLE private_chats ADD COLUMN {col} {ddl}")
    conn.commit()


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _new_code(conn):
    for _ in range(200):
        code = f"{secrets.randbelow(10**12):012d}"
        if not conn.execute("SELECT 1 FROM account_ids WHERE search_code = ?", (code,)).fetchone():
            return code
    raise RuntimeError("Could not generate a unique 12-digit search code")


def backfill_account_ids(conn):
    """One row per user for their current Account ID, run once at startup for users who pre-date this table."""
    ensure_tables(conn)
    for u in conn.execute("SELECT id, account_id, present_location_json FROM users WHERE account_id IS NOT NULL"):
        if conn.execute("SELECT 1 FROM account_ids WHERE user_id = ? AND account_id = ?", (u["id"], u["account_id"])).fetchone():
            continue
        conn.execute(
            "INSERT INTO account_ids (user_id, account_id, search_code, present_location_json, is_current, created_at, cycle_id) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (u["id"], u["account_id"], _new_code(conn), u["present_location_json"], _now(), cycle_middleware.get_active_cycle_id(conn)),
        )
    conn.commit()


def record_new_account_id(conn, user_id, account_id, present_location):
    """Called when a user's present location changes and a fresh Account ID is minted (future 'move' flow).
    Every earlier Account ID is kept forever, just marked no-longer-current."""
    import json
    conn.execute("UPDATE account_ids SET is_current = 0 WHERE user_id = ?", (user_id,))
    conn.execute(
        "INSERT INTO account_ids (user_id, account_id, search_code, present_location_json, is_current, created_at, cycle_id) VALUES (?, ?, ?, ?, 1, ?, ?)",
        (user_id, account_id, _new_code(conn), json.dumps(present_location), _now(), cycle_middleware.get_active_cycle_id(conn)),
    )
    conn.commit()


def regenerate_account_id(conn, user_id, present_location: dict) -> str:
    """Regenerates a user's account_id for a new present_location, updates users.account_id +
    users.present_location_json, and records the change in account_ids (record_new_account_id
    marks every prior row is_current=0 and inserts the new one as is_current=1). Returns the new
    account_id. The one place both the dedicated 'request a new Account ID' flow
    (decide_account_request) and the generic profile-change-request queue
    (app.py's api_admin_profile_decide) regenerate an account_id -- so present_location can
    never change without account_id changing with it again."""
    import json
    import id_generator
    u = conn.execute("SELECT name, gender, dob, tob FROM users WHERE id = ?", (user_id,)).fetchone()
    zodiac = conn.execute("SELECT sun_element FROM user_zodiac WHERE user_id = ?", (user_id,)).fetchone()
    dob = dt.date.fromisoformat(u["dob"])
    tob = dt.time.fromisoformat(u["tob"])
    new_account_id = id_generator.generate_account_id(conn, u["name"], u["gender"], dob, tob, zodiac["sun_element"], present_location)
    record_new_account_id(conn, user_id, new_account_id, present_location)
    conn.execute("UPDATE users SET account_id = ?, present_location_json = ? WHERE id = ?",
                 (new_account_id, json.dumps(present_location), user_id))
    conn.commit()
    _note_village_members((present_location.get("village") or {}).get("id"), conn)

    # Qmail (2026-10-18): the one choke point both account_id-change paths funnel through, so
    # Qmail addressing can never develop the same two-path divergence bug that was just fixed for
    # account_id itself. A no-op for a user who has never activated Qmail.
    qmail_user = conn.execute("SELECT qmail_username FROM users WHERE id = ?", (user_id,)).fetchone()
    if qmail_user and qmail_user["qmail_username"]:
        import qmail_core
        full_address = qmail_core.build_full_address(qmail_user["qmail_username"], new_account_id)
        forward_until = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=qmail_core.FORWARD_WINDOW_DAYS)).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE qmail_addresses SET is_current = 0, forward_until = ? WHERE user_id = ? AND is_current = 1",
            (forward_until, user_id),
        )
        conn.execute(
            "INSERT INTO qmail_addresses (user_id, account_id, full_address, is_current, created_at) VALUES (?, ?, ?, 1, ?)",
            (user_id, new_account_id, full_address, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
        )
        conn.commit()

    return new_account_id


def connected_user_ids(conn, user_id) -> set:
    """Every person this user is connected to: every Personal Group (any category, approved
    membership, both directions -- groups they own and groups they've been approved into) plus
    every private chat where their own side hasn't been left. No existing function already
    returns this flat a list across every connection type (my_groups returns per-category groups
    with member counts, my_chats only covers 1:1 chats) -- built fresh here for Qmail's smart "To"
    field (app.py's /api/qmail/resolve-username), which must never suggest a disconnected user."""
    ids = set()

    for r in conn.execute(
        """SELECT pgm.user_id FROM personal_groups pg
           JOIN personal_group_members pgm ON pgm.group_id = pg.id
           WHERE pg.owner_user_id = ? AND pgm.status = 'approved'""", (user_id,)):
        ids.add(r["user_id"])

    for r in conn.execute(
        """SELECT pg.owner_user_id AS other_id FROM personal_group_members pgm
           JOIN personal_groups pg ON pg.id = pgm.group_id
           WHERE pgm.user_id = ? AND pgm.status = 'approved'""", (user_id,)):
        ids.add(r["other_id"])

    for r in conn.execute(
        """SELECT pgm2.user_id AS other_id FROM personal_group_members pgm
           JOIN personal_group_members pgm2 ON pgm2.group_id = pgm.group_id
           WHERE pgm.user_id = ? AND pgm.status = 'approved' AND pgm2.status = 'approved'""", (user_id,)):
        ids.add(r["other_id"])

    for r in conn.execute(
        """SELECT CASE WHEN user_lo = ? THEN user_hi ELSE user_lo END AS other_id,
                  CASE WHEN user_lo = ? THEN user_lo_status ELSE user_hi_status END AS my_status
           FROM private_chats WHERE user_lo = ? OR user_hi = ?""",
        (user_id, user_id, user_id, user_id)):
        if r["my_status"] == "active":
            ids.add(r["other_id"])

    ids.discard(user_id)
    return ids


def my_account_history(conn, user_id):
    return [dict(r) for r in conn.execute(
        "SELECT id, account_id, search_code, present_location_json, is_current, created_at FROM account_ids WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,))]


def my_search_code(conn, user_id):
    row = conn.execute("SELECT search_code FROM account_ids WHERE user_id = ? AND is_current = 1", (user_id,)).fetchone()
    return row["search_code"] if row else None


# ---- The ONE Public ID (2026-12-02, Public ID unification -- Family Tree overhaul Step 1) ----
# users.public_id_12 (migrations/050) is the canonical, permanent 12-digit Public ID: the number
# printed on the Q-Card, shown in the dashboard header, and accepted by every "enter a Public ID"
# box. account_ids.search_code (above -- rotates on every present-location change) is no longer
# shown anywhere; it is still ACCEPTED as a lookup fallback until LEGACY_SEARCH_CODE_FALLBACK_UNTIL,
# so a search code someone already copied or shared before this switch keeps working for 60 days.
# After that date the fallback switches itself off -- no deploy or migration needed.
LEGACY_SEARCH_CODE_FALLBACK_UNTIL = dt.date(2027, 1, 31)  # 2026-12-02 + 60 days


def my_public_id(conn, user_id):
    row = conn.execute("SELECT public_id_12 FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["public_id_12"] if row else None


def normalize_public_id(raw):
    """The 12 digits of a typed/pasted Public ID, or None. Spaces and dashes are allowed
    ("4060 2408 5969", "4060-2408-5969"); any other character means it isn't a Public ID."""
    import re
    text = str(raw or "").strip()
    if not text or re.search(r"[^\d\s-]", text):
        return None
    digits = re.sub(r"\D", "", text)
    return digits if len(digits) == 12 else None


def resolve_public_id(conn, raw, today=None):
    """user_id for a Public ID, or None. users.public_id_12 first; then, only until
    LEGACY_SEARCH_CODE_FALLBACK_UNTIL, the user's CURRENT account_ids.search_code (same is_current=1
    rule every lookup used before the switch). `today` is for tests only. Never says which of the
    two matched, and never distinguishes "malformed" from "not found" -- both are None."""
    code = normalize_public_id(raw)
    if not code:
        return None
    row = conn.execute("SELECT id FROM users WHERE public_id_12 = ?", (code,)).fetchone()
    if row:
        return row["id"]
    if (today or dt.date.today()) <= LEGACY_SEARCH_CODE_FALLBACK_UNTIL:
        row = conn.execute(
            "SELECT user_id FROM account_ids WHERE search_code = ? AND is_current = 1", (code,)
        ).fetchone()
        if row:
            return row["user_id"]
    return None


# ---- Identity masking: for an account with users.hide_identity set (the Founder's own, as of
# 2026-10-04), a stranger never sees the real name or any location finer than State -- only Gender,
# Age-Category and Zodiac Sun-Element, plus their Account ID as the thing to actually contact them
# by. Their own Family group members, and their own authored Collective Board posts, are exempt --
# see is_family_member() and board_core.py (board posts were never routed through this module, so
# they're unaffected by design, not by an explicit carve-out here). ----

def _is_hidden(conn, user_id) -> bool:
    row = conn.execute("SELECT hide_identity FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row and row["hide_identity"])


def is_family_member(conn, owner_user_id, viewer_user_id) -> bool:
    """True if viewer_user_id belongs to one of owner_user_id's OWN "family" category groups --
    the one relationship that still sees a hidden-identity account's real name."""
    if viewer_user_id == owner_user_id:
        return True
    row = conn.execute(
        """SELECT 1 FROM personal_group_members m
           JOIN personal_groups g ON g.id = m.group_id
           WHERE g.owner_user_id = ? AND g.category = 'family' AND m.user_id = ? AND m.status = 'approved'""",
        (owner_user_id, viewer_user_id),
    ).fetchone()
    return bool(row)


def _capped_location(location_json: str) -> dict:
    import json
    loc = json.loads(location_json)
    return {k: loc[k] for k in ("continent", "country", "zone", "state") if k in loc}


def display_identity(conn, user_id, viewer_user_id=None) -> dict:
    """{name, place, hidden, gender, age_category, sun_element} for showing someone else's
    identity to `viewer_user_id` (None = no viewer / not logged in, treated as a stranger).
    When the target isn't hidden, or the viewer is their own Family, this is just their real
    name + present village/country. When hidden and the viewer doesn't qualify: name is replaced
    by their Account ID, place is capped at State, and age_category/sun_element are filled in
    (gender was already shown everywhere this is used) -- the exact fields the Founder's own
    privacy request asked to keep visible.

    `gender`, `dob`, `present_location_json` and `has_picture` are always included too (additive,
    2026-10-25) -- member_display_row() builds the Member List modal's richer row (age group, full
    present location) off these rather than re-querying `users`, while every pre-existing caller
    here just ignores the extra keys."""
    import json
    u = conn.execute(
        "SELECT id, name, gender, present_location_json, account_id, hide_identity, dob, "
        "profile_picture IS NOT NULL AS has_picture FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if not u:
        return None
    hidden = bool(u["hide_identity"]) and not is_family_member(conn, user_id, viewer_user_id)
    extra = {"gender": u["gender"], "dob": u["dob"], "present_location_json": u["present_location_json"],
             "has_picture": bool(u["has_picture"])}
    loc = json.loads(u["present_location_json"])
    if not hidden:
        village = (loc.get("village") or {}).get("name") or (loc.get("country") or {}).get("name")
        return {"name": u["name"], "place": village, "hidden": False, **extra}
    capped = _capped_location(u["present_location_json"])
    place = (capped.get("state") or capped.get("country") or capped.get("continent") or {}).get("name") or "Earth"
    import id_generator
    age_category = {"A1": "Balak", "A2": "Yuvak", "A3": "Varishth", "A4": "Vridh"}[id_generator.age_code(dt.date.fromisoformat(u["dob"]))]
    z = conn.execute("SELECT sun_element FROM user_zodiac WHERE user_id = ?", (user_id,)).fetchone()
    return {
        "name": u["account_id"], "place": place, "hidden": True,
        "age_category": age_category, "sun_element": z["sun_element"] if z else None, **extra,
    }


def _age_group(dob_str: str) -> str:
    """Child (0-12) / Teen (13-19) / Adult (20-59) / Senior (60+) -- the plain-English age-range
    label for a Member List row. Deliberately separate from id_generator.age_code()'s A1-A4
    Private ID scheme and display_identity()'s Balak/Yuvak/Varishth/Vridh age_category -- those serve
    ID generation and the hidden-identity reveal respectively; this one is purely for display, and
    like age_category it's never masked by hide_identity -- only name and exact location are."""
    dob = dt.date.fromisoformat(dob_str)
    today = dt.date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age <= 12:
        return "Child (0-12)"
    if age <= 19:
        return "Teen (13-19)"
    if age <= 59:
        return "Adult (20-59)"
    return "Senior (60+)"


def _full_present_location(location_json: str) -> str:
    """'Village, District, State' (or however many of those tiers a member's location actually
    carries -- e.g. a non-Indian member only has continent/country) for a Member List row. Never
    used for a hide_identity member -- display_identity()'s own State-capped `place` covers that."""
    import json
    loc = json.loads(location_json or "{}")
    parts = [p for p in ((loc.get(tier) or {}).get("name") for tier in ("village", "district", "state")) if p]
    if not parts:
        for tier in ("country", "continent"):
            name = (loc.get(tier) or {}).get("name")
            if name:
                parts = [name]
                break
    return ", ".join(parts) or "Unknown"


def member_display_row(conn, user_id, viewer_user_id, is_admin) -> dict:
    """The one row shape both the personal-group and Family Group Member List modals render:
    avatar, name, gender, age group, present location and role. Name and location are masked for
    a hide_identity member exactly like display_identity() masks them everywhere else a stranger
    might see this member (State-capped place, Account ID instead of name); gender and age group
    are never masked, matching display_identity()'s own age_category precedent.

    `role` (2026-11-16): 'admin' | 'member' -- a straight mirror of `is_admin`, which the caller is
    responsible for computing authoritatively for the group/context at hand (for a Family Group,
    that's family_core._is_admin_of_group(), never the raw family_group_members.is_admin column
    alone -- see group_members_for()). This used to also carry a third 'founder' value whenever the
    caller passed is_founder=True, reserved for an actual husband/wife regardless of whether they
    held admin rights over THAT SPECIFIC unit -- retired (2026-11-16) because it rendered the same
    "Founder" badge for a unit's founder even in a different unit where they're merely a plain
    child or in-law member. `claimed` is always True here (an unclaimed Family Tree placeholder has
    no account and never reaches this function -- see family_core._unclaimed_member_row())."""
    identity = display_identity(conn, user_id, viewer_user_id)
    if not identity:
        return None
    place = identity["place"] if identity["hidden"] else _full_present_location(identity["present_location_json"])
    return {
        "user_id": user_id, "name": identity["name"], "gender": identity["gender"],
        "age_group": _age_group(identity["dob"]), "present_location": place,
        "profile_picture_url": _picture_url(user_id, identity["has_picture"]),
        "is_admin": bool(is_admin), "role": "admin" if is_admin else "member",
        "you": user_id == viewer_user_id, "claimed": True,
    }


def find_person(conn, query, viewer_user_id=None):
    """Search by 12-digit Public ID, a readable Account ID string, or (2026-10-27) a NAME --
    tried in that order, falling through to the next only when the one before found nothing.
    Returns a public-safe profile or None. Never returns the private (9-digit) ID, email or phone
    -- matches the village-member-list privacy scoping. A hide_identity account (see
    display_identity()) never gives up its real name or village/tehsil/district here, no matter
    who's searching -- the Account ID itself becomes the "name".

    The name match returns the single best (shortest-name) candidate, not a list -- this function
    has always returned one profile or None, and a full multi-result name search already exists
    (family_core.search_suggestions()) for the case that actually needs a list; this is just
    "start a private chat by typing a name," which only ever shows one profile card."""
    query = (query or "").strip()
    if not query:
        return None
    if normalize_public_id(query):
        # 2026-12-02: the permanent users.public_id_12, with the 60-day search_code fallback --
        # see resolve_public_id(). Spaced/dashed input ("4060 2408 5969") now works here too.
        public_user_id = resolve_public_id(conn, query)
        row = conn.execute(
            "SELECT user_id, account_id FROM account_ids WHERE user_id = ? AND is_current = 1", (public_user_id,)
        ).fetchone() if public_user_id else None
    else:
        row = conn.execute(
            "SELECT user_id, account_id FROM account_ids WHERE account_id = ? AND is_current = 1", (query.upper(),)
        ).fetchone()
        if not row:
            candidates = conn.execute(
                """SELECT id, hide_identity FROM users WHERE name LIKE ? COLLATE NOCASE AND id != ? AND is_demo = 0 AND is_removed = 0
                   ORDER BY LENGTH(name)""",
                (f"%{query}%", viewer_user_id or 0),
            ).fetchall()
            # A private (hide_identity) member is never found by their real name -- only by exact
            # Public ID -- unless the searcher is already their family; otherwise a name search
            # would tie that real name to their Account ID. Same rule as family_core.search_suggestions().
            name_row = next((r for r in candidates
                             if not r["hide_identity"] or is_family_member(conn, r["id"], viewer_user_id)), None)
            if name_row:
                row = conn.execute(
                    "SELECT user_id, account_id FROM account_ids WHERE user_id = ? AND is_current = 1", (name_row["id"],)
                ).fetchone()
    if not row:
        return None
    u = conn.execute("SELECT id, gender, profile_picture IS NOT NULL AS has_picture FROM users WHERE id = ?", (row["user_id"],)).fetchone()
    if not u:
        return None
    identity = display_identity(conn, u["id"], viewer_user_id)
    # 2026-10-26 (phone app profile card): age_group is never masked (same as member_display_row);
    # `hidden` lets a client show "private until you are family" instead of the Account ID that
    # stands in for a hidden member's name here; `location` is village + state, or state only when
    # hidden (identity["place"] is already capped). A hidden member's photo is withheld too.
    import json
    if identity["hidden"]:
        location = identity["place"]
    else:
        state = (json.loads(identity.get("present_location_json") or "{}").get("state") or {}).get("name")
        location = ", ".join(dict.fromkeys(x for x in (identity["place"], state) if x))  # no "Delhi, Delhi"
    result = {
        "user_id": u["id"], "name": identity["name"], "gender": u["gender"], "place": identity["place"],
        "account_id": row["account_id"],
        "public_id": my_public_id(conn, u["id"]),
        "profile_picture_url": f"/api/users/{u['id']}/profile-picture" if u["has_picture"] and not identity["hidden"] else None,
        "age_group": _age_group(identity["dob"]) if identity.get("dob") else None,
        "location": location,
        "hidden": bool(identity["hidden"]),
        # 2026-10-27: lets the private-chat search bar skip the message-request-and-wait step for
        # someone already mutually connected -- see _shares_approved_group()/open_chat_with().
        "can_open_chat": viewer_user_id is not None and _shares_approved_group(conn, viewer_user_id, u["id"]),
    }
    if identity["hidden"]:
        result["age_category"] = identity["age_category"]
        result["sun_element"] = identity["sun_element"]
    return result


# ---- Personal groups: Private (1:1, no groups) / Family / Friends / Business / Custom ----
# Family starts with none (2026-11-25 -- the old Paternal/Maternal defaults were dropped), Friends
# with 1 ("All Friends"), Business with none (except "Qumanity Team" for the Founder/admin). New
# groups are always Custom (create_group()); move_group() re-files a Custom group into
# Family/Friends/Business afterwards.

def migrate_group_defaults(conn):
    """One-time, conservative cleanup for accounts created before the 2026-09-28 default change:
    renames an untouched default "Friends" group to "All Friends", and drops an untouched, empty
    default "Spouse-Family" group. Never touches a group a user has renamed, added members to, or
    exchanged messages in -- this only removes/renames rows nobody has actually used.

    2026-11-28: extended with the same conservative drop for "Paternal"/"Maternal" (family) and
    "All Friends" (friends) -- auto-creating these was already removed from ensure_defaults()
    below (Paternal/Maternal on 2026-11-25, All Friends here), but that only stops NEW rows; every
    account created before each respective fix still has the old row sitting in personal_groups,
    which is exactly what kept showing up in the Personal tab's chat list. Runs automatically on
    every app boot via ensure_database_ready() -- no separate script or Admin Panel button needed,
    and (unlike a Railway-console script) takes effect on the very next deploy."""
    conn.execute("UPDATE personal_groups SET name = ? WHERE category = 'friends' AND name = 'Friends'", (DEFAULT_FRIENDS_GROUP,))
    untouched = conn.execute(
        """SELECT id FROM personal_groups
           WHERE (
               (category = 'family' AND name IN ('Spouse-Family', 'Paternal', 'Maternal'))
               OR (category = 'friends' AND name = ?)
           )
           AND id NOT IN (SELECT DISTINCT group_id FROM personal_messages)
           AND id NOT IN (SELECT DISTINCT group_id FROM personal_group_members)""",
        (DEFAULT_FRIENDS_GROUP,),
    ).fetchall()
    for row in untouched:
        conn.execute("DELETE FROM personal_groups WHERE id = ?", (row["id"],))
    conn.commit()


def ensure_defaults(conn, owner_user_id, is_admin=False):
    """Creates the standard starter groups the first time this user's Personal tab is opened. Safe to
    call every time -- does nothing once they already exist. Family gets no default sub-groups
    (2026-11-25); Friends gets none either as of 2026-11-28 (same reasoning: a user adds their own
    Custom groups and moves them into Family/Friends if they want, rather than starting with a
    group nobody asked for)."""
    have = {r["category"] for r in conn.execute("SELECT DISTINCT category FROM personal_groups WHERE owner_user_id=?", (owner_user_id,))}
    if is_admin and "business" not in have:
        _insert_group(conn, owner_user_id, "business", ADMIN_BUSINESS_GROUP)
    conn.commit()


def _insert_group(conn, owner_user_id, category, name, business_name=None, business_sector=None, business_services=None):
    conn.execute(
        "INSERT INTO personal_groups (owner_user_id, category, name, business_name, business_sector, business_services, created_at, cycle_id) VALUES (?,?,?,?,?,?,?,?)",
        (owner_user_id, category, name, business_name, business_sector, business_services, _now(), cycle_middleware.get_active_cycle_id(conn)),
    )
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def create_group(conn, owner_user_id, category, name, description=None):
    """A brand-new group is always Custom (the single "+" icon on the Personal timeline,
    2026-09-28) -- Family/Friends/Business are pre-defined or auto-created, never created directly.
    Move it afterwards with move_group() once it exists."""
    if category != "custom":
        raise ValueError("New groups are created as Custom, then moved into Family / Friends / Business if you like")
    name = (name or "").strip()
    if not 2 <= len(name) <= 60:
        raise ValueError("Give the group a name (2-60 characters)")
    gid = _insert_group(conn, owner_user_id, "custom", name)
    conn.commit()
    return gid


def move_group(conn, owner_user_id, group_id, category):
    """Re-file one of the owner's own groups into a different category (e.g. a brand-new group moved into Family)."""
    if category not in GROUP_CATEGORIES:
        raise ValueError("Unknown group category")
    g = group_by_id(conn, group_id)
    if g["owner_user_id"] != owner_user_id:
        raise PermissionError("Only the group's owner can move it")
    conn.execute("UPDATE personal_groups SET category=? WHERE id=?", (category, group_id))
    conn.commit()


def my_groups(conn, user_id, is_admin=False):
    """{"family": {...}, "friends": {...}, "business": {...}, "custom": {...}}, each with the groups the
    user owns in that category plus every group of that category someone else has approved them into."""
    ensure_defaults(conn, user_id, is_admin)
    out = {}
    for cat in GROUP_CATEGORIES:
        owned = []
        for g in conn.execute("SELECT * FROM personal_groups WHERE owner_user_id=? AND category=? ORDER BY id", (user_id, cat)):
            n = conn.execute("SELECT COUNT(*) FROM personal_group_members WHERE group_id=? AND status='approved'", (g["id"],)).fetchone()[0]
            owned.append({"id": g["id"], "category": cat, "name": g["name"], "mine": True, "members": n + 1,
                         "business_name": g["business_name"], "business_sector": g["business_sector"], "business_services": g["business_services"]})
        joined = [dict(r, mine=False) for r in conn.execute(
            """SELECT pg.id, pg.category, pg.name, u.name AS owner_name,
                      (SELECT COUNT(*) FROM personal_group_members m2 WHERE m2.group_id = pg.id AND m2.status = 'approved') + 1 AS members
               FROM personal_group_members pm JOIN personal_groups pg ON pg.id = pm.group_id JOIN users u ON u.id = pg.owner_user_id
               WHERE pm.user_id = ? AND pm.status = 'approved' AND pg.category = ?""", (user_id, cat))]
        out[cat] = {"owned": owned, "joined": joined}
    return out


def set_business_profile(conn, owner_user_id, group_id, name, sector, services):
    g = group_by_id(conn, group_id)
    if g["owner_user_id"] != owner_user_id or g["category"] != "business":
        raise PermissionError("Not your business group")
    conn.execute("UPDATE personal_groups SET business_name=?, business_sector=?, business_services=? WHERE id=?",
                 ((name or "").strip()[:120], (sector or "").strip()[:120], (services or "").strip()[:500], group_id))
    conn.commit()


def rename_group(conn, owner_user_id, group_id, name):
    g = group_by_id(conn, group_id)
    if g["owner_user_id"] != owner_user_id:
        raise PermissionError("Not your group")
    name = (name or "").strip()
    if not 2 <= len(name) <= 60:
        raise ValueError("Give the group a name (2-60 characters)")
    conn.execute("UPDATE personal_groups SET name=? WHERE id=?", (name, group_id))
    conn.commit()


def group_by_id(conn, group_id):
    row = conn.execute("SELECT * FROM personal_groups WHERE id = ?", (group_id,)).fetchone()
    if not row:
        raise LookupError("Group not found")
    return row


def _is_member(conn, group, user_id):
    if group["owner_user_id"] == user_id:
        return True
    return bool(conn.execute("SELECT 1 FROM personal_group_members WHERE group_id = ? AND user_id = ? AND status = 'approved'", (group["id"], user_id)).fetchone())


def _picture_url(user_id, has_picture) -> str:
    return f"/api/users/{user_id}/profile-picture" if has_picture else None


def group_messages(conn, user_id, group_id):
    import reactions_core
    g = group_by_id(conn, group_id)
    if not _is_member(conn, g, user_id):
        raise PermissionError("You are not a member of this group")
    rows = list(reversed(conn.execute(
        "SELECT m.id, m.text, m.created_at, m.user_id, u.name, u.gender, u.account_id, "
        "u.profile_picture IS NOT NULL AS has_picture FROM personal_messages m JOIN users u ON u.id = m.user_id "
        "WHERE m.group_id = ? ORDER BY m.id DESC LIMIT 200", (group_id,)).fetchall()))
    blocked = safety_core.blocked_ids(conn, user_id)   # P0-2: a blocked member's lines are left out
    if blocked:
        rows = [r for r in rows if r["user_id"] not in blocked]
    # A personal group has exactly one admin -- its owner -- not the multi-admin model
    # family_groups uses; is_admin here is just "is this the owner", for a consistent member-dict
    # shape across both kinds of group list (see member_display_row()).
    members = [member_display_row(conn, u2["id"], user_id, u2["id"] == g["owner_user_id"])
               for u2 in conn.execute(
        """SELECT user_id AS id FROM personal_group_members WHERE group_id = ? AND status = 'approved'
           UNION SELECT ? AS id""", (group_id, g["owner_user_id"]))]
    reactions = reactions_core.counts_for(conn, "personal", [r["id"] for r in rows], user_id)
    return {"id": g["id"], "category": g["category"], "name": g["name"], "is_owner": g["owner_user_id"] == user_id, "members": members,
            "business": {"name": g["business_name"], "sector": g["business_sector"], "services": g["business_services"]} if g["category"] == "business" else None,
            "messages": [{"id": r["id"], "who": r["name"], "user_id": r["user_id"], "gender": r["gender"],
                         "profile_picture_url": _picture_url(r["user_id"], r["has_picture"]),
                         "account_id": r["account_id"], "mine": r["user_id"] == user_id,
                         "text": r["text"], "at": r["created_at"], "reactions": reactions[r["id"]]} for r in rows]}


def send_group_message(conn, user_id, group_id, text):
    g = group_by_id(conn, group_id)
    if not _is_member(conn, g, user_id):
        raise PermissionError("You are not a member of this group")
    text = (text or "").strip()
    if not text or len(text) > MAX_MESSAGE_CHARS:
        raise ValueError(f"Write a message (up to {MAX_MESSAGE_CHARS} characters)")
    conn.execute("INSERT INTO personal_messages (group_id, user_id, text, created_at, cycle_id) VALUES (?, ?, ?, ?, ?)",
                (group_id, user_id, text, _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()


# ---- Requests: a one-time message, or an invite into one of the sender's groups ----

def send_message_request(conn, from_user_id, to_user_id, text):
    if from_user_id == to_user_id:
        raise ValueError("You can't message yourself")
    if existing_chat(conn, from_user_id, to_user_id):
        raise ValueError("You already have a private chat with this person")
    if conn.execute("SELECT 1 FROM people_requests WHERE from_user_id=? AND to_user_id=? AND kind='message' AND status='pending'",
                     (from_user_id, to_user_id)).fetchone():
        raise ValueError("You already have a message request waiting with this person")
    text = (text or "").strip()
    if not text or len(text) > MAX_MESSAGE_CHARS:
        raise ValueError(f"Write your message (up to {MAX_MESSAGE_CHARS} characters)")
    minor_core.require_contact(conn, from_user_id, to_user_id)   # members under 18 (M7)
    if safety_core.has_blocked(conn, to_user_id, from_user_id):
        return   # P0-2: they blocked the sender. Dropped quietly, so a block can't be detected.
    conn.execute("INSERT INTO people_requests (from_user_id, to_user_id, kind, first_message, created_at, cycle_id) VALUES (?, ?, 'message', ?, ?, ?)",
                 (from_user_id, to_user_id, text, _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()


def send_group_invite(conn, owner_user_id, group_id, to_user_id):
    g = group_by_id(conn, group_id)
    if g["owner_user_id"] != owner_user_id:
        raise PermissionError("Only the group's owner can invite members")
    if owner_user_id == to_user_id:
        raise ValueError("You can't invite yourself")
    if _is_member(conn, g, to_user_id):
        raise ValueError("They are already a member of this group")
    if conn.execute("SELECT 1 FROM people_requests WHERE from_user_id=? AND to_user_id=? AND group_id=? AND kind='group' AND status='pending'",
                     (owner_user_id, to_user_id, g["id"])).fetchone():
        raise ValueError("An invitation is already waiting for them")
    minor_core.require_contact(conn, owner_user_id, to_user_id)
    if safety_core.has_blocked(conn, to_user_id, owner_user_id):
        return   # P0-2: dropped quietly, as for a message request
    conn.execute("INSERT INTO people_requests (from_user_id, to_user_id, kind, group_id, created_at, cycle_id) VALUES (?, ?, 'group', ?, ?, ?)",
                 (owner_user_id, to_user_id, g["id"], _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()


_INBOX_COLUMNS = """r.id, r.kind, r.group_id, r.first_message, r.created_at, r.status, r.decided_at,
                  r.from_user_id, u.name AS from_name,
                  pg.name AS group_name, pg.category AS group_category, pc.name AS chat_name,
                  fg.name AS family_group_name"""
# r.group_id is overloaded: a personal_groups.id for kind='group', a private_chats.id for
# kind='rejoin' (see request_rejoin()) -- each JOIN is gated by kind so the two id spaces (both
# autoincrement from 1) can never cross-match into the wrong row.
_INBOX_JOINS = """FROM people_requests r JOIN users u ON u.id = r.from_user_id
           LEFT JOIN personal_groups pg ON pg.id = r.group_id AND r.kind = 'group'
           LEFT JOIN private_chats pc ON pc.id = r.group_id AND r.kind = 'rejoin'
           LEFT JOIN family_groups fg ON fg.id = r.group_id
             AND r.kind IN ('family_group_join', 'family_group_invite', 'family_relation_invite')"""


def _inbox_row_to_item(conn, r, viewer_user_id) -> dict:
    item = dict(r)
    if _is_hidden(conn, r["from_user_id"]) and not is_family_member(conn, r["from_user_id"], viewer_user_id):
        identity = display_identity(conn, r["from_user_id"], viewer_user_id)
        item["from_name"] = identity["name"]
    # first_message is overloaded for kind='family_relation_invite' to carry the relationship the
    # sender recorded for this slot (e.g. 'father', 'spouse') -- see family_core.notify_to_
    # activate()'s own docstring. Surfaced under its own, unambiguous key rather than making every
    # inbox consumer know about that reuse; first_message itself is left untouched for 'message'.
    item["relationship"] = r["first_message"] if r["kind"] == "family_relation_invite" else None
    return item


def inbox(conn, user_id):
    rows = conn.execute(
        f"""SELECT {_INBOX_COLUMNS} {_INBOX_JOINS}
           WHERE r.to_user_id = ? AND r.status IN ('pending', 'waiting') ORDER BY r.id DESC""", (user_id,)).fetchall()
    blocked = safety_core.blocked_ids(conn, user_id)
    return [_inbox_row_to_item(conn, r, user_id) for r in rows
            if not (r["from_user_id"] in blocked and r["kind"] in ("message", "group", "rejoin"))]


def inbox_history(conn, user_id, limit: int = 100):
    """Past requests (accepted/declined) sent TO user_id, newest-decided first -- the phone app's
    Notifications screen's own 'Earlier' section (2026-11-16), so an answered request doesn't just
    disappear the way inbox() above (pending/waiting only) always made it. Same row shape as
    inbox(), plus decided_at; capped at `limit` since this can only grow over an account's
    lifetime and nothing here needs more than a recent scrollback."""
    rows = conn.execute(
        f"""SELECT {_INBOX_COLUMNS} {_INBOX_JOINS}
           WHERE r.to_user_id = ? AND r.status IN ('accepted', 'declined')
           ORDER BY r.decided_at DESC LIMIT ?""", (user_id, limit)).fetchall()
    return [_inbox_row_to_item(conn, r, user_id) for r in rows]


def existing_chat(conn, a, b):
    lo, hi = sorted((a, b))
    return conn.execute("SELECT id FROM private_chats WHERE user_lo = ? AND user_hi = ?", (lo, hi)).fetchone()


def _open_chat(conn, a, b):
    row = existing_chat(conn, a, b)
    if row:
        return row["id"]
    lo, hi = sorted((a, b))
    cur = conn.execute("INSERT INTO private_chats (user_lo, user_hi, created_at, cycle_id) VALUES (?, ?, ?, ?)",
                      (lo, hi, _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()
    return cur.lastrowid


def _shares_approved_group(conn, a, b) -> bool:
    """True if a and b are both APPROVED members of the same group, personal or family -- the bar
    for skipping the message-request-and-wait step and opening a private chat with someone
    directly (2026-10-27, find_person()'s `can_open_chat`/open_chat_with()). Deliberately broader
    than is_family_member() (which only looks at a personal 'family'-category group, the one
    relationship that still sees a hidden identity's real name) -- this is about chat access, not
    identity masking, so ANY shared group -- Friends, Business, a Family Tree unit -- counts."""
    # A personal group's OWNER isn't a personal_group_members row (group_messages() adds them with
    # its own UNION), so each side's personal groups = approved memberships + groups they own --
    # otherwise an owner never "shares" their own Friends/Business group with its members.
    personal = """SELECT group_id FROM personal_group_members WHERE user_id = ? AND status = 'approved'
                   UNION SELECT id FROM personal_groups WHERE owner_user_id = ?"""
    return bool(conn.execute(
        f"""SELECT 1 FROM ({personal}) g1 JOIN ({personal}) g2 ON g1.group_id = g2.group_id
           UNION
           SELECT 1 FROM family_group_members m1 JOIN family_group_members m2
             ON m1.group_id = m2.group_id AND m1.status = 'approved' AND m2.status = 'approved'
           WHERE m1.user_id = ? AND m2.user_id = ?""",
        (a, a, b, b, a, b),
    ).fetchone())


def open_chat_with(conn, a_user_id: int, b_user_id: int) -> int:
    """Opens (or finds) a direct private chat between two users who already share an approved
    group -- skips the message-request-then-accept flow entirely, since they're already mutually
    connected. _open_chat() is the exact same mechanism decide_request() already uses the moment
    a message request IS accepted; this just makes it reachable immediately instead of gated
    behind that step, for people who don't need the introduction."""
    if a_user_id == b_user_id:
        raise ValueError("You can't chat with yourself")
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (b_user_id,)).fetchone():
        raise LookupError("Member not found")
    if not _shares_approved_group(conn, a_user_id, b_user_id):
        raise PermissionError("You can only open a direct chat with someone you already share a group with")
    minor_core.require_contact(conn, a_user_id, b_user_id)
    return _open_chat(conn, a_user_id, b_user_id)


def decide_request(conn, user_id, request_id, decision):
    """decision: 'accept' | 'decline' | 'waiting'."""
    r = conn.execute("SELECT * FROM people_requests WHERE id = ? AND to_user_id = ?", (request_id, user_id)).fetchone()
    if not r:
        raise LookupError("Request not found")
    if decision == "waiting":
        conn.execute("UPDATE people_requests SET status='waiting' WHERE id=?", (request_id,))
        conn.commit()
        return {"status": "waiting"}
    if decision not in ("accept", "decline"):
        raise ValueError("decision must be accept, decline or waiting")
    status = "accepted" if decision == "accept" else "declined"
    conn.execute("UPDATE people_requests SET status=?, decided_at=? WHERE id=?", (status, _now(), request_id))
    if decision == "accept":
        if r["kind"] == "message":
            chat_id = _open_chat(conn, r["from_user_id"], r["to_user_id"])
            conn.execute("INSERT INTO private_messages (chat_id, user_id, text, created_at, cycle_id) VALUES (?, ?, ?, ?, ?)",
                         (chat_id, r["from_user_id"], r["first_message"], r["created_at"], cycle_middleware.get_active_cycle_id(conn)))
            # The sender already knows what they wrote -- their own first message shouldn't show as
            # an unread notification for them once the recipient accepts.
            notify_core.mark_read(conn, r["from_user_id"], "private", chat_id)
        elif r["kind"] == "group":
            conn.execute("INSERT OR REPLACE INTO personal_group_members (group_id, user_id, status, invited_by, created_at, cycle_id) VALUES (?, ?, 'approved', ?, ?, ?)",
                         (r["group_id"], user_id, r["from_user_id"], _now(), cycle_middleware.get_active_cycle_id(conn)))
        elif r["kind"] == "rejoin":
            # group_id holds the private_chats id here (see request_rejoin()); `user_id` is deciding
            # on THEIR OWN chat (they never left it), so the rejoining member is r["from_user_id"].
            chat = conn.execute("SELECT * FROM private_chats WHERE id = ?", (r["group_id"],)).fetchone()
            if chat:
                conn.execute(f"UPDATE private_chats SET {_my_status_col(chat, r['from_user_id'])} = 'active' WHERE id = ?", (chat["id"],))
        elif r["kind"] == "family_group_join":
            # Reversed from kind='group' above: the REQUESTER (from_user_id) asked to join, and
            # `user_id` (== to_user_id, the Family Group's founding creator) is the one deciding --
            # so the new member is from_user_id, never the deciding user themself. group_id holds
            # family_groups.id here (see family_core.request_join_group()). target_node_id
            # (2026-10-20, Nuclear Family Node pivot), when set, means this acceptance claims that
            # specific empty founder slot as from_user_id and grants founder-admin -- see
            # add_member(). Otherwise from_user_id joins as a plain member; only a unit's two
            # named founders are ever admins under the new model.
            import family_core
            family_core.add_member(conn, r["group_id"], r["from_user_id"], invited_by=None, target_node_id=r["target_node_id"])
        elif r["kind"] == "family_group_invite":
            # Same shape as kind='group' above, not family_group_join: an ADMIN (from_user_id)
            # sent this, and `user_id` (== to_user_id, the invitee) is the one deciding -- so the
            # new member is user_id themself, via family_core.add_member()'s plain-member path
            # (target_node_id always None here; this is a generic "join as a member" invite, not
            # claiming a specific empty tree node -- see family_core.invite_to_group()).
            import family_core
            family_core.add_member(conn, r["group_id"], user_id, invited_by=r["from_user_id"])
        elif r["kind"] == "family_relation_invite":
            # A relative's Family Tree wizard matched user_id (== to_user_id) by name to a FRESH
            # placeholder node (r["target_node_id"]) it created for this slot -- see family_core.
            # notify_to_activate(). Accepting is the only thing that ever repoints that placeholder
            # onto user_id's own real node; see family_core.accept_relation_invite() for why this
            # needs no permission check (user_id is consenting to being linked, not an admin
            # linking someone else).
            import family_core
            family_core.accept_relation_invite(conn, r["target_node_id"], user_id)
    conn.commit()
    return {"status": status}


# ---- Private Groups (2026-09-28): a 1:1 chat opened by an accepted message request. Both users
# are admins -- either can rename it or remove themselves ("leave"). Leaving keeps the chat and its
# history visible (read-only) but blocks sending or seeing new messages until the OTHER user
# approves a rejoin request (reuses people_requests, kind='rejoin', group_id repurposed to hold the
# chat id -- decide_request() below handles it distinctly from a personal_groups invite).

def _my_status_col(row, user_id):
    return "user_lo_status" if row["user_lo"] == user_id else "user_hi_status"


def _other_status_col(row, user_id):
    return "user_hi_status" if row["user_lo"] == user_id else "user_lo_status"


def my_chats(conn, user_id):
    rows = conn.execute(
        """SELECT c.*, CASE WHEN c.user_lo = ? THEN c.user_hi ELSE c.user_lo END AS other_id
           FROM private_chats c WHERE c.user_lo = ? OR c.user_hi = ?""", (user_id, user_id, user_id)).fetchall()
    blocked = safety_core.blocked_ids(conn, user_id)
    out = []
    for r in rows:
        other = conn.execute(
            "SELECT name, gender, profile_picture IS NOT NULL AS has_picture FROM users WHERE id = ?", (r["other_id"],)
        ).fetchone()
        other_name = other["name"] if other else "Unknown"
        if r["other_id"] in blocked:
            last = conn.execute("SELECT text, created_at FROM private_messages WHERE chat_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1",
                                (r["id"], user_id)).fetchone()
        else:
            last = conn.execute("SELECT text, created_at FROM private_messages WHERE chat_id = ? ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
        out.append({
            "chat_id": r["id"], "name": r["name"] or other_name, "with": other_name,
            "with_user_id": r["other_id"], "with_gender": other["gender"] if other else None,
            "with_profile_picture_url": _picture_url(r["other_id"], other["has_picture"]) if other else None,
            "left": r[_my_status_col(r, user_id)] == "left",
            "last": last["text"] if last else None, "at": last["created_at"] if last else None,
        })
    return out


def chat_messages(conn, user_id, chat_id):
    row = conn.execute("SELECT * FROM private_chats WHERE id = ?", (chat_id,)).fetchone()
    if not row or user_id not in (row["user_lo"], row["user_hi"]):
        raise PermissionError("Not your chat")
    other_id = row["user_hi"] if row["user_lo"] == user_id else row["user_lo"]
    other = conn.execute(
        "SELECT name, account_id, gender, profile_picture IS NOT NULL AS has_picture FROM users WHERE id = ?", (other_id,)
    ).fetchone()
    other_name = other["name"] if other else "Unknown"
    left = row[_my_status_col(row, user_id)] == "left"
    # Visible while left (history stays readable) -- only sending and seeing NEW messages is blocked.
    msgs = conn.execute("SELECT text, created_at, user_id FROM private_messages WHERE chat_id = ? ORDER BY id", (chat_id,)).fetchall()
    # P0-2: once this member has blocked the other, the other's lines are left out (kept, not deleted).
    other_blocked = safety_core.has_blocked(conn, user_id, other_id)
    if other_blocked:
        msgs = [m for m in msgs if m["user_id"] == user_id]
    return {
        "name": row["name"] or other_name, "with": other_name,
        "with_user_id": other_id, "with_gender": other["gender"] if other else None,
        "with_profile_picture_url": _picture_url(other_id, other["has_picture"]) if other else None,
        "is_owner": True,  # both members are admins
        "left": left, "other_left": row[_other_status_col(row, user_id)] == "left",
        "other_account_id": other["account_id"] if other else None,
        "blocked": other_blocked,
        "messages": [{"mine": m["user_id"] == user_id, "text": m["text"], "at": m["created_at"]} for m in msgs],
    }


def send_chat_message(conn, user_id, chat_id, text):
    row = conn.execute("SELECT * FROM private_chats WHERE id = ?", (chat_id,)).fetchone()
    if not row or user_id not in (row["user_lo"], row["user_hi"]):
        raise PermissionError("Not your chat")
    if row[_my_status_col(row, user_id)] == "left":
        raise PermissionError("You left this chat -- ask the other member to let you back in")
    # A chat opened before 24 Dec 2026 between a minor and someone outside their family,
    # guardians and council stays readable but takes no new messages (minor_core, M7).
    minor_core.require_contact(conn, user_id, row["user_hi"] if row["user_lo"] == user_id else row["user_lo"])
    text = (text or "").strip()
    if not text or len(text) > MAX_MESSAGE_CHARS:
        raise ValueError(f"Write a message (up to {MAX_MESSAGE_CHARS} characters)")
    conn.execute("INSERT INTO private_messages (chat_id, user_id, text, created_at, cycle_id) VALUES (?, ?, ?, ?, ?)",
                (chat_id, user_id, text, _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()


def rename_chat(conn, user_id, chat_id, name):
    row = conn.execute("SELECT * FROM private_chats WHERE id = ?", (chat_id,)).fetchone()
    if not row or user_id not in (row["user_lo"], row["user_hi"]):
        raise PermissionError("Not your chat")
    name = (name or "").strip()
    if not 2 <= len(name) <= 60:
        raise ValueError("Give the chat a name (2-60 characters)")
    conn.execute("UPDATE private_chats SET name = ? WHERE id = ?", (name, chat_id))
    conn.commit()


def leave_chat(conn, user_id, chat_id):
    row = conn.execute("SELECT * FROM private_chats WHERE id = ?", (chat_id,)).fetchone()
    if not row or user_id not in (row["user_lo"], row["user_hi"]):
        raise PermissionError("Not your chat")
    conn.execute(f"UPDATE private_chats SET {_my_status_col(row, user_id)} = 'left' WHERE id = ?", (chat_id,))
    conn.commit()


def request_rejoin(conn, user_id, chat_id):
    row = conn.execute("SELECT * FROM private_chats WHERE id = ?", (chat_id,)).fetchone()
    if not row or user_id not in (row["user_lo"], row["user_hi"]):
        raise PermissionError("Not your chat")
    if row[_my_status_col(row, user_id)] != "left":
        raise ValueError("You're already in this chat")
    other_id = row["user_hi"] if row["user_lo"] == user_id else row["user_lo"]
    if conn.execute("SELECT 1 FROM people_requests WHERE from_user_id=? AND to_user_id=? AND kind='rejoin' AND group_id=? AND status='pending'",
                     (user_id, other_id, chat_id)).fetchone():
        raise ValueError("A rejoin request is already waiting")
    conn.execute("INSERT INTO people_requests (from_user_id, to_user_id, kind, group_id, created_at, cycle_id) VALUES (?, ?, 'rejoin', ?, ?, ?)",
                 (user_id, other_id, chat_id, _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()


def _note_village_members(village_id, conn=None):
    """A member moving into a village can be the one that brings it to 120 real members, which
    starts its council elections (owner rule, 28 Dec 2026). Never fails the move itself."""
    if not village_id or conn is None:
        return
    try:
        import election_core
        election_core.note_village_members(conn, village_id)
    except Exception as e:  # noqa: BLE001 -- a failed check is retried on the next read
        print(f"[election_core] village election check failed after a move: {e}")


# ---- Switching between a user's Account IDs (only one is ever "current"/active) ----

def switch_account(conn, user_id, account_row_id):
    """Makes one of the user's past Account IDs current again. Updates users.account_id and
    users.present_location_json to match, so every present-location page (Public timeline, board,
    stats) reflects the switch immediately. Global timeline is unaffected -- it never depended on
    the present location."""
    row = conn.execute("SELECT * FROM account_ids WHERE id=? AND user_id=?", (account_row_id, user_id)).fetchone()
    if not row:
        raise LookupError("That Account ID isn't yours")
    conn.execute("UPDATE account_ids SET is_current=0 WHERE user_id=?", (user_id,))
    conn.execute("UPDATE account_ids SET is_current=1 WHERE id=?", (account_row_id,))
    conn.execute("UPDATE users SET account_id=?, present_location_json=? WHERE id=?", (row["account_id"], row["present_location_json"], user_id))
    conn.commit()
    import json
    _note_village_members((json.loads(row["present_location_json"] or "{}").get("village") or {}).get("id"), conn)


ACCOUNT_REQUEST_SCHEMA = """
CREATE TABLE IF NOT EXISTS account_id_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    present_location_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | rejected
    decided_by INTEGER, decided_at TEXT,
    created_at TEXT NOT NULL
);
"""


def ensure_account_request_table(conn):
    conn.executescript(ACCOUNT_REQUEST_SCHEMA)
    conn.commit()


def request_new_account(conn, user_id, present_location):
    """A user who has moved asks for a new Account ID at their new present location. Manual council
    review for now (the founder's spec also wants this triggered automatically by a local shop's
    payment approval -- that needs a commerce/shop module that doesn't exist yet, so it's deferred;
    see docs/personal_timeline_and_social.md).

    2026-11-08 (C1 fix): validated through account_core.validate_present_location_change(), the
    exact same gate app.py's profile-change-request flow uses -- full location shape/ancestry/
    village-existence checks, and the Global<->Public account-boundary lock. Before this fix the
    only check here was a bare truthiness test (`village` or `state` present), which an independent
    adversarial review showed let a Global Account queue a fabricated Public/India village
    present_location and, once approved, cross the account-boundary and acquire Q-Punch village
    residency -- see account_core.py's module docstring."""
    ensure_account_request_table(conn)
    ok, reason = account_core.validate_present_location_change(conn, user_id, present_location)
    if not ok:
        raise ValueError(reason)
    if conn.execute("SELECT 1 FROM account_id_requests WHERE user_id=? AND status='pending'", (user_id,)).fetchone():
        raise ValueError("You already have a request waiting for the council")
    conn.execute("INSERT INTO account_id_requests (user_id, present_location_json, created_at, cycle_id) VALUES (?,?,?,?)",
                 (user_id, __import__("json").dumps(present_location), _now(), cycle_middleware.get_active_cycle_id(conn)))
    conn.commit()


def my_account_requests(conn, user_id):
    """The user's own new-Account-ID requests (newest first), so the app can show "waiting for approval"."""
    ensure_account_request_table(conn)
    return [dict(r) for r in conn.execute(
        "SELECT id, present_location_json, status, created_at, decided_at FROM account_id_requests WHERE user_id=? ORDER BY id DESC LIMIT 5",
        (user_id,))]


def list_account_requests(conn):
    ensure_account_request_table(conn)
    return [dict(r) for r in conn.execute(
        "SELECT r.*, u.name FROM account_id_requests r JOIN users u ON u.id=r.user_id WHERE r.status='pending' ORDER BY r.id")]


def decide_account_request(conn, admin_id, request_id, approve):
    """2026-11-08 (C1 fix): an approval now re-validates the request's present_location against
    the user's CURRENT state (not the state at submission time -- it may have changed while the
    request sat pending) via account_core.validate_present_location_change(), the exact same gate
    request_new_account() already applies at submission. Re-validating here, not just trusting
    submission-time validation, is the point: an admin's approval must never be able to apply a
    location that is no longer valid. Validation runs strictly before any mutation
    (regenerate_account_id() and the status UPDATE both come after) -- on rejection, this function
    raises and the request is left exactly as it was (still 'pending'), with no account_id,
    present_location_json, or classification change and no partial update."""
    import json as _json
    ensure_account_request_table(conn)
    row = conn.execute("SELECT * FROM account_id_requests WHERE id=? AND status='pending'", (request_id,)).fetchone()
    if not row:
        raise LookupError("Request not found")
    if approve:
        present = _json.loads(row["present_location_json"])
        ok, reason = account_core.validate_present_location_change(conn, row["user_id"], present)
        if not ok:
            raise ValueError(f"This request is no longer valid and cannot be approved: {reason}")
        regenerate_account_id(conn, row["user_id"], present)
    conn.execute("UPDATE account_id_requests SET status=?, decided_by=?, decided_at=? WHERE id=?",
                 ("approved" if approve else "rejected", admin_id, _now(), request_id))
    conn.commit()
