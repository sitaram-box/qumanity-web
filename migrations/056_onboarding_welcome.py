"""First-day welcome (2026-12-02 registration redesign, commit 3): adds user_onboarding.welcome_status
and welcome_at. api_auth_register sets "pending" for every new member; the Dashboard then opens with
the welcome, the held 9-Qoin bonus and "Keep your key" (static/js/welcome.js) until the member types
the last 3 digits of their Private ID, which sets "done". Existing rows stay NULL, so members who
joined before this never see it. Creates user_onboarding first if review_core hasn't yet.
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
    if "welcome_status" not in cols:
        conn.execute("ALTER TABLE user_onboarding ADD COLUMN welcome_status TEXT")
    if "welcome_at" not in cols:
        conn.execute("ALTER TABLE user_onboarding ADD COLUMN welcome_at TEXT")
    conn.commit()
    print("    user_onboarding.welcome_status/welcome_at ready.")
