"""Report abusive content + Block a member (launch item P0-2, 2026-12-24). See safety_core.py.
  member_blocks   -- one row per (blocker, blocked). A block hides the blocked member's board posts,
                     comments and Q-Mail from the blocker; nothing is deleted.
  abuse_reports   -- reports for the Mentor queue, with a copy of the reported text and a due time
                     from the IT Rules 2021 (as amended from 20 Feb 2026).
Additive only. safety_core.ensure_tables() creates the same tables on first use.
"""
from __future__ import annotations

import safety_core


def run(conn) -> None:
    safety_core.ensure_tables(conn)
    conn.commit()
    print("    member_blocks and abuse_reports ready.")
