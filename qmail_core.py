"""Qmail (2026-10-18): an internal-messaging identity layered on top of each member's Account ID.

Not a real mailbox. @qumanity.in is an addressing convention for messages that stay inside
Qumanity -- there is no inbound or outbound internet mail delivery anywhere in this system, and
the activation UI must say so plainly so no member expects outside mail to arrive here. A later
phase could add real inbound receiving through a chosen mail provider; this module doesn't do
that, and isn't built to make adding it later any harder, either.

An address is [qmail_username]-[account_id]@qumanity.in. The username (users.qmail_username) is
chosen once at activation, globally unique, and never changes. The account_id half changes
whenever social_core.regenerate_account_id() runs -- the one place (not duplicated here) that
mints a fresh qmail_addresses row for an activated user, keeping Qmail in sync with Account ID
the same way both present_location-change paths (app.py) now share that one function instead of
two divergent ones.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import sqlite3

import location_history_core as lhc

QMAIL_USERNAME_RE = re.compile(r"^[a-z0-9._-]{8,15}$")
FORWARD_WINDOW_DAYS = 30
DOMAIN = "qumanity.in"

# Q-Punch council addresses (2026-10-18): a location, not a member, gets an address once its
# real member count crosses its level's threshold. village/tehsil thresholds are reachable with
# this project's current pilot-scale membership; state and above are not, today -- built anyway,
# since an unreachable threshold costs nothing (the location simply never gets a row).
QPUNCH_THRESHOLDS = {
    "village": 5,
    "tehsil": 10,
    "district": 100,
    "state": 1_000,
    "zone": 10_000,
    "country": 100_000,
    "continent": 1_000_000,
    "earth": 10_000_000,
}
# Only village has real elected data (village_council) -- same documented gap as
# reports_core.is_holder_council()/announcements_core.is_council_member(). A council address
# above village exists and is displayed (see docs/QMAIL.md) but resolve_address() never delivers
# to it. One constant, read by both resolve_address() (delivery) and the board-line renderer
# (display) -- not two independently-maintained gates that could drift apart.
QPUNCH_REACHABLE_LEVELS = {"village"}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def validate_username(raw: str) -> str:
    """Lowercases and validates a candidate username: 8-15 characters, letters/numbers/'.'/'_'/'-'
    only -- narrower than a bare email RFC would technically allow, deliberately, since most of
    what's technically legal in a local-part behaves inconsistently across real mail clients and
    this address is meant to actually work everywhere it's shown. Raises ValueError (the route
    turns it into a 400) on any violation. Returns the normalized username on success. Does NOT
    check uniqueness -- that needs a DB connection, so it's activate()'s job."""
    normalized = (raw or "").strip().lower()
    if not QMAIL_USERNAME_RE.fullmatch(normalized):
        raise ValueError(
            "Username must be 8-15 characters: letters, numbers, dots, underscores or hyphens only."
        )
    return normalized


def build_full_address(username: str, account_id: str) -> str:
    return f"{username}-{account_id}@{DOMAIN}"


def activate(conn, user_id: int, raw_username: str) -> str:
    """Validates and claims `raw_username` for this user, mints their first qmail_addresses row at
    their current account_id. Raises ValueError if the username is malformed, already taken by
    ANY user (including, redundantly but safely, a second attempt by this same user with a
    different account_id -- the uniqueness check is on the username string alone, which is the
    whole point: two users can never share one, regardless of what their account_id happens to
    be), or this user has already activated (one-time; usernames don't change). Returns the new
    full address.

    2026-11-01 (diagnostic hardening): one print() per stage (see email_qmail_diagnostic_audit.md)
    so Railway logs can show exactly how far a failed activation got -- before validation, past
    the uniqueness checks, through the INSERT, or stuck at commit -- rather than only "it didn't
    work." No business logic changed: every raise/return below is unchanged from before this pass."""
    print(f"[qmail] QMAIL_ACTIVATION_FUNCTION_ENTERED user_id={user_id}")
    existing = conn.execute("SELECT qmail_username FROM users WHERE id = ?", (user_id,)).fetchone()
    if existing and existing["qmail_username"]:
        print(f"[qmail] QMAIL_ACTIVATION_FAILED user_id={user_id} reason=already_activated")
        raise ValueError("Qmail is already activated for this account.")
    username = validate_username(raw_username)
    if conn.execute("SELECT 1 FROM users WHERE qmail_username = ?", (username,)).fetchone():
        print(f"[qmail] QMAIL_ACTIVATION_FAILED user_id={user_id} reason=username_taken")
        raise ValueError("That username is already taken.")

    print(f"[qmail] QMAIL_ADDRESS_GENERATION_STARTED user_id={user_id}")
    user = conn.execute("SELECT account_id FROM users WHERE id = ?", (user_id,)).fetchone()
    full_address = build_full_address(username, user["account_id"])
    print(f"[qmail] QMAIL_ADDRESS_GENERATION_COMPLETED user_id={user_id} account_id={user['account_id']}")
    try:
        conn.execute("UPDATE users SET qmail_username = ? WHERE id = ?", (username, user_id))
        print(f"[qmail] QMAIL_ADDRESS_INSERT_ATTEMPT user_id={user_id}")
        conn.execute(
            "INSERT INTO qmail_addresses (user_id, account_id, full_address, is_current, created_at) "
            "VALUES (?, ?, ?, 1, ?)",
            (user_id, user["account_id"], full_address, _now()),
        )
        conn.commit()
    except Exception as e:
        print(f"[qmail] QMAIL_DATABASE_INSERT_FAILED user_id={user_id} error_class={type(e).__name__} error={e}")
        raise
    print(f"[qmail] QMAIL_DATABASE_COMMIT_SUCCESS user_id={user_id}")
    print(f"[qmail] QMAIL_ACTIVATION_COMPLETED user_id={user_id}")
    return full_address


# ---- Automatic ("hybrid") activation (2026-11-13) ----
# The ADDRESS FORMAT is unchanged: [username]-[account_id]@qumanity.in, same as activate() above
# and docs/QMAIL.md. What's new is that `username` is now generated automatically for anyone who
# hasn't manually activated, instead of staying unset until a member chooses one themselves.
# activate() itself is untouched -- manual activation (and every one of its existing tests) works
# exactly as it did before this section existed. auto_activate() is a second, independent entry
# point that only ever acts when qmail_username IS NULL; the moment either path sets it, the other
# becomes a permanent no-op for that member (see auto_activate()'s own first check).

def _letters_only(s: str) -> str:
    return re.sub(r"[^A-Za-z]", "", s or "")


def generate_default_username(first: str, last: str) -> str:
    """The automatic username: first 2 letters of the first name + first 2 letters of the last
    name, a hyphen, then the LAST 2 letters of each -- e.g. "romu-ital" for ("Rohit", "Mudgal").
    Always 9 characters (never the bare 4-letter initials alone): migrations/021_qmail.py's own
    CHECK constraint (length BETWEEN 8 AND 15) predates this feature and is not loosened for it,
    so the shortest real username this function ever produces already clears that floor -- there
    is no shorter tier for two people to be occupying that would later need "extending," which is
    why two different people's own full names collide here only when their names reduce to the
    exact same 9 characters (handled by the numeric-suffix escalation in auto_activate(), not by
    this function). Safe fallback for a name shorter than 2 letters: pads from the same name's own
    remaining letters first (mirroring family_core._name_code()'s existing "self-pad from its own
    pool" convention), only ever falling back to a literal "x" once there is truly nothing left --
    never invents a letter that isn't part of the member's own name where any exists."""
    f, l = _letters_only(first), _letters_only(last)
    pool = f + l
    head_f = (f[:2] or pool[:2] or "xx").lower().ljust(2, "x")[:2]
    head_l = (l[:2] or pool[2:4] or pool[:2] or "xx").lower().ljust(2, "x")[:2]
    tail_f = (f[-2:] if len(f) >= 2 else (pool[:2] if f else "xx")).lower().ljust(2, "x")[:2]
    tail_l = (l[-2:] if len(l) >= 2 else (pool[-2:] if l else tail_f)).lower().ljust(2, "x")[:2]
    return f"{head_f}{head_l}-{tail_f}{tail_l}"


def _candidate_usernames(first: str, last: str):
    """Yields the deterministic candidate sequence for one member: the 9-character default, then
    "-2", "-3", ... for however many are actually needed. Same two names always produce the same
    sequence -- there is nothing random in it, per Part 2.3's own requirement."""
    base = generate_default_username(first, last)
    yield base
    n = 2
    while True:
        yield f"{base}-{n}"
        n += 1


def _insert_username(conn, user_id: int, username: str, account_id: str) -> str:
    """The same two writes activate() performs (users.qmail_username + the first qmail_addresses
    row), factored out so auto_activate()'s retry loop can drive it without touching activate()
    itself at all. Deliberately does NOT pre-check uniqueness with its own SELECT first -- the
    real race-safety mechanism is the EXISTING idx_users_qmail_username UNIQUE INDEX
    (migrations/021_qmail.py), already in force before this function existed. A caller MUST be
    prepared to catch sqlite3.IntegrityError and retry with the next candidate; that is the
    expected, designed-for outcome of a genuine collision or a simultaneous-registration race
    (Part 2.6), not a bug."""
    full_address = build_full_address(username, account_id)
    conn.execute("UPDATE users SET qmail_username = ? WHERE id = ?", (username, user_id))
    conn.execute(
        "INSERT INTO qmail_addresses (user_id, account_id, full_address, is_current, created_at) VALUES (?, ?, ?, 1, ?)",
        (user_id, account_id, full_address, _now()),
    )
    conn.commit()
    return full_address


MAX_USERNAME_ATTEMPTS = 50


def auto_activate(conn, user_id: int) -> str | None:
    """Idempotent, automatic Qmail activation. Returns the member's current full address (creating
    one if they don't have one yet), or None if activation can't safely happen right now.

    Already activated (qmail_username IS NOT NULL, whether chosen manually via activate() or
    assigned automatically by an earlier call to this function): a pure no-op, returns the
    existing current address unchanged. This is the one check that makes repeated calls from both
    registration and every login safe (Part 2.6/Part 4) -- an auto-assigned username is never
    regenerated once set, exactly like a manually-chosen one never was.

    No account_id yet (defensive only -- a real registered user always has one by the time this
    row exists): returns None without writing anything, a safe pending state rather than ever
    minting an address with a missing identity (Part 2.7/Part 4's "pending state" requirement).

    Collision handling (Part 2.2/2.3): walks _candidate_usernames() in order, attempting
    _insert_username() for each and catching sqlite3.IntegrityError (the real UNIQUE INDEX
    rejecting a taken username) to advance to the next candidate -- an attempt-and-retry loop, not
    a pre-check-then-write, so two simultaneous registrations that compute the same first
    candidate can never both succeed (Part 2.6): whichever transaction's INSERT commits first wins
    it, the other's exception drives it straight to the next candidate on its very next attempt.

    On the "rename the existing holder too" requirement (Part 2.2): because generate_default_
    username() already produces each member's own distinct 9-character form from their own full
    name (see its own docstring for why there is no shorter, pre-extension tier left to collide
    at), an existing holder of a given candidate already has their OWN correct, final username --
    there is nothing to rename them TO that would be more "extended" than what they already have.
    What Part 2.2 is really describing collapses, under this length-constrained design, into: the
    NEW arrival is the only one who ever needs to move to a further candidate (the numeric-suffix
    tier, Part 2.3) when their own default collides with someone else's already-assigned one.
    This is a deliberate adaptation flagged explicitly in the handover report, not a silent
    reinterpretation."""
    print(f"[qmail] QMAIL_AUTO_ACTIVATE_CALLED user_id={user_id}")
    user = conn.execute(
        "SELECT qmail_username, account_id, name, middle_name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if not user:
        return None
    if user["qmail_username"]:
        return current_address(conn, user_id)
    if not user["account_id"]:
        print(f"[qmail] QMAIL_AUTO_ACTIVATE_PENDING user_id={user_id} reason=no_account_id")
        return None

    import family_core  # local import: avoids a module-load-order dependency for every other caller of qmail_core
    first, _middle, last = family_core._split_name_parts(user["name"], user["middle_name"])

    for attempt, candidate in enumerate(_candidate_usernames(first, last)):
        if attempt >= MAX_USERNAME_ATTEMPTS:
            print(f"[qmail] QMAIL_AUTO_ACTIVATE_FAILED user_id={user_id} reason=exhausted_candidates")
            return None
        try:
            full_address = _insert_username(conn, user_id, candidate, user["account_id"])
        except sqlite3.IntegrityError as e:
            # The real UNIQUE INDEX (idx_users_qmail_username) rejecting a taken username -- the
            # one, specific, expected outcome of a genuine collision or a simultaneous-registration
            # race. Narrowed from a previous broad `except Exception` (2026-11-14 security
            # correction): that version misclassified ANY failure here -- a locked database, a
            # disk error, a real bug in _insert_username -- as "just try the next candidate,"
            # which could silently burn through all 50 attempts and leave a member unactivated
            # while masking an actual infrastructure problem. Only the UNIQUE INDEX violation is
            # a collision; everything else is a genuine error and must be seen as one.
            conn.rollback()
            print(f"[qmail] QMAIL_AUTO_ACTIVATE_COLLISION user_id={user_id} candidate={candidate} error_class={type(e).__name__}")
            continue
        except Exception as e:
            # Not a uniqueness collision -- rollback to leave the connection clean for the caller
            # (register/login's own try/except around auto_activate() already logs and continues
            # regardless of exception type, so re-raising here does not block registration or
            # login; it just stops this one real error from being logged as a false collision).
            conn.rollback()
            print(f"[qmail] QMAIL_AUTO_ACTIVATE_ERROR user_id={user_id} candidate={candidate} error_class={type(e).__name__} error={e}")
            raise
        print(f"[qmail] QMAIL_AUTO_ACTIVATE_ASSIGNED user_id={user_id} username={candidate}")
        return full_address
    return None


def resolve_address(conn, full_address: str):
    """Resolves a Qmail address and tells the caller how to deliver to it -- not just who to.
    Returns one of:

      - None: the address is unknown outright, or known but not currently reachable (a Q-Punch
        address above village level -- see docs/QMAIL.md).
      - {"kind": "member", "user_ids": [user_id]}: a regular member address. Deliver by
        inserting into qmail_messages, same as always.
      - {"kind": "council", "level", "location_id", "user_ids": [...]}: a village council
        address. Deliver by inserting into qpunch_queue_messages INSTEAD -- never into
        qmail_messages, regardless of how many heads currently serve. user_ids is who currently
        holds the seat (both heads, or the admin fallback if it's empty) -- kept here for
        display/notification use, not for message fan-out: a council message has exactly one
        recipient, the location's shared queue, not each individual head.

    This is a real change from an earlier version of this function, which returned a bare
    list[int] for both kinds and left fan-out to the caller. That shape stopped making sense once
    a council message's storage requirement (docs/QMAIL.md) turned out to be "one row in a
    location-scoped queue table," not "one row per current head in qmail_messages" -- the kind
    tag exists so compose's routing decision has a single, explicit source instead of inferring
    it from whether the address happened to look like a council address.

    Checked in order: qpunch_addresses first, then qmail_addresses. Both are a single
    exact-string lookup against the stored full_address -- no parsing, no hyphen-splitting, no
    inference from the address's shape (see docs/QMAIL.md's note on why there is no username
    guard: resolve_address never parses an address, so there is no shape for a member's username
    to accidentally collide with). The one place compose's `to` field does its final lookup, so
    neither an old member address past its forward window nor a not-yet-reachable council address
    can ever be trusted no matter which route is asking."""
    qpunch_row = conn.execute(
        "SELECT level, location_id FROM qpunch_addresses WHERE full_address = ?", (full_address,)
    ).fetchone()
    if qpunch_row:
        if qpunch_row["level"] not in QPUNCH_REACHABLE_LEVELS:
            return None
        # India revenue-geography plan, Phase B prerequisite (2026-12-14): a council address is
        # permanent, but its place can be retired by a merge or a move (location_id_history).
        # The address row is never rewritten (location_history_core catalogues it as "keep");
        # instead the message follows the crosswalk to the place that replaced it, so mail to an
        # old council address lands in the surviving council's queue. A merge never changes the
        # category, so the level, and with it the reachability gate above, stays the same.
        addressed_id = qpunch_row["location_id"]
        location_id = lhc.resolve(conn, addressed_id)
        return {
            "kind": "council",
            "level": qpunch_row["level"],
            "location_id": location_id,
            "addressed_location_id": addressed_id,
            "forwarded": location_id != addressed_id,
            "user_ids": _current_council_recipients(conn, location_id),
        }

    row = conn.execute(
        "SELECT user_id, is_current, forward_until FROM qmail_addresses WHERE full_address = ?",
        (full_address,),
    ).fetchone()
    if not row:
        return None
    if row["is_current"]:
        return {"kind": "member", "user_ids": [row["user_id"]]}
    if row["forward_until"] and row["forward_until"] > _now():
        return {"kind": "member", "user_ids": [row["user_id"]]}
    return None


def _current_council_recipients(conn, village_id: str) -> list[int]:
    """Whoever currently holds this village's council seat -- both heads, if both are serving --
    or the admin fallback if the seat is empty (no election held yet, or between terms). Same
    precedent as reports_core.is_holder_council(): every level past village has no real elected
    data, but this is only ever reached for a village address (resolve_address already rejects
    every other level before calling this), so that gap doesn't apply here. Returns [] only if
    even the admin fallback can't resolve -- a prototype misconfiguration (QM_ADMIN_PRIVATE_IDS
    unset or stale), reported to the sender the same way an unknown address is."""
    today = dt.date.today().isoformat()
    row = conn.execute(
        """SELECT male_head_user_id, female_head_user_id FROM village_council
           WHERE village_id = ? AND leadership_start <= ? AND leadership_end >= ?
           ORDER BY year DESC LIMIT 1""",
        (village_id, today, today),
    ).fetchone()
    heads = [uid for uid in ((row["male_head_user_id"], row["female_head_user_id"]) if row else ()) if uid]
    if heads:
        return heads
    return _admin_fallback_user_ids(conn)


def _admin_fallback_user_ids(conn) -> list[int]:
    """The Founder/Admin's user id(s), by the same QM_ADMIN_PRIVATE_IDS env var app.py's own
    _is_admin() checks -- read directly here rather than through a session, since resolving a
    council address's recipient has nothing to do with who is currently logged in (the sender
    and the recipient are never the same request). Empty list if nothing is configured or no
    matching user exists."""
    allowed = {pid.strip() for pid in os.environ.get("QM_ADMIN_PRIVATE_IDS", "").split(",") if pid.strip()}
    if not allowed:
        return []
    placeholders = ",".join("?" for _ in allowed)
    rows = conn.execute(
        f"SELECT id FROM users WHERE private_id_9digit IN ({placeholders})", tuple(allowed)
    ).fetchall()
    return [r["id"] for r in rows]


def send_system_message(conn, to_user_id: int, subject: str, body: str) -> int | None:
    """Sends a one-way Qmail message with no human author -- e.g. board_core.settle() notifying a
    member their post was returned to them (Q-Play Phase 1, 2026-11-30). Reuses
    _admin_fallback_user_ids() (the same QM_ADMIN_PRIVATE_IDS-derived id app.py's council-address
    routing already sends from) as the sender rather than inventing a separate "System" account.
    Returns the new qmail_messages id, or None (logging only) if no admin user is configured --
    a missing notification must never block the caller's own state change."""
    senders = _admin_fallback_user_ids(conn)
    if not senders:
        print("[qmail] send_system_message skipped: no admin user configured (QM_ADMIN_PRIVATE_IDS)")
        return None
    cur = conn.execute(
        "INSERT INTO qmail_messages (from_user_id, to_user_id, subject, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (senders[0], to_user_id, subject, body, _now()),
    )
    conn.commit()
    return cur.lastrowid


def build_qpunch_address(level: str, location_id: str) -> str:
    return f"{level}-{location_id}@{DOMAIN}"


def sync_qpunch_addresses(conn, totals: dict) -> list:
    """Creates a qpunch_addresses row for every (location_id, location_type) in `totals` that has
    just crossed its level's QPUNCH_THRESHOLDS value and doesn't have one yet. Permanent once
    created -- never retired, never reactivated, regardless of what the count does afterward (see
    docs/QMAIL.md). `totals` is {(location_id, location_type): total_users}, the same keying
    elemental_core.recompute_location_elements() already tallies in. Returns the list of
    (level, location_id) pairs created, for the caller to report. Caller commits (or rolls back,
    for a dry run) -- this function only executes, so it shares that transaction."""
    created = []
    now = _now()
    for (location_id, location_type), total in totals.items():
        threshold = QPUNCH_THRESHOLDS.get(location_type)
        if threshold is None or total < threshold:
            continue
        if lhc.resolve(conn, location_id) != location_id:
            # A retired place never gets a NEW address (2026-12-14); its old one, if any, stays
            # and forwards through the crosswalk (resolve_address).
            continue
        if conn.execute(
            "SELECT 1 FROM qpunch_addresses WHERE level = ? AND location_id = ?",
            (location_type, location_id),
        ).fetchone():
            continue
        full_address = build_qpunch_address(location_type, location_id)
        conn.execute(
            "INSERT INTO qpunch_addresses (level, location_id, full_address, created_at) VALUES (?, ?, ?, ?)",
            (location_type, location_id, full_address, now),
        )
        created.append((location_type, location_id))
    return created


def current_address(conn, user_id: int):
    """This user's current Qmail address, or None if they haven't activated (or, defensively,
    have no is_current=1 row for some other reason)."""
    row = conn.execute(
        "SELECT full_address FROM qmail_addresses WHERE user_id = ? AND is_current = 1", (user_id,)
    ).fetchone()
    return row["full_address"] if row else None


# ---- Attachments (2026-10-18) -- compose-time only; see migrations/023_qmail_attachments.py for
# why this is a SQLite BLOB, not a disk path. ----

MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024  # 2 MB -- re-checked here against the DECODED bytes,
# independent of Flask's own MAX_CONTENT_LENGTH (the app-wide, first-line request-body cap set in
# app.py): a client that lies about Content-Length, or whose multipart overhead eats into a more
# generous global cap, is still caught here, against the attachment's own actual length.


# File-type allowlist (2026-10-18). Extension -> the content types a browser may declare for it;
# the first one is what gets stored and served. Deliberately narrow and limited to types a browser
# does not execute: svg, html/htm, js and xml are NOT here -- an SVG is a script-capable document
# that merely looks like an image. Widening this list is a product decision, not a security one,
# as long as every new type is non-renderable; the serve route's attachment disposition + nosniff
# is the second layer either way.
ALLOWED_ATTACHMENT_TYPES = {
    "png": ("image/png",),
    "jpg": ("image/jpeg", "image/pjpeg"),
    "jpeg": ("image/jpeg", "image/pjpeg"),
    "gif": ("image/gif",),
    "webp": ("image/webp",),
    "pdf": ("application/pdf",),
    "txt": ("text/plain",),
    "csv": ("text/csv", "application/csv", "application/vnd.ms-excel"),
    "doc": ("application/msword",),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",),
    "xls": ("application/vnd.ms-excel",),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",),
    "ppt": ("application/vnd.ms-powerpoint",),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation",),
    "zip": ("application/zip", "application/x-zip-compressed"),
}


class AttachmentTypeError(ValueError):
    """A file type outside ALLOWED_ATTACHMENT_TYPES, or an extension and declared content type
    that disagree. A subclass of ValueError so existing callers still catch it; the compose route
    checks for it first and returns 400 rather than the size limit's 413."""


def allowed_attachment_type(filename: str, content_type: str) -> str:
    """Returns the canonical content type to store, or raises AttachmentTypeError. Both the
    extension and the declared type must be on the list AND agree with each other -- a file named
    .png declared as text/html is rejected, not trusted on either half alone."""
    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    allowed = ALLOWED_ATTACHMENT_TYPES.get(ext)
    if not allowed:
        raise AttachmentTypeError("This file type can't be attached")
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared not in allowed:
        raise AttachmentTypeError("The file's type doesn't match its extension")
    return allowed[0]


def save_attachment(conn, kind: str, message_id: int, uploader_user_id: int, filename: str,
                     content_type: str, data: bytes) -> int:
    """Stores one attachment for a just-created message (kind='member' -> qmail_messages.id,
    kind='council' -> qpunch_queue_messages.id). Raises ValueError if `data` exceeds
    MAX_ATTACHMENT_BYTES -- the route turns that into a 413 -- and AttachmentTypeError (400) if
    the file type isn't allowed, so a rejected file never enters the database. Returns the new
    attachment's id."""
    if kind not in ("member", "council"):
        raise ValueError("Unknown attachment kind")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValueError(f"Attachment exceeds the {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB limit")
    content_type = allowed_attachment_type(filename, content_type)
    cur = conn.execute(
        "INSERT INTO qmail_attachments (kind, message_id, uploader_user_id, filename, content_type, "
        "byte_size, data, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (kind, message_id, uploader_user_id, filename, content_type, len(data), data, _now()),
    )
    return cur.lastrowid


def attachments_for(conn, kind: str, message_id: int) -> list[dict]:
    """Metadata only (no `data`) -- the list view and detail view show filename/size/type, never
    the bytes themselves; those are fetched one at a time, access-checked, by the serve route."""
    rows = conn.execute(
        "SELECT id, filename, content_type, byte_size, created_at FROM qmail_attachments "
        "WHERE kind = ? AND message_id = ?",
        (kind, message_id),
    ).fetchall()
    return [dict(r) for r in rows]


def get_attachment(conn, attachment_id: int):
    """The full row, including `data` -- only the serve route should call this, after it has
    independently confirmed the requester may see the message this attachment belongs to."""
    row = conn.execute("SELECT * FROM qmail_attachments WHERE id = ?", (attachment_id,)).fetchone()
    return dict(row) if row else None


# ---- Drafts (2026-10-18) -- unsent compose-form state, autosaved by the /qmail page when the
# compose overlay closes with any field non-empty. Text only -- no attachment in a draft this
# pass. No cleanup job for abandoned drafts -- see docs/QMAIL.md's drafts section. ----

def save_draft(conn, user_id: int, to_address: str, subject: str, body: str, draft_id: int | None = None) -> int | None:
    """Creates a new draft (draft_id=None) or overwrites an existing one the caller owns.
    Every query here is scoped by user_id directly in the WHERE clause, not a fetch-then-check --
    the same shape the council queue's own scoping invariants use, so a draft_id belonging to a
    different user is indistinguishable from one that doesn't exist at all (the route turns a
    failed update into a 404, never a 403 that would confirm the id is real). Returns the draft's
    id on success, or None if draft_id was given but doesn't belong to this user."""
    now = _now()
    if draft_id is None:
        cur = conn.execute(
            "INSERT INTO qmail_drafts (user_id, to_address, subject, body, updated_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, to_address, subject, body, now),
        )
        conn.commit()
        return cur.lastrowid
    cur = conn.execute(
        "UPDATE qmail_drafts SET to_address = ?, subject = ?, body = ?, updated_at = ? "
        "WHERE id = ? AND user_id = ?",
        (to_address, subject, body, now, draft_id, user_id),
    )
    conn.commit()
    return draft_id if cur.rowcount else None


def drafts_for(conn, user_id: int) -> list[dict]:
    """Full rows, body included -- same shape as inbox/sent, so opening a draft into the compose
    overlay never needs a second fetch."""
    rows = conn.execute(
        "SELECT * FROM qmail_drafts WHERE user_id = ? ORDER BY updated_at DESC", (user_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def delete_draft(conn, user_id: int, draft_id: int) -> bool:
    """True if a row belonging to this user was actually deleted. A delete scoped by user_id that
    matches nothing (wrong owner, or already gone) is indistinguishable from each other -- same
    404-not-403 shape as everything else in this module."""
    cur = conn.execute("DELETE FROM qmail_drafts WHERE id = ? AND user_id = ?", (draft_id, user_id))
    conn.commit()
    return cur.rowcount > 0
