"""Status rewards and tunable settings (owner decisions 1 and 15, 29 Dec 2026):
  status_rewards -- one row per paid round (round_id is the key, so a round never pays twice);
  qm_settings / qm_settings_log -- numbers the Founder can change in the Back Office, every change
  logged. Defaults stay in code (status_core.DEFAULTS, status_rewards_core.DEFAULTS).
Additive only.
"""
from __future__ import annotations

import settings_core
import status_core


def run(conn) -> None:
    settings_core.ensure_tables(conn)
    status_core.ensure_tables(conn)
    print("    status_rewards, qm_settings, qm_settings_log ready.")
