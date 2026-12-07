"""Localization plan Step 9 (2026-12-07): the language a support ticket is written in.

Adds admin_queries.language (en, hi, ...). New tickets fill it from the message's script (falling
back to the page language); the Admin Panel shows "written in Hindi" and the reply email to a
visitor is sent in that language. Existing tickets are left NULL (shown without a language, reply
email in English, as before). Adds one column; no existing row is changed. Safe to re-run.
"""
from __future__ import annotations


def run(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(admin_queries)")}
    if not cols:
        print("    admin_queries does not exist yet; admin_queries_core.ensure_tables() adds language when it creates it.")
        return
    if "language" not in cols:
        conn.execute("ALTER TABLE admin_queries ADD COLUMN language TEXT")
        conn.commit()
    print("    admin_queries.language ready (existing tickets left NULL).")
