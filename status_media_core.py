"""Status images (owner decision 12, 29 Dec 2026): up to 5 per status, kept in their own SQLite file,
status_media.db, beside the main database, so photos never swell the main database or its backups.

  - Every upload is re-encoded with Pillow, never stored raw: rotation from EXIF is applied, then all
    EXIF (phone GPS included) is dropped. Live copy: JPEG, longest side 1080 px. Thumbnail: 360 px.
  - An upload starts as a draft owned by the member (status_id NULL). Posting the status attaches
    the drafts (at most 5, only the member's own). Drafts not used within 24 hours are deleted.
  - When a status's run ends in the Freeze archive the live copy is shrunk to 720 px (the
    thumbnail stays). Removed and purged statuses lose their images at once.
  - The composer's designed cards (text, theme, emoji) are drawn in the browser and uploaded here
    like any photo, so every script is shaped by the browser's own fonts.

The file path: QM_STATUS_MEDIA_DB_PATH, else status_media.db in the main database's folder.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import os
import sqlite3

from PIL import Image, ImageOps

LIVE_SIDE = 1080
FROZEN_SIDE = 720
THUMB_SIDE = 360
JPEG_QUALITY = 82
MAX_UPLOAD_BYTES = 3 * 1024 * 1024
MAX_PIXELS = 40_000_000          # refuse decompression bombs before decoding
DRAFT_HOURS = 24
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "MPO"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS status_media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    status_id INTEGER,
    position INTEGER,
    generated INTEGER NOT NULL DEFAULT 0,
    mime TEXT NOT NULL DEFAULT 'image/jpeg',
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    bytes BLOB NOT NULL,
    thumb BLOB NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    frozen INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_status_media_status ON status_media(status_id, position);
CREATE INDEX IF NOT EXISTS idx_status_media_draft ON status_media(owner_id, status_id);
"""


class MediaError(ValueError):
    def __init__(self, message, error_code):
        super().__init__(message)
        self.error_code = error_code


def db_path() -> str:
    env = os.environ.get("QM_STATUS_MEDIA_DB_PATH")
    if env:
        return env
    import db
    return os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)), "status_media.db")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def _jpeg(img: Image.Image, side: int) -> tuple[bytes, int, int]:
    im = img.copy()
    im.thumbnail((side, side), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
    return out.getvalue(), im.width, im.height


def _decode(raw: bytes) -> Image.Image:
    if not raw:
        raise MediaError("Choose a picture first.", "status.image_missing")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise MediaError("A picture can be at most 3 MB.", "status.image_too_big")
    try:
        probe = Image.open(io.BytesIO(raw))
        if probe.format not in ALLOWED_FORMATS:
            raise MediaError("Use a JPG, PNG, WEBP or GIF picture.", "status.image_type")
        if probe.width * probe.height > MAX_PIXELS:
            raise MediaError("This picture is too large.", "status.image_too_big")
        img = Image.open(io.BytesIO(raw))
        img.seek(0)
        img = ImageOps.exif_transpose(img)
    except MediaError:
        raise
    except Exception:
        raise MediaError("This file is not a picture we can read.", "status.image_type")
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    return img


def save_draft(owner_id: int, raw: bytes, generated: bool = False, now=None) -> dict:
    """Re-encode an upload and keep it as the member's draft. Returns {id, width, height, size}."""
    now = now or _now()
    img = _decode(raw)
    live, w, h = _jpeg(img, LIVE_SIDE)
    thumb, _tw, _th = _jpeg(img, THUMB_SIDE)
    conn = connect()
    try:
        drafts = conn.execute("SELECT COUNT(*) FROM status_media WHERE owner_id = ? AND status_id IS NULL AND created_at > ?",
                              (owner_id, _iso(now - dt.timedelta(hours=DRAFT_HOURS)))).fetchone()[0]
        if drafts >= 10:
            raise MediaError("Too many pictures waiting. Post or remove some first.", "status.too_many_drafts")
        cur = conn.execute(
            """INSERT INTO status_media (owner_id, generated, width, height, bytes, thumb, sha256, size, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (owner_id, 1 if generated else 0, w, h, live, thumb, hashlib.sha256(live).hexdigest(), len(live), _iso(now)))
        conn.commit()
        return {"id": cur.lastrowid, "width": w, "height": h, "size": len(live)}
    finally:
        conn.close()


def remove_draft(owner_id: int, media_id: int) -> bool:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM status_media WHERE id = ? AND owner_id = ? AND status_id IS NULL", (media_id, owner_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def check_drafts(owner_id: int, media_ids: list[int], max_images: int = 5, now=None) -> None:
    """Before the status row is written: the ids must be the member's own unused drafts."""
    now = now or _now()
    if len(media_ids) != len(set(media_ids)):
        raise MediaError("The same picture was added twice.", "status.image_twice")
    if len(media_ids) > max_images:
        raise MediaError(f"A status can have at most {max_images} images.", "status.too_many_images")
    if not media_ids:
        return
    conn = connect()
    try:
        n = conn.execute(
            f"SELECT COUNT(*) FROM status_media WHERE owner_id = ? AND status_id IS NULL AND created_at > ? "
            f"AND id IN ({','.join('?' * len(media_ids))})",
            (owner_id, _iso(now - dt.timedelta(hours=DRAFT_HOURS)), *media_ids)).fetchone()[0]
    finally:
        conn.close()
    if n != len(media_ids):
        raise MediaError("A picture was not found. Add it again.", "status.image_missing")


def attach(owner_id: int, status_id: int, media_ids: list[int]) -> None:
    conn = connect()
    try:
        for pos, mid in enumerate(media_ids):
            conn.execute("UPDATE status_media SET status_id = ?, position = ? WHERE id = ? AND owner_id = ? AND status_id IS NULL",
                         (status_id, pos, mid, owner_id))
        conn.commit()
    finally:
        conn.close()


def get(status_id: int, position: int, thumb: bool = False):
    """(bytes, mime) or None."""
    conn = connect()
    try:
        row = conn.execute(f"SELECT {'thumb' if thumb else 'bytes'} AS b, mime FROM status_media WHERE status_id = ? AND position = ?",
                           (status_id, position)).fetchone()
        return (row["b"], row["mime"]) if row else None
    finally:
        conn.close()


def get_draft(owner_id: int, media_id: int):
    conn = connect()
    try:
        row = conn.execute("SELECT thumb, mime FROM status_media WHERE id = ? AND owner_id = ?", (media_id, owner_id)).fetchone()
        return (row["thumb"], row["mime"]) if row else None
    finally:
        conn.close()


def shrink_for_freeze(status_id: int) -> int:
    """At the end of a run: live copies become 720 px. Returns how many were shrunk."""
    conn = connect()
    try:
        rows = conn.execute("SELECT id, bytes FROM status_media WHERE status_id = ? AND frozen = 0", (status_id,)).fetchall()
        for r in rows:
            img = Image.open(io.BytesIO(r["bytes"])).convert("RGB")
            small, w, h = _jpeg(img, FROZEN_SIDE)
            conn.execute("UPDATE status_media SET bytes = ?, width = ?, height = ?, size = ?, sha256 = ?, frozen = 1 WHERE id = ?",
                         (small, w, h, len(small), hashlib.sha256(small).hexdigest(), r["id"]))
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def delete_for_status(status_id: int) -> int:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM status_media WHERE status_id = ?", (status_id,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def purge_drafts(now=None) -> int:
    now = now or _now()
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM status_media WHERE status_id IS NULL AND created_at <= ?",
                           (_iso(now - dt.timedelta(hours=DRAFT_HOURS)),))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def usage() -> dict:
    """For the Back Office: how much the media file holds."""
    conn = connect()
    try:
        r = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) + COALESCE(SUM(LENGTH(thumb)), 0) AS b FROM status_media").fetchone()
        return {"images": r["n"], "bytes": r["b"]}
    finally:
        conn.close()
