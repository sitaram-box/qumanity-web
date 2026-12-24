"""Members under 18 (owner policy 24 Dec 2026, minor_core.py): age is computed live; minors can't
vote, stand, use the Board, do business or hold staff roles; guardians (25+) accept, and anyone not
verified close family is confirmed by the village council (or its stand-in); a minor's Qoin
spending needs a single-use approval from a guardian, or the council with limits when there is no
guardian; messaging limits; the 18th birthday; date-of-birth changes across 18; the Back Office
"Under-18 requests" queue and its audit log.

Standalone script like the other tests here. Run with: python3 tests/test_minor_rules.py
"""
from __future__ import annotations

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
import db as dbmod  # noqa: E402

# 2026-11-08 (Phase 1 corrective task): registration now verifies a real (non-provisional)
# Village against india_villages, the same way profile-change already does -- every throwaway
# test DB starts with that table empty, so any test registering a real village through the real
# /api/auth/register route must seed its row here first (same pattern as
# tests/test_global_account.py's section 16/18).
_seed_conn = dbmod.get_db()
_seed_conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed_conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1B', 'CS.DL.3.4', 'Rohini Sector 25')")
_seed_conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.5.1A', 'CS.DL.3.5', 'Other Tehsil Village')")
_seed_conn.commit()
_seed_conn.close()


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
VILLAGE_B = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"},
}
VID_A, VID_B = VILLAGE_A["village"]["id"], VILLAGE_B["village"]["id"]
JAPAN_LOC = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_JPN", "name": "Japan"}}

_n = [0]


def register(name_prefix, birth_location, present_location=None, tob="06:00", tob_unknown=False):
    _n[0] += 1
    # Birth location now stops at State (2026-11-19); present_location (defaulting to the same
    # village the caller passed) still needs the full chain, so it's captured BEFORE
    # birth_location is trimmed down for registration's own payload. A village-level
    # birth_location (the "legacy" shape this file's own tests need) can only be simulated
    # afterward via a direct DB write -- see raw_exec() calls below.
    full_present = present_location or birth_location
    birth_payload = {k: birth_location[k] for k in ("continent", "country", "zone", "state") if k in birth_location}
    payload = {
        "name": f"{name_prefix} {_n[0]}", "gender": "male", "dob": "1990-06-15",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": birth_payload, "present_location": full_present,
        "assisted": False,
    }
    if tob_unknown:
        payload["tob_unknown"] = True
    else:
        payload["tob"] = tob
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def login(private_code, pin="12345"):
    res = client.post("/login", json={"private_id": private_code, "pin": pin})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")


def logout():
    client.post("/logout")


def raw(sql, params=()):
    conn = dbmod.get_db()
    row = conn.execute(sql, params).fetchone()
    conn.close()
    return row


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


def user_row(user_id):
    conn = dbmod.get_db()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row)






import datetime as dt  # noqa: E402

import board_core  # noqa: E402
import case_core  # noqa: E402
import election_core  # noqa: E402
import family_core  # noqa: E402
import minor_core  # noqa: E402
import office_core  # noqa: E402
import social_core  # noqa: E402
import wallet_core  # noqa: E402

today = dt.date.today()


def years_ago(n, extra_days=0):
    d = today - dt.timedelta(days=extra_days)
    try:
        return d.replace(year=d.year - n).isoformat()
    except ValueError:
        return d.replace(year=d.year - n, day=28).isoformat()


def set_dob(u, dob):
    raw_exec("UPDATE users SET dob = ? WHERE id = ?", (dob, u["user_id"]))


def pid(u):
    return user_row(u["user_id"])["public_id_12"]


def as_user(u):
    logout()
    login(u["private_code"])


def conn_():
    c = dbmod.get_db()
    return c


founder = register("Founder", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = founder["private_code"]
nayak = register("Nayak", VILLAGE_A)
nayika = register("Nayika", VILLAGE_A)
nayak_b = register("Nayak B", VILLAGE_B)
manager = register("Manager", VILLAGE_A)
kid = register("Kid", VILLAGE_A)            # 15, village A (has a council)
kid2 = register("Kid Two", VILLAGE_A)       # 12, village A, never gets a guardian
kid_b = register("Kid B", VILLAGE_B)        # 16, village B (no council)
father = register("Father", VILLAGE_A)      # 45, close family of kid
neighbour = register("Neighbour", VILLAGE_A)  # 40, unrelated adult
young = register("Young", VILLAGE_A)        # 20: Board and Q-Punch voting yes, candidacy no (age ladder)
stranger = register("Stranger", VILLAGE_A)  # 33
set_dob(kid, years_ago(15))
set_dob(kid2, years_ago(12))
set_dob(kid_b, years_ago(16))
set_dob(father, years_ago(45))
set_dob(neighbour, years_ago(40))
set_dob(young, years_ago(20))
set_dob(stranger, years_ago(33))

c = conn_()
case_core.ensure_tables(c)
minor_core.ensure_tables(c)        # tracking starts before the family links below are made
family_core.ensure_tables(c)
c.close()
TERM_END = (today + dt.timedelta(days=200)).isoformat()
raw_exec(
    "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, "
    "nomination_end, voting_start, voting_end, status) VALUES (99, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
    (VID_A, (today - dt.timedelta(days=60)).isoformat(), (today - dt.timedelta(days=50)).isoformat(),
     (today - dt.timedelta(days=45)).isoformat(), (today - dt.timedelta(days=35)).isoformat()),
)
raw_exec(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
    "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, ?, 99, ?, ?)",
    (VID_A, nayak["user_id"], nayika["user_id"], (today - dt.timedelta(days=5)).isoformat(), TERM_END),
)
login(founder["private_code"])
res = client.post("/api/admin/staff/grant", json={"public_id": pid(manager), "location_id": "CS.DL.3"})
assert res.status_code == 201, res.get_data(as_text=True)

# Family: father founds a unit; kid is its child. Both claimed their own places after tracking began.
c = conn_()
father_node = family_core.create_node(c, father["user_id"], "Father", gender="male", claimed_user_id=father["user_id"])
kid_node = family_core.create_node(c, kid["user_id"], "Kid", gender="male", claimed_user_id=kid["user_id"])
now = dt.datetime.now(dt.timezone.utc).isoformat()
gid = c.execute("INSERT INTO family_groups (name, created_by_user_id, husband_node_id, created_at) VALUES ('F', ?, ?, ?)",
                (father["user_id"], father_node, now)).lastrowid
c.execute("INSERT INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
          (gid, father_node, father["user_id"], now))
c.execute("INSERT INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
          (gid, kid_node, father["user_id"], now))
c.commit()
c.close()

print("Age")
check("age_on counts whole years", minor_core.age_on("2000-06-15", dt.date(2018, 6, 14)) == 17 and minor_core.age_on("2000-06-15", dt.date(2018, 6, 15)) == 18)
check("29 Feb birthday: adult from 1 March", minor_core.adult_from("2008-02-29") == dt.date(2026, 3, 1))
check("15-year-old is a minor", minor_core.is_minor(user_row(kid["user_id"])))
check("exactly 18 today is not a minor", not minor_core.is_minor({"dob": years_ago(18), "is_demo": 0}))
check("one day short of 18 is a minor", minor_core.is_minor({"dob": years_ago(18, extra_days=-1), "is_demo": 0}))
check("demo accounts are never minors", not minor_core.is_minor({"dob": years_ago(10), "is_demo": 1}))
check("unknown date of birth is not treated as a minor", not minor_core.is_minor({"dob": None, "is_demo": 0}))

print("/api/me")
as_user(kid)
me = client.get("/api/me").get_json()
check("/api/me: is_minor true and adult_from is the 18th birthday",
      me.get("is_minor") is True and me.get("adult_from") == minor_core.adult_from(years_ago(15)).isoformat())
as_user(father)
me = client.get("/api/me").get_json()
check("/api/me: adult is_minor false", me.get("is_minor") is False and me.get("adult_from") is None)
check("/api/me: 45-year-old can vote in Q-Punch", me.get("can_vote_qpunch") is True and me.get("voting_age") == minor_core.VOTING_AGE)
as_user(young)
me = client.get("/api/me").get_json()
check("/api/me: 20-year-old is an adult but votes in Q-Punch only from the voting age",
      me.get("is_minor") is False and me.get("can_vote_qpunch") is (20 >= minor_core.VOTING_AGE)
      and (me.get("qpunch_vote_from") is None) == (20 >= minor_core.VOTING_AGE))

print("Q-Punch")
c = conn_()
cycle = {"level": "village", "village_id": VID_A, "zodiac_sign": "Aries"}
ok, why = election_core.voting_eligible(c, user_row(kid["user_id"]), cycle)
VOTE_MSG = minor_core.vote_message()
check("the voting message names the voting age", str(minor_core.VOTING_AGE) in VOTE_MSG)
check("the voting age is 18 (owner's final age ladder)", minor_core.VOTING_AGE == 18 and VOTE_MSG == "Voting in Q-Punch opens at age 18.")
check("minor cannot vote in a village election", not ok and why == VOTE_MSG)
ok, why = election_core.voting_eligible(c, {**user_row(stranger["user_id"]), "dob": years_ago(minor_core.VOTING_AGE)}, cycle)
check("reaching the voting age on the day of the ballot passes the age rule", why != VOTE_MSG)
ok, why = election_core.voting_eligible(c, {**user_row(stranger["user_id"]), "dob": years_ago(minor_core.VOTING_AGE, extra_days=-1)}, cycle)
check("one day short of the voting age is refused", not ok and why == VOTE_MSG)
ok, why = election_core.voting_eligible(c, user_row(kid["user_id"]), {"level": "tehsil", "village_id": "CS.DL.3.4"})
check("minor cannot vote above village either", not ok and why == VOTE_MSG)
_saved = minor_core.VOTING_AGE
minor_core.VOTING_AGE = 18
ok, why = election_core.voting_eligible(c, user_row(young["user_id"]), cycle)
check("voting age is one setting: at 18 a 20-year-old passes the age rule", why != minor_core.vote_message())
minor_core.VOTING_AGE = 25
ok, why = election_core.voting_eligible(c, user_row(young["user_id"]), cycle)
check("voting age is one setting: at 25 a 20-year-old is refused", not ok and "25" in why)
minor_core.VOTING_AGE = _saved
ok, why = election_core.voting_eligible(c, user_row(young["user_id"]), cycle)
check("an 18-24 member passes the age rule for Q-Punch voting", why != minor_core.vote_message())
ok, why = election_core.nomination_eligible(c, user_row(young["user_id"]), cycle)
check("an 18-24 member cannot stand as a candidate (25 to 60 only)", not ok and "25 to 60" in why)
ok, why = election_core.nomination_eligible(c, user_row(kid["user_id"]), cycle)
check("minor cannot stand", not ok and why == minor_core.MSG_NOMINATE)
try:
    election_core.cast_head_approval_vote(c, user_row(kid["user_id"]), 999, True)
    check("head approval vote refused", False)
except minor_core.MinorNotAllowed:
    check("head approval vote refused", True)
try:
    election_core.initiate_people_vote(c, "village", VID_A, "T", "", kid["user_id"])
    check("calling a People's Vote refused", False)
except minor_core.MinorNotAllowed:
    check("calling a People's Vote refused", True)
c.close()
as_user(kid)
res = client.post("/api/election/vote", json={"council_id": 1, "approve": True})
check("head approval route answers 400, not 500", res.status_code == 400)
res = client.post("/api/election-history", json={})
check("saved party history refused (403)", res.status_code == 403)
res = client.post("/api/perception/country/O_AS_IND/vote", json={"vote": "pro"})
check("perception vote refused (400) with the age text", res.status_code == 400 and str(minor_core.VOTING_AGE) in res.get_json()["error"])

print("Board")
res = client.get("/api/board/village")
check("a minor can read the Board (view only)", res.status_code == 200)
res = client.post("/api/board/post", json={"content": "hello", "level": "village"})
check("Board post refused (403)", res.status_code == 403 and res.get_json()["error"] == minor_core.MSG_BOARD)
check("Board error has an error code", res.get_json().get("error_code") == "minor.board_at_18")
res = client.post("/api/board/comment", json={"post_id": 1, "text": "hi"})
check("Board comment refused", res.status_code == 403)
res = client.post("/api/board/vote", json={"post_id": 1, "value": 1})
check("Board vote refused", res.status_code == 403)
res = client.get("/api/board/pending")
check("no voting lock for a minor", res.status_code == 200 and not res.get_json().get("pending"))
res = client.post("/api/qpunch/volunteer", json={"skill": "teaching"})
check("Q-Punch volunteering refused", res.status_code == 403)
as_user(young)
res = client.post("/api/board/post", json={"content": "hello from an 18-24 member", "level": "village"})
check("an 18-24 member can post on the Board", res.status_code in (200, 201))
res = client.post("/api/perception/country/O_AS_IND/vote", json={"vote": "pro"})
check("an 18-24 member passes the perception vote's age rule",
      res.status_code == 200 or res.get_json().get("error") != minor_core.vote_message())
as_user(kid)
res = client.post("/api/referrer/apply", json={"note": "x"})
check("referrer application refused (business)", res.status_code == 403 and res.get_json()["error"] == minor_core.MSG_BUSINESS)
c = conn_()
try:
    case_core.register_supplier(c, kid["user_id"], "tutoring", VID_A, "village")
    check("supplier profile refused (business)", False)
except minor_core.MinorNotAllowed:
    check("supplier profile refused (business)", True)
c.close()
page = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("dashboard: minor keeps the Public tab (Board view only) and gets the card and Guardians link",
      'data-tab="public"' in page and "/me/guardians" in page and "qm-minor-card" in page)
as_user(stranger)
page = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("dashboard: adult keeps the Public tab and gets no Guardians link", 'data-tab="public"' in page and "/me/guardians" not in page)
as_user(founder)
res = client.post("/api/admin/staff/grant", json={"public_id": pid(kid), "location_id": "CS.DL.3"})
check("staff role refused for a minor", res.status_code == 400 and res.get_json()["error"] == minor_core.MSG_ROLE)

print("Guardians")
as_user(kid)
res = client.post("/api/minor/guardians", json={"public_id": pid(young)})
check("a 20-year-old can't be a guardian", res.status_code == 400 and "25" in res.get_json()["error"])
res = client.post("/api/minor/guardians", json={"public_id": pid(kid)})
check("can't be your own guardian", res.status_code == 400)
res = client.post("/api/minor/guardians", json={"public_id": pid(father)})
g_father = res.get_json()
check("close family with a consensual link: no council needed", res.status_code == 201 and g_father["basis"] == "close_family"
      and g_father["needs_council"] is False and g_father["relation"] == "Father")
res = client.post("/api/minor/guardians", json={"public_id": pid(neighbour)})
g_nb = res.get_json()
check("unrelated elder: chosen, needs the council", res.status_code == 201 and g_nb["basis"] == "chosen" and g_nb["needs_council"] is True)
c = conn_()
check("an invited guardian who hasn't accepted can't message the minor", not minor_core.contact_allowed(c, neighbour["user_id"], kid["user_id"]))
c.close()
res = client.post("/api/minor/guardians", json={"public_id": pid(stranger)})
check("at most 2 guardians", res.status_code == 400)
res = client.post("/api/minor/guardians", json={"public_id": pid(father)})
check("same elder twice refused", res.status_code == 400)
as_user(stranger)
res = client.post(f"/api/minor/guardians/{g_father['id']}/respond", json={"action": "accept"})
check("someone else can't answer the invite", res.status_code == 403)
as_user(father)
st = client.get("/api/minor/status").get_json()
check("guardian sees the invite", any(w["id"] == g_father["id"] and w["status"] == "invited" for w in st["wards"]))
res = client.post(f"/api/minor/guardians/{g_father['id']}/respond", json={"action": "accept"})
check("father accepts: active at once", res.status_code == 200 and res.get_json()["status"] == "active")
as_user(neighbour)
res = client.post(f"/api/minor/guardians/{g_nb['id']}/respond", json={"action": "accept"})
check("neighbour accepts: waits for the council", res.get_json()["status"] == "awaiting_council")
c = conn_()
check("...and still can't message the minor before the council confirms", not minor_core.contact_allowed(c, neighbour["user_id"], kid["user_id"]))
c.close()

c = conn_()
rows_nayak = office_core.rows_for(c, office_core.viewer_for(c, user_row(nayak["user_id"])), "minor")
rows_nayak_b = office_core.rows_for(c, office_core.viewer_for(c, user_row(nayak_b["user_id"])), "minor") \
    if office_core.QUEUES["minor"][2](office_core.viewer_for(c, user_row(nayak_b["user_id"]))) else []
check("village A's Nayak sees the guardian confirmation", any(r["source"] == "minor_guardian" and r["id"] == g_nb["id"] for r in rows_nayak))
check("a member with no role in village A does not", not any(r["id"] == g_nb["id"] for r in rows_nayak_b))
check("a covering Manager is not a stand-in where a council sits",
      minor_core.reviewer_role(c, user_row(manager["user_id"]), user_row(kid["user_id"])) is None)
check("the Mentor can always review", minor_core.reviewer_role(c, user_row(founder["user_id"]), user_row(kid["user_id"])) == "mentor")
check("a covering Manager is the stand-in where no council sits",
      minor_core.reviewer_role(c, user_row(manager["user_id"]), user_row(kid_b["user_id"])) == "manager")
c.close()
as_user(manager)
res = client.post(f"/api/office/minor/guardian/{g_nb['id']}/decide", json={"action": "approve"})
check("Manager can't confirm in a council village", res.status_code == 403)
as_user(nayak)
res = client.get(f"/api/office/minor/guardian/{g_nb['id']}")
check("detail shows ages and 'not in the Family Tree'", res.status_code == 200 and res.get_json()["guardian_age"] == 40 and res.get_json()["relation"] is None)
res = client.post(f"/api/office/minor/guardian/{g_nb['id']}/decide", json={"action": "approve", "note": "known family friend"})
check("Nayak confirms: active", res.status_code == 200 and res.get_json()["status"] == "active")
a = raw("SELECT * FROM staff_actions WHERE target_type = 'minor_guardian' AND target_id = ?", (str(g_nb["id"]),))
check("confirmation is in the audit log", a is not None and a["actor_role"] == "council" and a["action"] == "approve")

c = conn_()
minor_core.record_unilateral_link(c, father["user_id"], stranger["user_id"], None)
c.commit()
check("a unilateral tree link makes the family link unverified", not minor_core.is_consensual_link(c, kid["user_id"], father["user_id"]))
c.execute("DELETE FROM family_unilateral_links")
c.commit()
check("links claimed before tracking began are unverified",
      (c.execute("UPDATE minor_policy_meta SET value = '2999-01-01' WHERE key = 'family_link_tracking_since'"), c.commit(),
       not minor_core.is_consensual_link(c, kid["user_id"], father["user_id"]))[-1])
c.execute("UPDATE minor_policy_meta SET value = '2000-01-01' WHERE key = 'family_link_tracking_since'")
c.commit()
c.close()

print("Spending")
c = conn_()
wallet_core.mint_qoins(c, "user", str(kid["user_id"]), 100, "test grant")
wallet_core.mint_qoins(c, "user", str(kid2["user_id"]), 500, "test grant")
c.commit()
case1 = c.execute("INSERT INTO qumanity_cases (case_type, member_user_id, location_id, subject, status) VALUES ('commerce', ?, ?, 'Books', 'pending_payment')",
                  (kid["user_id"], VID_A)).lastrowid
case2 = c.execute("INSERT INTO qumanity_cases (case_type, member_user_id, location_id, subject, status) VALUES ('commerce', ?, ?, 'Shoes', 'pending_payment')",
                  (kid2["user_id"], VID_A)).lastrowid
other_case = c.execute("INSERT INTO qumanity_cases (case_type, member_user_id, location_id, subject, status) VALUES ('commerce', ?, ?, 'X', 'pending_payment')",
                       (stranger["user_id"], VID_A)).lastrowid
c.commit()
try:
    wallet_core.lock_escrow(c, case1, kid["user_id"], 30)
    check("a minor's spend without approval is refused", False)
except minor_core.MinorNotAllowed:
    check("a minor's spend without approval is refused", True)
c.rollback()
check("balance unchanged after the refusal", wallet_core.wallet_balance(c, "user", str(kid["user_id"])) == 100)
wallet_core.mint_qoins(c, "user", str(kid["user_id"]), 5, "earning still works")
c.commit()
check("a minor can still earn", wallet_core.wallet_balance(c, "user", str(kid["user_id"])) == 105)
c.close()

as_user(kid)
st = client.get("/api/minor/status").get_json()
check("status lists the open case to pay", any(x["id"] == case1 for x in st["open_cases"]))
res = client.post("/api/minor/spend", json={"amount": 30, "purpose": f"case:{other_case}"})
check("can't ask to pay someone else's case", res.status_code == 400)
res = client.post("/api/minor/spend", json={"amount": 30, "purpose": f"case:{case1}", "note": "school books"})
sp = res.get_json()
check("request goes to the guardians", res.status_code == 201 and sp["route"] == "guardian" and sp["ref"].startswith("MS-"))
res = client.post("/api/minor/spend", json={"amount": 30, "purpose": f"case:{case1}"})
check("one open request per purpose", res.status_code == 400)
as_user(stranger)
res = client.post(f"/api/minor/spend/{sp['id']}/decide", json={"action": "approve"})
check("a non-guardian can't approve", res.status_code == 403)
as_user(father)
st = client.get("/api/minor/status").get_json()
check("guardian sees the request and the ward's balance",
      any(r["id"] == sp["id"] for r in st["ward_requests"]) and any(w["balance"] == 105 for w in st["wards"]))
res = client.post(f"/api/minor/spend/{sp['id']}/decide", json={"action": "approve"})
check("guardian approves", res.status_code == 200 and res.get_json()["status"] == "approved")
c = conn_()
try:
    wallet_core.lock_escrow(c, case1, kid["user_id"], 31)
    check("a different amount is still refused", False)
except minor_core.MinorNotAllowed:
    check("a different amount is still refused", True)
c.rollback()
wallet_core.lock_escrow(c, case1, kid["user_id"], 30)
c.commit()
check("the approved spend goes through", wallet_core.wallet_balance(c, "user", str(kid["user_id"])) == 75)
check("the approval is used up", raw("SELECT status FROM minor_spend_requests WHERE id = ?", (sp["id"],))["status"] == "used")
try:
    wallet_core.lock_escrow(c, case1, kid["user_id"], 30)
    check("an approval works once", False)
except minor_core.MinorNotAllowed:
    check("an approval works once", True)
c.rollback()
c.close()

as_user(kid2)
res = client.post("/api/minor/spend", json={"amount": 150, "purpose": f"case:{case2}"})
check("no guardian: council can't take more than 100 at a time", res.status_code == 400 and "100" in res.get_json()["error"])
res = client.post("/api/minor/spend", json={"amount": 80, "purpose": f"case:{case2}"})
sp2 = res.get_json()
check("no guardian: request goes to the council", res.status_code == 201 and sp2["route"] == "council")
as_user(father)
res = client.post(f"/api/minor/spend/{sp2['id']}/decide", json={"action": "approve"})
check("another child's guardian can't decide it", res.status_code == 403)
as_user(nayika)
res = client.post(f"/api/office/minor/spend/{sp2['id']}/decide", json={"action": "approve"})
check("Nayika approves the council request", res.status_code == 200 and res.get_json()["status"] == "approved")
c = conn_()
c.execute("INSERT INTO minor_spend_requests (minor_user_id, amount, purpose, route, status, created_at, expires_at, decided_role, decided_at) "
          "VALUES (?, 100, 'case:0', 'council', 'used', ?, ?, 'council', ?)",
          (kid2["user_id"], dt.datetime.now(dt.timezone.utc).isoformat(), dt.datetime.now(dt.timezone.utc).isoformat(),
           dt.datetime.now(dt.timezone.utc).isoformat()))
case3 = c.execute("INSERT INTO qumanity_cases (case_type, member_user_id, location_id, subject, status) VALUES ('commerce', ?, ?, 'Bag', 'pending_payment')",
                  (kid2["user_id"], VID_A)).lastrowid
c.commit()
c.close()
as_user(kid2)
sp3 = client.post("/api/minor/spend", json={"amount": 30, "purpose": f"case:{case3}"}).get_json()
as_user(nayak)
res = client.post(f"/api/office/minor/spend/{sp3['id']}/decide", json={"action": "approve"})
check("council can't go past 200 a month for one member", res.status_code == 400 and "200" in res.get_json()["error"])
res = client.post(f"/api/office/minor/spend/{sp3['id']}/decide", json={"action": "decline", "note": "too much this month"})
check("council can still decline", res.status_code == 200 and res.get_json()["status"] == "declined")

print("Messages")
c = conn_()
check("minor and guardian may message", minor_core.contact_allowed(c, kid["user_id"], neighbour["user_id"]))
check("minor and family may message", minor_core.contact_allowed(c, kid["user_id"], father["user_id"]))
check("minor and their council may message", minor_core.contact_allowed(c, kid2["user_id"], nayak["user_id"]))
check("minor and a stranger may not", not minor_core.contact_allowed(c, kid["user_id"], stranger["user_id"]))
check("two adults always may", minor_core.contact_allowed(c, stranger["user_id"], neighbour["user_id"]))
try:
    social_core.send_message_request(c, stranger["user_id"], kid["user_id"], "hi")
    check("a stranger's message request is refused", False)
except minor_core.MinorNotAllowed as e:
    check("a stranger's message request is refused, without naming the age", str(e) == minor_core.MSG_CONTACT_OTHER)
try:
    social_core.send_message_request(c, kid["user_id"], stranger["user_id"], "hi")
    check("a minor's message to a stranger is refused", False)
except minor_core.MinorNotAllowed as e:
    check("a minor's message to a stranger is refused, with the reason", str(e) == minor_core.MSG_CONTACT_MINOR)
# An adult who links a child into their own tree without asking may not message them.
c = conn_()
s_node = family_core.create_node(c, stranger["user_id"], "Stranger", gender="male", claimed_user_id=stranger["user_id"])
empty = family_core.create_node(c, stranger["user_id"], "Child", gender="female")
now2 = dt.datetime.now(dt.timezone.utc).isoformat()
gid2 = c.execute("INSERT INTO family_groups (name, created_by_user_id, husband_node_id, created_at) VALUES ('S', ?, ?, ?)",
                 (stranger["user_id"], s_node, now2)).lastrowid
for n in (s_node, empty):
    c.execute("INSERT INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
              (gid2, n, stranger["user_id"], now2))
c.commit()
family_core.link_node_to_user(c, stranger["user_id"], empty, pid(kid_b))
c.commit()
check("the one-sided link is in the minor's tree", minor_core.family_relation(c, kid_b["user_id"], stranger["user_id"]) is not None)
check("...and is logged as one-sided", raw("SELECT COUNT(*) AS n FROM family_unilateral_links WHERE target_user_id = ?", (kid_b["user_id"],))["n"] >= 1)
check("an adult who linked a child into their tree without asking may not message them",
      not minor_core.contact_allowed(c, stranger["user_id"], kid_b["user_id"]))
# Links from before tracking began: close family yes, anyone else no.
saved_since = raw("SELECT value FROM minor_policy_meta WHERE key = 'family_link_tracking_since'")["value"]
raw_exec("UPDATE minor_policy_meta SET value = ? WHERE key = 'family_link_tracking_since'",
         ((dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat(),))
check("a close-family link from before tracking still allows messages", minor_core.family_contact_ok(c, kid["user_id"], father["user_id"]))
_real_rel = minor_core.family_relation
minor_core.family_relation = lambda conn, a, b: {"key": "cousin", "label": "Cousin", "inferred": False, "via_spouse": False}
check("a distant link from before tracking does not", not minor_core.family_contact_ok(c, kid["user_id"], father["user_id"]))
minor_core.family_relation = _real_rel
check("a pre-tracking one-sided link still does not", not minor_core.contact_allowed(c, stranger["user_id"], kid_b["user_id"]))
raw_exec("UPDATE minor_policy_meta SET value = ? WHERE key = 'family_link_tracking_since'", (saved_since,))
c.close()

print("Ending links and turning 18")
as_user(kid)
res = client.post(f"/api/minor/guardians/{g_nb['id']}/end")
check("the minor can end a guardian link", res.status_code == 200 and res.get_json()["status"] == "ended")
c = conn_()
check("dob change 17 -> 19 crosses 18", minor_core.dob_change_lines(years_ago(17), years_ago(19)) == {"lines": [18], "direction": "up"})
check("dob change 30 -> 16 crosses 25 and 18", minor_core.dob_change_lines(years_ago(30), years_ago(16)) == {"lines": [18, 25], "direction": "down"})
check("dob change 24 -> 25 crosses 25", minor_core.dob_change_lines(years_ago(24), years_ago(25)) == {"lines": [25], "direction": "up"})
check("dob change 30 -> 31 and 19 -> 22 cross nothing", minor_core.dob_change_lines(years_ago(30), years_ago(31)) is None
      and minor_core.dob_change_lines(years_ago(19), years_ago(22)) is None)
c.close()

# A date-of-birth change across 18 or 25 needs two different staff members (M9).
raw_exec("INSERT INTO profile_change_requests (user_id, fields_json, reason, status, request_type) VALUES (?, ?, ?, 'pending', 'edit')",
         (stranger["user_id"], json.dumps({"dob": years_ago(24)}), "typo in my birth year"))
pc_id = raw("SELECT MAX(id) AS id FROM profile_change_requests")["id"]
as_user(founder)
res = client.get(f"/api/admin/profile-changes/{pc_id}")
check("profile change detail shows the age line crossed", res.status_code == 200
      and res.get_json()["age_change"] == {"lines": [25], "direction": "down"} and res.get_json()["age_check"] is None)
res = client.post(f"/api/admin/profile-changes/{pc_id}/decide", json={"approve": True})
check("first approval is saved and the change waits (202)", res.status_code == 202 and res.get_json()["status"] == "awaiting_second")
check("...the date of birth has not changed yet", user_row(stranger["user_id"])["dob"] == years_ago(33)
      and raw("SELECT status FROM profile_change_requests WHERE id = ?", (pc_id,))["status"] == "pending")
check("...and the first approval is audited", raw("SELECT COUNT(*) AS n FROM staff_actions WHERE action = 'first_approve' AND target_id = ?", (pc_id,))["n"] == 1)
res = client.post(f"/api/admin/profile-changes/{pc_id}/decide", json={"approve": True})
check("the same staff member approving again still waits", res.status_code == 202 and user_row(stranger["user_id"])["dob"] == years_ago(33))
check("the first approver does not see it in Under-18 requests",
      not [i for i in client.get("/api/office/queue/minor").get_json().get("items", []) if i["source"] == "minor_age_check"])
chk_id = raw("SELECT id FROM minor_age_checks WHERE profile_change_id = ?", (pc_id,))["id"]
res = client.post(f"/api/office/minor/age_check/{chk_id}/decide", json={"action": "approve"})
check("the first approver cannot give the second approval", res.status_code == 403)
as_user(nayak_b)
res = client.get(f"/api/office/minor/age_check/{chk_id}")
check("another village's head cannot see it", res.status_code == 403)
as_user(nayak)
rows = client.get("/api/office/queue/minor").get_json().get("items", [])
check("the member's village head sees it in Under-18 requests", any(r["source"] == "minor_age_check" and r["id"] == chk_id for r in rows))
res = client.post(f"/api/office/minor/age_check/{chk_id}/decide", json={"action": "approve", "note": "checked the certificate"})
check("the village head gives the second approval", res.status_code == 200 and res.get_json()["status"] == "approved")
check("...audited", raw("SELECT COUNT(*) AS n FROM staff_actions WHERE target_type = 'minor_age_check' AND target_id = ?", (chk_id,))["n"] == 1)
check("...and the profile is still unchanged until applied", user_row(stranger["user_id"])["dob"] == years_ago(33))
as_user(founder)
res = client.post(f"/api/admin/profile-changes/{pc_id}/decide", json={"approve": True})
check("approving again in Profile changes applies it", res.status_code == 200 and user_row(stranger["user_id"])["dob"] == years_ago(24))
raw_exec("INSERT INTO profile_change_requests (user_id, fields_json, reason, status, request_type) VALUES (?, ?, ?, 'pending', 'edit')",
         (stranger["user_id"], json.dumps({"dob": years_ago(17)}), "x"))
pc2 = raw("SELECT MAX(id) AS id FROM profile_change_requests")["id"]
client.post(f"/api/admin/profile-changes/{pc2}/decide", json={"approve": True})
res = client.post(f"/api/admin/profile-changes/{pc2}/decide", json={"approve": False, "note": "no proof"})
check("rejecting closes the second-approval request", res.status_code == 200
      and raw("SELECT status FROM minor_age_checks WHERE profile_change_id = ?", (pc2,))["status"] == "void")
set_dob(stranger, years_ago(33))
set_dob(kid, years_ago(18))
c = conn_()
check("on the 18th birthday the guardian list is empty", minor_core.active_guardian_ids(c, kid["user_id"]) == [])
ok, why = election_core.voting_eligible(c, user_row(kid["user_id"]), cycle)
check("on the 18th birthday the vote opens only if the voting age is 18", (why != VOTE_MSG) == (minor_core.VOTING_AGE <= 18))
wallet_core.debit_qoins(c, "user", str(kid["user_id"]), 5, "spend as an adult")
c.commit()
check("on the 18th birthday spending needs no approval", wallet_core.wallet_balance(c, "user", str(kid["user_id"])) == 70)
result = minor_core.sweep(c)
check("the daily sweep closes the old guardian link", result["links_ended"] >= 1
      and raw("SELECT end_reason FROM minor_guardians WHERE id = ?", (g_father["id"],))["end_reason"] == "turned_18")
c.close()
as_user(kid)
res = client.post("/api/board/post", json={"content": "first post at 18", "level": "village"})
check("on the 18th birthday posting on the Board opens", res.status_code in (200, 201))

print("Data download and erasure")
as_user(kid)
bundle = client.get("/api/me/export").get_json()
check("the data download carries the member's guardian links and spend requests",
      "guardians" in bundle and "qoin_spend_requests" in bundle and len(bundle["guardians"]) >= 1)
c = conn_()
import data_rights_core  # noqa: E402
req = data_rights_core.request_erasure(c, kid["user_id"])
data_rights_core.erase(c, req["id"], founder["user_id"])
c.close()
check("erasing the account deletes its guardian links and spend requests",
      raw("SELECT COUNT(*) AS n FROM minor_guardians WHERE minor_user_id = ?", (kid["user_id"],))["n"] == 0
      and raw("SELECT COUNT(*) AS n FROM minor_spend_requests WHERE minor_user_id = ?", (kid["user_id"],))["n"] == 0)

print("Demo accounts")
raw_exec("UPDATE users SET is_demo = 1 WHERE id = ?", (kid2["user_id"],))
c = conn_()
check("a demo account under 18 is not blocked", minor_core.consume_spend_approval(c, kid2["user_id"], 5, None) is None)
c.close()
raw_exec("UPDATE users SET is_demo = 0 WHERE id = ?", (kid2["user_id"],))

logout()
print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL PASS")
