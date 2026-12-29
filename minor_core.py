"""Members under 18 (owner policy, 24 Dec 2026). Plan: "Under-18 account rules: build plan".

Qumanity is open to every age: anyone can create an account, one per person, with no age gate and
no guardian consent at sign-up. What changes for a member under 18 (a "minor"):

  - Q-Punch voting (election, head-approval and people votes, volunteering, perception votes) opens
    at VOTING_AGE, set once below: 18, from the 18th birthday (owner's final age ladder). Standing
    as a candidate stays 25 to 60 (Yuvak) as before, in election_core.nomination_eligible.
  - The Board is view only: a minor can read it but not post, comment, vote, publish a council
    update or post in a Board group chat, and never gets the voting lock.
  - No business: no referrer (partner) application, no supplier profile, no staff role.
  - Qoins can be earned and saved as usual, but every spend from a minor's wallet needs a
    single-use approval from an active guardian or, for a minor with no guardian, the village
    council (wallet_core.debit_qoins asks consume_spend_approval()).
  - Messages only with active guardians, the people who can review their requests, and family
    whose link we can trust: both agreed to their places, or a close-family link from before
    tracking began (contact_allowed()).
  - The Kids games and learning section is not switched on yet.

Age is computed live from users.dob on every check, never stored as a flag: a member is a minor
until their 18th birthday and every block lifts on that day. Demo accounts (is_demo = 1) are
simulations, not people, and are never treated as minors, so the election and Board simulators
keep working.

Guardians (minor_guardians, migration 080)
  A guardian is a living member aged 25 or over (Yuvak and above). The minor invites them by
  Public ID; they accept or decline. A minor has at most MAX_ACTIVE_GUARDIANS active or waiting.
  Recommendation M1: an elder who is close family (parent, grandparent, adult sibling, uncle or
  aunt by blood, from the kinship engine) becomes active on accepting, but only when the family
  link is known to be consensual: both members' own Family Tree places were claimed after
  tracking started (migration 080) and neither was linked into a tree by someone else
  (family_unilateral_links, written by family_core.link_node_to_user()). Anyone else -- an
  unrelated elder, a distant relative, or a family link we cannot vouch for -- also needs the
  council (or its stand-in) to confirm before they can approve anything.

Who reviews (recommendation M2)
  The sitting heads (Nayak, Nayika) of the minor's present village. Where that village has no
  sitting council: a Manager whose area covers it. The Mentor can always review. Agents never
  approve. Every review is written to the staff audit log by the caller.

Spend requests (minor_spend_requests, migration 081)
  The minor asks for a specific spend (today: paying a help case's escrow, purpose "case:<id>").
  Any active guardian may approve or decline. With no active guardian the request goes to the
  reviewers, who may approve at most COUNCIL_MAX_PER_REQUEST Qoins per request and
  COUNCIL_MAX_PER_MONTH per calendar month (recommendation M3). An approval lasts
  REQUEST_EXPIRY_DAYS and is used once, for exactly the approved amount and purpose.

DPDP: how children's data consent maps to this design is PENDING LEGAL REVIEW (see the forward
plan); nothing here claims the question is settled.
"""
from __future__ import annotations

import datetime as dt
import re

ADULT_AGE = 18
# Q-Punch voting age: the ONE place it is set. Owner's final age ladder (24 Dec 2026): under 18
# view only, no voting anywhere; from the 18th birthday a member votes on the Board and in Q-Punch
# village council elections; standing as a candidate stays 25 to 60. Used for Q-Punch election,
# head-approval and people votes, Q-Punch volunteering and perception votes.
VOTING_AGE = 18
# Ages where a date-of-birth change alters what a member may do (18: adult rights and voting;
# 25: candidacy, guardian). Crossing one needs two different staff members (dob_change_lines()).
CANDIDATE_MIN_AGE = 25
AGE_LINES = (ADULT_AGE, CANDIDATE_MIN_AGE)
GUARDIAN_MIN_AGE = 25
MAX_ACTIVE_GUARDIANS = 2
COUNCIL_MAX_PER_REQUEST = 100
COUNCIL_MAX_PER_MONTH = 200
REQUEST_EXPIRY_DAYS = 7
MAX_NOTE = 300

# Blood relatives that count as close family for a guardian (family_kinship relation keys).
CLOSE_FAMILY_KEYS = {"parent", "grandparent", "great_grandparent", "great_great_grandparent",
                     "sibling", "uncle_aunt"}

# The text a minor sees when something is not open to them. Literal strings, so
# scripts/i18n_extract.py collects them into the error catalogue (api_errors).
MSG_VOTE = "Voting in Q-Punch opens at age {age}."          # filled in by vote_message()
MSG_NOMINATE = "Standing for a Q-Punch council opens at age 25."
MSG_HISTORY = "Saving your election history opens at age 18."
MSG_BOARD = "Posting, commenting and voting on the Board open at age 18."
MSG_BUSINESS = "Business activity opens at age 18."
MSG_ROLE = "Staff roles are for members aged 18 and over."
MSG_SPEND = "Members under 18 need a guardian's or the council's approval to spend Qoins."
MSG_CONTACT_MINOR = "Members under 18 can message their family, their guardians and their council."
MSG_CONTACT_OTHER = "This member can't receive messages from you."

GUARDIAN_SCHEMA = """
CREATE TABLE IF NOT EXISTS minor_guardians (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    minor_user_id INTEGER NOT NULL,
    guardian_user_id INTEGER NOT NULL,
    basis TEXT NOT NULL,                    -- close_family | chosen
    relation TEXT,                          -- the kinship label when they are in the minor's tree
    needs_council INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'invited', -- invited | awaiting_council | active | declined | refused | ended
    created_at TEXT NOT NULL,
    responded_at TEXT,
    confirmed_by INTEGER,
    confirmed_role TEXT,                    -- mentor | manager | council
    confirmed_at TEXT,
    confirm_note TEXT,
    ended_at TEXT,
    ended_by INTEGER,
    end_reason TEXT                         -- minor | guardian | reviewer | turned_18 | account_closed
);
CREATE INDEX IF NOT EXISTS idx_minor_guardians_minor ON minor_guardians(minor_user_id, status);
CREATE INDEX IF NOT EXISTS idx_minor_guardians_guardian ON minor_guardians(guardian_user_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_minor_guardians_open_once
    ON minor_guardians(minor_user_id, guardian_user_id) WHERE status IN ('invited', 'awaiting_council', 'active');

-- Family Tree links one member made for another without that member agreeing
-- (family_core.link_node_to_user). Read by is_consensual_link(); never shown to members.
CREATE TABLE IF NOT EXISTS family_unilateral_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_user_id INTEGER NOT NULL,
    acted_by_user_id INTEGER NOT NULL,
    node_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_family_unilateral_target ON family_unilateral_links(target_user_id);

CREATE TABLE IF NOT EXISTS minor_policy_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

SPEND_SCHEMA = """
CREATE TABLE IF NOT EXISTS minor_spend_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    minor_user_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    purpose TEXT NOT NULL,                  -- what the spend is for, e.g. case:42
    note TEXT,
    route TEXT NOT NULL,                    -- guardian | council
    status TEXT NOT NULL DEFAULT 'pending', -- pending | approved | declined | used | expired | cancelled
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_by INTEGER,
    decided_role TEXT,                      -- guardian | mentor | manager | council
    decided_at TEXT,
    decision_note TEXT,
    used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_minor_spend_minor ON minor_spend_requests(minor_user_id, status);
CREATE INDEX IF NOT EXISTS idx_minor_spend_route ON minor_spend_requests(route, status, created_at);
"""

AGE_CHECK_SCHEMA = """
CREATE TABLE IF NOT EXISTS minor_age_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_change_id INTEGER NOT NULL,     -- profile_change_requests.id
    member_user_id INTEGER NOT NULL,
    old_dob TEXT,
    new_dob TEXT NOT NULL,
    lines TEXT NOT NULL,                    -- the age lines crossed, e.g. "18" or "18,25"
    direction TEXT NOT NULL,                -- up (older) | down (younger)
    status TEXT NOT NULL DEFAULT 'pending', -- pending | approved | declined | void
    first_by INTEGER NOT NULL,              -- staff member who approved the change first
    first_role TEXT,
    created_at TEXT NOT NULL,
    second_by INTEGER,                      -- a DIFFERENT staff member
    second_role TEXT,
    decided_at TEXT,
    decision_note TEXT
);
CREATE INDEX IF NOT EXISTS idx_minor_age_checks_pc ON minor_age_checks(profile_change_id, status);
"""


class MinorNotAllowed(PermissionError):
    """Raised when a member under 18 tries something that opens at 18."""


# ---- tables ----

def ensure_guardian_tables(conn) -> None:
    conn.executescript(GUARDIAN_SCHEMA)
    conn.execute("INSERT OR IGNORE INTO minor_policy_meta (key, value) VALUES ('family_link_tracking_since', ?)",
                 (_iso(_now()),))
    conn.commit()


def ensure_spend_tables(conn) -> None:
    conn.executescript(SPEND_SCHEMA)
    conn.commit()


def ensure_age_check_tables(conn) -> None:
    conn.executescript(AGE_CHECK_SCHEMA)
    conn.commit()


def ensure_tables(conn) -> None:
    ensure_guardian_tables(conn)
    ensure_spend_tables(conn)
    ensure_age_check_tables(conn)


def _table_exists(conn, name) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone())


# ---- time and age ----

def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def _parse_dob(dob):
    if dob is None:
        return None
    if isinstance(dob, dt.datetime):
        return dob.date()
    if isinstance(dob, dt.date):
        return dob
    try:
        return dt.date.fromisoformat(str(dob)[:10])
    except ValueError:
        return None


def age_on(dob, day: dt.date | None = None) -> int | None:
    """Whole years on `day` (today by default), or None when the date of birth is unknown."""
    d = _parse_dob(dob)
    if d is None:
        return None
    day = day or dt.date.today()
    return day.year - d.year - ((day.month, day.day) < (d.month, d.day))


def adult_from(dob) -> dt.date | None:
    """The 18th birthday. Someone born on 29 February becomes an adult on 1 March."""
    d = _parse_dob(dob)
    if d is None:
        return None
    try:
        return d.replace(year=d.year + ADULT_AGE)
    except ValueError:
        return dt.date(d.year + ADULT_AGE, 3, 1)


def _get(row, key):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def is_minor(user, day: dt.date | None = None) -> bool:
    """True for a real (non-demo) member under 18 on `day`. A missing or unreadable date of birth
    is not treated as a minor: registration has always required one, so that only happens for a
    damaged legacy row, which staff fix through a profile change."""
    if not user or _get(user, "is_demo"):
        return False
    a = age_on(_get(user, "dob"), day)
    return a is not None and a < ADULT_AGE


def _user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def is_minor_id(conn, user_id, day: dt.date | None = None) -> bool:
    return is_minor(_user(conn, user_id), day)


def require_adult(user, message: str, day: dt.date | None = None) -> None:
    if is_minor(user, day):
        raise MinorNotAllowed(message)


def require_adult_id(conn, user_id, message: str, day: dt.date | None = None) -> None:
    require_adult(_user(conn, user_id), message, day)


def _birthday_at(dob, years) -> dt.date | None:
    d = _parse_dob(dob)
    if d is None:
        return None
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return dt.date(d.year + years, 3, 1)


def can_vote_qpunch(user, day: dt.date | None = None) -> bool:
    """Old enough for Q-Punch voting (VOTING_AGE) on `day`. Demo accounts always are; a missing
    date of birth is not refused here (same reasoning as is_minor)."""
    if not user or _get(user, "is_demo"):
        return True
    a = age_on(_get(user, "dob"), day)
    return a is None or a >= VOTING_AGE


def vote_message() -> str:
    return MSG_VOTE.format(age=VOTING_AGE)


def require_qpunch_voter(user, day: dt.date | None = None) -> None:
    if not can_vote_qpunch(user, day):
        raise MinorNotAllowed(vote_message())


def require_qpunch_voter_id(conn, user_id, day: dt.date | None = None) -> None:
    require_qpunch_voter(_user(conn, user_id), day)


def status_for(user, day: dt.date | None = None) -> dict:
    """The fields /api/me adds: whether the member is under 18 and from which date they are not,
    whether they may vote in Q-Punch yet and from which date, and the voting age itself."""
    minor = is_minor(user, day)
    af = adult_from(_get(user, "dob")) if minor else None
    voter = can_vote_qpunch(user, day)
    vf = _birthday_at(_get(user, "dob"), VOTING_AGE) if not voter else None
    return {"is_minor": minor, "adult_from": af.isoformat() if af else None,
            "can_vote_qpunch": voter, "qpunch_vote_from": vf.isoformat() if vf else None,
            "voting_age": VOTING_AGE}


# ---- who reviews a minor's requests (M2) ----

def _village_of(user) -> str | None:
    import json
    try:
        loc = json.loads(_get(user, "present_location_json") or "{}")
    except ValueError:
        return None
    return (loc.get("village") or {}).get("id")


def village_has_council(conn, village_id, day: dt.date | None = None) -> bool:
    if not village_id or not _table_exists(conn, "village_council"):
        return False
    today = (day or dt.date.today()).isoformat()
    return bool(conn.execute(
        """SELECT 1 FROM village_council WHERE village_id = ? AND leadership_start <= ? AND leadership_end >= ?
             AND (male_head_user_id IS NOT NULL OR female_head_user_id IS NOT NULL)""",
        (village_id, today, today)).fetchone())


def reviewer_role(conn, viewer, minor, day: dt.date | None = None) -> str | None:
    """'mentor', 'council' or 'manager' when `viewer` may review this minor's guardian links and
    spend requests, else None. A viewer never reviews their own requests."""
    import staff_core
    if not viewer or not minor or viewer["id"] == minor["id"]:
        return None
    roles = staff_core.roles_for(conn, viewer, day)
    if any(r["role"] == "mentor" for r in roles):
        return "mentor"
    village = _village_of(minor)
    if not village:
        return None
    if any(r["role"] == "council" and r["level"] == "village" and r.get("head") and r["location_id"] == village
           for r in roles):
        return "council"
    if not village_has_council(conn, village, day) and any(
            r["role"] == "manager" and staff_core.location_covers(r["location_id"], village) for r in roles):
        return "manager"
    return None


def reviewer_villages(conn, viewer, day: dt.date | None = None):
    """(is_mentor, council_villages, manager_scopes) for listing review queues."""
    import staff_core
    roles = staff_core.roles_for(conn, viewer, day)
    mentor = any(r["role"] == "mentor" for r in roles)
    heads = {r["location_id"] for r in roles if r["role"] == "council" and r["level"] == "village" and r.get("head")}
    managers = [r["location_id"] for r in roles if r["role"] == "manager"]
    return mentor, heads, managers


def _can_see_minor(conn, viewer, minor, day=None) -> bool:
    return reviewer_role(conn, viewer, minor, day) is not None


# ---- family links (M1) ----

def _self_node(conn, user_id):
    if not _table_exists(conn, "family_nodes"):
        return None
    return conn.execute("SELECT id, claimed_at, is_deceased FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone()


def record_unilateral_link(conn, target_user_id, acted_by_user_id, node_id=None) -> None:
    """Called by family_core.link_node_to_user(): someone linked target into a tree without asking."""
    if not target_user_id or target_user_id == acted_by_user_id:
        return
    # Plain execute, not executescript: executescript would commit the caller's open transaction.
    conn.execute("""CREATE TABLE IF NOT EXISTS family_unilateral_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT, target_user_id INTEGER NOT NULL,
        acted_by_user_id INTEGER NOT NULL, node_id INTEGER, created_at TEXT NOT NULL)""")
    conn.execute("INSERT INTO family_unilateral_links (target_user_id, acted_by_user_id, node_id, created_at) VALUES (?, ?, ?, ?)",
                 (target_user_id, acted_by_user_id, node_id, _iso(_now())))


def _tracking_since(conn) -> str | None:
    if not _table_exists(conn, "minor_policy_meta"):
        return None
    row = conn.execute("SELECT value FROM minor_policy_meta WHERE key = 'family_link_tracking_since'").fetchone()
    return row["value"] if row else None


def is_consensual_link(conn, a_user_id, b_user_id) -> bool:
    """True only when we can vouch that neither member was put into the tree by someone else:
    both own Family Tree places were claimed after tracking started, and neither member has ever
    been linked unilaterally. Links older than tracking cannot be told apart, so they count as
    unverified (the council confirms them once)."""
    since = _tracking_since(conn)
    if not since:
        return False
    for uid in (a_user_id, b_user_id):
        node = _self_node(conn, uid)
        if not node or not node["claimed_at"] or str(node["claimed_at"]) < since:
            return False
        if conn.execute("SELECT 1 FROM family_unilateral_links WHERE target_user_id = ? LIMIT 1", (uid,)).fetchone():
            return False
    return True


def family_relation(conn, minor_user_id, other_user_id):
    """The kinship relation dict of `other` as seen from the minor, or None if not in their tree."""
    other_node = _self_node(conn, other_user_id)
    if not other_node or not _self_node(conn, minor_user_id):
        return None
    import family_kinship
    try:
        return family_kinship.kinship_for(conn, minor_user_id, "en").relation(other_node["id"])
    except Exception as e:  # a damaged tree must never make the guardian flow crash
        print(f"[minor_core] kinship walk failed for {minor_user_id}: {e}")
        return None


def _is_close_family(rel) -> bool:
    return bool(rel) and not rel.get("inferred") and not rel.get("via_spouse") and rel.get("key") in CLOSE_FAMILY_KEYS


# ---- guardians ----

def _notify(conn, to_user_id, subject, body) -> None:
    try:
        import qmail_core
        qmail_core.send_system_message(conn, to_user_id, subject, body)
    except Exception as e:  # a missed notice never blocks the action
        print(f"[minor_core] notify failed: {e}")


def _resolve_member(conn, raw) -> int:
    import family_core
    return family_core._resolve_target_user_id(conn, raw)


def _open_links(conn, minor_user_id):
    return conn.execute(
        "SELECT * FROM minor_guardians WHERE minor_user_id = ? AND status IN ('invited', 'awaiting_council', 'active') ORDER BY id",
        (minor_user_id,)).fetchall()


def _link(conn, link_id):
    row = conn.execute("SELECT * FROM minor_guardians WHERE id = ?", (link_id,)).fetchone()
    if not row:
        raise LookupError("Guardian link not found")
    return row


def _member_usable(u) -> bool:
    return bool(u) and not _get(u, "is_removed") and not _get(u, "erased_at") and not _get(u, "is_demo")


def invite_guardian(conn, minor_user_id, target) -> dict:
    """The minor asks an elder (by Public ID) to be their guardian."""
    ensure_tables(conn)
    minor = _user(conn, minor_user_id)
    if not is_minor(minor):
        raise ValueError("Only members under 18 choose a guardian.")
    elder_id = _resolve_member(conn, target)
    elder = _user(conn, elder_id)
    if elder_id == minor_user_id:
        raise ValueError("You can't be your own guardian.")
    if not _member_usable(elder):
        raise ValueError("No member found with that Public ID")
    age = age_on(elder["dob"])
    if age is None or age < GUARDIAN_MIN_AGE:
        raise ValueError("A guardian must be aged 25 or over.")
    node = _self_node(conn, elder_id)
    if node and node["is_deceased"]:
        raise ValueError("No member found with that Public ID")
    import safety_core
    if safety_core.has_blocked(conn, minor_user_id, elder_id) or safety_core.has_blocked(conn, elder_id, minor_user_id):
        raise ValueError("You can't ask this member.")
    open_links = _open_links(conn, minor_user_id)
    if any(link["guardian_user_id"] == elder_id for link in open_links):
        raise ValueError("You have already asked this member.")
    if len(open_links) >= MAX_ACTIVE_GUARDIANS:
        raise ValueError("You can have at most 2 guardians. End one first.")
    rel = family_relation(conn, minor_user_id, elder_id)
    close = _is_close_family(rel)
    needs_council = not (close and is_consensual_link(conn, minor_user_id, elder_id))
    cur = conn.execute(
        """INSERT INTO minor_guardians (minor_user_id, guardian_user_id, basis, relation, needs_council, status, created_at)
           VALUES (?, ?, ?, ?, ?, 'invited', ?)""",
        (minor_user_id, elder_id, "close_family" if close else "chosen", (rel or {}).get("label"),
         1 if needs_council else 0, _iso(_now())))
    conn.commit()
    _notify(conn, elder_id, "Guardian request",
            f"{minor['name']} has asked you to be their guardian on Qumanity. A guardian approves or declines "
            "when they want to spend Qoins. Open Guardians and Qoins from your dashboard to accept or decline.")
    return public_link(conn, _link(conn, cur.lastrowid))


def respond_to_invite(conn, guardian_user_id, link_id, accept: bool) -> dict:
    link = _link(conn, link_id)
    if link["guardian_user_id"] != guardian_user_id:
        raise PermissionError("This request is not for you.")
    if link["status"] != "invited":
        raise ValueError("This request has already been answered.")
    minor = _user(conn, link["minor_user_id"])
    if not is_minor(minor):
        _end(conn, link, None, "turned_18")
        raise ValueError("This member is no longer under 18.")
    elder = _user(conn, guardian_user_id)
    age = age_on(elder["dob"]) if elder else None
    if accept and (age is None or age < GUARDIAN_MIN_AGE):
        raise ValueError("A guardian must be aged 25 or over.")
    now = _iso(_now())
    if not accept:
        status = "declined"
    else:
        status = "awaiting_council" if link["needs_council"] else "active"
    conn.execute("UPDATE minor_guardians SET status = ?, responded_at = ? WHERE id = ?", (status, now, link_id))
    conn.commit()
    if status == "active":
        _notify(conn, minor["id"], "Your guardian accepted",
                f"{elder['name']} is now your guardian. They can approve your Qoin spending.")
    elif status == "awaiting_council":
        _notify(conn, minor["id"], "Your guardian accepted",
                f"{elder['name']} accepted. Your village council will now confirm them before they can approve spending.")
    else:
        _notify(conn, minor["id"], "Guardian request declined", f"{elder['name']} declined to be your guardian.")
    return public_link(conn, _link(conn, link_id))


def review_link(conn, viewer, link_id, approve: bool, note=None) -> dict:
    """The council (or its stand-in) confirms or refuses an accepted guardian. Returns the link
    plus 'role' (the reviewer's role) for the caller's audit log entry."""
    link = _link(conn, link_id)
    minor = _user(conn, link["minor_user_id"])
    role = reviewer_role(conn, viewer, minor)
    if not role:
        raise PermissionError("You can't review this member's requests.")
    if link["status"] != "awaiting_council":
        raise ValueError("This guardian is not waiting for confirmation.")
    if viewer["id"] == link["guardian_user_id"]:
        raise PermissionError("You can't confirm yourself as a guardian.")
    status = "active" if approve else "refused"
    conn.execute(
        """UPDATE minor_guardians SET status = ?, confirmed_by = ?, confirmed_role = ?, confirmed_at = ?, confirm_note = ?
           WHERE id = ?""",
        (status, viewer["id"], role, _iso(_now()), (str(note or "").strip()[:MAX_NOTE]) or None, link_id))
    conn.commit()
    elder = _user(conn, link["guardian_user_id"])
    if approve:
        _notify(conn, minor["id"], "Your guardian is confirmed", f"{elder['name']} is now your guardian.")
        _notify(conn, elder["id"], "Guardian confirmed", f"You are now {minor['name']}'s guardian on Qumanity.")
    else:
        _notify(conn, minor["id"], "Guardian not confirmed",
                f"Your council did not confirm {elder['name']} as your guardian. You can ask someone else or ask the council directly.")
        _notify(conn, elder["id"], "Guardian not confirmed", f"The council did not confirm you as {minor['name']}'s guardian.")
    out = public_link(conn, _link(conn, link_id))
    out["role"] = role
    return out


def _end(conn, link, actor_id, reason) -> None:
    conn.execute("UPDATE minor_guardians SET status = 'ended', ended_at = ?, ended_by = ?, end_reason = ? WHERE id = ?",
                 (_iso(_now()), actor_id, reason, link["id"]))
    conn.commit()


def end_link(conn, actor, link_id) -> dict:
    """The minor, the guardian or a reviewer ends an open link (an invite is withdrawn the same
    way). Returns the link plus 'by' (minor | guardian | mentor | council | manager)."""
    link = _link(conn, link_id)
    if link["status"] not in ("invited", "awaiting_council", "active"):
        raise ValueError("This guardian link has already ended.")
    if actor["id"] == link["minor_user_id"]:
        by = "minor"
    elif actor["id"] == link["guardian_user_id"]:
        by = "guardian"
    else:
        by = reviewer_role(conn, actor, _user(conn, link["minor_user_id"]))
        if not by:
            raise PermissionError("You can't change this guardian link.")
    _end(conn, link, actor["id"], by if by in ("minor", "guardian") else "reviewer")
    other = link["guardian_user_id"] if by == "minor" else link["minor_user_id"]
    _notify(conn, other, "Guardian link ended", "A guardian link on your Qumanity account has ended.")
    if by not in ("minor", "guardian"):
        _notify(conn, link["guardian_user_id"], "Guardian link ended", "A guardian link on your Qumanity account has ended.")
    out = public_link(conn, _link(conn, link_id))
    out["by"] = by
    return out


def active_guardian_ids(conn, minor_user_id) -> list:
    """Guardians who can approve right now: link active, guardian's account usable, minor still
    under 18."""
    if not _table_exists(conn, "minor_guardians"):
        return []
    minor = _user(conn, minor_user_id)
    if not is_minor(minor):
        return []
    out = []
    for link in conn.execute("SELECT guardian_user_id FROM minor_guardians WHERE minor_user_id = ? AND status = 'active'",
                             (minor_user_id,)):
        g = _user(conn, link["guardian_user_id"])
        node = _self_node(conn, link["guardian_user_id"])
        if _member_usable(g) and not (node and node["is_deceased"]):
            out.append(g["id"])
    return out


def is_guardian_of(conn, guardian_user_id, minor_user_id) -> bool:
    return guardian_user_id in active_guardian_ids(conn, minor_user_id)


def public_link(conn, link) -> dict:
    minor = _user(conn, link["minor_user_id"])
    elder = _user(conn, link["guardian_user_id"])
    return {
        "id": link["id"], "status": link["status"], "basis": link["basis"], "relation": link["relation"],
        "needs_council": bool(link["needs_council"]), "created_at": link["created_at"],
        "minor": {"user_id": minor["id"], "name": minor["name"], "public_id": _get(minor, "public_id_12")} if minor else None,
        "guardian": {"user_id": elder["id"], "name": elder["name"], "public_id": _get(elder, "public_id_12")} if elder else None,
        "ended_at": link["ended_at"], "end_reason": link["end_reason"],
    }


def links_for_minor(conn, minor_user_id) -> list:
    if not _table_exists(conn, "minor_guardians"):
        return []
    return [public_link(conn, r) for r in conn.execute(
        "SELECT * FROM minor_guardians WHERE minor_user_id = ? ORDER BY id DESC LIMIT 20", (minor_user_id,))]


def links_for_guardian(conn, guardian_user_id) -> list:
    if not _table_exists(conn, "minor_guardians"):
        return []
    return [public_link(conn, r) for r in conn.execute(
        """SELECT * FROM minor_guardians WHERE guardian_user_id = ? AND status IN ('invited', 'awaiting_council', 'active')
           ORDER BY id DESC""", (guardian_user_id,))]


# ---- spend requests ----

_PURPOSE_RE = re.compile(r"^case:(\d+)$")


# Watching another place for Qoins (location_access_core, 28 Dec 2026): "watch:<Location ID>:<days>".
_WATCH_PURPOSE_RE = re.compile(r"^watch:([A-Za-z0-9_./-]{1,60}):(1|7|30)$")


def _check_purpose(conn, minor_user_id, purpose) -> str:
    purpose = str(purpose or "").strip()
    if _WATCH_PURPOSE_RE.match(purpose):
        return purpose
    m = _PURPOSE_RE.match(purpose)
    if not m:
        raise ValueError("Choose what the Qoins are for.")
    if _table_exists(conn, "qumanity_cases"):
        case = conn.execute("SELECT member_user_id FROM qumanity_cases WHERE id = ?", (int(m.group(1)),)).fetchone()
        if not case or case["member_user_id"] != minor_user_id:
            raise ValueError("Choose one of your own service requests.")
    return purpose


def _expire_old(conn) -> None:
    conn.execute("UPDATE minor_spend_requests SET status = 'expired' WHERE status IN ('pending', 'approved') AND expires_at < ?",
                 (_iso(_now()),))


def _spend(conn, request_id):
    row = conn.execute("SELECT * FROM minor_spend_requests WHERE id = ?", (request_id,)).fetchone()
    if not row:
        raise LookupError("Spend request not found")
    return row


def request_spend(conn, minor_user_id, amount, purpose, note=None) -> dict:
    ensure_tables(conn)
    minor = _user(conn, minor_user_id)
    if not is_minor(minor):
        raise ValueError("Only members under 18 need approval to spend Qoins.")
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        raise ValueError("Enter a whole number of Qoins.")
    if amount <= 0:
        raise ValueError("Enter a whole number of Qoins.")
    purpose = _check_purpose(conn, minor_user_id, purpose)
    _expire_old(conn)
    if conn.execute("SELECT 1 FROM minor_spend_requests WHERE minor_user_id = ? AND purpose = ? AND status IN ('pending', 'approved')",
                    (minor_user_id, purpose)).fetchone():
        raise ValueError("You already have a request open for this.")
    guardians = active_guardian_ids(conn, minor_user_id)
    route = "guardian" if guardians else "council"
    if route == "council" and amount > COUNCIL_MAX_PER_REQUEST:
        raise ValueError(f"The council can approve at most {COUNCIL_MAX_PER_REQUEST} Qoins at a time.")
    now = _now()
    cur = conn.execute(
        """INSERT INTO minor_spend_requests (minor_user_id, amount, purpose, note, route, status, created_at, expires_at)
           VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)""",
        (minor_user_id, amount, purpose, (str(note or "").strip()[:MAX_NOTE]) or None, route, _iso(now),
         _iso(now + dt.timedelta(days=REQUEST_EXPIRY_DAYS))))
    conn.commit()
    for g in guardians:
        _notify(conn, g, "Spend request", f"{minor['name']} asks to spend {amount} Qoins. "
                "Open Guardians and Qoins from your dashboard to approve or decline.")
    return public_spend(conn, _spend(conn, cur.lastrowid))


def _council_month_total(conn, minor_user_id, now) -> int:
    start = now.strftime("%Y-%m-01")
    return conn.execute(
        """SELECT COALESCE(SUM(amount), 0) FROM minor_spend_requests WHERE minor_user_id = ? AND route = 'council'
             AND status IN ('approved', 'used') AND decided_at >= ?""", (minor_user_id, start)).fetchone()[0]


def decide_spend(conn, viewer, request_id, approve: bool, note=None) -> dict:
    """A guardian (guardian route) or a reviewer (council route) approves or declines. Returns
    the request plus 'role' for the caller's audit entry."""
    _expire_old(conn)
    req = _spend(conn, request_id)
    if req["status"] != "pending":
        raise ValueError("This request is no longer waiting.")
    minor = _user(conn, req["minor_user_id"])
    if not is_minor(minor):
        conn.execute("UPDATE minor_spend_requests SET status = 'cancelled' WHERE id = ?", (request_id,))
        conn.commit()
        raise ValueError("This member is no longer under 18.")
    if req["route"] == "guardian":
        if not is_guardian_of(conn, viewer["id"], minor["id"]):
            raise PermissionError("Only this member's guardian can decide this request.")
        role = "guardian"
    else:
        role = reviewer_role(conn, viewer, minor)
        if not role:
            raise PermissionError("You can't review this member's requests.")
        if approve and _council_month_total(conn, minor["id"], _now()) + req["amount"] > COUNCIL_MAX_PER_MONTH:
            raise ValueError(f"The council can approve at most {COUNCIL_MAX_PER_MONTH} Qoins a month for one member.")
    conn.execute(
        """UPDATE minor_spend_requests SET status = ?, decided_by = ?, decided_role = ?, decided_at = ?, decision_note = ?
           WHERE id = ?""",
        ("approved" if approve else "declined", viewer["id"], role, _iso(_now()),
         (str(note or "").strip()[:MAX_NOTE]) or None, request_id))
    conn.commit()
    _notify(conn, minor["id"], "Spend request " + ("approved" if approve else "declined"),
            f"Your request to spend {req['amount']} Qoins was {'approved' if approve else 'declined'}."
            + (f" It can be used for {REQUEST_EXPIRY_DAYS} days from when you asked." if approve else ""))
    out = public_spend(conn, _spend(conn, request_id))
    out["role"] = role
    return out


def cancel_spend(conn, minor_user_id, request_id) -> dict:
    req = _spend(conn, request_id)
    if req["minor_user_id"] != minor_user_id:
        raise PermissionError("This request is not yours.")
    if req["status"] not in ("pending", "approved"):
        raise ValueError("This request is no longer open.")
    conn.execute("UPDATE minor_spend_requests SET status = 'cancelled' WHERE id = ?", (request_id,))
    conn.commit()
    return public_spend(conn, _spend(conn, request_id))


def consume_spend_approval(conn, owner_id, amount, purpose) -> None:
    """Called by wallet_core.debit_qoins() for every debit from a member wallet. Does nothing for
    an adult. For a minor, uses up one approved, unexpired request for exactly this amount and
    purpose (in the caller's transaction; the caller commits), or raises MinorNotAllowed."""
    try:
        uid = int(owner_id)
    except (TypeError, ValueError):
        return
    user = _user(conn, uid)
    if not is_minor(user):
        return
    if not purpose or not _table_exists(conn, "minor_spend_requests"):
        raise MinorNotAllowed(MSG_SPEND)
    now = _iso(_now())
    row = conn.execute(
        """SELECT id FROM minor_spend_requests WHERE minor_user_id = ? AND purpose = ? AND amount = ? AND status = 'approved'
             AND expires_at >= ? ORDER BY id LIMIT 1""", (uid, purpose, int(amount), now)).fetchone()
    if not row:
        raise MinorNotAllowed(MSG_SPEND)
    conn.execute("UPDATE minor_spend_requests SET status = 'used', used_at = ? WHERE id = ?", (now, row["id"]))


def public_spend(conn, req) -> dict:
    minor = _user(conn, req["minor_user_id"])
    return {
        "id": req["id"], "ref": ref(req["id"]), "amount": req["amount"], "purpose": req["purpose"], "note": req["note"],
        "route": req["route"], "status": req["status"], "created_at": req["created_at"], "expires_at": req["expires_at"],
        "decided_role": req["decided_role"], "decided_at": req["decided_at"], "decision_note": req["decision_note"],
        "minor": {"user_id": minor["id"], "name": minor["name"]} if minor else None,
    }


def ref(request_id) -> str:
    return f"MS-{int(request_id):06d}"


def spends_for_minor(conn, minor_user_id) -> list:
    if not _table_exists(conn, "minor_spend_requests"):
        return []
    _expire_old(conn)
    conn.commit()
    return [public_spend(conn, r) for r in conn.execute(
        "SELECT * FROM minor_spend_requests WHERE minor_user_id = ? ORDER BY id DESC LIMIT 30", (minor_user_id,))]


def spends_for_guardian(conn, guardian_user_id) -> list:
    """Pending guardian-route requests from the minors this member is an active guardian of."""
    if not _table_exists(conn, "minor_spend_requests"):
        return []
    _expire_old(conn)
    conn.commit()
    out = []
    for link in conn.execute("SELECT DISTINCT minor_user_id FROM minor_guardians WHERE guardian_user_id = ? AND status = 'active'",
                             (guardian_user_id,)).fetchall():
        if not is_guardian_of(conn, guardian_user_id, link["minor_user_id"]):
            continue
        out += [public_spend(conn, r) for r in conn.execute(
            """SELECT * FROM minor_spend_requests WHERE minor_user_id = ? AND route = 'guardian' AND status = 'pending'
               ORDER BY id""", (link["minor_user_id"],))]
    return out


def ward_balance(conn, guardian_user_id, minor_user_id) -> int:
    """A guardian may see their ward's balance (never their messages)."""
    if not is_guardian_of(conn, guardian_user_id, minor_user_id):
        raise PermissionError("Only this member's guardian can see this.")
    import wallet_core
    return wallet_core.wallet_balance(conn, "user", str(minor_user_id))


# ---- review queue (Back Office) ----

def review_queue(conn, viewer) -> list:
    """Guardian links waiting for confirmation and council-route spend requests this viewer may
    review, oldest first. Each item: {kind: 'guardian'|'spend', id, ref, minor, created_at, ...}."""
    if not _table_exists(conn, "minor_guardians"):
        return []
    ensure_spend_tables(conn)
    _expire_old(conn)
    conn.commit()
    items = []
    for link in conn.execute("SELECT * FROM minor_guardians WHERE status = 'awaiting_council' ORDER BY id"):
        minor = _user(conn, link["minor_user_id"])
        if is_minor(minor) and _can_see_minor(conn, viewer, minor):
            item = public_link(conn, link)
            item.update(kind="guardian", ref=f"MG-{link['id']:06d}", village_id=_village_of(minor))
            items.append(item)
    for req in conn.execute("SELECT * FROM minor_spend_requests WHERE route = 'council' AND status = 'pending' ORDER BY id"):
        minor = _user(conn, req["minor_user_id"])
        if is_minor(minor) and _can_see_minor(conn, viewer, minor):
            item = public_spend(conn, req)
            item.update(kind="spend", village_id=_village_of(minor))
            items.append(item)
    if _table_exists(conn, "minor_age_checks"):
        for chk in conn.execute("SELECT * FROM minor_age_checks WHERE status = 'pending' ORDER BY id"):
            member = _user(conn, chk["member_user_id"])
            if chk["first_by"] != viewer["id"] and reviewer_role(conn, viewer, member):
                item = public_age_check(conn, chk)
                item.update(kind="age_check", minor=item["member"], village_id=_village_of(member))
                items.append(item)
    return items


def review_detail(conn, viewer, kind, item_id) -> dict:
    if kind == "guardian":
        link = _link(conn, item_id)
        minor = _user(conn, link["minor_user_id"])
        if not _can_see_minor(conn, viewer, minor):
            raise PermissionError("You can't review this member's requests.")
        out = public_link(conn, link)
        out.update(kind="guardian", ref=f"MG-{link['id']:06d}", minor_age=age_on(minor["dob"]),
                   guardian_age=age_on(_user(conn, link["guardian_user_id"])["dob"]),
                   other_guardians=[public_link(conn, r) for r in _open_links(conn, minor["id"]) if r["id"] != link["id"]])
        return out
    if kind == "spend":
        req = _spend(conn, item_id)
        minor = _user(conn, req["minor_user_id"])
        if not _can_see_minor(conn, viewer, minor):
            raise PermissionError("You can't review this member's requests.")
        out = public_spend(conn, req)
        out.update(kind="spend", minor_age=age_on(minor["dob"]),
                   council_month_total=_council_month_total(conn, minor["id"], _now()),
                   council_month_limit=COUNCIL_MAX_PER_MONTH, council_request_limit=COUNCIL_MAX_PER_REQUEST)
        return out
    if kind == "age_check":
        chk = _age_check(conn, item_id)
        member = _user(conn, chk["member_user_id"])
        if chk["first_by"] == viewer["id"] or not reviewer_role(conn, viewer, member):
            raise PermissionError("You can't review this member's requests.")
        out = public_age_check(conn, chk)
        out.update(kind="age_check", age_now=age_on(chk["old_dob"]), age_after=age_on(chk["new_dob"]))
        return out
    raise LookupError("Unknown request kind")


# ---- messaging limits (M7) ----

def _legacy_close_family(conn, minor_user_id, other_user_id, rel) -> bool:
    """A close-family link made before tracking started (migration 080), which we cannot verify
    either way. It counts for messages only when the relation is close blood family (parent,
    grandparent, sibling, uncle or aunt; not inferred, not through a spouse), at least one of the
    two Family Tree places was claimed before tracking began, and neither member has been linked
    into a tree by someone else since tracking began. The village council still confirms such a
    relative once before they can act as a guardian (invite_guardian)."""
    if not _is_close_family(rel):
        return False
    since = _tracking_since(conn)
    if not since:
        return False
    pre = False
    for uid in (minor_user_id, other_user_id):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'family_unilateral_links'").fetchone() and \
                conn.execute("SELECT 1 FROM family_unilateral_links WHERE target_user_id = ? LIMIT 1", (uid,)).fetchone():
            return False
        node = _self_node(conn, uid)
        if node and node["claimed_at"] and str(node["claimed_at"]) < since:
            pre = True
    return pre


def family_contact_ok(conn, minor_user_id, other_user_id) -> bool:
    """Family counts for messages only when we can trust the link: both members agreed to their
    places (is_consensual_link), or it is a pre-tracking close-family link (_legacy_close_family).
    A tree admin who links a child into their own tree without asking does not get to message
    them."""
    rel = family_relation(conn, minor_user_id, other_user_id)
    if not rel:
        return False
    return is_consensual_link(conn, minor_user_id, other_user_id) or _legacy_close_family(conn, minor_user_id, other_user_id, rel)


def contact_allowed(conn, a_user_id, b_user_id) -> bool:
    """May these two members message each other? Always yes between adults. When one is a minor,
    the other must be an ACTIVE guardian (accepted and, where needed, confirmed by the council; an
    invitation alone is not enough), someone who reviews the minor's requests, or family whose
    link we can trust (family_contact_ok)."""
    a, b = _user(conn, a_user_id), _user(conn, b_user_id)
    for minor, other in ((a, b), (b, a)):
        if not is_minor(minor) or not other:
            continue
        if _table_exists(conn, "minor_guardians") and conn.execute(
                """SELECT 1 FROM minor_guardians WHERE minor_user_id = ? AND guardian_user_id = ? AND status = 'active'""",
                (minor["id"], other["id"])).fetchone():
            continue
        if reviewer_role(conn, other, minor):
            continue
        if family_contact_ok(conn, minor["id"], other["id"]):
            continue
        return False
    return True


def require_contact(conn, from_user_id, to_user_id) -> None:
    if contact_allowed(conn, from_user_id, to_user_id):
        return
    raise MinorNotAllowed(MSG_CONTACT_MINOR if is_minor_id(conn, from_user_id) else MSG_CONTACT_OTHER)


# ---- date of birth changes (M9): two different staff members ----

def dob_change_lines(old_dob, new_dob, day: dt.date | None = None) -> dict | None:
    """{'lines': [18, 25], 'direction': 'up'|'down'} when a date-of-birth change moves someone
    across age 18 or 25 today (AGE_LINES), else None."""
    old_age, new_age = age_on(old_dob, day), age_on(new_dob, day)
    if old_age is None or new_age is None or old_age == new_age:
        return None
    lo, hi = sorted((old_age, new_age))
    lines = [n for n in AGE_LINES if lo < n <= hi]
    if not lines:
        return None
    return {"lines": lines, "direction": "up" if new_age > old_age else "down"}


def age_check_ref(check_id) -> str:
    return f"MA-{check_id:06d}"


def _age_check(conn, check_id):
    ensure_age_check_tables(conn)
    row = conn.execute("SELECT * FROM minor_age_checks WHERE id = ?", (check_id,)).fetchone()
    if not row:
        raise LookupError("Request not found")
    return row


def age_check_for(conn, profile_change_id):
    """The newest live (pending or approved) second-approval record for a profile change, or None."""
    ensure_age_check_tables(conn)
    return conn.execute(
        """SELECT * FROM minor_age_checks WHERE profile_change_id = ? AND status IN ('pending', 'approved')
             ORDER BY id DESC LIMIT 1""", (profile_change_id,)).fetchone()


def public_age_check(conn, row) -> dict:
    member = _user(conn, row["member_user_id"])
    first = _user(conn, row["first_by"])
    second = _user(conn, row["second_by"]) if row["second_by"] else None
    return {"id": row["id"], "ref": age_check_ref(row["id"]), "profile_change_id": row["profile_change_id"],
            "member": {"id": row["member_user_id"], "name": member["name"] if member else None},
            "old_dob": row["old_dob"], "new_dob": row["new_dob"],
            "lines": [int(x) for x in row["lines"].split(",")], "direction": row["direction"],
            "status": row["status"], "first_by": first["name"] if first else None, "first_role": row["first_role"],
            "second_by": second["name"] if second else None, "second_role": row["second_role"],
            "created_at": row["created_at"], "decided_at": row["decided_at"], "decision_note": row["decision_note"]}


def gate_dob_change(conn, profile_change_id, member_user_id, old_dob, new_dob, staff_id, staff_role,
                    day: dt.date | None = None) -> dict:
    """Called when a staff member approves a profile change that sets a date of birth. Answers
    {'proceed': True} when the change crosses no age line or a DIFFERENT staff member has already
    given the second approval (here or in the Under-18 requests queue). Otherwise records this
    approval as the first one and answers {'proceed': False, 'check': {...}}: the change waits.
    The caller commits."""
    crossing = dob_change_lines(old_dob, new_dob, day)
    if not crossing:
        return {"proceed": True}
    ensure_age_check_tables(conn)
    check = age_check_for(conn, profile_change_id)
    if check and check["new_dob"] != new_dob:      # the request changed under us: start again
        conn.execute("UPDATE minor_age_checks SET status = 'void' WHERE id = ?", (check["id"],))
        check = None
    if check and check["status"] == "approved":
        return {"proceed": True, "check": public_age_check(conn, check)}
    if check and check["status"] == "pending":
        if check["first_by"] == staff_id:
            return {"proceed": False, "check": public_age_check(conn, check), "already": True}
        conn.execute("""UPDATE minor_age_checks SET status = 'approved', second_by = ?, second_role = ?, decided_at = ?
                          WHERE id = ?""", (staff_id, staff_role, _iso(_now()), check["id"]))
        return {"proceed": True, "check": public_age_check(conn, _age_check(conn, check["id"])), "second": True}
    cur = conn.execute(
        """INSERT INTO minor_age_checks (profile_change_id, member_user_id, old_dob, new_dob, lines, direction,
                                         first_by, first_role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (profile_change_id, member_user_id, old_dob, new_dob, ",".join(str(n) for n in crossing["lines"]),
         crossing["direction"], staff_id, staff_role, _iso(_now())))
    return {"proceed": False, "check": public_age_check(conn, _age_check(conn, cur.lastrowid)), "opened": True}


def void_age_checks(conn, profile_change_id) -> None:
    """A rejected profile change closes any second-approval record it had. The caller commits."""
    if _table_exists(conn, "minor_age_checks"):
        conn.execute("UPDATE minor_age_checks SET status = 'void' WHERE profile_change_id = ? AND status IN ('pending', 'approved')",
                     (profile_change_id,))


def decide_age_check(conn, viewer, check_id, approve: bool, note=None) -> dict:
    """The second staff member (the Mentor, a sitting head of the member's village, or a covering
    Manager where no council sits; never the first approver) approves or declines from the
    Under-18 requests queue. Approving does not change the profile yet: the change is applied when
    someone with authority over the profile change approves it again in Profile changes."""
    check = _age_check(conn, check_id)
    if check["status"] != "pending":
        raise ValueError("This request has already been decided.")
    if check["first_by"] == viewer["id"]:
        raise PermissionError("A second staff member must give this approval.")
    member = _user(conn, check["member_user_id"])
    role = reviewer_role(conn, viewer, member)
    if not role:
        raise PermissionError("You can't review this member's requests.")
    note = (note or "").strip()[:MAX_NOTE] or None
    conn.execute("""UPDATE minor_age_checks SET status = ?, second_by = ?, second_role = ?, decided_at = ?, decision_note = ?
                      WHERE id = ?""", ("approved" if approve else "declined", viewer["id"], role, _iso(_now()), note, check_id))
    conn.commit()
    _notify(conn, check["first_by"], "Date of birth change: second approval",
            ("A second staff member approved the date of birth change. Open Profile changes and approve it to apply it."
             if approve else "A second staff member declined the date of birth change. It has not been applied."))
    out = public_age_check(conn, _age_check(conn, check_id))
    out["role"] = role
    return out


# ---- the daily sweep ----

def sweep(conn, day: dt.date | None = None) -> dict:
    """Daily: close guardian links of members who turned 18 and cancel their open requests (all
    rules already lift on the birthday itself; this only tidies the records)."""
    if not _table_exists(conn, "minor_guardians"):
        return {"links_ended": 0, "requests_cancelled": 0}
    ensure_spend_tables(conn)
    ended = cancelled = 0
    for link in conn.execute("SELECT * FROM minor_guardians WHERE status IN ('invited', 'awaiting_council', 'active')").fetchall():
        minor = _user(conn, link["minor_user_id"])
        if not minor or not is_minor(minor, day):
            reason = "turned_18" if minor and not _get(minor, "erased_at") else "account_closed"
            conn.execute("UPDATE minor_guardians SET status = 'ended', ended_at = ?, end_reason = ? WHERE id = ?",
                         (_iso(_now()), reason, link["id"]))
            ended += 1
    for req in conn.execute("SELECT id, minor_user_id FROM minor_spend_requests WHERE status IN ('pending', 'approved')").fetchall():
        if not is_minor(_user(conn, req["minor_user_id"]), day):
            conn.execute("UPDATE minor_spend_requests SET status = 'cancelled' WHERE id = ?", (req["id"],))
            cancelled += 1
    _expire_old(conn)
    conn.commit()
    return {"links_ended": ended, "requests_cancelled": cancelled}
