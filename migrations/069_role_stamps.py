"""Council stamp system (2026-12-24): creates role_stamps and member_verifications.

role_stamps holds one row per physical authority stamp (QA-OR-0007, QM-OR-0003, QN-/QNK-, QMT-,
QF-0001): role, holder, the place it covers, term end for a council head, and its revocation.
member_verifications holds every approval (or refusal) of a member's Q-Card made with a stamp.
Schema owned by stamp_core.SCHEMA. Creates empty tables only; no existing row changes. Safe to
re-run.
"""
from __future__ import annotations

import stamp_core


def run(conn) -> None:
    conn.executescript(stamp_core.SCHEMA)
    conn.commit()
    stamps = conn.execute("SELECT COUNT(*) FROM role_stamps").fetchone()[0]
    approvals = conn.execute("SELECT COUNT(*) FROM member_verifications").fetchone()[0]
    print(f"    role_stamps ready ({stamps} rows), member_verifications ready ({approvals} rows).")
