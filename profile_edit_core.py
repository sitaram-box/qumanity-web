"""Edit Profile: add now, change with approval (2026-12-03, owner decisions 1-4).

For each of the four contact fields (name, middle name, email, phone), the server compares what
the member submitted with what is already saved -- the browser's own idea of "new" is never
trusted:

  saved empty  -> a value         : ADD. Saved immediately. A new email/phone is unverified
                                    (users.email_verified_at / phone_verified_at stay NULL).
  saved value  -> the same value  : ignored (no ticket).
  saved value  -> another value   : CHANGE. Queued for a Mentor (global Admin) to approve; the old
                                    value stays live until then.
  saved value  -> empty           : CHANGE too -- clearing a recovery email/phone is risky.

One save can do both: the additions apply, the changes queue (owner decision 2). Every member has
at most one pending change ticket of this kind (profile_change_requests.request_type = 'edit'
with old_values_json set); a second save merges into it and keeps its PC- reference.

Date/time of birth and locations are NOT handled here -- they keep their own flows
(api_dashboard_edit_request's foundational path and identity_core's tickets).
"""
from __future__ import annotations

import json
import re

CONTACT_FIELDS = ("name", "middle_name", "email", "phone")
FIELD_LABELS = {"name": "Name", "middle_name": "Middle name", "email": "Email", "phone": "Phone"}
MAX_LEN = {"name": 120, "middle_name": 60, "email": 200, "phone": 30}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^[+]?[0-9][0-9 \-]{6,19}$")


class ProfileEditError(ValueError):
    """A message safe to show the member as-is."""


def ref_for(request_id) -> str:
    return f"PC-{int(request_id):06d}"


def _clean(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _phone_digits(value) -> str:
    return re.sub(r"\D", "", value or "")


def _same(field, a, b) -> bool:
    a, b = _clean(a), _clean(b)
    if field == "email":
        return a.lower() == b.lower()
    if field == "phone":
        return _phone_digits(a) == _phone_digits(b)
    return a == b


def _phones_match(a, b) -> bool:
    """Same number written two ways: '+91 98765 43210' and '9876543210' match on their last 10
    digits; shorter numbers must match exactly."""
    da, db = _phone_digits(a), _phone_digits(b)
    if not da or not db:
        return False
    if len(da) >= 10 and len(db) >= 10:
        return da[-10:] == db[-10:]
    return da == db


def email_in_use(conn, email, exclude_user_id) -> bool:
    return conn.execute(
        "SELECT 1 FROM users WHERE id != ? AND email IS NOT NULL AND LOWER(TRIM(email)) = ? LIMIT 1",
        (exclude_user_id, _clean(email).lower()),
    ).fetchone() is not None


def phone_in_use(conn, phone, exclude_user_id) -> bool:
    for r in conn.execute(
        "SELECT phone FROM users WHERE id != ? AND phone IS NOT NULL AND TRIM(phone) != ''", (exclude_user_id,)
    ):
        if _phones_match(r["phone"], phone):
            return True
    return False


def validate_value(conn, user_id, field, value) -> None:
    """Raises ProfileEditError for a value that can't be saved or requested. Empty is allowed for
    every field but name (clearing is a change request, see the module docstring)."""
    if len(value) > MAX_LEN[field]:
        raise ProfileEditError(f"{FIELD_LABELS[field]} is too long")
    if not value:
        if field == "name":
            raise ProfileEditError("Name can't be empty")
        return
    if field == "email":
        if not _EMAIL_RE.match(value):
            raise ProfileEditError("Enter a valid email address")
        if email_in_use(conn, value, user_id):
            # Never says whose account -- same rule as every other identity lookup here.
            raise ProfileEditError("That email is already used by another account")
    elif field == "phone":
        if not _PHONE_RE.match(value):
            raise ProfileEditError("Enter a valid phone number, for example +91 98765 43210")
        if phone_in_use(conn, value, user_id):
            raise ProfileEditError("That phone number is already used by another account")


def classify(user_row, submitted: dict):
    """(adds, changes, olds) for the contact fields present in `submitted`. A field missing from
    `submitted` is left alone; a field sent as "" means "clear it"."""
    adds, changes, olds = {}, {}, {}
    for field in CONTACT_FIELDS:
        if field not in submitted:
            continue
        new = _clean(submitted.get(field))
        cur = _clean(user_row[field])
        if _same(field, cur, new):
            continue
        if not cur:
            adds[field] = new
        else:
            changes[field] = new
            olds[field] = cur
    return adds, changes, olds


def pending_ticket(conn, user_id):
    return conn.execute(
        """SELECT * FROM profile_change_requests
           WHERE user_id = ? AND status = 'pending' AND request_type = 'edit' AND old_values_json IS NOT NULL
           ORDER BY id DESC LIMIT 1""",
        (user_id,),
    ).fetchone()


def _apply_adds(conn, user_id, adds) -> None:
    if not adds:
        return
    sets, args = [], []
    for field, value in adds.items():
        sets.append(f"{field} = ?")
        args.append(value)
        if field in ("email", "phone"):
            sets.append(f"{field}_verified_at = NULL")
    args.append(user_id)
    conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", args)


def _queue_changes(conn, user_id, changes, olds, reason, cycle_id) -> str:
    """Merges into the member's one pending ticket if there is one, else opens a new one.
    Stored value for a cleared field is None, so approval writes NULL, not ''."""
    stored = {k: (v or None) for k, v in changes.items()}
    existing = pending_ticket(conn, user_id)
    if existing:
        fields = json.loads(existing["fields_json"] or "{}")
        old_values = json.loads(existing["old_values_json"] or "{}")
        fields.update(stored)
        for k, v in olds.items():
            old_values.setdefault(k, v)
        conn.execute(
            "UPDATE profile_change_requests SET fields_json = ?, old_values_json = ?, reason = ? WHERE id = ?",
            (json.dumps(fields), json.dumps(old_values), reason, existing["id"]),
        )
        return existing["ref"] or ref_for(existing["id"])
    cur = conn.execute(
        """INSERT INTO profile_change_requests (user_id, fields_json, old_values_json, reason, cycle_id, request_type)
           VALUES (?, ?, ?, ?, ?, 'edit')""",
        (user_id, json.dumps(stored), json.dumps(olds), reason, cycle_id),
    )
    ref = ref_for(cur.lastrowid)
    conn.execute("UPDATE profile_change_requests SET ref = ? WHERE id = ?", (ref, cur.lastrowid))
    return ref


def save(conn, user_id, submitted: dict, cycle_id=None) -> dict:
    """The whole add-vs-change save, one transaction. Validates every value before writing
    anything, so a bad email never leaves a half-applied phone behind."""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        raise LookupError("Not found")
    adds, changes, olds = classify(user, submitted)
    if not adds and not changes:
        raise ProfileEditError("Nothing to change")
    for field, value in list(adds.items()) + list(changes.items()):
        validate_value(conn, user_id, field, value)
    reason = _clean(submitted.get("reason"))[:500]
    if changes and not reason:
        raise ProfileEditError("Tell us why you're changing " + ", ".join(FIELD_LABELS[f].lower() for f in changes))
    _apply_adds(conn, user_id, adds)
    ref = _queue_changes(conn, user_id, changes, olds, reason, cycle_id) if changes else None
    conn.commit()
    return {"saved": sorted(adds), "queued": sorted(changes), "ref": ref, "state": state(conn, user_id)}


def state(conn, user_id) -> dict:
    """What the Edit Profile modal (and the phone app) shows: saved values, verified flags, and
    the pending change if there is one."""
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    pending = pending_ticket(conn, user_id)
    out = {
        "values": {f: user[f] or "" for f in CONTACT_FIELDS},
        "verified": {"email": bool(user["email_verified_at"]), "phone": bool(user["phone_verified_at"])},
        "pending": None,
    }
    if pending:
        out["pending"] = {
            "ref": pending["ref"] or ref_for(pending["id"]),
            "fields": json.loads(pending["fields_json"] or "{}"),
            "reason": pending["reason"],
            "created_at": pending["created_at"],
        }
    return out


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
    """Fields whose saved value no longer matches what it was when the member asked -- the
    Mentor must look again before approving (the change would otherwise overwrite something
    newer). Legacy tickets without old_values_json have nothing to compare, so never stale."""
    if not ticket["old_values_json"]:
        return []
    olds = json.loads(ticket["old_values_json"] or "{}")
    user = conn.execute("SELECT * FROM users WHERE id = ?", (ticket["user_id"],)).fetchone()
    return [f for f, old in olds.items() if f in CONTACT_FIELDS and not _same(f, user[f], old)]


def check_approvable(conn, ticket) -> None:
    """Called right before a Mentor's approval is applied. Raises ProfileEditError if the ticket
    is stale or a requested email/phone has since been taken by another account."""
    stale = stale_fields(conn, ticket)
    if stale:
        raise ProfileEditError(
            "The member's " + ", ".join(FIELD_LABELS[f].lower() for f in stale)
            + " changed after this request was made. Reject it and ask them to submit again."
        )
    fields = json.loads(ticket["fields_json"] or "{}")
    for field in ("email", "phone"):
        value = fields.get(field)
        if value:
            try:
                validate_value(conn, ticket["user_id"], field, value)
            except ProfileEditError as e:
                raise ProfileEditError(str(e) + " (checked again at approval)")
