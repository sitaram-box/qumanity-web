"""The Collective Board voting lock (board translation plan, Step 3; owner decisions B6-B9).

A member who opens a post they are allowed to vote on cannot open another post, on any board,
until they have voted +1, 0 or -1 on it. The lock is a database row, not a browser flag, so it
survives a refresh, signing out, and moving between the website and the phone app.

    board_open_posts: one row per member at most (user_id is the primary key)

  open_post()   writes the row when a votable, not-yet-voted post is opened; any open while
                another post's row exists raises VotePending, which the API turns into
                409 board.vote_pending with that post, so the page shows the vote popup for it
  cast_vote()   (board_core) deletes the row in the same transaction as the vote
  minimize()    stamps minimized_at; the lock itself does not change
  pending()     the open unvoted post, for the floating bar (also in /api/me as board_pending)

Never locked (B7): the author's own post, frozen / elevated / returned posts, council updates,
boards the member does not live in, and demo accounts. A row is released without a vote only when
voting has become impossible -- the window closed, the post was deleted by its author or returned
by staff, the member moved away -- and pending() reports that once ("released") so the page can
say "Voting closed on this post before you voted".

B8, the phone app: QM_BOARD_STRICT_OPEN turns on the two rules that need an app which calls /open
-- the board list stops sending the body of posts the member still has to vote on, and a vote
on an active post is accepted only after that post was opened. On by default since app 1.0.7
(which calls /open) shipped; set QM_BOARD_STRICT_OPEN=0 to switch it off again. The lock itself
works for every client either way.
"""
from __future__ import annotations

import datetime as dt
import os

SCHEMA = """
CREATE TABLE IF NOT EXISTS board_open_posts (
    user_id      INTEGER PRIMARY KEY,         -- at most one open, unvoted post per member
    post_id      INTEGER NOT NULL,
    level        TEXT NOT NULL,
    group_id     TEXT NOT NULL,
    opened_at    TEXT NOT NULL,
    minimized_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_board_open_posts_post ON board_open_posts(post_id);
-- One row per vote that released a lock: how long the post was open first (Step 4).
CREATE TABLE IF NOT EXISTS board_lock_votes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    post_id      INTEGER NOT NULL,
    value        INTEGER,
    opened_at    TEXT NOT NULL,
    voted_at     TEXT NOT NULL,
    open_seconds INTEGER NOT NULL
);
"""

TEASER_CHARS = 90   # what the list shows of an untitled post whose body is withheld (B8)


class VotePending(Exception):
    """Another post is open and not voted on. pending is that post (see pending_payload())."""

    error_code = "board.vote_pending"

    def __init__(self, pending: dict):
        super().__init__("Vote on the post you have open before opening another one")
        self.pending = pending


class OpenFirst(PermissionError):
    error_code = "board.open_first"

    def __init__(self):
        super().__init__("Open the post and read it before voting")


def strict_open() -> bool:
    """B8: the list withholds unvoted bodies and a vote needs an open first.

    On unless QM_BOARD_STRICT_OPEN is set to 0/false/no/off (unset or empty means on)."""
    return os.environ.get("QM_BOARD_STRICT_OPEN", "").strip().lower() not in ("0", "false", "no", "off")


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _now(now=None) -> dt.datetime:
    return now or dt.datetime.now(dt.timezone.utc)


def _is_demo(conn, user_id) -> bool:
    row = conn.execute("SELECT is_demo FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row and row[0])


def votable(user_id, chain, post, now=None) -> bool:
    """The conditions under which board_core.cast_vote() accepts this member's vote on `post`."""
    import board_core
    if post is None:
        return False
    return (post["status"] == "active"
            and board_core._parse(post["voting_end"]) > _now(now)
            and post["post_kind"] in ("member", "test")
            and post["author_id"] != user_id
            and board_core._is_resident(chain, post))


def lock_applies(conn, user_id, chain, post, now=None) -> bool:
    """True when this member must vote on `post` before opening another one: they could vote on
    it, and they are not a demo account (B7). Never for a member under 18, who cannot vote on
    the Board at all (minor_core)."""
    import minor_core
    return (votable(user_id, chain, post, now) and not _is_demo(conn, user_id)
            and not minor_core.is_minor_id(conn, user_id))


def _teaser(post) -> str:
    content = post["content"] or ""
    return content if len(content) <= TEASER_CHARS else content[:TEASER_CHARS].rstrip() + "…"


def pending_payload(conn, row, post) -> dict:
    """What the floating bar and the vote popup need: never the body."""
    return {
        "post_id": row["post_id"], "level": row["level"], "group_id": row["group_id"],
        "title": post["title"] if post else None, "teaser": _teaser(post) if post and not post["title"] else None,
        "lang_code": post["lang_code"] if post else None,
        "voting_end": post["voting_end"] if post else None,
        "opened_at": row["opened_at"], "minimized": row["minimized_at"] is not None,
    }


def _release_reason(conn, user_id, chain, row, post, now) -> str | None:
    """Why a lock row can no longer stand, or None while it must."""
    import board_core
    if post is None:
        return "gone"                      # deleted by its author within the 24-hour window
    if post["status"] == "returned_to_author":
        # settle() returns a post scoring 0 or less when its window ends: that is "closed";
        # a post returned by staff before its window ended is "gone".
        ended = board_core._parse(post["voting_end"]) <= now
        return "closed" if ended else "gone"
    import safety_core
    if safety_core.has_blocked(conn, user_id, post["author_id"]):
        return "gone"                      # the member blocked its author (P0-2): it left their board
    if conn.execute("SELECT 1 FROM board_votes WHERE post_id = ? AND user_id = ?", (post["id"], user_id)).fetchone():
        return "voted"                     # voted from another device or an older client
    if post["status"] != "active" or board_core._parse(post["voting_end"]) <= now:
        return "closed"
    if not board_core._is_resident(chain, post):
        return "moved"
    return None


def pending(conn, user_id, present_location, now=None) -> dict:
    """{"pending": <post> or None, "released": <notice> or None}. Releases a row that can no
    longer stand first; that release is reported in this one answer only, since the row is gone."""
    import board_core
    now = _now(now)
    row = conn.execute("SELECT * FROM board_open_posts WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"pending": None, "released": None}
    board_core.settle(conn, now)
    post = conn.execute("SELECT * FROM board_posts WHERE id = ?", (row["post_id"],)).fetchone()
    reason = _release_reason(conn, user_id, board_core.chain_of(present_location), row, post, now)
    if reason:
        conn.execute("DELETE FROM board_open_posts WHERE user_id = ?", (user_id,))
        conn.commit()
        notice = None if reason == "voted" else {"post_id": row["post_id"], "reason": reason,
                                                 "title": post["title"] if post else None}
        return {"pending": None, "released": notice}
    return {"pending": pending_payload(conn, row, post), "released": None}


def visible_post(conn, user_id, chain, post_id, is_admin=False):
    """The board_posts row, when this member may read it on one of their own boards; LookupError
    otherwise. Used by open_post() and by the translate route (board_translate_core)."""
    import board_core
    post = conn.execute("SELECT * FROM board_posts WHERE id = ?", (post_id,)).fetchone()
    if (not post or not board_core._is_resident(chain, post)
            or (post["status"] == "returned_to_author" and (post["author_id"] != user_id or post["discarded_at"]))):
        raise LookupError("Post not found")
    # Same rule as board_view(): an active test post is shown only to the Admin and demo accounts.
    if post["is_test"] and post["status"] == "active" and not is_admin and not _is_demo(conn, user_id):
        raise LookupError("Post not found")
    import safety_core
    if safety_core.has_blocked(conn, user_id, post["author_id"]):
        raise LookupError("Post not found")   # P0-2: a blocked member's post is hidden from the blocker
    return post


def open_post(conn, user_id, present_location, post_id, is_admin=False, now=None) -> dict:
    """Open a post on one of the member's own boards and return its full text.

    Raises LookupError for a post they cannot see, VotePending when a different post is still
    open and unvoted. Writes the lock row when this post is one they must vote on and have not
    voted on yet; opening the same post again is fine."""
    import board_core
    now = _now(now)
    state = pending(conn, user_id, present_location, now)          # settles and drops stale rows
    chain = board_core.chain_of(present_location)
    post = visible_post(conn, user_id, chain, post_id, is_admin)
    if state["pending"] and state["pending"]["post_id"] != post_id:
        raise VotePending(state["pending"])
    my_vote = conn.execute("SELECT value FROM board_votes WHERE post_id = ? AND user_id = ?", (post_id, user_id)).fetchone()
    must_vote = lock_applies(conn, user_id, chain, post, now) and my_vote is None
    if must_vote and not state["pending"]:
        conn.execute(
            "INSERT OR REPLACE INTO board_open_posts (user_id, post_id, level, group_id, opened_at, minimized_at) VALUES (?, ?, ?, ?, ?, NULL)",
            (user_id, post_id, post["level"], post["group_id"], _iso(now)))
        conn.commit()
    elif must_vote:
        conn.execute("UPDATE board_open_posts SET minimized_at = NULL WHERE user_id = ?", (user_id,))
        conn.commit()
    return {
        "post": {"id": post["id"], "title": post["title"], "content": post["content"], "lang_code": post["lang_code"],
                 "status": post["status"], "level": post["level"], "score": post["score"],
                 "voting_end": post["voting_end"], "my_vote": my_vote["value"] if my_vote else None},
        "locked": must_vote,
        "can_vote": votable(user_id, chain, post, now),
    }


def minimize(conn, user_id, post_id, now=None) -> dict:
    row = conn.execute("SELECT * FROM board_open_posts WHERE user_id = ? AND post_id = ?", (user_id, post_id)).fetchone()
    if not row:
        raise LookupError("This post is not waiting for your vote")
    conn.execute("UPDATE board_open_posts SET minimized_at = ? WHERE user_id = ?", (_iso(_now(now)), user_id))
    conn.commit()
    return {"status": "ok"}


def clear_on_vote(conn, user_id, post_id, value=None, now=None) -> None:
    """Called by board_core.cast_vote() before its own COMMIT, so the vote and the release land
    together or not at all. A vote that releases a lock is also logged with how long the post was
    open (plan, "one honest risk": open-to-vote time and the share of 0 votes after launch)."""
    row = conn.execute("SELECT opened_at FROM board_open_posts WHERE user_id = ? AND post_id = ?", (user_id, post_id)).fetchone()
    if not row:
        return
    now = _now(now)
    import board_core
    seconds = max(0, int((now - board_core._parse(row["opened_at"])).total_seconds()))
    conn.execute("INSERT INTO board_lock_votes (user_id, post_id, value, opened_at, voted_at, open_seconds) VALUES (?, ?, ?, ?, ?, ?)",
                 (user_id, post_id, value, row["opened_at"], _iso(now), seconds))
    conn.execute("DELETE FROM board_open_posts WHERE user_id = ? AND post_id = ?", (user_id, post_id))


def check_vote_allowed(conn, user_id, post_id) -> None:
    """B8, strict mode only, called by the vote route (not by board_core.cast_vote(), so the demo
    voter scripts are untouched): a member's first vote on a post needs the post opened first (its
    lock row exists). Changing a vote already cast never needs a new open (B9); demo accounts are
    never locked, so never asked."""
    if not strict_open() or _is_demo(conn, user_id):
        return
    import board_core
    post = conn.execute("SELECT status, voting_end FROM board_posts WHERE id = ?", (post_id,)).fetchone()
    if not post or post["status"] != "active" or board_core._parse(post["voting_end"]) <= _now():
        return                             # cast_vote() gives the right error for these
    if conn.execute("SELECT 1 FROM board_votes WHERE post_id = ? AND user_id = ?", (post_id, user_id)).fetchone():
        return
    if not conn.execute("SELECT 1 FROM board_open_posts WHERE user_id = ? AND post_id = ?", (user_id, post_id)).fetchone():
        raise OpenFirst()


def withhold_bodies(posts: list[dict]) -> list[dict]:
    """B8, strict mode only: in the board list, a post the member still has to vote on carries no
    body -- a teaser when it has no title -- and locked_body=True. Every other post is unchanged."""
    strict = strict_open()
    for p in posts:
        hide = strict and p.get("can_vote") and p.get("my_vote") is None
        p["locked_body"] = bool(hide)
        if hide:
            content = p.get("content") or ""
            p["teaser"] = None if p.get("title") else (content if len(content) <= TEASER_CHARS else content[:TEASER_CHARS].rstrip() + "…")
            p["content"] = None
    return posts
