"""Possible duplicate accounts: flag, review, decide (2026-12-24, owner rule "one person = one
account"; plan in the "Grievance, community rules and duplicate-account plan" doc).

Nothing here ever deletes, merges or blocks an account by itself, and registration is never
refused. The computer only puts a pair of accounts in front of people:

  1. scan_user() compares one account with every other live, non-demo account. A pair is flagged
     only when the NAME and the DATE OF BIRTH both match and at least one more signal matches
     (time of birth within 15 minutes, same birth or present village, same phone or email, or
     any extra signal a provider in SIGNAL_PROVIDERS adds). Two or more extra signals = "strong".
  2. The village council of either person (village council heads) or a Mentor sees the pair in
     the Back Office "Possible duplicates" queue. Reviewers see names, Public IDs, villages, birth
     years and WHICH signals matched -- never the phone number, email or any device value.
  3. council_decide(): "different" closes the pair (cleared); "same" sends it to a Mentor.
  4. mentor_resolve(): after the Mentor has spoken to the member, the account the member keeps
     stays and the other is retired with is_removed = 1 (the existing sign-in block); its public
     records stay. Nothing is merged in this first version.

Names: lower case, dots/punctuation removed, common titles dropped (Shri, Smt, Dr ...). The first
name and the family name (last word) are compared separately, so twins with different first names
("Ram Kumar" / "Shyam Kumar") are not flagged; a small spelling slip ("Ravi" / "Rabi") is. Two
people with a common name in one village are not flagged unless their birth dates match too.
Dates of birth match when equal, or when day and month are swapped (a common typing slip).

A cleared pair is never flagged again unless a new signal appears. When both people already hold
an in-person council stamp (users.verification_status = 'verified'), the flag is low priority.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata

STATUSES = ("open", "cleared", "same_person", "resolved")
TITLES = {"shri", "shree", "sri", "smt", "shrimati", "srimati", "kumari", "km", "kum", "dr", "mr", "mrs", "ms",
          "miss", "late", "sh", "mx"}
SIGNAL_PROVIDERS = []  # optional extra signals: fn(conn, user_row, other_row) -> list of signal names


def _now() -> str:
    return dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def ref(flag_id) -> str:
    return f"DU-{int(flag_id):06d}"


def ensure_tables(conn) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS duplicate_flags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_low INTEGER NOT NULL,          -- the pair, lower user id first
            user_high INTEGER NOT NULL,
            strength TEXT NOT NULL,             -- possible | strong
            low_priority INTEGER NOT NULL DEFAULT 0,  -- both already council-stamped
            signals_json TEXT NOT NULL,         -- which signals matched, names only, never values
            village_low TEXT,                   -- present village of each person (council scope)
            village_high TEXT,
            status TEXT NOT NULL DEFAULT 'open',  -- open | cleared | same_person | resolved
            council_by INTEGER, council_at TEXT, council_note TEXT,
            mentor_by INTEGER, mentor_at TEXT, mentor_note TEXT,
            kept_user_id INTEGER, retired_user_id INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (user_low, user_high)
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_duplicate_flags_status ON duplicate_flags (status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_users_dob ON users (dob)")


# ---- matching ----

def name_parts(name):
    text = unicodedata.normalize("NFKC", f"{name or ''}").lower()
    text = re.sub(r"[^\w\s]", " ", text)
    words = [w for w in text.split() if w and w not in TITLES]
    if not words:
        return "", "", ""
    return " ".join(words), words[0], words[-1] if len(words) > 1 else ""


def _distance(a, b, limit=3) -> int:
    if a == b:
        return 0
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def names_match(a_name, b_name) -> bool:
    full_a, first_a, last_a = name_parts(a_name)
    full_b, first_b, last_b = name_parts(b_name)
    if not full_a or not full_b:
        return False
    if full_a == full_b:
        return True
    first_ok = _distance(first_a, first_b) <= (1 if max(len(first_a), len(first_b)) < 7 else 2)
    if not first_ok:
        return False
    if not last_a or not last_b:
        return True  # one side gave a single name: the first name decides
    return _distance(last_a, last_b) <= 2


def _swapped(dob):
    try:
        d = dt.date.fromisoformat(str(dob)[:10])
        if d.day > 12 or d.day == d.month:
            return None
        return dt.date(d.year, d.day, d.month).isoformat()
    except ValueError:
        return None


def _minutes(tob):
    try:
        h, m = str(tob).split(":")[:2]
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None


def _phone(v):
    digits = re.sub(r"\D", "", v or "")
    return digits[-10:] if len(digits) >= 10 else digits


def _village(loc_json, key="village"):
    try:
        return ((json.loads(loc_json or "{}") or {}).get(key) or {}).get("id")
    except (TypeError, ValueError):
        return None


def signals_for(conn, u, o) -> list:
    """The extra signals (beyond name + date of birth) two accounts share. Names only."""
    out = []
    if u["birth_time_known"] and o["birth_time_known"]:
        a, b = _minutes(u["tob"]), _minutes(o["tob"])
        if a is not None and b is not None and abs(a - b) <= 15:
            out.append("time_of_birth")
    villages_u = {_village(u["present_location_json"]), _village(u["birth_location_json"])} - {None}
    villages_o = {_village(o["present_location_json"]), _village(o["birth_location_json"])} - {None}
    if villages_u & villages_o:
        out.append("village")
    if (u["email"] and o["email"] and u["email"].strip().lower() == o["email"].strip().lower()) or \
            (_phone(u["phone"]) and _phone(u["phone"]) == _phone(o["phone"])):
        out.append("phone_or_email")
    for provider in SIGNAL_PROVIDERS:
        for s in provider(conn, u, o) or []:
            if s not in out:
                out.append(s)
    return out


_COLS = ("id, name, dob, tob, birth_time_known, email, phone, present_location_json, birth_location_json, "
         "verification_status")


def _user(conn, user_id):
    return conn.execute(f"SELECT {_COLS} FROM users WHERE id = ?", (user_id,)).fetchone()


def scan_user(conn, user_id, *, commit=True) -> list:
    """Flags every likely duplicate of one account. Returns the flag ids opened or re-opened."""
    ensure_tables(conn)
    u = conn.execute(f"SELECT {_COLS} FROM users WHERE id = ? AND is_removed = 0 AND is_demo = 0", (user_id,)).fetchone()
    if not u or not u["dob"]:
        return []
    dobs = [str(u["dob"])[:10]] + ([s] if (s := _swapped(u["dob"])) else [])
    rows = conn.execute(
        f"SELECT {_COLS} FROM users WHERE id != ? AND is_removed = 0 AND is_demo = 0 "
        f"AND substr(dob, 1, 10) IN ({','.join('?' * len(dobs))})", (user_id, *dobs)).fetchall()
    opened = []
    now = _now()
    for o in rows:
        if not names_match(u["name"], o["name"]):
            continue
        signals = signals_for(conn, u, o)
        if not signals:
            continue
        low, high = (u, o) if u["id"] < o["id"] else (o, u)
        strength = "strong" if len(signals) >= 2 else "possible"
        low_priority = int(u["verification_status"] == "verified" and o["verification_status"] == "verified")
        sig = json.dumps(["name", "date_of_birth"] + signals)
        old = conn.execute("SELECT * FROM duplicate_flags WHERE user_low = ? AND user_high = ?",
                           (low["id"], high["id"])).fetchone()
        if old is None:
            cur = conn.execute(
                """INSERT INTO duplicate_flags (user_low, user_high, strength, low_priority, signals_json,
                       village_low, village_high, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)""",
                (low["id"], high["id"], strength, low_priority, sig, _village(low["present_location_json"]),
                 _village(high["present_location_json"]), now, now))
            opened.append(cur.lastrowid)
        elif old["status"] == "cleared" and set(json.loads(sig)) - set(json.loads(old["signals_json"])):
            # A cleared pair comes back only when a new signal appears.
            conn.execute(
                """UPDATE duplicate_flags SET status = 'open', strength = ?, low_priority = ?, signals_json = ?,
                       village_low = ?, village_high = ?, updated_at = ? WHERE id = ?""",
                (strength, low_priority, sig, _village(low["present_location_json"]),
                 _village(high["present_location_json"]), now, old["id"]))
            opened.append(old["id"])
        elif old["status"] == "open":
            conn.execute("UPDATE duplicate_flags SET strength = ?, low_priority = ?, signals_json = ?, updated_at = ? WHERE id = ?",
                         (strength, low_priority, sig, now, old["id"]))
    if commit:
        conn.commit()
    return opened


def scan_all(conn, *, apply=False) -> dict:
    """One pass over every live account (switch-on report). apply=False rolls everything back."""
    ensure_tables(conn)
    before = conn.execute("SELECT COUNT(*) FROM duplicate_flags").fetchone()[0]
    ids = [r[0] for r in conn.execute("SELECT id FROM users WHERE is_removed = 0 AND is_demo = 0 ORDER BY id")]
    opened = set()
    for uid in ids:
        opened.update(scan_user(conn, uid, commit=False))
    rows = conn.execute("SELECT strength, low_priority FROM duplicate_flags WHERE status = 'open'").fetchall()
    report = {"accounts_checked": len(ids), "flags_opened": len(opened), "flags_before": before,
              "open_strong": sum(1 for r in rows if r["strength"] == "strong"),
              "open_possible": sum(1 for r in rows if r["strength"] == "possible"),
              "open_low_priority": sum(1 for r in rows if r["low_priority"])}
    if apply:
        conn.commit()
    else:
        conn.rollback()
    return report


# ---- review ----

def _can_review(viewer, flag) -> bool:
    return bool(viewer["mentor"]) or bool({flag["village_low"], flag["village_high"]} & set(viewer["village_heads"]))


def open_flags(conn, viewer) -> list:
    """Open and same-person pairs this viewer may review: Mentors all, council heads their village."""
    ensure_tables(conn)
    rows = conn.execute(
        """SELECT f.*, a.name AS name_low, b.name AS name_high FROM duplicate_flags f
           JOIN users a ON a.id = f.user_low JOIN users b ON b.id = f.user_high
           WHERE (f.status = 'same_person' OR (f.status = 'open' AND a.is_removed = 0 AND b.is_removed = 0))
           ORDER BY f.low_priority, CASE f.strength WHEN 'strong' THEN 0 ELSE 1 END, f.created_at""").fetchall()
    return [dict(r) for r in rows if _can_review(viewer, r)]


def _person(conn, user_id):
    r = conn.execute(
        """SELECT id, name, gender, dob, public_id_12, present_location_json, verification_status, is_removed, created_at
           FROM users WHERE id = ?""", (user_id,)).fetchone()
    if not r:
        return None
    try:
        village = (json.loads(r["present_location_json"] or "{}") or {}).get("village") or {}
    except (TypeError, ValueError):
        village = {}
    return {"user_id": r["id"], "name": r["name"], "gender": r["gender"], "birth_year": str(r["dob"] or "")[:4],
            "public_id_12": r["public_id_12"], "village_id": village.get("id"), "village_name": village.get("name"),
            "stamped": r["verification_status"] == "verified", "retired": bool(r["is_removed"]),
            "joined": r["created_at"]}


def get_flag(conn, flag_id, viewer) -> dict:
    ensure_tables(conn)
    f = conn.execute("SELECT * FROM duplicate_flags WHERE id = ?", (flag_id,)).fetchone()
    if not f or not _can_review(viewer, f):
        raise LookupError("Flag not found")
    out = dict(f)
    out["ref"] = ref(f["id"])
    out["signals"] = json.loads(f["signals_json"])
    out.pop("signals_json")
    out["people"] = [_person(conn, f["user_low"]), _person(conn, f["user_high"])]
    out["can_resolve"] = bool(viewer["mentor"]) and f["status"] == "same_person"
    return out


def council_decide(conn, flag_id, viewer, decision, note=None) -> dict:
    """Council head of either village, or a Mentor: 'different' (cleared) or 'same' (to a Mentor)."""
    f = get_flag(conn, flag_id, viewer)
    if f["status"] != "open":
        raise ValueError("This pair has already been decided")
    note = (note or "").strip()[:1000] or None
    if decision == "different":
        status = "cleared"
    elif decision == "same":
        if not note:
            raise ValueError("Say why you think they are the same person")
        status = "same_person"
    else:
        raise ValueError("Choose Different people or Same person")
    conn.execute("UPDATE duplicate_flags SET status = ?, council_by = ?, council_at = ?, council_note = ?, updated_at = ? WHERE id = ?",
                 (status, viewer["user_id"], _now(), note, _now(), flag_id))
    conn.commit()
    return {"ref": f["ref"], "status": status, "note": note}


def mentor_resolve(conn, flag_id, viewer, keep_user_id, note) -> dict:
    """Mentor, after speaking to the member: keep one account, retire the other (is_removed = 1)."""
    if not viewer["mentor"]:
        raise PermissionError("Mentors only")
    f = get_flag(conn, flag_id, viewer)
    if f["status"] != "same_person":
        raise ValueError("A council must first say these are the same person")
    try:
        keep = int(keep_user_id)
    except (TypeError, ValueError):
        raise ValueError("Choose the account the member keeps") from None
    if keep not in (f["user_low"], f["user_high"]):
        raise ValueError("Choose the account the member keeps")
    note = (note or "").strip()[:1000]
    if not note:
        raise ValueError("Write what the member said")
    retire = f["user_high"] if keep == f["user_low"] else f["user_low"]
    conn.execute("UPDATE users SET is_removed = 1 WHERE id = ?", (retire,))
    conn.execute(
        """UPDATE duplicate_flags SET status = 'resolved', mentor_by = ?, mentor_at = ?, mentor_note = ?,
               kept_user_id = ?, retired_user_id = ?, updated_at = ? WHERE id = ?""",
        (viewer["user_id"], _now(), note, keep, retire, _now(), flag_id))
    conn.commit()
    return {"ref": f["ref"], "status": "resolved", "kept_user_id": keep, "retired_user_id": retire, "note": note}


def mentor_send_back(conn, flag_id, viewer, note) -> dict:
    """Mentor finds they are different people after all: close as cleared."""
    if not viewer["mentor"]:
        raise PermissionError("Mentors only")
    f = get_flag(conn, flag_id, viewer)
    if f["status"] != "same_person":
        raise ValueError("Only a pair marked Same person can be cleared here")
    note = (note or "").strip()[:1000] or None
    conn.execute("UPDATE duplicate_flags SET status = 'cleared', mentor_by = ?, mentor_at = ?, mentor_note = ?, updated_at = ? WHERE id = ?",
                 (viewer["user_id"], _now(), note, _now(), flag_id))
    conn.commit()
    return {"ref": f["ref"], "status": "cleared", "note": note}
