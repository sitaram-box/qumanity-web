"""Back Office roles foundation (2026-12-03, plan step 4).

Who is staff, and what did staff do.

roles_for(conn, user) merges four sources into one list, re-read on every call (no caching, same
guarantee _is_admin_panel_user() already makes):

  1. Founders     -- QM_ADMIN_PRIVATE_IDS. Root Mentor at Earth scope. No screen can revoke it.
  2. staff_roles  -- Mentor/Manager roles granted by hand, each with a location, who granted it
                     and when it was revoked. Only Manager can be granted from a screen in this
                     step; a granted Mentor row is read here but nothing writes one yet.
  3. Councils     -- the CURRENT term of village_council (male/female heads) and of the Tehsil-and-up
                     qpunch_councils. Always derived from elections, never granted by hand.
  4. Agents       -- active rows of case_core's agents table, which Cases already depend on.

Every role is a dict:
  {"role": "mentor"|"manager"|"council"|"agent", "level": "earth"|"village"|..., "location_id",
   "location_name", "source": "founder"|"staff_roles"|"village_council"|"qpunch_council"|"agents",
   "revocable": bool, ...extra}
A council role also carries "title" (Nayak/Nayika for a head, Council member otherwise) and
"head" (bool). A staff_roles role carries "staff_role_id".

staff_actions is the audit log: who, acting in which role, did what to which item, with the
before/after values where the route knows them. log_action() never raises -- an audit write must
not undo or block the staff action it describes, but a failure is printed so it shows in the logs.

This step changes no permissions: _is_admin() still reads only the env var, and a Manager has no
powers yet (the Manager desk is plan step 7).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re

GRANTABLE_ROLES = ("manager",)
ROLE_LABELS = {"mentor": "Mentor (Admin)", "manager": "Manager", "council": "Council", "agent": "Agent"}
_ROLE_RANK = {"mentor": 0, "manager": 1, "council": 2, "agent": 3}
_SECRET_KEY_RE = re.compile(r"pin|password|passcode|private|secret|token|otp", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS staff_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,                -- mentor | manager (agents keep their own table)
    location_level TEXT NOT NULL,      -- earth | continent | country | zone | state | district | tehsil | village
    location_id TEXT NOT NULL,         -- 'EARTH' for earth scope; otherwise a Location ID (prefix rule)
    location_name TEXT,
    granted_by INTEGER,
    granted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    note TEXT,
    revoked_at TEXT,
    revoked_by INTEGER,
    revoke_note TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_staff_roles_user ON staff_roles(user_id, revoked_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_roles_active
    ON staff_roles(user_id, role, location_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS staff_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER NOT NULL,
    actor_role TEXT,                   -- the actor's highest role at the time, e.g. 'mentor', 'council'
    action TEXT NOT NULL,              -- approve | reject | assign | reply | grant_role | revoke_role | ...
    target_type TEXT NOT NULL,         -- profile_change | case | query | council_message | staff_role | ...
    target_id TEXT,
    target_ref TEXT,                   -- PC-000014, QS-000123, ... when the item has one
    location_id TEXT,
    before_json TEXT,
    after_json TEXT,
    note TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_staff_actions_created ON staff_actions(created_at);
CREATE INDEX IF NOT EXISTS idx_staff_actions_actor ON staff_actions(actor_user_id);
CREATE INDEX IF NOT EXISTS idx_staff_actions_target ON staff_actions(target_type, target_id);
"""


class StaffError(ValueError):
    """A message safe to show the Mentor as-is."""


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def founder_private_ids() -> set:
    return {p.strip() for p in os.environ.get("QM_ADMIN_PRIVATE_IDS", "").split(",") if p.strip()}


def is_founder(user) -> bool:
    return bool(user) and user["private_id_9digit"] in founder_private_ids()


def _table_exists(conn, name) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def roles_for(conn, user, today=None) -> list:
    """Every role `user` (a users row) holds right now, highest first. Empty for a plain member."""
    if not user:
        return []
    today = (today or dt.date.today()).isoformat()
    uid = user["id"]
    roles = []

    if is_founder(user):
        roles.append({"role": "mentor", "level": "earth", "location_id": "EARTH", "location_name": "Earth",
                      "source": "founder", "revocable": False})

    if _table_exists(conn, "staff_roles"):
        for r in conn.execute(
            "SELECT * FROM staff_roles WHERE user_id = ? AND revoked_at IS NULL ORDER BY id", (uid,)
        ):
            roles.append({"role": r["role"], "level": r["location_level"], "location_id": r["location_id"],
                          "location_name": r["location_name"], "source": "staff_roles", "revocable": True,
                          "staff_role_id": r["id"], "granted_at": r["granted_at"]})

    if _table_exists(conn, "village_council"):
        for r in conn.execute(
            """SELECT village_id, male_head_user_id, female_head_user_id, leadership_end FROM village_council
               WHERE leadership_start <= ? AND leadership_end >= ?
                 AND (male_head_user_id = ? OR female_head_user_id = ?)""",
            (today, today, uid, uid),
        ):
            title = "Nayak" if r["male_head_user_id"] == uid else "Nayika"
            roles.append({"role": "council", "level": "village", "location_id": r["village_id"],
                          "location_name": None, "source": "village_council", "revocable": False,
                          "head": True, "title": title, "term_end": r["leadership_end"]})

    if _table_exists(conn, "qpunch_council_members") and _table_exists(conn, "qpunch_councils"):
        for r in conn.execute(
            """SELECT c.location_id, c.level, c.term_end, c.head_user_id, m.gender
               FROM qpunch_council_members m JOIN qpunch_councils c ON c.id = m.council_id
               WHERE m.user_id = ? AND c.term_start <= ? AND c.term_end >= ?""",
            (uid, today, today),
        ):
            head = r["head_user_id"] == uid
            title = ("Nayak" if r["gender"] == "male" else "Nayika") if head else "Council member"
            roles.append({"role": "council", "level": r["level"], "location_id": r["location_id"],
                          "location_name": None, "source": "qpunch_council", "revocable": False,
                          "head": head, "title": title, "term_end": r["term_end"]})

    if _table_exists(conn, "agents"):
        for r in conn.execute("SELECT * FROM agents WHERE user_id = ? AND is_active = 1", (uid,)):
            roles.append({"role": "agent", "level": r["location_level"], "location_id": r["location_id"],
                          "location_name": None, "source": "agents", "revocable": False})

    roles.sort(key=lambda r: _ROLE_RANK.get(r["role"], 9))
    return roles


def primary_role(roles) -> str | None:
    return roles[0]["role"] if roles else None


def has_role(roles, role) -> bool:
    return any(r["role"] == role for r in roles)


def location_covers(scope_id, target_id) -> bool:
    """Does a role scoped at `scope_id` cover `target_id`? 'EARTH' covers everything; otherwise
    the target is the scope itself or has the scope anywhere in its real chain (2026-12-03 for
    Zone and Country scopes: zone 'IND/CS' is the parent of state 'CS.DL' but not a string prefix
    of it). Since 2026-12-14 the chain decides before the ID prefix does, and retired IDs resolve
    through location_id_history, so a village whose tehsil moved to its real district is covered
    by the new district's staff and no longer by the old one's. See search_core.covers_id()."""
    import search_core
    return search_core.covers_id(scope_id, target_id)


# ---- audit log ----

def _scrub(value, depth=0):
    """A request body made safe to keep: secret-looking keys dropped, long strings cut."""
    if depth > 4:
        return None
    if isinstance(value, dict):
        return {k: _scrub(v, depth + 1) for k, v in value.items() if not _SECRET_KEY_RE.search(str(k))}
    if isinstance(value, list):
        return [_scrub(v, depth + 1) for v in value[:50]]
    if isinstance(value, str) and len(value) > 1000:
        return value[:1000] + "..."
    return value


def log_action(conn, actor_user_id, actor_role, action, target_type, target_id=None, *, target_ref=None,
               location_id=None, before=None, after=None, note=None, commit=True) -> int | None:
    try:
        ensure_tables(conn)
        cur = conn.execute(
            """INSERT INTO staff_actions (actor_user_id, actor_role, action, target_type, target_id, target_ref,
                                          location_id, before_json, after_json, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (actor_user_id, actor_role, action, target_type, None if target_id is None else str(target_id),
             target_ref, location_id,
             None if before is None else json.dumps(_scrub(before)),
             None if after is None else json.dumps(_scrub(after)),
             (note or None) and str(note)[:500]),
        )
        if commit:
            conn.commit()
        return cur.lastrowid
    except Exception as e:  # never let the audit write break the action it records
        print(f"[staff_core] audit write failed: actor={actor_user_id} action={action} target={target_type}:{target_id}: {e}")
        return None


def list_actions(conn, limit=50, before_id=None, actor_user_id=None, action=None, target_type=None) -> list:
    ensure_tables(conn)
    where, args = [], []
    if before_id:
        where.append("a.id < ?"); args.append(int(before_id))
    if actor_user_id:
        where.append("a.actor_user_id = ?"); args.append(int(actor_user_id))
    if action:
        where.append("a.action = ?"); args.append(action)
    if target_type:
        where.append("a.target_type = ?"); args.append(target_type)
    sql = """SELECT a.*, u.name AS actor_name, u.public_id_12 AS actor_public_id
             FROM staff_actions a LEFT JOIN users u ON u.id = a.actor_user_id"""
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY a.id DESC LIMIT ?"
    args.append(max(1, min(int(limit or 50), 200)))
    out = []
    for r in conn.execute(sql, args):
        d = dict(r)
        d["before"] = json.loads(d.pop("before_json")) if r["before_json"] else None
        d["after"] = json.loads(d.pop("after_json")) if r["after_json"] else None
        out.append(d)
    return out


# ---- granting ----

def _role_row(conn, role_id):
    return conn.execute(
        """SELECT s.*, u.name AS user_name, u.public_id_12 AS user_public_id, g.name AS granted_by_name
           FROM staff_roles s JOIN users u ON u.id = s.user_id LEFT JOIN users g ON g.id = s.granted_by
           WHERE s.id = ?""",
        (role_id,),
    ).fetchone()


def _role_public(r) -> dict:
    return {
        "id": r["id"], "user_id": r["user_id"], "name": r["user_name"], "public_id": r["user_public_id"],
        "role": r["role"], "label": ROLE_LABELS.get(r["role"], r["role"]),
        "level": r["location_level"], "location_id": r["location_id"], "location_name": r["location_name"],
        "granted_by_name": r["granted_by_name"], "granted_at": r["granted_at"], "note": r["note"],
        "revoked_at": r["revoked_at"],
    }


def list_roles(conn, include_revoked=False) -> list:
    ensure_tables(conn)
    sql = """SELECT s.*, u.name AS user_name, u.public_id_12 AS user_public_id, g.name AS granted_by_name
             FROM staff_roles s JOIN users u ON u.id = s.user_id LEFT JOIN users g ON g.id = s.granted_by"""
    if not include_revoked:
        sql += " WHERE s.revoked_at IS NULL"
    sql += " ORDER BY s.revoked_at IS NOT NULL, s.id DESC"
    return [_role_public(r) for r in conn.execute(sql)]


def grant_role(conn, granter, target_user_id, role, location_level, location_id, location_name=None, note=None) -> dict:
    """Mentor grants `role` at a location. Only founders (root Mentors) may grant in this step."""
    ensure_tables(conn)
    if not is_founder(granter):
        raise PermissionError("Only a Mentor can grant staff roles")
    if role not in GRANTABLE_ROLES:
        raise StaffError("Only the Manager role can be granted here")
    target = conn.execute("SELECT id, name, is_removed FROM users WHERE id = ?", (target_user_id,)).fetchone()
    if not target or target["is_removed"]:
        raise StaffError("No member found with that Public ID")
    import minor_core
    if minor_core.is_minor_id(conn, target_user_id):   # owner policy 24 Dec 2026
        raise StaffError(minor_core.MSG_ROLE)
    if not location_id or not location_level:
        raise StaffError("Choose the location this Manager looks after")
    if conn.execute(
        "SELECT 1 FROM staff_roles WHERE user_id = ? AND role = ? AND location_id = ? AND revoked_at IS NULL",
        (target_user_id, role, location_id),
    ).fetchone():
        raise StaffError(f"{target['name']} is already a {ROLE_LABELS[role]} for this location")
    note = (str(note or "").strip()[:500]) or None
    cur = conn.execute(
        """INSERT INTO staff_roles (user_id, role, location_level, location_id, location_name, granted_by, note)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (target_user_id, role, location_level, location_id, location_name, granter["id"], note),
    )
    row = _role_row(conn, cur.lastrowid)
    log_action(conn, granter["id"], "mentor", "grant_role", "staff_role", row["id"], location_id=location_id,
               before=None,
               after={"user_id": target_user_id, "name": target["name"], "role": role,
                      "level": location_level, "location_id": location_id, "location_name": location_name},
               note=note, commit=False)
    conn.commit()
    return _role_public(row)


def revoke_role(conn, revoker, role_id, note=None) -> dict:
    ensure_tables(conn)
    if not is_founder(revoker):
        raise PermissionError("Only a Mentor can revoke staff roles")
    row = _role_row(conn, role_id)
    if not row or row["revoked_at"]:
        raise LookupError("That role isn't active")
    note = (str(note or "").strip()[:500]) or None
    conn.execute(
        "UPDATE staff_roles SET revoked_at = CURRENT_TIMESTAMP, revoked_by = ?, revoke_note = ? WHERE id = ?",
        (revoker["id"], note, role_id),
    )
    log_action(conn, revoker["id"], "mentor", "revoke_role", "staff_role", role_id, location_id=row["location_id"],
               before={"user_id": row["user_id"], "name": row["user_name"], "role": row["role"],
                       "level": row["location_level"], "location_id": row["location_id"]},
               after={"revoked": True}, note=note, commit=False)
    conn.commit()
    return _role_public(_role_row(conn, role_id))
