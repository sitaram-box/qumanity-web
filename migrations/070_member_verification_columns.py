"""Council stamp system (2026-12-24): the member's current approval, cached on users.

Adds users.verification_status (NULL = card never stamped | verified | rejected | reverify),
verified_at, verified_by_stamp_code, verified_by_role and verified_by_user_id. The history in
member_verifications decides; these columns only make screens fast. Every existing member starts
NULL (not yet stamped). Adds columns only, changes no value. Safe to re-run.
"""
from __future__ import annotations

import stamp_core


def run(conn) -> None:
    stamp_core.ensure_user_columns(conn)
    have = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    added = [name for name, _ in stamp_core.USER_COLUMNS if name in have]
    print(f"    users verification columns ready: {', '.join(added)}.")
