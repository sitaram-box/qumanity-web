"""Birth date and time changes (birth_change_core.py, 26 Dec 2026).
  birth_detail_log -- every self-service birth-time save and every approved birth date/time change;
  also counts the one free birth-time change.
Additive only; nothing existing changes. profile_change_requests gets no new column: a waiting
change is request_type 'birth_change'.
"""
from __future__ import annotations

import birth_change_core


def run(conn) -> None:
    birth_change_core.ensure_tables(conn)
    print("    birth_detail_log ready.")
