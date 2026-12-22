"""Verifies the Referral & Qoin Engine (2026-10-25): the "Referred By (Public ID)" field on the
ordinary registration form, and the weekly referral-volume bonus.

Covers:
  - api_auth_register resolves `referred_by_public_id` (the 12-digit users.public_id_12) to a
    referrer_user_id when present and valid, feeding the EXISTING, UNCHANGED
    wallet_core.apply_free_registration() mint (A0, owner decision A-D1, 2026-12-22): 1 locked
    Qoin for the new member, 1 Qoin for the referrer, 1 Qoin for the village council.
  - A blank or unrecognized Public ID is never an error -- the new member still gets their own
    1 locked Qoin, and no referrer Qoin is minted.
  - wallet_core.check_and_award_bonus(): 3 referrals to the same referrer in the same ISO week
    awards tier 1 (+1 Qoin) exactly once, via the referral_bonus_awards table.

Standalone script, no test framework (none installed in this project), PASS/FAIL printing, exit 1
on failure -- same pattern as every other tests/test_*.py file in this project.

Run with: python3 tests/test_referral_engine.py (not -I -- isolated mode hides this machine's
Flask install).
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

import wallet_core  # noqa: E402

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
# Birth location now stops at State (2026-11-19) -- present_location (VILLAGE_A, unchanged) still
# carries the full chain down to Village.
VILLAGE_A_BIRTH = {k: VILLAGE_A[k] for k in ("continent", "country", "zone", "state")}

_n = [0]


def register(name_prefix, referred_by_public_id=""):
    _n[0] += 1
    payload = {
        "name": f"{name_prefix} {_n[0]}", "gender": "male", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": VILLAGE_A_BIRTH, "present_location": VILLAGE_A, "assisted": False,
        "referred_by_public_id": referred_by_public_id,
    }
    res = client.post("/api/auth/register", json=payload)
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def search_code_for(user_id):
    conn = dbmod.get_db()
    # 2026-12-02: the permanent users.public_id_12 (the Q-Card number) -- account_ids.search_code is
    # only a lookup fallback until social_core.LEGACY_SEARCH_CODE_FALLBACK_UNTIL now.
    row = conn.execute("SELECT public_id_12 FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return row["public_id_12"]


def balance(owner_type, owner_id):
    conn = dbmod.get_db()
    b = wallet_core.wallet_balance(conn, owner_type, owner_id)
    conn.close()
    return b


def locked_qoins(user_id):
    conn = dbmod.get_db()
    row = conn.execute(
        """SELECT COALESCE(SUM(wt.amount_qoins), 0) FROM wallet_transactions wt JOIN wallets w ON w.id = wt.wallet_id
           WHERE w.owner_type = 'user' AND w.owner_id = ? AND wt.locked = 1""", (str(user_id),)).fetchone()
    conn.close()
    return row[0]


print("=" * 70)
print("1. Registration with a valid referrer Public ID")
print("=" * 70)

referrer = register("Referrer One")
referrer_code = search_code_for(referrer["user_id"])

new_user = register("Referred User", referred_by_public_id=referrer_code)

conn = dbmod.get_db()
row = conn.execute("SELECT referred_by_user_id FROM users WHERE id = ?", (new_user["user_id"],)).fetchone()
conn.close()
check("the new user's referred_by_user_id was set to the resolved referrer", row["referred_by_user_id"] == referrer["user_id"])
# The referrer's own registration Qoin is still locked (no vote yet), so its spendable balance is
# exactly the 1 Qoin this referral minted.
check("the referrer got 1 whole Qoin for the referral (free_registration_referrer)", balance("user", str(referrer["user_id"])) == 1)
check("the new member's own 1 Qoin is minted locked, not in the balance",
      locked_qoins(new_user["user_id"]) == 1 and balance("user", str(new_user["user_id"])) == 0)

print()
print("=" * 70)
print("2. Registration with no referrer (blank or unrecognized Public ID)")
print("=" * 70)

solo_blank = register("Solo Blank", referred_by_public_id="")
conn = dbmod.get_db()
row = conn.execute("SELECT referred_by_user_id FROM users WHERE id = ?", (solo_blank["user_id"],)).fetchone()
conn.close()
check("a blank Public ID leaves referred_by_user_id NULL", row["referred_by_user_id"] is None)
check("with no referrer the new member still gets exactly 1 locked Qoin (no fold-in)", locked_qoins(solo_blank["user_id"]) == 1)

solo_bad = register("Solo Bad Code", referred_by_public_id="000000000000")
conn = dbmod.get_db()
row = conn.execute("SELECT referred_by_user_id FROM users WHERE id = ?", (solo_bad["user_id"],)).fetchone()
conn.close()
check("an unrecognized 12-digit Public ID is silently ignored, not an error", row["referred_by_user_id"] is None)
check("...and still gets exactly 1 locked Qoin", locked_qoins(solo_bad["user_id"]) == 1)

print()
print("=" * 70)
print("3. Weekly referral-volume bonus (wallet_core.check_and_award_bonus)")
print("=" * 70)

bonus_referrer = register("Bonus Referrer")
bonus_code = search_code_for(bonus_referrer["user_id"])

register("Bonus Target", referred_by_public_id=bonus_code)
register("Bonus Target", referred_by_public_id=bonus_code)
check("balance is 2 Qoins after 2 referrals (1 each, below the 3-referral bonus tier)",
      wallet_core.wallet_balance(dbmod.get_db(), "user", str(bonus_referrer["user_id"])) == 2)

register("Bonus Target", referred_by_public_id=bonus_code)
check("tier-1 bonus (+1 Qoin) landed after the 3rd referral this week (3 referral Qoins + 1 bonus)",
      wallet_core.wallet_balance(dbmod.get_db(), "user", str(bonus_referrer["user_id"])) == 4)

conn = dbmod.get_db()
award_rows = conn.execute(
    "SELECT tier, qoins_awarded FROM referral_bonus_awards WHERE referrer_user_id = ?", (bonus_referrer["user_id"],)
).fetchall()
conn.close()
check("exactly one referral_bonus_awards row exists for this referrer this week", len(award_rows) == 1)
check("it's tier 1, awarding 1 Qoin", award_rows[0]["tier"] == 1 and award_rows[0]["qoins_awarded"] == 1)

# A 4th referral (still below tier 2's threshold of 7) must not re-award tier 1.
register("Bonus Target", referred_by_public_id=bonus_code)
check("a 4th referral (still below tier 2) does not re-award tier 1 (only its own 1 Qoin is added)",
      wallet_core.wallet_balance(dbmod.get_db(), "user", str(bonus_referrer["user_id"])) == 5)

print()
print("=" * 70)
if FAILS:
    print(f"{len(FAILS)} check(s) FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks PASSED.")
