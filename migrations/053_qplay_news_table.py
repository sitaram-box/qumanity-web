"""Q-Play Phase 4 (2026-11-30): adds qplay_news. app.py's ensure_database_ready() already calls
qplay_core.ensure_tables(conn) directly (same list as announcements_core/reports_core), but this
migration is the thing the run_migrations.py-only test-harness convention (tests/test_*.py's
build_schema()) actually runs, and it re-imports the module's own SCHEMA rather than duplicating
the CREATE TABLE statement a second time.
"""
from __future__ import annotations


def run(conn) -> None:
    import qplay_core
    qplay_core.ensure_tables(conn)
    print("    qplay_news ready.")
