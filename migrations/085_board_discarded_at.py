"""Removed posts the author deleted (UI/UX Phase 2, owner 27 Dec 2026).
  board_posts.discarded_at -- when the author deleted a returned post from their Removed list. The row
  stays sealed for 180 days (IT Rules 2021 preservation), then board_core.purge_discarded() wipes it.
Additive only: one nullable column; nothing existing changes.
"""
from __future__ import annotations

import board_core


def run(conn) -> None:
    board_core.ensure_tables(conn)
    print("    board_posts.discarded_at ready.")
