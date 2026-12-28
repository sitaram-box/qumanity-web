"""Status on the Collective Board (owner approved 29 Dec 2026): status_posts, status_rounds (one per
level reached; also the Freeze record), status_votes (insert-only: triggers refuse UPDATE always and
DELETE while the round is open), status_views, status_notices, status_voter_karma, status_job_runs.
Additive only: new tables; nothing existing changes. See status_core.py.
"""
from __future__ import annotations

import status_core


def run(conn) -> None:
    status_core.ensure_tables(conn)
    print("    status_posts, status_rounds, status_votes (+ triggers), status_views ready.")
