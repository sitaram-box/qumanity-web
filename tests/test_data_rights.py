"""Your data (launch item P0-3, 2026-12-24; data_rights_core.py): download, Q-Mail delete with the
90-day purge, and account erasure through the Mentor's Account deletion queue.

Owner decisions L-3 (22 Dec 2026): erasing anonymises the account and keeps public records as
"Former member"; Family Tree places others rely on are kept but de-identified; Q-Mail is kept 90
days and then purged.

Standalone script like the other tests here. Run with: python3 tests/test_data_rights.py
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
os.environ.pop("QM_ADMIN_PRIVATE_IDS", None)

import app as appmod  # noqa: E402
import data_rights_core  # noqa: E402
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


def register(prefix, email=""):
    _n[0] += 1
    birth = {k: VILLAGE[k] for k in ("continent", "country", "zone", "state")}
    res = client.post("/api/auth/register", json={
        "name": f"{prefix} Person{_n[0]}", "gender": "female", "dob": "1988-03-09", "tob": "07:30",
        "language": "English", "email": email, "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": VILLAGE, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    client.post("/logout")
    return res.get_json()


def login(u, expect_ok=True):
    client.post("/logout")
    res = client.post("/login", json={"private_id": u["private_code"], "pin": "12345"})
    if expect_ok and res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    return res


def raw(sql, params=()):
    conn = dbmod.get_db()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


def address(u):
    return raw("SELECT full_address FROM qmail_addresses WHERE user_id = ? AND is_current = 1", (u["user_id"],))["full_address"]


mentor = register("Mentor")
alice = register("Alice", email="alice@example.org")
bob = register("Bob")
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]

login(alice)
alice_post = client.post("/api/board/post", json={"content": "Alice's proposal", "title": "Proposal"}).get_json()["id"]
client.post("/api/qmail/compose", json={"to": address(bob), "subject": "To Bob", "body": "Alice writes"})
login(bob)
client.post("/api/qmail/compose", json={"to": address(alice), "subject": "To Alice", "body": "Bob writes"})
bob_to_alice = raw("SELECT id FROM qmail_messages WHERE from_user_id = ? ORDER BY id DESC", (bob["user_id"],))["id"]
alice_to_bob = raw("SELECT id FROM qmail_messages WHERE from_user_id = ? ORDER BY id DESC", (alice["user_id"],))["id"]
now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
# Alice's own place in Bob's Family Tree, which Bob relies on.
node = raw_exec("""INSERT INTO family_nodes (claimed_user_id, created_by_user_id, display_name, gender, status, created_at, claimed_at)
                   VALUES (?, ?, 'Alice', 'female', 'claimed', ?, ?)""", (alice["user_id"], bob["user_id"], now, now))

print("Download my data")
login(alice)
res = client.get("/api/me/export")
check("the download answers 200", res.status_code == 200)
check("it is a JSON file download", "attachment" in res.headers.get("Content-Disposition", "") and res.mimetype == "application/json")
text = res.get_data(as_text=True)
bundle = json.loads(text)
check("the profile has her name and email", bundle["profile"]["name"].startswith("Alice") and bundle["profile"]["email"] == "alice@example.org")
check("no PIN hash anywhere in the file", "pin_hash" not in text and "pbkdf2" not in text and "scrypt" not in text)
check("her board post is in it", any(p["id"] == alice_post for p in bundle["board_posts"]))
check("Q-Mail she received is in it", any(m["id"] == bob_to_alice for m in bundle["qmail_received"]))
check("Q-Mail she sent is in it", any(m["id"] == alice_to_bob for m in bundle["qmail_sent"]))
check("her Family Tree place is in it", any(n["id"] == node for n in bundle["family_node_claimed"]))
check("present location comes as an object", isinstance(bundle["profile"]["present_location_json"], dict))
client.get("/logout")
check("signed out, the download redirects to sign in", client.get("/api/me/export").status_code in (301, 302))

print("Q-Mail delete and the 90-day purge")
login(alice)
res = client.post(f"/api/qmail/messages/{bob_to_alice}/delete", json={})
check("Alice deletes Bob's message from her Inbox", res.status_code == 200 and res.get_json()["folder"] == "inbox")
inbox = {m["id"] for m in client.get("/api/qmail/inbox").get_json()["messages"]}
check("it left her Inbox", bob_to_alice not in inbox)
check("it is not yet set to purge (Bob still has his copy)", raw("SELECT purge_after FROM qmail_messages WHERE id = ?", (bob_to_alice,))["purge_after"] is None)
check("Alice can't delete a message that isn't hers", client.post(f"/api/qmail/messages/999999/delete", json={}).status_code == 404)
login(bob)
sent = {m["id"] for m in client.get("/api/qmail/sent").get_json()["messages"] if m["kind"] == "member"}
check("Bob still has it in Sent", bob_to_alice in sent)
client.post(f"/api/qmail/messages/{bob_to_alice}/delete", json={})
sent = {m["id"] for m in client.get("/api/qmail/sent").get_json()["messages"] if m["kind"] == "member"}
check("after Bob deletes his copy it left his Sent", bob_to_alice not in sent)
purge_after = raw("SELECT purge_after FROM qmail_messages WHERE id = ?", (bob_to_alice,))["purge_after"]
check("with both copies gone it is set to purge in 90 days",
      purge_after and 89 <= (dt.datetime.fromisoformat(purge_after) - dt.datetime.now(dt.timezone.utc)).days <= 90)
conn = dbmod.get_db()
check("nothing purges before the 90 days are up", data_rights_core.purge_due(conn) == 0)
check("after 91 days it is purged", data_rights_core.purge_due(conn, now=dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=91)) == 1)
conn.close()
check("the row is gone", raw("SELECT 1 FROM qmail_messages WHERE id = ?", (bob_to_alice,)) is None)

print("Asking for erasure")
login(alice)
check("no request yet", client.get("/api/me/delete-request").get_json()["request"] is None)
check("a wrong PIN is refused", client.post("/api/me/delete-request", json={"pin": "99999"}).status_code == 401)
check("a missing PIN is refused", client.post("/api/me/delete-request", json={}).status_code == 400)
res = client.post("/api/me/delete-request", json={"pin": "12345", "reason": "Moving away"})
check("the right PIN makes a request", res.status_code == 201 and res.get_json()["request"]["ref"].startswith("DR-"))
req = res.get_json()["request"]
check("it is due within 90 days", (dt.datetime.fromisoformat(req["due_at"]) - dt.datetime.fromisoformat(req["created_at"])).days == 90)
check("asking again answers with the same request", client.post("/api/me/delete-request", json={"pin": "12345"}).get_json()["request"]["ref"] == req["ref"])
check("she can cancel it", client.post("/api/me/delete-request/cancel", json={}).status_code == 200)
check("cancelling twice is 404", client.post("/api/me/delete-request/cancel", json={}).status_code == 404)
req = client.post("/api/me/delete-request", json={"pin": "12345", "reason": "Moving away"}).get_json()["request"]
rid = int(req["ref"][3:])
check("the page shows", client.get("/me/data").status_code == 200)

print("Mentor queue and erasure")
login(bob)
check("Bob (not a Mentor) can't open the request", client.get(f"/api/office/deletion/{rid}").status_code == 403)
login(mentor)
items = client.get("/api/office/queue/deletion").get_json()["items"]
check("the request is in the Account deletion queue", [it["id"] for it in items] == [rid])
detail = client.get(f"/api/office/deletion/{rid}").get_json()
check("the detail shows the member and reason", detail["request"]["name"].startswith("Alice") and detail["request"]["reason"] == "Moving away")
check("erasing without the typed reference is refused", client.post(f"/api/office/deletion/{rid}/decide", json={"action": "erase"}).status_code == 400)
check("rejecting needs a note", client.post(f"/api/office/deletion/{rid}/decide", json={"action": "reject"}).status_code == 400)
res = client.post(f"/api/office/deletion/{rid}/decide", json={"action": "erase", "confirm": req["ref"].lower()})
check("the Mentor erases the account", res.status_code == 200 and res.get_json()["status"] == "erased")
check("erasing twice is refused", client.post(f"/api/office/deletion/{rid}/decide", json={"action": "erase", "confirm": req["ref"]}).status_code == 400)
check("it is on the audit log", raw("SELECT COUNT(*) AS n FROM staff_actions WHERE target_type = 'deletion_request' AND action = 'erase'")["n"] == 1)

u = raw("SELECT * FROM users WHERE id = ?", (alice["user_id"],))
check("name is now 'Former member'", u["name"] == "Former member")
check("email, PIN, Private ID and picture are gone", u["email"] is None and u["pin_hash"] is None and u["private_id_9digit"] is None and u["profile_picture"] is None)
check("only the birth year is kept", u["dob"] == "1988-01-01" and u["tob"] == "12:00:00")
loc = json.loads(u["present_location_json"])
check("present location is cut to State", "village" not in loc and "district" not in loc and loc["state"]["id"] == "CS.DL")
check("the account is retired and marked erased", u["is_removed"] == 1 and u["erased_at"])
check("she can no longer sign in", login(alice, expect_ok=False).status_code == 401)
check("her Q-Mail address no longer resolves", raw("SELECT COUNT(*) AS n FROM qmail_addresses WHERE user_id = ? AND is_current = 1", (alice["user_id"],))["n"] == 0)
check("her Q-Mail to Bob is set to purge in 90 days", raw("SELECT purge_after FROM qmail_messages WHERE id = ?", (alice_to_bob,))["purge_after"])
n = raw("SELECT * FROM family_nodes WHERE id = ?", (node,))
check("her Family Tree place stays, as an empty 'Former member'", n["claimed_user_id"] is None and n["status"] == "empty" and n["display_name"] == "Former member")
check("her board post stays as public record", raw("SELECT 1 FROM board_posts WHERE id = ?", (alice_post,)) is not None)
check("no zodiac row is kept", raw("SELECT COUNT(*) AS n FROM user_zodiac WHERE user_id = ?", (alice["user_id"],))["n"] == 0)
login(bob)
v = client.get("/api/board/village").get_json()
post = next((p for p in v["posts"] if p["id"] == alice_post), None)
check("Bob sees the post under 'Former member'", post is not None and post["author"] == "Former member")
inbox = [m for m in client.get("/api/qmail/inbox").get_json()["messages"] if m["id"] == alice_to_bob]
check("Bob still has her Q-Mail until the 90 days are up", len(inbox) == 1 and inbox[0]["from_name"] == "Former member")

client.post("/logout")
print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
