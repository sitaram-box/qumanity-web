"""The /explore/<Location ID> page (Search plan step 2, 2026-12-04).

Any signed-in member can open any place's Collective Board read-only: posts, the level chain,
and the place's statistics. Posting and voting stay with residents, on their own dashboard
(owner decision #9: viewing is open to all; council actions keep the sign-month rule).

Privacy for visitors (owner decisions #5 and #6):
  - a hide_identity author or commenter is shown as "Private member" with no name, Public ID,
    photo or gender, unless the viewer is their own Family (same rule as social_core);
  - person counts of 1-4 are shown as "<5".
A resident of the place sees what their own dashboard board already shows them.

The board itself comes from board_core.board_view(), given the place's chain from the search
index (search_core.chain_for), with every write flag forced off here. This page never writes:
no vote, post, comment or seed. The Back Office Location Explorer shows this same page embedded
(?embed=1), after logging the open (app.py's /api/office/explorer/open).
"""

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
    return "<5" if isinstance(value, int) and 0 < value < 5 else value


def read_only_board(conn, viewer, place, resident):
    """The place's board, with every write flag off and, for a visitor, hidden members masked.
    None when board_core has no group for the place (should not happen for an indexed place)."""
    view = board_core.board_view(conn, viewer["id"], place["chain"], place["level"])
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
