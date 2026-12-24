"""Council stamp system (2026-12-24): one authority stamp per role holder, and the approval record
that makes a Q-Card valid.

Owner-approved design (22 Dec 2026, decisions S1-S9, plan "Qumanity council stamp system"):

  Role      Code              Example        Turning bands on the rubber stamp   Ink
  agent     QA-<state>-NNNN   QA-OR-0007     state engraved + 9 location wheels  blue
  manager   QM-<scope>-NNNN   QM-OR-0003     none (scope printed)                violet
  nayak     QN-<state>-NNNN   QN-OR-0012     same as agent                       green
  nayika    QNK-<state>-NNNN  QNK-OR-0012    same as agent                       green
  mentor    QMT-NNNN          QMT-0001       none (INDIA printed)                saffron
  founder   QF-NNNN           QF-0001        none (EARTH printed)                kumkum red

A code is an authority identifier only. It is never derived from a Private ID, PIN, Public ID or
Account ID: numbers come from a counter per prefix (and per state for the state-coded roles) and
are never reused, even after a revocation. `<state>` is the two letters after the zone in the
holder's Location ID (ES.OR -> OR, CS.DL -> DL). A Manager above State level gets IN (India,
a zone or the country) or GL (anything wider).

Ink on a card proves nothing by itself: anyone can carve a rubber stamp with a made-up code. A
card counts only when member_verifications holds an approval that names a live stamp whose holder
was allowed to approve that member's place at that moment. The checks (verify_member):

  1. the member exists (Public ID), and the Account ID written on the card matches, when given;
  2. the stamp code exists;
  3. the person recording is the stamp's holder (and is not approving their own card, except the
     Founder);
  4. the stamp is not revoked, not past valid_until (a council head's term end), and the holder
     still holds that role at that place right now (staff_core.roles_for);
  5. the member's present location is inside the role's scope (scope_allows);
  6. for band stamps (agent, nayak, nayika) the location band equals the member's present location.

Scope rules: agent = own place and everything inside it, plus the rest of the agent's tehsil (D7;
the cross-tehsil neighbour rule waits for the staff-kept location_neighbours table); nayak/nayika
= their council's place; manager/mentor = their staff_roles place (staff_core.location_covers);
founder = anywhere, Global Accounts included.

Who issues and revokes: the Founder issues every stamp (the Founder seal only to a founder). A
granted Mentor issues any stamp except a Founder seal. A Manager issues and revokes Agent, Nayak
and Nayika stamps inside their area. Revoking for "misuse" flags every approval that stamp made, so
the Back Office can list those members for re-verification; "lost", "stolen" and "role_ended"
leave earlier approvals standing, because each was checked when it was made.

Every issue, revoke, replace and approval writes a staff_actions row (staff_core.log_action).
Tables: role_stamps, member_verifications (migration 069); cached columns on users (migration 070).
"""
from __future__ import annotations

import datetime as dt
import json
import re

import staff_core

ROLES = ("agent", "manager", "nayak", "nayika", "mentor", "founder")
PREFIX = {"agent": "QA", "manager": "QM", "nayak": "QN", "nayika": "QNK", "mentor": "QMT", "founder": "QF"}
STATE_CODED = ("agent", "manager", "nayak", "nayika")
BAND_ROLES = ("agent", "nayak", "nayika")
INK = {"agent": "blue", "manager": "violet", "nayak": "green", "nayika": "green", "mentor": "saffron",
       "founder": "kumkum red"}
ROLE_LABELS = {"agent": "Agent", "manager": "Manager", "nayak": "Nayak", "nayika": "Nayika", "mentor": "Mentor",
               "founder": "Founder"}
REVOKE_REASONS = ("lost", "stolen", "misuse", "role_ended")
REPLACE_REASONS = ("lost", "stolen", "misuse")
MANAGER_ISSUES = ("agent", "nayak", "nayika")
VERIFY_OUTCOMES = ("verified", "rejected")
MEMBER_STATUSES = ("verified", "rejected", "reverify")

CODE_RE = re.compile(r"^(?:(QA|QM|QN|QNK)-([A-Z]{2})-(\d{4})|(QMT|QF)-(\d{4}))$")
_STATE_RE = re.compile(r"^[A-Z]{2}$")
_LEVELS = ("continent", "country", "zone", "state", "district", "tehsil", "village")

SCHEMA = """
CREATE TABLE IF NOT EXISTS role_stamps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stamp_code TEXT NOT NULL UNIQUE,        -- QA-OR-0007; printed on the rubber stamp
    prefix TEXT NOT NULL,                   -- QA | QM | QN | QNK | QMT | QF
    region TEXT NOT NULL DEFAULT '',        -- OR, DL, IN, GL; '' for QMT/QF
    seq INTEGER NOT NULL,                   -- counter per (prefix, region), never reused
    role TEXT NOT NULL,                     -- agent | manager | nayak | nayika | mentor | founder
    user_id INTEGER NOT NULL,               -- the holder
    scope_level TEXT NOT NULL,              -- earth | country | zone | state | district | tehsil | village
    scope_location_id TEXT NOT NULL,        -- 'EARTH' or a Location ID
    source_ref TEXT,                        -- agents:<id> | staff_roles:<id> | village_council:<village>:<sign>:<year> | founder
    valid_from TEXT NOT NULL,               -- YYYY-MM-DD
    valid_until TEXT,                       -- YYYY-MM-DD, a council head's term end; NULL = no end
    issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    issued_by INTEGER,
    note TEXT,
    revoked_at TEXT,
    revoked_by INTEGER,
    revoke_reason TEXT,                     -- lost | stolen | misuse | role_ended
    revoke_note TEXT,
    replaced_by_code TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_role_stamps_seq ON role_stamps(prefix, region, seq);
CREATE INDEX IF NOT EXISTS idx_role_stamps_user ON role_stamps(user_id, revoked_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_role_stamps_active
    ON role_stamps(user_id, role, scope_location_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS member_verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,               -- the member whose card was stamped
    stamp_code TEXT NOT NULL,
    verified_by_role TEXT NOT NULL,
    verified_by_user_id INTEGER NOT NULL,
    verified_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    outcome TEXT NOT NULL,                  -- verified | rejected
    member_location_id TEXT,                -- the member's present location at the time
    location_id_stamped TEXT,               -- what the location band was set to (band stamps)
    account_id_checked TEXT,                -- the Account ID read off the card, when given
    card_display_id TEXT,                   -- QC-000123, when the card has one
    note TEXT,
    status TEXT NOT NULL DEFAULT 'active',  -- active | superseded | flagged
    superseded_at TEXT,
    flagged_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_member_verifications_user ON member_verifications(user_id, status);
CREATE INDEX IF NOT EXISTS idx_member_verifications_stamp ON member_verifications(stamp_code);
"""

USER_COLUMNS = (
    ("verification_status", "TEXT"),       # NULL (never stamped) | verified | rejected | reverify
    ("verified_at", "TEXT"),
    ("verified_by_stamp_code", "TEXT"),
    ("verified_by_role", "TEXT"),
    ("verified_by_user_id", "INTEGER"),
)


class StampError(ValueError):
    """A message safe to show staff as-is."""


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    ensure_user_columns(conn)


def ensure_user_columns(conn) -> None:
    have = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    for name, kind in USER_COLUMNS:
        if name not in have:
            conn.execute(f"ALTER TABLE users ADD COLUMN {name} {kind}")
    conn.commit()


def _today(today=None) -> str:
    return (today or dt.date.today()).isoformat()


def _now() -> str:
    return dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def normalize_code(raw) -> str:
    return re.sub(r"\s+", "", str(raw or "")).upper()


def normalize_public_id(raw) -> str:
    return re.sub(r"\D", "", str(raw or ""))


def normalize_location(raw) -> str:
    return re.sub(r"\s+", "", str(raw or "")).upper()


def _normalize_account_id(raw) -> str:
    s = re.sub(r"\s+", "", str(raw or "")).upper()
    for prefix in ("O_AS_IND/", "0_AS_IND/", "O/AS/IND/"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s.replace("/", ".")


# ---- places ----

def present_location_id(user) -> str | None:
    """The deepest Location ID in a member's present_location_json (a Global Account stops at its
    country)."""
    try:
        loc = json.loads(user["present_location_json"] or "{}")
    except (TypeError, ValueError):
        return None
    for lvl in reversed(_LEVELS):
        node = loc.get(lvl) if isinstance(loc, dict) else None
        if isinstance(node, dict) and node.get("id"):
            return node["id"]
    return None


def _present_tehsil_id(user) -> str | None:
    try:
        loc = json.loads(user["present_location_json"] or "{}")
    except (TypeError, ValueError):
        return None
    return ((loc or {}).get("tehsil") or {}).get("id")


def _current_id(conn, location_id):
    if not location_id:
        return location_id
    try:
        import location_history_core
        return location_history_core.resolve(conn, location_id) or location_id
    except Exception:
        return location_id


def _tehsil_of(conn, location_id) -> str | None:
    """The tehsil a village belongs to: from the place index when it is built, else the ID's
    own shape (a village ID is its tehsil's ID plus one segment)."""
    try:
        import search_core
        found = search_core.chain_for(conn, location_id) if search_core.attach(conn) and search_core.index_ready(conn) else None
    except Exception:
        found = None
    if found:
        tehsil = (found["chain"].get("tehsil") or {}).get("id")
        if tehsil:
            return tehsil
    return location_id.rsplit(".", 1)[0] if location_id and location_id.count(".") >= 4 else None


def region_for(role, scope_location_id) -> str:
    """The <state> part of a code: OR for ES.OR..., DL for CS.DL...; IN or GL for a Manager whose
    area is wider than one state."""
    if role not in STATE_CODED:
        return ""
    loc = (scope_location_id or "").upper()
    parts = loc.split(".")
    if len(parts) >= 2 and _STATE_RE.match(parts[1]):
        return parts[1]
    if role == "manager":
        if loc in ("O_AS_IND",) or loc.startswith("IND/"):
            return "IN"
        return "GL"
    raise StampError("A stamp for this role needs a place inside one Indian state")


# ---- who holds what ----

def holder_roles(conn, user, today=None) -> list:
    """The stamp roles `user` holds right now, each with the place it covers."""
    out = []
    for r in staff_core.roles_for(conn, user, today=today):
        if r["role"] == "mentor" and r.get("source") == "founder":
            out.append({"role": "founder", "level": "earth", "location_id": "EARTH", "source_ref": "founder",
                        "valid_until": None})
        elif r["role"] == "mentor":
            out.append({"role": "mentor", "level": r["level"], "location_id": r["location_id"],
                        "source_ref": f"staff_roles:{r.get('staff_role_id')}", "valid_until": None})
        elif r["role"] == "manager":
            out.append({"role": "manager", "level": r["level"], "location_id": r["location_id"],
                        "source_ref": f"staff_roles:{r.get('staff_role_id')}", "valid_until": None})
        elif r["role"] == "council" and r.get("head"):
            role = "nayak" if r.get("title") == "Nayak" else "nayika"
            out.append({"role": role, "level": r["level"], "location_id": r["location_id"],
                        "source_ref": f"{r.get('source')}:{r['location_id']}", "valid_until": r.get("term_end")})
        elif r["role"] == "agent":
            out.append({"role": "agent", "level": r["level"], "location_id": r["location_id"],
                        "source_ref": "agents", "valid_until": None})
    return out


def _holds(conn, user, role, scope_location_id, today=None) -> bool:
    scope = _current_id(conn, scope_location_id)
    return any(h["role"] == role and _current_id(conn, h["location_id"]) == scope
               for h in holder_roles(conn, user, today=today))


def _user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def _member_by_public_id(conn, public_id):
    pid = normalize_public_id(public_id)
    if len(pid) != 12:
        raise StampError("Enter the member's 12-digit Public ID")
    row = conn.execute("SELECT * FROM users WHERE public_id_12 = ?", (pid,)).fetchone()
    if not row or row["is_removed"]:
        raise LookupError("No member found with that Public ID")
    return row


def _actor_label(conn, actor) -> str | None:
    return staff_core.primary_role(staff_core.roles_for(conn, actor))


# ---- authority ----

def _manager_areas(conn, actor) -> list:
    return [r["location_id"] for r in staff_core.roles_for(conn, actor) if r["role"] == "manager"]


def _is_granted_mentor(conn, actor) -> bool:
    return any(r["role"] == "mentor" and r.get("source") != "founder" for r in staff_core.roles_for(conn, actor))


def can_issue(conn, actor, role, scope_location_id) -> bool:
    if staff_core.is_founder(actor):
        return True
    if role == "founder":
        return False
    if _is_granted_mentor(conn, actor):
        return True
    if role in MANAGER_ISSUES:
        return any(staff_core.location_covers(area, scope_location_id) for area in _manager_areas(conn, actor))
    return False


def can_revoke(conn, actor, stamp) -> bool:
    if staff_core.is_founder(actor):
        return True
    if stamp["role"] == "founder":
        return False
    if _is_granted_mentor(conn, actor):
        return True
    if stamp["role"] in MANAGER_ISSUES:
        return any(staff_core.location_covers(area, stamp["scope_location_id"]) for area in _manager_areas(conn, actor))
    return False


def issuable_roles(conn, actor) -> list:
    """Roles this person may issue stamps for (somewhere), in display order."""
    if staff_core.is_founder(actor):
        return list(ROLES)
    if _is_granted_mentor(conn, actor):
        return [r for r in ROLES if r != "founder"]
    if _manager_areas(conn, actor):
        return list(MANAGER_ISSUES)
    return []


# ---- reading stamps ----

def get_stamp(conn, code):
    ensure_tables(conn)
    return conn.execute("SELECT * FROM role_stamps WHERE stamp_code = ?", (normalize_code(code),)).fetchone()


def stamp_status(conn, stamp, today=None) -> str:
    """active | revoked | expired | role_ended."""
    if stamp["revoked_at"]:
        return "revoked"
    if stamp["valid_until"] and stamp["valid_until"] < _today(today):
        return "expired"
    holder = _user(conn, stamp["user_id"])
    if not holder or holder["is_removed"] or not _holds(conn, holder, stamp["role"], stamp["scope_location_id"], today):
        return "role_ended"
    return "active"


def _public(conn, stamp, today=None, with_status=True) -> dict:
    holder = _user(conn, stamp["user_id"])
    issuer = _user(conn, stamp["issued_by"]) if stamp["issued_by"] else None
    approvals = conn.execute("SELECT COUNT(*) FROM member_verifications WHERE stamp_code = ? AND outcome = 'verified'",
                             (stamp["stamp_code"],)).fetchone()[0]
    return {
        "stamp_code": stamp["stamp_code"], "role": stamp["role"], "ink": INK[stamp["role"]],
        "band": stamp["role"] in BAND_ROLES,
        "holder": {"user_id": stamp["user_id"], "name": holder["name"] if holder else None,
                   "public_id": holder["public_id_12"] if holder else None},
        "scope_level": stamp["scope_level"], "scope_location_id": stamp["scope_location_id"],
        "valid_from": stamp["valid_from"], "valid_until": stamp["valid_until"],
        "issued_at": stamp["issued_at"], "issued_by_name": issuer["name"] if issuer else None,
        "revoked_at": stamp["revoked_at"], "revoke_reason": stamp["revoke_reason"],
        "replaced_by_code": stamp["replaced_by_code"], "approvals": approvals,
        "status": stamp_status(conn, stamp, today) if with_status else None,
    }


def stamps_for_holder(conn, user_id, include_revoked=False, today=None) -> list:
    ensure_tables(conn)
    sql = "SELECT * FROM role_stamps WHERE user_id = ?"
    if not include_revoked:
        sql += " AND revoked_at IS NULL"
    return [_public(conn, s, today) for s in conn.execute(sql + " ORDER BY id DESC", (user_id,))]


def list_stamps(conn, actor, include_revoked=False, today=None) -> list:
    """Every stamp the viewer looks after: all for the Founder and Mentors, those inside a
    Manager's area for a Manager."""
    ensure_tables(conn)
    sql = "SELECT * FROM role_stamps"
    if not include_revoked:
        sql += " WHERE revoked_at IS NULL"
    rows = conn.execute(sql + " ORDER BY id DESC").fetchall()
    if staff_core.is_founder(actor) or _is_granted_mentor(conn, actor):
        visible = rows
    else:
        areas = _manager_areas(conn, actor)
        visible = [s for s in rows if s["role"] in MANAGER_ISSUES
                   and any(staff_core.location_covers(a, s["scope_location_id"]) for a in areas)]
    return [_public(conn, s, today) for s in visible]


# ---- issuing ----

def _pick_holding(conn, holder, role, scope_location_id, today):
    held = [h for h in holder_roles(conn, holder, today) if h["role"] == role]
    if scope_location_id:
        scope = _current_id(conn, normalize_location(scope_location_id))
        held = [h for h in held if _current_id(conn, h["location_id"]) == scope]
    name, role_label = holder["name"], ROLE_LABELS[role]
    if not held and scope_location_id:
        raise StampError(f"{name} does not hold the {role_label} role for that place")
    if not held:
        raise StampError(f"{name} does not hold the {role_label} role")
    if len(held) > 1:
        raise StampError(f"{name} is a {role_label} in more than one place. Enter the Location ID.")
    return held[0]


def _next_seq(conn, prefix, region) -> int:
    row = conn.execute("SELECT MAX(seq) FROM role_stamps WHERE prefix = ? AND region = ?", (prefix, region)).fetchone()
    return (row[0] or 0) + 1


def _format_code(prefix, region, seq) -> str:
    if seq > 9999:
        raise StampError("This code series is full")
    return f"{prefix}-{region}-{seq:04d}" if region else f"{prefix}-{seq:04d}"


def _close_expired(conn, user_id, role, scope_location_id, today):
    """A council head's earlier-term stamp that simply ran out is closed as role_ended, so the
    re-elected head can get the new term's stamp."""
    for s in conn.execute(
        "SELECT * FROM role_stamps WHERE user_id = ? AND role = ? AND scope_location_id = ? AND revoked_at IS NULL",
        (user_id, role, scope_location_id),
    ).fetchall():
        if s["valid_until"] and s["valid_until"] < _today(today):
            conn.execute("UPDATE role_stamps SET revoked_at = ?, revoke_reason = 'role_ended' WHERE id = ?", (_now(), s["id"]))


def issue_stamp(conn, actor, role, public_id, scope_location_id=None, note=None, preview=False, today=None,
                _replacing=None) -> dict:
    """Give a role holder their stamp code. `preview` checks everything and names the code the
    stamp would get, without saving."""
    ensure_tables(conn)
    if role not in ROLES:
        raise StampError("Choose a role")
    holder = _member_by_public_id(conn, public_id)
    if role == "founder" and not staff_core.is_founder(holder):
        raise StampError("Only a founder can hold the Founder seal")
    held = _pick_holding(conn, holder, role, scope_location_id, today)
    scope = held["location_id"]
    if not can_issue(conn, actor, role, scope):
        raise PermissionError("You can't issue this stamp")
    _close_expired(conn, holder["id"], role, scope, today)
    existing = conn.execute(
        "SELECT stamp_code FROM role_stamps WHERE user_id = ? AND role = ? AND scope_location_id = ? AND revoked_at IS NULL",
        (holder["id"], role, scope),
    ).fetchone()
    if existing and existing["stamp_code"] != _replacing:
        raise StampError(f"{holder['name']} already has stamp {existing['stamp_code']}. Revoke or replace it first.")
    prefix, region = PREFIX[role], region_for(role, scope)
    seq = _next_seq(conn, prefix, region)
    code = _format_code(prefix, region, seq)
    summary = {"stamp_code": code, "role": role, "ink": INK[role], "band": role in BAND_ROLES,
               "holder": {"user_id": holder["id"], "name": holder["name"], "public_id": holder["public_id_12"]},
               "scope_level": held["level"], "scope_location_id": scope, "valid_until": held["valid_until"]}
    if preview:
        conn.rollback()
        return {**summary, "preview": True}
    note = (str(note or "").strip()[:500]) or None
    conn.execute(
        """INSERT INTO role_stamps (stamp_code, prefix, region, seq, role, user_id, scope_level, scope_location_id,
                                    source_ref, valid_from, valid_until, issued_by, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (code, prefix, region, seq, role, holder["id"], held["level"], scope, held["source_ref"], _today(today),
         held["valid_until"], actor["id"], note),
    )
    staff_core.log_action(conn, actor["id"], _actor_label(conn, actor), "issue_stamp", "stamp", code,
                          location_id=scope, before=None,
                          after={"role": role, "holder_user_id": holder["id"], "holder": holder["name"],
                                 "scope": scope, "replacing": _replacing},
                          note=note, commit=False)
    conn.commit()
    return _public(conn, get_stamp(conn, code), today)


# ---- revoking ----

def _flag_approvals(conn, code):
    """A misused stamp's approvals are flagged; members whose current approval it was go back to
    'reverify'."""
    now = _now()
    rows = conn.execute("SELECT id, user_id FROM member_verifications WHERE stamp_code = ? AND status = 'active'",
                        (code,)).fetchall()
    for r in rows:
        conn.execute("UPDATE member_verifications SET status = 'flagged', flagged_at = ? WHERE id = ?", (now, r["id"]))
        conn.execute("UPDATE users SET verification_status = 'reverify' WHERE id = ? AND verified_by_stamp_code = ?",
                     (r["user_id"], code))
    return len(rows)


def revoke_stamp(conn, actor, code, reason, note=None, today=None, _commit=True) -> dict:
    ensure_tables(conn)
    stamp = get_stamp(conn, code)
    if not stamp:
        raise LookupError("No stamp has that code")
    if stamp["revoked_at"]:
        raise StampError(f"{stamp['stamp_code']} is already revoked")
    if reason not in REVOKE_REASONS:
        raise StampError("Choose why the stamp is revoked")
    if not can_revoke(conn, actor, stamp):
        raise PermissionError("You can't revoke this stamp")
    note = (str(note or "").strip()[:500]) or None
    conn.execute("UPDATE role_stamps SET revoked_at = ?, revoked_by = ?, revoke_reason = ?, revoke_note = ? WHERE id = ?",
                 (_now(), actor["id"], reason, note, stamp["id"]))
    flagged = _flag_approvals(conn, stamp["stamp_code"]) if reason == "misuse" else 0
    staff_core.log_action(conn, actor["id"], _actor_label(conn, actor), "revoke_stamp", "stamp", stamp["stamp_code"],
                          location_id=stamp["scope_location_id"],
                          before={"role": stamp["role"], "holder_user_id": stamp["user_id"]},
                          after={"revoked": True, "reason": reason, "approvals_flagged": flagged},
                          note=note, commit=False)
    if _commit:
        conn.commit()
    out = _public(conn, get_stamp(conn, stamp["stamp_code"]), today)
    out["approvals_flagged"] = flagged
    return out


def replace_stamp(conn, actor, code, reason, note=None, today=None) -> dict:
    """Lost, stolen or misused: revoke the old code and give the same holder the next number."""
    ensure_tables(conn)
    stamp = get_stamp(conn, code)
    if not stamp:
        raise LookupError("No stamp has that code")
    if reason not in REPLACE_REASONS:
        raise StampError("Choose why the stamp is replaced")
    holder = _user(conn, stamp["user_id"])
    if not can_issue(conn, actor, stamp["role"], stamp["scope_location_id"]):
        raise PermissionError("You can't issue this stamp")
    old = revoke_stamp(conn, actor, stamp["stamp_code"], reason, note, today, _commit=False)
    new = issue_stamp(conn, actor, stamp["role"], holder["public_id_12"], stamp["scope_location_id"],
                      note=f"Replaces {stamp['stamp_code']} ({reason})", today=today, _replacing=stamp["stamp_code"])
    conn.execute("UPDATE role_stamps SET replaced_by_code = ? WHERE id = ?", (new["stamp_code"], stamp["id"]))
    conn.commit()
    return {"old": {**_public(conn, get_stamp(conn, stamp["stamp_code"]), today),
                    "approvals_flagged": old["approvals_flagged"]}, "new": new}


# ---- approving a card ----

def scope_allows(conn, stamp, member) -> bool:
    """May this stamp approve this member? (rule 5)."""
    role, scope = stamp["role"], stamp["scope_location_id"]
    if role == "founder":
        return True
    member_loc = present_location_id(member)
    if not member_loc:
        return False
    import account_core
    try:
        public = account_core.account_access_type(json.loads(member["present_location_json"] or "{}")) == "public"
    except (TypeError, ValueError):
        public = False
    if not public and role != "mentor":
        return False
    if staff_core.location_covers(scope, member_loc):
        return True
    if role == "agent":
        tehsil = scope if stamp["scope_level"] == "tehsil" else _tehsil_of(conn, scope)
        if tehsil and (staff_core.location_covers(tehsil, member_loc) or _present_tehsil_id(member) == tehsil):
            return True
    return False


def _place_words(conn, location_id) -> str:
    try:
        import search_core
        p = search_core.place_by_id(conn, location_id) if location_id else None
    except Exception:
        p = None
    return f"{p['name']} ({location_id})" if p else (location_id or "an unknown place")


def verify_member(conn, actor, stamp_code, public_id, *, account_id=None, location_band=None, card_display_id=None,
                  outcome="verified", note=None, preview=False, today=None) -> dict:
    """Record that the stamp's holder checked this member in person and stamped (or turned down)
    their card. `preview` runs every check without saving."""
    ensure_tables(conn)
    if outcome not in VERIFY_OUTCOMES:
        raise StampError("Choose verified or rejected")
    member = _member_by_public_id(conn, public_id)
    if account_id and str(account_id).strip():
        if _normalize_account_id(account_id) != _normalize_account_id(member["account_id"]):
            raise StampError("The Account ID on the card does not match this member")
    stamp = get_stamp(conn, stamp_code)
    if not stamp:
        raise LookupError("No stamp has that code")
    if stamp["user_id"] != actor["id"]:
        raise PermissionError(f"Only the holder of {stamp['stamp_code']} can stamp with it")
    if member["id"] == actor["id"] and stamp["role"] != "founder":
        raise PermissionError("You can't approve your own card. Ask another council member or Agent.")
    status, stamp_code = stamp_status(conn, stamp, today), stamp["stamp_code"]
    if status == "revoked":
        raise StampError(f"{stamp_code} is revoked and no longer approves cards")
    if status == "expired":
        raise StampError(f"{stamp_code} ended with its council term")
    if status == "role_ended":
        raise StampError(f"{stamp_code} no longer approves cards: its holder's role has ended")
    member_loc = present_location_id(member)
    if not scope_allows(conn, stamp, member):
        raise PermissionError(f"{stamp['stamp_code']} can't approve a member who lives in {_place_words(conn, member_loc)}")
    band = None
    if stamp["role"] in BAND_ROLES:
        band = normalize_location(location_band)
        if not band:
            raise StampError("Enter the location the stamp's band was set to")
        if _current_id(conn, band) != _current_id(conn, member_loc):
            raise StampError(f"The stamp's location band says {band}, but this member lives in {member_loc}. "
                             f"Set the band to {member_loc} and stamp again.")
    card = (str(card_display_id or "").strip().upper()[:20]) or None
    summary = {"member": {"user_id": member["id"], "name": member["name"], "public_id": member["public_id_12"],
                          "location_id": member_loc, "place": _place_words(conn, member_loc)},
               "stamp_code": stamp["stamp_code"], "role": stamp["role"], "outcome": outcome,
               "location_id_stamped": band}
    if preview:
        return {**summary, "preview": True}
    note = (str(note or "").strip()[:500]) or None
    now = _now()
    conn.execute("UPDATE member_verifications SET status = 'superseded', superseded_at = ? WHERE user_id = ? AND status = 'active'",
                 (now, member["id"]))
    cur = conn.execute(
        """INSERT INTO member_verifications (user_id, stamp_code, verified_by_role, verified_by_user_id, verified_at,
                                             outcome, member_location_id, location_id_stamped, account_id_checked,
                                             card_display_id, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (member["id"], stamp["stamp_code"], stamp["role"], actor["id"], now, outcome, member_loc, band,
         (str(account_id).strip()[:80] if account_id else None), card, note),
    )
    conn.execute(
        """UPDATE users SET verification_status = ?, verified_at = ?, verified_by_stamp_code = ?, verified_by_role = ?,
                            verified_by_user_id = ? WHERE id = ?""",
        (outcome, now, stamp["stamp_code"], stamp["role"], actor["id"], member["id"]),
    )
    staff_core.log_action(conn, actor["id"], _actor_label(conn, actor),
                          "verify_member" if outcome == "verified" else "reject_member", "member", member["id"],
                          location_id=member_loc, before=None,
                          after={"stamp_code": stamp["stamp_code"], "outcome": outcome, "band": band, "card": card},
                          note=note, commit=False)
    conn.commit()
    return {**summary, "verification_id": cur.lastrowid, "verified_at": now}


# ---- reading a member's approvals ----

def can_view_member(conn, actor, member) -> bool:
    """The Founder and Mentors see anyone; Managers inside their area; an Agent or council head
    anyone their own stamps could approve."""
    if staff_core.is_founder(actor) or _is_granted_mentor(conn, actor):
        return True
    loc = present_location_id(member)
    if loc and any(staff_core.location_covers(a, loc) for a in _manager_areas(conn, actor)):
        return True
    for s in conn.execute("SELECT * FROM role_stamps WHERE user_id = ? AND revoked_at IS NULL", (actor["id"],)):
        if scope_allows(conn, s, member):
            return True
    return False


def member_record(conn, actor, public_id, today=None) -> dict:
    """A member's approval history, newest first, and whether their card counts right now."""
    ensure_tables(conn)
    member = _member_by_public_id(conn, public_id)
    if not can_view_member(conn, actor, member):
        raise PermissionError("This member is outside your area")
    rows = conn.execute(
        """SELECT v.*, u.name AS verifier_name FROM member_verifications v
           LEFT JOIN users u ON u.id = v.verified_by_user_id WHERE v.user_id = ? ORDER BY v.id DESC""",
        (member["id"],),
    ).fetchall()
    history = [{"id": r["id"], "stamp_code": r["stamp_code"], "role": r["verified_by_role"],
                "verifier": r["verifier_name"], "verified_at": r["verified_at"], "outcome": r["outcome"],
                "location_id_stamped": r["location_id_stamped"], "card_display_id": r["card_display_id"],
                "status": r["status"], "note": r["note"]} for r in rows]
    current = next((h for h in history if h["status"] in ("active", "flagged")), None)
    valid = bool(current and current["status"] == "active" and current["outcome"] == "verified")
    return {"member": {"user_id": member["id"], "name": member["name"], "public_id": member["public_id_12"],
                       "location_id": present_location_id(member),
                       "verification_status": member["verification_status"]},
            "card_valid": valid, "current": current, "history": history}


def approvals_by_stamp(conn, actor, code) -> list:
    """Members a stamp approved (for re-verification after misuse). Revokers only."""
    stamp = get_stamp(conn, code)
    if not stamp:
        raise LookupError("No stamp has that code")
    if not can_revoke(conn, actor, stamp) and stamp["user_id"] != actor["id"]:
        raise PermissionError("You can't see this stamp's approvals")
    rows = conn.execute(
        """SELECT v.id, v.verified_at, v.outcome, v.status, v.card_display_id, u.name, u.public_id_12
           FROM member_verifications v JOIN users u ON u.id = v.user_id WHERE v.stamp_code = ? ORDER BY v.id DESC""",
        (stamp["stamp_code"],),
    ).fetchall()
    return [{"id": r["id"], "name": r["name"], "public_id": r["public_id_12"], "verified_at": r["verified_at"],
             "outcome": r["outcome"], "status": r["status"], "card_display_id": r["card_display_id"]} for r in rows]
