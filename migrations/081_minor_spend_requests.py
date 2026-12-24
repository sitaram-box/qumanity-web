"""Members under 18: Qoin spend approvals (owner policy 24 Dec 2026; minor_core.py).
  minor_spend_requests -- a minor's request to spend Qoins, decided by a guardian or, with no
                          guardian, the village council (or its stand-in). An approval is used once
                          by wallet_core.debit_qoins() for exactly its amount and purpose.
Additive only; nothing existing changes.
"""
from __future__ import annotations

import minor_core


def run(conn) -> None:
    minor_core.ensure_spend_tables(conn)
    print("    minor_spend_requests ready.")
