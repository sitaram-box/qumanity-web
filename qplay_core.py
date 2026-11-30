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
import json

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

-- Games Placeholder (Phase 6, 2026-11-30): no game engine exists yet -- this table is only the
-- minimal real place give_blessing() checks the "session ended <= 7 days ago" rule against, so
-- it has something to validate rather than taking a bare date on faith. The future game engine
-- is what will actually INSERT these rows; nothing in this codebase does yet.
CREATE TABLE IF NOT EXISTS game_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    balak_user_id INTEGER NOT NULL,
    ended_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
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


# ---- Games Placeholder + Qoin Blessing (Phase 6, 2026-11-30) ----
# No game engine, no SocketIO, no leaderboard UI -- this is only the transaction logic, written
# now so the future game engine has a real function to call the moment a Balak wins a session.
# Not wired to any route or UI yet.

DAILY_BLESSING_LIMIT = 10
BLESSING_WINDOW_DAYS = 7
BLESSING_REASON = "Blessing for Balak game win"
BALAK_AGE_CODE = "A1"  # id_generator.age_code(): A1 = Balak (age < 25), see its own docstring


def _village_id(user_row) -> str | None:
    loc = json.loads(user_row["present_location_json"] or "{}")
    return (loc.get("village") or {}).get("id")


def give_blessing(conn, giver_user_id: int, balak_user_id: int, game_session_id: int) -> int:
    """Transfers exactly 1 Qoin (= Rs 1, per wallet_core.py's own "1 Qoin = Rs 1 flat" design)
    from giver to Balak as a "blessing" for a game win. Raises LookupError for a missing user/
    session (a caller/route bug, not a user-facing rule), PermissionError for every real
    eligibility rule below (the kind of thing a route should show the giver as a message), and
    lets wallet_core.debit_qoins()'s own ValueError surface if the balance check below is somehow
    stale by the time it runs (a genuine race, not expected in normal use).

    Checks, in order:
      1. giver and Balak are real users, in the SAME village (by present_location_json, not by
         the game session's own location -- the session only carries the Balak's identity and
         when it ended, not a village of its own to duplicate).
      2. giver is NOT themselves in the Balak age category (id_generator.age_code() computed
         fresh from their CURRENT age, not a frozen one -- someone who aged out of Balak since
         registering is correctly no longer blocked).
      3. the game session exists, belongs to THIS Balak, and ended at most BLESSING_WINDOW_DAYS
         (7) days ago.
      4. this Balak has received fewer than DAILY_BLESSING_LIMIT (10) blessings (from anyone)
         today -- counted directly from wallet_transactions (there is no separate ledger; reason
         text is the only "transaction kind" this schema has, see wallet_core.py's own
         wallet_transactions.reason column comment).
      5. the giver actually holds >= 1 Qoin (debit_qoins() would also raise on this, but with a
         generic "Not enough Qoins" message -- this gives the real, specific reason first).

    Returns the Balak's new wallet_transactions id is NOT returned (credit_qoins() doesn't
    expose one); returns 1 (the amount blessed) on success, mirroring the "amount moved" shape
    other wallet_core helpers return."""
    import id_generator
    import wallet_core

    giver = conn.execute("SELECT * FROM users WHERE id = ?", (giver_user_id,)).fetchone()
    balak = conn.execute("SELECT * FROM users WHERE id = ?", (balak_user_id,)).fetchone()
    if not giver or not balak:
        raise LookupError("Giver or Balak not found")

    giver_village = _village_id(giver)
    if not giver_village or giver_village != _village_id(balak):
        raise PermissionError("You can only bless a Balak in your own village")

    if id_generator.age_code(dt.date.fromisoformat(giver["dob"])) == BALAK_AGE_CODE:
        raise PermissionError("A Balak cannot give blessings to another Balak")

    session = conn.execute("SELECT * FROM game_sessions WHERE id = ?", (game_session_id,)).fetchone()
    if not session or session["balak_user_id"] != balak_user_id:
        raise LookupError("Game session not found for this Balak")
    ended_at = dt.datetime.fromisoformat(session["ended_at"])
    if ended_at.tzinfo is None:
        ended_at = ended_at.replace(tzinfo=dt.timezone.utc)
    if dt.datetime.now(dt.timezone.utc) - ended_at > dt.timedelta(days=BLESSING_WINDOW_DAYS):
        raise PermissionError(f"This game session's {BLESSING_WINDOW_DAYS}-day blessing window has closed")

    today_count = conn.execute(
        """SELECT COUNT(*) FROM wallet_transactions wt JOIN wallets w ON w.id = wt.wallet_id
           WHERE w.owner_type = 'user' AND w.owner_id = ? AND wt.reason = ? AND wt.amount_qoins > 0
             AND date(wt.created_at) = date('now')""",
        (str(balak_user_id), BLESSING_REASON),
    ).fetchone()[0]
    if today_count >= DAILY_BLESSING_LIMIT:
        raise PermissionError(f"This Balak has already received {DAILY_BLESSING_LIMIT} blessings today")

    if wallet_core.wallet_balance(conn, "user", str(giver_user_id)) < 1:
        raise PermissionError("You need at least 1 Qoin to give a blessing")

    wallet_core.debit_qoins(conn, "user", str(giver_user_id), 1, BLESSING_REASON, related_user_id=balak_user_id)
    wallet_core.credit_qoins(conn, "user", str(balak_user_id), 1, BLESSING_REASON, related_user_id=giver_user_id)
    conn.commit()
    return 1
