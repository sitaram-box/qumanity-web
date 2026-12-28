"""Village council elections start by themselves at 120 real members (owner rule, 28 Dec 2026).

Proves, against a throwaway DB built through the real Flask app:

  1. A village with 119 real members (and any number of demo accounts) holds no election.
  2. The 120th real member joining starts it on that day, in that zodiac month. No button.
  3. Timing: early in the month the usual calendar; mid-month a short nomination (3 days) and
     voting to the usual end; with fewer than 10 days left the first election is next month.
  4. Every month after that, every year, a new election runs; dropping below 120 does not stop it.
  5. Any village works, in India or outside it: the rule reads the village id only.
  6. Demo accounts take no part in a real election; the demo village (Rohini Sector 24) runs its
     demo with demo accounts only, and real members there wait for 120 real members.
  7. Only the Founder/Admin can start early, pause or resume (API is 403 for everyone else, and
     every change is logged). Mentors and members have no way to start or stop an election.

Run with: python3 tests/test_village_elections_120.py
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
import db as dbmod  # noqa: E402
import election_core as E  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def loc(state, district, tehsil, village, vname, country=("O_AS_IND", "IND", "India"), zone=("IND/ES", "East State")):
    return {
        "continent": {"id": "O_AS", "code": "AS", "name": "Asia"},
        "country": {"id": country[0], "code": country[1], "name": country[2]},
        "zone": {"id": zone[0], "name": zone[1]}, "state": {"id": state, "name": state},
        "district": {"id": district, "name": district}, "tehsil": {"id": tehsil, "name": tehsil},
        "village": {"id": village, "name": vname},
    }


CHANDANPUR = loc("ES.OR", "ES.OR.D", "ES.OR.D.9", "ES.OR.D.9.19", "Chandanpur")
NEPAL_VILLAGE = loc("NP.1", "NP.1.1", "NP.1.1.1", "NP.1.1.1.7", "Nepal test village",
                    country=("O_AS_NPL", "NPL", "Nepal"), zone=("NPL/P1", "Province 1"))
ROHINI = loc("CS.DL", "CS.DL.3", "CS.DL.3.4", E.PILOT_VILLAGE_ID, "Rohini Sector 24", zone=("IND/CS", "Central State"))

_seed = dbmod.get_db()
for vid, tid, name in (("ES.OR.D.9.19", "ES.OR.D.9", "Chandanpur"), (E.PILOT_VILLAGE_ID, "CS.DL.3.4", "Rohini Sector 24")):
    _seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", (vid, tid, name))
_seed.commit()
_seed.close()

_n = [0]


def add_member(conn, place, *, is_demo=0, gender="male", sign="Capricorn", age=30):
    _n[0] += 1
    dob = dt.date(dt.date.today().year - age, 1, 1).isoformat()
    j = json.dumps(place)
    uid = conn.execute(
        """INSERT INTO users (name, gender, dob, tob, birth_location_json, present_location_json,
                              private_id_9digit, is_demo, is_removed) VALUES (?, ?, ?, '08:00', ?, ?, ?, ?, 0)""",
        (f"Member {_n[0]}", gender, dob, j, j, f"T{_n[0]:08d}", is_demo)).lastrowid
    conn.execute("INSERT INTO user_zodiac (user_id, sun_sign, sun_element) VALUES (?, ?, 'Earth')", (uid, sign))
    conn.commit()
    return uid


def user(conn, uid):
    return conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


conn = dbmod.get_db()
E.ensure_council_columns(conn)
D = dt.date

print("\n=== 1. 119 real members (plus demo accounts): no election ===")
for _ in range(119):
    add_member(conn, CHANDANPUR)
for _ in range(30):
    add_member(conn, CHANDANPUR, is_demo=1)
st = E.village_election_state(conn, "ES.OR.D.9.19", D(2027, 1, 3))
check(f"119 real members -> waiting (members counted: {st['members']})", st["state"] == "waiting" and st["members"] == 119)
check("demo accounts are not counted towards 120", st["members"] == 119)
check("no start row was written", E._start_row(conn, "ES.OR.D.9.19") is None)
someone = user(conn, add_member(conn, NEPAL_VILLAGE))
try:
    E.nominate(conn, someone, "r", "w", "c")
    refused = False
except ValueError as e:
    refused = "120" in str(e)
check("a member of a village below 120 cannot stand: the reason names 120", refused)

print("\n=== 2-3. The 120th real member starts it that day (Capricorn, early in the month) ===")
day = D(2026, 12, 24)  # Capricorn runs Dec 22 - Jan 19; day 3
uid120 = add_member(conn, CHANDANPUR)
started = E.note_village_members(conn, "ES.OR.D.9.19", day)
row = E._start_row(conn, "ES.OR.D.9.19")
check("the 120th real member starts the elections", started and row is not None)
check("started on the day 120 was reached, by the system", row["started_on"] == day.isoformat() and row["started_by"] == "auto")
check("first election = the same zodiac month (Capricorn)", row["first_sign"] == "Capricorn")
check("early in the month the usual calendar: nomination Dec 22-29, voting Dec 30 - Jan 12",
      (row["first_nomination_start"], row["first_nomination_end"], row["first_voting_start"], row["first_voting_end"])
      == ("2026-12-24", "2026-12-29", "2026-12-30", "2027-01-12"))
check("a second check does not start it twice", E.note_village_members(conn, "ES.OR.D.9.19", day) is False)
st = E.village_election_state(conn, "ES.OR.D.9.19", day)
check("state is running, mode real", st["state"] == "running" and st["mode"] == "real")
cyc = E.current_cycle_for_village(conn, "ES.OR.D.9.19", day)
check("this month's cycle is open for nomination", cyc["status"] == "nomination" and cyc["zodiac_sign"] == "Capricorn")
log = E.village_election_log(conn, "ES.OR.D.9.19")
check("the start is logged with the member count and no person", log and log[0]["event"] == "started" and log[0]["members"] == 120 and log[0]["by_user_id"] is None)

print("\n=== 3b. Mid-month and late-month crossings ===")
plan = E._plan_first_cycle(D(2027, 1, 1))  # Capricorn day 11
check(f"mid-month (day 11): same month, 3-day nomination, voting to the usual end {plan}",
      plan[0] == "Capricorn" and plan[2] == D(2027, 1, 1) and plan[3] == D(2027, 1, 3)
      and plan[4] == D(2027, 1, 4) and plan[5] == D(2027, 1, 12))
plan = E._plan_first_cycle(D(2027, 1, 9))  # day 19: 11 days left
check(f"day 19: still the same month, voting gets at least 7 days {plan}",
      plan[0] == "Capricorn" and plan[3] == D(2027, 1, 11) and plan[5] == D(2027, 1, 18))
plan = E._plan_first_cycle(D(2027, 1, 15))  # day 25: 5 days left
check(f"day 25 (5 days left): first election is next month, Aquarius, usual calendar {plan}",
      plan[0] == "Aquarius" and plan[2] == D(2027, 1, 20) and plan[3] == D(2027, 1, 27) and plan[5] == D(2027, 2, 10))
late_village = loc("ES.OR", "ES.OR.D", "ES.OR.D.9", "ES.OR.D.9.56", "Talajanga")
for _ in range(120):
    add_member(conn, late_village)
E.note_village_members(conn, "ES.OR.D.9.56", D(2027, 1, 15))
st = E.village_election_state(conn, "ES.OR.D.9.56", D(2027, 1, 16))
check("late crossing: state 'starting' until next month", st["state"] == "starting" and st["mode"] is None)
st = E.village_election_state(conn, "ES.OR.D.9.56", D(2027, 1, 21))
check("...and 'running' from the next zodiac month", st["state"] == "running")
cyc = E.current_cycle_for_village(conn, "ES.OR.D.9.56", D(2027, 1, 21))
check("its first cycle is Aquarius, nominations open", cyc["zodiac_sign"] == "Aquarius" and cyc["status"] == "nomination")

print("\n=== 4. Every month, every year; below 120 does not stop it ===")
for d, sign in ((D(2027, 2, 20), "Pisces"), (D(2027, 7, 25), "Leo"), (D(2028, 1, 2), "Capricorn")):
    st = E.village_election_state(conn, "ES.OR.D.9.19", d)
    cyc = E.current_cycle_for_village(conn, "ES.OR.D.9.19", d)
    check(f"{d}: running, {sign} election", st["state"] == "running" and cyc["zodiac_sign"] == sign)
check("next year's Capricorn uses the usual calendar (only the first month was special)",
      E.current_cycle_for_village(conn, "ES.OR.D.9.19", D(2028, 1, 2))["nomination_start"] == "2027-12-22")
conn.execute("UPDATE users SET is_removed = 1 WHERE id = ?", (uid120,))
conn.commit()
st = E.village_election_state(conn, "ES.OR.D.9.19", D(2027, 3, 1))
check("after dropping to 119 real members, elections keep running", st["members"] == 119 and st["state"] == "running")
conn.execute("UPDATE users SET is_removed = 0 WHERE id = ?", (uid120,))
conn.commit()

print("\n=== 5. Outside India too ===")
for _ in range(119):
    add_member(conn, NEPAL_VILLAGE)
st = E.village_election_state(conn, "NP.1.1.1.7", D(2026, 12, 23))
check("a Nepal village with 120 real members starts the same way", st["state"] == "running" and st["started_by"] == "auto")

print("\n=== 6. Demo accounts and the demo village ===")
cyc = E.current_cycle_for_village(conn, "ES.OR.D.9.19", D(2026, 12, 24))
demo = user(conn, add_member(conn, CHANDANPUR, is_demo=1))
real = user(conn, add_member(conn, CHANDANPUR))
ok, why = E.voting_eligible(conn, demo, {**cyc, "level": "village"}, D(2026, 12, 31))
check("a demo account cannot vote in a real election", not ok and "Demo accounts" in why)
try:
    E.auto_nominate(conn, "ES.OR.D.9.19", today=D(2026, 12, 24))
    auto_ok = True
except ValueError:
    auto_ok = False
check("demo automation refuses to run in a real village", not auto_ok)
rd = [add_member(conn, ROHINI, is_demo=1) for _ in range(3)]
rr = add_member(conn, ROHINI)
st = E.village_election_state(conn, E.PILOT_VILLAGE_ID, D(2026, 12, 24))
check("Rohini Sector 24 (few real members) is the demo village: mode demo", st["state"] == "demo" and st["mode"] == "demo")
rcyc = E.current_cycle_for_village(conn, E.PILOT_VILLAGE_ID, D(2026, 12, 24))
ok_demo, _ = E.voting_eligible(conn, user(conn, rd[0]), {**rcyc, "level": "village"}, D(2026, 12, 31))
ok_real, why_real = E.voting_eligible(conn, user(conn, rr), {**rcyc, "level": "village"}, D(2026, 12, 31))
check("a demo account takes part in the demo", ok_demo)
check("a real member there does not take part in the demo", not ok_real and "demo election" in why_real)

print("\n=== 7. Only the Founder/Admin changes anything (API) ===")
client = appmod.app.test_client()
founder = user(conn, add_member(conn, CHANDANPUR))
member = user(conn, add_member(conn, CHANDANPUR))
conn.close()


def as_user(u):
    with client.session_transaction() as s:
        s["user_id"] = u["id"]


as_user(member)
r = client.post("/api/admin/village-elections/ES.OR.D.9.19", json={"action": "pause"})
check("a member (or a Mentor who is not the Founder) gets 403 when pausing", r.status_code == 403)
r = client.get("/api/admin/village-elections")
check("...and 403 on the list", r.status_code == 403)
qp = client.get("/api/qpunch/village").get_json()
check("Q-Punch shows the running election to a Chandanpur member",
      qp["election_state"]["state"] == "running" and qp["election_open"] is True and qp["election"] is not None)
status = client.get("/api/election/status").get_json()
check("/api/election/status uses the member's own village", status["cycle"] is not None and status["election_state"]["village_id"] == "ES.OR.D.9.19")

os.environ["QM_ADMIN_PRIVATE_IDS"] = founder["private_id_9digit"]
as_user(founder)
r = client.post("/api/admin/village-elections/ES.OR.D.9.19", json={"action": "pause", "note": "test"})
check("the Founder can pause", r.status_code == 200 and r.get_json()["state"] == "paused")
as_user(member)
qp = client.get("/api/qpunch/village").get_json()
check("a paused village shows 'paused' and no election", qp["election_state"]["state"] == "paused" and qp["election"] is None)
as_user(founder)
r = client.post("/api/admin/village-elections/ES.OR.D.9.19", json={"action": "resume"})
check("the Founder can resume", r.status_code == 200 and r.get_json()["state"] == "running")
r = client.post("/api/admin/village-elections/CS.DL.9.9.9", json={"action": "start", "note": "early start"})
check("the Founder can start a village early, below 120", r.status_code == 200 and r.get_json()["started_by"] == "founder")
r = client.post("/api/admin/village-elections/ES.OR.D.9.19", json={"action": "stop-forever"})
check("an unknown action is refused", r.status_code == 400)
one = client.get("/api/admin/village-elections?village_id=ES.OR.D.9.19").get_json()
check("the log keeps every change with who made it",
      [e["event"] for e in one["log"]] == ["started", "paused", "resumed"] and one["log"][1]["by_user_id"] == founder["id"])
lst = client.get("/api/admin/village-elections").get_json()
check("the Founder's list shows the started villages and the demo village",
      {"ES.OR.D.9.19", "ES.OR.D.9.56", "NP.1.1.1.7", "CS.DL.9.9.9", E.PILOT_VILLAGE_ID} <= {v["village_id"] for v in lst["villages"]})
audit = dbmod.get_db().execute("SELECT action, target_id FROM staff_actions WHERE target_type = 'village_election'").fetchall()
check("the staff audit log records the Founder's pause, resume and start",
      {"election_pause", "election_resume", "election_start"} <= {a["action"] for a in audit})

print("\n=== 8. One source of truth for 120 ===")
import board_core  # noqa: E402
check("VILLAGE_ELECTION_MIN is board_core.MIN_RESIDENTS['village'] == 120",
      E.VILLAGE_ELECTION_MIN == board_core.MIN_RESIDENTS["village"] == 120)
src = open(os.path.join(ROOT, "app.py")).read()
check("app.py no longer limits the member-facing election routes to the pilot village",
      "current_cycle_for_village(conn, election_core.PILOT_VILLAGE_ID" not in src)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL VILLAGE ELECTION (120) CHECKS PASSED")
