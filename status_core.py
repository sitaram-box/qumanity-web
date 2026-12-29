"""Status on the Collective Board (owner-approved design, 29 Dec 2026; doc "Status on the
Collective Board: design and Qoin rewards"). A 24-hour post that climbs one level a day while it
stays in the Top-5, from Village up to Earth.

The rules, all enforced here on the server:
  * A member posts in their present village only: adults (18+), accounts at least 24 hours old,
    one status per 24 hours, up to 700 characters and 5 images (images: status_media_core).
  * Village round: open 24 hours from posting. Residents of the village vote, and so does the
    author's family (everyone the Family Tree kinship walk reaches, linked accounts only, both
    places claimed at least 72 hours, not put into the tree by the author), at most 25 family
    votes per status. Family votes exist ONLY in the Village round.
  * Tehsil and above: residents of that place only. All upper rounds open together at the daily
    round and close together at the next one, 24 hours later, score starting from 0.
  * A vote is +1, -1 or 0 (Eye, "seen"). One per member per round, never changed (a trigger in the
    database refuses UPDATE). Nobody votes on their own status. Under-18 members only view.
  * While a round is open nobody sees its score or counts, not even the author.
  * The daily round (run_round, 06:00 IST, scheduler in app.py): close what is due, rank each
    place's closed rounds; the first five with score >= 1 and >= 3 votes are Top-5 and climb
    (Earth Top-5 stop); other positive ones freeze for one year; 0 or less at Village is deleted
    at once (counters remember it); 0 or less higher up ends the run and keeps the earlier records.
  * Remembrance statuses ("Pranam" button only) are never scored, never climb, earn nothing and
    are deleted at the first round after their 24 hours.
  * Qoins: status_rewards_core amounts, minted with wallet_core.mint_qoins() once per round
    (status_rewards is keyed by round). Karma follows the board: Village reward -> author's
    individual Karma, higher -> the place's collective Karma; negative at Village -> -1 Karma.
    Voters get +1 individual Karma a day for 3 or more votes (Karma only, decision 9).
  * Frozen statuses are deleted one year after their run ended (purge_due, 00:40 IST); the counts
    stay for ever in status_counters (Freeze header, Statistics, Private account history).
"""
from __future__ import annotations

import datetime as dt
import json

import settings_core
import status_rewards_core

LEVELS = ("village", "tehsil", "district", "state", "zone", "country", "continent", "earth")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

DEFAULTS = {
    "status.round_hour_ist": 6,          # the daily world round, 06:00 IST (00:30 UTC)
    "status.window_hours": 24,
    "status.max_text_chars": 700,
    "status.max_images": 5,
    "status.per_member_per_day": 1,
    "status.family_vote_cap": 25,
    "status.family_link_min_hours": 72,
    "status.min_account_hours": 24,
    "status.min_votes_to_climb": 3,
    "status.freeze_days": 365,
    "status.voter_karma_min_votes": 3,
    "status.report_hide_count": 3,
    "status.edit_minutes": 60,           # owner 29 Dec 2026 05:11 IST: the author may edit for 1 hour
}
ALL_DEFAULTS = {**DEFAULTS, **status_rewards_core.DEFAULTS}

KINDS = ("normal", "remembrance")
VOTE_VALUES = (-1, 0, 1)
FROZEN_OUTCOMES = ("top5", "earth_top5", "frozen")

SCHEMA = """
CREATE TABLE IF NOT EXISTS status_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER NOT NULL,
    village_id TEXT NOT NULL,
    chain_json TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'normal',          -- normal | remembrance
    text TEXT NOT NULL DEFAULT '',
    lang_code TEXT,
    theme_json TEXT,
    media_count INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'live',           -- live | frozen | ended | hidden
    current_level TEXT NOT NULL DEFAULT 'village',
    final_level TEXT,
    created_at TEXT NOT NULL,
    run_ended_at TEXT,
    purge_after TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    is_test INTEGER NOT NULL DEFAULT 0,
    hidden_reason TEXT,
    edited_at TEXT,                               -- owner 29 Dec 05:11 IST: editable for 1 hour after posting
    edit_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_status_author ON status_posts(author_id, created_at);
CREATE INDEX IF NOT EXISTS idx_status_purge ON status_posts(purge_after);

CREATE TABLE IF NOT EXISTS status_rounds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    status_id INTEGER NOT NULL REFERENCES status_posts(id) ON DELETE CASCADE,
    level TEXT NOT NULL,
    location_id TEXT NOT NULL,
    location_name TEXT,
    opens_at TEXT NOT NULL,
    closes_at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open',           -- open | closed | ranked
    score INTEGER,
    up_n INTEGER, down_n INTEGER, eye_n INTEGER,
    family_up_n INTEGER, family_down_n INTEGER, family_eye_n INTEGER,
    views_n INTEGER,                              -- owner 29 Dec: everyone who looked, voted or not
    cohort_n INTEGER,
    rank INTEGER,
    outcome TEXT,                                 -- top5 | earth_top5 | frozen | ended | removed
    closed_at TEXT,
    ranked_at TEXT,
    UNIQUE (status_id, level)
);
CREATE INDEX IF NOT EXISTS idx_status_rounds_place ON status_rounds(location_id, level, state);
CREATE INDEX IF NOT EXISTS idx_status_rounds_due ON status_rounds(state, closes_at);

CREATE TABLE IF NOT EXISTS status_votes (
    round_id INTEGER NOT NULL REFERENCES status_rounds(id) ON DELETE CASCADE,
    voter_id INTEGER NOT NULL,
    value INTEGER NOT NULL CHECK (value IN (-1, 0, 1)),
    voter_type TEXT NOT NULL CHECK (voter_type IN ('resident', 'family')),
    voted_at TEXT NOT NULL,
    PRIMARY KEY (round_id, voter_id)
);
CREATE TRIGGER IF NOT EXISTS status_votes_never_change BEFORE UPDATE ON status_votes
BEGIN SELECT RAISE(ABORT, 'A status vote cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS status_votes_kept_while_open BEFORE DELETE ON status_votes
WHEN (SELECT state FROM status_rounds WHERE id = OLD.round_id) = 'open'
BEGIN SELECT RAISE(ABORT, 'A status vote cannot be removed while voting is open'); END;

CREATE TABLE IF NOT EXISTS status_views (
    status_id INTEGER NOT NULL REFERENCES status_posts(id) ON DELETE CASCADE,
    viewer_id INTEGER NOT NULL,
    first_seen_at TEXT NOT NULL,
    PRIMARY KEY (status_id, viewer_id)
);

-- Owner rule 29 Dec 2026 05:32 IST: every status keeps total score, positive, negative and total
-- views per round. A view is one member (resident or family) who opened it in that round, whether
-- they voted or not; looking without voting is not a vote and the member may come back to vote.
CREATE TABLE IF NOT EXISTS status_round_views (
    round_id INTEGER NOT NULL REFERENCES status_rounds(id) ON DELETE CASCADE,
    viewer_id INTEGER NOT NULL,
    first_seen_at TEXT NOT NULL,
    PRIMARY KEY (round_id, viewer_id)
);

CREATE TABLE IF NOT EXISTS status_family_audience (
    status_id INTEGER NOT NULL REFERENCES status_posts(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,
    relation TEXT,
    added_at TEXT NOT NULL,
    PRIMARY KEY (status_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_status_audience_user ON status_family_audience(user_id);

CREATE TABLE IF NOT EXISTS status_rewards (
    round_id INTEGER PRIMARY KEY,
    status_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    level TEXT NOT NULL,
    location_id TEXT NOT NULL,
    qoins INTEGER NOT NULL,
    rule TEXT NOT NULL,
    minted INTEGER NOT NULL DEFAULT 1,            -- 0 for demo/test: shown, never minted
    paid_day TEXT NOT NULL,                       -- IST date of the round
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_status_rewards_day ON status_rewards(location_id, level, paid_day);

CREATE TABLE IF NOT EXISTS status_counters (
    scope TEXT NOT NULL,                          -- user | place
    scope_id TEXT NOT NULL,
    level TEXT NOT NULL,                          -- a level, or 'all'
    year INTEGER NOT NULL,
    metric TEXT NOT NULL,                         -- posted top5 frozen removed reached ended purged qoins remembrance
    n INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, scope_id, level, year, metric)
);

CREATE TABLE IF NOT EXISTS status_notices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,                           -- removed | top5 | frozen | ended
    level TEXT NOT NULL,
    location_name TEXT,
    score INTEGER,
    rank INTEGER,
    status_created_at TEXT,
    created_at TEXT NOT NULL,
    seen_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_status_notices_user ON status_notices(user_id, id);

CREATE TABLE IF NOT EXISTS status_voter_karma (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS status_job_runs (
    job TEXT PRIMARY KEY,
    started_at TEXT,
    finished_at TEXT,
    result_json TEXT
);
"""


class StatusError(ValueError):
    """A refusal with a stable error_code the page can translate (status.* keys)."""

    def __init__(self, message, error_code):
        super().__init__(message)
        self.error_code = error_code


class StatusForbidden(PermissionError):
    def __init__(self, message, error_code):
        super().__init__(message)
        self.error_code = error_code


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(status_posts)")}
    for col, decl in (("edited_at", "TEXT"), ("edit_count", "INTEGER NOT NULL DEFAULT 0")):
        if col not in cols:   # a database made by an earlier build of this branch
            conn.execute(f"ALTER TABLE status_posts ADD COLUMN {col} {decl}")
    if "views_n" not in {r[1] for r in conn.execute("PRAGMA table_info(status_rounds)")}:
        conn.execute("ALTER TABLE status_rounds ADD COLUMN views_n INTEGER")
    settings_core.ensure_tables(conn)
    conn.commit()


def config(conn) -> dict:
    return settings_core.get_many(conn, ALL_DEFAULTS)


# ---- time ----

def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _parse(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def ist_day(t: dt.datetime) -> str:
    return t.astimezone(IST).date().isoformat()


def ist_year(t: dt.datetime) -> int:
    return t.astimezone(IST).year


def round_anchor(now: dt.datetime, hour_ist: int = 6) -> dt.datetime:
    """The most recent daily round time at or before `now` (06:00 IST by default)."""
    local = now.astimezone(IST)
    anchor = local.replace(hour=hour_ist, minute=0, second=0, microsecond=0)
    if anchor > local:
        anchor -= dt.timedelta(days=1)
    return anchor.astimezone(dt.timezone.utc)


def next_round(now: dt.datetime, hour_ist: int = 6) -> dt.datetime:
    return round_anchor(now, hour_ist) + dt.timedelta(days=1)


# ---- people and places ----

def chain_of(present_location: dict) -> list[dict]:
    import board_core
    return board_core.chain_of(present_location or {})


def _user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def _user_chain(conn, user_id) -> list[dict]:
    u = _user(conn, user_id)
    if not u:
        return []
    try:
        return chain_of(json.loads(u["present_location_json"] or "{}"))
    except ValueError:
        return []


def _is_minor(conn, user_id) -> bool:
    import minor_core
    return minor_core.is_minor_id(conn, user_id)


def _account_hours(user, now) -> float:
    try:
        return (now - _parse(user["created_at"])).total_seconds() / 3600
    except Exception:
        return 1e9  # an unreadable legacy timestamp is an old account


def _resident_of(chain: list[dict], level: str, location_id: str) -> bool:
    return any(g["level"] == level and g["id"] == location_id for g in chain)


def place_member_count(conn, level: str, location_id: str) -> int:
    if level == "earth":
        return conn.execute("SELECT COUNT(*) FROM users WHERE is_demo = 0 AND is_removed = 0").fetchone()[0]
    return conn.execute(
        f"SELECT COUNT(*) FROM users WHERE json_extract(present_location_json, '$.{level}.id') = ? "
        "AND is_demo = 0 AND is_removed = 0", (location_id,)).fetchone()[0]


def _blocked(conn, viewer_id) -> set:
    import safety_core
    return safety_core.blocked_ids(conn, viewer_id)


# ---- family ----

def family_reach(conn, author_id: int) -> dict:
    """{user_id: relation label} for every linked member the author's kinship walk reaches."""
    import family_kinship
    try:
        kin = family_kinship.kinship_for(conn, author_id, "en")
    except Exception:  # a damaged tree never blocks a status
        return {}
    nodes = [n for n in kin.paths if n != kin.self_node]
    out = {}
    for i in range(0, len(nodes), 400):
        part = nodes[i:i + 400]
        rows = conn.execute(
            f"""SELECT fn.id, fn.claimed_user_id FROM family_nodes fn JOIN users u ON u.id = fn.claimed_user_id
                WHERE fn.id IN ({','.join('?' * len(part))}) AND u.is_removed = 0""", part).fetchall()
        for r in rows:
            if r["claimed_user_id"] and r["claimed_user_id"] != author_id:
                try:
                    label = kin.person_label(r["id"])
                except Exception:
                    label = None
                out[r["claimed_user_id"]] = label
    return out


_KIN_CACHE: dict = {}


def _viewer_lang():
    try:
        from flask import g, has_request_context
        return (g.get("lang") if has_request_context() else None) or "en"
    except Exception:
        return "en"


def relation_to_viewer(conn, viewer_id: int, author_id: int) -> str | None:
    """What the author is to the viewer ("Mother", "माँ"), from the VIEWER's own kinship walk and in
    the viewer's language. Walks are cached for a minute (a list shows many statuses)."""
    import family_kinship
    import time
    lang = _viewer_lang()
    key = (viewer_id, lang)
    hit = _KIN_CACHE.get(key)
    if not hit or time.time() - hit[0] > 60:
        if len(_KIN_CACHE) > 200:
            _KIN_CACHE.clear()
        try:
            hit = (time.time(), family_kinship.kinship_for(conn, viewer_id, lang))
        except Exception:
            hit = (time.time(), None)
        _KIN_CACHE[key] = hit
    kin = hit[1]
    if not kin:
        return None
    for r in conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (author_id,)):
        if r["id"] in kin.paths:
            try:
                return kin.person_label(r["id"])
            except Exception:
                return None
    return None


def _claimed_at(conn, user_id):
    row = conn.execute("SELECT claimed_at FROM family_nodes WHERE claimed_user_id = ? ORDER BY id LIMIT 1",
                       (user_id,)).fetchone()
    return row["claimed_at"] if row else None


def _linked_by(conn, target_id, acted_by_id) -> bool:
    try:
        return conn.execute("SELECT 1 FROM family_unilateral_links WHERE target_user_id = ? AND acted_by_user_id = ? LIMIT 1",
                            (target_id, acted_by_id)).fetchone() is not None
    except Exception:  # table not there yet
        return False


def is_family_voter(conn, author_id: int, viewer_id: int, now=None, cfg=None) -> bool:
    """True when the viewer's family vote may count in the author's Village round: reached by the
    author's kinship walk now, both Family Tree places claimed at least family_link_min_hours ago,
    and the viewer was not put into the tree by the author (a one-sided link the viewer never
    agreed to cannot bring votes)."""
    now = now or _utcnow()
    cfg = cfg or config(conn)
    if viewer_id == author_id:
        return False
    min_age = dt.timedelta(hours=cfg["status.family_link_min_hours"])
    for uid in (author_id, viewer_id):
        claimed = _claimed_at(conn, uid)
        if not claimed:
            return False
        try:
            if now - _parse(claimed) < min_age:
                return False
        except Exception:
            pass  # an unreadable legacy time counts as old
    if _linked_by(conn, viewer_id, author_id):
        return False
    return viewer_id in family_reach(conn, author_id)


# ---- counters ----

def bump(conn, scope: str, scope_id, level: str, year: int, metric: str, n: int = 1) -> None:
    conn.execute(
        """INSERT INTO status_counters (scope, scope_id, level, year, metric, n) VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(scope, scope_id, level, year, metric) DO UPDATE SET n = n + excluded.n""",
        (scope, str(scope_id), level, year, metric, n))


def _bump_both(conn, author_id, level, location_id, year, metric, n=1):
    bump(conn, "user", author_id, level, year, metric, n)
    bump(conn, "place", location_id, level, year, metric, n)


# ---- posting ----

def post_status(conn, user_id: int, present_location: dict, text: str = "", theme=None, kind: str = "normal",
                media_count: int = 0, lang_code: str | None = None, now=None, is_test: bool = False) -> int:
    """Create a status in the member's present village and open its 24-hour Village round."""
    now = now or _utcnow()
    cfg = config(conn)
    user = _user(conn, user_id)
    if not user:
        raise LookupError("Member not found")
    if _is_minor(conn, user_id):
        raise StatusForbidden("Posting a status opens at age 18.", "status.minor")
    if not user["is_demo"] and _account_hours(user, now) < cfg["status.min_account_hours"]:
        raise StatusForbidden("New accounts can post a status after their first 24 hours.", "status.account_too_new")
    if kind not in KINDS:
        raise StatusError("Unknown kind of status", "status.bad_kind")
    text = (text or "").strip()
    if len(text) > cfg["status.max_text_chars"]:
        raise StatusError(f"A status can have at most {cfg['status.max_text_chars']} characters.", "status.text_too_long")
    if not (0 <= int(media_count) <= cfg["status.max_images"]):
        raise StatusError(f"A status can have at most {cfg['status.max_images']} images.", "status.too_many_images")
    if not text and not media_count:
        raise StatusError("Write something or add a picture first.", "status.empty")
    chain = chain_of(present_location)
    village = next((g for g in chain if g["level"] == "village"), None)
    if not village:
        raise StatusForbidden("A status is posted from your village. Your present location has no village yet.",
                              "status.no_village")
    since = _iso(now - dt.timedelta(hours=24))
    used = conn.execute("SELECT COUNT(*) FROM status_posts WHERE author_id = ? AND created_at > ?",
                        (user_id, since)).fetchone()[0]
    if used >= cfg["status.per_member_per_day"]:
        raise StatusForbidden("You can post one status every 24 hours.", "status.daily_limit")
    theme_json = json.dumps(theme, ensure_ascii=False, sort_keys=True) if theme else None
    cur = conn.execute(
        """INSERT INTO status_posts (author_id, village_id, chain_json, kind, text, lang_code, theme_json, media_count,
                                     state, current_level, created_at, is_demo, is_test)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'live', 'village', ?, ?, ?)""",
        (user_id, village["id"], json.dumps(chain, ensure_ascii=False), kind, text, lang_code, theme_json,
         int(media_count), _iso(now), 1 if user["is_demo"] else 0, 1 if is_test else 0))
    status_id = cur.lastrowid
    closes = now + dt.timedelta(hours=cfg["status.window_hours"])
    _open_round(conn, status_id, "village", village, now, closes)
    for uid, rel in family_reach(conn, user_id).items():
        conn.execute("INSERT OR IGNORE INTO status_family_audience (status_id, user_id, relation, added_at) VALUES (?, ?, ?, ?)",
                     (status_id, uid, rel, _iso(now)))
    year = ist_year(now)
    _bump_both(conn, user_id, "village", village["id"], year, "posted")
    conn.commit()
    return status_id


def _open_round(conn, status_id, level, place, opens, closes):
    cur = conn.execute(
        """INSERT INTO status_rounds (status_id, level, location_id, location_name, opens_at, closes_at, state)
           VALUES (?, ?, ?, ?, ?, ?, 'open')""",
        (status_id, level, place["id"], place.get("name"), _iso(opens), _iso(closes)))
    author = conn.execute("SELECT author_id FROM status_posts WHERE id = ?", (status_id,)).fetchone()["author_id"]
    _bump_both(conn, author, level, place["id"], ist_year(opens), "reached")
    return cur.lastrowid


def _edit_until(st, cfg) -> dt.datetime:
    return _parse(st["created_at"]) + dt.timedelta(minutes=cfg["status.edit_minutes"])


def _village_open(conn, status_id, now):
    rnd = conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND level = 'village'", (status_id,)).fetchone()
    return rnd if (rnd and rnd["state"] == "open" and _parse(rnd["closes_at"]) > now) else None


KEEP = object()   # edit_status: leave this part as it is


def edit_status(conn, user_id: int, status_id: int, text: str | None = None, theme=KEEP, media_count: int | None = None,
                now=None) -> dict:
    """Owner rule 29 Dec 2026 05:11 IST: the author may edit a status for 1 hour after posting it
    (text, card design, pictures). After that hour it cannot be changed. Votes already given stay
    as they are (a vote is never changed); the status shows that it was edited.
    `media_count` None keeps the pictures; a number means the caller replaces them."""
    now = now or _utcnow()
    cfg = config(conn)
    st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if not st or st["author_id"] != user_id:
        raise LookupError("Status not found")
    if now > _edit_until(st, cfg) or st["current_level"] != "village" or not _village_open(conn, status_id, now):
        raise StatusForbidden(f"A status can be edited only in the first {cfg['status.edit_minutes']} minutes after posting.",
                              "status.edit_closed")
    new_text = st["text"] if text is None else (text or "").strip()
    if len(new_text) > cfg["status.max_text_chars"]:
        raise StatusError(f"A status can have at most {cfg['status.max_text_chars']} characters.", "status.text_too_long")
    new_media = st["media_count"] if media_count is None else int(media_count)
    if not (0 <= new_media <= cfg["status.max_images"]):
        raise StatusError(f"A status can have at most {cfg['status.max_images']} images.", "status.too_many_images")
    if not new_text and not new_media:
        raise StatusError("Write something or add a picture first.", "status.empty")
    theme_json = st["theme_json"] if theme is KEEP else (json.dumps(theme, ensure_ascii=False, sort_keys=True) if theme else None)
    conn.execute("UPDATE status_posts SET text = ?, theme_json = ?, media_count = ?, edited_at = ?, edit_count = edit_count + 1 "
                 "WHERE id = ?", (new_text, theme_json, new_media, _iso(now), status_id))
    conn.commit()
    return {"status_id": status_id, "edited_at": _iso(now)}


def delete_own(conn, user_id: int, status_id: int, now=None) -> None:
    """Owner rule 29 Dec 2026: the author may delete their status at any time during its 24 hours
    in the village. Once it has climbed above the village (or its village voting has closed) it
    cannot be deleted."""
    now = now or _utcnow()
    st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if not st or st["author_id"] != user_id:
        raise LookupError("Status not found")
    rnd = conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND level = 'village'", (status_id,)).fetchone()
    if not rnd or rnd["state"] != "open" or _parse(rnd["closes_at"]) <= now or st["current_level"] != "village":
        raise StatusForbidden("A status can be deleted only during its 24 hours in the village.", "status.delete_closed")
    conn.execute("UPDATE status_rounds SET state = 'closed', outcome = 'removed', closed_at = ? WHERE status_id = ?",
                 (_iso(now), status_id))
    _delete_status(conn, status_id)
    conn.commit()


def _delete_status(conn, status_id):
    """Everything about one status: votes, rounds, views, audience, images. Rounds must not be
    'open' (the vote trigger refuses deleting votes of an open round)."""
    conn.execute("DELETE FROM status_votes WHERE round_id IN (SELECT id FROM status_rounds WHERE status_id = ?)", (status_id,))
    conn.execute("DELETE FROM status_round_views WHERE round_id IN (SELECT id FROM status_rounds WHERE status_id = ?)", (status_id,))
    conn.execute("DELETE FROM status_rounds WHERE status_id = ?", (status_id,))
    conn.execute("DELETE FROM status_views WHERE status_id = ?", (status_id,))
    conn.execute("DELETE FROM status_family_audience WHERE status_id = ?", (status_id,))
    conn.execute("DELETE FROM status_posts WHERE id = ?", (status_id,))
    try:
        import status_media_core
        status_media_core.delete_for_status(status_id)
    except ImportError:
        pass


# ---- seeing and voting ----

def _open_round_of(conn, status_id):
    return conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND state = 'open' ORDER BY id DESC LIMIT 1",
                        (status_id,)).fetchone()


def _latest_round(conn, status_id):
    return conn.execute("SELECT * FROM status_rounds WHERE status_id = ? ORDER BY id DESC LIMIT 1", (status_id,)).fetchone()


def viewer_role(conn, viewer_id: int, chain: list[dict], st, rnd) -> str | None:
    """'author', 'resident', 'family' or None (may not see this status)."""
    if st["author_id"] == viewer_id:
        return "author"
    viewer = _user(conn, viewer_id)
    if not viewer:
        return None
    if bool(viewer["is_demo"]) != bool(st["is_demo"]):
        return None  # demo statuses are for demo users only, and the other way round
    if st["state"] == "hidden":
        return None
    if _resident_of(chain, rnd["level"], rnd["location_id"]):
        return "resident"
    if rnd["level"] == "village" and conn.execute(
            "SELECT 1 FROM status_family_audience WHERE status_id = ? AND user_id = ?", (st["id"], viewer_id)).fetchone():
        return "family"
    return None


def close_due(conn, now=None) -> int:
    """Close rounds whose time is up and work out their scores (lazily on reads, and in the round).
    Closing only reveals the result; ranking and climbing wait for the daily round."""
    now = now or _utcnow()
    cfg = config(conn)
    due = conn.execute("SELECT * FROM status_rounds WHERE state = 'open' AND closes_at <= ?", (_iso(now),)).fetchall()
    for r in due:
        cap = cfg["status.family_vote_cap"]
        votes = conn.execute("SELECT value, voter_type FROM status_votes WHERE round_id = ? ORDER BY voted_at, voter_id",
                             (r["id"],)).fetchall()
        res = [v["value"] for v in votes if v["voter_type"] == "resident"]
        fam = [v["value"] for v in votes if v["voter_type"] == "family"][:cap]
        views = conn.execute("SELECT COUNT(*) FROM status_round_views WHERE round_id = ?", (r["id"],)).fetchone()[0]
        conn.execute(
            """UPDATE status_rounds SET state = 'closed', closed_at = ?, score = ?, up_n = ?, down_n = ?, eye_n = ?,
                                       family_up_n = ?, family_down_n = ?, family_eye_n = ?, views_n = ? WHERE id = ?""",
            (_iso(now), sum(res) + sum(fam), res.count(1), res.count(-1), res.count(0),
             fam.count(1), fam.count(-1), fam.count(0), max(views, len(votes)), r["id"]))
    if due:
        conn.commit()
    return len(due)


def cast_vote(conn, voter_id: int, present_location: dict, status_id: int, value: int, now=None) -> dict:
    now = now or _utcnow()
    cfg = config(conn)
    if value not in VOTE_VALUES:
        raise StatusError("A vote is up or down.", "status.bad_vote")
    close_due(conn, now)
    st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if not st:
        raise LookupError("Status not found")
    # Owner rule 29 Dec 2026: looking is not a vote. A normal status takes up or down only; a
    # remembrance status takes Pranam only (stored as 0, never scored).
    if st["kind"] != "remembrance" and value == 0:
        raise StatusError("A vote is up or down. Just looking is counted as a view.", "status.bad_vote")
    rnd = _open_round_of(conn, status_id)
    if not rnd or _parse(rnd["closes_at"]) <= now:
        raise StatusForbidden("Voting on this status has closed.", "status.closed")
    role = viewer_role(conn, voter_id, chain_of(present_location), st, rnd)
    if role is None:
        raise StatusForbidden("Only people living here, and the author's family at village level, can vote.",
                              "status.not_allowed")
    if role == "author":
        raise StatusForbidden("You cannot vote on your own status.", "status.own")
    if _is_minor(conn, voter_id):
        raise StatusForbidden("Voting opens at age 18.", "status.minor")
    voter = _user(conn, voter_id)
    if not voter["is_demo"] and _account_hours(voter, now) < cfg["status.min_account_hours"]:
        raise StatusForbidden("New accounts can vote after their first 24 hours.", "status.account_too_new")
    if st["kind"] == "remembrance" and value != 0:
        raise StatusError("A remembrance status takes Pranam only.", "status.remembrance_only")
    if conn.execute("SELECT 1 FROM status_votes WHERE round_id = ? AND voter_id = ?", (rnd["id"], voter_id)).fetchone():
        raise StatusForbidden("You have already voted on this status.", "status.already_voted")
    if role == "family":
        if not is_family_voter(conn, st["author_id"], voter_id, now, cfg):
            raise StatusForbidden("Family votes count once your Family Tree link is confirmed for 72 hours.",
                                  "status.family_not_confirmed")
        n = conn.execute("SELECT COUNT(*) FROM status_votes WHERE round_id = ? AND voter_type = 'family'",
                         (rnd["id"],)).fetchone()[0]
        if n >= cfg["status.family_vote_cap"]:
            raise StatusForbidden("This status already has the most family votes it can count.", "status.family_cap")
    conn.execute("INSERT INTO status_votes (round_id, voter_id, value, voter_type, voted_at) VALUES (?, ?, ?, ?, ?)",
                 (rnd["id"], voter_id, value, role, _iso(now)))
    conn.execute("INSERT OR IGNORE INTO status_views (status_id, viewer_id, first_seen_at) VALUES (?, ?, ?)",
                 (status_id, voter_id, _iso(now)))
    conn.execute("INSERT OR IGNORE INTO status_round_views (round_id, viewer_id, first_seen_at) VALUES (?, ?, ?)",
                 (rnd["id"], voter_id, _iso(now)))
    _voter_karma(conn, voter_id, now, cfg)
    conn.commit()
    return {"status_id": status_id, "my_vote": value, "level": rnd["level"], "closes_at": rnd["closes_at"]}


def _voter_karma(conn, voter_id, now, cfg):
    """+1 individual Karma the first time in an IST day a member reaches the vote count."""
    voter = _user(conn, voter_id)
    if voter["is_demo"]:
        return
    day = ist_day(now)
    start = (dt.datetime.fromisoformat(day).replace(tzinfo=IST)).astimezone(dt.timezone.utc)
    n = conn.execute("SELECT COUNT(*) FROM status_votes WHERE voter_id = ? AND voted_at >= ?",
                     (voter_id, _iso(start))).fetchone()[0]
    if n < cfg["status.voter_karma_min_votes"]:
        return
    cur = conn.execute("INSERT OR IGNORE INTO status_voter_karma (user_id, day) VALUES (?, ?)", (voter_id, day))
    if cur.rowcount:
        import karma_core
        karma_core.add_individual_karma(conn, voter_id, "noncommercial", 1, f"Voted on statuses ({day})")


def mark_seen(conn, viewer_id: int, status_id: int, now=None, round_id: int | None = None) -> None:
    """Seen by this member (New/Seen in the list) and, for an open round, one view in its count."""
    now = now or _utcnow()
    conn.execute("INSERT OR IGNORE INTO status_views (status_id, viewer_id, first_seen_at) VALUES (?, ?, ?)",
                 (status_id, viewer_id, _iso(now)))
    if round_id:
        conn.execute("INSERT OR IGNORE INTO status_round_views (round_id, viewer_id, first_seen_at) VALUES (?, ?, ?)",
                     (round_id, viewer_id, _iso(now)))
    conn.commit()


# ---- what a viewer receives (never a score while a round is open) ----

def _counts_public(conn, rnd) -> dict:
    """Closed-round counts through the <5 rule; everything '<5' in a place with under 5 members."""
    from count_privacy import public_count, HIDDEN
    small = place_member_count(conn, rnd["level"], rnd["location_id"]) < 5
    out = {}
    ups = (rnd["up_n"] or 0) + (rnd["family_up_n"] or 0)
    downs = (rnd["down_n"] or 0) + (rnd["family_down_n"] or 0)
    pranam = (rnd["eye_n"] or 0) + (rnd["family_eye_n"] or 0)
    views = max(rnd["views_n"] or 0, ups + downs + pranam)
    raw = {"up": ups, "down": downs, "views": views, "no_vote": views - ups - downs, "pranam": pranam}
    for k, total in raw.items():
        out[k] = HIDDEN if small and total else public_count(total)
    return out


def round_json(conn, rnd, open_now: bool) -> dict:
    out = {"level": rnd["level"], "location_id": rnd["location_id"], "location_name": rnd["location_name"],
           "opens_at": rnd["opens_at"], "closes_at": rnd["closes_at"], "state": "open" if open_now else rnd["state"]}
    if not open_now:
        out.update({"score": rnd["score"], "rank": rnd["rank"], "cohort": rnd["cohort_n"], "outcome": rnd["outcome"],
                    "top5": rnd["outcome"] in ("top5", "earth_top5"), "counts": _counts_public(conn, rnd)})
    return out


def status_json(conn, viewer_id: int, st, rnd, role: str, now) -> dict:
    open_now = rnd["state"] == "open" and _parse(rnd["closes_at"]) > now
    author = _user(conn, st["author_id"])
    my = conn.execute("SELECT value FROM status_votes WHERE round_id = ? AND voter_id = ?", (rnd["id"], viewer_id)).fetchone()
    seen = conn.execute("SELECT 1 FROM status_views WHERE status_id = ? AND viewer_id = ?", (st["id"], viewer_id)).fetchone()
    rel = None
    if role in ("family", "resident"):   # a relative living in the same village still shows the relation
        if conn.execute("SELECT 1 FROM status_family_audience WHERE status_id = ? AND user_id = ?",
                        (st["id"], viewer_id)).fetchone():
            rel = relation_to_viewer(conn, viewer_id, st["author_id"])
    journey = [round_json(conn, r, False) for r in conn.execute(
        "SELECT * FROM status_rounds WHERE status_id = ? AND state = 'ranked' ORDER BY id", (st["id"],))]
    can_vote = (open_now and role in ("resident", "family") and my is None and not _is_minor(conn, viewer_id))
    cfg = config(conn)
    village_open = role == "author" and st["current_level"] == "village" and _village_open(conn, st["id"], now) is not None
    edit_until = _edit_until(st, cfg)
    return {
        "id": st["id"], "kind": st["kind"], "text": st["text"], "lang_code": st["lang_code"],
        "theme": json.loads(st["theme_json"]) if st["theme_json"] else None, "media_count": st["media_count"],
        "created_at": st["created_at"], "author": {"id": st["author_id"], "name": _display_name(author)},
        "role": role, "relation": rel, "seen": bool(seen), "my_vote": my["value"] if my else None,
        "can_vote": bool(can_vote), "round": round_json(conn, rnd, open_now), "journey": journey,
        "next_round_at": _iso(next_round(now, cfg["status.round_hour_ist"])),
        "hidden": st["state"] == "hidden" and role == "author",
        "edited": bool(st["edited_at"]), "edit_count": st["edit_count"],
        "can_edit": bool(village_open and now <= edit_until), "edit_until": _iso(edit_until) if role == "author" else None,
        "can_delete": bool(village_open),
    }


def _display_name(user) -> str:
    if not user:
        return ""
    try:
        if user["hide_identity"]:
            return "Private member"
    except (IndexError, KeyError):
        pass
    return user["name"]


def list_for_level(conn, viewer_id: int, present_location: dict, level: str, now=None) -> dict:
    """Statuses in the viewer's own place at `level`: open ones and ones waiting for the round.
    New (not yet seen) first, then seen; the viewer's own status pinned on top."""
    now = now or _utcnow()
    close_due(conn, now)
    chain = chain_of(present_location)
    place = next((g for g in chain if g["level"] == level), None)
    if not place:
        return {"level": level, "place": None, "statuses": []}
    blocked = _blocked(conn, viewer_id)
    rows = conn.execute(
        """SELECT r.id AS rid FROM status_rounds r JOIN status_posts s ON s.id = r.status_id
           WHERE r.level = ? AND r.location_id = ? AND r.state IN ('open', 'closed')
             AND (s.state = 'live' OR (s.state = 'hidden' AND s.author_id = ?))""",
        (level, place["id"], viewer_id)).fetchall()
    out = []
    for row in rows:
        rnd = conn.execute("SELECT * FROM status_rounds WHERE id = ?", (row["rid"],)).fetchone()
        st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (rnd["status_id"],)).fetchone()
        if st["author_id"] in blocked:
            continue
        role = viewer_role(conn, viewer_id, chain, st, rnd)
        if role in ("author", "resident"):
            out.append(status_json(conn, viewer_id, st, rnd, role, now))
    out.sort(key=lambda s: (s["role"] != "author", s["seen"], [-ord(c) for c in s["created_at"]]))
    return {"level": level, "place": place, "statuses": out,
            "next_round_at": _iso(next_round(now, config(conn)["status.round_hour_ist"]))}


def family_list(conn, viewer_id: int, now=None) -> list[dict]:
    """Village statuses of the viewer's family that are still open for voting, wherever the relative
    lives (owner 29 Dec 2026: the Status list shows them as their own section, apart from the village)."""
    now = now or _utcnow()
    close_due(conn, now)
    blocked = _blocked(conn, viewer_id)
    rows = conn.execute(
        """SELECT s.* FROM status_family_audience a JOIN status_posts s ON s.id = a.status_id
           WHERE a.user_id = ? AND s.state = 'live' AND s.current_level = 'village' ORDER BY s.created_at DESC""",
        (viewer_id,)).fetchall()
    chain = _user_chain(conn, viewer_id)
    out = []
    for st in rows:
        if st["author_id"] in blocked:
            continue
        rnd = conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND level = 'village'", (st["id"],)).fetchone()
        if not rnd or rnd["state"] != "open":   # owner 29 Dec: only those still open for voting
            continue
        role = viewer_role(conn, viewer_id, chain, st, rnd)
        if role:
            out.append(status_json(conn, viewer_id, st, rnd, role, now))
    out.sort(key=lambda s: (s["seen"], [-ord(c) for c in s["created_at"]]))
    return out


def open_status(conn, viewer_id: int, present_location: dict, status_id: int, now=None) -> dict:
    now = now or _utcnow()
    close_due(conn, now)
    st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if not st or st["author_id"] in _blocked(conn, viewer_id):
        raise LookupError("Status not found")
    chain = chain_of(present_location)
    rnd = _open_round_of(conn, status_id) or _latest_round(conn, status_id)
    role = viewer_role(conn, viewer_id, chain, st, rnd) if rnd else None
    if role is None:
        # A frozen status is readable where it froze or was Top-5, by that place's residents.
        for r in conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND outcome IN ('top5','earth_top5','frozen') "
                              "ORDER BY id DESC", (status_id,)):
            if _resident_of(chain, r["level"], r["location_id"]):
                rnd, role = r, "archive"
                break
    if role is None:
        raise StatusForbidden("This status is not shown to you.", "status.not_allowed")
    if role != "archive":
        counts = role in ("resident", "family") and rnd["state"] == "open" and _parse(rnd["closes_at"]) > now
        mark_seen(conn, viewer_id, status_id, now, rnd["id"] if counts else None)
    return status_json(conn, viewer_id, st, rnd, role, now)


def can_see(conn, viewer_id: int, present_location: dict, status_id: int, now=None) -> bool:
    """The same rule as open_status, without marking the status seen (used for its images)."""
    try:
        st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
        if not st or st["author_id"] in _blocked(conn, viewer_id):
            return False
        chain = chain_of(present_location)
        rnd = _open_round_of(conn, status_id) or _latest_round(conn, status_id)
        if rnd and viewer_role(conn, viewer_id, chain, st, rnd):
            return True
        for r in conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND outcome IN ('top5','earth_top5','frozen')",
                              (status_id,)):
            if _resident_of(chain, r["level"], r["location_id"]):
                return True
    except Exception:
        return False
    return False


# Owner rule 29 Dec 2026 05:18 IST (replaces design decision 11): members who view or subscribe to
# another place see only its collective board posts and statistics, never its statuses, live or
# frozen. A status is seen only by the members living in that place, plus the author's family at
# village level. There is deliberately no hook to the subscription module here.


# ---- the daily round ----

def run_round(conn, now=None) -> dict:
    """Close what is due, then rank every place's closed rounds. Safe to call twice."""
    now = now or _utcnow()
    cfg = config(conn)
    close_due(conn, now)
    hour = cfg["status.round_hour_ist"]
    opens = now
    closes = next_round(now, hour)
    if closes - opens < dt.timedelta(hours=12):   # a late run still gives a full day
        closes += dt.timedelta(days=1)
    groups: dict[tuple, list] = {}
    for r in conn.execute(
            """SELECT r.*, s.author_id, s.kind, s.is_demo, s.is_test, s.chain_json, s.created_at AS posted_at
               FROM status_rounds r JOIN status_posts s ON s.id = r.status_id
               WHERE r.state = 'closed' AND s.state = 'live'""").fetchall():
        groups.setdefault((r["level"], r["location_id"], r["is_demo"], r["is_test"]), []).append(r)
    summary = {"ranked": 0, "top5": 0, "frozen": 0, "removed": 0, "ended": 0, "qoins": 0}
    paid_today: dict[str, int] = {}
    day = ist_day(now)
    for (level, location_id, _demo, _test), rounds in groups.items():
        cohort = [r for r in rounds if r["kind"] != "remembrance"]
        for r in rounds:
            if r["kind"] == "remembrance":
                _bump_both(conn, r["author_id"], level, location_id, ist_year(now), "remembrance")
                _delete_status(conn, r["status_id"])
                summary["ended"] += 1
        cohort.sort(key=lambda r: (-(r["score"] or 0), -((r["up_n"] or 0) + (r["family_up_n"] or 0)),
                                   (r["down_n"] or 0) + (r["family_down_n"] or 0), r["posted_at"], r["status_id"]))
        top = []
        for r in cohort:
            votes = sum((r[k] or 0) for k in ("up_n", "down_n", "family_up_n", "family_down_n"))   # up/down votes only
            if len(top) < 5 and (r["score"] or 0) >= 1 and votes >= cfg["status.min_votes_to_climb"]:
                top.append(r["id"])
        payments = []
        for i, r in enumerate(cohort, start=1):
            score = r["score"] or 0
            if r["id"] in top:
                rank5 = top.index(r["id"]) + 1
                outcome = "earth_top5" if level == "earth" else "top5"
                payments.append((r, status_rewards_core.top_amount(cfg, level, rank5), f"top5:{rank5}", True))
            elif score > 0:
                outcome = "frozen"
                payments.append((r, status_rewards_core.band_amount(cfg, level, score), "band", False))
            else:
                outcome = "removed" if level == "village" else "ended"
            _finish(conn, r, outcome, i, len(cohort), now)
            summary[{"top5": "top5", "earth_top5": "top5", "frozen": "frozen", "removed": "removed", "ended": "ended"}[outcome]] += 1
            summary["ranked"] += 1
            if outcome == "top5":
                chain = json.loads(r["chain_json"])
                idx = next((j for j, g in enumerate(chain) if g["level"] == level), None)
                nxt = chain[idx + 1] if idx is not None and idx + 1 < len(chain) else None
                if nxt:
                    _open_round(conn, r["status_id"], nxt["level"], nxt, opens, closes)
                    conn.execute("UPDATE status_posts SET current_level = ? WHERE id = ?", (nxt["level"], r["status_id"]))
                else:
                    _end_run(conn, r["status_id"], level, now, cfg)
            elif outcome in ("earth_top5", "frozen", "ended"):
                _end_run(conn, r["status_id"], level, now, cfg)
            elif outcome == "removed":
                if score < 0 and not r["is_demo"] and not r["is_test"]:
                    import karma_core
                    karma_core.add_individual_karma(conn, r["author_id"], "penalty", -1,
                                                    f"Status removed at Village (score {score:+d})")
                _delete_status(conn, r["status_id"])
        summary["qoins"] += _pay(conn, payments, level, location_id, day, now, cfg, paid_today)
    conn.commit()
    return summary


def _finish(conn, r, outcome, rank, cohort_n, now):
    conn.execute("UPDATE status_rounds SET state = 'ranked', outcome = ?, rank = ?, cohort_n = ?, ranked_at = ? WHERE id = ?",
                 (outcome, rank, cohort_n, _iso(now), r["id"]))
    year = ist_year(now)
    metric = {"top5": "top5", "earth_top5": "top5", "frozen": "frozen", "removed": "removed", "ended": "ended"}[outcome]
    _bump_both(conn, r["author_id"], r["level"], r["location_id"], year, metric)
    if r["kind"] != "remembrance":
        conn.execute(
            """INSERT INTO status_notices (user_id, kind, level, location_name, score, rank, status_created_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (r["author_id"], "top5" if outcome == "earth_top5" else outcome, r["level"], r["location_name"], r["score"], rank,
             r["posted_at"], _iso(now)))


def _end_run(conn, status_id, level, now, cfg):
    conn.execute("UPDATE status_posts SET state = 'frozen', final_level = ?, run_ended_at = ?, purge_after = ? WHERE id = ?",
                 (level, _iso(now), _iso(now + dt.timedelta(days=cfg["status.freeze_days"])), status_id))
    media = conn.execute("SELECT media_count FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if media and media["media_count"]:
        import status_media_core
        status_media_core.shrink_for_freeze(status_id)   # 720 px copy kept for the Freeze year


def _pay(conn, payments, level, location_id, day, now, cfg, paid_today) -> int:
    """Top-5 first, then score bands highest first; Village rounds share the daily village cap."""
    import wallet_core
    import karma_core
    total = 0
    if level == "village":
        if location_id not in paid_today:
            paid_today[location_id] = conn.execute(
                "SELECT COALESCE(SUM(qoins), 0) FROM status_rewards WHERE level = 'village' AND location_id = ? AND paid_day = ?",
                (location_id, day)).fetchone()[0]
    payments = sorted(payments, key=lambda p: (not p[3], -(p[0]["score"] or 0)))
    for r, amount, rule, is_top in payments:
        if amount <= 0:
            continue
        if level == "village":
            room = cfg["status.village_daily_cap"] - paid_today[location_id]
            if not is_top:
                amount = min(amount, max(0, room))
            if amount <= 0:
                continue
        minted = 0 if (r["is_demo"] or r["is_test"]) else 1
        cur = conn.execute(
            """INSERT OR IGNORE INTO status_rewards (round_id, status_id, author_id, level, location_id, qoins, rule, minted,
                                                     paid_day, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (r["id"], r["status_id"], r["author_id"], level, location_id, amount, rule, minted, day, _iso(now)))
        if not cur.rowcount:
            continue  # already paid for this round
        if level == "village":
            paid_today[location_id] += amount
        if not minted:
            continue
        label = f"status:{level}:{rule}"
        wallet_core.mint_qoins(conn, "user", str(r["author_id"]), amount, label, related_post_id=r["status_id"])
        if level == "village":
            karma_core.add_individual_karma(conn, r["author_id"], "noncommercial", amount, f"Status {level} {rule}")
        else:
            karma_core.bump_collective_karma(conn, location_id, level, amount, f"Status {level} {rule}")
        bump(conn, "user", r["author_id"], "all", ist_year(now), "qoins", amount)
        total += amount
    return total


# ---- one year later ----

def purge_due(conn, now=None) -> int:
    """Delete statuses whose year in the Freeze archive is over. Counters stay."""
    now = now or _utcnow()
    rows = conn.execute("SELECT * FROM status_posts WHERE purge_after IS NOT NULL AND purge_after <= ?", (_iso(now),)).fetchall()
    for st in rows:
        for r in conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND outcome IN ('top5','earth_top5','frozen')",
                              (st["id"],)).fetchall():
            _bump_both(conn, st["author_id"], r["level"], r["location_id"], ist_year(_parse(r["ranked_at"])), "purged")
        _delete_status(conn, st["id"])
    if rows:
        conn.commit()
    return len(rows)


# ---- the Freeze archive and the numbers ----

def freeze_view(conn, viewer_id: int, present_location: dict, level: str, location_id: str | None = None,
                now=None) -> dict:
    """Frozen and Top-5 statuses at one place and level, with the place's counts."""
    now = now or _utcnow()
    chain = chain_of(present_location)
    if location_id is None:
        place = next((g for g in chain if g["level"] == level), None)
        location_id = place["id"] if place else None
    if not location_id:
        return {"level": level, "location_id": None, "statuses": [], "counts": {}}
    if not _resident_of(chain, level, location_id):
        raise StatusForbidden("This archive is shown to people living here.", "status.not_allowed")
    blocked = _blocked(conn, viewer_id)
    out = []
    for r in conn.execute(
            """SELECT r.* FROM status_rounds r JOIN status_posts s ON s.id = r.status_id
               WHERE r.level = ? AND r.location_id = ? AND r.outcome IN ('top5','earth_top5','frozen')
               ORDER BY r.score DESC, r.ranked_at DESC""", (level, location_id)).fetchall():
        st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (r["status_id"],)).fetchone()
        if st["author_id"] in blocked or st["state"] == "hidden":
            continue
        viewer = _user(conn, viewer_id)
        if bool(st["is_demo"]) != bool(viewer["is_demo"]):
            continue
        item = status_json(conn, viewer_id, st, r, "archive", now)
        item["kept_until"] = st["purge_after"]
        out.append(item)
    return {"level": level, "location_id": location_id, "statuses": out, "counts": place_counts(conn, level, location_id)}


def place_counts(conn, level: str, location_id: str) -> dict:
    """Frozen now (live count) and per-year history (status_counters), with the <5 rule for small places."""
    from count_privacy import HIDDEN
    small = place_member_count(conn, level, location_id) < 5
    now_n = conn.execute(
        """SELECT COUNT(*) FROM status_rounds WHERE level = ? AND location_id = ? AND outcome IN ('top5','earth_top5','frozen')""",
        (level, location_id)).fetchone()[0]
    top_n = conn.execute(
        """SELECT COUNT(*) FROM status_rounds WHERE level = ? AND location_id = ? AND outcome IN ('top5','earth_top5')""",
        (level, location_id)).fetchone()[0]
    years = {}
    for row in conn.execute("SELECT year, metric, n FROM status_counters WHERE scope = 'place' AND scope_id = ? AND level = ?",
                            (location_id, level)):
        years.setdefault(row["year"], {})[row["metric"]] = row["n"]

    def shown(n):
        return HIDDEN if small and n else n
    return {"frozen_now": shown(now_n), "top5_now": shown(top_n),
            "years": {y: {m: shown(n) for m, n in d.items()} for y, d in sorted(years.items(), reverse=True)}}


def place_stats(conn, level: str, location_id: str, now=None) -> dict:
    """Numbers only, for the Statistics sheet: no status text, picture or author ever leaves here, so the
    numbers may be shown to anyone who may see the place's statistics. The <5 rule hides small places."""
    from count_privacy import HIDDEN, public_count
    now = now or _utcnow()
    small = place_member_count(conn, level, location_id) < 5
    open_n = conn.execute(
        """SELECT COUNT(*) FROM status_rounds r JOIN status_posts s ON s.id = r.status_id
           WHERE r.level = ? AND r.location_id = ? AND r.state = 'open' AND s.state = 'live'""",
        (level, location_id)).fetchone()[0]
    counts = place_counts(conn, level, location_id)
    year = ist_year(now)
    this_year = {}
    for row in conn.execute("SELECT metric, n FROM status_counters WHERE scope = 'place' AND scope_id = ? AND level = ? AND year = ?",
                            (location_id, level, year)):
        this_year[row["metric"]] = row["n"]

    def shown(n):   # the public Statistics rule: <5 hidden, the rest rounded to the nearest 5
        return HIDDEN if small and n else public_count(n)
    arrived = this_year.get("posted", 0) if level == "village" else this_year.get("reached", 0)
    return {"level": level, "location_id": location_id, "year": year,
            "open_now": shown(open_n), "frozen_now": shown(counts["frozen_now"]), "top5_now": shown(counts["top5_now"]),
            "arrived_this_year": shown(arrived), "top5_this_year": shown(this_year.get("top5", 0))}


def user_history(conn, user_id: int, year: int | None = None, now=None) -> dict:
    """Numbers only (owner rule): posted, reached, Top-5, frozen now, removed per level, Qoins."""
    now = now or _utcnow()
    years = sorted({r[0] for r in conn.execute("SELECT DISTINCT year FROM status_counters WHERE scope = 'user' AND scope_id = ?",
                                               (str(user_id),))}, reverse=True)
    year = year or (years[0] if years else ist_year(now))
    by_level = {lv: {"reached": 0, "top5": 0, "frozen": 0, "removed": 0, "ended": 0, "purged": 0} for lv in LEVELS}
    posted = qoins = 0
    for r in conn.execute("SELECT level, metric, n FROM status_counters WHERE scope = 'user' AND scope_id = ? AND year = ?",
                          (str(user_id), year)):
        if r["level"] == "all" and r["metric"] == "qoins":
            qoins = r["n"]
        elif r["metric"] == "posted":
            posted += r["n"]
        elif r["level"] in by_level and r["metric"] in by_level[r["level"]]:
            by_level[r["level"]][r["metric"]] = r["n"]
    frozen_now = {lv: 0 for lv in LEVELS}
    for r in conn.execute(
            """SELECT r.level, COUNT(*) AS n FROM status_rounds r JOIN status_posts s ON s.id = r.status_id
               WHERE s.author_id = ? AND r.outcome IN ('top5','earth_top5','frozen') GROUP BY r.level""", (user_id,)):
        frozen_now[r["level"]] = r["n"]
    notices = [dict(n) for n in conn.execute(
        "SELECT kind, level, location_name, score, rank, status_created_at, created_at FROM status_notices "
        "WHERE user_id = ? ORDER BY id DESC LIMIT 20", (user_id,))]
    return {"year": year, "years": years or [year], "posted": posted, "qoins": qoins,
            "levels": [{"level": lv, **by_level[lv], "frozen_now": frozen_now[lv]} for lv in LEVELS],
            "notices": notices}


# ---- moderation ----

def staff_hide(conn, status_id: int, staff_user_id: int, reason: str, actor_role: str = "staff", now=None) -> None:
    """Staff remove a status for a rule break: deleted at once, pays nothing, counted as removed,
    and written to the staff audit log."""
    now = now or _utcnow()
    if not (reason or "").strip():
        raise StatusError("Give a reason.", "status.reason_needed")
    st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if not st:
        raise LookupError("Status not found")
    rnd = _open_round_of(conn, status_id) or _latest_round(conn, status_id)
    conn.execute("UPDATE status_rounds SET state = 'closed', closed_at = COALESCE(closed_at, ?) WHERE status_id = ? AND state = 'open'",
                 (_iso(now), status_id))
    if rnd:
        _bump_both(conn, st["author_id"], rnd["level"], rnd["location_id"], ist_year(now), "removed")
    import staff_core
    staff_core.log_action(conn, staff_user_id, actor_role, "status_remove", "status", status_id,
                          location_id=rnd["location_id"] if rnd else st["village_id"],
                          before={"text": st["text"][:200], "author_id": st["author_id"]}, note=reason, commit=False)
    _delete_status(conn, status_id)
    conn.commit()


def hide_if_reported(conn, status_id: int, now=None) -> bool:
    """Called after a report is filed. When `status.report_hide_count` different members have open
    reports on a live status, it is hidden from everyone but its author until a Mentor removes or
    restores it. Its round keeps its time; a hidden status is not ranked (run_round ranks live ones)."""
    now = now or _utcnow()
    n = conn.execute("SELECT COUNT(DISTINCT reporter_user_id) FROM abuse_reports WHERE target_kind = 'status' "
                     "AND target_id = ? AND status = 'open'", (status_id,)).fetchone()[0]
    if n < config(conn)["status.report_hide_count"]:
        return False
    cur = conn.execute("UPDATE status_posts SET state = 'hidden', hidden_reason = 'reports' WHERE id = ? AND state = 'live'",
                       (status_id,))
    conn.commit()
    return bool(cur.rowcount)


def staff_restore(conn, status_id: int, staff_user_id: int, note: str = "", actor_role: str = "staff") -> None:
    """A Mentor finds nothing wrong with a status hidden by reports: it shows again. If its round
    closed meanwhile it is ranked at the next daily round."""
    st = conn.execute("SELECT * FROM status_posts WHERE id = ?", (status_id,)).fetchone()
    if not st:
        raise LookupError("Status not found")
    if st["state"] != "hidden":
        raise StatusError("This status is not hidden.", "status.not_hidden")
    conn.execute("UPDATE status_posts SET state = 'live', hidden_reason = NULL WHERE id = ?", (status_id,))
    import staff_core
    staff_core.log_action(conn, staff_user_id, actor_role, "status_restore", "status", status_id,
                          location_id=st["village_id"], note=note or None, commit=False)
    conn.commit()


def status_job_lock(conn, job: str, now, stale_minutes: int = 30) -> bool:
    row = conn.execute("SELECT started_at, finished_at FROM status_job_runs WHERE job = ?", (job,)).fetchone()
    if row and row["started_at"] and (not row["finished_at"] or row["finished_at"] < row["started_at"]):
        if now - _parse(row["started_at"]) < dt.timedelta(minutes=stale_minutes):
            return False
    conn.execute("INSERT INTO status_job_runs (job, started_at) VALUES (?, ?) ON CONFLICT(job) DO UPDATE SET started_at = excluded.started_at",
                 (job, _iso(now)))
    conn.commit()
    return True


def status_job_done(conn, job: str, now, result) -> None:
    conn.execute("UPDATE status_job_runs SET finished_at = ?, result_json = ? WHERE job = ?",
                 (_iso(now), json.dumps(result), job))
    conn.commit()
