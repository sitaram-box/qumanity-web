"""Board translation plan, Step 3 (2026-12-06, owner decisions B6-B9): the voting lock on the server.

  - Opening a post the member can vote on writes the lock; opening any other post while it stands
    gives 409 board.vote_pending naming the open post; the same post opens again freely.
  - The vote releases the lock in the same transaction; /api/board/pending and /api/me show it;
    minimize stamps it without releasing it; a new sign-in or a second device sees the same lock.
  - Never locked (B7): the author, frozen posts, council updates, demo accounts; other villages'
    posts and active test posts are not openable from here at all.
  - Released without a vote only when voting became impossible: window closed, post deleted,
    member moved; reported once.
  - B8 flag (QM_BOARD_STRICT_OPEN): on by default (unset = on); set to 0, the list and voting behave
    exactly as before; on, the list withholds bodies of posts still to vote on and a first vote needs
    an open; vote changes don't.

Standalone script like the other tests here. Run with: python3 tests/test_board_lock.py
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
os.environ["QM_BOARD_STRICT_OPEN"] = "0"  # most checks here use the flag-off path; test_strict_flag covers on

import app as appmod  # noqa: E402
import board_core  # noqa: E402
import db as dbmod  # noqa: E402

_seed = dbmod.get_db()
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                  [("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"), ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25")])
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
VILLAGE_B = dict(VILLAGE_A, village={"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"})
_n = [0]
setup_client = appmod.app.test_client()


def sql(q, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(q, params)
    rows = cur.fetchall()
    conn.commit()
    conn.close()
    return rows


def register(village=VILLAGE_A, language="Kannada"):
    _n[0] += 1
    birth = {k: village[k] for k in ("continent", "country", "zone", "state")}
    res = setup_client.post("/api/auth/register", json={
        "name": f"Lock Tester {_n[0]}", "gender": "female", "dob": "1990-06-15", "tob": "06:00",
        "language": language, "email": "", "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": village, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    reg = res.get_json()
    reg["id"] = sql("SELECT id FROM users WHERE private_id_9digit = ?", (reg["private_code"],))[0][0]
    return reg


def signed_in(reg):
    c = appmod.app.test_client()
    r = c.post("/login", json={"private_id": reg["private_code"], "pin": "12345"})
    if r.status_code != 200:
        sys.exit(f"LOGIN FAILED: {r.status_code}")
    return c


def make_post(author, title, content, location=VILLAGE_A):
    conn = dbmod.get_db()
    pid = board_core.create_post(conn, author["id"], location, content, title=title)
    conn.close()
    return pid


author = register()
reader = register()
neighbour = register(VILLAGE_B)
p1 = make_post(author, "स्ट्रीट लाइट", "गली नंबर 4 की लाइटें बंद हैं")
p2 = make_post(author, None, "Water supply has been off since Monday in lanes 2 and 3, please raise it with the council quickly")
p3 = make_post(author, "Park", "Clean the park")
far = make_post(neighbour, "Sector 25 only", "Not your village", VILLAGE_B)


def test_lock_basics():
    print("Open, lock, vote")
    c = signed_in(reader)
    r = c.post(f"/api/board/{p1}/open")
    d = r.get_json()
    check("open returns the full post", r.status_code == 200 and d["post"]["content"] == "गली नंबर 4 की लाइटें बंद हैं")
    check("...and says it is locked", d["locked"] is True and d["can_vote"] is True)
    r = c.post(f"/api/board/{p2}/open")
    d = r.get_json()
    check("opening another post: 409 board.vote_pending", r.status_code == 409 and d["error_code"] == "board.vote_pending")
    check("...naming the open post, without its body", d["pending"]["post_id"] == p1 and "content" not in d["pending"]
          and d["pending"]["title"] == "स्ट्रीट लाइट")
    check("opening the same post again is fine", c.post(f"/api/board/{p1}/open").status_code == 200)
    r = c.get("/api/board/pending").get_json()
    check("/api/board/pending shows it", r["pending"]["post_id"] == p1 and r["pending"]["minimized"] is False)
    me = c.get("/api/me").get_json()
    check("/api/me carries board_pending", me["board_pending"]["post_id"] == p1)
    check("minimize answers ok", c.post(f"/api/board/{p1}/minimize").status_code == 200)
    check("minimized, still locked", c.get("/api/board/pending").get_json()["pending"]["minimized"] is True
          and c.post(f"/api/board/{p3}/open").status_code == 409)
    check("minimize of a post that isn't open: 404", c.post(f"/api/board/{p3}/minimize").status_code == 404)
    c.post(f"/api/board/{p1}/open")
    check("opening it again brings it back from the bar", c.get("/api/board/pending").get_json()["pending"]["minimized"] is False)
    c2 = signed_in(reader)
    check("a new sign-in (refresh, other device) sees the same lock", c2.get("/api/board/pending").get_json()["pending"]["post_id"] == p1
          and c2.post(f"/api/board/{p2}/open").status_code == 409)
    r = c2.post("/api/board/vote", json={"post_id": p1, "value": 0})
    check("a 0 vote counts and releases the lock", r.status_code == 200 and c.get("/api/board/pending").get_json()["pending"] is None)
    check("lock row gone with the vote", not sql("SELECT 1 FROM board_open_posts WHERE user_id = ?", (reader["id"],)))
    r = c.post(f"/api/board/{p1}/open").get_json()
    check("a voted post opens without a lock, vote shown", r["locked"] is False and r["post"]["my_vote"] == 0 and r["can_vote"] is True)
    check("now another post opens", c.post(f"/api/board/{p2}/open").get_json()["locked"] is True)
    c.post("/api/board/vote", json={"post_id": p2, "value": 1})
    r = c.post("/api/board/vote", json={"post_id": p2, "value": -1})
    check("changing a vote later is allowed (B9)", r.status_code == 200)


def test_never_locked():
    print("Never locked (B7)")
    c = signed_in(author)
    check("author's own post: no lock", c.post(f"/api/board/{p3}/open").get_json()["locked"] is False)
    check("...and nothing pending", c.get("/api/board/pending").get_json()["pending"] is None)
    frozen = make_post(reader, "Old", "Old proposal")
    sql("UPDATE board_posts SET status = 'freeze' WHERE id = ?", (frozen,))
    r = signed_in(neighbour)
    check("another village's post cannot be opened here", r.post(f"/api/board/{p1}/open").status_code == 404)
    other = register()
    oc = signed_in(other)
    check("frozen post: no lock", oc.post(f"/api/board/{frozen}/open").get_json()["locked"] is False)
    conn = dbmod.get_db()
    cu = board_core.create_council_update(conn, author["id"], VILLAGE_A, "Council meets tomorrow")
    conn.close()
    check("council update: no lock", oc.post(f"/api/board/{cu}/open").get_json()["locked"] is False)
    test_post = make_post(author, "Test", "A test post")
    sql("UPDATE board_posts SET post_kind = 'test', is_test = 1 WHERE id = ?", (test_post,))
    check("an active test post is hidden from members", oc.post(f"/api/board/{test_post}/open").status_code == 404)
    demo = register()
    sql("UPDATE users SET is_demo = 1 WHERE id = ?", (demo["id"],))
    dc = signed_in(demo)
    check("demo account: not locked", dc.post(f"/api/board/{p3}/open").get_json()["locked"] is False
          and dc.post(f"/api/board/{p2}/open").status_code == 200)
    check("missing post: 404", oc.post("/api/board/999999/open").status_code == 404)


def test_release():
    print("Released only when voting became impossible")
    m = register()
    c = signed_in(m)
    a = make_post(author, "Closing soon", "Window will close")
    b = make_post(author, "Next", "Another post")
    c.post(f"/api/board/{a}/open")
    past = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat(timespec="seconds")
    sql("UPDATE board_posts SET voting_end = ? WHERE id = ?", (past, a))
    r = c.get("/api/board/pending").get_json()
    check("window closed: released with reason 'closed'", r["pending"] is None and r["released"]["reason"] == "closed"
          and r["released"]["post_id"] == a)
    check("the notice comes once", c.get("/api/board/pending").get_json()["released"] is None)
    c.post(f"/api/board/{b}/open")
    sql("DELETE FROM board_posts WHERE id = ?", (b,))
    me = c.get("/api/me").get_json()
    check("post deleted: released 'gone' (seen through /api/me)", me["board_pending"] is None and me["board_released"]["reason"] == "gone")
    d = make_post(author, "Stay", "Moving away")
    c.post(f"/api/board/{d}/open")
    sql("UPDATE users SET present_location_json = ? WHERE id = ?", (json.dumps(VILLAGE_B), m["id"]))
    check("member moved away: released 'moved'", c.get("/api/board/pending").get_json()["released"]["reason"] == "moved")


def test_strict_flag():
    print("B8 flag")
    m = register()
    c = signed_in(m)
    s1 = make_post(author, None, "A long untitled post " + "x" * 200)
    s2 = make_post(author, "Titled", "Body of a titled post")
    view = c.get("/api/board/village").get_json()
    mine = {p["id"]: p for p in view["posts"]}
    check("flag off: list keeps every body", mine[s1]["content"] and mine[s1]["locked_body"] is False)
    check("flag off: voting without opening still works (current app)", c.post("/api/board/vote", json={"post_id": s2, "value": 1}).status_code == 200)
    os.environ.pop("QM_BOARD_STRICT_OPEN", None)  # unset = the default, which is now on
    try:
        view = c.get("/api/board/village").get_json()
        mine = {p["id"]: p for p in view["posts"]}
        check("flag on: unvoted body withheld", mine[s1]["content"] is None and mine[s1]["locked_body"] is True)
        check("...untitled post gets a 90-character teaser", mine[s1]["teaser"].startswith("A long untitled post") and len(mine[s1]["teaser"]) <= 91)
        check("...a post already voted on keeps its body", mine[s2]["content"] == "Body of a titled post")
        ac = signed_in(author)
        av = {p["id"]: p for p in ac.get("/api/board/village").get_json()["posts"]}
        check("...the author sees their own body", av[s1]["content"])
        r = c.post("/api/board/vote", json={"post_id": s1, "value": 1})
        check("flag on: vote without opening refused, board.open_first", r.status_code == 403 and r.get_json()["error_code"] == "board.open_first")
        c.post(f"/api/board/{s1}/open")
        check("open then vote works", c.post("/api/board/vote", json={"post_id": s1, "value": 1}).status_code == 200)
        check("changing a vote needs no new open", c.post("/api/board/vote", json={"post_id": s2, "value": -1}).status_code == 200)
        demo = register()
        sql("UPDATE users SET is_demo = 1 WHERE id = ?", (demo["id"],))
        check("demo accounts may still vote directly", signed_in(demo).post("/api/board/vote", json={"post_id": s1, "value": 1}).status_code == 200)
        past = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat(timespec="seconds")
        s3 = make_post(author, "Closed", "closed")
        sql("UPDATE board_posts SET voting_end = ? WHERE id = ?", (past, s3))
        r = c.post("/api/board/vote", json={"post_id": s3, "value": 1})
        check("a closed post still gives 'voting has closed', not open_first", r.status_code == 403 and r.get_json()["error_code"] == "board.voting_closed_post")
    finally:
        os.environ["QM_BOARD_STRICT_OPEN"] = "0"


if __name__ == "__main__":
    test_lock_basics()
    test_never_locked()
    test_release()
    test_strict_flag()
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED:")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("All passed.")
