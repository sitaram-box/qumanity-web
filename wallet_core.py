"""Karma Qoins wallets -- one per member, one per council at every tier from Earth down to
Village (owner_type = location level, owner_id = Location ID), and one escrow wallet per Case.

Qoin-only economy (owner decision, 2026-12-22): a Qoin is its own unit. There is no rupee value,
no paise, no cash-out and no way to buy Qoins. Qoins are earned, never purchased.

Single ledger (A0, 2026-12-22): the `qoins` table (one row per physical, denominated Qoin) is the
truth. `wallets.balance_qoins` is a cache that always equals SUM(qoins.denomination) for the
wallet; every write goes through `credit_qoins` / `debit_qoins` / `mint_qoins`, which keep both in
step. `ledger_check()` reports any wallet where they disagree. `wallets.paisa_balance` is no longer
written (migration 066 rounded every leftover up to one whole Qoin and set it to 0).

Minting: every brand-new Qoin (registration, rewards, bonuses) is created by `mint_qoins`, which
also writes a `mint_log` row. Moving existing Qoins (escrow, blessings, later P2P transfers) is a
`debit_qoins` + `credit_qoins` pair and never touches mint_log.

Registration (owner decision A-D1): the new member gets 1 Qoin, *locked* -- held out of the
wallet until their first election vote (see `unlock_user_share`, called from
election_core.cast_vote); the referrer gets 1 Qoin; the member's village council gets 1 Qoin;
nothing goes to the upper levels at registration.

Economic Engine escrow (2026-11-25): `owner_type='case'` is a recognized wallet owner, one per
Qumanity Case (owner_id=str(case_id)) -- see `lock_escrow`/`release_escrow`/`refund_escrow`
below. case_core.py owns the Case state machine and calls these; wallet_core stays
location-agnostic, so the caller resolves which location ids the commerce fee split should land in.
"""

from __future__ import annotations

import datetime as dt
import sqlite3

import cycle_middleware
import elemental_core

LOCATION_TIERS = ("earth", "continent", "country", "zone", "state", "district", "tehsil", "village")

# Registration mint (owner decision A-D1, 2026-12-22). Whole Qoins only.
REGISTRATION_SELF_QOINS = 1        # locked until the member's first vote
REGISTRATION_REFERRER_QOINS = 1    # approved partners will get 10 once the partner list exists
REGISTRATION_VILLAGE_QOINS = 1     # the member's present village council; no upper levels


def ensure_wallet(conn, owner_type: str, owner_id: str) -> int:
    """Get-or-create a wallet row; returns its id."""
    row = conn.execute(
        "SELECT id FROM wallets WHERE owner_type = ? AND owner_id = ?", (owner_type, owner_id)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute(
        "INSERT INTO wallets (owner_type, owner_id, balance_qoins) VALUES (?, ?, 0)",
        (owner_type, owner_id),
    )
    return cur.lastrowid


def wallet_balance(conn, owner_type: str, owner_id: str) -> int:
    row = conn.execute(
        "SELECT balance_qoins FROM wallets WHERE owner_type = ? AND owner_id = ?", (owner_type, owner_id)
    ).fetchone()
    return row["balance_qoins"] if row else 0


def wallet_transactions(conn, owner_type: str, owner_id: str, limit: int = 25) -> list[dict]:
    wallet = conn.execute(
        "SELECT id FROM wallets WHERE owner_type = ? AND owner_id = ?", (owner_type, owner_id)
    ).fetchone()
    if not wallet:
        return []
    rows = conn.execute(
        """SELECT amount_qoins, reason, locked, created_at FROM wallet_transactions
           WHERE wallet_id = ? ORDER BY id DESC LIMIT ?""",
        (wallet["id"], limit),
    ).fetchall()
    return [dict(r) for r in rows]


# ---- Mint log (A0, owner decision A-D6) ------------------------------------------------------

def ensure_mint_log(conn) -> None:
    """Defensive mirror of migrations/066_single_ledger.py (same self-healing convention as the
    other *_core.py modules), so a fresh test DB can mint before the migration runner has run."""
    conn.execute("""CREATE TABLE IF NOT EXISTS mint_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        wallet_id INTEGER NOT NULL,
        owner_type TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        amount_qoins INTEGER NOT NULL,
        reason TEXT NOT NULL,
        locked INTEGER NOT NULL DEFAULT 0,
        related_user_id INTEGER,
        related_post_id INTEGER,
        cycle_id TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (wallet_id) REFERENCES wallets(id))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mint_log_wallet ON mint_log(wallet_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mint_log_created ON mint_log(created_at)")


def _log_mint(conn, wallet_id: int, owner_type: str, owner_id: str, amount: int, reason: str,
              locked: bool = False, related_user_id: int | None = None,
              related_post_id: int | None = None) -> None:
    ensure_mint_log(conn)
    conn.execute(
        """INSERT INTO mint_log (wallet_id, owner_type, owner_id, amount_qoins, reason, locked,
                                 related_user_id, related_post_id, cycle_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (wallet_id, owner_type, owner_id, amount, reason, 1 if locked else 0, related_user_id,
         related_post_id, cycle_middleware.get_active_cycle_id(conn), _now_iso()),
    )


def mint_qoins(conn, owner_type: str, owner_id: str, amount: int, reason: str,
               locked: bool = False, related_user_id: int | None = None,
               related_post_id: int | None = None) -> list[int]:
    """The ONLY way new Qoins come into existence. Writes a mint_log row, then credits the
    wallet. A locked mint (the new member's own registration Qoin) is recorded as a locked
    wallet_transactions row only: no qoins rows and no balance until `unlock_user_share`.
    Returns the denominations credited ([] for a locked mint). Does not commit."""
    amount = int(amount)
    if amount <= 0:
        raise ValueError("A mint must be at least 1 Qoin")
    wallet_id = ensure_wallet(conn, owner_type, owner_id)
    _log_mint(conn, wallet_id, owner_type, owner_id, amount, reason, locked=locked,
              related_user_id=related_user_id, related_post_id=related_post_id)
    if locked:
        conn.execute(
            """INSERT INTO wallet_transactions (wallet_id, amount_qoins, reason, locked, related_user_id, related_post_id, cycle_id)
               VALUES (?, ?, ?, 1, ?, ?, ?)""",
            (wallet_id, amount, reason, related_user_id, related_post_id, cycle_middleware.get_active_cycle_id(conn)),
        )
        return []
    return credit_qoins(conn, owner_type, owner_id, amount, reason,
                        related_post_id=related_post_id, related_user_id=related_user_id)


def apply_free_registration(conn, user_id: int, present_location: dict, referrer_user_id: int | None) -> None:
    """Registration is free. Mints whole Qoins (owner decision A-D1): 1 locked Qoin for the new
    member, 1 for the referrer (if any), 1 for the member's present village council (if the
    present location reaches village level). Nothing to the upper levels."""
    for location_id, location_type in elemental_core.location_levels_for(present_location):
        if location_type == "village" and location_id:
            mint_qoins(conn, "village", location_id, REGISTRATION_VILLAGE_QOINS,
                       "free_registration_location", related_user_id=user_id)
    if referrer_user_id is not None:
        mint_qoins(conn, "user", str(referrer_user_id), REGISTRATION_REFERRER_QOINS,
                   "free_registration_referrer", related_user_id=user_id)
    mint_qoins(conn, "user", str(user_id), REGISTRATION_SELF_QOINS, "free_registration_self",
               locked=True, related_user_id=user_id)
    conn.commit()


def _credit(conn, owner_type: str, owner_id: str, amount_qoins: int, reason: str,
            locked: bool = False, related_user_id: int | None = None) -> None:
    """Kept for old callers. Before A0 this changed only the balance cache, which is how the two
    ledgers drifted apart. It now goes through the single ledger: a positive amount is a mint,
    a negative amount is a debit (raises ValueError if the wallet does not hold enough)."""
    if amount_qoins == 0:
        return
    if amount_qoins > 0:
        mint_qoins(conn, owner_type, owner_id, amount_qoins, reason, locked=locked, related_user_id=related_user_id)
    else:
        debit_qoins(conn, owner_type, owner_id, -amount_qoins, reason, related_user_id=related_user_id)


# ---- Physical, denominated Qoins (2026-10-17; the single ledger since A0, 2026-12-22) --------
# A wallet holds `qoins` rows; balance_qoins is the cache of their sum, kept in step by the three
# functions below. Rebalancing is LAZY throughout (Decision 1, 2026-10-17): a wallet holds exactly
# the Qoins it was credited with. Qoins are only split or merged at the moment a specific debit
# needs it. merge_qoins() is an explicit, separately-invoked operation.

def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def public_wallet_view(conn, owner_type: str, owner_id: str) -> dict:
    """The ONLY thing a non-owner may ever be shown: how many physical Qoins a wallet holds.
    Never the total value -- that stays behind wallet_balance()/weekly_history(), which callers
    must gate to the owner, the collective wallet's own council members, or an admin (same
    pattern as reports_core.mask_identity())."""
    row = conn.execute("SELECT id FROM wallets WHERE owner_type = ? AND owner_id = ?", (owner_type, owner_id)).fetchone()
    if not row:
        return {"qoin_count": 0}
    count = conn.execute("SELECT COUNT(*) FROM qoins WHERE wallet_id = ?", (row["id"],)).fetchone()[0]
    return {"qoin_count": count}


def credit_qoins(conn, owner_type: str, owner_id: str, amount: int, reason: str,
                  rupee_value: int | None = None, related_post_id: int | None = None,
                  related_user_id: int | None = None) -> list[int]:
    """Adds `amount` Qoins to a wallet as a physical breakdown (via qoin_core.to_qoins), ADDED
    to whatever the wallet already holds -- lazy, no rebalance of existing rows. Also updates the
    balance_qoins cache and writes a wallet_transactions row. Use this directly only for the
    receiving side of a movement (escrow, blessing, transfer); new Qoins go through mint_qoins.
    `rupee_value` is a legacy column, no longer written by any caller. Returns the denominations."""
    import qoin_core
    if amount == 0:
        return []
    wallet_id = ensure_wallet(conn, owner_type, owner_id)
    now = _now_iso()
    denoms = qoin_core.to_qoins(amount)
    for d in denoms:
        conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (wallet_id, d, now))
    conn.execute(
        """INSERT INTO wallet_transactions (wallet_id, amount_qoins, reason, locked, related_user_id, rupee_value, related_post_id, cycle_id)
           VALUES (?, ?, ?, 0, ?, ?, ?, ?)""",
        (wallet_id, amount, reason, related_user_id, rupee_value, related_post_id, cycle_middleware.get_active_cycle_id(conn)),
    )
    conn.execute(
        "UPDATE wallets SET balance_qoins = balance_qoins + ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (amount, wallet_id),
    )
    return denoms


def debit_qoins(conn, owner_type: str, owner_id: str, amount: int, reason: str,
                 related_post_id: int | None = None, related_user_id: int | None = None,
                 spend_purpose: str | None = None) -> list[int]:
    """Removes `amount` worth of Qoins from a wallet. Lazy: first tries to assemble the exact
    amount from the wallet's EXISTING physical Qoins (greedy, largest-first over what's actually
    held) -- no rebalance at all if today's holdings already happen to cover it exactly. Only when
    that can't land on an exact match does it fall back to a full rebalance of THIS ONE wallet
    (delete everything, re-materialize the paid-out amount and the remainder separately via
    qoin_core.to_qoins) -- still "split only when required", just a coarser fallback than a
    minimal single-Qoin split. Callers: escrow, Q-Play blessings, paid board posts.
    Returns the denominations removed (what was "paid").

    Members under 18 (owner policy 24 Dec 2026): a debit from a minor's own wallet needs an
    approved spend request for exactly this amount and `spend_purpose` (e.g. "case:42"), which is
    used up in the same transaction -- minor_core.consume_spend_approval(), which raises
    MinorNotAllowed otherwise and does nothing for an adult or any non-member wallet."""
    import qoin_core
    if amount == 0:
        return []
    wallet_id = ensure_wallet(conn, owner_type, owner_id)
    rows = conn.execute(
        "SELECT id, denomination FROM qoins WHERE wallet_id = ? ORDER BY denomination DESC", (wallet_id,)
    ).fetchall()
    total = sum(r["denomination"] for r in rows)
    if amount > total:
        raise ValueError("Not enough Qoins")
    if owner_type == "user":
        # After the balance check, so a refused debit never uses up an approval.
        import minor_core
        minor_core.consume_spend_approval(conn, owner_id, amount, spend_purpose)

    remaining = amount
    to_remove_ids = []
    paid_denoms = []
    for r in rows:
        if r["denomination"] <= remaining:
            to_remove_ids.append(r["id"])
            paid_denoms.append(r["denomination"])
            remaining -= r["denomination"]
            if remaining == 0:
                break

    now = _now_iso()
    if remaining == 0:
        for qid in to_remove_ids:
            conn.execute("DELETE FROM qoins WHERE id = ?", (qid,))
    else:
        # Fallback: a full rebalance of this one wallet, triggered only because this specific
        # debit couldn't be made from what it already holds -- not a system-wide eager policy.
        conn.execute("DELETE FROM qoins WHERE wallet_id = ?", (wallet_id,))
        paid_denoms = qoin_core.to_qoins(amount)
        for d in qoin_core.to_qoins(total - amount):
            conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (wallet_id, d, now))

    conn.execute(
        """INSERT INTO wallet_transactions (wallet_id, amount_qoins, reason, locked, related_user_id, related_post_id, cycle_id)
           VALUES (?, ?, ?, 0, ?, ?, ?)""",
        (wallet_id, -amount, reason, related_user_id, related_post_id, cycle_middleware.get_active_cycle_id(conn)),
    )
    conn.execute(
        "UPDATE wallets SET balance_qoins = balance_qoins - ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (amount, wallet_id),
    )
    return paid_denoms


def split_qoin(conn, qoin_id: int) -> list[int]:
    """Explicit operation, never called automatically: breaks ONE physical Qoin into the fewest
    strictly-smaller Qoins of the same total value (e.g. a 500 -> 200+200+100). Used by
    debit_qoins()'s fallback path conceptually, but exposed here as its own callable operation
    too, per Decision 1 ("an explicit operation, not a default")."""
    import qoin_core
    row = conn.execute("SELECT wallet_id, denomination FROM qoins WHERE id = ?", (qoin_id,)).fetchone()
    if not row:
        raise LookupError("Qoin not found")
    smaller = tuple(d for d in qoin_core.DENOMINATIONS if d < row["denomination"])
    if not smaller:
        raise ValueError("This is already the smallest denomination -- nothing to split it into")
    pieces = qoin_core.to_qoins(row["denomination"], denominations=smaller)
    now = _now_iso()
    conn.execute("DELETE FROM qoins WHERE id = ?", (qoin_id,))
    for d in pieces:
        conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (row["wallet_id"], d, now))
    return pieces


def merge_qoins(conn, owner_type: str, owner_id: str) -> list[int]:
    """Explicit operation, never called automatically (Decision 1): rebalances a wallet's entire
    physical Qoin set into the fewest possible Qoins representing the same total, via
    qoin_core.to_qoins(). Only runs when something deliberately asks a wallet to consolidate --
    credit_qoins()/debit_qoins() never call this themselves."""
    import qoin_core
    wallet_id = ensure_wallet(conn, owner_type, owner_id)
    rows = conn.execute("SELECT denomination FROM qoins WHERE wallet_id = ?", (wallet_id,)).fetchall()
    total = sum(r["denomination"] for r in rows)
    conn.execute("DELETE FROM qoins WHERE wallet_id = ?", (wallet_id,))
    now = _now_iso()
    denoms = qoin_core.to_qoins(total)
    for d in denoms:
        conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (wallet_id, d, now))
    return denoms


def absorb_wallet(conn, from_wallet_id: int, into_wallet_id: int) -> int:
    """A retired place's council wallet merges into the surviving place's wallet
    (location_history_core.repoint, when both places already have one).

    The physical Qoins move to the survivor's wallet and the survivor's balance grows by that
    amount. The retired wallet row is KEPT (owner decision 2026-12-22) as a balance-0 historical
    row under its retired Location ID, which the crosswalk (location_id_history) maps to the
    survivor. Its past wallet_transactions and mint_log rows stay where they are -- history is
    never rewritten (HANDOVER section 12). The move itself is recorded as a pair of ledger rows:
    -amount 'location_merge_out' on the retired wallet and +amount 'location_merge_in' on the
    survivor. Not a mint. Both wallets pass the ledger check afterwards.

    Refuses (ValueError) if the retired wallet's balance does not match the Qoins it holds.
    Returns the amount moved (0 = nothing to move, nothing written). Does not commit: the
    caller's merge is one transaction."""
    if from_wallet_id == into_wallet_id:
        return 0
    amount = conn.execute("SELECT COALESCE(SUM(denomination), 0) FROM qoins WHERE wallet_id = ?",
                          (from_wallet_id,)).fetchone()[0]
    cache = conn.execute("SELECT balance_qoins FROM wallets WHERE id = ?", (from_wallet_id,)).fetchone()[0]
    if cache != amount:
        raise ValueError(f"wallet {from_wallet_id}: balance {cache} does not match its Qoins ({amount}); run the ledger check first")
    if amount == 0:
        return 0
    conn.execute("UPDATE qoins SET wallet_id = ? WHERE wallet_id = ?", (into_wallet_id, from_wallet_id))
    for wid, signed, reason in ((from_wallet_id, -amount, "location_merge_out"),
                                (into_wallet_id, amount, "location_merge_in")):
        conn.execute("INSERT INTO wallet_transactions (wallet_id, amount_qoins, reason, locked) VALUES (?, ?, ?, 0)",
                     (wid, signed, reason))
        conn.execute("UPDATE wallets SET balance_qoins = balance_qoins + ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                     (signed, wid))
    return amount


# ---- Economic Engine escrow lifecycle (2026-11-25) ------------------------------------------
# One escrow wallet per Case (owner_type='case', owner_id=str(case_id)). A commerce Case cannot
# leave PENDING_PAYMENT until lock_escrow() succeeds, which is what makes "Member refuses to pay"
# structurally impossible rather than a dispute to resolve afterward (see
# docs/economic_engine_phase1_design_2026_11_25.md §2). service_request Cases never call these.

# Decision 1 (2026-11-25, Founder): Agents are salaried, no commission -- the 5% platform fee on
# a resolved commerce Case's escrow is split across the location ladder instead, never to the
# Agent. (level, pct) pairs; the Supplier gets the remainder (100% minus whatever of these levels
# the caller actually supplies a location id for).
COMMERCE_FEE_SPLIT = (("village", 2), ("state", 2), ("country", 1))


def lock_escrow(conn, case_id: int, member_user_id: int, amount: int,
                 reason: str = "case_escrow_lock") -> None:
    """Moves `amount` Qoins from the Member's own wallet into this Case's escrow wallet. Raises
    ValueError (propagated from debit_qoins) if the Member doesn't have enough -- the caller
    (case_core) must catch that and keep the Case in PENDING_PAYMENT rather than advancing it."""
    debit_qoins(conn, "user", str(member_user_id), amount, reason, related_user_id=member_user_id,
                spend_purpose=f"case:{case_id}")
    credit_qoins(conn, "case", str(case_id), amount, reason, related_user_id=member_user_id)
    conn.commit()


def refund_escrow(conn, case_id: int, member_user_id: int,
                   reason: str = "case_escrow_refund") -> int:
    """Returns a Case's full escrow balance to the Member (the CANCELLED/REFUNDED paths -- a
    DISPUTED case the council resolves in the Member's favor uses this too). Returns the amount
    refunded; 0 if nothing was ever locked (safe to call unconditionally)."""
    amount = wallet_balance(conn, "case", str(case_id))
    if amount:
        debit_qoins(conn, "case", str(case_id), amount, reason, related_user_id=member_user_id)
        credit_qoins(conn, "user", str(member_user_id), amount, reason, related_user_id=member_user_id)
        conn.commit()
    return amount


def release_escrow(conn, case_id: int, supplier_user_id: int,
                    fee_location_ids: dict[str, str] | None = None,
                    reason: str = "case_escrow_release") -> dict:
    """Pays out a Case's full escrow on RESOLVED. `fee_location_ids` maps each
    COMMERCE_FEE_SPLIT level ('village'/'state'/'country') to the actual location id to credit --
    the Case's own village id, and its state/country ancestors, resolved by the caller (e.g. via
    reports_core.get_ancestor_at_level(conn, member_user_id, level)), since wallet_core stays
    location-agnostic and never walks the location tree itself. Pass None (or an empty dict) for
    a service_request Case -- the Supplier then gets the full 100%, no fee at all.

    Each fee is floor-divided from the total, so the Supplier's share absorbs any rounding
    remainder (same "remainder stays with the member share" convention as apply_free_registration
    above) -- no Qoin is ever lost to rounding. Returns {"supplier_amount": int, "fees": {level: amount}}."""
    total = wallet_balance(conn, "case", str(case_id))
    if not total:
        return {"supplier_amount": 0, "fees": {}}
    fees: dict[str, int] = {}
    fee_total = 0
    if fee_location_ids:
        for level, pct in COMMERCE_FEE_SPLIT:
            loc_id = fee_location_ids.get(level)
            if not loc_id:
                continue
            fee_amount = (total * pct) // 100
            if fee_amount <= 0:
                continue
            fees[level] = fee_amount
            fee_total += fee_amount
    supplier_amount = total - fee_total
    debit_qoins(conn, "case", str(case_id), total, reason, related_user_id=supplier_user_id)
    if supplier_amount:
        credit_qoins(conn, "user", str(supplier_user_id), supplier_amount, reason, related_user_id=supplier_user_id)
    for level, fee_amount in fees.items():
        credit_qoins(conn, level, fee_location_ids[level], fee_amount, f"{reason}_fee_{level}")
    conn.commit()
    return {"supplier_amount": supplier_amount, "fees": fees}


def has_locked_share(conn, user_id: int) -> bool:
    row = conn.execute(
        """SELECT 1 FROM wallet_transactions wt
           JOIN wallets w ON w.id = wt.wallet_id
           WHERE w.owner_type = 'user' AND w.owner_id = ? AND wt.locked = 1
           LIMIT 1""",
        (str(user_id),),
    ).fetchone()
    return bool(row)


def unlock_user_share(conn, user_id: int) -> int:
    """Applies every locked wallet_transactions row for this user's wallet: the Qoins (already
    recorded in mint_log when they were minted locked) become real qoins rows and join the
    balance, and the rows flip to unlocked. Returns the total unlocked.
    Idempotent -- a user with nothing locked just gets 0 back."""
    import qoin_core
    wallet_id = ensure_wallet(conn, "user", str(user_id))
    rows = conn.execute(
        "SELECT id, amount_qoins FROM wallet_transactions WHERE wallet_id = ? AND locked = 1",
        (wallet_id,),
    ).fetchall()
    if not rows:
        return 0
    total = sum(r["amount_qoins"] for r in rows)
    conn.execute(
        "UPDATE wallet_transactions SET locked = 0 WHERE wallet_id = ? AND locked = 1", (wallet_id,)
    )
    if total > 0:
        now = _now_iso()
        for d in qoin_core.to_qoins(total):
            conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (wallet_id, d, now))
        conn.execute(
            "UPDATE wallets SET balance_qoins = balance_qoins + ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (total, wallet_id),
        )
    conn.commit()
    return total


# ---- Ledger check (A0) ---------------------------------------------------------------------

def ledger_check(conn) -> list[dict]:
    """Every wallet whose balance_qoins cache differs from the sum of its qoins rows. Empty list
    means the single ledger is consistent. Read-only; never repairs anything."""
    rows = conn.execute(
        """SELECT w.id, w.owner_type, w.owner_id, w.balance_qoins AS cache,
                  COALESCE((SELECT SUM(q.denomination) FROM qoins q WHERE q.wallet_id = w.id), 0) AS held
             FROM wallets w"""
    ).fetchall()
    return [
        {"wallet_id": r["id"], "owner_type": r["owner_type"], "owner_id": r["owner_id"],
         "balance_qoins": r["cache"], "qoins_sum": r["held"]}
        for r in rows if r["cache"] != r["held"]
    ]


def record_ledger_check(conn) -> dict:
    """Runs ledger_check() and stores the result in ledger_check_runs (the nightly job and the
    admin endpoint both call this), so staff can see when the ledger was last confirmed whole.
    Returns {"checked_at", "wallets", "mismatches": [...]}. Commits."""
    import json
    conn.execute("""CREATE TABLE IF NOT EXISTS ledger_check_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, checked_at TEXT NOT NULL, wallets INTEGER NOT NULL,
        mismatch_count INTEGER NOT NULL, mismatches_json TEXT)""")
    bad = ledger_check(conn)
    wallets = conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0]
    at = _now_iso()
    conn.execute(
        "INSERT INTO ledger_check_runs (checked_at, wallets, mismatch_count, mismatches_json) VALUES (?, ?, ?, ?)",
        (at, wallets, len(bad), json.dumps(bad[:200]) if bad else None),
    )
    conn.commit()
    return {"checked_at": at, "wallets": wallets, "mismatches": bad}


# ---- Weekly transaction history (private wallets and every location wallet) ----
# The Monday-00:00 boundary matches the founder's own spec ("updates when Sunday ends and Monday
# begins"); ISO weeks already start on Monday, so grouping by isocalendar() week gives that for free.
HISTORY_MONTHS = 3


def _week_key(created_at: str) -> tuple[int, int]:
    d = dt.datetime.fromisoformat(created_at.replace(" ", "T")).date()
    iso = d.isocalendar()
    return iso[0], iso[1]


def _week_range(year: int, week: int) -> tuple[dt.date, dt.date]:
    monday = dt.date.fromisocalendar(year, week, 1)
    return monday, monday + dt.timedelta(days=6)


def weekly_history(conn, owner_type: str, owner_id: str, include_older: bool = False) -> dict:
    """Every unlocked transaction, grouped into ISO weeks (Monday-Sunday), newest first.
    Only the last HISTORY_MONTHS are returned unless `include_older` (council members only, per spec)."""
    wallet = conn.execute("SELECT id FROM wallets WHERE owner_type = ? AND owner_id = ?", (owner_type, owner_id)).fetchone()
    if not wallet:
        return {"balance_qoins": 0, "weeks": [], "older_weeks_hidden": 0}
    rows = conn.execute(
        "SELECT amount_qoins, reason, created_at FROM wallet_transactions WHERE wallet_id = ? AND locked = 0 ORDER BY created_at DESC",
        (wallet["id"],),
    ).fetchall()
    cutoff = dt.date.today() - dt.timedelta(days=30 * HISTORY_MONTHS)
    weeks: dict[tuple[int, int], dict] = {}
    older_weeks = set()
    for r in rows:
        key = _week_key(r["created_at"])
        start, end = _week_range(*key)
        if end < cutoff and not include_older:
            older_weeks.add(key)
            continue
        wk = weeks.setdefault(key, {"year": key[0], "week": key[1], "start": start.isoformat(), "end": end.isoformat(), "rows": [], "change": 0})
        wk["rows"].append({"amount": r["amount_qoins"], "reason": r["reason"], "at": r["created_at"]})
        wk["change"] += r["amount_qoins"]
    ordered = sorted(weeks.values(), key=lambda w: (w["year"], w["week"]), reverse=True)
    return {"balance_qoins": wallet_balance(conn, owner_type, owner_id), "weeks": ordered, "older_weeks_hidden": len(older_weeks)}


# ---- Referral volume bonus (2026-10-25) ----
# One-time Qoins for a referrer who crosses a threshold of free-registration referrals in a
# single ISO week -- on top of the 1 Qoin `apply_free_registration` already mints per
# referral, never a replacement for it. (threshold, Qoins) pairs; the highest threshold reached
# wins each time this is checked. Approved by the founder as-is -- not meant to be tuned casually.
BONUS_TIERS = ((3, 1), (7, 3), (15, 7))


def check_and_award_bonus(conn, referrer_user_id: int | None) -> int | None:
    """Call once per registration that named a referrer, right after `apply_free_registration`.
    Counts how many users this referrer referred in the current ISO week and, if a new
    BONUS_TIERS threshold has just been reached, mints that tier's bonus once.
    Safe to call every time a referral lands in the same week -- `referral_bonus_awards`'
    UNIQUE(referrer_user_id, period_type, period_key, tier) makes a repeat award a no-op, not a
    double mint. Returns the tier number (1-based) just awarded, or None if nothing was awarded
    (no referrer, no wallet yet, below the lowest threshold, or this tier was already awarded)."""
    if referrer_user_id is None:
        return None
    # UTC, not local dt.date.today() -- users.created_at is stored via SQLite's CURRENT_TIMESTAMP
    # (UTC). Near UTC midnight (~5:30am IST) local-today and the stored date disagree, so a
    # local-today boundary here would miscount referrals right at the week edge.
    iso_year, iso_week, _ = dt.datetime.now(dt.timezone.utc).date().isocalendar()
    period_key = f"{iso_year}-W{iso_week:02d}"
    monday, sunday = _week_range(iso_year, iso_week)
    # Counts users.referred_by_user_id directly (each referred member's OWN registration
    # timestamp), not wallet_transactions, so the count does not depend on how the per-referral
    # reward is recorded.
    count = conn.execute(
        """SELECT COUNT(*) FROM users
           WHERE referred_by_user_id = ? AND date(created_at) BETWEEN date(?) AND date(?)""",
        (referrer_user_id, monday.isoformat(), sunday.isoformat()),
    ).fetchone()[0]
    tier = None
    for i, (threshold, _) in enumerate(BONUS_TIERS, start=1):
        if count >= threshold:
            tier = i
    if tier is None:
        return None
    qoins_awarded = BONUS_TIERS[tier - 1][1]
    try:
        conn.execute(
            """INSERT INTO referral_bonus_awards
               (referrer_user_id, period_type, period_key, tier, qoins_awarded, cycle_id)
               VALUES (?, 'week', ?, ?, ?, ?)""",
            (referrer_user_id, period_key, tier, qoins_awarded, cycle_middleware.get_active_cycle_id(conn)),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        return None  # this tier was already awarded for this referrer this week
    mint_qoins(conn, "user", str(referrer_user_id), qoins_awarded, "referral_volume_bonus")
    conn.commit()
    return tier
