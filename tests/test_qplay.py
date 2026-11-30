"""Verifies Q-Play (docs/dynamic_marquee_plan_2026_11_29.md): the post-lifecycle redesign
(Phase 1), announcement eligibility filtering (Phase 2), and the news module's expiry/fallback
logic (Phase 4).

Standalone script, no test framework -- same convention as tests/test_council_updates.py (the
throwaway-DB-via-the-real-migration-pipeline harness, PASS/FAIL printing, exit 1 on failure).

NOT covered here: Qoin blessing (give_blessing()) and the Games placeholder -- those are Phase 6,
not yet built as of this file. The Winners Archive (council_roster_window()) and the combined
/api/qplay/<level>/<id>/payload route (Phases 3 and 5) also have their own dedicated scratch
verification run during those phases; folding them into this file is left for a later pass rather
than guessed at here.

IMPORTANT: db.py computes DB_PATH once, at its own import time, from QM_DB_PATH. The throwaway
DB path is reserved and QM_DB_PATH is set BEFORE any project module is imported below.

Run with: python3 -I tests/test_qplay.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH  # must happen before any import below
os.environ["QM_ADMIN_PRIVATE_IDS"] = "999999999"
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import announcements_core
import board_core
import election_core
import qplay_core
import wallet_core

NOW = dt.datetime.now(dt.timezone.utc)
FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def build_schema(path):
    """Real schema + the full real migration pipeline -- never a hand-picked subset, so this
    runs against exactly the schema production has."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(open(os.path.join(ROOT, "db", "schema.sql")).read())
    conn.commit()
    conn.execute("ALTER TABLE users ADD COLUMN private_id_9digit TEXT")
    conn.commit()

    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import importlib
    import run_migrations
    importlib.reload(run_migrations)
    run_migrations._ensure_migrations_table(conn)
    run_migrations._ensure_source_tables(conn)
    files = sorted(
        list(run_migrations.MIGRATIONS_DIR.glob("*.sql")) + list(run_migrations.MIGRATIONS_DIR.glob("*.py")),
        key=lambda p: p.name,
    )
    for f in files:
        (run_migrations._run_sql_file if f.suffix == ".sql" else run_migrations._run_py_file)(conn, f)
    return conn


LOCATION = {
    "continent": {"id": "O_AS", "code": "AS", "name": "Asia"},
    "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"},
    "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"},
    "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
VILLAGE_ID = LOCATION["village"]["id"]
_counter = [0]


def make_user(conn, name, gender="female", sign=None, private_id=None, is_demo=0, dob="1990-01-01", location=None):
    _counter[0] += 1
    loc = location if location is not None else LOCATION
    cur = conn.execute(
        """INSERT INTO users (name, gender, dob, tob, birth_location_json, present_location_json,
                               private_id_9digit, is_demo, is_removed)
           VALUES (?, ?, ?, '08:00', ?, ?, ?, ?, 0)""",
        (name, gender, dob, json.dumps(loc), json.dumps(loc), private_id or f"T{_counter[0]:08d}", is_demo),
    )
    conn.commit()
    uid = cur.lastrowid
    if sign:
        conn.execute("INSERT INTO user_zodiac (user_id, sun_sign, sun_element) VALUES (?, ?, 'Fire')", (uid, sign))
        conn.commit()
    return uid


conn = build_schema(_DB_PATH)
admin_id = make_user(conn, "Admin", private_id="999999999")
author_id = make_user(conn, "Author")
voter_ids = [make_user(conn, f"Voter {i}") for i in range(12)]


def open_village_post(content):
    return board_core.create_post(conn, author_id, LOCATION, content, level="village", now=NOW)


def vote_all(post_id, value, n):
    for uid in voter_ids[:n]:
        try:
            board_core.cast_vote(conn, uid, LOCATION, post_id, value, now=NOW)
        except PermissionError:
            pass  # author can't vote on their own post; voter_ids never includes author_id anyway


def close_window(post_id):
    conn.execute("UPDATE board_posts SET voting_end = ? WHERE id = ?", ((NOW - dt.timedelta(days=1)).isoformat(), post_id))
    conn.commit()


print("=== Phase 1: post lifecycle -- negative score returns to author, notified, penalized ===")
neg_id = open_village_post("A post that will be downvoted.")
vote_all(neg_id, -1, 3)
close_window(neg_id)
board_core.settle(conn, NOW)
row = conn.execute("SELECT status FROM board_posts WHERE id=?", (neg_id,)).fetchone()
check(f"negative-score post -> status='returned_to_author' (got {row['status']!r})", row["status"] == "returned_to_author")
returned = board_core.returned_posts(conn, author_id)
check("it shows up in the author's own returned_posts()", any(p["id"] == neg_id for p in returned))
penalty = conn.execute(
    "SELECT COUNT(*) FROM karma_entries WHERE user_id=? AND kind='penalty'", (author_id,)
).fetchone()[0]
check(f"author was penalized exactly once (got {penalty})", penalty == 1)
msg = conn.execute(
    "SELECT COUNT(*) FROM qmail_messages WHERE to_user_id=? AND subject LIKE '%returned%'", (author_id,)
).fetchone()[0]
check(f"author got a Qmail notification about the return (got {msg})", msg == 1)

print("\n=== Phase 1: zero-score post ALSO returns to author now (merged with negative, no penalty) ===")
zero_id = open_village_post("A post that nobody votes on either way.")
close_window(zero_id)
board_core.settle(conn, NOW)
row = conn.execute("SELECT status FROM board_posts WHERE id=?", (zero_id,)).fetchone()
check(f"zero-score post -> status='returned_to_author' too (got {row['status']!r})", row["status"] == "returned_to_author")
penalty2 = conn.execute("SELECT COUNT(*) FROM karma_entries WHERE user_id=? AND kind='penalty'", (author_id,)).fetchone()[0]
check(f"zero score still costs no extra karma penalty (still {penalty})", penalty2 == penalty)

print("\n=== Phase 1: positive but under threshold (village threshold=10) -> status='freeze', stays public ===")
freeze_id = open_village_post("A modestly popular post.")
vote_all(freeze_id, 1, 3)
close_window(freeze_id)
board_core.settle(conn, NOW)
row = conn.execute("SELECT status, elevated_to FROM board_posts WHERE id=?", (freeze_id,)).fetchone()
check(f"status='freeze' (got {row['status']!r})", row["status"] == "freeze")
check("elevated_to is NOT set (it never cleared threshold)", row["elevated_to"] is None)
view = board_core.board_view(conn, admin_id, LOCATION, "village", now=NOW, is_admin=True)
check("it's still visible on the public village board", any(p["id"] == freeze_id for p in view["posts"]))

print("\n=== Phase 1: clears threshold -> original row ALSO 'freeze', but elevated_to now set, ===")
print("    and a fresh 'active' post opens one level up (Tehsil) ===")
win_id = open_village_post("A post that clears the village threshold.")
vote_all(win_id, 1, 11)  # 11 real votes >= THRESHOLD["village"]=10
close_window(win_id)
board_core.settle(conn, NOW)
row = conn.execute("SELECT status, elevated_to FROM board_posts WHERE id=?", (win_id,)).fetchone()
check(f"winning post's OWN row is also 'freeze' (got {row['status']!r})", row["status"] == "freeze")
check("elevated_to IS set this time", row["elevated_to"] is not None)
child = conn.execute("SELECT level, status FROM board_posts WHERE id=?", (row["elevated_to"],)).fetchone()
check(f"the next-level copy is at Tehsil (got {child['level']!r})", child["level"] == "tehsil")
check(f"the next-level copy opens 'active' for fresh voting (got {child['status']!r})", child["status"] == "active")

print("\n=== Phase 2: election_auto announcements are filtered by viewer zodiac sign ===")
leo_member = make_user(conn, "Leo Member", sign="Leo")
aries_member = make_user(conn, "Aries Member", sign="Aries")
future_today = dt.date(2027, 8, 10)  # safely in the future of wall-clock "now" used by list_for_qplay()'s own expiry filter
cycle = election_core.current_cycle_for_village(conn, VILLAGE_ID, today=future_today)
check(f"cycle sign is Leo (got {cycle['zodiac_sign']!r})", cycle["zodiac_sign"] == "Leo")
ann_row = conn.execute("SELECT * FROM announcements WHERE kind='election_auto' AND zodiac_sign='Leo'").fetchone()
check("the lazy election_auto announcement was created", ann_row is not None)
leo_feed = announcements_core.list_for_qplay(conn, leo_member, "village", VILLAGE_ID)
aries_feed = announcements_core.list_for_qplay(conn, aries_member, "village", VILLAGE_ID)
check("Leo member's feed includes it", any(r["id"] == ann_row["id"] for r in leo_feed))
check("Aries member's feed does NOT (wrong sign)", not any(r["id"] == ann_row["id"] for r in aries_feed))
announcements_core.mark_read(conn, leo_member, ann_row["id"])
leo_feed_after = announcements_core.list_for_qplay(conn, leo_member, "village", VILLAGE_ID)
check("once marked read, it drops out of the Leo member's own feed", not any(r["id"] == ann_row["id"] for r in leo_feed_after))

print("\n=== Phase 2: a manual announcement has no zodiac restriction ===")
manual_id = announcements_core.create(conn, admin_id, VILLAGE_ID, "village", "Village meeting", "Saturday 6pm.")
check("manual announcement visible to Leo member too", any(r["id"] == manual_id for r in announcements_core.list_for_qplay(conn, leo_member, "village", VILLAGE_ID)))
check("manual announcement visible to Aries member too", any(r["id"] == manual_id for r in announcements_core.list_for_qplay(conn, aries_member, "village", VILLAGE_ID)))

print("\n=== Phase 4: news expiry windows (daily/weekly/monthly/yearly) ===")
for news_type, expected_hours in (("daily", 24), ("weekly", 7 * 24), ("monthly", 30 * 24), ("yearly", 365 * 24)):
    nid = qplay_core.create_news(conn, admin_id, VILLAGE_ID, "village", f"{news_type} item", "body text", news_type)
    row = conn.execute("SELECT created_at, expires_at FROM qplay_news WHERE id=?", (nid,)).fetchone()
    delta_hours = (dt.datetime.fromisoformat(row["expires_at"]) - dt.datetime.fromisoformat(row["created_at"])).total_seconds() / 3600
    check(f"{news_type} expires ~{expected_hours}h after creation (got {delta_hours:.1f}h)", abs(delta_hours - expected_hours) < 0.01)

print("\n=== Phase 4: bad news_type is rejected ===")
try:
    qplay_core.create_news(conn, admin_id, VILLAGE_ID, "village", "Bad", "x", "fortnightly")
    check("bad news_type raises ValueError", False)
except ValueError:
    check("bad news_type raises ValueError", True)

print("\n=== Phase 4: can_post_news()/change_news_type() -- Admin/Council only ===")
ordinary_id = make_user(conn, "Ordinary Member")
check("Admin can post news", qplay_core.can_post_news(conn, admin_id, VILLAGE_ID, "village", is_admin=True))
check("an ordinary member cannot", not qplay_core.can_post_news(conn, ordinary_id, VILLAGE_ID, "village", is_admin=False))
daily_id = qplay_core.create_news(conn, admin_id, VILLAGE_ID, "village", "Daily item", "body", "daily")
try:
    qplay_core.change_news_type(conn, daily_id, "weekly", ordinary_id, is_admin=False)
    check("ordinary member changing news_type is rejected", False)
except PermissionError:
    check("ordinary member changing news_type is rejected", True)
qplay_core.change_news_type(conn, daily_id, "expired", admin_id, is_admin=True)
row = conn.execute("SELECT status FROM qplay_news WHERE id=?", (daily_id,)).fetchone()
check(f"Admin force-expiring sets status='expired' (got {row['status']!r})", row["status"] == "expired")

print("\n=== Phase 4: fresh village (no news at all) -> empty feed; recent-but-expired item -> fallback ===")
fresh_village = "CS.DL.3.4.1B"
empty_feed = qplay_core.list_for_qplay(conn, fresh_village, "village")
check("a village with zero news items gets an empty feed (no placeholder)", empty_feed == [])
recent_id = qplay_core.create_news(conn, admin_id, fresh_village, "village", "Recent item", "body", "daily")
conn.execute("UPDATE qplay_news SET expires_at = ? WHERE id = ?",
             ((dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat(), recent_id))
conn.commit()
fallback_feed = qplay_core.list_for_qplay(conn, fresh_village, "village")
check("an item past its own window, but < 90 days old, appears via the Recent fallback", any(i["id"] == recent_id for i in fallback_feed))
check("it's flagged recent_fallback=True", all(i["recent_fallback"] for i in fallback_feed))

print("\n=== Phase 6: Qoin blessing (give_blessing()) -- same-village, non-Balak, daily limit, 7-day window ===")
OTHER_VILLAGE_LOCATION = dict(LOCATION, village={"id": "CS.DL.3.4.1B", "name": "Some Other Village"})

# "today" minus ~20 years -> a real Balak (age < 25); "today" minus ~40 years -> a real adult giver.
today = dt.date.today()
balak_dob = dt.date(today.year - 10, 1, 1).isoformat()
adult_dob = dt.date(today.year - 40, 1, 1).isoformat()

balak_id = make_user(conn, "Balak Player", gender="male", dob=balak_dob)
giver_id = make_user(conn, "Village Adult", gender="female", dob=adult_dob)
outsider_giver_id = make_user(conn, "Outsider Adult", gender="female", dob=adult_dob, location=OTHER_VILLAGE_LOCATION)
balak_giver_id = make_user(conn, "Another Balak", gender="male", dob=balak_dob)

wallet_core.credit_qoins(conn, "user", str(giver_id), 20, "test seed")
wallet_core.credit_qoins(conn, "user", str(outsider_giver_id), 20, "test seed")
wallet_core.credit_qoins(conn, "user", str(balak_giver_id), 20, "test seed")
conn.commit()


def make_session(balak, ended_days_ago):
    cur = conn.execute(
        "INSERT INTO game_sessions (balak_user_id, ended_at) VALUES (?, ?)",
        (balak, (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=ended_days_ago)).isoformat()),
    )
    conn.commit()
    return cur.lastrowid


fresh_session = make_session(balak_id, ended_days_ago=1)

try:
    qplay_core.give_blessing(conn, outsider_giver_id, balak_id, fresh_session)
    check("a giver from a DIFFERENT village is rejected", False)
except PermissionError:
    check("a giver from a DIFFERENT village is rejected", True)

try:
    qplay_core.give_blessing(conn, balak_giver_id, balak_id, fresh_session)
    check("a Balak giver (age < 25) is rejected", False)
except PermissionError:
    check("a Balak giver (age < 25) is rejected", True)

old_session = make_session(balak_id, ended_days_ago=10)
try:
    qplay_core.give_blessing(conn, giver_id, balak_id, old_session)
    check("a session that ended > 7 days ago is rejected", False)
except PermissionError:
    check("a session that ended > 7 days ago is rejected", True)

balance_before_giver = wallet_core.wallet_balance(conn, "user", str(giver_id))
balance_before_balak = wallet_core.wallet_balance(conn, "user", str(balak_id))
qplay_core.give_blessing(conn, giver_id, balak_id, fresh_session)
check(f"giver's balance drops by exactly 1 Qoin (got {balance_before_giver} -> {wallet_core.wallet_balance(conn, 'user', str(giver_id))})",
      wallet_core.wallet_balance(conn, "user", str(giver_id)) == balance_before_giver - 1)
check(f"Balak's balance rises by exactly 1 Qoin (got {balance_before_balak} -> {wallet_core.wallet_balance(conn, 'user', str(balak_id))})",
      wallet_core.wallet_balance(conn, "user", str(balak_id)) == balance_before_balak + 1)

# 9 more blessings today (10 total) should all succeed; the 11th must be rejected.
other_givers = [make_user(conn, f"Giver {i}", gender="female", dob=adult_dob) for i in range(9)]
for g in other_givers:
    wallet_core.credit_qoins(conn, "user", str(g), 5, "test seed")
conn.commit()
for g in other_givers:
    qplay_core.give_blessing(conn, g, balak_id, fresh_session)
eleventh_giver = make_user(conn, "Eleventh Giver", gender="female", dob=adult_dob)
wallet_core.credit_qoins(conn, "user", str(eleventh_giver), 5, "test seed")
conn.commit()
try:
    qplay_core.give_blessing(conn, eleventh_giver, balak_id, fresh_session)
    check("the 11th blessing today for the same Balak is rejected (daily limit 10)", False)
except PermissionError:
    check("the 11th blessing today for the same Balak is rejected (daily limit 10)", True)

print("\n=== Phase 6: a giver with 0 Qoins is rejected before any wallet mutation ===")
broke_giver = make_user(conn, "Broke Adult", gender="female", dob=adult_dob)
another_balak = make_user(conn, "Another Fresh Balak", gender="male", dob=balak_dob)
another_session = make_session(another_balak, ended_days_ago=1)
try:
    qplay_core.give_blessing(conn, broke_giver, another_balak, another_session)
    check("a giver with 0 Qoins is rejected", False)
except PermissionError:
    check("a giver with 0 Qoins is rejected", True)
check("the would-be Balak's balance is untouched (still 0)", wallet_core.wallet_balance(conn, "user", str(another_balak)) == 0)

print("\n=== Phase 6: Games placeholder buttons are present in the template, disabled ===")
qplay_html = open(os.path.join(ROOT, "templates", "_qplay.html")).read()
check("'Play Games' button is present and disabled", 'id="qplay-games-btn" disabled' in qplay_html)
check("'Leaderboard' button is present and disabled", 'id="qplay-leaderboard-btn" disabled' in qplay_html)

os.remove(_DB_PATH)
print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s) -- {FAILS}")
    sys.exit(1)
print("ALL Q-PLAY TESTS PASSED")
