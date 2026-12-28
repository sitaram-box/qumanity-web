"""Status images (owner decision 12, 29 Dec 2026): the status_media table lives in its OWN file,
status_media.db, beside the main database (QM_STATUS_MEDIA_DB_PATH overrides the path), so photos
never swell the main database or its backups. This creates that file and table. Nothing in the main
database changes. See status_media_core.py.
"""
from __future__ import annotations

import status_media_core


def run(conn) -> None:
    c = status_media_core.connect()
    c.close()
    print(f"    status_media ready in {status_media_core.db_path()}.")
