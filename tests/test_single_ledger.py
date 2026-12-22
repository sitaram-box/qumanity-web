"""A0 single ledger (2026-12-22): one source of truth for every wallet, whole Qoins only, every mint
logged, no rupee figure anywhere in the member-facing UI.

Covers:
  - mint_qoins: writes mint_log, qoins rows and the balance cache together; a locked mint holds
    no rows and no balance until unlock_user_share, which then creates the rows.
  - the old _credit(): a positive amount is a logged mint, a negative amount is a real debit that
    refuses to overdraw (before A0 it only moved the cache, which is how the ledgers drifted).
  - registration (owner decision A-D1): 1 locked Qoin to the member, 1 to the referrer, 1 to the
    village council, nothing to tehsil and above; no paise written anywhere.
  - Qoins credited at registration and unlocked by a vote are spendable through debit_qoins
    (the original bug: they were not).
  - migration 066 on a hand-built pre-A0 wallet set: paise round up to exactly 1 Qoin and are
    zeroed; missing rows are added; extra rows (a paid post that only moved the cache) are rebuilt;
    ledger_check() is empty afterwards; a second run changes nothing.
  - record_ledger_check / GET /api/admin/ledger-check (admin only).
  - no "₹" in qoin_core.describe, the board/dashboard scripts, the demo page or any locale file;
    /api/qoins/config and the board payload name the Qoin, never a rupee.

Standalone script, same conventions as every other test file here (PASS/FAIL lines, exit 1 on
failure). Run with: python3 tests/test_single_ledger.py
"""
from __future__ import annotations

import glob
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

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import qoin_core  # noqa: E402
import wallet_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def rows_sum(conn, owner_type, owner_id):
    return conn.execute(
        """SELECT COALESCE(SUM(q.denomination), 0) FROM qoins q JOIN wallets w ON w.id = q.wallet_id
           WHERE w.owner_type = ? AND w.owner_id = ?""", (owner_type, owner_id)).fetchone()[0]


def mints(conn, owner_type, owner_id, reason=None):
    sql = "SELECT COALESCE(SUM(amount_qoins), 0) FROM mint_log WHERE owner_type = ? AND owner_id = ?"
    args = [owner_type, owner_id]
    if reason:
        sql += " AND reason = ?"
        args.append(reason)
    return conn.execute(sql, args).fetchone()[0]


seed = dbmod.get_db()
seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
seed.commit()
seed.close()

# ---- 1. mint_qoins ----
print("1. mint_qoins")
conn = dbmod.get_db()
denoms = wallet_core.mint_qoins(conn, "user", "t1", 289, "test_mint")
conn.commit()
check("289 is minted as the fewest Qoins", denoms == [200, 50, 20, 10, 5, 2, 2])
check("cache, rows and mint_log all say 289",
      wallet_core.wallet_balance(conn, "user", "t1") == 289 and rows_sum(conn, "user", "t1") == 289
      and mints(conn, "user", "t1") == 289)
wallet_core.mint_qoins(conn, "user", "t2", 3, "test_locked", locked=True)
conn.commit()
check("a locked mint is logged but holds no rows and no balance",
      mints(conn, "user", "t2") == 3 and rows_sum(conn, "user", "t2") == 0 and wallet_core.wallet_balance(conn, "user", "t2") == 0)
for bad in (0, -1):
    try:
        wallet_core.mint_qoins(conn, "user", "t1", bad, "bad")
        check(f"a mint of {bad} is refused", False)
    except ValueError:
        check(f"a mint of {bad} is refused", True)

# ---- 2. the old _credit() ----
print("2. _credit goes through the single ledger")
wallet_core._credit(conn, "user", "t3", 7, "legacy_positive")
conn.commit()
check("a positive _credit is a logged mint with rows",
      wallet_core.wallet_balance(conn, "user", "t3") == 7 and rows_sum(conn, "user", "t3") == 7 and mints(conn, "user", "t3") == 7)
wallet_core._credit(conn, "user", "t3", -5, "legacy_negative")
conn.commit()
check("a negative _credit really spends Qoins (cache and rows both 2)",
      wallet_core.wallet_balance(conn, "user", "t3") == 2 and rows_sum(conn, "user", "t3") == 2)
try:
    wallet_core._credit(conn, "user", "t3", -5, "overdraw")
    check("a negative _credit cannot overdraw", False)
except ValueError:
    check("a negative _credit cannot overdraw", True)
conn.rollback()
conn.close()

# ---- 3. registration mint ----
print("3. registration (A-D1)")
client = appmod.app.test_client()
ROHINI = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}


def register(name, referred_by=""):
    payload = {
        "name": name, "gender": "female", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": {k: ROHINI[k] for k in ("continent", "country", "zone", "state")},
        "present_location": ROHINI, "assisted": False, "referred_by_public_id": referred_by,
    }
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    with client.session_transaction() as sess:
        sess.clear()
    return res.get_json()


conn = dbmod.get_db()
village_before = wallet_core.wallet_balance(conn, "village", "CS.DL.3.4.1A")
conn.close()
ref = register("Ravi Referrer")
conn = dbmod.get_db()
ref_pid = conn.execute("SELECT public_id_12 FROM users WHERE id = ?", (ref["user_id"],)).fetchone()[0]
conn.close()
new = register("Nita New", referred_by=ref_pid)

conn = dbmod.get_db()
uid, rid = str(new["user_id"]), str(ref["user_id"])
check("new member: 1 Qoin minted, locked (not in the balance yet)",
      mints(conn, "user", uid, "free_registration_self") == 1 and wallet_core.wallet_balance(conn, "user", uid) == 0
      and wallet_core.has_locked_share(conn, new["user_id"]))
check("referrer: exactly 1 whole Qoin for the referral, spendable",
      mints(conn, "user", rid, "free_registration_referrer") == 1 and wallet_core.wallet_balance(conn, "user", rid) == 1
      and rows_sum(conn, "user", rid) == 1)
check("village council: +1 Qoin per registration (2 members -> +2)",
      wallet_core.wallet_balance(conn, "village", "CS.DL.3.4.1A") - village_before == 2)
upper = conn.execute(
    "SELECT COUNT(*) FROM mint_log WHERE owner_type IN ('tehsil','district','state','zone','country','continent','earth')"
).fetchone()[0]
check("nothing is minted to tehsil or any higher level at registration", upper == 0)
cols = {r[1] for r in conn.execute("PRAGMA table_info(wallets)")}
if "paisa_balance" in cols:
    check("no paise are written anywhere", conn.execute("SELECT COUNT(*) FROM wallets WHERE paisa_balance != 0").fetchone()[0] == 0)
else:
    check("no paise column on a fresh DB", True)

# ---- 4. unlocked Qoins are spendable ----
print("4. unlock, then spend")
unlocked = wallet_core.unlock_user_share(conn, new["user_id"])
check("the first vote unlocks exactly the 1 registration Qoin into rows and balance",
      unlocked == 1 and wallet_core.wallet_balance(conn, "user", uid) == 1 and rows_sum(conn, "user", uid) == 1)
wallet_core.debit_qoins(conn, "user", uid, 1, "spend_test")
conn.commit()
check("...and it can be spent through debit_qoins (the pre-A0 bug)",
      wallet_core.wallet_balance(conn, "user", uid) == 0 and rows_sum(conn, "user", uid) == 0)
check("unlocking again is a no-op", wallet_core.unlock_user_share(conn, new["user_id"]) == 0)
check("ledger_check is empty on this DB", wallet_core.ledger_check(conn) == [])
conn.close()

# ---- 5. migration 066 on pre-A0 wallets ----
print("5. migration 066")
conn = dbmod.get_db()
if "paisa_balance" not in {r[1] for r in conn.execute("PRAGMA table_info(wallets)")}:
    conn.execute("ALTER TABLE wallets ADD COLUMN paisa_balance INTEGER NOT NULL DEFAULT 0")
# a) legacy _credit money: cache 12, no rows, 30 paise left over
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins, paisa_balance) VALUES ('user', 'legacy_a', 12, 30)")
# b) a paid post that only moved the cache: rows 100, cache 60
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins, paisa_balance) VALUES ('user', 'legacy_b', 60, 0)")
wb = conn.execute("SELECT id FROM wallets WHERE owner_id = 'legacy_b'").fetchone()[0]
conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, 100, '2026-11-01T00:00:00+00:00')", (wb,))
# c) paise only (a village with 3 registrations' worth of 10 paise)
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins, paisa_balance) VALUES ('village', 'legacy_c', 0, 30)")
conn.commit()
check("the hand-built wallets start inconsistent", len(wallet_core.ledger_check(conn)) >= 2)

spec = importlib.util.spec_from_file_location("m066", os.path.join(ROOT, "migrations", "066_single_ledger.py"))
m066 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m066)
m066.run(conn)

check("legacy_a: 12 + 1 (30 paise rounded up) = 13, rows match, paise zeroed",
      wallet_core.wallet_balance(conn, "user", "legacy_a") == 13 and rows_sum(conn, "user", "legacy_a") == 13
      and conn.execute("SELECT paisa_balance FROM wallets WHERE owner_id = 'legacy_a'").fetchone()[0] == 0)
check("legacy_a: only the round-up Qoin is logged as a mint (the 12 already existed)",
      mints(conn, "user", "legacy_a") == 1 and mints(conn, "user", "legacy_a", "a0_paise_round_up") == 1)
check("legacy_b: rows rebuilt to the real balance 60 (50 + 10)",
      wallet_core.wallet_balance(conn, "user", "legacy_b") == 60 and rows_sum(conn, "user", "legacy_b") == 60
      and sorted(r[0] for r in conn.execute("SELECT denomination FROM qoins WHERE wallet_id = ?", (wb,))) == [10, 50])
check("legacy_b: the removed 100-Qoin row is kept in qoins_a0_removed, not lost",
      [tuple(r) for r in conn.execute("SELECT wallet_id, denomination, reason FROM qoins_a0_removed")] == [(wb, 100, "a0_rows_above_balance")])
check("legacy_c: a paise-only village wallet now holds exactly 1 Qoin",
      wallet_core.wallet_balance(conn, "village", "legacy_c") == 1 and rows_sum(conn, "village", "legacy_c") == 1)
check("after 066 the whole ledger is consistent", wallet_core.ledger_check(conn) == [])

before = (conn.execute("SELECT COUNT(*) FROM qoins").fetchone()[0], conn.execute("SELECT COUNT(*) FROM mint_log").fetchone()[0],
          conn.execute("SELECT SUM(balance_qoins) FROM wallets").fetchone()[0])
m066.run(conn)
after = (conn.execute("SELECT COUNT(*) FROM qoins").fetchone()[0], conn.execute("SELECT COUNT(*) FROM mint_log").fetchone()[0],
         conn.execute("SELECT SUM(balance_qoins) FROM wallets").fetchone()[0])
check("a second run of 066 changes nothing", before == after)

# a failure part-way rolls the whole run back (one transaction)
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins, paisa_balance) VALUES ('user', 'legacy_d', 7, 20)")
conn.execute("INSERT INTO wallets (owner_type, owner_id, balance_qoins, paisa_balance) VALUES ('user', 'legacy_neg', -3, 0)")
conn.commit()
snap = lambda: (conn.execute("SELECT COUNT(*) FROM qoins").fetchone()[0], conn.execute("SELECT COUNT(*) FROM mint_log").fetchone()[0],
                conn.execute("SELECT SUM(balance_qoins) FROM wallets").fetchone()[0],
                conn.execute("SELECT paisa_balance FROM wallets WHERE owner_id = 'legacy_d'").fetchone()[0])
before = snap()
try:
    m066.run(conn)
    check("a negative balance stops 066", False)
except RuntimeError:
    check("a negative balance stops 066", True)
check("...and nothing from that run is kept (legacy_d not rounded, no rows, no mint)", snap() == before)
conn.execute("DELETE FROM wallets WHERE owner_id IN ('legacy_d', 'legacy_neg')")
conn.commit()
conn.close()

# ---- 6. ledger check record + admin route ----
print("6. ledger check")
conn = dbmod.get_db()
res = wallet_core.record_ledger_check(conn)
check("record_ledger_check stores a clean run", res["mismatches"] == [] and
      conn.execute("SELECT mismatch_count FROM ledger_check_runs ORDER BY id DESC LIMIT 1").fetchone()[0] == 0)
w = conn.execute("SELECT id FROM wallets WHERE owner_id = 'legacy_a'").fetchone()[0]
conn.execute("UPDATE wallets SET balance_qoins = balance_qoins + 5 WHERE id = ?", (w,))
conn.commit()
res = wallet_core.record_ledger_check(conn)
check("a cache that drifts is reported", len(res["mismatches"]) == 1 and res["mismatches"][0]["owner_id"] == "legacy_a")
conn.execute("UPDATE wallets SET balance_qoins = balance_qoins - 5 WHERE id = ?", (w,))
conn.commit()
conn.close()

admin = register("Asha Admin")
os.environ["QM_ADMIN_PRIVATE_IDS"] = admin["private_code"]
check("signed out: ledger check not served", client.get("/api/admin/ledger-check").status_code in (302, 401))
client.post("/login", json={"private_id": new["private_code"], "pin": "12345"})
check("a plain member gets 403", client.get("/api/admin/ledger-check").status_code == 403)
with client.session_transaction() as sess:
    sess.clear()
client.post("/login", json={"private_id": admin["private_code"], "pin": "12345"})
r = client.get("/api/admin/ledger-check")
body = r.get_json() or {}
check("the admin gets a clean result with recent runs",
      r.status_code == 200 and body.get("mismatches") == [] and len(body.get("recent", [])) >= 1)

# ---- 7. no rupee in the UI ----
print("7. Qoin-only UI")
check("qoin_core.describe names no currency", qoin_core.describe(289) == "7 Qoins (200 + 50 + 20 + 10 + 5 + 2 + 2 = 289)")
check("qoin_core has no rupee table left", not hasattr(qoin_core, "CURRENCY") and not hasattr(qoin_core, "currency_for"))
files = [os.path.join(ROOT, p) for p in ("static/js/board.js", "static/js/dashboard.js", "templates/demo_rohini_sector_24.html",
                                          "demo_data.py", "qoin_core.py", "wallet_core.py")]
files += glob.glob(os.path.join(ROOT, "static/locales/**/*.json"), recursive=True)
with_rupee = [os.path.relpath(f, ROOT) for f in files if "₹" in open(f, encoding="utf-8").read()]
check(f"no ₹ in the board/dashboard scripts, demo page, wallet modules or any locale file ({with_rupee[:3]})", not with_rupee)
cfg = client.get("/api/qoins/config").get_json()
check("/api/qoins/config names the Qoin, with no rupee symbol",
      cfg["currency"] == "QOIN" and cfg["symbol"] == "" and cfg["currency_name"] == "Qoin")

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASSED")
