"""Collective Board overhaul, Phase 1 (2026-12-01): adds board_posts.title (a dedicated headline
field, separate from the body for the first time) and board_posts.edited_at (set the first time a
Village-level author edits their post within the 24-hour window -- see board_core.edit_post()).
Both columns are nullable: every existing row has neither a title nor an edit, and the feed/modal
split (static/js/board.js) falls back to the post's own content when title is NULL so old posts
still render sensibly. See docs/collective_board_overhaul_plan_2026_12_01.md.
"""
from __future__ import annotations


def run(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(board_posts)")}
    if "title" not in cols:
        conn.execute("ALTER TABLE board_posts ADD COLUMN title TEXT")
    if "edited_at" not in cols:
        conn.execute("ALTER TABLE board_posts ADD COLUMN edited_at TEXT")
    conn.commit()
    print("    board_posts.title/edited_at ready.")
