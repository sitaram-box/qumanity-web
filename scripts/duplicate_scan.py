"""First pass of the duplicate-account check over every live account (2026-12-24).

    python3 scripts/duplicate_scan.py            # report only: counts, nothing saved
    python3 scripts/duplicate_scan.py --apply    # save the flags for council/Mentor review

Uses QM_DB_PATH like the app. Never retires, merges or changes any account: it only opens flags
in the Back Office "Possible duplicates" queue. See duplicate_core.py.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
import duplicate_core  # noqa: E402


def main(argv) -> int:
    apply = "--apply" in argv
    conn = db.get_db()
    try:
        report = duplicate_core.scan_all(conn, apply=apply)
    finally:
        conn.close()
    for k, v in report.items():
        print(f"{k}: {v}")
    print("saved" if apply else "report only: nothing saved (add --apply to save)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
