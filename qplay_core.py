"""Q-Play News (Phase 4, 2026-11-30): short-lived news items for the Q-Play ticker's News stream.

Posting/editing is restricted to Admin and Council for now (2026-11-30 correction) -- the
original spec's Mentor / Journalist-Reporter / "designated person" roles don't exist anywhere in
this codebase and are explicitly out of scope here; see docs/dynamic_marquee_plan_2026_11_29.md.
Authority is therefore identical to announcements_core.can_publish_announcement(): Admin always,
or an active village council member for their OWN village (council membership only exists at
village level today -- every other level falls back to Admin-only, same as Announcements).
"""
from __future__ import annotations

import datetime as dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS qplay_news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    location_id TEXT NOT NULL,
    location_level TEXT NOT NULL,
    author_user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    news_type TEXT NOT NULL,                    -- daily | weekly | monthly | yearly
    source_description TEXT,
    source_disclosed INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'        -- active | expired | removed
);
CREATE INDEX IF NOT EXISTS idx_qplay_news_location ON qplay_news(location_id, location_level, status);
"""

EXPIRY_WINDOW = {
    "daily": dt.timedelta(hours=24),
    "weekly": dt.timedelta(days=7),
    "monthly": dt.timedelta(days=30),
    "yearly": dt.timedelta(days=365),
}
_TYPE_ORDER = {"daily": 0, "weekly": 1, "monthly": 2, "yearly": 3}
RECENT_FALLBACK_DAYS = 90


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def can_post_news(conn, user_id, location_id, location_level, is_admin: bool) -> bool:
    """Admin always can. Otherwise only an active village council member, for their OWN village
    -- reuses announcements_core.can_publish_announcement() directly rather than re-deriving the
    same rule a second time."""
    import announcements_core
    return announcements_core.can_publish_announcement(conn, user_id, location_id, location_level, is_admin)


def create_news(conn, author_user_id, location_id, location_level, title, body, news_type,
                 source_description=None, source_disclosed=True) -> int:
    """Caller must have already checked can_post_news() -- this function trusts it, same
    separation as announcements_core.create()."""
    if news_type not in EXPIRY_WINDOW:
        raise ValueError(f"news_type must be one of {sorted(EXPIRY_WINDOW)}")
    now = dt.datetime.now(dt.timezone.utc)
    cur = conn.execute(
        """INSERT INTO qplay_news (location_id, location_level, author_user_id, title, body, news_type,
                                    source_description, source_disclosed, created_at, expires_at, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')""",
        (location_id, location_level, str(author_user_id), title, body, news_type,
         source_description or None, 1 if source_disclosed else 0, now.isoformat(), (now + EXPIRY_WINDOW[news_type]).isoformat()),
    )
    conn.commit()
    return cur.lastrowid


def change_news_type(conn, news_id, new_type, actor_user_id, is_admin: bool) -> None:
    """Admin or the item's own village council member only. new_type='expired' force-removes it
    from the ticker immediately (status='expired'); any other valid news_type recalculates
    expires_at from NOW -- not from created_at -- so extending (e.g. daily -> weekly) genuinely
    pushes the window forward rather than being a no-op once the original one has already
    passed, and also revives an item whose status had drifted to 'expired'."""
    row = conn.execute("SELECT location_id, location_level FROM qplay_news WHERE id = ?", (news_id,)).fetchone()
    if not row:
        raise LookupError("News item not found")
    if not can_post_news(conn, actor_user_id, row["location_id"], row["location_level"], is_admin):
        raise PermissionError("Only Admin or this village's council can change a news item")
    if new_type == "expired":
        conn.execute("UPDATE qplay_news SET status = 'expired' WHERE id = ?", (news_id,))
    elif new_type in EXPIRY_WINDOW:
        now = dt.datetime.now(dt.timezone.utc)
        conn.execute(
            "UPDATE qplay_news SET news_type = ?, expires_at = ?, status = 'active' WHERE id = ?",
            (new_type, (now + EXPIRY_WINDOW[new_type]).isoformat(), news_id),
        )
    else:
        raise ValueError(f"new_type must be 'expired' or one of {sorted(EXPIRY_WINDOW)}")
    conn.commit()


def list_for_qplay(conn, location_id, location_level, limit=20) -> list[dict]:
    """The ticker's News stream for a location. status='active' AND not yet past its own
    expires_at, ordered daily -> weekly -> monthly -> yearly. If nothing qualifies, falls back to
    news up to RECENT_FALLBACK_DAYS old (flagged recent_fallback=True for the frontend's "Recent"
    label); if even that is empty, returns [] so the News stream hides entirely -- no placeholder
    row, per the spec."""
    now = dt.datetime.now(dt.timezone.utc)
    rows = conn.execute(
        """SELECT q.*, u.name AS author_name FROM qplay_news q JOIN users u ON u.id = q.author_user_id
           WHERE q.location_id = ? AND q.location_level = ? AND q.status = 'active' AND q.expires_at > ?
           ORDER BY q.created_at DESC""",
        (location_id, location_level, now.isoformat()),
    ).fetchall()
    fallback = False
    if not rows:
        cutoff = (now - dt.timedelta(days=RECENT_FALLBACK_DAYS)).isoformat()
        rows = conn.execute(
            """SELECT q.*, u.name AS author_name FROM qplay_news q JOIN users u ON u.id = q.author_user_id
               WHERE q.location_id = ? AND q.location_level = ? AND q.status = 'active' AND q.created_at >= ?
               ORDER BY q.created_at DESC""",
            (location_id, location_level, cutoff),
        ).fetchall()
        fallback = bool(rows)
    out = [
        {
            "id": r["id"], "title": r["title"], "body": r["body"], "news_type": r["news_type"],
            "author_name": r["author_name"], "created_at": r["created_at"], "expires_at": r["expires_at"],
            "source_description": r["source_description"] if r["source_disclosed"] else None,
            "source_disclosed": bool(r["source_disclosed"]), "recent_fallback": fallback,
        }
        for r in rows
    ]
    out.sort(key=lambda d: _TYPE_ORDER.get(d["news_type"], 99))
    return out[:limit]


# Minutes each base stream plays before switching, how long an announcement overlay stays up,
# and how often (minutes) the ticker checks for one to interrupt with -- Village per the spec's
# 10-15/1-2 min ranges; Tehsil+ longer, and with no Winners stream at all (elections are
# Village-only -- see docs/dynamic_marquee_plan_2026_11_29.md, Section 5's open-question #3).
SCHEDULE_BY_LEVEL = {
    "village": {"winner": 12, "news": 10, "announcement": 2, "interrupt_every": 12},
}
_DEFAULT_SCHEDULE = {"winner": 0, "news": 18, "announcement": 3, "interrupt_every": 25}


def build_payload(conn, user_id, location_level, location_id) -> dict:
    """Q-Play Phase 5 (2026-11-30): the ticker's single payload call -- GET
    /api/qplay/<location_level>/<location_id>/payload. Winners is Village-only (empty list
    everywhere else, not omitted, so the frontend's stream list shape never changes); News and
    Announcements are already per-location/per-viewer filtered by their own modules."""
    import announcements_core
    import election_core
    winner_items = election_core.council_roster_window(conn, location_id, months=12) if location_level == "village" else []
    news_items = list_for_qplay(conn, location_id, location_level)
    announcement_items = announcements_core.list_for_qplay(conn, user_id, location_level, location_id)
    return {
        "streams": [
            {"type": "winner", "items": winner_items},
            {"type": "news", "items": news_items},
            {"type": "announcement", "items": announcement_items},
        ],
        "schedule": SCHEDULE_BY_LEVEL.get(location_level, _DEFAULT_SCHEDULE),
    }
