"""Random device number for the duplicate-account check (2026-12-24, optional diff; device_core.py).

Checks: the site sets one random, HttpOnly, first-party qm_device cookie (not on static files);
only a keyed hash is stored, never the number; two accounts made on one device with the same name
and birth date are flagged with "same device" as the extra signal; a family sharing the device with
different names is not; an assisted sign-up is not recorded against the helper's device; the
member's data download lists their device rows and erasing the account deletes them.

Standalone script like the other tests here. Run with: python3 tests/test_device_links.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ.pop("QM_ADMIN_PRIVATE_IDS", None)

import app as appmod  # noqa: E402
import data_rights_core  # noqa: E402
import db as dbmod  # noqa: E402
import device_core  # noqa: E402

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def raw(sql, params=()):
    c = dbmod.get_db()
    try:
        return c.execute(sql, params).fetchall()
    finally:
        c.close()


c = dbmod.get_db()
for vid, name in (("CS.DL.3.4.1A", "Rohini Sector 24"), ("CS.DL.3.4.1B", "Rohini Sector 25")):
    c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, 'CS.DL.3.4', ?)", (vid, name))
c.commit()
c.close()


def place(vid):
    return {"continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
            "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
            "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
            "village": {"id": vid, "name": vid}}


client = appmod.app.test_client()


def register(cl, name, dob, vid, tob="06:00", assisted=False):
    res = cl.post("/api/auth/register", json={
        "name": name, "gender": "male", "dob": dob, "tob": tob, "language": "English", "email": "", "phone": "",
        "pin": "12345", "birth_location": {k: place(vid)[k] for k in ("continent", "country", "zone", "state")},
        "present_location": place(vid), "assisted": assisted, "confirm_new_account_despite_duplicate": True,
    })
    assert res.status_code == 201, res.get_data(as_text=True)[:300]
    if not assisted:
        cl.get("/logout")
    return res.get_json()


def cookie(cl):
    ck = cl.get_cookie(device_core.COOKIE)
    return ck.value if ck else None


res = client.get("/privacy")
header = " ".join(res.headers.getlist("Set-Cookie"))
check("first visit sets the qm_device cookie", device_core.COOKIE + "=" in header)
check("cookie is HttpOnly and SameSite=Lax", "HttpOnly" in header and "SameSite=Lax" in header)
token = cookie(client)
check("cookie is a random token", device_core.valid(token))
res2 = client.get("/privacy")
check("not set again once present", device_core.COOKIE + "=" not in " ".join(res2.headers.getlist("Set-Cookie")))
other = appmod.app.test_client()
res3 = other.get("/static/css/style.css")
check("not set on static files", device_core.COOKIE + "=" not in " ".join(res3.headers.getlist("Set-Cookie")))

a = register(client, "Sunil Verma", "1985-09-09", "CS.DL.3.4.1A", tob="06:00")
b = register(client, "Sunil Varma", "1985-09-09", "CS.DL.3.4.1B", tob="19:00")
rows = raw("SELECT device_hash FROM device_links WHERE user_id IN (?, ?)", (a["user_id"], b["user_id"]))
check("both accounts linked to the device", len(rows) == 2)
check("only a hash is stored, never the number", rows and all(token not in r[0] and len(r[0]) == 64 for r in rows))
lo, hi = sorted((a["user_id"], b["user_id"]))
flag = raw("SELECT signals_json FROM duplicate_flags WHERE user_low = ? AND user_high = ?", (lo, hi))
check("same name + DOB + same device -> flagged with 'device'", flag and "device" in json.loads(flag[0][0]))
c1 = register(client, "Anil Gupta", "1960-01-01", "CS.DL.3.4.1B")
c2 = register(client, "Kavita Gupta", "1962-02-02", "CS.DL.3.4.1B")
check("a family sharing the device with different names and dates -> not flagged",
      not raw("SELECT 1 FROM duplicate_flags WHERE user_low IN (?, ?) AND user_high IN (?, ?)",
              (c1["user_id"], c2["user_id"], c1["user_id"], c2["user_id"])))

helper_client = appmod.app.test_client()
helper_client.get("/privacy")
helper = register(helper_client, "Helper Agent", "1980-05-05", "CS.DL.3.4.1A")
helper_client.post("/login", json={"private_id": helper["private_code"], "pin": "12345"})
assisted = register(helper_client, "Assisted Person", "1950-06-06", "CS.DL.3.4.1A", assisted=True)
check("assisted sign-up is not recorded against the helper's device",
      not raw("SELECT 1 FROM device_links WHERE user_id = ?", (assisted["user_id"],)))

conn = dbmod.get_db()
bundle = data_rights_core.export_bundle(conn, a["user_id"])
check("data download lists the member's device rows", len(bundle.get("devices", [])) == 1)
req = data_rights_core.request_erasure(conn, a["user_id"], "test")
data_rights_core.erase(conn, req["id"], helper["user_id"], "test")
conn.close()
check("erasing the account deletes its device rows", not raw("SELECT 1 FROM device_links WHERE user_id = ?", (a["user_id"],)))

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("\nAll checks passed.")
