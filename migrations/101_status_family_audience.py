"""Status family audience (owner decision 3, 29 Dec 2026): status_family_audience lists, per status,
the linked members the author's Family Tree kinship walk reached when it was posted. Feeds the
Family Status row; each family vote is checked again at vote time (status_core.is_family_voter).
Additive only. Created by status_core.ensure_tables() together with the other Status tables.
"""
from __future__ import annotations

import status_core


def run(conn) -> None:
    status_core.ensure_tables(conn)
    print("    status_family_audience ready.")
