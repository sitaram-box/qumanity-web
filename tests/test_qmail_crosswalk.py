"""Q-Mail to a retired council address (India revenue-geography plan, Phase B prerequisite,
2026-12-14). Before any village or tehsil is merged, mail sent to the old council address of a
retired place must reach the council of the place that replaced it, through location_id_history.

Checks: resolve_address follows an approved crosswalk row (and ignores a proposed one); compose
lands the message in the SURVIVING council's queue; the sender's Sent list and thread still show
the address they typed; a message written before the merge keeps its address after the merge
re-points its location_id (migration 065 backfill); the surviving council's heads are the
recipients; a retired place never gets a new address; an address above village stays unreachable.

Standalone script, PASS/FAIL printing, exit 1 on failure. Run: python3 tests/test_qmail_crosswalk.py
"""
from __future__ import annotations

import datetime as dt
import importlib.util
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

A, B, C = "CS.DL.3.4.1A", "CS.DL.3.4.1B", "CS.DL.3.4.1C"
_seed = dbmod.get_db()
for vid, name in ((A, "Rohini Sector 24"), (B, "Rohini Sector 25"), (C, "Rohini Sector 26")):
    _seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, 'CS.DL.3.4', ?)", (vid, name))
_seed.commit()
_seed.close()

import location_history_core as lhc  # noqa: E402
import qmail_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()


def place(vid, vname):
    return {
        "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
        "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
        "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
        "village": {"id": vid, "name": vname},
    }


def register(name, loc):
    res = client.post("/api/auth/register", json={
        "name": name, "gender": "male", "dob": "1990-06-15", "tob": "06:00", "language": "English",
        "email": "", "phone": "", "pin": "12345",
        "birth_location": {k: loc[k] for k in ("continent", "country", "zone", "state")},
        "present_location": loc, "assisted": False})
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    return res.get_json()


def login(code):
    res = client.post("/login", json={"private_id": code, "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code}")


def q(sql, params=()):
    conn = dbmod.get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


ADDR_A = f"village-{A}@qumanity.in"
ADDR_B = f"village-{B}@qumanity.in"

print("Section 1: before any merge, nothing changes")
sender = register("Sender One", place(A, "Rohini Sector 24"))
head_b = register("Head Of B", place(B, "Rohini Sector 25"))
login(sender["private_code"])
conn = dbmod.get_db()
qmail_core.sync_qpunch_addresses(conn, {(A, "village"): 5, (B, "village"): 5, ("CS.DL.3", "district"): 100})
lhc.ensure_table(conn)
conn.commit()
r = qmail_core.resolve_address(conn, ADDR_A)
conn.close()
check("A's address delivers to A, not forwarded", r and r["location_id"] == A and r["forwarded"] is False)
res = client.post("/api/qmail/compose", json={"to": ADDR_A, "subject": "Before", "body": "Written before the merge"})
check("compose to A succeeds", res.status_code == 201)
before = q("SELECT id, location_id, addressed_to FROM qpunch_queue_messages WHERE subject = 'Before'")[0]
check("pre-merge message stored under A with the typed address", before["location_id"] == A and before["addressed_to"] == ADDR_A)

print("Section 2: a proposed (not approved) crosswalk row changes nothing")
conn = dbmod.get_db()
lhc.record_retirement(conn, retired_id=A, surviving_id=B, category="Village", historical_name="Rohini Sector 24",
                      reason="test merge", evidence_ref="test", approval_status="proposed")
conn.commit()
r = qmail_core.resolve_address(conn, ADDR_A)
conn.close()
check("proposed row: still delivered to A", r["location_id"] == A and not r["forwarded"])

print("Section 3: approved merge A -> B")
conn = dbmod.get_db()
conn.execute("UPDATE location_id_history SET approval_status = 'approved', approved_by = 'test' WHERE retired_id = ?", (A,))
lhc.repoint(conn, {A: (B, "Rohini Sector 25")})
today = dt.date.today()
conn.execute(
    "INSERT INTO election_cycles (id, village_id, zodiac_sign, element, year, nomination_start, nomination_end, "
    "voting_start, voting_end, status) VALUES (900, ?, 'Aries', 'Fire', ?, ?, ?, ?, ?, 'closed')",
    (B, today.year, *[(today - dt.timedelta(days=d)).isoformat() for d in (20, 15, 10, 2)]))
conn.execute(
    "INSERT INTO village_council (village_id, zodiac_sign, year, male_head_user_id, election_cycle_id, leadership_start, leadership_end) "
    "VALUES (?, 'Aries', ?, ?, 900, ?, ?)",
    (B, today.year, head_b["user_id"], (today - dt.timedelta(days=1)).isoformat(), (today + dt.timedelta(days=30)).isoformat()))
conn.commit()
check("A's address row is kept, never rewritten",
      conn.execute("SELECT location_id FROM qpunch_addresses WHERE full_address = ?", (ADDR_A,)).fetchone()[0] == A)
r = qmail_core.resolve_address(conn, ADDR_A)
check("A's old address resolves to B's council, marked forwarded",
      r and r["kind"] == "council" and r["location_id"] == B and r["addressed_location_id"] == A and r["forwarded"])
check("recipients are B's serving head", r["user_ids"] == [head_b["user_id"]])
check("district address stays unreachable", qmail_core.resolve_address(conn, "district-CS.DL.3@qumanity.in") is None)
conn.close()
check("the pre-merge message was re-pointed to B's queue",
      q("SELECT location_id FROM qpunch_queue_messages WHERE id = ?", (before["id"],))[0][0] == B)

res = client.post("/api/qmail/compose", json={"to": ADDR_A, "subject": "After", "body": "Written after the merge"})
check("compose to the retired address succeeds", res.status_code == 201)
after = q("SELECT location_id, addressed_to FROM qpunch_queue_messages WHERE subject = 'After'")[0]
check("post-merge message landed in B's queue, typed address kept", after["location_id"] == B and after["addressed_to"] == ADDR_A)
check("nothing went to a personal inbox", q("SELECT COUNT(*) FROM qmail_messages WHERE subject IN ('Before','After')")[0][0] == 0)

sent = {m["subject"]: m for m in client.get("/api/qmail/sent").get_json()["messages"] if m.get("kind") == "council"}
check("Sent list shows A's address for both messages",
      sent.get("Before", {}).get("to_address") == ADDR_A and sent.get("After", {}).get("to_address") == ADDR_A)
thread = client.get(f"/api/qmail/sent/council/{before['id']}").get_json()
check("sent thread shows the typed address", thread.get("to_address") == ADDR_A)

print("Section 4: a retired place never gets a new address")
conn = dbmod.get_db()
lhc.record_retirement(conn, retired_id=C, surviving_id=B, category="Village", historical_name="Rohini Sector 26",
                      reason="test merge", evidence_ref="test", approval_status="approved", approved_by="test")
made = qmail_core.sync_qpunch_addresses(conn, {(C, "village"): 50})
conn.commit()
conn.close()
check("sync skips retired C", made == [] and not q("SELECT 1 FROM qpunch_addresses WHERE location_id = ?", (C,)))

print("Section 5: migration 065 backfill fills NULL addressed_to from the current address, once")
conn = dbmod.get_db()
conn.execute("INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
             "VALUES ('village', ?, ?, 'Old row', 'x', 'open', '2026-01-01')", (B, sender["user_id"]))
conn.execute("INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
             "VALUES ('village', ?, ?, 'No address', 'x', 'open', '2026-01-01')", (C, sender["user_id"]))
conn.commit()
spec = importlib.util.spec_from_file_location("m065", os.path.join(ROOT, "migrations", "065_qpunch_addressed_to.py"))
m065 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m065)
m065.run(conn)
first = dict(conn.execute("SELECT id, addressed_to FROM qpunch_queue_messages").fetchall())
m065.run(conn)
check("re-running 065 changes nothing", dict(conn.execute("SELECT id, addressed_to FROM qpunch_queue_messages").fetchall()) == first)
rows = dict(conn.execute("SELECT subject, addressed_to FROM qpunch_queue_messages WHERE subject IN ('Old row','No address','Before')").fetchall())
conn.close()
check("old row filled with its place's current address", rows["Old row"] == ADDR_B)
check("row with no address stays NULL", rows["No address"] is None)
check("already-set rows untouched", rows["Before"] == ADDR_A)

print("Section 6: chained crosswalk A -> B -> D, and above-village addresses stay unreachable")
D = "CS.DL.3.4.1D"
ADDR_D = f"village-{D}@qumanity.in"
conn = dbmod.get_db()
conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, 'CS.DL.3.4', 'Rohini Sector 27')", (D,))
lhc.record_retirement(conn, retired_id=B, surviving_id=D, category="Village", historical_name="Rohini Sector 25",
                      reason="test chain", evidence_ref="test", approval_status="approved", approved_by="test")
conn.commit()
ra = qmail_core.resolve_address(conn, ADDR_A)
rb = qmail_core.resolve_address(conn, ADDR_B)
check("A's address follows the chain A -> B -> D",
      ra and ra["location_id"] == D and ra["addressed_location_id"] == A and ra["forwarded"])
check("B's address forwards to D", rb and rb["location_id"] == D and rb["forwarded"])
check("no new address was created for D by forwarding",
      conn.execute("SELECT COUNT(*) FROM qpunch_addresses WHERE location_id = ?", (D,)).fetchone()[0] == 0)
qmail_core.sync_qpunch_addresses(conn, {("CS.DL.3.4", "tehsil"): 50, ("CS.DL.3.5", "tehsil"): 50})
lhc.record_retirement(conn, retired_id="CS.DL.3.5", surviving_id="CS.DL.3.4", category="Tehsil", historical_name="T",
                      reason="test", evidence_ref="test", approval_status="approved", approved_by="test")
conn.commit()
check("tehsil address of a retired tehsil stays unreachable",
      qmail_core.resolve_address(conn, "tehsil-CS.DL.3.5@qumanity.in") is None)
conn.close()
res = client.post("/api/qmail/compose", json={"to": ADDR_A, "subject": "Chained", "body": "After two merges"})
row = q("SELECT location_id, addressed_to FROM qpunch_queue_messages WHERE subject = 'Chained'")[0]
check("compose through the chain lands in D's queue, typed address kept",
      res.status_code == 201 and row["location_id"] == D and row["addressed_to"] == ADDR_A)

print("Section 7: a Sent row with no addressed_to and no joining address still has a recipient label")
conn = dbmod.get_db()
cur = conn.execute("INSERT INTO qpunch_queue_messages (level, location_id, sender_id, subject, body, status, created_at) "
                   "VALUES ('tehsil', 'CS.DL.9.9', ?, 'Orphan', 'no address row', 'open', '2026-01-02')", (sender["user_id"],))
orphan_id = cur.lastrowid
conn.commit()
conn.close()
orphan = next((m for m in client.get("/api/qmail/sent").get_json()["messages"] if m.get("subject") == "Orphan"), None)
print(f"    Sent row: to_name={orphan and orphan.get('to_name')!r} to_address={orphan and orphan.get('to_address')!r}")
check("Sent list returns the row with to_name 'Tehsil Council' and an empty to_address (no crash)",
      orphan is not None and orphan["to_name"] == "Tehsil Council" and orphan["to_address"] is None)
th = client.get(f"/api/qmail/sent/council/{orphan_id}")
check("sent thread opens with the same label", th.status_code == 200 and th.get_json()["to_name"] == "Tehsil Council")
js = open(os.path.join(ROOT, "static", "js", "qmail.js"), encoding="utf-8").read()
check("qmail.js shows to_name first, then to_address, so the 'to' line is never blank",
      "r.to_name || r.to_address" in js and "t.to_name || t.to_address" in js)

os.remove(_DB_PATH)
print()
print(f"{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
