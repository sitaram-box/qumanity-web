"""Board translation plan, Step 2 (2026-12-06, owner decision B4): the language each board post is
written in.

Adds board_posts.lang_code (en, hi, kn ... ; NULL = unknown, e.g. a post of only numbers or links)
and board_posts.lang_source ('author' = the author chose it, 'detected' = read from the script when
the post was made or edited, 'backfill' = filled in here). Existing posts are filled by the same
rule new posts use (post_lang_core.detect: the script of the title and body, with the author's
mother tongue deciding between Hindi/Marathi and Bengali/Assamese).

This writes to existing rows, but only into the two new columns; no other column is read for
anything but detection, and nothing else is changed. Safe to re-run: only rows whose lang_source
is still NULL are filled.
"""
from __future__ import annotations

import post_lang_core
import i18n_core


def run(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(board_posts)")}
    if "lang_code" not in cols:
        conn.execute("ALTER TABLE board_posts ADD COLUMN lang_code TEXT")
    if "lang_source" not in cols:
        conn.execute("ALTER TABLE board_posts ADD COLUMN lang_source TEXT")
    mother = {r["id"]: i18n_core.mother_tongue_code(r) for r in conn.execute("SELECT id, language FROM users")}
    rows = conn.execute("SELECT id, author_id, title, content FROM board_posts WHERE lang_source IS NULL").fetchall()
    updates, counts = [], {}
    for r in rows:
        code = post_lang_core.detect(post_lang_core.post_text(r["title"], r["content"]), mother.get(r["author_id"]))
        updates.append((code, r["id"]))
        counts[code or "unknown"] = counts.get(code or "unknown", 0) + 1
    conn.executemany("UPDATE board_posts SET lang_code = ?, lang_source = 'backfill' WHERE id = ?", updates)
    conn.commit()
    summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])) or "none"
    print(f"    board_posts.lang_code/lang_source ready; {len(updates)} existing post(s) filled ({summary}).")
