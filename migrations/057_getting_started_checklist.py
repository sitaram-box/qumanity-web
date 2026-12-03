"""Getting started checklist (2026-12-02 registration redesign, commit 5): adds to user_onboarding
  checklist_json     -- tasks the member finished through a Dashboard guide ({"public": ts, ...})
  checklist_done_at  -- when every task was first done
  bonus_credited_at  -- when the held 9-Qoin welcome bonus was credited (once, ever)
See getting_started_core.py. Existing rows stay NULL. Creates user_onboarding first if needed.
"""
from __future__ import annotations


def run(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS user_onboarding (
               user_id INTEGER PRIMARY KEY,
               tour_status TEXT,
               tour_at TEXT,
               review_prompt_done INTEGER NOT NULL DEFAULT 0
           )"""
    )
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_onboarding)")}
    for col in ("welcome_status", "welcome_at", "checklist_json", "checklist_done_at", "bonus_credited_at"):
        if col not in cols:
            conn.execute(f"ALTER TABLE user_onboarding ADD COLUMN {col} TEXT")
    conn.commit()
    print("    user_onboarding checklist columns ready.")
