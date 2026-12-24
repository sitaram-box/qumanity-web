"""Council stamp system (2026-12-24): stamp codes per role (QA-/QM-/QN-/QNK-/QMT-/QF-), who may
issue, revoke and replace them, the approval record that makes a card valid (holder only, scope,
location band, Account ID cross-check, own card refused), term ends and ended roles, misuse
flagging, the audit log, and the Back Office Stamps tool.

Standalone script like the other tests here. Run with: python3 tests/test_stamps.py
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

import case_core  # noqa: E402
import stamp_core  # noqa: E402

today = dt.date.today()
VILLAGE_X = dict(VILLAGE_A, tehsil={"id": "CS.DL.3.5", "name": "Other Tehsil"},
                 village={"id": "CS.DL.3.5.1A", "name": "Other Tehsil Village"})
VID_X = VILLAGE_X["village"]["id"]
ODISHA = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
          "zone": {"id": "IND/ES", "name": "East State"}, "state": {"id": "ES.OR", "name": "Odisha"},
          "district": {"id": "ES.OR.D", "name": "Puri"}, "tehsil": {"id": "ES.OR.D.12", "name": "Puri"},
          "village": {"id": "ES.OR.D.12.3F", "name": "Puri Village"}}

founder = register("Founder", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = founder["private_code"]
manager = register("Manager", VILLAGE_A)
agent = register("Agent", VILLAGE_A)            # village A, tehsil CS.DL.3.4
agent_x = register("Other Agent", VILLAGE_X)    # village X, tehsil CS.DL.3.5
agent_or = register("Odisha Agent", VILLAGE_A)
nayak = register("Nayak", VILLAGE_A)
nayika = register("Nayika", VILLAGE_A)
member = register("Member", VILLAGE_A)
member_b = register("Member B", VILLAGE_B)      # same tehsil, other village
member_x = register("Member X", VILLAGE_X)      # other tehsil
member_jp = register("Japan Member", VILLAGE_A)
plain = register("Plain", VILLAGE_A)

raw_exec("UPDATE users SET present_location_json = ? WHERE id = ?", (json.dumps(JAPAN_LOC), member_jp["user_id"]))
raw_exec("UPDATE users SET present_location_json = ? WHERE id = ?", (json.dumps(ODISHA), agent_or["user_id"]))

conn = dbmod.get_db()
case_core.ensure_tables(conn)
conn.close()
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)", (agent["user_id"], VID_A))
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)", (agent_x["user_id"], VID_X))
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, 'ES.OR.D.12.3F', 'village', 1)", (agent_or["user_id"],))
TERM_END = (today + dt.timedelta(days=200)).isoformat()
raw_exec(
    "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, "
    "nomination_end, voting_start, voting_end, status) VALUES (99, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
    (VID_A, (today - dt.timedelta(days=60)).isoformat(), (today - dt.timedelta(days=50)).isoformat(),
     (today - dt.timedelta(days=45)).isoformat(), (today - dt.timedelta(days=35)).isoformat()),
)
COUNCIL_ID = raw_exec(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
    "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, ?, 99, ?, ?)",
    (VID_A, nayak["user_id"], nayika["user_id"], (today - dt.timedelta(days=5)).isoformat(), TERM_END),
)
login(founder["private_code"])
res = client.post("/api/admin/staff/grant", json={"public_id": user_row(manager["user_id"])["public_id_12"], "location_id": "CS.DL.3"})
assert res.status_code == 201, res.get_data(as_text=True)
logout()


def pid(u):
    return user_row(u["user_id"])["public_id_12"]


def issue(role, who, **extra):
    return client.post("/api/office/stamps", json={"role": role, "public_id": pid(who), **extra})


def verify(code, who, **extra):
    return client.post("/api/office/verify", json={"stamp_code": code, "public_id": pid(who), **extra})


print("Codes")
check("region: ES.OR... -> OR", stamp_core.region_for("agent", "ES.OR.D.12.3F") == "OR")
check("region: Manager for zone IND/CS -> IN", stamp_core.region_for("manager", "IND/CS") == "IN")
check("region: Manager for Earth -> GL", stamp_core.region_for("manager", "EARTH") == "GL")
check("region: Mentor and Founder codes have no state", stamp_core.region_for("mentor", "EARTH") == "" and stamp_core.region_for("founder", "EARTH") == "")
check("code pattern accepts QA-OR-0007, QNK-OR-0012, QMT-0001, QF-0001",
      all(stamp_core.CODE_RE.match(c) for c in ("QA-OR-0007", "QNK-OR-0012", "QMT-0001", "QF-0001")))
check("code pattern refuses QA-0007 and QF-OR-0001", not stamp_core.CODE_RE.match("QA-0007") and not stamp_core.CODE_RE.match("QF-OR-0001"))

print("Access")
login(plain["private_code"])
check("plain member: Stamps API refused", client.get("/api/office/stamps").status_code == 403)
logout()
login(agent["private_code"])
check("Agent sees the Stamps tool", any(t["key"] == "stamps" for t in client.get("/api/office/me").get_json()["tools"]))
d = client.get("/api/office/stamps").get_json()
check("Agent has no stamp yet and may issue none", d["mine"] == [] and d["can_issue"] == [])
check("Agent can't issue a stamp", issue("agent", agent).status_code == 403)
logout()

print("Issuing")
login(founder["private_code"])
r = issue("founder", founder)
F = r.get_json()
check("Founder seal is QF-0001, kumkum red, Earth", r.status_code == 201 and F["stamp_code"] == "QF-0001"
      and F["ink"] == "kumkum red" and F["scope_location_id"] == "EARTH")
check("second Founder seal refused while the first is live", issue("founder", founder).status_code == 400)
check("a non-founder can't hold the Founder seal", issue("founder", agent).status_code == 400)
r = issue("agent", agent, preview=True)
check("preview names the code without saving", r.status_code == 200 and r.get_json()["stamp_code"] == "QA-DL-0001"
      and raw("SELECT COUNT(*) FROM role_stamps WHERE stamp_code = 'QA-DL-0001'")[0] == 0)
A = issue("agent", agent).get_json()
check("Agent stamp QA-DL-0001 for village A, blue, band", A["stamp_code"] == "QA-DL-0001" and A["ink"] == "blue"
      and A["band"] is True and A["scope_location_id"] == VID_A)
check("someone who isn't an Agent can't get an Agent stamp", issue("agent", plain).status_code == 400)
N = issue("nayak", nayak).get_json()
check("Nayak stamp QN-DL-0001, green, ends with the term", N["stamp_code"] == "QN-DL-0001" and N["ink"] == "green"
      and N["valid_until"] == TERM_END)
K = issue("nayika", nayika).get_json()
check("Nayika stamp QNK-DL-0001", K["stamp_code"] == "QNK-DL-0001")
check("Nayak can't get a Nayika stamp", issue("nayika", nayak).status_code == 400)
M = issue("manager", manager).get_json()
check("Manager stamp QM-DL-0001 for District CS.DL.3, violet, no band", M["stamp_code"] == "QM-DL-0001"
      and M["ink"] == "violet" and M["band"] is False and M["scope_location_id"] == "CS.DL.3")
O = issue("agent", agent_or).get_json()
check("Odisha Agent starts its own series: QA-OR-0001", O["stamp_code"] == "QA-OR-0001")
logout()

login(manager["private_code"])
r = issue("agent", agent_x)
X = r.get_json()
check("Manager issues an Agent stamp in their District: QA-DL-0002", r.status_code == 201 and X["stamp_code"] == "QA-DL-0002")
check("Manager can't issue a Manager stamp", issue("manager", manager).status_code == 403)
check("Manager sees the stamps in their area, not Odisha's",
      {s["stamp_code"] for s in client.get("/api/office/stamps").get_json()["managed"]} >= {"QA-DL-0001", "QA-DL-0002"}
      and "QA-OR-0001" not in {s["stamp_code"] for s in client.get("/api/office/stamps").get_json()["managed"]})
check("Manager can't revoke the Odisha stamp", client.post("/api/office/stamps/QA-OR-0001/revoke", json={"reason": "lost"}).status_code == 403)
logout()

print("Recording a stamped card")
login(agent["private_code"])
d = client.get("/api/office/stamps").get_json()
check("Agent now sees their own stamp, approving cards", [s["stamp_code"] for s in d["mine"]] == ["QA-DL-0001"] and d["mine"][0]["status"] == "active")
r = verify("QA-DL-0001", member, location_band=VID_A, preview=True)
check("preview names the member and place", r.status_code == 200 and r.get_json()["member"]["location_id"] == VID_A)
check("band missing is refused", verify("QA-DL-0001", member).status_code == 400)
r = verify("QA-DL-0001", member, location_band="CS.DL.3.4.1B")
check("band set to the wrong village is refused and names the right one", r.status_code == 400 and VID_A in r.get_json()["error"])
check("Account ID on the card that isn't the member's is refused",
      verify("QA-DL-0001", member, location_band=VID_A, account_id="999-ZZ-GMA2-ZFL-CS.DL.3.4.1A").status_code == 400)
acct = user_row(member["user_id"])["account_id"]
r = verify("QA-DL-0001", member, location_band=" cs.dl.3.4.1a ", account_id="O_AS_IND/" + (acct or ""), card_display_id="qc-000123")
check("correct band (any case/spaces) and Account ID: recorded", r.status_code == 201)
u = user_row(member["user_id"])
check("member is cached as verified by QA-DL-0001 / agent", u["verification_status"] == "verified"
      and u["verified_by_stamp_code"] == "QA-DL-0001" and u["verified_by_role"] == "agent" and u["verified_by_user_id"] == agent["user_id"])
check("approval row keeps band, card number and member place",
      raw("SELECT location_id_stamped, card_display_id, member_location_id FROM member_verifications WHERE user_id = ?",
          (member["user_id"],))[:] == (VID_A, "QC-000123", VID_A))
r = verify("QA-DL-0001", member_b, location_band=VID_B)
check("same-tehsil village (D7): allowed", r.status_code == 201)
r = verify("QA-DL-0001", member_x, location_band=VID_X)
check("other tehsil: refused", r.status_code == 403)
check("Global Account member: refused for an Agent", verify("QA-DL-0001", member_jp, location_band="O_AS_JPN").status_code == 403)
check("someone else's stamp code: refused", verify("QN-DL-0001", member, location_band=VID_A).status_code == 403)
check("unknown code: 404", verify("QA-DL-0999", member, location_band=VID_A).status_code == 404)
check("own card: refused", verify("QA-DL-0001", agent, location_band=VID_A).status_code == 403)
r = client.get("/api/office/members/" + pid(member) + "/verification")
check("member record: card valid, approved with QA-DL-0001", r.status_code == 200 and r.get_json()["card_valid"] is True
      and r.get_json()["current"]["stamp_code"] == "QA-DL-0001")
check("member outside the Agent's area: record refused", client.get("/api/office/members/" + pid(member_x) + "/verification").status_code == 403)
logout()

login(agent_x["private_code"])
check("Agent of village X approves member X", verify("QA-DL-0002", member_x, location_band=VID_X).status_code == 201)
check("Agent of village X can't approve village A (other tehsil)", verify("QA-DL-0002", member, location_band=VID_A).status_code == 403)
logout()

login(nayak["private_code"])
r = verify("QN-DL-0001", member, location_band=VID_A, outcome="rejected", note="photo did not match")
check("Nayak records a turned-down card; it replaces the earlier approval", r.status_code == 201
      and user_row(member["user_id"])["verification_status"] == "rejected")
check("Nayak can't approve another village", verify("QN-DL-0001", member_b, location_band=VID_B).status_code == 403)
check("Nayak approves again: verified", verify("QN-DL-0001", member, location_band=VID_A).status_code == 201)
check("history keeps all three, older ones superseded",
      raw("SELECT COUNT(*) FROM member_verifications WHERE user_id = ? AND status = 'superseded'", (member["user_id"],))[0] == 2)
logout()

login(manager["private_code"])
r = verify("QM-DL-0001", member_b)
check("Manager stamp needs no band and approves in the District", r.status_code == 201 and r.get_json()["location_id_stamped"] is None)
check("Manager stamp can't approve the Global member", verify("QM-DL-0001", member_jp).status_code == 403)
logout()

login(founder["private_code"])
check("Founder seal approves a Global Account member", verify("QF-0001", member_jp).status_code == 201)
check("Founder seal approves anyone in India", verify("QF-0001", member_x).status_code == 201)
logout()

print("Revoking and replacing")
login(founder["private_code"])
r = client.post("/api/office/stamps/QA-DL-0001/replace", json={"reason": "lost", "note": "left on the bus"})
R = r.get_json()
check("lost: QA-DL-0001 revoked, replaced by QA-DL-0003", r.status_code == 201 and R["old"]["status"] == "revoked"
      and R["new"]["stamp_code"] == "QA-DL-0003" and R["old"]["replaced_by_code"] == "QA-DL-0003")
check("lost: earlier approvals stand (nothing flagged)", R["old"]["approvals_flagged"] == 0
      and raw("SELECT COUNT(*) FROM member_verifications WHERE stamp_code = 'QA-DL-0001' AND status = 'flagged'")[0] == 0)
d = client.get("/api/office/stamps/QA-DL-0001").get_json()
check("lookup: holder, revoked, reason, cards it approved", d["status"] == "revoked" and d["revoke_reason"] == "lost"
      and d["holder"]["name"].startswith("Agent") and len(d["approved_members"]) == 2)
check("revoke reason must be one of the list", client.post("/api/office/stamps/QA-DL-0002/revoke", json={"reason": "bored"}).status_code == 400)
r = client.post("/api/office/stamps/QA-DL-0002/revoke", json={"reason": "misuse"})
check("misuse: only current approvals are flagged (member X's was already replaced by the Founder's)",
      r.status_code == 200 and r.get_json()["approvals_flagged"] == 0
      and user_row(member_x["user_id"])["verification_status"] == "verified")
logout()

# A member whose CURRENT approval came from a misused stamp goes back to reverify.
login(agent["private_code"])
check("old lost code no longer approves", verify("QA-DL-0001", plain, location_band=VID_A).status_code == 400)
check("replacement code approves", verify("QA-DL-0003", plain, location_band=VID_A).status_code == 201)
logout()
login(founder["private_code"])
client.post("/api/office/stamps/QA-DL-0003/revoke", json={"reason": "misuse"})
check("misuse after approval: member set to reverify", user_row(plain["user_id"])["verification_status"] == "reverify")
r = client.get("/api/office/members/" + pid(plain) + "/verification").get_json()
check("misuse after approval: card not valid, approval flagged", r["card_valid"] is False and r["current"]["status"] == "flagged")
r = issue("agent", agent)
check("new stamp after revocation gets the next number, never a reused one", r.status_code == 201 and r.get_json()["stamp_code"] == "QA-DL-0004")
logout()

print("Ended roles and terms")
raw_exec("UPDATE agents SET is_active = 0 WHERE user_id = ?", (agent["user_id"],))
login(agent["private_code"])
check("deactivated Agent (no other role) has no Back Office stamps", client.get("/api/office/stamps").status_code == 403)
logout()
login(founder["private_code"])
check("deactivated Agent's stamp status is role_ended", client.get("/api/office/stamps/QA-DL-0004").get_json()["status"] == "role_ended")
logout()
raw_exec("UPDATE agents SET is_active = 1 WHERE user_id = ?", (agent["user_id"],))

past = (today - dt.timedelta(days=1)).isoformat()
raw_exec("UPDATE village_council SET leadership_end = ? WHERE rowid = ?", (past, COUNCIL_ID))
raw_exec("UPDATE role_stamps SET valid_until = ? WHERE stamp_code = 'QN-DL-0001'", (past,))
raw_exec(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
    "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2027, ?, NULL, 99, ?, ?)",
    (VID_A, nayak["user_id"], today.isoformat(), (today + dt.timedelta(days=364)).isoformat()),
)
login(nayak["private_code"])
r = verify("QN-DL-0001", member_b, location_band=VID_A)
check("Nayak's old-term stamp no longer approves", r.status_code in (400, 403))
logout()
login(founder["private_code"])
r = issue("nayak", nayak)
check("re-elected Nayak gets the new term's code QN-DL-0002; the old one closes as role ended",
      r.status_code == 201 and r.get_json()["stamp_code"] == "QN-DL-0002"
      and raw("SELECT revoke_reason FROM role_stamps WHERE stamp_code = 'QN-DL-0001'")[0] == "role_ended")
logout()

print("Audit log")
acts = {r[0] for r in [raw("SELECT action FROM staff_actions WHERE action = ?", (a,)) or (None,) for a in
                       ("issue_stamp", "revoke_stamp", "verify_member", "reject_member")]}
check("issue, revoke, approve and turn-down are all on the audit log", acts == {"issue_stamp", "revoke_stamp", "verify_member", "reject_member"})
check("no stamp code is a member's Private ID or Public ID",
      raw("SELECT COUNT(*) FROM role_stamps s JOIN users u ON s.stamp_code LIKE '%' || u.private_id_9digit || '%' "
          "OR s.stamp_code LIKE '%' || u.public_id_12 || '%'")[0] == 0)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All stamp checks passed.")
