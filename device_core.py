"""Random device number for the duplicate-account check (2026-12-24, OPTIONAL: needs the owner's
clear yes; detection in duplicate_core.py works without this module).

What is collected, and nothing more:
  - The website sets one first-party cookie, qm_device, holding a random number (secrets.token_urlsafe).
    The phone app may send its own random install ID in the X-QM-Device header. Neither is built
    from the phone's hardware: no IMEI, serial, advertising ID, contacts, location or browser
    fingerprinting, and the IP address is not stored for this.
  - The server keeps only a keyed hash (HMAC-SHA256 with the app's secret) of that number, against
    each account that registered or signed in with it, with first and last seen dates.
  - It is used for one thing: "same device" is one of the extra signals in duplicate_core. A shared
    family phone never raises a flag on its own (name AND date of birth must match too), and an
    assisted sign-up (a helper registering someone on their own phone) is not recorded.
  - Rows are deleted when the account is erased, and listed in the member's data download.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets

import duplicate_core

COOKIE = "qm_device"
HEADER = "X-QM-Device"
MAX_AGE = 2 * 365 * 24 * 3600
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{16,64}$")


def ensure_tables(conn) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS device_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_hash TEXT NOT NULL,      -- HMAC of the random device number, never the number itself
            user_id INTEGER NOT NULL,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            UNIQUE (device_hash, user_id)
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_device_links_user ON device_links (user_id)")


def new_token() -> str:
    return secrets.token_urlsafe(18)


def valid(token) -> bool:
    return bool(token) and bool(_TOKEN_RE.fullmatch(str(token)))


def _hash(secret, token) -> str:
    key = secret.encode() if isinstance(secret, str) else secret
    return hmac.new(key, f"qm-device:{token}".encode(), hashlib.sha256).hexdigest()


def record(conn, user_id, token, secret) -> bool:
    if not valid(token):
        return False
    ensure_tables(conn)
    now = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    conn.execute(
        """INSERT INTO device_links (device_hash, user_id, first_seen, last_seen) VALUES (?, ?, ?, ?)
           ON CONFLICT (device_hash, user_id) DO UPDATE SET last_seen = excluded.last_seen""",
        (_hash(secret, token), user_id, now, now))
    conn.commit()
    return True


def _same_device(conn, u, o) -> list:
    try:
        row = conn.execute(
            """SELECT 1 FROM device_links a JOIN device_links b ON a.device_hash = b.device_hash
               WHERE a.user_id = ? AND b.user_id = ? LIMIT 1""", (u["id"], o["id"])).fetchone()
    except Exception:  # table not there yet
        return []
    return ["device"] if row else []


if _same_device not in duplicate_core.SIGNAL_PROVIDERS:
    duplicate_core.SIGNAL_PROVIDERS.append(_same_device)
