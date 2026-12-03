"""Back Office roles foundation (2026-12-03, plan step 4). See staff_core.py.
  staff_roles    -- Mentor/Manager roles granted by hand: location, granted by/at, revoked by/at.
                    Founders (QM_ADMIN_PRIVATE_IDS), councils and agents are NOT stored here.
  staff_actions  -- audit log of every staff approve, reject, assign, reply and role grant.
Additive only. staff_core.ensure_tables() creates the same tables on first use, so a database
that skipped this migration still works.
"""
from __future__ import annotations

import staff_core


def run(conn) -> None:
    staff_core.ensure_tables(conn)
    conn.commit()
    print("    staff_roles and staff_actions ready.")
