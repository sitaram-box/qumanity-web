"""Staff actions on a visited board (2026-12-04, Search plan step 5, owner decisions #8 and #9).

A Mentor anywhere, a Manager inside their area, and a council member inside their council's area
(only during their own sign's month) may, from /explore/<Location ID>: return a post to its
author, hide a comment, publish an official notice and message the place's council. Every action
is written to staff_actions. Agents and plain members get none of it, and none of these routes
can post or vote as a member.

Standalone script like the other tests here. Run with: python3 tests/test_explore_staff.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import app as appmod  # noqa: E402
import board_core  # noqa: E402
import db as dbmod  # noqa: E402
import explore_core  # noqa: E402
import search_core  # noqa: E402
import zodiac_core  # noqa: E402

VILLAGES = [
    ("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"),
    ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25"),
    ("ES.OR.D.1.1", "ES.OR.D.1", "Puri"),
]
_seed = dbmod.get_db()
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", VILLAGES)
_seed.commit()
search_core.ensure_index(_seed, force=True, background=False)
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()

VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
VILLAGE_B = dict(VILLAGE_A, village={"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"})
ODISHA = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/ES", "name": "East State"}, "state": {"id": "ES.OR", "name": "Odisha"},
    "district": {"id": "ES.OR.D", "name": "Puri"}, "tehsil": {"id": "ES.OR.D.1", "name": "Puri"},
    "village": {"id": "ES.OR.D.1.1", "name": "Puri"},
}
VB = "CS.DL.3.4.1B"
_n = [0]


def register(name_prefix, present, gender="female"):
    _n[0] += 1
    birth = {k: present[k] for k in ("continent", "country", "zone", "state")}
    res = client.post("/api/auth/register", json={
        "name": f"{name_prefix} {_n[0]}", "gender": gender, "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": present, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def login(reg):
    client.get("/logout")
    res = client.post("/login", json={"private_id": reg["private_code"], "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")


def raw(sql, params=()):
    conn = dbmod.get_db()
    row = conn.execute(sql, params).fetchone()
    conn.close()
    return row


def raw_all(sql, params=()):
    conn = dbmod.get_db()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return rows


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


def uid(reg):
    return raw("SELECT id FROM users WHERE private_id_9digit = ?", (reg["private_code"],))[0]


def add_post(author_id, level, group_id, content, status="active"):
    now = dt.datetime.now(dt.timezone.utc)
    end = now + (dt.timedelta(days=3) if status == "active" else dt.timedelta(days=-1))
    return raw_exec(
        """INSERT INTO board_posts (author_id, level, group_id, group_name, content, title, status, score,
               voting_start, voting_end, chain_json, created_at, post_kind, is_test, is_demo_post)
           VALUES (?, ?, ?, ?, ?, NULL, ?, 0, ?, ?, '[]', ?, 'member', 0, 0)""",
        (author_id, level, group_id, group_id, content, status, now.isoformat(), end.isoformat(), now.isoformat()),
    )


def explore(location_id=VB):
    res = client.get("/api/explore/" + location_id)
    return res.status_code, res.get_json()


def act(path, payload, location_id=VB):
    res = client.post(f"/api/explore/{location_id}/{path}", json=payload)
    return res.status_code, res.get_json() or {}


def staff_rows(action=None):
    q = "SELECT * FROM staff_actions" + (" WHERE action = ?" if action else "") + " ORDER BY id"
    return raw_all(q, (action,) if action else ())


today = dt.date.today()
current_sign = zodiac_core.ZODIAC_RANGES[0]["sign"]
for z in zodiac_core.ZODIAC_RANGES:
    sm, sd = (int(x) for x in z["start"].split("-"))
    em, ed = (int(x) for x in z["end"].split("-"))
    md = (today.month, today.day)
    if ((sm, sd) <= (em, ed) and (sm, sd) <= md <= (em, ed)) or ((sm, sd) > (em, ed) and (md >= (sm, sd) or md <= (em, ed))):
        current_sign = z["sign"]
other_sign = next(z["sign"] for z in zodiac_core.ZODIAC_RANGES
                  if z["sign"] != current_sign and abs(int(z["start"][:2]) - today.month) >= 3)

author = register("Author", VILLAGE_B)
commenter = register("Commenter", VILLAGE_B)
mentor = register("Mentor", ODISHA)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
manager = register("Manager", VILLAGE_A)
far_manager = register("FarManager", VILLAGE_A)
head = register("Head", VILLAGE_B, gender="male")
agent = register("Agent", VILLAGE_A)
member = register("Member", VILLAGE_A)

conn = dbmod.get_db()
board_core.ensure_tables(conn)
board_core.ensure_sub_tables(conn)
import staff_core  # noqa: E402
staff_core.ensure_tables(conn)
conn.close()

# Manager of the whole Delhi district; another Manager of Odisha only.
for who, loc, level, name in ((manager, "CS.DL.3", "district", "North West Delhi"), (far_manager, "ES.OR", "state", "Odisha")):
    raw_exec("INSERT INTO staff_roles (user_id, role, location_id, location_level, location_name, granted_by, granted_at) "
             "VALUES (?, 'manager', ?, ?, ?, ?, ?)", (uid(who), loc, level, name, uid(mentor), dt.datetime.now().isoformat()))
# Village B's council: Head is its Nayak this term.
raw_exec(
    "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, "
    "nomination_end, voting_start, voting_end, status) VALUES (99, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
    (VB, (today - dt.timedelta(days=60)).isoformat(), (today - dt.timedelta(days=50)).isoformat(),
     (today - dt.timedelta(days=45)).isoformat(), (today - dt.timedelta(days=35)).isoformat()),
)
raw_exec(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
    "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, NULL, 99, ?, ?)",
    (VB, uid(head), (today - dt.timedelta(days=5)).isoformat(), (today + dt.timedelta(days=20)).isoformat()),
)
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)", (uid(agent), VB))

p_live = add_post(uid(author), "village", VB, "Fix the street lights")
p_frozen = add_post(uid(author), "village", VB, "Plant trees", status="freeze")
p_other = add_post(uid(author), "tehsil", "CS.DL.3.4", "A tehsil post")
c1 = raw_exec("INSERT INTO board_comments (post_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
              (p_frozen, uid(commenter), "Rude words here", dt.datetime.now(dt.timezone.utc).isoformat()))
c2 = raw_exec("INSERT INTO board_comments (post_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
              (p_frozen, uid(commenter), "Count me in", dt.datetime.now(dt.timezone.utc).isoformat()))


print("Who gets staff tools")
login(member)
_, d = explore()
check("a plain member gets no staff block", d["staff"] is None)
code, j = act("notice", {"body": "Hello everyone here"})
check("a plain member cannot publish a notice (403)", code == 403)

login(agent)
_, d = explore()
check("an Agent sees why they cannot act, not the tools", d["staff"] and d["staff"]["can_act"] is False and d["staff"]["reason"])
for path, payload in (("moderate/post", {"post_id": p_live, "reason": "Off topic post"}),
                      ("moderate/comment", {"comment_id": c1, "reason": "Rude language"}),
                      ("notice", {"body": "Hello everyone here"}),
                      ("message-council", {"body": "Hello council members"})):
    check(f"an Agent is refused {path} (403)", act(path, payload)[0] == 403)

login(far_manager)
_, d = explore()
check("a Manager outside their area is told so", d["staff"]["can_act"] is False and "outside the area" in d["staff"]["reason"])
check("... and refused (403)", act("notice", {"body": "Hello everyone here"})[0] == 403)

login(manager)
_, d = explore()
check("a Manager inside their area can act, as Manager", d["staff"]["can_act"] and d["staff"]["role_label"] == "Manager")
check("the Message Council box names the Nayak", any(h["title"] == "Nayak" and h["name"].startswith("Head") for h in d["staff"]["council"]))
check("a Manager cannot act on Earth (Mentor only)", explore("EARTH")[1]["staff"]["can_act"] is False)

login(mentor)
_, d = explore("EARTH")
check("a Mentor can act anywhere, Earth included", d["staff"]["can_act"] and d["staff"]["role"] == "mentor")

print("Council: only in their own sign's month")
raw_exec("UPDATE user_zodiac SET sun_sign = ? WHERE user_id = ?", (other_sign, uid(head)))
login(head)
_, d = explore()
check("a council member outside their sign month cannot act", d["staff"]["can_act"] is False and d["staff"]["role"] == "council")
check("... and is told when it opens (a future date)", d["staff"]["opens"] and d["staff"]["opens"] > today.isoformat())
check("... and refused (403)", act("notice", {"body": "Hello everyone here"})[0] == 403)
raw_exec("UPDATE user_zodiac SET sun_sign = ? WHERE user_id = ?", (current_sign, uid(head)))
_, d = explore()
check("in their sign month the council member can act", d["staff"]["can_act"] and d["staff"]["role"] == "council")
_, d = explore("ES.OR.D.1.1")
check("... but not outside their council's area", d["staff"]["can_act"] is False)

print("Return a post to its author")
login(manager)
check("a reason under 5 characters is refused", act("moderate/post", {"post_id": p_live, "reason": "no"})[0] == 400)
check("a post on another board is refused (404)", act("moderate/post", {"post_id": p_other, "reason": "Off topic post"})[0] == 404)
code, _ = act("moderate/post", {"post_id": p_live, "reason": "Off topic for this village"})
check("a Manager returns the post (200)", code == 200)
_, d = explore()
check("the post has left the board", all(p["id"] != p_live for p in d["board"]["posts"]))
check("returning it twice is refused", act("moderate/post", {"post_id": p_live, "reason": "Off topic again"})[0] == 400)
row = raw("SELECT status, moderated_by, moderation_reason FROM board_posts WHERE id = ?", (p_live,))
check("board_posts records who and why", row["status"] == "returned_to_author" and row["moderated_by"] == uid(manager)
      and row["moderation_reason"] == "Off topic for this village")
log = staff_rows("return_post")
check("staff_actions has the return, by the Manager, as manager", len(log) == 1 and log[0]["actor_user_id"] == uid(manager)
      and log[0]["actor_role"] == "manager" and log[0]["target_type"] == "board_post" and log[0]["target_id"] == str(p_live)
      and log[0]["location_id"] == VB and log[0]["note"] == "Off topic for this village")
check("... with the post as it was before", json.loads(log[0]["before_json"])["status"] == "active")
login(author)
removed = client.get("/api/board/removed").get_json()
mine = [r for r in (removed if isinstance(removed, list) else removed.get("posts", [])) if r["id"] == p_live]
check("the author sees it in their returned posts, with the reason", mine and mine[0]["by_staff"] and mine[0]["reason"] == "Off topic for this village")

print("Hide a comment")
login(head)
code, _ = act("moderate/comment", {"comment_id": c1, "reason": "Rude language"})
check("the council member hides a comment (200)", code == 200)
_, d = explore()
frozen = next(p for p in d["board"]["posts"] if p["id"] == p_frozen)
check("the hidden comment is gone, the other stays", [c["text"] for c in frozen["comments"]] == ["Count me in"])
check("hiding it again is refused", act("moderate/comment", {"comment_id": c1, "reason": "Rude language"})[0] == 400)
log = staff_rows("hide_comment")
check("staff_actions has the hide, as council, with the comment text", len(log) == 1 and log[0]["actor_role"] == "council"
      and json.loads(log[0]["before_json"])["text"] == "Rude words here")
check("the text is kept in the database", raw("SELECT text, hidden_by FROM board_comments WHERE id = ?", (c1,))["hidden_by"] == uid(head))
login(author)
board = client.get("/api/board/village").get_json()
own_frozen = next((p for p in board["posts"] if p["id"] == p_frozen), None)
check("residents no longer see it on their own dashboard board", own_frozen and all(c["text"] != "Rude words here" for c in own_frozen["comments"]))

print("Publish an official notice")
login(mentor)
posts_before = raw("SELECT COUNT(*) FROM board_posts")[0]
check("an empty notice is refused", act("notice", {"title": "Hi", "body": "Hey"})[0] == 400)
code, j = act("notice", {"title": "Water supply", "body": "Water will be off on Sunday from 9 to 12."})
check("the Mentor publishes a notice (200)", code == 200 and j.get("id"))
_, d = explore()
check("visitors see it on the explore page", d["notices"] and d["notices"][0]["title"] == "Water supply")
row = raw("SELECT location_id, location_level, author_user_id FROM announcements WHERE id = ?", (j["id"],))
check("it is an announcement for this village", row["location_id"] == VB and row["location_level"] == "village")
log = staff_rows("publish_notice")
check("staff_actions has the notice, as mentor", len(log) == 1 and log[0]["actor_role"] == "mentor" and log[0]["target_id"] == str(j["id"]))
check("publishing a notice adds no board post", raw("SELECT COUNT(*) FROM board_posts")[0] == posts_before)

print("Message the council")
login(manager)
check("a too-short message is refused", act("message-council", {"body": "hi"})[0] == 400)
code, j = act("message-council", {"subject": "Street lights", "body": "Please look at the lights on Main Road."})
check("the Manager messages the council (200)", code == 200 and j.get("id"))
row = raw("SELECT level, location_id, sender_id, subject, status FROM qpunch_queue_messages WHERE id = ?", (j["id"],))
check("it waits in the village's council inbox", row["location_id"] == VB and row["level"] == "village"
      and row["sender_id"] == uid(manager) and row["subject"] == "Street lights" and row["status"] == "open")
log = staff_rows("message_council")
check("staff_actions has the message", len(log) == 1 and log[0]["target_type"] == "council_message" and log[0]["target_id"] == str(j["id"]))

print("Never post or vote as a resident (decision #8)")
login(manager)
p_new = add_post(uid(author), "village", VB, "Another idea")
votes_before = raw("SELECT COUNT(*) FROM board_votes")[0] if raw("SELECT 1 FROM sqlite_master WHERE name='board_votes'") else 0
res = client.post("/api/board/vote", json={"post_id": p_new, "value": 1})
check("the visiting Manager still cannot vote on that board", res.status_code in (400, 403, 404))
res = client.post("/api/board/village/post", json={"content": "Staff post", "group_id": VB})
own_group = raw("SELECT group_id FROM board_posts WHERE content = 'Staff post'")
check("a post from the Manager can only land on their own board, never on the visited one", own_group is None or own_group["group_id"] != VB)
_, d = explore()
check("every member flag is still off for staff", not d["board"]["can_post"] and all(not p["can_vote"] for p in d["board"]["posts"]))
check("only the four staff actions were logged", sorted({r["action"] for r in staff_rows()} - {"open_board"})
      == ["hide_comment", "message_council", "publish_notice", "return_post"])

print("Page")
html = client.get("/explore/" + VB).get_data(as_text=True)
check("the page has the staff bar and the moderation panel", 'id="ex-staff"' in html and 'id="ex-read-mod"' in html)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
