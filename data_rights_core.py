"""Your data: download it, delete your Q-Mail, or ask for your account to be erased
(launch item P0-3, 2026-12-24).

Owner decisions (L-3, 22 Dec 2026):
  - Erasing an account anonymises it and keeps the public record: board posts, comments, votes,
    election records, Karma and Qoin ledger rows stay, shown as "Former member".
  - Family Tree places that other members rely on are kept but de-identified: the person's node
    becomes an empty "Former member" node, so nobody else's tree breaks.
  - Q-Mail is kept for 90 days and then purged.

Download (export_bundle)
  Everything stored against the member's own user id, table by table, as one JSON file. Secrets
  (PIN and password hashes, tokens) and stored files (pictures, attachments) are left out; a note in
  the file says so. Other members' private data is never included: a Q-Mail is included only
  because it was sent by or to the member.

Q-Mail delete (delete_qmail)
  A member deletes their own copy of a Q-Mail (Inbox or Sent). It leaves their folder at once. When
  both copies are gone (or the other side's account was erased), the message is kept 90 days and
  then purged with its attachments (purge_due). Drafts are not touched by the 90-day rule.

Erasure (request_erasure -> Back Office "Account deletion" queue -> erase)
  The member asks, confirming with their PIN. A Mentor checks the request (roles the person holds,
  open service requests) and erases. DPDP Rules 2025 allow up to 90 days to act on an erasure
  request; due_at records that limit. Erasure cannot be undone.
"""
from __future__ import annotations

import datetime as dt
import json
import re

FORMER_MEMBER = "Former member"
QMAIL_RETENTION_DAYS = 90
ERASURE_DUE_DAYS = 90
MAX_REASON = 1000

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_deletion_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | cancelled | erased | rejected
    created_at TEXT NOT NULL,
    due_at TEXT NOT NULL,
    decided_by INTEGER,
    decided_at TEXT,
    decision_note TEXT
);
CREATE INDEX IF NOT EXISTS idx_account_deletion_status ON account_deletion_requests(status, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_account_deletion_pending_once
    ON account_deletion_requests(user_id) WHERE status = 'pending';
"""

# Columns never written to an export, whatever table they are in.
_SECRET_COL = re.compile(r"pin_hash|password|token|secret|otp_code|code_hash", re.I)


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(qmail_messages)")}
    if cols:
        for col in ("deleted_by_sender_at", "deleted_by_recipient_at", "purge_after"):
            if col not in cols:
                conn.execute(f"ALTER TABLE qmail_messages ADD COLUMN {col} TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qmail_messages_purge ON qmail_messages(purge_after) WHERE purge_after IS NOT NULL")
    ucols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if ucols and "erased_at" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN erased_at TEXT")
    conn.commit()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


def _tables(conn) -> dict:
    return {r[0]: {c[1]: c[2] for c in conn.execute(f"PRAGMA table_info({r[0]})")}
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


# ---- download ----

# (section name, table, the column that holds the member's own user id). A table missing on this
# database (a feature never used) is skipped.
EXPORT_SOURCES = [
    ("account_ids", "account_ids", "user_id"),
    ("devices", "device_links", "user_id"),
    ("zodiac", "user_zodiac", "user_id"),
    ("elemental_profile", "user_elemental_profile", "user_id"),
    ("onboarding", "user_onboarding", "user_id"),
    ("qmail_addresses", "qmail_addresses", "user_id"),
    ("qmail_sent", "qmail_messages", "from_user_id"),
    ("qmail_received", "qmail_messages", "to_user_id"),
    ("qmail_drafts", "qmail_drafts", "user_id"),
    ("qmail_to_councils", "qpunch_queue_messages", "sender_id"),
    ("board_posts", "board_posts", "author_id"),
    ("board_comments", "board_comments", "user_id"),
    ("board_votes", "board_votes", "user_id"),
    ("board_chat_messages", "board_messages", "user_id"),
    ("election_candidacies", "election_candidates", "user_id"),
    ("election_votes", "election_votes", "voter_user_id"),
    ("family_nodes_created", "family_nodes", "created_by_user_id"),
    ("family_node_claimed", "family_nodes", "claimed_user_id"),
    ("family_group_memberships", "family_group_members", "user_id"),
    ("family_group_messages", "family_group_messages", "user_id"),
    ("personal_groups", "personal_groups", "owner_user_id"),
    ("personal_group_memberships", "personal_group_members", "user_id"),
    ("personal_group_messages", "personal_messages", "user_id"),
    ("people_requests_sent", "people_requests", "from_user_id"),
    ("people_requests_received", "people_requests", "to_user_id"),
    ("private_chat_messages", "private_messages", "user_id"),
    ("local_area_memberships", "local_area_members", "user_id"),
    ("local_area_messages", "local_area_messages", "user_id"),
    ("profile_change_requests", "profile_change_requests", "user_id"),
    ("support_tickets", "admin_queries", "user_id"),
    ("citizen_reports", "reports", "user_id"),
    ("service_requests", "qumanity_cases", "member_user_id"),
    ("karma", "karma_entries", "user_id"),
    ("q_cards", "q_cards", "user_id"),
    ("reviews", "user_reviews", "user_id"),
    ("app_reviews", "app_reviews", "user_id"),
    ("blocks", "member_blocks", "blocker_user_id"),
    ("abuse_reports_filed", "abuse_reports", "reporter_user_id"),
    ("deletion_requests", "account_deletion_requests", "user_id"),
    ("guardians", "minor_guardians", "minor_user_id"),
    ("guardian_of", "minor_guardians", "guardian_user_id"),
    ("qoin_spend_requests", "minor_spend_requests", "minor_user_id"),
    ("places_watched", "location_watch", "user_id"),
    ("place_ratings", "location_ratings", "user_id"),
]
# Columns left out of particular sections: another member's identity, or staff-only notes.
_SECTION_DROP = {
    "abuse_reports_filed": {"reported_user_id", "snapshot", "reviewed_by"},
    "deletion_requests": {"decided_by"},
    "profile_change_requests": {"decided_by"},
    "guardians": {"decided_by"},
    "guardian_of": {"decided_by"},
    "qoin_spend_requests": {"decided_by"},
    "places_watched": {"idem_key"},
}


def _row_dict(row, types, drop=()) -> dict:
    out = {}
    for k in row.keys():
        if k in drop or _SECRET_COL.search(k):
            continue
        v = row[k]
        if isinstance(v, (bytes, bytearray, memoryview)) or (types.get(k) or "").upper() == "BLOB":
            out[k] = "(file left out of this download)" if v is not None else None
            continue
        out[k] = v
    return out


def export_bundle(conn, user_id) -> dict:
    tables = _tables(conn)
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        raise LookupError("Member not found")
    profile = _row_dict(user, tables["users"], drop={"pin_fails", "pin_locked_until", "presence_override_at"})
    for k in ("birth_location_json", "present_location_json"):
        try:
            profile[k] = json.loads(profile[k]) if profile.get(k) else profile.get(k)
        except (TypeError, ValueError):
            pass
    bundle = {
        "about": {
            "what": "Everything Qumanity stores against your own account, as of the time below.",
            "generated_at": _iso(_now()),
            "left_out": ["your PIN (only a one-way scrambled form is stored, and it is not included)",
                         "pictures and attachments (listed, but the files themselves are not included)",
                         "other members' private data"],
        },
        "profile": profile,
    }
    for section, table, col in EXPORT_SOURCES:
        if table not in tables or col not in tables[table]:
            continue
        rows = conn.execute(f"SELECT * FROM {table} WHERE {col} = ? ORDER BY rowid", (user_id,)).fetchall()
        bundle[section] = [_row_dict(r, tables[table], _SECTION_DROP.get(section, ())) for r in rows]
    return bundle


# ---- Q-Mail delete + 90-day purge ----

def delete_qmail(conn, user_id, message_id, now=None) -> str:
    """Deletes the member's own copy. Returns 'inbox' or 'sent' (which copy went)."""
    ensure_tables(conn)
    now = now or _now()
    row = conn.execute("SELECT * FROM qmail_messages WHERE id = ?", (message_id,)).fetchone()
    if not row or user_id not in (row["from_user_id"], row["to_user_id"]):
        raise LookupError("Message not found")
    side = "recipient" if row["to_user_id"] == user_id else "sender"
    # A system notice is stored with the member as both sender and recipient: deleting it removes it fully.
    if row["from_user_id"] == row["to_user_id"]:
        conn.execute("UPDATE qmail_messages SET deleted_by_sender_at = ?, deleted_by_recipient_at = ? WHERE id = ?",
                     (_iso(now), _iso(now), message_id))
    else:
        conn.execute(f"UPDATE qmail_messages SET deleted_by_{side}_at = COALESCE(deleted_by_{side}_at, ?) WHERE id = ?",
                     (_iso(now), message_id))
    _mark_purge_if_gone(conn, message_id, now)
    conn.commit()
    return "inbox" if side == "recipient" else "sent"


def _mark_purge_if_gone(conn, message_id, now) -> None:
    """Both copies gone (deleted, or that side's account erased): purge in 90 days."""
    row = conn.execute(
        """SELECT m.*, fu.erased_at AS from_erased, tu.erased_at AS to_erased FROM qmail_messages m
           LEFT JOIN users fu ON fu.id = m.from_user_id LEFT JOIN users tu ON tu.id = m.to_user_id
           WHERE m.id = ?""",
        (message_id,),
    ).fetchone()
    if row and row["purge_after"] is None:
        sender_gone = row["deleted_by_sender_at"] or row["from_erased"] or (row["message_type"] or "member") != "member"
        recipient_gone = row["deleted_by_recipient_at"] or row["to_erased"]
        if sender_gone and recipient_gone:
            conn.execute("UPDATE qmail_messages SET purge_after = ? WHERE id = ?",
                         (_iso(now + dt.timedelta(days=QMAIL_RETENTION_DAYS)), message_id))


def purge_due(conn, now=None) -> int:
    """Deletes every Q-Mail whose 90 days are up, with its attachments. Returns how many."""
    ensure_tables(conn)
    now = now or _now()
    ids = [r[0] for r in conn.execute("SELECT id FROM qmail_messages WHERE purge_after IS NOT NULL AND purge_after <= ?",
                                      (_iso(now),))]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        conn.execute(f"DELETE FROM qmail_attachments WHERE kind = 'member' AND message_id IN ({marks})", chunk)
        conn.execute(f"DELETE FROM qmail_messages WHERE id IN ({marks})", chunk)
    conn.commit()
    return len(ids)


# ---- erasure ----

def request_erasure(conn, user_id, reason=None, now=None) -> dict:
    ensure_tables(conn)
    now = now or _now()
    reason = (reason or "").strip()
    if len(reason) > MAX_REASON:
        raise ValueError(f"Keep the reason under {MAX_REASON} characters")
    existing = pending_request(conn, user_id)
    if existing:
        return existing
    cur = conn.execute(
        "INSERT INTO account_deletion_requests (user_id, reason, status, created_at, due_at) VALUES (?, ?, 'pending', ?, ?)",
        (user_id, reason or None, _iso(now), _iso(now + dt.timedelta(days=ERASURE_DUE_DAYS))),
    )
    conn.commit()
    return get_request(conn, cur.lastrowid)


def ref(n) -> str:
    return f"DR-{int(n):06d}"


def get_request(conn, request_id) -> dict | None:
    ensure_tables(conn)
    r = conn.execute(
        """SELECT d.*, u.name, u.public_id_12, u.present_location_json, u.erased_at
           FROM account_deletion_requests d JOIN users u ON u.id = d.user_id WHERE d.id = ?""",
        (request_id,),
    ).fetchone()
    if not r:
        return None
    d = dict(r)
    d["ref"] = ref(d["id"])
    return d


def pending_request(conn, user_id) -> dict | None:
    ensure_tables(conn)
    r = conn.execute("SELECT id FROM account_deletion_requests WHERE user_id = ? AND status = 'pending'", (user_id,)).fetchone()
    return get_request(conn, r["id"]) if r else None


def cancel_request(conn, user_id) -> bool:
    ensure_tables(conn)
    cur = conn.execute(
        "UPDATE account_deletion_requests SET status = 'cancelled', decided_at = ? WHERE user_id = ? AND status = 'pending'",
        (_iso(_now()), user_id),
    )
    conn.commit()
    return cur.rowcount == 1


def pending_requests(conn) -> list:
    ensure_tables(conn)
    return [dict(r, ref=ref(r["id"])) for r in conn.execute(
        """SELECT d.*, u.name FROM account_deletion_requests d JOIN users u ON u.id = d.user_id
           WHERE d.status = 'pending' ORDER BY d.created_at""")]


def erase_warnings(conn, user_id) -> list:
    """What the Mentor should know before erasing: roles that end, open service requests."""
    import staff_core
    out = []
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    for r in staff_core.roles_for(conn, user) if user else []:
        label = r.get("title") if r["role"] == "council" else staff_core.ROLE_LABELS.get(r["role"], r["role"])
        out.append(f"Holds a role: {label} at {r.get('location_name') or r['location_id']}")
    tables = _tables(conn)
    if "qumanity_cases" in tables:
        n = conn.execute("""SELECT COUNT(*) FROM qumanity_cases WHERE (member_user_id = ? OR agent_user_id = ? OR supplier_user_id = ?)
                            AND status NOT IN ('resolved', 'cancelled')""", (user_id, user_id, user_id)).fetchone()[0]
        if n:
            out.append(f"{n} open service request(s)")
    return out


def _exec_if(conn, tables, table, cols, sql, args) -> None:
    if table in tables and all(c in tables[table] for c in cols):
        conn.execute(sql, args)


def erase(conn, request_id, staff_user_id, note=None, now=None) -> dict:
    """Anonymises the account behind a pending request. Cannot be undone."""
    ensure_tables(conn)
    now = now or _now()
    req = get_request(conn, request_id)
    if not req:
        raise LookupError("Request not found")
    if req["status"] != "pending":
        raise ValueError("This request is already closed")
    uid = req["user_id"]
    ts = _iso(now)
    t = _tables(conn)
    user = conn.execute("SELECT dob, present_location_json, birth_location_json FROM users WHERE id = ?", (uid,)).fetchone()

    # 1. The account itself: identity and contact details gone, sign-in closed (is_removed, no PIN).
    #    Kept: the birth year (age bands in public statistics), gender, and place down to State.
    def _state_only(raw):
        try:
            loc = json.loads(raw or "{}")
        except ValueError:
            loc = {}
        return json.dumps({k: loc[k] for k in ("continent", "country", "zone", "state") if k in loc})
    year = (user["dob"] or "1900")[:4]
    sets = {
        "name": FORMER_MEMBER, "middle_name": None, "email": None, "phone": None,
        "email_verified_at": None, "phone_verified_at": None,
        "profile_picture": None, "profile_picture_updated_at": None,
        "pin_hash": None, "password_hash": None, "pin_fails": 0, "pin_locked_until": None,
        "private_id": None, "private_id_9digit": None,
        "dob": f"{year}-01-01", "tob": "12:00:00", "birth_time_known": 0,
        "birth_location_json": _state_only(user["birth_location_json"]),
        "present_location_json": _state_only(user["present_location_json"]),
        "religion_belief": None, "religion_locked_at": None,
        "relationship_status": None, "has_children": None, "sons_count": 0, "daughters_count": 0,
        "work_profile": None, "work_profile_other": None, "qmail_username": None,
        "daily_language": None, "preferred_language": None, "last_seen_at": None,
        "presence_override": None, "presence_override_at": None,
        "hide_identity": 1, "is_removed": 1, "erased_at": ts,
    }
    sets = {k: v for k, v in sets.items() if k in t["users"]}
    conn.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), uid))

    # 2. Private, derived or session data: deleted outright.
    for table in ("user_zodiac", "user_elemental_profile", "user_location_observations", "user_osm_proximity",
                  "osm_proximity_jobs", "otp_requests", "user_onboarding", "chat_hidden_conversations",
                  "announcement_reads", "ugc_translation_member_hour", "qmail_drafts", "local_area_members",
                  "provisional_location_members", "device_links",
                  # Watching other places and Community Ratings (28 Dec 2026). Qoins already paid
                  # stay in the watched place's wallet; the score updates on its next read.
                  "location_watch", "location_ratings", "location_rating_log"):
        _exec_if(conn, t, table, ("user_id",), f"DELETE FROM {table} WHERE user_id = ?", (uid,))
    # Under-18 records (minor_core): guardian links either way, and the member's spend requests.
    _exec_if(conn, t, "minor_guardians", ("minor_user_id",),
             "DELETE FROM minor_guardians WHERE minor_user_id = ? OR guardian_user_id = ?", (uid, uid))
    _exec_if(conn, t, "minor_spend_requests", ("minor_user_id",),
             "DELETE FROM minor_spend_requests WHERE minor_user_id = ?", (uid,))
    _exec_if(conn, t, "member_blocks", ("blocker_user_id",),
             "DELETE FROM member_blocks WHERE blocker_user_id = ? OR blocked_user_id = ?", (uid, uid))
    # Proof documents attached to their profile change requests.
    _exec_if(conn, t, "profile_change_attachments", ("request_id",),
             "DELETE FROM profile_change_attachments WHERE request_id IN (SELECT id FROM profile_change_requests WHERE user_id = ?)", (uid,))
    _exec_if(conn, t, "profile_change_requests", ("status",),
             "UPDATE profile_change_requests SET status = 'cancelled' WHERE user_id = ? AND status = 'pending'", (uid,))

    # 3. Q-Mail: their address stops working; every message to or from them is purged in 90 days.
    _exec_if(conn, t, "qmail_addresses", ("is_current", "forward_until"),
             "UPDATE qmail_addresses SET is_current = 0, forward_until = ? WHERE user_id = ?", (ts, uid))
    for (mid,) in conn.execute("SELECT id FROM qmail_messages WHERE from_user_id = ? OR to_user_id = ?", (uid, uid)).fetchall():
        conn.execute("UPDATE qmail_messages SET purge_after = COALESCE(purge_after, ?) WHERE id = ?",
                     (_iso(now + dt.timedelta(days=QMAIL_RETENTION_DAYS)), mid))

    # 4. Family Tree: their own node stays for everyone who relies on it, as an empty "Former member".
    _exec_if(conn, t, "family_nodes", ("claimed_user_id",),
             """UPDATE family_nodes SET claimed_user_id = NULL, status = 'empty', display_name = ?, dob_approx = NULL,
                       claimed_at = NULL WHERE claimed_user_id = ?""", (FORMER_MEMBER, uid))
    _exec_if(conn, t, "family_group_members", ("status",),
             "UPDATE family_group_members SET status = 'left', is_admin = 0 WHERE user_id = ?", (uid,))

    # 5. Connections: waiting requests closed, chats left, group memberships ended.
    _exec_if(conn, t, "people_requests", ("status",),
             """UPDATE people_requests SET status = 'declined', decided_at = ?
                WHERE (from_user_id = ? OR to_user_id = ?) AND status IN ('pending', 'waiting')""", (ts, uid, uid))
    _exec_if(conn, t, "private_chats", ("user_lo_status",),
             "UPDATE private_chats SET user_lo_status = 'left' WHERE user_lo = ?", (uid,))
    _exec_if(conn, t, "private_chats", ("user_hi_status",),
             "UPDATE private_chats SET user_hi_status = 'left' WHERE user_hi = ?", (uid,))
    _exec_if(conn, t, "personal_group_members", ("user_id",), "DELETE FROM personal_group_members WHERE user_id = ?", (uid,))
    _exec_if(conn, t, "subgroup_members", ("user_id",), "DELETE FROM subgroup_members WHERE user_id = ?", (uid,))

    # 6. Roles and cards end.
    _exec_if(conn, t, "staff_roles", ("revoked_at",),
             """UPDATE staff_roles SET revoked_at = ?, revoked_by = ?, revoke_note = 'Account erased at the member''s request'
                WHERE user_id = ? AND revoked_at IS NULL""", (ts, staff_user_id, uid))
    _exec_if(conn, t, "agents", ("is_active",), "UPDATE agents SET is_active = 0 WHERE user_id = ?", (uid,))
    _exec_if(conn, t, "q_cards", ("revoked_at", "status"),
             "UPDATE q_cards SET status = 'revoked', revoked_at = ? WHERE user_id = ? AND status IN ('pending_payment', 'active')", (ts, uid))

    # Kept as public record, now showing "Former member": board posts, comments and votes,
    # election records, council history, Karma, Qoin/wallet ledger, service requests, reports.
    conn.execute(
        "UPDATE account_deletion_requests SET status = 'erased', decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ?",
        (staff_user_id, ts, (note or "").strip()[:1000] or None, request_id),
    )
    conn.commit()
    return get_request(conn, request_id)


def reject(conn, request_id, staff_user_id, note) -> dict:
    ensure_tables(conn)
    note = (note or "").strip()
    if not note:
        raise ValueError("Say why the request can't be done")
    req = get_request(conn, request_id)
    if not req:
        raise LookupError("Request not found")
    if req["status"] != "pending":
        raise ValueError("This request is already closed")
    conn.execute(
        "UPDATE account_deletion_requests SET status = 'rejected', decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ?",
        (staff_user_id, _iso(_now()), note[:1000], request_id),
    )
    conn.commit()
    return get_request(conn, request_id)
