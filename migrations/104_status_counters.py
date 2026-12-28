"""Status counters (owner rule 29 Dec 2026): status_counters keeps, for ever, how many statuses each
member and each place posted, reached, put in the Top-5, froze, removed and purged, per level and
per year. The one-year purge deletes statuses but never these numbers.
Additive only.
"""
from __future__ import annotations

import status_core


def run(conn) -> None:
    status_core.ensure_tables(conn)
    print("    status_counters ready.")
