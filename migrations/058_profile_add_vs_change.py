"""Edit Profile: add now, change with approval (2026-12-03, owner decisions 1-4). See
profile_edit_core.py.
  users.email_verified_at / phone_verified_at  -- NULL = unverified. Every existing value starts
                                                  unverified; nothing confirms one yet.
  profile_change_requests.old_values_json      -- the saved values when the change was asked for,
                                                  so a Mentor sees old vs new and a stale ticket
                                                  can be caught at approval.
  profile_change_requests.ref                  -- "PC-000123", backfilled for existing 'edit'
                                                  tickets.
  profile_change_requests.decision_note        -- the Mentor's note on approve/reject.
Additive only. Also listed in app.py's _ensure_user_columns()/_ensure_profile_change_table() so a
database that skipped this migration still boots with the columns.
"""
from __future__ import annotations


def run(conn) -> None:
    user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    for col in ("email_verified_at", "phone_verified_at"):
        if col not in user_cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS profile_change_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, fields_json TEXT NOT NULL,
        reason TEXT, status TEXT NOT NULL DEFAULT 'pending', decided_by INTEGER, decided_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(profile_change_requests)")}
    for col in ("old_values_json", "ref", "decision_note"):
        if col not in cols:
            conn.execute(f"ALTER TABLE profile_change_requests ADD COLUMN {col} TEXT")
    if "request_type" in cols:
        conn.execute(
            "UPDATE profile_change_requests SET ref = 'PC-' || printf('%06d', id) "
            "WHERE ref IS NULL AND request_type = 'edit'"
        )
    conn.commit()
    print("    users.email/phone_verified_at and profile_change_requests.old_values_json/ref/decision_note ready.")
