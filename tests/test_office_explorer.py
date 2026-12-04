"""Back Office Location Explorer (2026-12-04, Search plan step 4): who gets the tool, opening a
board through POST /api/office/explorer/open (and the staff_actions row each open writes), the
Account ID chain only for staff whose area covers the person, the embedded /explore page, and
that the old Location Board Explorer routes and script are gone.

Standalone script like the other tests here. Run with: python3 tests/test_office_explorer.py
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
_seed_conn.commit()
_seed_conn.close()


FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()

# Location IDs typed by staff (Manager grants) resolve through the place index since 2026-12-04;
# build it up front instead of racing the app's background build.
import search_core  # noqa: E402
_idx = dbmod.get_db()
search_core.ensure_index(_idx, force=True, background=False)
_idx.close()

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

today = dt.date.today()
ODISHA = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/ES", "name": "East State"}, "state": {"id": "ES.OR", "name": "Odisha"},
    "district": {"id": "ES.OR.D", "name": "Puri"}, "tehsil": {"id": "ES.OR.D.1", "name": "Puri"},
    "village": {"id": "ES.OR.D.1.1", "name": "Puri"},
}
raw_exec("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('ES.OR.D.1.1', 'ES.OR.D.1', 'Puri')")
_idx = dbmod.get_db()
search_core.ensure_index(_idx, force=True, background=False)
_idx.close()

mentor = register("Mentor", VILLAGE_B)
os.environ["QM_ADMIN_PRIVATE_IDS"] = mentor["private_code"]
head = register("Head", VILLAGE_A)
manager = register("Manager", VILLAGE_A)
agent = register("Agent", VILLAGE_A)
member = register("Member", VILLAGE_A)
far = register("Far", ODISHA)

raw_exec(
    "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, "
    "nomination_end, voting_start, voting_end, status) VALUES (99, ?, 'Aries', 'Fire', 2026, ?, ?, ?, ?, 'closed')",
    (VID_A, (today - dt.timedelta(days=60)).isoformat(), (today - dt.timedelta(days=50)).isoformat(),
     (today - dt.timedelta(days=45)).isoformat(), (today - dt.timedelta(days=35)).isoformat()),
)
raw_exec(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, female_head_user_id, "
    "election_cycle_id, leadership_start, leadership_end) VALUES (?, 'Aries', 2026, ?, NULL, 99, ?, ?)",
    (VID_A, head["user_id"], (today - dt.timedelta(days=5)).isoformat(), (today + dt.timedelta(days=20)).isoformat()),
)
conn = dbmod.get_db()
case_core.ensure_tables(conn)
conn.close()
raw_exec("INSERT INTO agents (user_id, location_id, location_level, is_active) VALUES (?, ?, 'village', 1)", (agent["user_id"], VID_A))
login(mentor["private_code"])
res = client.post("/api/admin/staff/grant", json={"public_id": user_row(manager["user_id"])["public_id_12"], "location_id": "cs.dl.3"})
check("Manager grant still resolves a typed Location ID (now through the place index)", res.status_code == 201)
res = client.post("/api/admin/staff/grant", json={"public_id": user_row(agent["user_id"])["public_id_12"], "location_id": "NOT.A.PLACE"})
check("a grant for an unknown Location ID is refused", res.status_code == 400)
logout()


def tools():
    res = client.get("/api/office/me")
    if res.status_code != 200:
        return None
    return [t["key"] for t in res.get_json()["tools"]]


def open_board(location_id, **extra):
    res = client.post("/api/office/explorer/open", json=dict(location_id=location_id, **extra))
    return res.status_code, res.get_json()


def log_rows():
    conn = dbmod.get_db()
    rows = conn.execute("SELECT * FROM staff_actions WHERE action = 'open_board' ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def account_of(reg):
    return raw("SELECT account_id FROM account_ids WHERE user_id = ? AND is_current = 1", (reg["user_id"],))[0]


print("Who gets the tool")
login(mentor["private_code"])
check("Mentor has the Location Explorer", "explorer" in tools())
logout()
login(manager["private_code"])
check("Manager has the Location Explorer", "explorer" in tools())
logout()
login(head["private_code"])
check("Nayak has the Location Explorer", "explorer" in tools())
logout()
login(agent["private_code"])
check("Agent does not", "explorer" not in tools())
code, _ = open_board("CS.DL.3.4.1A")
check("Agent cannot open a board through the Explorer (403)", code == 403)
logout()
login(member["private_code"])
check("plain member has no Back Office", tools() is None)
code, _ = open_board("CS.DL.3.4.1A")
check("plain member cannot use the Explorer route (403)", code == 403)
logout()
check("no open was logged for refused calls", log_rows() == [])

print("Opening boards writes the audit log")
login(mentor["private_code"])
code, d = open_board("ES.OR.D.1.1", source="search")
check("Mentor opens a village anywhere", code == 200 and d["place"]["id"] == "ES.OR.D.1.1" and d["place"]["label"] == "Village")
check("answer is the embedded read-only page", d["url"] == "/explore/ES.OR.D.1.1?embed=1")
rows = log_rows()
check("one staff_actions row", len(rows) == 1)
r = rows[0]
after = json.loads(r["after_json"])
check("row: actor, role, target and location",
      r["actor_user_id"] == mentor["user_id"] and r["actor_role"] == "mentor" and r["target_type"] == "location"
      and r["target_id"] == "ES.OR.D.1.1" and r["location_id"] == "ES.OR.D.1.1")
check("row: level, name and source recorded", after == {"level": "village", "name": "Puri", "source": "search", "via": None})
code, d = open_board("cs.dl.3")
check("lower-case id opens and is logged under the stored id", code == 200 and log_rows()[-1]["target_id"] == "CS.DL.3")
code, d = open_board("IND/CS", source="breadcrumb")
check("zone id with a slash; breadcrumb source kept",
      code == 200 and json.loads(log_rows()[-1]["after_json"])["source"] == "breadcrumb")
code, d = open_board("EARTH", source="made-up")
check("Earth opens; unknown source stored as 'search'", code == 200 and json.loads(log_rows()[-1]["after_json"])["source"] == "search")
n = len(log_rows())
code, d = open_board("NOT.A.PLACE")
check("unknown Location ID is a 404 and is not logged", code == 404 and len(log_rows()) == n)
code, d = open_board("")
check("missing location_id is a 400", code == 400)
res = client.get("/api/admin/audit", query_string={"action": "open_board"})
check("the Audit log tool lists the opens", res.status_code == 200 and len(res.get_json()["actions"]) == len(log_rows()))

print("Embedded page")
html = client.get("/explore/CS.DL.3.4.1A?embed=1").get_data(as_text=True)
check("embed page has no header and is marked for the Back Office", 'class="ex-header"' not in html and 'data-embed="1"' in html)
res = client.get("/explore/cs.dl.3.4.1a?embed=1")
check("lower-case embed id redirects and keeps embed", res.status_code == 302 and res.headers["Location"].endswith("/explore/CS.DL.3.4.1A?embed=1"))
html = client.get("/explore/CS.DL.3.4.1A").get_data(as_text=True)
check("normal page still has its header", 'class="ex-header"' in html and "data-embed" not in html)

print("Account ID chain")
res = client.get("/api/search", query_string={"q": account_of(member)})
p = res.get_json()["people"][0]
check("Mentor gets the Zone-to-Village chain", p.get("chain", {}).get("village", {}).get("id") == "CS.DL.3.4.1A"
      and p["chain"]["zone"]["id"] == "IND/CS")
logout()
login(manager["private_code"])
p = client.get("/api/search", query_string={"q": account_of(member)}).get_json()["people"][0]
check("District Manager gets the chain for someone in their District", p.get("chain", {}).get("district", {}).get("id") == "CS.DL.3")
p = client.get("/api/search", query_string={"q": account_of(far)}).get_json()["people"][0]
check("but not for someone in Odisha", "chain" not in p)
code, d = open_board("CS.DL.3.4.1A", source="chain", via=account_of(member))
check("opening from the chain logs the Account ID it came through",
      code == 200 and json.loads(log_rows()[-1]["after_json"])["via"] == account_of(member)
      and log_rows()[-1]["actor_role"] == "manager")
logout()
login(agent["private_code"])
p = client.get("/api/search", query_string={"q": account_of(member)}).get_json()["people"][0]
check("an Agent never gets the chain", "chain" not in p)
logout()

print("The old Location Board Explorer is gone")
login(mentor["private_code"])
check("POST /api/admin/lbe/resolve is gone", client.post("/api/admin/lbe/resolve", json={"query": "CS.DL.3.4.1A"}).status_code == 404)
check("POST /api/admin/lbe/log-event is gone", client.post("/api/admin/lbe/log-event", json={}).status_code == 404)
check("GET /api/admin/viewable-locations is gone", client.get("/api/admin/viewable-locations").status_code == 404)
check("POST /api/admin/board/village is gone", client.post("/api/admin/board/village", json={}).status_code == 404)
check("multiview.js is gone", client.get("/static/js/multiview.js").status_code == 404)
html = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("dashboard has no LBE modal, dock or board template",
      all(x not in html for x in ('id="qm-explorer-modal"', 'id="qm-dock"', 'qm-dock-board-template', 'lbe-search-input')))
check("the members' own boards still render", 'id="bd-global-board"' in html and 'id="bd-public-board"' in html)
logout()

os.unlink(_DB_PATH)
try:
    os.unlink(search_core.index_path())
except OSError:
    pass
print()
if FAILS:
    print(f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("All checks PASSED.")
