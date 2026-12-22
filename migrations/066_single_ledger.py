"""A0 single ledger (owner approval 2026-12-22): one source of truth for every wallet, whole Qoins only.

Before this, two ledgers disagreed. wallet_core._credit() (registration split, referral bonus,
vote unlock, paid board posts) changed only the wallets.balance_qoins cache, while credit_qoins()
and debit_qoins() also kept a `qoins` row per physical Qoin, and debit_qoins() only looked at
those rows. So Qoins credited the old way could not be spent, and a paid post left rows behind.

Every write path updated balance_qoins, so the cache is the complete balance. This migration:

  1. Creates mint_log (owner decision A-D6: every newly minted Qoin is logged).
  2. Paise go away: a wallet with any paisa_balance left over from the old 10-paise registration
     split gets ONE whole Qoin (rounded up, owner-approved), logged as a mint with reason
     'a0_paise_round_up', and its paisa_balance is set to 0. The column is kept but no longer written.
  3. Makes the qoins rows match balance_qoins for every wallet:
       - cache above rows: the missing amount is added as new qoins rows (these Qoins already
         existed as balance, so this is NOT logged as a mint; the wallet_transactions history
         is unchanged);
       - rows above cache (a paid post took balance but left rows): the wallet's rows are
         rebuilt as qoin_core.to_qoins(balance_qoins). The old rows are copied to
         qoins_a0_removed first, so nothing is lost and every step can be audited.

All of steps 2-3 run in ONE transaction: on any error, or if the ledger check still finds a
mismatch at the end, everything is rolled back and the migration stops.

No balance a member can see changes, except +1 Qoin where paise were left over. Locked
registration shares stay locked. Safe to re-run: on a second run every wallet already matches
and no paise are left, so nothing is touched.

Run via tools/run_migrations.py (calls run(conn)).
"""
from __future__ import annotations

import datetime as dt


def run(conn) -> None:
    import qoin_core
    import wallet_core

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "wallets" not in tables:
        print("    wallets does not exist yet; nothing to do.")
        return

    wallet_core.ensure_mint_log(conn)
    conn.execute("""CREATE TABLE IF NOT EXISTS qoins (
        id INTEGER PRIMARY KEY AUTOINCREMENT, wallet_id INTEGER NOT NULL, denomination INTEGER NOT NULL,
        created_at TEXT NOT NULL, FOREIGN KEY (wallet_id) REFERENCES wallets(id))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_qoins_wallet ON qoins(wallet_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS qoins_a0_removed (
        id INTEGER PRIMARY KEY, wallet_id INTEGER NOT NULL, denomination INTEGER NOT NULL,
        created_at TEXT NOT NULL, removed_at TEXT NOT NULL, reason TEXT NOT NULL)""")
    conn.commit()  # table setup only; the data changes below are one transaction
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    try:
        rounded, added, rebuilt = _apply(conn, qoin_core, wallet_core, now)
        bad = wallet_core.ledger_check(conn)
        if bad:
            raise RuntimeError(f"ledger still inconsistent after A0 for {len(bad)} wallet(s); rolled back: {bad[:5]}")
    except BaseException:
        conn.rollback()
        raise
    conn.commit()
    print(f"    single ledger ready: {rounded} wallet(s) had paise rounded up to 1 Qoin, "
          f"{added} wallet(s) got missing Qoin rows, {rebuilt} wallet(s) had extra rows rebuilt "
          f"(old rows kept in qoins_a0_removed).")


def _apply(conn, qoin_core, wallet_core, now):
    # 2. paise -> one whole Qoin
    rounded = 0
    cols = {r[1] for r in conn.execute("PRAGMA table_info(wallets)")}
    if "paisa_balance" in cols:
        for w in conn.execute(
            "SELECT id, owner_type, owner_id FROM wallets WHERE paisa_balance > 0"
        ).fetchall():
            wallet_core._log_mint(conn, w[0], w[1], w[2], 1, "a0_paise_round_up")
            conn.execute(
                """INSERT INTO wallet_transactions (wallet_id, amount_qoins, reason, locked)
                   VALUES (?, 1, 'a0_paise_round_up', 0)""",
                (w[0],),
            )
            conn.execute(
                "UPDATE wallets SET balance_qoins = balance_qoins + 1, paisa_balance = 0, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (w[0],),
            )
            rounded += 1

    # 3. qoins rows follow the cache
    added = rebuilt = 0
    for w in conn.execute(
        """SELECT w.id, w.balance_qoins AS cache,
                  COALESCE((SELECT SUM(q.denomination) FROM qoins q WHERE q.wallet_id = w.id), 0) AS held
             FROM wallets w"""
    ).fetchall():
        wallet_id, cache, held = w[0], w[1], w[2]
        if cache == held:
            continue
        if cache < 0:
            raise RuntimeError(f"wallet {wallet_id} has a negative balance ({cache}); stopping, nothing changed")
        if cache > held:
            for d in qoin_core.to_qoins(cache - held):
                conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (wallet_id, d, now))
            added += 1
        else:
            conn.execute(
                """INSERT INTO qoins_a0_removed (id, wallet_id, denomination, created_at, removed_at, reason)
                   SELECT id, wallet_id, denomination, created_at, ?, 'a0_rows_above_balance'
                     FROM qoins WHERE wallet_id = ?""",
                (now, wallet_id),
            )
            conn.execute("DELETE FROM qoins WHERE wallet_id = ?", (wallet_id,))
            for d in qoin_core.to_qoins(cache):
                conn.execute("INSERT INTO qoins (wallet_id, denomination, created_at) VALUES (?, ?, ?)", (wallet_id, d, now))
            rebuilt += 1

    return rounded, added, rebuilt
