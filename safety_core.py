"""Report abusive content and Block a member (launch item P0-2, 2026-12-24).

Owner decisions (L-2, 22 Dec 2026):
  - Reports go to a Mentor queue in the Back Office ("Abuse reports").
  - A block hides the blocked person's Collective Board posts and comments, and their Q-Mail, from
    the person who blocked them.
  - Who reported something is visible to staff only. The reported member is never told who
    reported them, and is not told that a report exists.

Blocking (member_blocks)
  One row per (blocker, blocked) pair. Nothing is deleted: a blocked person's posts, comments and
  Q-Mail stay stored and come back the moment the block is lifted. The blocked person is not told.
  Their Q-Mail is still accepted when they send it (so a block can't be detected by trying), it is
  just never listed in the blocker's inbox. The same quiet rule covers the other ways one member
  can reach another directly: People message requests and group invites from them are dropped,
  and their lines in a private chat or a personal group are left out of what the blocker sees.
  Elections, council business and Q-Punch council mail are public governance and are not filtered.

Reporting (abuse_reports)
  A member reports one thing they can see: a member's profile, a Q-Mail message sent to them, a
  board post or comment, or a private chat. The text is copied into the report when it is made, so
  the evidence stays even if the author later edits or deletes it. Each report gets a due time from
  the Information Technology (Intermediary Guidelines and Digital Media Ethics Code) Rules, 2021 as
  amended in force from 20 Feb 2026 (Rule 3(2)): 2 hours for intimate images or impersonation,
  36 hours for other content that must be taken down (Rule 3(1)(b)), 7 days for everything else.
  The Mentor queue lists the most urgent first.
"""
from __future__ import annotations

import datetime as dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS member_blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    blocker_user_id INTEGER NOT NULL,
    blocked_user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (blocker_user_id, blocked_user_id)
);
CREATE INDEX IF NOT EXISTS idx_member_blocks_blocked ON member_blocks(blocked_user_id);

CREATE TABLE IF NOT EXISTS abuse_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_user_id INTEGER NOT NULL,     -- staff only; never shown to the reported member
    reported_user_id INTEGER,              -- the author of the reported item (NULL if unknown)
    target_kind TEXT NOT NULL,             -- member | qmail | board_post | board_comment | chat | status
    target_id INTEGER NOT NULL,
    category TEXT NOT NULL,                -- see CATEGORIES
    details TEXT,                          -- the reporter's own words
    snapshot TEXT,                         -- copy of the reported text when the report was made
    priority TEXT NOT NULL DEFAULT 'normal',   -- urgent_2h | urgent_36h | normal
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',   -- open | actioned | dismissed
    created_at TEXT NOT NULL,
    reviewed_by INTEGER,
    reviewed_at TEXT,
    resolution_note TEXT
);
CREATE INDEX IF NOT EXISTS idx_abuse_reports_status ON abuse_reports(status, due_at);
CREATE INDEX IF NOT EXISTS idx_abuse_reports_reported ON abuse_reports(reported_user_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_abuse_reports_open_once
    ON abuse_reports(reporter_user_id, target_kind, target_id) WHERE status = 'open';
"""

TARGET_KINDS = ("member", "qmail", "board_post", "board_comment", "chat", "status")

# category -> priority. Rule 3(2)(b): content exposing a person's private area, nudity or sexual
# acts, or impersonation, must be removed within 2 hours of an individual's complaint. Rule 3(2)(a)
# proviso: a complaint about Rule 3(1)(b) content (obscene, harmful to children, hateful, unlawful)
# within 36 hours. Everything else: disposed of within 7 days.
CATEGORIES = {
    "harassment": "normal",
    "spam": "normal",
    "fake_account": "normal",
    "disrespect": "normal",          # disrespecting a tradition or community
    "political": "normal",           # political campaigning
    "other": "normal",
    "hate": "urgent_36h",
    "child_safety": "urgent_36h",
    "violence": "urgent_36h",
    "intimate": "urgent_2h",
    "impersonation": "urgent_2h",
}
PRIORITY_HOURS = {"urgent_2h": 2, "urgent_36h": 36, "normal": 7 * 24}
PRIORITY_RANK = {"urgent_2h": 0, "urgent_36h": 1, "normal": 2}
MAX_DETAILS = 1000
MAX_SNAPSHOT = 4000
RESOLUTIONS = ("actioned", "dismissed")


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


# ---- blocking ----

def blocked_ids(conn, viewer_user_id) -> set:
    """Members the viewer has blocked. Empty for a signed-out viewer or a database that has never
    had a block (the table may not exist yet on an old database)."""
    if not viewer_user_id:
        return set()
    try:
        return {r[0] for r in conn.execute(
            "SELECT blocked_user_id FROM member_blocks WHERE blocker_user_id = ?", (viewer_user_id,))}
    except Exception:  # sqlite3.OperationalError: no such table -- nothing blocked yet
        return set()


def has_blocked(conn, blocker_user_id, blocked_user_id) -> bool:
    return blocked_user_id in blocked_ids(conn, blocker_user_id)


def block(conn, user_id, target_user_id) -> bool:
    """True when a new block was made, False when it already existed."""
    ensure_tables(conn)
    try:
        target_user_id = int(target_user_id)
    except (TypeError, ValueError):
        raise ValueError("Choose a member to block")
    if target_user_id == user_id:
        raise ValueError("You can't block yourself")
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (target_user_id,)).fetchone():
        raise LookupError("Member not found")
    cur = conn.execute(
        "INSERT OR IGNORE INTO member_blocks (blocker_user_id, blocked_user_id, created_at) VALUES (?, ?, ?)",
        (user_id, target_user_id, _iso(_now())),
    )
    # A message request or group invite from them that is still waiting goes away with the block;
    # it is declined quietly, the same answer they'd see if it was simply declined.
    conn.execute(
        """UPDATE people_requests SET status = 'declined', decided_at = ?
           WHERE from_user_id = ? AND to_user_id = ? AND status IN ('pending', 'waiting')
             AND kind IN ('message', 'group')""",
        (_iso(_now()), target_user_id, user_id),
    )
    conn.commit()
    return cur.rowcount == 1


def unblock(conn, user_id, target_user_id) -> bool:
    ensure_tables(conn)
    try:
        target_user_id = int(target_user_id)
    except (TypeError, ValueError):
        raise ValueError("Choose a member to unblock")
    cur = conn.execute("DELETE FROM member_blocks WHERE blocker_user_id = ? AND blocked_user_id = ?",
                       (user_id, target_user_id))
    conn.commit()
    return cur.rowcount == 1


def my_blocks(conn, user_id) -> list:
    """The viewer's own block list, newest first. Shows the name the blocker would see anyway."""
    ensure_tables(conn)
    rows = conn.execute(
        """SELECT b.blocked_user_id, b.created_at, u.name, u.public_id_12, u.is_removed
           FROM member_blocks b JOIN users u ON u.id = b.blocked_user_id
           WHERE b.blocker_user_id = ? ORDER BY b.id DESC""",
        (user_id,),
    ).fetchall()
    return [{"user_id": r["blocked_user_id"], "name": r["name"], "public_id": r["public_id_12"],
             "former_member": bool(r["is_removed"]), "since": r["created_at"]} for r in rows]


# ---- reporting ----

def _snapshot_and_author(conn, reporter_user_id, kind, target_id, can_see_post=None, can_see_status=None):
    """(reported_user_id, snapshot text) for a target the reporter can see; LookupError otherwise.
    `can_see_post(post_row)` is the board residency check, passed in by the caller so this module
    stays free of the board's own rules."""
    if kind == "member":
        row = conn.execute("SELECT id, name, public_id_12 FROM users WHERE id = ?", (target_id,)).fetchone()
        if not row or row["id"] == reporter_user_id:
            raise LookupError("Member not found")
        return row["id"], f"Member: {row['name']} (Public ID {row['public_id_12'] or '-'})"
    if kind == "qmail":
        row = conn.execute(
            "SELECT from_user_id, to_user_id, subject, body, created_at, message_type FROM qmail_messages WHERE id = ?",
            (target_id,),
        ).fetchone()
        # Only the person it was sent to can report a Q-Mail, and never a Qumanity System notice.
        if not row or row["to_user_id"] != reporter_user_id or (row["message_type"] or "member") != "member":
            raise LookupError("Message not found")
        return row["from_user_id"], f"Subject: {row['subject'] or ''}\nSent: {row['created_at']}\n\n{row['body'] or ''}"
    if kind == "board_post":
        row = conn.execute("SELECT * FROM board_posts WHERE id = ?", (target_id,)).fetchone()
        if not row or row["author_id"] == reporter_user_id or (can_see_post and not can_see_post(row)):
            raise LookupError("Post not found")
        title = f"Title: {row['title']}\n" if row["title"] else ""
        return row["author_id"], f"{title}Level: {row['level']} {row['group_id']}\nPosted: {row['created_at']}\n\n{row['content'] or ''}"
    if kind == "board_comment":
        row = conn.execute(
            """SELECT c.user_id, c.text, c.created_at, p.* FROM board_comments c
               JOIN board_posts p ON p.id = c.post_id WHERE c.id = ?""",
            (target_id,),
        ).fetchone()
        if not row or row["user_id"] == reporter_user_id or (can_see_post and not can_see_post(row)):
            raise LookupError("Comment not found")
        return row["user_id"], f"Comment on post {row['id']} ({row['level']} {row['group_id']}):\n\n{row['text'] or ''}"
    if kind == "status":
        # A 24-hour Status (status_core, 29 Dec 2026). `can_see_status(status_id)` is the caller's
        # status_core.can_see with the reporter's present location.
        row = conn.execute("SELECT * FROM status_posts WHERE id = ?", (target_id,)).fetchone()
        if not row or row["author_id"] == reporter_user_id or (can_see_status and not can_see_status(target_id)):
            raise LookupError("Status not found")
        return row["author_id"], (f"Status ({row['kind']}, {row['media_count']} picture(s)) at {row['current_level']}\n"
                                  f"Posted: {row['created_at']}\n\n{row['text'] or ''}")
    if kind == "chat":
        chat = conn.execute("SELECT * FROM private_chats WHERE id = ?", (target_id,)).fetchone()
        if not chat or reporter_user_id not in (chat["user_lo"], chat["user_hi"]):
            raise LookupError("Chat not found")
        other = chat["user_hi"] if chat["user_lo"] == reporter_user_id else chat["user_lo"]
        lines = conn.execute(
            """SELECT user_id, text, created_at FROM private_messages WHERE chat_id = ?
               ORDER BY id DESC LIMIT 30""",
            (target_id,),
        ).fetchall()
        text = "\n".join(f"[{m['created_at']}] {'reporter' if m['user_id'] == reporter_user_id else 'reported member'}: {m['text']}"
                         for m in reversed(lines))
        return other, "Last messages in the private chat:\n" + (text or "(no messages)")
    raise ValueError("Choose what you are reporting")


def report(conn, reporter_user_id, kind, target_id, category, details=None, can_see_post=None, can_see_status=None) -> dict:
    """Files one report. Reporting the same item again while the first report is open answers with
    that report instead of making a second one."""
    ensure_tables(conn)
    if kind not in TARGET_KINDS:
        raise ValueError("Choose what you are reporting")
    if category not in CATEGORIES:
        raise ValueError("Choose a reason for the report")
    try:
        target_id = int(target_id)
    except (TypeError, ValueError):
        raise ValueError("Choose what you are reporting")
    details = (details or "").strip()
    if len(details) > MAX_DETAILS:
        raise ValueError(f"Keep the details under {MAX_DETAILS} characters")
    if category == "other" and not details:
        raise ValueError("Say briefly what is wrong")
    existing = conn.execute(
        "SELECT * FROM abuse_reports WHERE reporter_user_id = ? AND target_kind = ? AND target_id = ? AND status = 'open'",
        (reporter_user_id, kind, target_id),
    ).fetchone()
    if existing:
        return {"id": existing["id"], "ref": ref(existing["id"]), "due_at": existing["due_at"], "already": True}
    reported_user_id, snapshot = _snapshot_and_author(conn, reporter_user_id, kind, target_id, can_see_post, can_see_status)
    now = _now()
    priority = CATEGORIES[category]
    due = now + dt.timedelta(hours=PRIORITY_HOURS[priority])
    cur = conn.execute(
        """INSERT INTO abuse_reports (reporter_user_id, reported_user_id, target_kind, target_id, category,
                                      details, snapshot, priority, due_at, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)""",
        (reporter_user_id, reported_user_id, kind, target_id, category, details or None,
         (snapshot or "")[:MAX_SNAPSHOT], priority, _iso(due), _iso(now)),
    )
    conn.commit()
    if kind == "status":
        # Three reports from different members hide a status until a Mentor looks (Status design).
        import status_core
        status_core.hide_if_reported(conn, target_id)
    return {"id": cur.lastrowid, "ref": ref(cur.lastrowid), "due_at": _iso(due), "already": False}


def ref(n) -> str:
    return f"AR-{int(n):06d}"


def open_reports(conn) -> list:
    """Every open report, most urgent first, then the one due soonest."""
    ensure_tables(conn)
    rows = conn.execute(
        """SELECT r.*, ru.name AS reporter_name, tu.name AS reported_name
           FROM abuse_reports r JOIN users ru ON ru.id = r.reporter_user_id
           LEFT JOIN users tu ON tu.id = r.reported_user_id
           WHERE r.status = 'open'""",
    ).fetchall()
    out = [dict(r) for r in rows]
    out.sort(key=lambda r: (PRIORITY_RANK.get(r["priority"], 9), r["due_at"]))
    return out


def get_report(conn, report_id) -> dict | None:
    """One report for the Mentor, with the reporter's identity and the reported member's other
    reports (counts only), so repeat behaviour is visible."""
    ensure_tables(conn)
    r = conn.execute(
        """SELECT r.*, ru.name AS reporter_name, ru.public_id_12 AS reporter_public_id,
                  tu.name AS reported_name, tu.public_id_12 AS reported_public_id, tu.is_removed AS reported_removed
           FROM abuse_reports r JOIN users ru ON ru.id = r.reporter_user_id
           LEFT JOIN users tu ON tu.id = r.reported_user_id WHERE r.id = ?""",
        (report_id,),
    ).fetchone()
    if not r:
        return None
    d = dict(r)
    d["ref"] = ref(d["id"])
    d["overdue"] = d["status"] == "open" and d["due_at"] < _iso(_now())
    if d["reported_user_id"]:
        counts = conn.execute(
            """SELECT status, COUNT(*) AS n FROM abuse_reports WHERE reported_user_id = ? AND id != ?
               GROUP BY status""",
            (d["reported_user_id"], d["id"]),
        ).fetchall()
        d["reported_history"] = {c["status"]: c["n"] for c in counts}
    else:
        d["reported_history"] = {}
    return d


def resolve(conn, report_id, staff_user_id, resolution, note=None) -> dict:
    ensure_tables(conn)
    if resolution not in RESOLUTIONS:
        raise ValueError("Choose Action taken or Dismiss")
    note = (note or "").strip()
    if resolution == "actioned" and not note:
        raise ValueError("Say what action was taken")
    row = conn.execute("SELECT * FROM abuse_reports WHERE id = ?", (report_id,)).fetchone()
    if not row:
        raise LookupError("Report not found")
    if row["status"] != "open":
        raise ValueError("This report is already closed")
    conn.execute(
        """UPDATE abuse_reports SET status = ?, reviewed_by = ?, reviewed_at = ?, resolution_note = ?
           WHERE id = ?""",
        (resolution, staff_user_id, _iso(_now()), note[:1000] or None, report_id),
    )
    conn.commit()
    return get_report(conn, report_id)


def reports_filed_by(conn, user_id) -> list:
    """A member's own reports (for their data export): what they reported and where it stands.
    The reported member's name is not repeated here."""
    ensure_tables(conn)
    return [dict(r) for r in conn.execute(
        """SELECT id, target_kind, target_id, category, details, status, created_at, reviewed_at
           FROM abuse_reports WHERE reporter_user_id = ? ORDER BY id""",
        (user_id,),
    )]
