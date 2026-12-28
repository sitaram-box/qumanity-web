"""Election auto-vote safety (2026-12-04): proves the simulation helpers never touch real members.

election_core.auto_nominate()/auto_vote() -- reached through /api/admin/election/auto-nominate,
/api/admin/election/auto-vote and /api/admin/election-test/tick -- used to select EVERY resident
of the pilot village with this month's sun sign, real members included, and cast real votes on
their behalf (the first of which unlocked their locked Qoin share). This file proves, against a
throwaway DB built from the real migration pipeline:

  1. auto_nominate() picks only active demo accounts (is_demo = 1, is_removed = 0) -- never a real
     member, never a removed demo account, even when the real member is fully eligible.
  2. auto_vote() casts no vote for a real member and no vote for a removed demo account.
  3. auto_vote() never votes FOR a real member who stood as a candidate by their own hand, so a
     simulation can't change a real candidate's tally.
  4. A simulated vote never unlocks Qoins (the demo voter's locked share stays locked).
  5. A real member voting by their own hand (cast_vote, simulated left False) still unlocks
     their Qoins exactly as before.
  6. app.py no longer registers the election_test_scheduler cron.

Standalone script, same convention as tests/test_election_test_scheduler.py: no test framework,
PASS/FAIL printing, exit 1 on failure.

Run with: python3 -I tests/test_election_auto_vote_real_members.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import re
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH  # must be set before the imports below

import election_core  # noqa: E402
import karma_core  # noqa: E402
import wallet_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def build_schema(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(open(os.path.join(ROOT, "db", "schema.sql")).read())
    conn.commit()
    conn.execute("ALTER TABLE users ADD COLUMN private_id_9digit TEXT")
    conn.commit()
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import run_migrations
    run_migrations._ensure_migrations_table(conn)
    run_migrations._ensure_source_tables(conn)
    files = sorted(
        list(run_migrations.MIGRATIONS_DIR.glob("*.sql")) + list(run_migrations.MIGRATIONS_DIR.glob("*.py")),
        key=lambda p: p.name,
    )
    for f in files:
        (run_migrations._run_sql_file if f.suffix == ".sql" else run_migrations._run_py_file)(conn, f)
    return conn


PILOT_VILLAGE = election_core.PILOT_VILLAGE_ID
PILOT_LOCATION = {
    "continent": {"id": "O_AS", "code": "AS", "name": "Asia"},
    "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"},
    "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"},
    "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": PILOT_VILLAGE, "name": "Rohini Sector 24"},
}
_counter = [0]


def make_user(conn, name, gender, age, *, is_demo, is_removed=0, candidate_karma=True) -> int:
    _counter[0] += 1
    dob = dt.date(dt.date.today().year - age, 1, 1).isoformat()
    loc = json.dumps(PILOT_LOCATION)
    uid = conn.execute(
        """INSERT INTO users (name, gender, dob, tob, birth_location_json, present_location_json,
                               private_id_9digit, is_demo, is_removed)
           VALUES (?, ?, ?, '08:00', ?, ?, ?, ?, ?)""",
        (name, gender, dob, loc, loc, f"R{_counter[0]:08d}", is_demo, is_removed),
    ).lastrowid
    conn.execute("INSERT INTO user_zodiac (user_id, sun_sign, sun_element) VALUES (?, 'Aries', 'Fire')", (uid,))
    conn.commit()
    if candidate_karma:
        karma_core.add_individual_karma(conn, uid, "noncommercial", election_core.MIN_CANDIDATE_KARMA,
                                        "test fixture: candidacy karma threshold")
    # The locked registration share that a first vote would unlock.
    wallet_core._credit(conn, "user", str(uid), 5, "free_registration_self", locked=True, related_user_id=uid)
    return uid


def balance(conn, uid) -> int:
    row = conn.execute("SELECT balance_qoins FROM wallets WHERE owner_type = 'user' AND owner_id = ?", (str(uid),)).fetchone()
    return row["balance_qoins"] if row else 0


conn = build_schema(_DB_PATH)

# Aries 2027: nomination days 1-8 (Mar 21-28), voting days 9-22 (Mar 29 - Apr 11).
NOM_DAY = dt.date(2027, 3, 21)
VOTE_DAY = dt.date(2027, 3, 29)

# Every one of these is fully eligible (age 30, right sign, right village, enough karma) -- the
# ONLY difference between the groups is is_demo / is_removed.
real_ids = [make_user(conn, f"Real Member M{i}", "male", 30, is_demo=0) for i in range(3)] + \
           [make_user(conn, f"Real Member F{i}", "female", 30, is_demo=0) for i in range(3)]
demo_ids = [make_user(conn, f"Demo Voter M{i}", "male", 30, is_demo=1) for i in range(4)] + \
           [make_user(conn, f"Demo Voter F{i}", "female", 30, is_demo=1) for i in range(4)]
removed_ids = [make_user(conn, "Removed Demo M", "male", 30, is_demo=1, is_removed=1),
               make_user(conn, "Removed Demo F", "female", 30, is_demo=1, is_removed=1)]

print("\n=== 1. auto_nominate() picks demo accounts only ===")
picked = election_core.auto_nominate(conn, PILOT_VILLAGE, rng=random.Random(7), today=NOM_DAY)
cycle = election_core.current_cycle_for_village(conn, PILOT_VILLAGE, NOM_DAY)
cand_ids = {r["user_id"] for r in conn.execute(
    "SELECT user_id FROM election_candidates WHERE election_cycle_id = ?", (cycle["id"],))}
check(f"3 male + 3 female candidates were picked (got {len(picked['male'])} + {len(picked['female'])})",
      len(picked["male"]) == 3 and len(picked["female"]) == 3)
check("no real member was nominated by the script", not (cand_ids & set(real_ids)))
check("no removed demo account was nominated", not (cand_ids & set(removed_ids)))
check("every script-picked candidate is an active demo account", cand_ids <= set(demo_ids))

# A real member stands as a candidate by their own hand (approved), so the voting step has a real
# candidate on the ballot that a simulation must never vote for.
real_candidate = real_ids[0]
conn.execute(
    """INSERT INTO election_candidates (election_cycle_id, user_id, gender, manifest, status)
       VALUES (?, ?, 'male', 'My own manifesto', 'approved')""", (cycle["id"], real_candidate))
conn.commit()

print("\n=== 2-4. auto_vote() skips real and removed members, never votes for a real candidate ===")
real_balances_before = {uid: balance(conn, uid) for uid in real_ids}
cast = election_core.auto_vote(conn, PILOT_VILLAGE, rng=random.Random(7), today=VOTE_DAY, turnout=1.0)
votes = conn.execute("SELECT voter_user_id, candidate_user_id FROM election_votes WHERE election_cycle_id = ?",
                     (cycle["id"],)).fetchall()
voters = {r["voter_user_id"] for r in votes}
voted_for = {r["candidate_user_id"] for r in votes}
check(f"every active demo account voted (cast {cast['male'] + cast['female']}, expected {len(demo_ids)})",
      voters == set(demo_ids))
check("auto_vote() cast NO vote on behalf of any real member", not (voters & set(real_ids)))
check("auto_vote() cast NO vote on behalf of a removed demo account", not (voters & set(removed_ids)))
check("auto_vote() never voted FOR the real member's own candidacy", real_candidate not in voted_for)
check("real members' wallet balances are untouched",
      all(balance(conn, uid) == real_balances_before[uid] for uid in real_ids))
check("real members' shares are still locked", all(wallet_core.has_locked_share(conn, uid) for uid in real_ids))
check("a simulated vote did NOT unlock any demo voter's Qoins",
      all(wallet_core.has_locked_share(conn, uid) and balance(conn, uid) == 0 for uid in demo_ids))

print("\n=== 5. A real member voting by their own hand still unlocks Qoins ===")
voter = conn.execute("SELECT * FROM users WHERE id = ?", (real_ids[1],)).fetchone()
# Rohini Sector 24 is the demo village (owner rule, 28 Dec 2026): until it has 120 real members,
# a real member takes no part in its demo election.
try:
    election_core.cast_vote(conn, voter, real_candidate, "male", VOTE_DAY)
    refused = False
except ValueError as e:
    refused = "demo election" in str(e)
check("a real member cannot vote in the demo village's demo election", refused)
# Once the Founder starts its real elections, the same member votes by their own hand.
election_core.set_village_election_override(conn, PILOT_VILLAGE, "start", by_user_id=real_ids[0], today=VOTE_DAY)
election_core.cast_vote(conn, voter, real_candidate, "male", VOTE_DAY)
check("the manual vote was recorded",
      conn.execute("SELECT 1 FROM election_votes WHERE election_cycle_id = ? AND voter_user_id = ?",
                   (cycle["id"], real_ids[1])).fetchone() is not None)
check("the manual first vote unlocked that member's share",
      not wallet_core.has_locked_share(conn, real_ids[1]) and balance(conn, real_ids[1]) == 5)

try:
    election_core.auto_vote(conn, PILOT_VILLAGE, rng=random.Random(7), today=VOTE_DAY)
    auto_refused = False
except ValueError:
    auto_refused = True
check("demo automation refuses to run once the village's real elections have started", auto_refused)
CLOSED_DAY = dt.date(2027, 4, 15)
closed = election_core.current_cycle_for_village(conn, PILOT_VILLAGE, CLOSED_DAY)
check("the real tally counts only real votes: the real candidate wins the male seat with 1 vote",
      closed["male_winner_user_id"] == real_candidate)

print("\n=== 6. The election-test cron is no longer registered in app.py ===")
app_src = open(os.path.join(ROOT, "app.py")).read()
check("app.py has no live election_test_scheduler.init_scheduler(app) call",
      not re.search(r"^\s*election_test_scheduler\.init_scheduler\(", app_src, re.M))

print(f"\n{'=' * 60}")
if FAILS:
    print(f"FAILED {len(FAILS)} check(s):")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1)
print("ALL ELECTION AUTO-VOTE SAFETY CHECKS PASSED")
