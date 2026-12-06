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
check("Delhi 7 shown exactly", j["regions"]["level"] == "state" and j["regions"]["counts"].get("CS.DL") == 7)
check("Haryana 3 suppressed to <5", j["regions"]["counts"].get("NS.HR") == "<5")
check("zone counts: Central 7, North <5", j["zones"] == {"IND/CS": 7, "IND/NS": "<5"})
facts = {f["key"]: f["value"] for f in j["facts"]}
check("facts: 5 zones, 37 states", facts.get("zones") == 5 and facts.get("states") == 37)
check("no village tile on an empty india_villages table", "villages" not in facts)
check("breakdown gender: female 7, male <5", j["breakdown"]["gender"]["female"] == 7 and j["breakdown"]["gender"]["male"] == "<5")
check("breakdown signs suppressed", j["breakdown"]["signs"]["Leo"] == 7 and j["breakdown"]["signs"]["Aries"] == "<5")
check("zero stays 0", j["breakdown"]["signs"]["Pisces"] == 0)

print("Sub-continent")
code, j = get("subcontinent")
check("200, total 16", code == 200 and j["total_humans"] == 16)
check("per country: India 10, Nepal 6", j["regions"]["counts"] == {"O_AS_IND": 10, "O_AS_NPL": 6})
facts = {f["key"]: f for f in j["facts"]}
check("10 countries", facts["countries"]["value"] == 10)
check("India share 63%", facts["india_share"]["value"] == 63 and facts["india_share"]["suffix"] == "%")

print("Continent (always Asia)")
code, j = get("continent")
check("200, label Asia, total 18", code == 200 and j["label"] == "Asia" and j["total_humans"] == 18)
check("Japan 2 suppressed, France absent", j["regions"]["counts"].get("O_AS_JPN") == "<5" and "O_EU_FRA" not in j["regions"]["counts"])
facts = {f["key"]: f["value"] for f in j["facts"]}
check("51 countries", facts.get("countries") == 51)
check("Sub-continent share 89%", facts.get("subcontinent_share") == 89)

print("Earth")
code, j = get("earth")
check("200, total 19", code == 200 and j["total_humans"] == 19)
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

print("Homepage hero markup")
html = client.get("/").get_data(as_text=True)
check("map, dropdown and tiles present", all(s in html for s in ('id="hm-hero-map"', 'id="hm-scope"', 'id="hm-hero-tiles"')))
check("four dropdown choices", all(f'value="{v}"' in html for v in ("india", "subcontinent", "continent", "earth")))
check("short headline", "One Humanity. Infinite Possibilities.</span></h1>" in html)
check("sign-in form unchanged", 'id="hm-login-form"' in html and 'id="hm-field-private-id"' in html)
check("hero map script loaded after Leaflet", html.index("leaflet@1.9.4/dist/leaflet.js") < html.index("js/home_hero_map.js"))
check("old hero lockup and grid gone", "qm-hero-logo-lockup" not in html and "qm-cosmic-hero-grid" not in html)
check("full lead paragraph kept, below the hero", 'class="hm-intro-line" data-i18n="hero_lead"' in html)

print("Step 3: below-the-fold cleanup and new nav")
check("carousel, globe and icon row gone", all(s not in html for s in (
    'id="hm-stats"', "hm-carousel", "hm-actions-section", 'id="earth-canvas"', "hm-globe", 'id="global-timeline-panel"')))
check("old globe/carousel scripts not loaded", all(s not in html for s in (
    "js/earth.js", "js/earth-globe.js", "js/subcontinent.js", "js/india_map.js", "js/home_stats_carousel.js", "css/india_map.css")))
check("#live breakdown present", all(s in html for s in (
    'id="live"', 'id="hm-breakdown"', 'id="hm-bd-scope"', 'id="hm-bd-total"', 'id="hm-bd-gender"',
    'id="hm-bd-age"', 'id="hm-bd-element"', 'id="hm-bd-sign"')))
check("#live dropdown has the same four choices", html.count('value="subcontinent"') == 2 and html.count('value="earth"') == 2)
check("breakdown script after the hero map script", html.index("js/home_hero_map.js") < html.index("js/home_live_breakdown.js"))
check("scoreboard kept", 'id="sb-total-count"' in html)
# The tag also carries data-i18n-attr since localization Step 3, so find it by its class.
_nav_at = re.search(r'<nav[^>]*\sclass="hm-links"', html).start()
nav = html[_nav_at:html.index("</nav>", _nav_at)]
check("nav: About dropdown, Live stats, Future, Sign in", all(s in nav for s in (
    'id="hm-about-btn"', 'data-i18n="nav_about"', 'href="#live" data-i18n="nav_live_stats"', 'data-i18n="nav_future"', 'data-i18n="login"')))
check("nav: About links moved into the dropdown", nav.index('id="hm-about-menu"') < nav.index('data-i18n="nav_vision"') < nav.index('data-i18n="nav_roadmap"'))
check("Register and Sign in buttons in the bar", 'hm-nav-signin' in html and 'data-i18n="register"' in html)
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
