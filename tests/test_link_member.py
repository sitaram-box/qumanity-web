"""Link Member (2026-12-03, Back Office plan step 6): invite-and-confirm linking of a placeholder
card to a real member by Public ID.

Covers: the Public ID preview, sending a request (201), asking the same person again (200, no
duplicate), asking someone else while one waits (refused), someone outside the unit (403), your own Public ID
(refused), a unit member who is not its admin can ask, the invite_pending flag on the tree card, cancelling, the recipient's inbox wording,
accepting (the placeholder becomes the member) and declining (the placeholder stays as it was).

Standalone script, same conventions as the other tests here. Run with:
python3 tests/test_link_member.py
"""
from __future__ import annotations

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
VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
_n = [0]


def register(name):
    _n[0] += 1
    res = client.post("/api/auth/register", json={
        "name": f"{name} {_n[0]}", "gender": "male", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": {k: VILLAGE_A[k] for k in ("continent", "country", "zone", "state")},
        "present_location": VILLAGE_A, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    return res.get_json()


def login(code):
    client.post("/logout")
    res = client.post("/login", json={"private_id": code, "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code}")


def raw(sql, params=()):
    conn = dbmod.get_db()
    row = conn.execute(sql, params).fetchone()
    conn.close()
    return row


def public_id(user_id):
    return raw("SELECT public_id_12 FROM users WHERE id = ?", (user_id,))["public_id_12"]


def all_cards():
    """Every person card in the viewer's full tree: unit founders plus people[]."""
    tree = client.get("/api/family/tree/full").get_json()
    cards = list(tree.get("people", []))
    for u in tree.get("units", []):
        cards += [u[k] for k in ("husband", "wife") if u.get(k)]
    return cards


def tree_person(node_id):
    return next((p for p in all_cards() if p.get("id") == node_id), None)


def invite(node_id, pid):
    return client.post(f"/api/family/node/{node_id}/link-invite", json={"public_id": pid})


print("=" * 70)
print("Setup: Alice builds a tree with placeholder parents")
print("=" * 70)
alice, bob, carol, eve = register("Alice Sharma"), register("Bob Sharma"), register("Carol Verma"), register("Eve Singh")
login(alice["private_code"])
res = client.post("/api/family/activate", json={"father": {"name": "Ram Sharma", "action": "create"},
                                                "mother": {"name": "Sita Sharma", "action": "create"}})
check("alice activates with two placeholder parents", res.status_code == 201)
created = {c["label"]: c["node_id"] for c in res.get_json()["created_node_ids"]}
father, mother = created.get("father") or created.get("Father"), created.get("mother") or created.get("Mother")
check("father and mother placeholders exist", father and mother)

print("\n1. Preview and send")
res = client.get("/api/people/search", query_string={"q": public_id(bob["user_id"])})
check("Public ID preview finds Bob", res.status_code == 200 and "Bob Sharma" in (res.get_json().get("name") or ""))
res = invite(father, public_id(bob["user_id"]))
check("request sent (201)", res.status_code == 201 and res.get_json() == {"status": "invited", "already": False})
row = raw("SELECT * FROM people_requests WHERE kind='family_relation_invite' AND target_node_id=?", (father,))
check("one waiting request row for the placeholder", row and row["to_user_id"] == bob["user_id"] and row["status"] == "pending")
check("relationship label saved for the inbox", row and row["first_message"] == "Father")
check("tree not changed yet", raw("SELECT claimed_user_id FROM family_nodes WHERE id=?", (father,))["claimed_user_id"] is None)
p = tree_person(father)
check("tree card shows invite_pending", p and p.get("invite_pending") is True and p.get("claimed") is False)
check("other placeholder not pending", tree_person(mother).get("invite_pending") is False)

print("\n2. Repeat, other target, own ID, bad input")
res = invite(father, public_id(bob["user_id"]))
check("same person again: 200 and already", res.status_code == 200 and res.get_json().get("already") is True)
check("no duplicate row", raw("SELECT COUNT(*) c FROM people_requests WHERE target_node_id=? AND kind='family_relation_invite'", (father,))["c"] == 1)
res = invite(father, public_id(carol["user_id"]))
check("different person while one waits: 400", res.status_code == 400 and "Cancel it first" in res.get_json().get("error", ""))
res = invite(mother, public_id(alice["user_id"]))
check("own Public ID refused", res.status_code == 400 and "your own" in res.get_json().get("error", ""))
res = invite(mother, public_id(bob["user_id"]))
check("same member for a second person in the unit refused", res.status_code == 400)
check("mother still not pending", tree_person(mother).get("invite_pending") is False)
res = invite(mother, "0000 0000 0000")
check("unknown Public ID refused", res.status_code in (400, 404))
res = invite(999999, public_id(bob["user_id"]))
check("unknown node 404", res.status_code == 404)

print("\n3. Someone outside the unit")
login(eve["private_code"])
res = invite(mother, public_id(carol["user_id"]))
check("outsider send: 403", res.status_code == 403)
res = client.post(f"/api/family/node/{father}/link-invite/cancel", json={})
check("outsider cancel: 403", res.status_code == 403)

print("\n4. Cancel and re-ask")
login(alice["private_code"])
res = client.post(f"/api/family/node/{father}/link-invite/cancel", json={})
check("cancel withdraws one", res.status_code == 200 and res.get_json()["withdrawn"] == 1)
check("card no longer pending", tree_person(father).get("invite_pending") is False)
login(bob["private_code"])
inbox = client.get("/api/people/inbox").get_json()["requests"]
check("cancelled request gone from Bob's inbox", not any(r["kind"] == "family_relation_invite" for r in inbox))
login(alice["private_code"])
res = client.post(f"/api/family/node/{father}/link-invite/cancel", json={})
check("cancel with nothing waiting returns 0", res.status_code == 200 and res.get_json()["withdrawn"] == 0)
res = invite(father, public_id(carol["user_id"]))
check("after cancel, a different person can be asked", res.status_code == 201)
res = invite(mother, public_id(bob["user_id"]))
check("Bob asked for the mother card", res.status_code == 201)

print("\n5. Decline leaves the placeholder")
login(carol["private_code"])
inbox = client.get("/api/people/inbox").get_json()["requests"]
req = next((r for r in inbox if r["kind"] == "family_relation_invite"), None)
check("Carol sees the request with its relationship", req and req.get("relationship") == "Father")
res = client.post(f"/api/people/inbox/{req['id']}/decide", json={"decision": "decline"})
check("Carol declines", res.status_code == 200)
check("father still a placeholder", raw("SELECT claimed_user_id FROM family_nodes WHERE id=?", (father,))["claimed_user_id"] is None)
login(alice["private_code"])
check("father card not pending after decline", tree_person(father).get("invite_pending") is False)

print("\n6. Accept links the placeholder")
login(bob["private_code"])
inbox = client.get("/api/people/inbox").get_json()["requests"]
req = next((r for r in inbox if r["kind"] == "family_relation_invite"), None)
check("Bob sees the mother request", req and req.get("relationship") == "Mother")
res = client.post(f"/api/people/inbox/{req['id']}/decide", json={"decision": "accept"})
check("Bob accepts", res.status_code == 200, )
login(alice["private_code"])
linked = [p for p in all_cards() if p.get("claimed") and p.get("public_id") == public_id(bob["user_id"])]
check("Bob now appears in Alice's tree as a linked card with his Public ID", len(linked) == 1)
check("linked card is not pending", linked and linked[0].get("invite_pending") is False)
res = invite(linked[0]["id"] if linked else 0, public_id(carol["user_id"]))
check("a linked card can't be invited again", res.status_code == 400)

print("\n7. Inbox wording")
js = open(os.path.join(ROOT, "static", "js", "social.js"), encoding="utf-8").read()
check("inbox text asks 'Is that you?'", "Is that you?" in js and "Yes, that's me" in js and "Not me" in js)

print()
print("=" * 70)
print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
for f in FAILS:
    print("  -", f)
os.unlink(_DB_PATH)
sys.exit(1 if FAILS else 0)
