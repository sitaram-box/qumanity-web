"""Random device number for the duplicate-account check (2026-12-24, optional; see device_core.py).
  device_links  -- keyed hash of a random first-party device number, per account, first/last seen.
Additive only.
"""
from __future__ import annotations

import device_core


def run(conn) -> None:
    device_core.ensure_tables(conn)
    print("    device_links ready.")
