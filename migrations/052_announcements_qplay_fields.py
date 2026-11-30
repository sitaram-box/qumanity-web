"""Q-Play Phase 2 (2026-11-30): adds kind/zodiac_sign/gender_target/expires_at to announcements,
so the Q-Play ticker can carry a per-sign election notice (election_core._ensure_election_
announcement()) and filter it per-viewer without a cron job -- announcements_core.list_for_qplay()
reads these columns, filtering on zodiac_sign and dropping anything past expires_at itself; a
manual (Admin/council) announcement just keeps kind='manual' and leaves the other three NULL.
See docs/dynamic_marquee_plan_2026_11_29.md Section 2.1.
"""
from __future__ import annotations


def run(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(announcements)")}
    if "kind" not in cols:
        conn.execute("ALTER TABLE announcements ADD COLUMN kind TEXT NOT NULL DEFAULT 'manual'")
    if "zodiac_sign" not in cols:
        conn.execute("ALTER TABLE announcements ADD COLUMN zodiac_sign TEXT")
    if "gender_target" not in cols:
        conn.execute("ALTER TABLE announcements ADD COLUMN gender_target TEXT")
    if "expires_at" not in cols:
        conn.execute("ALTER TABLE announcements ADD COLUMN expires_at TEXT")
    conn.commit()
    print("    announcements.kind/zodiac_sign/gender_target/expires_at ready.")
