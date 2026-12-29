"""The /explore/<Location ID> page (Search plan step 2, 2026-12-04).

Any signed-in member can open any place: its level chain and statistics. The Collective Board itself
is shown only to residents, heritage viewers, members watching the place and staff
(location_access_core, owner 28 Dec 2026; this replaced decision #9's "viewing open to all").
Posting and voting stay with residents, on their own dashboard.

Privacy for visitors (owner decisions #5 and #6):
  - a hide_identity author or commenter is shown as "Private member" with no name, Public ID,
    photo or gender, unless the viewer is their own Family (same rule as social_core);
  - person counts of 1-4 are shown as "<5"; 5 or more are rounded to the nearest 5.
A resident of the place sees what their own dashboard board already shows them.

The board itself comes from board_core.board_view(), given the place's chain from the search
index (search_core.chain_for), with every write flag forced off here. This page never writes:
no vote, post, comment or seed. The Back Office Location Explorer shows this same page embedded
(?embed=1), after logging the open (app.py's /api/office/explorer/open).
"""

import count_privacy
import board_core
import search_core
import social_core

PUBLIC_LEVELS = ("village", "tehsil", "district", "state", "zone")
GLOBAL_LEVELS = ("country", "continent", "earth")
PRIVATE_NAME = "Private member"


def place_for(conn, location_id):
    """{"id", "level", "name", "chain"} for a Location ID, or None when the index has no such
    place. `chain` is present_location-shaped ({continent: {id, name}, ...}), ending at the place."""
    found = search_core.chain_for(conn, location_id)
    if not found:
        return None
    level = found["level"]
    if level == "earth":
        return {"id": "EARTH", "level": "earth", "name": "Earth", "chain": {}}
    node = found["chain"][level]
    return {"id": node["id"], "level": level, "name": node["name"], "chain": found["chain"]}


def breadcrumb(place):
    """Earth first, then each level down to the place: [{level, label, id, name}]."""
    crumbs = [{"level": "earth", "label": "Earth", "id": "EARTH", "name": "Earth"}]
    for level in search_core.CHAIN_LEVELS:
        node = place["chain"].get(level)
        if node and node.get("id"):
            crumbs.append({"level": level, "label": board_core.LEVEL_LABEL[level], "id": node["id"], "name": node.get("name") or node["id"]})
    return crumbs


def tab_of(level):
    return "public" if level in PUBLIC_LEVELS else "global"


def is_resident(viewer_location, place):
    """Does the viewer live in this place? Everyone lives on Earth."""
    if place["level"] == "earth":
        return True
    node = (viewer_location or {}).get(place["level"]) or {}
    return node.get("id") == place["id"]


def _hidden_ids(conn, user_ids, viewer_id):
    """The subset of user_ids whose identity this viewer must not see."""
    ids = sorted({u for u in user_ids if u is not None})
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    hidden = {r[0] for r in conn.execute(f"SELECT id FROM users WHERE hide_identity = 1 AND id IN ({marks})", ids)}
    return {u for u in hidden if not social_core.is_family_member(conn, u, viewer_id)}


def _suppress(value):
    return count_privacy.public_count(value)  # 1-4 -> "<5", 5+ to the nearest 5 (owner, 2026-12-26)


def read_only_board(conn, viewer, place, resident):
    """The place's board, with every write flag off and, for a visitor, hidden members masked.
    None when board_core has no group for the place (should not happen for an indexed place)."""
    view = board_core.board_view(conn, viewer["id"], place["chain"], place["level"], readonly=not resident)
    if view is None:
        return None
    view["can_post"] = False
    view["can_pay_post"] = False
    view["readonly"] = True
    view["empty_prompt"] = None  # "Be the first to propose..." speaks to residents, not visitors
    view.pop("stars", None)      # not shown on any board since 2026-10-27; carries user ids
    for p in view["posts"]:
        p["can_vote"] = False
        p["can_edit"] = False
        p["can_delete"] = False
        p["can_comment"] = False
    if not resident:
        view["members"] = _suppress(view["members"])
        ids = [p["author_id"] for p in view["posts"]]
        ids += [c["user_id"] for p in view["posts"] for c in p["comments"]]
        hidden = _hidden_ids(conn, ids, viewer["id"])
        for p in view["posts"]:
            if p["author_id"] in hidden:
                p.update({"author": PRIVATE_NAME, "author_id": None, "author_gender": None,
                          "author_profile_picture_url": None, "author_public_id": None, "author_private": True})
            for c in p["comments"]:
                if c["user_id"] in hidden:
                    c.update({"who": PRIVATE_NAME, "user_id": None, "gender": None,
                              "profile_picture_url": None, "private": True})
    return view


def place_summary(conn, place, resident):
    """{"members", "qoins"} for the place header, also when the Board itself is locked. Members are
    counted like board_view() does (real members living there), rounded for a visitor."""
    import wallet_core
    if place["level"] == "earth":
        n = conn.execute("SELECT COUNT(*) FROM users WHERE is_demo = 0 AND is_removed = 0").fetchone()[0]
    else:
        n = conn.execute(
            f"SELECT COUNT(*) FROM users WHERE json_extract(present_location_json, '$.{place['level']}.id') = ? "
            "AND is_demo = 0 AND is_removed = 0", (place["id"],)).fetchone()[0]
    return {"members": n if resident else _suppress(n),
            "qoins": wallet_core.public_wallet_view(conn, place["level"], place["id"])["qoin_count"]}


def locked_teaser(conn, place):
    """What a visitor without access sees in place of the Board (owner, 28 Dec 2026): how many posts
    were made here in the last 7 days, rounded like every other count. No title, author or text."""
    import datetime as dt
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).isoformat()
    n = conn.execute(
        """SELECT COUNT(*) FROM board_posts WHERE group_id = ? AND level = ? AND created_at >= ?
             AND status != 'returned_to_author' AND is_test = 0""", (place["id"], place["level"], since)).fetchone()[0]
    return {"posts_week": _suppress(n)}


# ---- staff actions on a visited board (2026-12-04, Search plan step 5, owner decision #8) ----
# A Mentor anywhere, a Manager inside their area, and a council member inside their council's
# area may: return a post to its author, hide a comment, publish an official notice, and message
# the place's council. Never post or vote as a resident: those routes stay resident-only.
# Council members act only during their own birth sign's month (owner decision #9); viewing is
# open to everyone all year.

STAFF_ROLE_LABEL = {"mentor": "Mentor", "manager": "Manager", "council": "Council"}


def staff_scope(conn, user, place, today=None) -> dict:
    """{"can_act": bool, "role": "mentor" | "manager" | "council" | None, "reason": str | None,
    "opens": date-iso | None}. `reason` explains a refusal to someone who holds a staff role."""
    import datetime as dt
    import staff_core
    today = today or dt.date.today()
    roles = staff_core.roles_for(conn, user, today)
    if any(r["role"] == "mentor" for r in roles):
        return {"can_act": True, "role": "mentor", "reason": None, "opens": None}
    target = place["id"]
    if place["level"] != "earth":
        if any(r["role"] == "manager" and staff_core.location_covers(r["location_id"], target) for r in roles):
            return {"can_act": True, "role": "manager", "reason": None, "opens": None}
        councils = [r for r in roles if r["role"] == "council" and staff_core.location_covers(r["location_id"], target)]
        if councils:
            window = _sign_month(conn, user["id"], today)
            if window and window[0] <= today <= window[1]:
                return {"can_act": True, "role": "council", "reason": None, "opens": None}
            opens = window[0].isoformat() if window else None
            return {"can_act": False, "role": "council", "opens": opens,
                    "reason": "Council actions open during your own sign's month" + (f" (from {opens})." if opens else ".")}
    if roles:
        return {"can_act": False, "role": None, "opens": None, "reason": "This place is outside the area your role covers."}
    return {"can_act": False, "role": None, "opens": None, "reason": None}


def _sign_month(conn, user_id, today):
    import election_core
    row = conn.execute("SELECT sun_sign FROM user_zodiac WHERE user_id = ?", (user_id,)).fetchone()
    if not row or not row["sun_sign"]:
        return None
    try:
        start, end = election_core._sign_window(row["sun_sign"], today)
    except Exception:  # noqa: BLE001 -- unknown sign text
        return None
    if end < today:  # this year's month is over: the next one is a year on
        start, end = start.replace(year=start.year + 1), end.replace(year=end.year + 1)
    return start, end


def council_heads(conn, place, viewer_id=None) -> list:
    """Who a "Message Council" note reaches today: [{title, name}], Nayak/Nayika first. Empty when
    no council is serving (the message still waits in that place's council inbox)."""
    import datetime as dt
    today = dt.date.today().isoformat()
    heads = []
    try:
        if place["level"] == "village":
            r = conn.execute(
                """SELECT male_head_user_id, female_head_user_id FROM village_council
                   WHERE village_id = ? AND leadership_start <= ? AND leadership_end >= ? ORDER BY leadership_start DESC LIMIT 1""",
                (place["id"], today, today)).fetchone()
            if r:
                heads = [("Nayak", r["male_head_user_id"]), ("Nayika", r["female_head_user_id"])]
        else:
            r = conn.execute(
                """SELECT head_user_id FROM qpunch_councils WHERE location_id = ? AND term_start <= ? AND term_end >= ?
                   ORDER BY term_start DESC LIMIT 1""", (place["id"], today, today)).fetchone()
            if r and r["head_user_id"]:
                g = conn.execute("SELECT gender FROM users WHERE id = ?", (r["head_user_id"],)).fetchone()
                heads = [("Nayak" if g and g["gender"] == "male" else "Nayika", r["head_user_id"])]
    except Exception:  # noqa: BLE001 -- council tables missing on a fresh DB
        return []
    out = []
    for title, uid in heads:
        if not uid:
            continue
        u = conn.execute("SELECT name, hide_identity FROM users WHERE id = ?", (uid,)).fetchone()
        if u:
            hidden = u["hide_identity"] and not social_core.is_family_member(conn, uid, viewer_id)
            out.append({"title": title, "name": PRIVATE_NAME if hidden else u["name"]})
    return out


def message_council(conn, place, sender_id, subject, body):
    """Drops a staff note into the place's council inbox (qpunch_queue_messages, the same queue a
    Qmail to the council's address lands in, read in the Back Office's Council inbox)."""
    import datetime as dt
    subject = (subject or "").strip()[:150]
    body = (body or "").strip()
    if not 5 <= len(body) <= 4000:
        raise ValueError("Write a message of 5 to 4000 characters")
    cur = conn.execute(
        "INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'open', ?)",
        (place["level"], place["id"], sender_id, subject or "Message from staff", body,
         dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()
    return cur.lastrowid
