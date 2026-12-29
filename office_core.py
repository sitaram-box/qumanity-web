"""Back Office (/office) queue adapters (2026-12-03, plan step 5).

One page, one row shape, every queue. Each adapter below answers two questions for a viewer:
can they see this queue (from staff_core.roles_for), and which rows are in it for them. Rows come
from the same core functions and tables the existing Admin Panel routes already use, and every
action button in the page calls those existing routes -- so who may approve, reply or close is
still decided in exactly one place per queue, never re-decided here.

Row shape (every queue):
  {queue, source, id, ref, title, requester, location, status, created_at, assignee, extra{}}
`source` is the detail renderer to use (several queues can share one, e.g. both recovery kinds).

The viewer dict passed around is built by viewer_for():
  {user_id, mentor: bool, roles: [...], village_heads: [village ids],
   managers: [location ids], agent: bool}
"""
from __future__ import annotations

import json

import admin_queries_core
import i18n_core
import office_i18n
import case_core
import local_area_core
import minor_core
import recovery_core
import data_rights_core
import duplicate_core
import reports_core
import safety_core
import staff_core

IDENTITY_TICKET_LABELS = {
    "id_change_a": "Birth location correction",
    "id_change_b": "Private ID change request",
    "birth_time_correction": "Birth time correction",
    "birth_change": "Birth date or time change",
}
PROFILE_CHANGE_LABELS = {
    "name": "Name", "middle_name": "Middle name", "email": "Email", "phone": "Phone",
    "dob": "Date of birth", "tob": "Time of birth", "birth_location": "Birth location",
    "present_location": "Present location", "religion_belief": "Spiritual path",
    "private_id_9digit": "Private ID",
}
CASE_OPEN_STATUSES_EXCLUDED = ("resolved", "cancelled")

# Localization plan Step 10 (2026-12-07): the sidebar and list titles this module builds are
# shown in the reader's language (flask g.lang; English outside a request). The English master
# for these keys is office_i18n.KEYS.
KEYS = office_i18n.KEYS


def _t(key, **values) -> str:
    try:
        from flask import g, has_request_context
        lang = g.get("lang") if has_request_context() else None
    except ImportError:  # pragma: no cover
        lang = None
    return i18n_core.t(lang, key, KEYS[key], **values)


def _field_label(f):
    return _t("office.field." + f) if "office.field." + f in KEYS else PROFILE_CHANGE_LABELS.get(f, f)


def _identity_label(kind):
    return _t("office.identity." + kind) if "office.identity." + kind in KEYS else IDENTITY_TICKET_LABELS.get(kind, kind)


def ref(prefix, n) -> str:
    return f"{prefix}-{int(n):06d}"


def _table_exists(conn, name) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _loc(level, location_id):
    if not location_id:
        return None
    word = (level or "").capitalize()
    if level in ("village", "tehsil", "district", "state", "zone", "country", "continent"):
        try:
            from flask import g, has_request_context
            lang = g.get("lang") if has_request_context() else None
        except ImportError:  # pragma: no cover
            lang = None
        word = i18n_core.t(lang, "dash.level." + level, word)
    return f"{word} {location_id}".strip()


def viewer_for(conn, user) -> dict:
    roles = staff_core.roles_for(conn, user)
    return {
        "user_id": user["id"],
        "mentor": staff_core.is_founder(user),
        "roles": roles,
        "village_heads": sorted({r["location_id"] for r in roles
                                 if r["role"] == "council" and r["level"] == "village" and r.get("head")}),
        "managers": sorted({r["location_id"] for r in roles if r["role"] == "manager"}),
        "agent": any(r["role"] == "agent" for r in roles),
    }


# ---- shared row sources (also used by app.py's original Admin Panel feed) ----

def identity_ticket_rows(conn, level=None, location_id=None):
    """Pending identity tickets (request_type != 'edit'). level=None means every village."""
    sql = """SELECT r.id, r.request_type, r.location_level, r.location_id, r.status, r.created_at, u.name
             FROM profile_change_requests r JOIN users u ON u.id = r.user_id
             WHERE r.status = 'pending' AND r.request_type != 'edit'"""
    args = ()
    if level is not None:
        sql += " AND r.location_level = ? AND r.location_id = ?"
        args = (level, location_id)
    return conn.execute(sql + " ORDER BY r.created_at DESC", args).fetchall()


def profile_edit_ticket_rows(conn):
    """Pending self-service 'edit' tickets -- Mentors only (owner decision 4, 2026-12-03)."""
    return conn.execute(
        """SELECT r.id, r.ref, r.fields_json, r.status, r.created_at, u.name
           FROM profile_change_requests r JOIN users u ON u.id = r.user_id
           WHERE r.status = 'pending' AND r.request_type = 'edit' ORDER BY r.created_at DESC"""
    ).fetchall()


# ---- adapters ----

def _profile_changes(conn, v):
    out = []
    for pc in profile_edit_ticket_rows(conn):
        try:
            changed = list(json.loads(pc["fields_json"] or "{}"))
        except ValueError:
            changed = []
        out.append({
            "source": "profile_change", "id": pc["id"], "ref": pc["ref"] or ref("PC", pc["id"]),
            "title": _t("office.row.profile_change", fields=", ".join(_field_label(f) for f in changed) or "—"),
            "requester": pc["name"], "location": None, "status": pc["status"], "created_at": pc["created_at"],
        })
    return out


def _identity(conn, v):
    rows = list(identity_ticket_rows(conn)) if v["mentor"] else [
        r for vid in v["village_heads"] for r in identity_ticket_rows(conn, "village", vid)
    ]
    return [{
        "source": "identity", "id": r["id"], "ref": ref("ID", r["id"]),
        "title": _identity_label(r["request_type"]),
        "requester": r["name"], "location": _loc(r["location_level"], r["location_id"]),
        "status": r["status"], "created_at": r["created_at"],
    } for r in rows]


def _report_place(r):
    filed = _loc(r["location_level"], r["location_id"])
    if r.get("current_holder_level") and r["current_holder_level"] != r["location_level"]:
        return _t("office.row.now_with", filed=filed, holder=_loc(r["current_holder_level"], r["current_holder_id"]))
    return filed


def _reports(conn, v):
    if v["mentor"]:
        rows = reports_core.list_all_open(conn)
    else:
        rows = [r for vid in v["village_heads"] for r in reports_core.list_inbox(conn, "village", vid)]
    return [{
        "source": "report", "id": r["id"], "ref": ref("RP", r["id"]),
        "title": r["body_preview"], "requester": r.get("author_name") or _t("office.row.anonymous"),
        # Where it was filed, plus who holds it now once it has been escalated.
        "location": _report_place(r), "status": r["status"],
        "created_at": r["created_at"], "extra": {"sla_deadline": r.get("sla_deadline")},
    } for r in rows]


def _abuse(conn, v):
    """Abuse reports (P0-2, 2026-12-24): Mentors only, most urgent first (safety_core decides the
    order). The reporter's name shows here because this is staff-only."""
    return [{
        "source": "abuse", "id": r["id"], "ref": safety_core.ref(r["id"]),
        "title": _t("office.row.abuse", category=_t("office.abuse.cat." + r["category"]) if "office.abuse.cat." + r["category"] in KEYS else r["category"],
                     kind=_t("office.abuse.kind." + r["target_kind"]) if "office.abuse.kind." + r["target_kind"] in KEYS else r["target_kind"]),
        "requester": r["reporter_name"], "location": None, "status": r["status"],
        "created_at": r["created_at"],
        "extra": {"priority": r["priority"], "due_at": r["due_at"], "reported_name": r["reported_name"]},
    } for r in safety_core.open_reports(conn)]


def _deletion(conn, v):
    """Account deletion requests (P0-3, 2026-12-24): Mentors only, oldest first in the data."""
    return [{
        "source": "deletion", "id": r["id"], "ref": r["ref"], "title": _t("office.row.deletion"),
        "requester": r["name"], "location": None, "status": r["status"], "created_at": r["created_at"],
        "extra": {"due_at": r["due_at"]},
    } for r in data_rights_core.pending_requests(conn)]


def _duplicates(conn, v):
    """Possible duplicate accounts (2026-12-24): council heads of either person's village, Mentors all.
    Same-person pairs wait here for a Mentor; strong pairs first, both-stamped pairs last."""
    return [{
        "source": "duplicate", "id": f["id"], "ref": duplicate_core.ref(f["id"]),
        "title": _t("office.row.duplicate", a=f["name_low"], b=f["name_high"]),
        "requester": None, "location": _loc("village", f["village_low"]),
        "status": f["status"], "created_at": f["created_at"],
        "extra": {"strength": f["strength"], "low_priority": bool(f["low_priority"])},
    } for f in duplicate_core.open_flags(conn, v)]


def _minor(conn, v):
    """Members under 18 (2026-12-24): guardians waiting for council confirmation, council-route
    spend requests, and second approvals of date-of-birth changes across age 18 or 25. minor_core decides who may review each one (village heads; a covering Manager
    where no council sits; the Mentor always)."""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (v["user_id"],)).fetchone()
    rows = []
    for item in minor_core.review_queue(conn, user):
        if item["kind"] == "guardian":
            title = _t("office.row.minor_guardian", guardian=item["guardian"]["name"])
        elif item["kind"] == "spend":
            title = _t("office.row.minor_spend", amount=item["amount"])
        else:
            title = _t("office.row.minor_age_check", lines=" / ".join(str(n) for n in item["lines"]))
        rows.append({
            "source": "minor_" + item["kind"], "id": item["id"], "ref": item["ref"], "title": title,
            "requester": item["minor"]["name"], "location": None, "status": item["status"],
            "created_at": item["created_at"], "extra": {"village_id": item.get("village_id")},
        })
    return rows


def _support(conn, v):
    return [{
        "source": "query", "id": q["id"], "ref": admin_queries_core.ticket_ref(q["id"]),
        "title": q["subject"], "requester": q["author_name"], "location": None,
        "status": q["status"], "created_at": q["created_at"], "extra": {"category": q["category"]},
    } for q in admin_queries_core.list_open(conn) if q["category"] != "account_recovery"]


def _recovery(conn, v):
    out = [{
        "source": "id_recovery", "id": r["id"], "ref": ref("RC", r["id"]),
        "title": _t("office.row.id_recovery"), "requester": r["name"], "location": None,
        "status": r["status"], "created_at": r["created_at"],
    } for r in recovery_core.list_requests(conn) if r["status"] not in ("sent", "rejected")]
    for q in admin_queries_core.list_open(conn):
        if q["category"] != "account_recovery":
            continue
        loc = None
        try:
            present = json.loads(q["present_location_json"] or "{}")
            loc = " › ".join(present[k]["name"] for k in ("state", "district", "tehsil", "village")
                             if (present.get(k) or {}).get("name")) or None
        except (ValueError, TypeError, KeyError):
            loc = None
        out.append({
            "source": "account_recovery", "id": q["id"], "ref": admin_queries_core.ticket_ref(q["id"]),
            "title": _t("office.row.account_recovery"), "requester": q["author_name"], "location": loc,
            "status": q["status"], "created_at": q["created_at"],
            "extra": {"date_of_birth": q["date_of_birth"], "contact_method": q["contact_method"],
                      "verification_status": q["verification_status"]},
        })
    return out


def _council_inbox(conn, v):
    if not _table_exists(conn, "qpunch_queue_messages"):
        return []
    sql = "SELECT id, level, location_id, subject, status, created_at FROM qpunch_queue_messages WHERE status != 'closed'"
    if v["mentor"]:
        rows = conn.execute(sql + " ORDER BY created_at DESC").fetchall()
    else:
        rows = [r for vid in v["village_heads"] for r in conn.execute(
            sql + " AND level = 'village' AND location_id = ? ORDER BY created_at DESC", (vid,))]
    return [{
        "source": "council", "id": r["id"], "ref": ref("CQ", r["id"]), "title": r["subject"] or _t("office.row.no_subject"),
        "requester": None, "location": _loc(r["level"], r["location_id"]), "status": r["status"],
        "created_at": r["created_at"],
    } for r in rows]


def _local_area_moves(conn, v):
    local_area_core.ensure_tables(conn)
    sql = """SELECT r.id, r.village_id, r.requested_at, r.status, u.name AS user_name,
                    fla.name AS from_name, tla.name AS to_name
             FROM local_area_move_requests r JOIN users u ON u.id = r.user_id
             LEFT JOIN local_areas fla ON fla.id = r.from_local_area_id
             JOIN local_areas tla ON tla.id = r.to_local_area_id
             WHERE r.status = 'pending'"""
    if v["mentor"]:
        rows = conn.execute(sql + " ORDER BY r.requested_at").fetchall()
    else:
        rows = [r for vid in v["village_heads"] for r in conn.execute(sql + " AND r.village_id = ? ORDER BY r.requested_at", (vid,))]
    return [{
        "source": "local_area", "id": r["id"], "ref": ref("LA", r["id"]),
        "title": _t("office.row.move_to", place=r["to_name"]), "requester": r["user_name"], "location": _loc("village", r["village_id"]),
        "status": r["status"], "created_at": r["requested_at"],
        "extra": {"from_name": r["from_name"], "to_name": r["to_name"]},
    } for r in rows]


def _case_rows(conn, where, args, closed=False):
    case_core.ensure_tables(conn)
    status_sql = "c.status IN ('resolved', 'cancelled')" if closed else "c.status NOT IN ('resolved', 'cancelled')"
    rows = conn.execute(
        f"""SELECT c.*, m.name AS member_name, a.name AS agent_name FROM qumanity_cases c
            JOIN users m ON m.id = c.member_user_id LEFT JOIN users a ON a.id = c.agent_user_id
            WHERE {status_sql} AND ({where}) ORDER BY c.created_at DESC""",
        args,
    ).fetchall()
    return [{
        "source": "case", "id": r["id"], "ref": ref("CS", r["id"]), "title": r["subject"],
        "requester": r["member_name"], "location": _loc(r["location_level"], r["location_id"]),
        "status": r["status"], "created_at": r["created_at"], "assignee": r["agent_name"],
        "extra": {"case_type": r["case_type"], "location_id": r["location_id"]},
    } for r in rows]


def _scope_where(v):
    """SQL for the cases a council head (own village) or Manager (Location ID prefix) can see."""
    parts, args = [], []
    for vid in v["village_heads"]:
        parts.append("(c.location_level = 'village' AND c.location_id = ?)")
        args.append(vid)
    for loc in v["managers"]:
        parts.append("(c.location_id = ? OR c.location_id LIKE ? ESCAPE '\\')")
        args += [loc, loc.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"]
    return " OR ".join(parts) or "0", args


def _cases(conn, v):
    if v["mentor"]:
        return _case_rows(conn, "1", ())
    where, args = _scope_where(v)
    return _case_rows(conn, where, args)


def _cases_unassigned(conn, v):
    """Waiting for an Agent: new, or escalated with nobody on it."""
    return [r for r in _cases(conn, v) if r["status"] == "created" or (r["status"] == "escalated" and not r["assignee"])]


def _cases_escalated(conn, v):
    return [r for r in _cases(conn, v) if r["status"] == "escalated"]


def _cases_mine(conn, v):
    return _case_rows(conn, "c.agent_user_id = ?", (v["user_id"],))


def _agent_covers(agent, location_id) -> bool:
    """An Agent works at their own place and every place inside it (a Tehsil Agent covers its
    villages) -- the same rule the Manager desk uses to offer Agents for a case."""
    return bool(agent) and staff_core.location_covers(agent["location_id"], location_id)


def _cases_unclaimed(conn, v):
    """New cases (or escalated ones nobody holds) in the places this Agent works."""
    agent = case_core.get_agent(conn, v["user_id"])
    if not agent:
        return []
    rows = _case_rows(conn, "c.status = 'created' OR (c.status = 'escalated' AND c.agent_user_id IS NULL)", ())
    return [r for r in rows if _agent_covers(agent, r["extra"]["location_id"])]


def _cases_history(conn, v):
    return _case_rows(conn, "c.agent_user_id = ?", (v["user_id"],), closed=True)


def _compass(conn, v):
    case_core.ensure_tables(conn)
    rows = conn.execute(
        """SELECT t.*, c.subject, c.location_id, c.location_level FROM compass_tasks t
           JOIN qumanity_cases c ON c.id = t.case_id
           WHERE t.agent_user_id = ? AND t.status = 'open' ORDER BY t.due_at IS NULL, t.due_at, t.created_at""",
        (v["user_id"],),
    ).fetchall()
    return [{
        "source": "compass", "id": r["id"], "ref": ref("CS", r["case_id"]), "title": r["note"],
        "requester": None, "location": _loc(r["location_level"], r["location_id"]),
        "status": "open", "created_at": r["created_at"], "assignee": None,
        "extra": {"case_id": r["case_id"], "case_subject": r["subject"], "due_at": r["due_at"]},
    } for r in rows]


def _is_mentor(v):
    return v["mentor"]


def _is_mentor_or_head(v):
    return v["mentor"] or bool(v["village_heads"])


# key -> (label, group, visible(viewer), rows(conn, viewer))
QUEUES = {
    "profile_change": ("Profile changes", "Queues", _is_mentor, _profile_changes),
    "identity": ("Identity", "Queues", _is_mentor_or_head, _identity),
    "report": ("Citizen reports", "Queues", _is_mentor_or_head, _reports),
    "abuse": ("Abuse reports", "Queues", _is_mentor, _abuse),
    "deletion": ("Account deletion", "Queues", _is_mentor, _deletion),
    "duplicates": ("Possible duplicates", "Queues", _is_mentor_or_head, _duplicates),
    "minor": ("Under-18 requests", "Queues", lambda v: v["mentor"] or bool(v["village_heads"]) or bool(v["managers"]), _minor),
    "support": ("Support (QS)", "Queues", _is_mentor, _support),
    "recovery": ("Recovery", "Queues", _is_mentor, _recovery),
    "council": ("Council inbox", "Queues", _is_mentor_or_head, _council_inbox),
    "local_area": ("Local Area moves", "Queues", _is_mentor_or_head, _local_area_moves),
    "case": ("Service requests", "Cases", lambda v: v["mentor"] or bool(v["village_heads"]) or bool(v["managers"]), _cases),
    "case_unassigned": ("Unassigned", "Cases", lambda v: v["mentor"] or bool(v["managers"]), _cases_unassigned),
    "case_escalated": ("Escalated", "Cases", lambda v: v["mentor"] or bool(v["managers"]), _cases_escalated),
    "case_mine": ("My cases", "Agent", lambda v: v["agent"], _cases_mine),
    "case_unclaimed": ("Unclaimed here", "Agent", lambda v: v["agent"], _cases_unclaimed),
    "compass": ("Compass", "Agent", lambda v: v["agent"], _compass),
    "case_history": ("History", "Agent", lambda v: v["agent"], _cases_history),
}
# "All open" merges these (never the Agent views, which repeat Cases).
ALL_OPEN_KEYS = ("profile_change", "identity", "report", "abuse", "deletion", "duplicates", "minor", "support", "recovery", "council", "local_area", "case")


def visible_queues(v) -> list:
    return [k for k, q in QUEUES.items() if q[2](v)]


def rows_for(conn, v, key) -> list:
    """Rows of one queue (or "all"), newest first. Raises PermissionError for a queue the viewer
    can't see -- same answer whether or not it has rows."""
    if key == "all" and any(QUEUES[k][2](v) for k in ALL_OPEN_KEYS):
        keys = [k for k in ALL_OPEN_KEYS if QUEUES[k][2](v)]
    elif key in QUEUES and QUEUES[key][2](v):
        keys = [key]
    else:
        raise PermissionError("You don't have access to that queue")
    out, seen = [], set()
    for k in keys:
        for row in QUEUES[k][3](conn, v):
            ident = (row["source"], row["id"])
            if ident in seen:
                continue
            seen.add(ident)
            row.setdefault("assignee", None)
            row.setdefault("extra", {})
            row["queue"] = k
            out.append(row)
    if keys not in (["abuse"], ["duplicates"]):   # these keep their own order (most urgent / strongest first)
        out.sort(key=lambda r: r["created_at"] or "", reverse=True)
    return out


def can_explore(v) -> bool:
    """The Back Office Location Explorer (2026-12-04, Search plan step 4): Mentors, Managers and
    serving council members. Agents work their own cases and do not get it (owner decision #7).
    Every member can already read any board on /explore; what the Back Office adds is the Account ID
    chain for staff whose role covers that person, and an audit record of every board opened."""
    return bool(v["mentor"] or v["managers"] or any(r["role"] == "council" for r in v["roles"]))


def sidebar(conn, v) -> dict:
    """Sections (with counts) and tools for this viewer's roles."""
    keys = visible_queues(v)
    counts = {k: len(QUEUES[k][3](conn, v)) for k in keys}
    groups = {}
    for k in keys:
        groups.setdefault(QUEUES[k][1], []).append({"key": k, "label": _t("office.queue." + k), "count": counts[k]})
    sections = []
    if any(k in ALL_OPEN_KEYS for k in keys):
        total = len(rows_for(conn, v, "all"))
        sections.append({"title": None, "items": [{"key": "all", "label": _t("office.nav.all_open"), "count": total}]})
    for title in ("Queues", "Cases", "Agent"):
        if title in groups:
            sections.append({"title": _t("office.section." + title.lower()), "key": title.lower(), "items": groups[title]})

    tools = []
    if can_explore(v):
        tools.append({"key": "explorer", "label": _t("office.tool.explorer")})
    if v["mentor"] or v["managers"]:
        tools.append({"key": "agents", "label": _t("office.tool.agents")})
    if v["mentor"]:
        tools += [
            {"key": "staff", "label": _t("office.tool.staff")},
            {"key": "audit", "label": _t("office.tool.audit")},
            {"key": "q_cards", "label": _t("office.tool.q_cards"), "href": "/admin/q-cards"},
            {"key": "database", "label": _t("office.tool.database"), "href": "/admin/database"},
            {"key": "status_settings", "label": _t("office.tool.status_settings")},   # Status, owner decision 15
        ]
    if v["agent"]:
        tools.append({"key": "suppliers", "label": _t("office.tool.suppliers")})
    if v["roles"]:
        # Council stamp system (2026-12-24): every staff role holds or issues stamps.
        tools.append({"key": "stamps", "label": _t("office.tool.stamps")})
    return {"sections": sections, "tools": tools}


def _in_manager_scope(v, location_id) -> bool:
    return v["mentor"] or any(staff_core.location_covers(loc, location_id) for loc in v["managers"])


def agents_roster(conn, v) -> list:
    """Active Agents the viewer looks after: every one for a Mentor, those under a Manager's
    Location ID prefix otherwise. Read-only (hiring stays with the Mentor for now)."""
    case_core.ensure_tables(conn)
    rows = conn.execute(
        """SELECT a.user_id, a.location_id, a.location_level, a.created_at, u.name, u.public_id_12,
                  (SELECT COUNT(*) FROM qumanity_cases c WHERE c.agent_user_id = a.user_id
                     AND c.status NOT IN ('resolved', 'cancelled')) AS open_cases,
                  (SELECT MIN(c.created_at) FROM qumanity_cases c WHERE c.agent_user_id = a.user_id
                     AND c.status NOT IN ('resolved', 'cancelled')) AS oldest_open,
                  (SELECT COUNT(*) FROM qumanity_cases c WHERE c.agent_user_id = a.user_id
                     AND c.status = 'resolved') AS resolved_cases
           FROM agents a JOIN users u ON u.id = a.user_id WHERE a.is_active = 1 ORDER BY u.name"""
    ).fetchall()
    return [{"user_id": r["user_id"], "name": r["name"], "public_id": r["public_id_12"],
             "location": _loc(r["location_level"], r["location_id"]), "location_id": r["location_id"],
             "open_cases": r["open_cases"], "oldest_open": r["oldest_open"],
             "resolved_cases": r["resolved_cases"], "since": r["created_at"]}
            for r in rows if _in_manager_scope(v, r["location_id"])]


# ---- Manager desk (2026-12-03, plan step 7) ----

OPEN_FOR_ASSIGN = ("created", "escalated")
REASSIGNABLE = ("agent_assigned",)   # an Agent is named but hasn't started yet


def can_manage_case(v, case) -> bool:
    """Assigning is for Mentors and for Managers whose Location ID prefix covers the case
    (owner decision: councils view and escalate, they don't assign)."""
    return _in_manager_scope(v, case["location_id"])


def can_escalate_case(v, case) -> bool:
    if case["status"] in case_core.TERMINAL_STATUSES or case["status"] == "escalated":
        return False
    legal = case["status"] == "created" or "escalated" in case_core.TRANSITIONS[case["case_type"]].get(case["status"], set())
    if not legal:
        return False
    return (bool(v["managers"]) and can_manage_case(v, case)) or (
        case["location_level"] == "village" and case["location_id"] in v["village_heads"])


def _staff_case_role(v, case) -> str:
    if any(staff_core.location_covers(loc, case["location_id"]) for loc in v["managers"]):
        return "manager"
    if v["mentor"]:
        return "mentor"
    return "council"


def agents_for_case(conn, v, case) -> list:
    """Agents this viewer may give the case to: active, working at the case's place or a
    level above it, and inside the viewer's own scope. Fewest open cases first."""
    out = [a for a in agents_roster(conn, v) if staff_core.location_covers(a["location_id"], case["location_id"])]
    out.sort(key=lambda a: (a["open_cases"], a["name"] or ""))
    return out


def assign_case(conn, v, case_id: int, agent_user_id, note=None) -> dict:
    case_core.ensure_tables(conn)
    case = case_core.get_case(conn, case_id)
    if not case or not can_view_case(conn, v, case):
        raise LookupError("Case not found")
    if not can_manage_case(v, case):
        raise PermissionError("Only a Mentor or a Manager for this area can assign Agents")
    try:
        agent_user_id = int(agent_user_id)
    except (TypeError, ValueError):
        raise ValueError("Choose an Agent")
    if case["status"] not in OPEN_FOR_ASSIGN + REASSIGNABLE:
        raise ValueError(f"This case is '{case['status'].replace('_', ' ')}' and can't be reassigned now")
    if case["agent_user_id"] == agent_user_id:
        raise ValueError("That Agent already has this case")
    agent = next((a for a in agents_for_case(conn, v, case) if a["user_id"] == agent_user_id), None)
    if not agent:
        raise ValueError("That person isn't an active Agent for this case's area")
    previous = case["agent_user_id"]
    conn.execute(
        "UPDATE qumanity_cases SET agent_user_id = ?, status = 'agent_assigned', updated_at = ? WHERE id = ?",
        (agent_user_id, case_core._now(), case_id),
    )
    role = _staff_case_role(v, case)
    case_core._log(conn, case_id, v["user_id"], role, "status_change",
                   ("Case moved to Agent " if previous else "Agent assigned: ") + (agent["name"] or "Agent"))
    note = (note or "").strip()
    if note:
        case_core._log(conn, case_id, v["user_id"], role, "comment", note[:1000], visibility="internal")
    conn.commit()
    return {"case": case_core.get_case(conn, case_id), "agent": agent, "previous_agent_user_id": previous}


def escalate_case(conn, v, case_id: int, reason) -> dict:
    case_core.ensure_tables(conn)
    case = case_core.get_case(conn, case_id)
    if not case or not can_view_case(conn, v, case):
        raise LookupError("Case not found")
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Say why you're escalating it")
    if not can_escalate_case(v, case):
        if case["status"] == "escalated":
            raise ValueError("This case is already escalated")
        raise PermissionError("You can't escalate this case")
    conn.execute("UPDATE qumanity_cases SET status = 'escalated', updated_at = ? WHERE id = ?",
                 (case_core._now(), case_id))
    role = _staff_case_role(v, case)
    case_core._log(conn, case_id, v["user_id"], role, "status_change", "Passed up for senior review")
    case_core._log(conn, case_id, v["user_id"], role, "comment", "Escalation reason: " + reason[:1000],
                   visibility="internal")
    conn.commit()
    return {"case": case_core.get_case(conn, case_id)}


def case_logs_for_staff(conn, v, case) -> list:
    """Every log line, internal notes included, for a viewer can_view_case() allows. Oversight
    roles see internal notes (case_core.logs_for's own rule); an Agent viewer sees them only on
    their own case."""
    oversight = v["mentor"] or bool(v["managers"]) or bool(v["village_heads"])
    q = "SELECT * FROM case_logs WHERE case_id = ?"
    if not (oversight or case["agent_user_id"] == v["user_id"]):
        q += " AND visibility = 'member'"
    return [dict(r) for r in conn.execute(q + " ORDER BY id", (case["id"],))]


def can_view_case(conn, v, case) -> bool:
    """Mentor, the case's Agent, its village council head, or a Manager whose scope covers it."""
    if v["mentor"] or case["agent_user_id"] == v["user_id"]:
        return True
    if case["location_level"] == "village" and case["location_id"] in v["village_heads"]:
        return True
    if any(staff_core.location_covers(loc, case["location_id"]) for loc in v["managers"]):
        return True
    agent = case_core.get_agent(conn, v["user_id"]) if v["agent"] else None
    return bool(agent and _claimable(case) and _agent_covers(agent, case["location_id"]))


def _claimable(case) -> bool:
    return case["status"] == "created" or (case["status"] == "escalated" and not case["agent_user_id"])


# ---- Agent desk (2026-12-04, plan step 8) ----

AGENT_HIDDEN_NEXT = {"resolved", "cancelled", "escalated"}   # resolve has its own button; Managers escalate


def claim_case(conn, v, case_id: int) -> dict:
    """An Agent takes a new case in a place they work. Same end state as a Manager assigning it."""
    case_core.ensure_tables(conn)
    agent = case_core.get_agent(conn, v["user_id"]) if v["agent"] else None
    case = case_core.get_case(conn, case_id)
    if not case or not can_view_case(conn, v, case):
        raise LookupError("Case not found")
    if not agent:
        raise PermissionError("Only an Agent can claim a case")
    if not _claimable(case):
        raise ValueError("Someone already has this case")
    if not _agent_covers(agent, case["location_id"]):
        raise PermissionError("This case is outside the places you work")
    cur = conn.execute(
        """UPDATE qumanity_cases SET agent_user_id = ?, status = 'agent_assigned', updated_at = ?
           WHERE id = ? AND agent_user_id IS NULL AND status IN ('created', 'escalated')""",
        (v["user_id"], case_core._now(), case_id),
    )
    if cur.rowcount != 1:
        conn.rollback()
        raise ValueError("Someone already has this case")
    case_core._log(conn, case_id, v["user_id"], "agent", "status_change", "An Agent picked up this case")
    conn.commit()
    return case_core.get_case(conn, case_id)


def agent_actions(conn, v, case) -> dict | None:
    """What the viewer can do on this case as its Agent (None when they aren't one)."""
    agent = case_core.get_agent(conn, v["user_id"]) if v["agent"] else None
    if not agent:
        return None
    mine = case["agent_user_id"] == v["user_id"]
    if not mine:
        return {"can_claim": _claimable(case) and _agent_covers(agent, case["location_id"]), "mine": False}
    status = case["status"]
    nxt = [s for s in sorted(case_core.TRANSITIONS[case["case_type"]].get(status, set()))
           if s not in AGENT_HIDDEN_NEXT and not (status == "pending_payment" and s == "in_progress")]
    # "Mark in progress" first, then the rest in the state machine's own order.
    order = list(case_core.CASE_STATUSES)
    nxt.sort(key=lambda s: (s != "in_progress", order.index(s)))
    open_case = status not in case_core.TERMINAL_STATUSES
    return {
        "mine": True, "can_claim": False,
        "can_reply": open_case,
        "next_statuses": nxt if open_case else [],
        "can_resolve": status in ("in_progress", "disputed")
                       and (case["case_type"] != "commerce" or bool(case["supplier_user_id"])),
        "can_compass": open_case,
        "can_supplier": open_case and case["case_type"] == "commerce",
    }


def member_history(conn, v, case) -> list:
    """The member's other cases at this same place, open and closed -- for the case's own Agent
    and oversight staff only. Never their cases elsewhere."""
    oversight = v["mentor"] or bool(v["managers"]) or bool(v["village_heads"])
    if not (oversight or case["agent_user_id"] == v["user_id"]):
        return []
    rows = conn.execute(
        """SELECT id, subject, status, case_type, created_at, resolved_at FROM qumanity_cases
           WHERE member_user_id = ? AND location_id = ? AND id != ? ORDER BY created_at DESC LIMIT 20""",
        (case["member_user_id"], case["location_id"], case["id"]),
    ).fetchall()
    return [dict(r, ref=ref("CS", r["id"])) for r in rows]


def suppliers_for_agent(conn, v, category=None) -> list:
    """Active Suppliers in the places this Agent works, with their Karma, for the directory."""
    case_core.ensure_tables(conn)
    agent = case_core.get_agent(conn, v["user_id"]) if v["agent"] else None
    if not agent:
        raise PermissionError("Agents only")
    q = """SELECT s.*, u.name AS name FROM suppliers s JOIN users u ON u.id = s.user_id
           WHERE s.is_active = 1"""
    args = []
    if category:
        q += " AND s.service_category = ?"
        args.append(category)
    rows = [dict(r) for r in conn.execute(q + " ORDER BY s.service_category, u.name", args)]
    out = []
    for r in rows:
        if _agent_covers(agent, r["location_id"]) or staff_core.location_covers(r["location_id"], agent["location_id"]):
            r["karma"] = case_core.karma_core.individual_karma_score(conn, r["user_id"])
            r["location"] = _loc(r["location_level"], r["location_id"])
            out.append(r)
    return out
