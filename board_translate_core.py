"""Collective Board posts in the reader's mother tongue (board translation plan, Step 4;
owner decisions B3, B5, B12).

Two stages, both through ugc_translate_core (cache, spending guard, hourly limit):

  head  the heading line of a post card: the title (or the first 90 characters of an untitled
        post), translated; the author's name re-spelled in the reader's script offline (never
        sent to the provider). Date, "days left" and "Score" are interface text the page already
        has in the reader's language.
  body  the full post. For a post the reader still has to vote on, only after it was opened
        (board_lock_core.open_post() wrote the lock row), so a translation never shows a body
        the list withheld (B8).

Target is the reader's mother tongue only, when it is one of the 12 languages (B3): members whose
mother tongue is English, or not one of the 12, get no link. The page remembers "show translated"
per post in the browser (B5); nothing is stored per member here.
"""
from __future__ import annotations

import i18n_core
import ugc_translate_core
import board_lock_core

HEAD_CHARS = board_lock_core.TEASER_CHARS


class OpenFirst(PermissionError):
    error_code = "board.open_first"

    def __init__(self):
        super().__init__("Open this post before translating it")


def _info(code):
    info = i18n_core.language_info(code) if code else None
    return {"code": info["code"], "name": info["name"], "native": info.get("native") or info["name"]} if info else None


def reader_target(user) -> str | None:
    """The language posts are translated into for this member, or None (no link)."""
    code = i18n_core.mother_tongue_code(user)
    return code if code in ugc_translate_core.supported_languages() and code != "en" else None


def decorate(posts: list[dict], user) -> list[dict]:
    """Adds to each post in a board view: lang_name ({code, name, native} of the post's language
    or null) and translate_to ({code, name, native} or null -- the link shows only when set)."""
    target = reader_target(user)
    target_info = _info(target)
    for p in posts:
        src = p.get("lang_code")
        p["lang_name"] = _info(src)
        p["translate_to"] = target_info if (target and src and src != target and p.get("post_kind") != "council_update") else None
    return posts


def _head_text(post) -> tuple[str, bool]:
    if post["title"]:
        return post["title"], False
    content = post["content"] or ""
    return (content if len(content) <= HEAD_CHARS else content[:HEAD_CHARS].rstrip()), len(content) > HEAD_CHARS


def author_in_script(name: str, target: str) -> str:
    """The author's name in the reader's script, offline (the transliteration used for place
    names). Names already in a non-Latin script, and Urdu (no scheme here), stay as written."""
    if not name or not name.isascii():
        return name
    import location_i18n_core
    return location_i18n_core._transliterate_fallback(name, target) or name


def translate_post(conn, user, present_location, post_id, part, is_admin=False) -> dict:
    """POST /api/board/<id>/translate. Raises LookupError (not visible), OpenFirst (body of a post
    still to vote on, not opened), ValueError (bad part / no target), or
    ugc_translate_core.TranslateError (translate.limit / paused / failed / unavailable / too_long)."""
    import board_core
    if part not in ("head", "body"):
        raise ValueError("part must be head or body")
    target = reader_target(user)
    if not target:
        raise ugc_translate_core.TranslateError("translate.bad_language", "There is no language to translate into.")
    chain = board_core.chain_of(present_location)
    post = board_lock_core.visible_post(conn, user["id"], chain, post_id, is_admin)
    source = post["lang_code"] or "auto"
    out = {"post_id": post_id, "part": part, "target": _info(target), "source": _info(post["lang_code"])}
    if part == "head":
        text, cut = _head_text(post)
        res = ugc_translate_core.translate(conn, text, source, target, kind="head", user_id=user["id"])
        out.update({"title": res["text"] + ("…" if cut else ""), "untitled": not post["title"],
                    "author": author_in_script(_author_name(conn, post), target), "cached": res["cached"]})
        return out
    if board_lock_core.lock_applies(conn, user["id"], chain, post):
        voted = conn.execute("SELECT 1 FROM board_votes WHERE post_id = ? AND user_id = ?", (post_id, user["id"])).fetchone()
        opened = conn.execute("SELECT 1 FROM board_open_posts WHERE user_id = ? AND post_id = ?", (user["id"], post_id)).fetchone()
        if not voted and not opened:
            raise OpenFirst()
    res = ugc_translate_core.translate(conn, post["content"] or "", source, target, kind="body", user_id=user["id"])
    out.update({"content": res["text"], "cached": res["cached"]})
    return out


def _author_name(conn, post) -> str:
    row = conn.execute("SELECT name FROM users WHERE id = ?", (post["author_id"],)).fetchone()
    return row["name"] if row and row["name"] else ""
