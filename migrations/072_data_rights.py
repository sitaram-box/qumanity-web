"""Your data: download, Q-Mail delete with 90-day purge, account erasure (launch item P0-3,
2026-12-24). See data_rights_core.py.
  account_deletion_requests          -- a member's erasure request for the Mentor queue.
  qmail_messages.deleted_by_sender_at / deleted_by_recipient_at / purge_after
                                     -- each side's own delete, and when the row is purged.
  users.erased_at                    -- when the account was anonymised ("Former member").
Additive only; nothing is erased by this migration.
"""
from __future__ import annotations

import data_rights_core


def run(conn) -> None:
    data_rights_core.ensure_tables(conn)
    print("    account_deletion_requests, qmail_messages delete/purge columns and users.erased_at ready.")
