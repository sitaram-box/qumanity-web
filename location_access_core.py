"""Who may read another place's Collective Board, and watching a place for Qoins (owner, 28 Dec 2026).

Owner decisions (plan "Watching other places, heritage access and Community Rating", D1-D18, all
approved 28 Dec 2026):

  D1  Reading another place's Board is no longer free. A member reads a Board when they live there,
      when it is a heritage place of theirs, when they are watching it, or as staff. Statistics stay
      free and public (they already are, signed out, on the homepage).
  D2  Viewing levels:
        - in the viewer's own present country: Country, Zone, State, District;
        - in any other country: Country, Zone, State;
        - Tehsil and Village: never, for any outsider, any account type.
      Members keep their own Village and Tehsil boards (they live there).
  D3  Heritage = the Country, Zone and State of the member's own birth place and of each registered
      parent whose link is confirmed (minor_core.is_consensual_link, or the parent made the link).
      Empty parent nodes carry no birth place (D17 of 22 Dec) and never count; nor do grandparents.
  D4  Heritage applies to every member, in India and abroad alike.
  D5  Read only: no vote, post, comment, Q-Punch or join request. Those routes keep checking the
      member's own present chain, which this module never changes.
  D6/D8 Prices: own country 1 / 3 / 9 Qoins for 1 / 7 / 30 days; another country 2 / 6 / 18.
  D7  Every Qoin goes to the watched place's collective wallet: debit the member, credit the place,
      in one transaction. Nothing is minted.
  D9  Up to 3 places at once; buying again adds days from the current end, at most 90 days ahead.
  D10 Never renews by itself; no refunds.
  D11 Under 18: the spend gate in wallet_core.debit_qoins() asks for a guardian's or the council's
      approval with the purpose "watch:<Location ID>:<days>".
  D16 A watch already paid for runs to its end, even if the member moves somewhere the new rules
      would not allow it; new purchases follow the new home.

Access is decided by the place's LEVEL and whether it is in the viewer's present country, never by
a list of countries, so states added later for other countries open by themselves.
"""
from __future__ import annotations

import datetime as dt
import json

OUTSIDER_LEVELS = ("country", "zone", "state", "district")
HOME_ONLY_LEVELS = ("district",)
HERITAGE_LEVELS = ("country", "zone", "state")
CLOSED_LEVELS = ("tehsil", "village")
PLAN_DAYS = (1, 7, 30)
# Owner, 29 Dec 2026: in the member's own country 10 / 20 / 50 Qoins for 1 / 7 / 30 days, in
# another country 20 / 50 / 100; ONE paid place at a time (a new watch, of any place, only once the
# current one has ended); and after a paid watch ends, its rating (and Perception, where the place
# has it and the member may vote) is required before the next watch.
# Owner, 29 Dec 2026 (later the same night): a subscription opens exactly the one place bought,
# nothing above or below it. Birthplaces are NOT free any more: another country can be subscribed
# to only when the member or a confirmed registered parent was born in that country (any one
# Country, Zone or State page there, at the other-country prices); with no birth link there is no
# plan and the server refuses. Members still see every level of their own present place.
PRICES = {"home": {1: 10, 7: 20, 30: 50}, "abroad": {1: 20, 7: 50, 30: 100}}
MAX_ACTIVE = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS location_watch (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    location_id TEXT NOT NULL,
    level TEXT NOT NULL,                 -- country | zone | state | district
    country_id TEXT,                     -- the watched place's country, for the own-country check
    days INTEGER NOT NULL,               -- 1 | 7 | 30
    price_group TEXT NOT NULL,           -- home | abroad
    qoins INTEGER NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    idem_key TEXT,
    reminded_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_location_watch_user ON location_watch(user_id, ends_at);
CREATE INDEX IF NOT EXISTS idx_location_watch_place ON location_watch(location_id, ends_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_location_watch_idem ON location_watch(user_id, idem_key) WHERE idem_key IS NOT NULL;
"""


class WatchError(ValueError):
    """A refused purchase. `code` is a stable key the page translates (watch.err.<code>)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _parse(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _loc(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}") or {}
    except (TypeError, ValueError):
        return {}


def _get(row, key):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def _country_of_place(place) -> str | None:
    if place["level"] == "country":
        return place["id"]
    return ((place.get("chain") or {}).get("country") or {}).get("id")


def _present_country(viewer) -> str | None:
    return (_loc(_get(viewer, "present_location_json")).get("country") or {}).get("id")


def lives_in(viewer, place) -> bool:
    """Does the viewer's present location include this place? Everyone lives on Earth."""
    if place["level"] == "earth":
        return True
    node = _loc(_get(viewer, "present_location_json")).get(place["level"]) or {}
    return node.get("id") == place["id"]


def _is_home(viewer, place) -> bool:
    c = _country_of_place(place)
    return c is not None and c == _present_country(viewer)


def watch_scope(viewer, place, birth=None) -> str | None:
    """"home" or "abroad" when this viewer may subscribe to this place, else None. `birth` is the
    set of countries the viewer or a confirmed parent was born in (birth_countries); another
    country needs one of them."""
    if place["level"] not in OUTSIDER_LEVELS:
        return None
    if _is_home(viewer, place):
        return "home"
    if place["level"] in HOME_ONLY_LEVELS:
        return None
    if _country_of_place(place) not in (birth or {}):
        return None
    return "abroad"


def closed_reason(viewer, place, birth=None) -> str | None:
    """Why this place can never be read by this outsider (a stable code), or None."""
    if place["level"] in CLOSED_LEVELS:
        return "closed_level"
    if place["level"] in HOME_ONLY_LEVELS and not _is_home(viewer, place):
        return "abroad_district"
    if place["level"] == "continent":
        return "continent"
    if place["level"] in OUTSIDER_LEVELS and not _is_home(viewer, place) \
            and _country_of_place(place) not in (birth or {}):
        return "no_birth_link"
    return None


# ---- heritage (D3, D4) ----

def _self_node_id(conn, user_id):
    row = conn.execute("SELECT id FROM family_nodes WHERE claimed_user_id = ?", (user_id,)).fetchone() \
        if _table_exists(conn, "family_nodes") else None
    return row["id"] if row else None


def _table_exists(conn, name) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone())


def _parent_links(conn, child_node_id):
    """[(parent_node_id, placed_by_user_id)] for this child node, from both places the tree keeps
    parents: family_parent_links, and the founders of the unit the child belongs to."""
    out = {}
    if _table_exists(conn, "family_parent_links"):
        for r in conn.execute("SELECT parent_node_id, created_by_user_id FROM family_parent_links WHERE child_node_id = ?",
                              (child_node_id,)):
            out.setdefault(r["parent_node_id"], set()).add(r["created_by_user_id"])
    if _table_exists(conn, "family_group_nodes"):
        for r in conn.execute(
                """SELECT fg.husband_node_id, fg.wife_node_id, fgn.added_by_user_id
                   FROM family_group_nodes fgn JOIN family_groups fg ON fg.id = fgn.group_id
                   WHERE fgn.node_id = ?
                     AND (fg.husband_node_id IS NULL OR fg.husband_node_id != ?)
                     AND (fg.wife_node_id IS NULL OR fg.wife_node_id != ?)""",
                (child_node_id, child_node_id, child_node_id)):
            for pn in (r["husband_node_id"], r["wife_node_id"]):
                if pn:
                    out.setdefault(pn, set()).add(r["added_by_user_id"])
    return out


def confirmed_parents(conn, user_id) -> list:
    """Registered parents whose link to this member is confirmed: [{"user_id", "gender"}]."""
    import minor_core
    node = _self_node_id(conn, user_id)
    if not node:
        return []
    parents = []
    for parent_node, placed_by in _parent_links(conn, node).items():
        pr = conn.execute("SELECT claimed_user_id FROM family_nodes WHERE id = ?", (parent_node,)).fetchone()
        pid = pr["claimed_user_id"] if pr else None
        if not pid or pid == user_id:
            continue  # an empty (placeholder) parent: no birth place, never counts
        u = conn.execute("SELECT id, gender, is_demo, is_removed FROM users WHERE id = ?", (pid,)).fetchone()
        if not u or u["is_demo"] or u["is_removed"]:
            continue
        if pid in placed_by or minor_core.is_consensual_link(conn, user_id, pid):
            parents.append({"user_id": pid, "gender": u["gender"]})
    return parents


def _birth_chain(conn, user_id) -> dict:
    row = conn.execute("SELECT birth_location_json FROM users WHERE id = ?", (user_id,)).fetchone()
    return _loc(row["birth_location_json"]) if row else {}


def heritage_places(conn, viewer) -> list:
    """[{"id", "level", "name", "via"}] -- via is "self", "father", "mother" or "parent". Only places
    the viewer does not live in; each place once, the viewer's own birth first."""
    sources = [("self", _birth_chain(conn, viewer["id"]))]
    for p in confirmed_parents(conn, viewer["id"]):
        via = {"male": "father", "female": "mother"}.get(p["gender"], "parent")
        sources.append((via, _birth_chain(conn, p["user_id"])))
    out, seen = [], set()
    for via, chain in sources:
        for level in HERITAGE_LEVELS:
            node = chain.get(level) or {}
            pid = node.get("id")
            if not pid or pid in seen:
                continue
            place = {"id": pid, "level": level, "name": node.get("name") or pid}
            if lives_in(viewer, place):
                continue
            seen.add(pid)
            out.append(dict(place, via=via))
    return out


def birth_countries(conn, viewer) -> dict:
    """{country_id: via} -- the countries the viewer ("self") or a confirmed registered parent
    ("father", "mother", "parent") was born in. Another country can be subscribed to only here."""
    sources = [("self", _birth_chain(conn, viewer["id"]))]
    for p in confirmed_parents(conn, viewer["id"]):
        sources.append(({"male": "father", "female": "mother"}.get(p["gender"], "parent"), _birth_chain(conn, p["user_id"])))
    out = {}
    for via, chain in sources:
        cid = (chain.get("country") or {}).get("id")
        if cid and cid not in out:
            out[cid] = via
    return out


# ---- watching (D6-D11, D16) ----

def active_watch(conn, user_id, location_id, now=None):
    """The latest-ending watch row covering now, or None."""
    ensure_tables(conn)
    now = _iso(now or _now())
    return conn.execute(
        """SELECT * FROM location_watch WHERE user_id = ? AND location_id = ? AND starts_at <= ? AND ends_at > ?
           ORDER BY ends_at DESC LIMIT 1""", (user_id, location_id, now, now)).fetchone()


def watch_end(conn, user_id, location_id, now=None):
    """When this member's watching of this place ends (counting days already bought ahead), or None."""
    ensure_tables(conn)
    now = _iso(now or _now())
    row = conn.execute("SELECT MAX(ends_at) AS e FROM location_watch WHERE user_id = ? AND location_id = ? AND ends_at > ?",
                       (user_id, location_id, now)).fetchone()
    return row["e"] if row and row["e"] else None


def my_watches(conn, user_id, now=None) -> list:
    """[{"id", "level", "starts_at", "ends_at", "days", "qoins", "days_left"}] -- the place being
    watched now (one at a time, so at most one entry), with its plan and start and end."""
    ensure_tables(conn)
    now_t = now or _now()
    rows = conn.execute(
        """SELECT location_id, level, MIN(starts_at) AS starts_at, MAX(ends_at) AS ends_at,
                  SUM(days) AS days, SUM(qoins) AS qoins FROM location_watch
           WHERE user_id = ? AND ends_at > ? GROUP BY location_id, level ORDER BY ends_at""",
        (user_id, _iso(now_t))).fetchall()
    out = []
    for r in rows:
        left = _parse(r["ends_at"]) - now_t
        out.append({"id": r["location_id"], "level": r["level"], "starts_at": r["starts_at"],
                    "ends_at": r["ends_at"], "days": r["days"], "qoins": r["qoins"],
                    "days_left": max(1, -(-int(left.total_seconds()) // 86400))})
    return out


def plans_for(viewer, place, birth=None) -> dict | None:
    scope = watch_scope(viewer, place, birth)
    if not scope:
        return None
    return {"group": scope, "plans": [{"days": d, "qoins": PRICES[scope][d]} for d in PLAN_DAYS]}


def watch(conn, viewer, place, days, idem_key=None, now=None) -> dict:
    """Pays for watching `place` for `days` (1, 7 or 30) and returns the new row as a dict.
    The member's debit, the place wallet's credit and the row are one transaction."""
    import wallet_core
    ensure_tables(conn)
    now = now or _now()
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise WatchError("plan", "Choose 1, 7 or 30 days.")
    if days not in PLAN_DAYS:
        raise WatchError("plan", "Choose 1, 7 or 30 days.")
    if _get(viewer, "is_demo"):
        raise WatchError("demo", "Demo accounts cannot subscribe to places.")
    if lives_in(viewer, place):
        raise WatchError("resident", "You live here, so this Board is already yours.")
    birth = birth_countries(conn, viewer)
    reason = closed_reason(viewer, place, birth)
    if reason == "closed_level":
        raise WatchError("closed_level", "Tehsil and village boards are open only to the people who live there.")
    if reason == "abroad_district":
        raise WatchError("abroad_district", "In another country you can subscribe to places down to State, not District.")
    if reason == "no_birth_link":
        raise WatchError("no_birth_link", "You can subscribe to places in another country only if you or a parent "
                                          "were born in that country.")
    scope = watch_scope(viewer, place, birth)
    if not scope:
        raise WatchError("level", "This place can't be subscribed to.")
    idem_key = (str(idem_key).strip()[:80] or None) if idem_key else None
    if idem_key:
        old = conn.execute("SELECT * FROM location_watch WHERE user_id = ? AND idem_key = ?", (viewer["id"], idem_key)).fetchone()
        if old:
            return dict(old)
    due = feedback_due(conn, viewer, now)
    if due:
        raise WatchError("feedback_needed", "Your subscription to " + (due.get("name") or due["id"]) + " has ended. Rate it"
                         + (" and give your Perception" if due["needs_perception"] else "") + " before you subscribe to another place.")
    current = my_watches(conn, viewer["id"], now)
    if current:
        raise WatchError("one_at_a_time", "You can subscribe to one place at a time. You can subscribe again when your "
                         "current subscription ends on " + current[0]["ends_at"][:10] + ".")
    start = now
    end = start + dt.timedelta(days=days)
    price = PRICES[scope][days]
    reason_text = f"Watch {place.get('name') or place['id']} for {days} day{'s' if days != 1 else ''}"
    try:
        wallet_core.debit_qoins(conn, "user", str(viewer["id"]), price, reason_text,
                                spend_purpose=f"watch:{place['id']}:{days}")
    except PermissionError:
        conn.rollback()
        raise
    except ValueError:
        conn.rollback()
        raise WatchError("qoins", f"Watching for {days} day{'s' if days != 1 else ''} costs {price} Qoins. Your wallet has fewer.")
    wallet_core.credit_qoins(conn, place["level"], place["id"], price, f"Watched by a member for {days} days")  # no user id: the place's history is public
    cur = conn.execute(
        """INSERT INTO location_watch (user_id, location_id, level, country_id, days, price_group, qoins, starts_at, ends_at,
                                       idem_key, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (viewer["id"], place["id"], place["level"], _country_of_place(place), days, scope, price, _iso(start), _iso(end),
         idem_key, _iso(now)))
    conn.commit()
    return dict(conn.execute("SELECT * FROM location_watch WHERE id = ?", (cur.lastrowid,)).fetchone())


def due_reminders(conn, now=None) -> list:
    """Watches that end within the next 24 hours, with no later days bought and no reminder sent."""
    ensure_tables(conn)
    now = now or _now()
    return conn.execute(
        """SELECT w.* FROM location_watch w
           WHERE w.reminded_at IS NULL AND w.ends_at > ? AND w.ends_at <= ?
             AND NOT EXISTS (SELECT 1 FROM location_watch w2 WHERE w2.user_id = w.user_id
                             AND w2.location_id = w.location_id AND w2.ends_at > w.ends_at)""",
        (_iso(now), _iso(now + dt.timedelta(hours=24)))).fetchall()


def send_reminders(conn, now=None) -> int:
    """Q-Mail "your watch ends tomorrow" once per watch that has no later days bought (D10)."""
    import qmail_core
    sent = 0
    for w in due_reminders(conn, now):
        name = w["location_id"]
        try:
            import explore_core
            place = explore_core.place_for(conn, w["location_id"])
            name = place["name"] if place else name
        except Exception:  # noqa: BLE001 -- the index may be warming up; the ID still reads fine
            pass
        try:
            qmail_core.send_system_message(
                conn, w["user_id"], "Watching ends soon",
                f"Your watch of {name} ends within a day. It does not renew by itself: open {name} and choose "
                "Add days if you want to keep reading its Collective Board.")
        except Exception as e:  # noqa: BLE001 -- a missed notice never blocks anything
            print(f"[watch] reminder failed: {e}")
            continue
        conn.execute("UPDATE location_watch SET reminded_at = ? WHERE id = ?", (_iso(now or _now()), w["id"]))
        sent += 1
    conn.commit()
    return sent


# ---- the one access answer ----

def access_for(conn, viewer, place, is_staff=False, now=None) -> dict:
    """{"mode": "resident" | "watch" | "staff" | "none", "via", "ends_at", "closed",
    "plans"}. A read of the Board is allowed for every mode except "none"."""
    now = now or _now()
    if lives_in(viewer, place):
        return {"mode": "resident", "via": None, "ends_at": None, "closed": None, "plans": None}
    w = active_watch(conn, viewer["id"], place["id"], now)
    if w:
        # Rating waits for the end of the watch (owner, 29 Dec 2026).
        # D16: a paid watch runs to its end even if the member has moved since.
        return {"mode": "watch", "via": None, "ends_at": watch_end(conn, viewer["id"], place["id"], now),
                "closed": None, "plans": None}
    if is_staff:
        return {"mode": "staff", "via": None, "ends_at": None, "closed": None, "plans": None}
    birth = birth_countries(conn, viewer)
    plans = plans_for(viewer, place, birth)
    busy = my_watches(conn, viewer["id"], now) if plans else []
    ended = last_ended_watch(conn, viewer["id"], place["id"], now)
    # One paid place at a time: while another watch runs, the plans show but cannot be bought.
    # "ended": this place's watch has ended, so it may be rated now. "feedback": the rating (and
    # Perception) still owed for the last ended watch, which blocks the next purchase.
    return {"mode": "none", "via": None, "ends_at": None, "closed": closed_reason(viewer, place, birth),
            "plans": plans, "busy": busy[0] if busy else None,
            "ended": ended["ends_at"] if ended else None, "feedback": feedback_due(conn, viewer, now)}


# ---- rating after a paid watch (owner, 29 Dec 2026) ----

RATE_AFTER_DAYS = 365  # a place whose watch ended may be rated for as long as a rating counts


def last_ended_watch(conn, user_id, location_id=None, now=None):
    """The member's most recent watch that has ended (of this place, or of any place), or None."""
    ensure_tables(conn)
    now = now or _now()
    since = _iso(now - dt.timedelta(days=RATE_AFTER_DAYS))
    sql = "SELECT * FROM location_watch WHERE user_id = ? AND ends_at <= ? AND ends_at > ?"
    args = [user_id, _iso(now), since]
    if location_id:
        sql += " AND location_id = ?"
        args.append(location_id)
    row = conn.execute(sql + " ORDER BY ends_at DESC, id DESC LIMIT 1", args).fetchone()
    if row and not location_id:
        # A later watch of the same place still running means this one has not really ended.
        if watch_end(conn, user_id, row["location_id"], now):
            return None
    return row


def _perception_owed(conn, viewer, place) -> bool:
    """True when this place has Perception and this member may vote it now and has not."""
    import perception_core
    if place["level"] == "country":
        if place["id"] not in perception_core.SUBCONTINENT_COUNTRY_IDS:
            return False
        res = perception_core.country_results(conn, place["id"], viewer["id"])
    elif place["level"] == "zone" and ((place.get("chain") or {}).get("country") or {}).get("id") == perception_core.INDIA_COUNTRY_ID:
        res = perception_core.zone_results(conn, place["id"], viewer["id"])
    else:
        return False
    return bool(res.get("can_vote"))


def feedback_due(conn, viewer, now=None):
    """What the member still owes for their last ended paid watch, or None.
    {"id", "level", "ends_at", "needs_rating", "needs_perception"}. Nobody is ever stuck: members who
    may not rate (demo, under 18, account under 7 days old) or who now live there owe nothing, and
    Perception is owed only while its yearly window is open and the member may vote."""
    import location_rating_core
    import minor_core
    now = now or _now()
    w = last_ended_watch(conn, viewer["id"], None, now)
    if not w:
        return None
    if _get(viewer, "is_demo") or minor_core.is_minor(viewer) or not location_rating_core._account_age_ok(viewer, now):
        return None
    place = _place(conn, w["location_id"])
    if not place or lives_in(viewer, place):
        return None
    row = location_rating_core.mine(conn, viewer["id"], place["id"])
    rated = bool(row) and (_parse(row["updated_at"]) >= _parse(w["ends_at"]) or
                           _parse(row["updated_at"]) + dt.timedelta(days=location_rating_core.CHANGE_EVERY_DAYS) > now)
    perc = _perception_owed(conn, viewer, place)
    if rated and not perc:
        return None
    return {"id": place["id"], "level": place["level"], "name": place.get("name"), "starts_at": w["starts_at"], "ends_at": w["ends_at"],
            "days": w["days"], "qoins": w["qoins"],
            "needs_rating": not rated, "needs_perception": perc}


def _place(conn, location_id):
    import explore_core
    try:
        return explore_core.place_for(conn, location_id)
    except Exception:  # noqa: BLE001 -- search index still warming up: owe nothing rather than block
        return None


def can_read(access) -> bool:
    return access["mode"] != "none"


def export_rows(conn, user_id) -> list:
    ensure_tables(conn)
    return [dict(r) for r in conn.execute(
        "SELECT location_id, level, days, qoins, starts_at, ends_at, created_at FROM location_watch WHERE user_id = ? ORDER BY id",
        (user_id,))]


def erase_rows(conn, user_id) -> None:
    ensure_tables(conn)
    conn.execute("DELETE FROM location_watch WHERE user_id = ?", (user_id,))
