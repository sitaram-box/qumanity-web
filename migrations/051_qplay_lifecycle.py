"""Q-Play Phase 1 (2026-11-30): retires board_posts.status values 'removed' and 'frozen'/
'elevated' in favor of 'returned_to_author' and 'freeze' -- see board_core.py's settle()/
returned_posts() and docs/dynamic_marquee_plan_2026_11_29.md. Pure data migration, no new
columns: elevated_to/origin_post_id already carry the provenance link a winning post needs, and
'elevated' as a stored status is retired entirely -- a winning post's own row becomes 'freeze'
just like a non-winning positive post; elevated_to (set either way settle() already set it) is
now the only signal that a post won. Idempotent: re-running finds nothing left in the old states.
"""
from __future__ import annotations


def run(conn) -> None:
    conn.execute("UPDATE board_posts SET status = 'returned_to_author' WHERE status = 'removed'")
    conn.execute("UPDATE board_posts SET status = 'freeze' WHERE status IN ('frozen', 'elevated')")
    conn.commit()
    print("    board_posts status values migrated: removed->returned_to_author, frozen/elevated->freeze.")
