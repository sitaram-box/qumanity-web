"""Safe retry for registration Create on a weak connection (registration_retry_core.py, 26 Dec 2026).
  registration_requests -- SHA-256 of the page's one-time key, the account it made and the helper.
Additive only; nothing existing changes.
"""
from __future__ import annotations

import registration_retry_core


def run(conn) -> None:
    registration_retry_core.ensure_table(conn)
    print("    registration_requests ready.")
