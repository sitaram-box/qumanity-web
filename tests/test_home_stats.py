"""Verifies the homepage hero's live stats (2026-12-02, homepage redesign Step 2):
GET /api/home/stats?scope=india|subcontinent|continent|earth -- counts by BIRTH location, demo and
removed members excluded, the "<5" small-count rule on EVERY person-count (total, per-state,
per-zone, per-country, breakdown, and no share percentage drawn from a group under 5), the right
fact tiles per scope, a 400 for an unknown scope -- plus the new hero markup on the homepage and
the committed india_zones.geojson matching india_states.geojson.

Standalone script, no test framework (none installed in this project): throwaway DB built through
the real Flask app, PASS/FAIL printing, exit 1 on failure -- same conventions as
tests/test_support_widget.py. Members are inserted directly (the route only reads users +
user_zodiac), so this needs no village data.

Run with: python3 tests/test_home_stats.py
"""
from __future__ import annotations

import json
import os
import re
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


ASIA = {"id": "O_AS", "name": "Asia"}
EUROPE = {"id": "O_EU", "name": "Europe"}


def place(country, zone=None, state=None, continent=ASIA):
    loc = {"continent": continent, "country": {"id": country, "name": country}}
    if zone:
        loc["zone"] = {"id": zone, "name": zone}
    if state:
        loc["state"] = {"id": state, "name": state}
    return loc


_n = [0]


def add(n, birth, demo=0, removed=0, gender="male", sign="Aries", element="Fire"):
    conn = appmod.get_db()
    for _ in range(n):
        _n[0] += 1
        cur = conn.execute(
            """INSERT INTO users (name, gender, dob, tob, private_id_9digit, birth_location_json,
               present_location_json, is_demo, is_removed)
               VALUES (?, ?, '1990-06-01', '06:00', ?, ?, '{}', ?, ?)""",
            (f"Member {_n[0]}", gender, f"{100000000 + _n[0]}", json.dumps(birth), demo, removed),
        )
        conn.execute("INSERT INTO user_zodiac (user_id, sun_sign, sun_element) VALUES (?, ?, ?)",
                     (cur.lastrowid, sign, element))
    conn.commit()
    conn.close()


# 7 born in Delhi (Central zone), 3 in Haryana (North), 6 in Nepal, 2 in Japan, 1 in France.
add(7, place("O_AS_IND", "IND/CS", "CS.DL"), gender="female", sign="Leo")
add(3, place("O_AS_IND", "IND/NS", "NS.HR"))
add(6, place("O_AS_NPL"))
add(2, place("O_AS_JPN"))
add(1, place("O_EU_FRA", continent=EUROPE))
add(4, place("O_AS_IND", "IND/CS", "CS.DL"), demo=1)      # excluded: demo
add(4, place("O_AS_IND", "IND/CS", "CS.DL"), removed=1)   # excluded: removed

client = appmod.app.test_client()


def get(scope):
    r = client.get(f"/api/home/stats?scope={scope}")
    return r.status_code, r.get_json()


print("India (the default)")
code, j = get("india")
check("200", code == 200)
check("same as no scope", client.get("/api/home/stats").get_json() == j)
check("born-in basis is stated", j["basis"] == "birth" and j["label"] == "India")
check("total = 10 (demo and removed excluded)", j["total_humans"] == 10)
check("Delhi 7 shown rounded to 5 (owner 2026-12-26: 5+ to the nearest 5)", j["regions"]["level"] == "state" and j["regions"]["counts"].get("CS.DL") == 5)
check("Haryana 3 suppressed to <5", j["regions"]["counts"].get("NS.HR") == "<5")
check("zone counts: Central 7 -> 5, North <5", j["zones"] == {"IND/CS": 5, "IND/NS": "<5"})
facts = {f["key"]: f["value"] for f in j["facts"]}
check("facts: 5 zones, 37 states", facts.get("zones") == 5 and facts.get("states") == 37)
check("no village tile on an empty india_villages table", "villages" not in facts)
check("breakdown gender: female 7 -> 5, male <5", j["breakdown"]["gender"]["female"] == 5 and j["breakdown"]["gender"]["male"] == "<5")
check("breakdown signs suppressed", j["breakdown"]["signs"]["Leo"] == 5 and j["breakdown"]["signs"]["Aries"] == "<5")
check("zero stays 0", j["breakdown"]["signs"]["Pisces"] == 0)

print("Sub-continent")
code, j = get("subcontinent")
check("200, total 16 -> 15", code == 200 and j["total_humans"] == 15)
check("per country: India 10, Nepal 6 -> 5", j["regions"]["counts"] == {"O_AS_IND": 10, "O_AS_NPL": 5})
facts = {f["key"]: f for f in j["facts"]}
check("10 countries", facts["countries"]["value"] == 10)
check("India share from the rounded counts: 10 of 15 = 67%", facts["india_share"]["value"] == 67 and facts["india_share"]["suffix"] == "%")

print("Continent (always Asia)")
code, j = get("continent")
check("200, label Asia, total 18 -> 20", code == 200 and j["label"] == "Asia" and j["total_humans"] == 20)
check("Japan 2 suppressed, France absent", j["regions"]["counts"].get("O_AS_JPN") == "<5" and "O_EU_FRA" not in j["regions"]["counts"])
facts = {f["key"]: f["value"] for f in j["facts"]}
check("51 countries", facts.get("countries") == 51)
check("Sub-continent share from the rounded counts: 15 of 20 = 75%", facts.get("subcontinent_share") == 75)

print("Earth")
code, j = get("earth")
check("200, total 19 -> 20", code == 200 and j["total_humans"] == 20)
check("France 1 suppressed", j["regions"]["counts"].get("O_EU_FRA") == "<5")
facts = {f["key"]: f["value"] for f in j["facts"]}
check("7 continents, 229 countries", facts.get("continents") == 7 and facts.get("countries") == 229)

print("Bad scope")
r = client.get("/api/home/stats?scope=mars")
check("400", r.status_code == 400)

print("Small totals")
appmod.get_db().close()
conn = appmod.get_db()
conn.execute("UPDATE users SET is_removed = 1 WHERE json_extract(birth_location_json, '$.country.id') = 'O_AS_IND' AND is_demo = 0 AND is_removed = 0 AND id > 3")
conn.commit()
conn.close()
code, j = get("india")
check("India total 3 -> <5", j["total_humans"] == "<5")
code, j = get("subcontinent")
check("no India share drawn from a group under 5", "india_share" not in {f["key"] for f in j["facts"]})

print("Village tile uses the india_villages count (cached)")
appmod._HOME_VILLAGE_COUNT_CACHE.update({"value": 635123, "at": 9e18})
code, j = get("india")
facts = {f["key"]: f["value"] for f in j["facts"]}
check("villages tile shown", facts.get("villages") == 635123)
code, j = get("earth")
check("not on Earth", "villages" not in {f["key"] for f in j["facts"]})

print("Homepage (UI/UX Phase 1: one still screen; the map and breakdown move to the Statistics panel)")
html = client.get("/").get_data(as_text=True)
check("sign-in form keeps its ids", 'id="hm-login-form"' in html and 'id="hm-field-private-id"' in html and 'id="hm-field-pin"' in html)
check("no hero map, Leaflet or breakdown scripts on load", all(s not in html for s in (
    'id="hm-hero-map"', "leaflet@1.9.4", "js/home_hero_map.js", "js/home_live_breakdown.js", 'id="live"')))
check("old globe/carousel scripts not loaded", all(s not in html for s in (
    "js/earth.js", "js/earth-globe.js", "js/subcontinent.js", "js/india_map.js", "js/home_stats_carousel.js", "css/india_map.css")))
check("old nav bar, scoreboard and hero grid gone", all(s not in html for s in (
    'class="hm-links"', 'id="sb-total-count"', "qm-cosmic-hero-grid", "hm-carousel")))
check("Statistics icon opens #stats", 'href="#stats" id="hm-stats-open"' in html)
# The 12 flat locale files still carry the old nav labels (used by other pages and the app).
for code in ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"):
    with open(os.path.join(ROOT, "static", "locales", f"{code}.json"), encoding="utf-8") as fh:
        loc = json.load(fh)
    check(f"{code}.json has the new nav labels", all(loc.get(k) for k in ("nav_live_stats", "nav_future", "nav_about_qumanity", "nav_about", "login")))

print("india_zones.geojson")
with open(os.path.join(ROOT, "static", "data", "india_zones.geojson"), encoding="utf-8") as fh:
    zones = json.load(fh)
with open(os.path.join(ROOT, "static", "data", "india_states.geojson"), encoding="utf-8") as fh:
    states = json.load(fh)
zone_ids = sorted({f["properties"]["qm_zone_id"] for f in states["features"]})
check("one feature per zone in india_states.geojson", sorted(f["properties"]["qm_zone_id"] for f in zones["features"]) == zone_ids)
check("state counts add up to 37", sum(f["properties"]["state_count"] for f in zones["features"]) == len(states["features"]) == 37)
check("colours match the states'", all(
    f["properties"]["qm_zone_color"] == next(s["properties"]["qm_zone_color"] for s in states["features"] if s["properties"]["qm_zone_id"] == f["properties"]["qm_zone_id"])
    for f in zones["features"]))
check("under 100 KB", os.path.getsize(os.path.join(ROOT, "static", "data", "india_zones.geojson")) < 100 * 1024)

os.remove(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASSED")
