"""Report abusive content + Block a member (launch item P0-2, 2026-12-24; safety_core.py).

Owner decisions L-2 (22 Dec 2026): reports go to a Mentor queue; a block hides the blocked
person's board content and Q-Mail from the blocker; who reported is visible to staff only.

Checks: a block hides the blocked member's board posts, comments and Q-Mail from the blocker only,
quietly (their send still succeeds), drops their message requests, and comes undone on unblock;
reports carry the IT Rules due times, can only be made on things the reporter can see, are not
duplicated, show in the Mentor's Abuse reports queue most urgent first, are closed with an audit
row, and are closed to everyone who isn't a Mentor.

Standalone script like the other tests here. Run with: python3 tests/test_report_block.py
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ.pop("QM_ADMIN_PRIVATE_IDS", None)

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402

_seed = dbmod.get_db()
_seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()

VILLAGE = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
_n = [0]


def register(prefix):
    _n[0] += 1
    birth = {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")}
    res = client.post("/api/auth/register", json={
        "name": f"{prefix} Tester{_n[0]}", "gender": "male", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": VILLAGE, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    client.post("/logout")
    return res.get_json()


def login(u):
    client.post("/logout")
    res = client.post("/login", json={"private_id": u["private_code"], "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")


def raw(sql, params=()):
    conn = dbmod.get_db()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def address(u):
    return raw("SELECT full_address FROM qmail_addresses WHERE user_id = ? AND is_current = 1", (u["user_id"],))["full_address"]


def board_post_ids():
    v = client.get("/api/board/village").get_json()
    return {p["id"] for p in v["posts"]}, v


mentor = register("Mentor")
alice = register("Alice")
bob = register("Bob")
carol = register("Carol")
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]

print("Board: a block hides the blocked member's posts and comments from the blocker only")
login(bob)
res = client.post("/api/board/post", json={"content": "Bob's proposal for the village well", "title": "Well"})
check("Bob can post on the village board", res.status_code == 201)
bob_post = res.get_json()["id"]
# A finished post with a comment by Bob, so the comment filter has something to hide.
raw_exec("UPDATE board_posts SET status = 'freeze' WHERE id = ?", (bob_post,))
login(carol)
res = client.post("/api/board/post", json={"content": "Carol's idea", "title": "Idea"})
carol_post = res.get_json()["id"]
raw_exec("UPDATE board_posts SET status = 'freeze' WHERE id = ?", (carol_post,))
login(bob)
check("Bob can comment on Carol's finished post", client.post("/api/board/comment", json={"post_id": carol_post, "text": "Nice idea"}).status_code in (200, 201))

login(alice)
ids, _ = board_post_ids()
check("before blocking, Alice sees Bob's post", bob_post in ids)
res = client.post("/api/safety/block", json={"user_id": bob["user_id"]})
check("Alice blocks Bob", res.status_code == 200)
check("blocking twice is fine", client.post("/api/safety/block", json={"user_id": bob["user_id"]}).status_code == 200)
check("one block row", raw("SELECT COUNT(*) AS n FROM member_blocks")["n"] == 1)
check("you can't block yourself", client.post("/api/safety/block", json={"user_id": alice["user_id"]}).status_code == 400)
check("blocking an unknown member is 404", client.post("/api/safety/block", json={"user_id": 999999}).status_code == 404)
ids, v = board_post_ids()
check("after blocking, Alice no longer sees Bob's post", bob_post not in ids)
check("Alice still sees Carol's post", carol_post in ids)
carol_view = next(p for p in v["posts"] if p["id"] == carol_post)
check("Bob's comment on Carol's post is hidden from Alice", all(c["user_id"] != bob["user_id"] for c in carol_view["comments"]))
check("opening Bob's post directly is refused for Alice", client.post(f"/api/board/{bob_post}/open", json={}).status_code == 404)
blocks = client.get("/api/safety/blocks").get_json()["blocks"]
check("Alice's block list shows Bob", [b["user_id"] for b in blocks] == [bob["user_id"]])
check("the Your data and safety page opens", client.get("/me/data").status_code == 200)

login(carol)
ids, v = board_post_ids()
check("Carol (who blocked nobody) still sees Bob's post", bob_post in ids)
carol_view = next(p for p in v["posts"] if p["id"] == carol_post)
check("Carol still sees Bob's comment", any(c["user_id"] == bob["user_id"] for c in carol_view["comments"]))

print("Q-Mail: kept and quietly hidden from the blocker")
login(bob)
res = client.post("/api/qmail/compose", json={"to": address(alice), "subject": "Hello", "body": "From Bob"})
check("Bob's Q-Mail to Alice is still accepted (a block can't be detected by sending)", res.status_code == 201)
bob_mail = raw("SELECT id FROM qmail_messages WHERE from_user_id = ? ORDER BY id DESC", (bob["user_id"],))["id"]
login(carol)
client.post("/api/qmail/compose", json={"to": address(alice), "subject": "Hi", "body": "From Carol"})
carol_mail = raw("SELECT id FROM qmail_messages WHERE from_user_id = ? ORDER BY id DESC", (carol["user_id"],))["id"]
login(alice)
inbox_ids = {m["id"] for m in client.get("/api/qmail/inbox").get_json()["messages"]}
check("Bob's Q-Mail is not in Alice's inbox", bob_mail not in inbox_ids)
check("Carol's Q-Mail is in Alice's inbox", carol_mail in inbox_ids)
check("Bob's Q-Mail is still stored", raw("SELECT 1 FROM qmail_messages WHERE id = ?", (bob_mail,)) is not None)

print("People requests from a blocked member are dropped quietly")
login(bob)
res = client.post("/api/people/message", json={"user_id": alice["user_id"], "text": "Let's talk"})
check("Bob's message request answers like any other", res.status_code in (200, 201))
check("but no request reached Alice", raw("SELECT COUNT(*) AS n FROM people_requests WHERE from_user_id = ? AND to_user_id = ?",
                                          (bob["user_id"], alice["user_id"]))["n"] == 0)
login(carol)
client.post("/api/people/message", json={"user_id": alice["user_id"], "text": "Hello Alice"})
check("Carol's message request does reach Alice", raw("SELECT COUNT(*) AS n FROM people_requests WHERE from_user_id = ? AND to_user_id = ?",
                                                     (carol["user_id"], alice["user_id"]))["n"] == 1)

print("Reports")
login(alice)
res = client.post("/api/safety/report", json={"kind": "qmail", "target_id": bob_mail, "category": "impersonation",
                                               "details": "He says he is the council head"})
check("Alice reports Bob's Q-Mail", res.status_code == 201)
r1 = res.get_json()
check("the report has an AR- reference", r1["ref"].startswith("AR-"))
row = raw("SELECT * FROM abuse_reports WHERE id = ?", (int(r1["ref"][3:]),))
check("the reported member is Bob", row["reported_user_id"] == bob["user_id"])
check("impersonation is due within 2 hours (IT Rules 3(2)(b))", row["priority"] == "urgent_2h")
created = dt.datetime.fromisoformat(row["created_at"])
due = dt.datetime.fromisoformat(row["due_at"])
check("due time is created + 2 h", due - created == dt.timedelta(hours=2))
check("a copy of the message text was kept", "From Bob" in row["snapshot"])
res = client.post("/api/safety/report", json={"kind": "qmail", "target_id": bob_mail, "category": "impersonation"})
check("reporting the same thing again answers with the open report", res.status_code == 200 and res.get_json()["already"])
check("no duplicate report", raw("SELECT COUNT(*) AS n FROM abuse_reports")["n"] == 1)
res = client.post("/api/safety/report", json={"kind": "board_post", "target_id": bob_post, "category": "spam"})
check("Alice can report Bob's board post (even while he is blocked)", res.status_code == 201)
r2 = res.get_json()
check("spam is due in 7 days", raw("SELECT priority FROM abuse_reports WHERE id = ?", (int(r2["ref"][3:]),))["priority"] == "normal")
check("'Something else' needs a few words", client.post("/api/safety/report", json={
    "kind": "member", "target_id": bob["user_id"], "category": "other"}).status_code == 400)
check("an unknown reason is refused", client.post("/api/safety/report", json={
    "kind": "member", "target_id": bob["user_id"], "category": "rude"}).status_code == 400)
check("you can't report yourself", client.post("/api/safety/report", json={
    "kind": "member", "target_id": alice["user_id"], "category": "spam"}).status_code == 404)
login(carol)
check("Carol can't report a Q-Mail that was sent to Alice", client.post("/api/safety/report", json={
    "kind": "qmail", "target_id": bob_mail, "category": "spam"}).status_code == 404)
res = client.post("/api/safety/report", json={"kind": "board_comment", "target_id": raw(
    "SELECT id FROM board_comments WHERE user_id = ?", (bob["user_id"],))["id"], "category": "hate"})
check("Carol reports Bob's comment as hate (36 hours)", res.status_code == 201)

print("Mentor queue")
login(bob)
check("Bob (not a Mentor) can't open a report", client.get(f"/api/office/abuse/{int(r1['ref'][3:])}").status_code == 403)
check("nor close one", client.post(f"/api/office/abuse/{int(r1['ref'][3:])}/resolve", json={"resolution": "dismissed"}).status_code == 403)
login(mentor)
me = client.get("/api/office/me").get_json()
keys = [it["key"] for sec in me["sections"] for it in sec["items"]]
check("the Mentor's sidebar has Abuse reports", "abuse" in keys)
items = client.get("/api/office/queue/abuse").get_json()["items"]
check("three open reports in the queue", len(items) == 3)
check("most urgent first: 2 h, then 36 h, then 7 days",
      [it["extra"]["priority"] for it in items] == ["urgent_2h", "urgent_36h", "normal"])
check("the queue shows the reporter to the Mentor", items[0]["requester"].startswith("Alice"))
detail = client.get(f"/api/office/abuse/{items[0]['id']}").get_json()["report"]
check("the detail has the reporter, the reported member and the copy", detail["reporter_name"].startswith("Alice")
      and detail["reported_name"].startswith("Bob") and "From Bob" in detail["snapshot"])
check("the detail counts Bob's other reports", sum(detail["reported_history"].values()) == 2)
check("Action taken needs a note", client.post(f"/api/office/abuse/{items[0]['id']}/resolve", json={"resolution": "actioned"}).status_code == 400)
res = client.post(f"/api/office/abuse/{items[0]['id']}/resolve", json={"resolution": "actioned", "note": "Warned the member"})
check("the Mentor records the action", res.status_code == 200 and res.get_json()["status"] == "actioned")
check("closing it again is refused", client.post(f"/api/office/abuse/{items[0]['id']}/resolve", json={"resolution": "dismissed"}).status_code == 400)
check("the action is on the audit log", raw("SELECT COUNT(*) AS n FROM staff_actions WHERE target_type = 'abuse_report' AND action = 'actioned'")["n"] == 1)
check("two reports left open", len(client.get("/api/office/queue/abuse").get_json()["items"]) == 2)

print("Unblock")
login(alice)
check("Alice unblocks Bob", client.post("/api/safety/unblock", json={"user_id": bob["user_id"]}).status_code == 200)
ids, _ = board_post_ids()
check("Bob's post is back for Alice", bob_post in ids)
inbox_ids = {m["id"] for m in client.get("/api/qmail/inbox").get_json()["messages"]}
check("Bob's Q-Mail is back in Alice's inbox", bob_mail in inbox_ids)

client.post("/logout")
print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
