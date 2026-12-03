"""Getting started checklist (2026-12-02 registration redesign, commit 5).

Five small tasks shown at the top of the Dashboard's Private tab until they are all done. Each one
opens its own 2-3 step guide on the Dashboard (static/js/getting_started.js), so Personal, Public
and Global are explained at the moment the member uses them:

  key      Save your Private ID             done when the first-day welcome is confirmed
  family   Add one family member            done when the member has added anyone to their tree
  public   Read or vote on a village post   done when they open their board through the guide, or vote
           (a Global Account: "Explore your country", same rule on the country board)
  global   See your country on Earth        done when they open it through the guide
  contact  Add an email or phone            done when the account has one, or a change request for one

Progress lives on the server (user_onboarding, shared with the phone app). "key", "family" and
"contact" are read live from the member's own data; "public" and "global" are remembered in
user_onboarding.checklist_json when the guide reports them.

The welcome bonus: a member who signed up with the first-day welcome (welcome_status set) is
promised 9 Qoins, HELD until every task is done. They may skip the checklist and come back to it
from the Private tab or at their next sign-in. The first time everything is done the 9 Qoins are
credited once (the UPDATE ... WHERE bonus_credited_at IS NULL guard makes a second credit
impossible, even from two requests at once). Members who joined before the welcome existed see the
checklist but are not offered the bonus.
"""
from __future__ import annotations

import datetime as dt
import json

TASKS = ("key", "family", "public", "global", "contact")
SEEN_TASKS = ("public", "global")
WELCOME_BONUS_QOINS = 9


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _row(conn, user_id):
    return conn.execute(
        "SELECT welcome_status, checklist_json, checklist_done_at, bonus_credited_at FROM user_onboarding WHERE user_id = ?",
        (user_id,),
    ).fetchone()


def _seen(row):
    try:
        data = json.loads(row["checklist_json"] or "{}") if row else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _table_exists(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _has_family(conn, user_id):
    if not _table_exists(conn, "family_nodes"):
        return False
    return conn.execute(
        "SELECT 1 FROM family_nodes WHERE created_by_user_id = ? AND (claimed_user_id IS NULL OR claimed_user_id != ?) LIMIT 1",
        (user_id, user_id),
    ).fetchone() is not None


def _has_voted(conn, user_id):
    if not _table_exists(conn, "board_votes"):
        return False
    return conn.execute("SELECT 1 FROM board_votes WHERE user_id = ? LIMIT 1", (user_id,)).fetchone() is not None


def _has_contact(conn, user_id):
    user = conn.execute("SELECT email, phone FROM users WHERE id = ?", (user_id,)).fetchone()
    if user and ((user["email"] or "").strip() or (user["phone"] or "").strip()):
        return True
    # A pending change request counts: email and phone changes wait for a council's approval,
    # and the member has done their part once they've asked.
    if not _table_exists(conn, "profile_change_requests"):
        return False
    for r in conn.execute("SELECT fields_json FROM profile_change_requests WHERE user_id = ? AND status = 'pending'", (user_id,)):
        try:
            fields = json.loads(r["fields_json"] or "{}")
        except ValueError:
            continue
        if isinstance(fields, dict) and ((fields.get("email") or "").strip() or (fields.get("phone") or "").strip()):
            return True
    return False


def state(conn, user_id):
    """The checklist as the Dashboard and the phone app show it. Also credits the held welcome
    bonus the first time every task is done (credited_now is true only on that one response)."""
    row = _row(conn, user_id)
    seen = _seen(row)
    welcome = row["welcome_status"] if row else None
    done = {
        "key": welcome != "pending",
        "family": _has_family(conn, user_id),
        "public": bool(seen.get("public")) or _has_voted(conn, user_id),
        "global": bool(seen.get("global")),
        "contact": _has_contact(conn, user_id),
    }
    count = sum(1 for k in TASKS if done[k])
    complete = count == len(TASKS)
    eligible = welcome is not None
    credited_now = False

    if complete and not (row and row["checklist_done_at"]):
        conn.execute("INSERT OR IGNORE INTO user_onboarding (user_id) VALUES (?)", (user_id,))
        conn.execute("UPDATE user_onboarding SET checklist_done_at = ? WHERE user_id = ? AND checklist_done_at IS NULL", (_now(), user_id))
        conn.commit()
    if complete and eligible and not row["bonus_credited_at"]:
        cur = conn.execute(
            "UPDATE user_onboarding SET bonus_credited_at = ? WHERE user_id = ? AND bonus_credited_at IS NULL", (_now(), user_id)
        )
        if cur.rowcount == 1:
            import wallet_core
            wallet_core.credit_qoins(conn, "user", str(user_id), WELCOME_BONUS_QOINS, "welcome_bonus", related_user_id=user_id)
            credited_now = True
        conn.commit()

    row = _row(conn, user_id)
    # Once finished it stays finished, even if an email is later removed.
    complete = complete or bool(row and row["checklist_done_at"])
    return {
        "tasks": [{"key": k, "done": done[k]} for k in TASKS],
        "done_count": count,
        "total": len(TASKS),
        "complete": complete,
        "bonus": {
            "amount": WELCOME_BONUS_QOINS if eligible else 0,
            "status": None if not eligible else ("credited" if row and row["bonus_credited_at"] else "held"),
        },
        "credited_now": credited_now,
    }


def mark_seen(conn, user_id, task):
    """The member finished the guide for "public" or "global"."""
    if task not in SEEN_TASKS:
        raise ValueError("Only 'public' and 'global' can be marked from a guide")
    conn.execute("INSERT OR IGNORE INTO user_onboarding (user_id) VALUES (?)", (user_id,))
    seen = _seen(_row(conn, user_id))
    if not seen.get(task):
        seen[task] = _now()
        conn.execute("UPDATE user_onboarding SET checklist_json = ? WHERE user_id = ?", (json.dumps(seen), user_id))
        conn.commit()
