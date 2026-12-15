"""India revenue-geography plan, Phase B prerequisite (2026-12-14): Q-Mail to a retired council.

Adds qpunch_queue_messages.addressed_to, the exact council address a member wrote to. Once a place
is merged or moved (location_id_history), a message to its old council address follows the
crosswalk into the surviving council's queue, and the queue row's location_id is the survivor;
addressed_to keeps what the member actually typed so their Sent copy is unchanged.

Existing rows are filled ONCE from their current address (the same join the Sent view already
uses), so messages written before any merge keep showing their original address after a merge
re-points their location_id. Rows with no address (e.g. a staff note) stay NULL. Adds one column;
no location ID is changed. Safe to re-run: the backfill only touches rows that are still NULL.
"""
from __future__ import annotations


def run(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(qpunch_queue_messages)")}
    if not cols:
        print("    qpunch_queue_messages does not exist yet; nothing to do.")
        return
    if "addressed_to" not in cols:
        conn.execute("ALTER TABLE qpunch_queue_messages ADD COLUMN addressed_to TEXT")
    cur = conn.execute(
        """UPDATE qpunch_queue_messages
              SET addressed_to = (SELECT qp.full_address FROM qpunch_addresses qp
                                   WHERE qp.level = qpunch_queue_messages.level
                                     AND qp.location_id = qpunch_queue_messages.location_id)
            WHERE addressed_to IS NULL"""
    )
    conn.commit()
    print(f"    qpunch_queue_messages.addressed_to ready ({cur.rowcount} existing message(s) checked).")
