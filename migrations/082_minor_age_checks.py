"""Second staff approval of date-of-birth changes across age 18 or 25 (owner's age ladder,
24 Dec 2026; minor_core.py).
  minor_age_checks -- the first staff approval of a profile change that moves a member across age
                      18 or 25, and the second approval by a DIFFERENT staff member. The change is
                      applied only once both are recorded.
Additive only; nothing existing changes.
"""
from __future__ import annotations

import minor_core


def run(conn) -> None:
    minor_core.ensure_age_check_tables(conn)
    print("    minor_age_checks ready.")
