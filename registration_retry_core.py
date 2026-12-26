"""Safe retry for "Create" on a weak connection (owner-approved shared-tablet rule, 26 Dec 2026).

The registration page sends a random one-time key with Create. If the signal drops after the
account is made but before the answer arrives, the page shows "Try again"; the repeat carries the
same key and gets the SAME account back (with its Private ID) instead of a duplicate error, so the
new member's Private ID is never lost.

Rules:
- A key belongs to the session that made the account: the helper for an assisted sign-up, or no
  one (signed-out) for "my own account". Another session can't redeem it.
- Keys work for 30 minutes, then they are ignored (the row stays as history).
- The key is random (crypto.randomUUID in the page); only its SHA-256 is stored.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re

REPLAY_MINUTES = 30
_KEY_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")


def ensure_table(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS registration_requests (
               key_hash TEXT PRIMARY KEY,
               user_id INTEGER NOT NULL,
               helper_user_id INTEGER,
               created_at TEXT NOT NULL
           )"""
    )


def clean_key(raw):
    """The key if it looks like one the page makes, else None (then no retry protection)."""
    key = str(raw or "").strip()
    return key if _KEY_RE.match(key) else None


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _now():
    return dt.datetime.now(dt.timezone.utc)


def find(conn, key, helper_user_id):
    """The user_id made earlier with this key by the same helper (or by no helper), within 30 minutes."""
    if not key:
        return None
    ensure_table(conn)
    row = conn.execute(
        "SELECT user_id, helper_user_id, created_at FROM registration_requests WHERE key_hash = ?",
        (_hash(key),),
    ).fetchone()
    if not row:
        return None
    if (row["helper_user_id"] or None) != (helper_user_id or None):
        return None
    try:
        made = dt.datetime.fromisoformat(row["created_at"])
    except (TypeError, ValueError):
        return None
    if made.tzinfo is None:  # SQLite datetime() text has no zone; it is UTC
        made = made.replace(tzinfo=dt.timezone.utc)
    if _now() - made > dt.timedelta(minutes=REPLAY_MINUTES):
        return None
    return row["user_id"]


def record(conn, key, user_id, helper_user_id) -> None:
    """Remember the key with the new account, inside the caller's transaction."""
    if not key:
        return
    ensure_table(conn)
    conn.execute(
        "INSERT OR IGNORE INTO registration_requests (key_hash, user_id, helper_user_id, created_at) VALUES (?, ?, ?, ?)",
        (_hash(key), user_id, helper_user_id, _now().isoformat()),
    )
