"""Verifies the public people-count rule (owner decision, 2026-12-26): 0 stays 0, 1-4 is "<5",
5 or more is rounded to the nearest 5, so a hidden "<5" can't be worked out by subtraction.
Checks the helper and that every public stats route uses it.
Run with: python3 tests/test_count_privacy.py
"""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_fd, _DB = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import count_privacy as cp  # noqa: E402
import app as appmod  # noqa: E402
import elemental_core  # noqa: E402
import explore_core  # noqa: E402

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


print("the rule")
check("0 stays 0", cp.public_count(0) == 0)
check("1..4 -> <5", all(cp.public_count(n) == "<5" for n in (1, 2, 3, 4)))
check("5,6,7 -> 5; 8,9 -> 10", [cp.public_count(n) for n in (5, 6, 7, 8, 9)] == [5, 5, 5, 10, 10])
check("356 -> 355, 178 -> 180, 175 -> 175", [cp.public_count(n) for n in (356, 178, 175)] == [355, 180, 175])
check("strings, None and bools pass through", cp.public_count("<5") == "<5" and cp.public_count(None) is None and cp.public_count(True) is True)
check("every result of 5+ is a multiple of 5", all(cp.public_count(n) % 5 == 0 for n in range(5, 2000)))
check("never more than 2 away", all(abs(cp.public_count(n) - n) <= 2 for n in range(5, 2000)))
check("share uses rounded counts (142 of 356 -> 140/355 = 39%)", cp.public_share(142, 356) == 39)
check("share hidden when a side is <5", cp.public_share(3, 100) is None and cp.public_share(0, 0) is None)

print("the subtraction from the owner's example no longer works")
total, male, female = (cp.public_count(n) for n in (356, 175, 178))
check("355 - 175 - 180 = 0, not the hidden 3", total - male - female == 0)

print("every module uses the same rule")
check("app._suppress_small_count", appmod._suppress_small_count(13) == 15 and appmod._suppress_small_count(3) == "<5")
check("elemental_core._suppress_small_count", elemental_core._suppress_small_count(13) == 15)
check("explore_core._suppress", explore_core._suppress(13) == 15)
row = {"location_id": "X", "location_type": "village", "total_users": 13, "birth_users": 6, "fire_count": 8,
       "earth_count": 3, "air_count": 2, "water_count": 0, "space_count": 0, "updated_at": None}
d = elemental_core.location_elements_row_to_dict(row)
check("location elements: 13 -> 15, 8 -> 10, 3 -> <5", d["total_users"] == 15 and d["fire_count"] == 10 and d["earth_count"] == "<5")
check("location elements: percentage from rounded counts (10/15 = 66.7)", d["fire_percentage"] == 66.7 and d["earth_percentage"] is None)

print("the older country and continent routes follow the same rule")
conn = appmod.get_db()
uid = 0
def add_user(n, country, continent):
    global uid
    for _ in range(n):
        uid += 1
        cur = conn.execute(
            """INSERT INTO users (name, gender, dob, tob, private_id_9digit, birth_location_json,
               present_location_json, is_demo, is_removed) VALUES (?, 'female', '1990-08-10', '06:00', ?, ?, '{}', 0, 0)""",
            (f"T{uid}", f"{200000000 + uid}", '{"country": {"id": "%s"}, "continent": {"id": "%s"}}' % (country, continent)))
        conn.execute("INSERT INTO user_zodiac (user_id, sun_sign, sun_element) VALUES (?, 'Leo', 'Fire')", (cur.lastrowid,))
add_user(8, "O_AS_NPL", "O_AS")
add_user(3, "O_AS_BTN", "O_AS")
conn.commit()
conn.close()
client = appmod.app.test_client()
c = client.get("/api/country/stats/O_AS_NPL").get_json()
k = client.get("/api/continent/stats/O_AS").get_json()
check("same five fields as before", set(c) == {"total_humans", "gender", "age_bands", "elements", "signs"})
check("country 8 -> 10", c["total_humans"] == 10 and c["gender"]["female"] == 10)
check("country 3 -> <5", client.get("/api/country/stats/O_AS_BTN").get_json()["total_humans"] == "<5")
check("continent 11 -> 10", k["total_humans"] == 10)

os.unlink(_DB)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
