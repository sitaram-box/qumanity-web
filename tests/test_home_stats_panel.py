"""Verifies the homepage Statistics panel (UI/UX Phase 1 Step 2, 2026-12-25):

- /api/location/stats/<level>/<id>?children=1 adds members per place one level down, biggest first,
  every count through the "<5" rule; places with no members are absent; no children without ?children=1.
- level "earth" counts everyone (demo/removed excluded) and carries no karma/wallet sums.
- the CSV route still refuses "earth" (unchanged).
- the homepage carries the panel markup (#hm-stats dialog, 8-level path, basis switch, map, tabs,
  Q-Map link) and loads home_stats.js; the Statistics icon points at #stats.
- redesign 27 Dec 2026: home_stats.css, place card (wrapping path, up button), Places list with a
  find box, Numbers/Places/Map tabs, no drop-downs left in the panel.

Standalone script, same conventions as tests/test_home_stats.py.
Run with: python3 tests/test_home_stats_panel.py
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

import app as appmod  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def loc(state=None, district=None, country="O_AS_IND", zone="IND/ES", continent="O_AS"):
    d = {"continent": {"id": continent, "name": "Asia" if continent == "O_AS" else continent},
         "country": {"id": country, "name": country}}
    if zone:
        d["zone"] = {"id": zone, "name": zone}
    if state:
        d["state"] = {"id": state, "name": {"ES.OR": "Odisha", "ES.WB": "West Bengal"}.get(state, state)}
    if district:
        d["district"] = {"id": district, "name": district}
    return d


_n = [0]


def add(n, present, birth=None, demo=0, removed=0):
    conn = appmod.get_db()
    for _ in range(n):
        _n[0] += 1
        cur = conn.execute(
            """INSERT INTO users (name, gender, dob, tob, private_id_9digit, birth_location_json,
               present_location_json, is_demo, is_removed)
               VALUES (?, 'female', '1990-06-01', '06:00', ?, ?, ?, ?, ?)""",
            (f"M{_n[0]}", f"{200000000 + _n[0]}", json.dumps(birth or present), json.dumps(present), demo, removed),
        )
        conn.execute("INSERT INTO user_zodiac (user_id, sun_sign, sun_element) VALUES (?, 'Leo', 'Fire')",
                     (cur.lastrowid,))
    conn.commit()
    conn.close()


# Odisha: 8 in Puri, 3 in Khordha; West Bengal: 6; Nepal: 2; plus demo + removed that must not count.
add(8, loc("ES.OR", "ES.OR.D"))
add(3, loc("ES.OR", "ES.OR.E"))
add(6, loc("ES.WB"))
add(2, loc(country="O_AS_NPL", zone=None))
add(4, loc("ES.OR", "ES.OR.D"), demo=1)
add(4, loc("ES.OR", "ES.OR.D"), removed=1)

client = appmod.app.test_client()

print("children one level down")
r = client.get("/api/location/stats/state/ES.OR?basis=present&children=1").get_json()
check("state total 11 -> 10 (demo/removed left out; 5+ rounded to the nearest 5)", r["total_humans"] == 10)
kids = r.get("children") or []
check("children are districts", kids and all(k["level"] == "district" for k in kids))
check("biggest first: Puri 8 then Khordha", [k["id"] for k in kids] == ["ES.OR.D", "ES.OR.E"])
check("Puri count 8 -> 10", kids and kids[0]["count"] == 10)
check("Khordha 3 shown as <5", len(kids) > 1 and kids[1]["count"] == "<5")

r = client.get("/api/location/stats/zone/IND%2FES?basis=present&children=1").get_json()
check("zone children are states with names", [(k["id"], k["name"]) for k in r["children"]] == [("ES.OR", "Odisha"), ("ES.WB", "West Bengal")])

r = client.get("/api/location/stats/state/ES.OR?basis=present").get_json()
check("no children without ?children=1", "children" not in r)

r = client.get("/api/location/stats/district/ES.OR.D?basis=present&children=1").get_json()
check("district with no tehsil data: empty children list", r.get("children") == [])

print("earth level")
r = client.get("/api/location/stats/earth/earth?basis=present&children=1").get_json()
check("earth counts everyone real (19 -> 20)", r["total_humans"] == 20)
check("earth children are continents", [k["level"] for k in r["children"]] == ["continent"])
check("earth has no karma sum", "karma_total" not in r)
check("earth has no wallet sum", "qoins_wallet_balance" not in r)
r = client.get("/api/location/stats/country/O_AS_NPL?basis=present").get_json()
check("country of 2 shows <5", r["total_humans"] == "<5")
check("country of 2 has no wallet sum", "qoins_wallet_balance" not in r)
check("unknown level still 404", client.get("/api/location/stats/planet/x").status_code == 404)
check("CSV route unchanged: earth refused", client.get("/api/location/stats/earth/earth.csv").status_code == 404)

print("homepage panel markup")
html = client.get("/").get_data(as_text=True)
check("Statistics icon points at #stats", 'id="hm-stats-open"' in html and 'href="#stats"' in html)
check("panel dialog present", 'id="hm-stats"' in html and "<dialog" in html)
check("path, basis switch, map, tabs present",
      all(x in html for x in ('id="hm-path"', 'data-basis="birth"', 'data-basis="present"', 'id="hm-map"', 'id="hm-tab-bd"', 'id="hm-tab-rank"')))
check("breakdown bars present", all(f'id="hm-bd-{k}"' in html for k in ("gender", "age", "element", "sign")))
check("no Q-Map link while Q-Map is hidden (default)", 'href="/qmap"' not in html)
os.environ["QM_QMAP_ENABLED"] = "1"
check("Q-Map link back when QM_QMAP_ENABLED=1", 'href="/qmap"' in client.get("/").get_data(as_text=True))
os.environ.pop("QM_QMAP_ENABLED")
check("home_stats.js loaded", "js/home_stats.js" in html)
check("home_stats.css loaded (redesign 27 Dec 2026)", "css/home_stats.css" in html)
check("place card: wrapping path, up button, place name, total",
      all(x in html for x in ('class="hs-crumbs" id="hm-path"', 'id="hs-up"', 'id="hs-here-name"', 'id="hm-total"')))
check("search any place + Go to row (28 Dec 2026)", 'id="hs-jump-input"' in html and 'id="hs-down-chips"' in html)
check("Places list with a find box", 'id="hm-rank-list"' in html and 'id="hs-find-input"' in html)
check("phone tabs: Numbers, Places, Map", all(x in html for x in ('id="hm-tab-bd"', 'id="hm-tab-rank"', 'id="hs-tab-map"')))
stats_block = html[html.index('id="hm-stats"'):html.index('id="hm-new"')]
check("no drop-down row in the panel any more", "<select" not in stats_block)
js = open(os.path.join(ROOT, "static/js/home_stats.js"), encoding="utf-8").read()
check("panel asks for children", "children=1" in js)
check("birth basis limited to state and above", "birth" in js and "state" in js)
check("Places below a State count where people live now", 'BELOW_BIRTH[childLevel]' in js and 'statsUrl("present")' in js)
check("names and counts written as text, never HTML", "innerHTML" not in js)
check("search index covers continent to tehsil", all(f'level: "{lv}"' in js for lv in ("continent", "country", "zone", "state", "district", "tehsil")))

os.unlink(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
