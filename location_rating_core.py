"""Community Rating of a place by outsiders (owner, 28 Dec 2026; plan decisions D12-D14).

Who may rate a place (Country, Zone, State or District only):
  - a member with heritage access to it or a live watch of it (location_access_core.access_for);
  - 18 or older, an account at least 7 days old, not a demo account;
  - never a resident (they see the score, they do not rate their own place); staff reading from the
    Back Office do not rate either.
One rating per member per place, 1 to 5 stars, no written review. It can be changed once every
30 days, only while the member still has access. It counts for 12 months from the day it was
given or last changed, and stops counting at once if the member comes to live there.
At most 10 NEW ratings a day per member.

The score is a Bayesian average that starts every place at 3.0 with a weight of 10:
    score = (10 * 3.0 + sum of stars) / (10 + n)
shown to one decimal, and only once n >= 5. The rater count is shown like every other count
(count_privacy.public_count: hidden below 5, then rounded to 5). Each level is scored on its own:
a District's ratings do not feed its State. Raters are never named.
"""
from __future__ import annotations

import datetime as dt

import count_privacy

RATEABLE_LEVELS = ("country", "zone", "state", "district")
PRIOR_MEAN = 3.0
PRIOR_WEIGHT = 10
MIN_RATERS = 5
CHANGE_EVERY_DAYS = 30
COUNTS_FOR_DAYS = 365
MIN_ACCOUNT_DAYS = 7
NEW_PER_DAY = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS location_ratings (
    location_id TEXT NOT NULL,
    level TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    stars INTEGER NOT NULL,
    basis TEXT NOT NULL,                 -- heritage | watch
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (location_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_location_ratings_user ON location_ratings(user_id, created_at);
CREATE TABLE IF NOT EXISTS location_rating_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    location_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    stars INTEGER NOT NULL,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_location_rating_log_place ON location_rating_log(location_id, at);
"""


class RatingError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _parse(s) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace(" ", "T"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def bayesian(stars_sum: float, n: int) -> float:
    return (PRIOR_WEIGHT * PRIOR_MEAN + stars_sum) / (PRIOR_WEIGHT + n)


def _counting_rows(conn, location_id, now):
    """Ratings that count today: less than 12 months old and from a member who does not live there
    now, is not demo and is not removed."""
    import location_access_core as lac
    since = _iso(now - dt.timedelta(days=COUNTS_FOR_DAYS))
    rows = conn.execute(
        """SELECT r.stars, r.level, r.location_id, u.present_location_json
           FROM location_ratings r JOIN users u ON u.id = r.user_id
           WHERE r.location_id = ? AND r.updated_at >= ? AND u.is_demo = 0 AND u.is_removed = 0""",
        (location_id, since)).fetchall()
    return [r for r in rows
            if not lac.lives_in({"present_location_json": r["present_location_json"]},
                                {"id": r["location_id"], "level": r["level"]})]


def score_for(conn, location_id, now=None) -> dict:
    """{"score": 4.1 | None, "raters": public count, "bars": {5: %, ...} | None, "shown": bool}."""
    ensure_tables(conn)
    now = now or _now()
    rows = _counting_rows(conn, location_id, now)
    n = len(rows)
    if n < MIN_RATERS:
        return {"score": None, "raters": count_privacy.public_count(n) if n else 0, "bars": None, "shown": False,
                "min_raters": MIN_RATERS}
    total = sum(r["stars"] for r in rows)
    bars = {s: round(100 * sum(1 for r in rows if r["stars"] == s) / n) for s in (5, 4, 3, 2, 1)}
    return {"score": round(bayesian(total, n), 1), "raters": count_privacy.public_count(n), "bars": bars,
            "shown": True, "min_raters": MIN_RATERS}


def _account_age_ok(viewer, now) -> bool:
    created = _parse(viewer["created_at"] if "created_at" in viewer.keys() else None)
    return created is None or now - created >= dt.timedelta(days=MIN_ACCOUNT_DAYS)


def mine(conn, user_id, location_id):
    ensure_tables(conn)
    return conn.execute("SELECT * FROM location_ratings WHERE location_id = ? AND user_id = ?",
                        (location_id, user_id)).fetchone()


def rate_status(conn, viewer, place, access, now=None) -> dict:
    """What this viewer sees in the Rating box: {"can_rate", "reason", "my_stars", "next_change"}."""
    import minor_core
    ensure_tables(conn)
    now = now or _now()
    row = mine(conn, viewer["id"], place["id"])
    out = {"can_rate": False, "reason": None, "my_stars": row["stars"] if row else None, "next_change": None}
    if place["level"] not in RATEABLE_LEVELS:
        out["reason"] = "level"
    elif access["mode"] == "resident":
        out["reason"] = "resident"
    elif access["mode"] == "watch":
        # Owner, 29 Dec 2026: a paid watch is rated after it ends, not while it runs.
        out["reason"] = "watching"
    elif not (access["mode"] == "none" and access.get("ended")):
        out["reason"] = "no_access"
    elif viewer["is_demo"]:
        out["reason"] = "demo"
    elif minor_core.is_minor(viewer):
        out["reason"] = "minor"
    elif not _account_age_ok(viewer, now):
        out["reason"] = "new_account"
    else:
        out["can_rate"] = True
    if row:
        nxt = _parse(row["updated_at"]) + dt.timedelta(days=CHANGE_EVERY_DAYS)
        if nxt > now:
            out["next_change"] = _iso(nxt)
            if out["can_rate"]:
                out["can_rate"] = False
                out["reason"] = "wait"
    return out


REASON_TEXT = {
    "level": "Tehsils and villages are not rated.",
    "resident": "You live here, so you see the score but do not rate.",
    "no_access": "Subscribe to this place to rate it.",
    "watching": "You can rate this place when your subscription ends.",
    "demo": "Demo accounts do not rate.",
    "minor": "Rating opens at 18.",
    "new_account": "Rating opens 7 days after you join.",
    "wait": "You can change your rating once every 30 days.",
    "daily": "You have given 10 new ratings today. Try again tomorrow.",
}


def rate(conn, viewer, place, access, stars, now=None) -> dict:
    ensure_tables(conn)
    now = now or _now()
    try:
        stars = int(stars)
    except (TypeError, ValueError):
        raise RatingError("stars", "Choose 1 to 5 stars.")
    if not 1 <= stars <= 5:
        raise RatingError("stars", "Choose 1 to 5 stars.")
    st = rate_status(conn, viewer, place, access, now)
    if not st["can_rate"]:
        raise RatingError(st["reason"], REASON_TEXT.get(st["reason"], "You can't rate this place."))
    existing = mine(conn, viewer["id"], place["id"])
    if not existing:
        today = _iso(now - dt.timedelta(days=1))
        n_new = conn.execute("SELECT COUNT(*) FROM location_ratings WHERE user_id = ? AND created_at >= ?",
                             (viewer["id"], today)).fetchone()[0]
        if n_new >= NEW_PER_DAY:
            raise RatingError("daily", REASON_TEXT["daily"])
    at = _iso(now)
    conn.execute(
        """INSERT INTO location_ratings (location_id, level, user_id, stars, basis, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(location_id, user_id) DO UPDATE SET stars = excluded.stars, basis = excluded.basis,
               updated_at = excluded.updated_at""",
        (place["id"], place["level"], viewer["id"], stars, "watch" if access["mode"] == "none" else access["mode"], at, at))
    conn.execute("INSERT INTO location_rating_log (location_id, user_id, stars, at) VALUES (?, ?, ?, ?)",
                 (place["id"], viewer["id"], stars, at))
    conn.commit()
    return rate_status(conn, viewer, place, access, now)


def export_rows(conn, user_id) -> list:
    ensure_tables(conn)
    return [dict(r) for r in conn.execute(
        "SELECT location_id, level, stars, created_at, updated_at FROM location_ratings WHERE user_id = ? ORDER BY created_at",
        (user_id,))]


def erase_rows(conn, user_id) -> None:
    ensure_tables(conn)
    conn.execute("DELETE FROM location_ratings WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM location_rating_log WHERE user_id = ?", (user_id,))
