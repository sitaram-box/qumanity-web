"""Community Rating of a place by outsiders (owner, 28 Dec 2026; location_rating_core).
  location_ratings     -- one 1-5 star rating per member per place (Country, Zone, State, District).
  location_rating_log  -- every rating and change, for audit.
Additive only: two new tables; nothing existing changes.
"""
from __future__ import annotations

import location_rating_core


def run(conn) -> None:
    location_rating_core.ensure_tables(conn)
    print("    location_ratings and location_rating_log ready.")
