"""Birth date and time changes (owner rule, 26 Dec 2026).

What a member may do with their own date and time of birth, from the dashboard (Identity card,
"Birth date and time") or the phone app (the old /api/dashboard/edit-request and
/api/dashboard/identity-request routes now use this module too):

  ADD a birth time that was never recorded (users.birth_time_known = 0, registered with
  "I don't remember my exact birth time"): saves at once, without approval, and recomputes the
  Kundali. It is not the free correction (owner, 26 Dec 2026 14:37Z: "add it once without
  approval and user still get one free correction after adding it").

  CORRECT a recorded birth time (date unchanged): the FIRST correction saves at once, after the
  member confirms it is their one free correction. Every later time change waits for council
  approval.

  CHANGE the birth date (with or without the time): always waits for council approval, never
  free, not even once.

  A waiting change is a ticket at once (PC- reference, Q-Mail to the member). The reviewer and
  the member talk on the ticket (birth_change_notes, each staff note also goes to the member's
  Q-Mail): the reviewer can ask for a birth certificate or other proof, the member uploads it to
  the ticket. Approving needs the reviewer to confirm they checked the proof, and they may set
  the date (and the time, when the document shows one) from it; when the document shows no time,
  the time the member chose stays.

While a change waits, the old values stay in use (Kundali, sun sign, age, council seats). A member
has at most one waiting birth change; they can cancel it, and must before asking for another.

Who approves: the sitting council heads of the member's village (birth village, else present
village -- identity_core._birth_village_location, the same routing every identity ticket uses).
When that village has no sitting council, or the member lives outside a mapped village, the
ticket is in every village's list for Qumanity Mentors (global Admin), who always see all
tickets anyway. Nobody may decide their own change (app.api_admin_profile_decide). A date change
that moves the member across age 18 or 25 still needs two different staff members (minor_core).

Every immediate save and every approved change is written to birth_detail_log, which is also how
the one free time change is counted (action 'time_changed_free').
"""
from __future__ import annotations

import datetime as dt
import json
import re

import identity_core

REQUEST_TYPE = "birth_change"
FREE_TIME_CHANGES = 1
REF_PREFIX = "PC"
MIN_YEAR = 1900


class BirthChangeError(ValueError):
    """A message safe to show the member as-is."""


def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS birth_detail_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        action TEXT NOT NULL,              -- time_added | time_changed_free (the one free correction) | approved_change
        old_dob TEXT, new_dob TEXT,
        old_tob TEXT, new_tob TEXT,
        old_time_known INTEGER,
        request_id INTEGER,                -- profile_change_requests.id for approved_change
        decided_by INTEGER,                -- the approver for approved_change, else NULL
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_birth_detail_log_user ON birth_detail_log(user_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS birth_change_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER NOT NULL,       -- profile_change_requests.id (request_type birth_change)
        author_user_id INTEGER NOT NULL,
        side TEXT NOT NULL,                -- member | staff
        kind TEXT NOT NULL DEFAULT 'note', -- note | ask_proof | proof_added | decided
        body TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_birth_change_notes_request ON birth_change_notes(request_id)")
    conn.commit()


def ref_for(request_id) -> str:
    return f"{REF_PREFIX}-{int(request_id):06d}"


def parse_date(value) -> dt.date:
    try:
        d = dt.date.fromisoformat(str(value or "").strip())
    except ValueError:
        raise BirthChangeError("Enter the date of birth as a full date")
    if d > dt.date.today():
        raise BirthChangeError("Date of birth can't be in the future")
    if d.year < MIN_YEAR:
        raise BirthChangeError("Check the year of birth")
    return d


def parse_time(value) -> str:
    """'HH:MM' or 'HH:MM:SS' -> 'HH:MM:SS' (the form registration stores)."""
    raw = str(value or "").strip()
    if not re.match(r"^\d{1,2}:\d{2}(:\d{2})?$", raw):
        raise BirthChangeError("Enter the time of birth as hours and minutes")
    try:
        t = dt.time.fromisoformat(raw if len(raw.split(":")[0]) == 2 else "0" + raw)
    except ValueError:
        raise BirthChangeError("Enter the time of birth as hours and minutes")
    return t.strftime("%H:%M:%S")


def _same_time(a, b) -> bool:
    try:
        return parse_time(a)[:5] == parse_time(b)[:5]
    except BirthChangeError:
        return False


def free_changes_used(conn, user_id) -> int:
    ensure_tables(conn)
    return conn.execute(
        "SELECT COUNT(*) FROM birth_detail_log WHERE user_id = ? AND action = 'time_changed_free'", (user_id,)
    ).fetchone()[0]


def pending_ticket(conn, user_id):
    return conn.execute(
        """SELECT * FROM profile_change_requests
           WHERE user_id = ? AND status = 'pending' AND request_type IN (?, 'birth_time_correction')
           ORDER BY id DESC LIMIT 1""",
        (user_id, REQUEST_TYPE),
    ).fetchone()


def _sitting_council(conn, village_id) -> bool:
    if not village_id:
        return False
    today = dt.date.today().isoformat()
    try:
        row = conn.execute(
            """SELECT 1 FROM village_council WHERE village_id = ? AND leadership_start <= ? AND leadership_end >= ?
                 AND (male_head_user_id IS NOT NULL OR female_head_user_id IS NOT NULL) LIMIT 1""",
            (village_id, today, today),
        ).fetchone()
    except Exception:  # pragma: no cover - table missing on a bare DB
        return False
    return row is not None


def reviewer(conn, user_id) -> dict:
    """Who will decide this member's birth change, for the member's own screen. kind is
    'council' (a sitting council in their village) or 'mentors' (no council yet / no village)."""
    level, village_id = identity_core._birth_village_location(conn, user_id)
    if level == "village" and _sitting_council(conn, village_id):
        name = None
        try:
            r = conn.execute("SELECT name FROM india_villages WHERE id = ?", (village_id,)).fetchone()
            name = r["name"] if r else None
        except Exception:  # pragma: no cover
            pass
        return {"kind": "council", "village_id": village_id, "village_name": name}
    return {"kind": "mentors", "village_id": village_id, "village_name": None}


def state(conn, user_id) -> dict:
    """What the Birth date and time form shows (website and phone app)."""
    ensure_tables(conn)
    user = conn.execute("SELECT dob, tob, birth_time_known FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        raise LookupError("Not found")
    known = bool(user["birth_time_known"])
    used = free_changes_used(conn, user_id)
    pending = pending_ticket(conn, user_id)
    out = {
        "dob": user["dob"],
        "tob": (user["tob"] or "")[:5] if known else None,
        "birth_time_known": known,
        "free_time_change_left": used < FREE_TIME_CHANGES,
        "reviewer": reviewer(conn, user_id),
        "pending": None,
    }
    if pending:
        fields = json.loads(pending["fields_json"] or "{}")
        out["pending"] = {
            "ref": pending["ref"] or ref_for(pending["id"]),
            "dob": fields.get("dob"),
            "tob": (fields.get("tob") or "")[:5] or None,
            "reason": pending["reason"],
            "created_at": pending["created_at"],
            "notes": notes_for(conn, pending["id"]),
            "proof": identity_core.attachments_for(conn, pending["id"]),
            "proof_asked": any(n["kind"] == "ask_proof" for n in notes_for(conn, pending["id"])),
        }
    return out


def classify(user, new_dob, new_tob, used) -> str:
    """One of: 'nothing', 'add_time', 'free_time_change', 'needs_approval'."""
    known = bool(user["birth_time_known"])
    date_changes = new_dob is not None and new_dob != user["dob"]
    time_changes = new_tob is not None and (not known or not _same_time(new_tob, user["tob"]))
    if not date_changes and not time_changes:
        return "nothing"
    if date_changes:
        return "needs_approval"
    if not known:
        return "add_time"
    return "free_time_change" if used < FREE_TIME_CHANGES else "needs_approval"


def preview(conn, user_id, submitted: dict) -> dict:
    """What saving `submitted` would do, without saving -- the form asks for this before the
    member confirms, so the warning about the one free change is shown first."""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    new_dob, new_tob = _read(submitted)
    return {"outcome": classify(user, new_dob, new_tob, free_changes_used(conn, user_id)),
            "reviewer": reviewer(conn, user_id)}


def _read(submitted):
    new_dob = submitted.get("dob")
    new_tob = submitted.get("tob")
    new_dob = parse_date(new_dob).isoformat() if str(new_dob or "").strip() else None
    new_tob = parse_time(new_tob) if str(new_tob or "").strip() else None
    return new_dob, new_tob


def log(conn, user_id, action, old_dob, new_dob, old_tob, new_tob, old_known, request_id=None, decided_by=None):
    ensure_tables(conn)
    conn.execute(
        """INSERT INTO birth_detail_log (user_id, action, old_dob, new_dob, old_tob, new_tob, old_time_known,
                                         request_id, decided_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, action, old_dob, new_dob, old_tob, new_tob, int(bool(old_known)), request_id, decided_by),
    )


def save(conn, user_id, submitted: dict, recompute, cycle_id=None) -> dict:
    """Applies the rule in the module docstring. `recompute(conn, user_id)` rebuilds the zodiac,
    Kundali and elemental balance (app._recompute_profile). `submitted` may hold dob, tob, reason
    and confirm_free (the member saw the "one free change" warning; required for that outcome).

    Returns {'outcome': ..., 'ref': 'PC-000123' | None, 'state': state(...)}."""
    ensure_tables(conn)
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        raise LookupError("Not found")
    new_dob, new_tob = _read(submitted)
    if new_dob is None and new_tob is None:
        raise BirthChangeError("Nothing to change")
    used = free_changes_used(conn, user_id)
    outcome = classify(user, new_dob, new_tob, used)
    if outcome == "nothing":
        raise BirthChangeError("Nothing to change")
    pending = pending_ticket(conn, user_id)
    if pending:
        raise BirthChangeError(
            "A change of your birth details is already waiting for approval ("
            + (pending["ref"] or ref_for(pending["id"])) + "). Cancel it first to ask for a different one.")
    reason = re.sub(r"\s+", " ", str(submitted.get("reason") or "")).strip()[:500]
    old_known = bool(user["birth_time_known"])

    if outcome in ("add_time", "free_time_change"):
        if outcome == "free_time_change" and not submitted.get("confirm_free"):
            raise BirthChangeError("This is your one free change of birth time. Confirm to save it.")
        conn.execute("UPDATE users SET tob = ?, birth_time_known = 1 WHERE id = ?", (new_tob, user_id))
        log(conn, user_id, "time_added" if outcome == "add_time" else "time_changed_free",
            user["dob"], user["dob"], user["tob"] if old_known else None, new_tob, old_known)
        conn.commit()
        recompute(conn, user_id)
        return {"outcome": outcome, "ref": None, "request_id": None, "state": state(conn, user_id)}

    # needs_approval
    if not reason:
        raise BirthChangeError("Tell the council why your birth details should change")
    fields, olds = {}, {}
    if new_dob is not None and new_dob != user["dob"]:
        fields["dob"], olds["dob"] = new_dob, user["dob"]
    if new_tob is not None and (not old_known or not _same_time(new_tob, user["tob"])):
        fields["tob"], olds["tob"] = new_tob, (user["tob"] if old_known else None)
    request_id = identity_core.submit_request(conn, user_id, REQUEST_TYPE, fields, reason, cycle_id)
    ref = ref_for(request_id)
    conn.execute("UPDATE profile_change_requests SET ref = ?, old_values_json = ? WHERE id = ?",
                 (ref, json.dumps(olds), request_id))
    conn.commit()
    _mail(conn, user_id, f"{ref}: your birth details request is waiting",
          f"Your request to change your birth details ({_what(fields)}) is ticket {ref}. "
          f"It is waiting for {'your village council' if reviewer(conn, user_id)['kind'] == 'council' else 'a Qumanity Mentor'}. "
          "Keep your birth certificate or another proof ready: you may be asked to upload it to the request "
          "(Dashboard > Identity > Birth date and time). Your current details stay in use until it is decided.")
    return {"outcome": outcome, "ref": ref, "request_id": request_id, "state": state(conn, user_id)}


def cancel_pending(conn, user_id) -> bool:
    pending = pending_ticket(conn, user_id)
    if not pending:
        return False
    conn.execute(
        "UPDATE profile_change_requests SET status = 'cancelled', decided_by = ?, decided_at = CURRENT_TIMESTAMP WHERE id = ?",
        (user_id, pending["id"]),
    )
    conn.commit()
    return True


def stale_fields(conn, ticket) -> list:
    """Birth fields whose saved value moved since the member asked (the approval would overwrite
    something newer)."""
    if not ticket["old_values_json"]:
        return []
    olds = json.loads(ticket["old_values_json"] or "{}")
    user = conn.execute("SELECT dob, tob, birth_time_known FROM users WHERE id = ?", (ticket["user_id"],)).fetchone()
    out = []
    if "dob" in olds and user["dob"] != olds["dob"]:
        out.append("dob")
    if "tob" in olds:
        was = olds["tob"]
        now_known = bool(user["birth_time_known"])
        if (was is None) != (not now_known) or (was is not None and not _same_time(was, user["tob"])):
            out.append("tob")
    return out


def effects(conn, ticket) -> dict | None:
    """What approving would move, for the approver: sun sign (sets which council cycle the member
    votes and stands in) and whether the member is a sitting council head or a candidate now."""
    import zodiac_core
    fields = json.loads(ticket["fields_json"] or "{}")
    if "dob" not in fields:
        return None
    z = conn.execute("SELECT sun_sign FROM user_zodiac WHERE user_id = ?", (ticket["user_id"],)).fetchone()
    old_sign = z["sun_sign"] if z else None
    try:
        new_sign = zodiac_core.get_zodiac_sign(dt.date.fromisoformat(fields["dob"]))["sign"]
    except Exception:
        new_sign = None
    today = dt.date.today().isoformat()
    head = False
    try:
        head = conn.execute(
            """SELECT 1 FROM village_council WHERE leadership_start <= ? AND leadership_end >= ?
                 AND (male_head_user_id = ? OR female_head_user_id = ?) LIMIT 1""",
            (today, today, ticket["user_id"], ticket["user_id"]),
        ).fetchone() is not None
    except Exception:  # pragma: no cover
        pass
    return {"old_sun_sign": old_sign, "new_sun_sign": new_sign,
            "sign_changes": bool(old_sign and new_sign and old_sign != new_sign), "sitting_head": head}


def _what(fields) -> str:
    parts = []
    if fields.get("dob"):
        parts.append("date " + fields["dob"])
    if fields.get("tob"):
        parts.append("time " + str(fields["tob"])[:5])
    return ", ".join(parts)


def _mail(conn, user_id, subject, body) -> None:
    """Q-Mail to the member; a missing mail never blocks the change itself."""
    try:
        import qmail_core
        qmail_core.send_system_message(conn, user_id, subject, body)
    except Exception as e:  # pragma: no cover
        print(f"[birth_change] Q-Mail to user_id={user_id} failed: {e}")


def notes_for(conn, request_id) -> list:
    ensure_tables(conn)
    rows = conn.execute(
        """SELECT n.id, n.side, n.kind, n.body, n.created_at, u.name AS author
           FROM birth_change_notes n LEFT JOIN users u ON u.id = n.author_user_id
           WHERE n.request_id = ? ORDER BY n.id""", (request_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d["side"] == "staff":
            d["author"] = None          # the member sees "Reviewer", never which head wrote it
        out.append(d)
    return out


def notes_for_staff(conn, request_id) -> list:
    ensure_tables(conn)
    return [dict(r) for r in conn.execute(
        """SELECT n.id, n.side, n.kind, n.body, n.created_at, u.name AS author
           FROM birth_change_notes n LEFT JOIN users u ON u.id = n.author_user_id
           WHERE n.request_id = ? ORDER BY n.id""", (request_id,))]


def add_note(conn, ticket, author_user_id, side, body, kind="note") -> None:
    """A message on a waiting birth change. A staff note also goes to the member's Q-Mail."""
    ensure_tables(conn)
    body = re.sub(r"\s+", " ", str(body or "")).strip()[:1000]
    if kind == "ask_proof" and not body:
        body = ("Please upload your birth certificate or another document that shows your date of birth "
                "(and your birth time, if it is written there).")
    if not body:
        raise BirthChangeError("Write a message first")
    if ticket["status"] != "pending":
        raise BirthChangeError("This request is already closed")
    conn.execute("INSERT INTO birth_change_notes (request_id, author_user_id, side, kind, body) VALUES (?, ?, ?, ?, ?)",
                 (ticket["id"], author_user_id, side, kind, body))
    conn.commit()
    if side == "staff":
        ref = ticket["ref"] or ref_for(ticket["id"])
        _mail(conn, ticket["user_id"], f"{ref}: message about your birth details request",
              body + " -- Reply or upload proof at Dashboard > Identity > Birth date and time.")


def add_proof(conn, user_id, filename, content_type, data: bytes) -> dict:
    """The member uploads a proof document to their waiting request."""
    pending = pending_ticket(conn, user_id)
    if not pending:
        raise BirthChangeError("No change is waiting for approval")
    identity_core.save_attachment(conn, pending["id"], user_id, filename or "proof", content_type or "", data)
    conn.execute("INSERT INTO birth_change_notes (request_id, author_user_id, side, kind, body) VALUES (?, ?, 'member', 'proof_added', ?)",
                 (pending["id"], user_id, "Proof uploaded: " + (filename or "proof")[:120]))
    conn.commit()
    return state(conn, user_id)


def final_fields(ticket, proof_dob=None, proof_tob=None) -> dict:
    """The values an approval writes. The reviewer may set the date from the proof; a time from
    the proof wins when the document shows one, else the time the member asked for stays (or the
    saved time, when they asked for none)."""
    fields = json.loads(ticket["fields_json"] or "{}")
    if str(proof_dob or "").strip():
        fields["dob"] = parse_date(proof_dob).isoformat()
    if str(proof_tob or "").strip():
        fields["tob"] = parse_time(proof_tob)
    return fields


def closing_mail(conn, ticket, approved: bool, fields: dict, note=None) -> None:
    ref = ticket["ref"] or ref_for(ticket["id"])
    if approved:
        body = f"Your birth details request {ref} was approved. Saved: {_what(fields)}."
    else:
        body = f"Your birth details request {ref} was not approved. Your birth details stay as they were."
    if note:
        body += " Note from the reviewer: " + note
    _mail(conn, ticket["user_id"], f"{ref}: {'approved' if approved else 'not approved'}", body)
