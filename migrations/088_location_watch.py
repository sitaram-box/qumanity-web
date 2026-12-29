"""Watching another place for Qoins (owner, 28 Dec 2026; location_access_core).
  location_watch -- one row per purchase: member, place (Location ID, level, country), days (1/7/30),
  price group (home/abroad), Qoins paid, start and end. An extension is a new row starting at the
  previous end. idem_key makes a double tap pay once.
Additive only: a new table; nothing existing changes.
"""
from __future__ import annotations

import location_access_core


def run(conn) -> None:
    location_access_core.ensure_tables(conn)
    print("    location_watch ready.")
