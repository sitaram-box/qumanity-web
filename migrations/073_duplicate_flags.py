"""Possible duplicate accounts (2026-12-24, owner rule "one person = one account"). See
duplicate_core.py.
  duplicate_flags   -- a pair of accounts that may be one person, for council/Mentor review.
  idx_users_dob     -- the scan looks candidates up by date of birth.
Additive only; nothing is flagged by this migration (scripts/duplicate_scan.py does the first pass).
"""
from __future__ import annotations

import duplicate_core


def run(conn) -> None:
    duplicate_core.ensure_tables(conn)
    print("    duplicate_flags ready.")
