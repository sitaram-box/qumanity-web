"""Status images (owner decision 12, 29 Dec 2026): status_media_core and the /api/status media routes.

  - Every upload is re-encoded: EXIF (GPS) removed, rotation applied, longest side 1080 px, thumbnail
    360 px; stored in the separate status_media.db file, never in the main database.
  - Drafts belong to their owner; at most 5 per status; someone else's draft cannot be attached.
  - Only someone who may see the status gets its pictures (404 otherwise).
  - End of run in the Freeze archive: 720 px copy; removed status: pictures gone; drafts expire.

Standalone script like the other tests here. Run with: python3 tests/test_status_media.py
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
MEDIA = _DB_PATH + ".status_media.db"
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ["QM_STATUS_MEDIA_DB_PATH"] = MEDIA

from PIL import Image  # noqa: E402

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import status_core as sc  # noqa: E402
import status_media_core as smc  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


LOC = {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
       "zone": {"id": "IND/ES", "name": "East"}, "state": {"id": "ES.OR", "name": "Odisha"},
       "district": {"id": "ES.OR.D", "name": "Puri"}, "tehsil": {"id": "ES.OR.D.1", "name": "Puri"},
       "village": {"id": "ES.OR.D.1.1", "name": "Chandanpur"}}
OTHER = dict(LOC, tehsil={"id": "ES.OR.D.2", "name": "Satyabadi"}, village={"id": "ES.OR.D.2.1", "name": "Other"})

conn = dbmod.get_db()
sc.ensure_tables(conn)
NOW = dt.datetime.now(dt.timezone.utc)


def member(loc=LOC):
    cur = conn.execute(
        "INSERT INTO users (name, gender, dob, tob, birth_location_json, present_location_json, created_at, is_demo) "
        "VALUES ('M', 'female', '1990-01-01', '06:00', '{}', ?, ?, 0)",
        (json.dumps(loc), (NOW - dt.timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    return cur.lastrowid


def jpeg_with_gps(w=3000, h=2000, orientation=6):
    img = Image.new("RGB", (w, h), (200, 40, 40))
    exif = Image.Exif()
    exif[0x0112] = orientation          # rotate 90 on display
    exif[0x010F] = "PhoneMaker"         # stands in for the GPS block: all EXIF must go
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif.tobytes(), quality=70)
    return out.getvalue()


def client_for(uid):
    c = appmod.app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
    return c


def test_reencode():
    print("Re-encoding")
    raw = jpeg_with_gps()
    check("test picture really has EXIF", b"Exif" in raw[:200])
    d = smc.save_draft(1, raw)
    row = smc.connect().execute("SELECT * FROM status_media WHERE id = ?", (d["id"],)).fetchone()
    im = Image.open(io.BytesIO(row["bytes"]))
    check("rotation applied (portrait now) and 1080 px longest side", im.height == 1080 and im.width == 720)
    check("EXIF removed", not im.getexif() and b"Exif" not in row["bytes"][:200])
    th = Image.open(io.BytesIO(row["thumb"]))
    check("thumbnail 360 px", max(th.size) == 360)
    check("stored in the separate media file, not the main database",
          not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'status_media'").fetchone() and os.path.exists(MEDIA))
    try:
        smc.save_draft(1, b"not a picture")
        check("non-picture refused", False)
    except smc.MediaError as e:
        check("non-picture refused", e.error_code == "status.image_type")
    try:
        smc.save_draft(1, b"x" * (3 * 1024 * 1024 + 1))
        check("over 3 MB refused", False)
    except smc.MediaError as e:
        check("over 3 MB refused", e.error_code == "status.image_too_big")


def test_api_flow():
    print("Upload, post, see, freeze, remove")
    a, r, stranger = member(), member(), member(OTHER)
    ca, cr, cs = client_for(a), client_for(r), client_for(stranger)
    ids = []
    for _ in range(2):
        res = ca.post("/api/status/media", data={"image": (io.BytesIO(jpeg_with_gps(800, 600, 1)), "p.jpg")},
                      content_type="multipart/form-data")
        check("upload 201", res.status_code == 201)
        ids.append(res.get_json()["id"])
    res = cs.post("/api/status", json={"text": "", "media_ids": ids})
    check("someone else's drafts cannot be posted", res.status_code == 400 and res.get_json()["error_code"] == "status.image_missing")
    res = ca.post("/api/status", json={"text": "", "media_ids": ids * 3})
    check("same picture twice refused", res.status_code == 400)
    res = ca.post("/api/status", json={"text": "Rath Yatra", "media_ids": ids})
    check("post with 2 pictures 201", res.status_code == 201)
    sid = res.get_json()["status_id"]
    check("media_count stored", conn.execute("SELECT media_count FROM status_posts WHERE id = ?", (sid,)).fetchone()[0] == 2)
    img = cr.get(f"/api/status/{sid}/image/0")
    check("a resident gets the picture", img.status_code == 200 and img.mimetype == "image/jpeg")
    check("...and the thumbnail", cr.get(f"/api/status/{sid}/image/1?thumb=1").status_code == 200)
    check("a stranger gets 404", cs.get(f"/api/status/{sid}/image/0").status_code == 404)
    # End of run: frozen keeps a 720 px copy
    voters = [member() for _ in range(3)]
    for v in voters:
        sc.cast_vote(conn, v, LOC, sid, 1, now=NOW + dt.timedelta(hours=1))
    other_ids = []
    for k in range(5):  # five better statuses so this one is 6th and frozen
        uid = member()
        s2 = sc.post_status(conn, uid, LOC, f"better {k}", now=NOW - dt.timedelta(minutes=k + 1))
        other_ids.append(s2)
        for v in voters + [member() for _ in range(2)]:
            sc.cast_vote(conn, v, LOC, s2, 1, now=NOW + dt.timedelta(hours=1))
    sc.run_round(conn, NOW + dt.timedelta(days=2))
    out = conn.execute("SELECT outcome FROM status_rounds WHERE status_id = ? AND level = 'village'", (sid,)).fetchone()[0]
    check("status frozen", out == "frozen")
    big = Image.open(io.BytesIO(smc.get(sid, 0)[0]))
    check("frozen picture shrunk to 720 px", max(big.size) == 720)
    # a removed status loses its pictures
    res = ca.post("/api/status/media", data={"image": (io.BytesIO(jpeg_with_gps(500, 500, 1)), "p.jpg")},
                  content_type="multipart/form-data")
    mid = res.get_json()["id"]
    b = member()
    s3 = sc.post_status(conn, b, LOC, "x", media_count=1, now=NOW)
    smc.attach(b, s3, [mid])  # mid is a's draft: b cannot attach it
    check("cannot attach to another member's draft", smc.get(s3, 0) is None)
    res = client_for(b).post("/api/status/media", data={"image": (io.BytesIO(jpeg_with_gps(500, 500, 1)), "p.jpg")},
                             content_type="multipart/form-data")
    smc.attach(b, s3, [res.get_json()["id"]])
    sc.run_round(conn, NOW + dt.timedelta(days=4))
    check("removed (score 0) status: pictures gone", smc.get(s3, 0) is None)
    n = smc.purge_drafts(NOW + dt.timedelta(days=5))
    check("unused draft expires after 24 hours", n >= 1)
    check("draft delete route", ca.delete("/api/status/media/999999").get_json()["ok"] is False)


test_reencode()
test_api_flow()
conn.close()
for p in (_DB_PATH, MEDIA):
    if os.path.exists(p):
        os.remove(p)
print()
if FAILS:
    print(f"FAILED {len(FAILS)}:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All status media checks passed.")
