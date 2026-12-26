"""Coloured zodiac chart (owner 2026-12-26).

  - One shared chart script (static/js/qm_kundali_chart.js) fills every house with the colour of
    its sign's element, using the approved tattva tones, and carries the tattva shape too.
  - The homepage Panchang pop-up, the dashboard Time-box and the member's Kundali all load it
    before the script that draws with it.
  - Planets are named through the catalogue (zodiac.planet.*), never as two-letter abbreviations.
  - timebox_core.sky_now marks retrograde planets; Rahu and Ketu always are.
  - Owner 2026-12-26 (second pass): Air is sage green, Water clear blue, on every page that uses
    the tattva colours; sign labels are black; the Kundali opens on the Lagna chart (Moon chart
    when no birth time is recorded) and can switch to the Moon and Sun charts, with the table,
    House strength and Drishti following the chart shown.

Standalone script like the other tests here. Run with: python3 tests/test_kundali_chart_colours.py
"""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


js = read("static", "js", "qm_kundali_chart.js")
print("Shared chart script")
for element, colour in (("Fire", "#D2582A"), ("Earth", "#C9A227"), ("Air", "#A8D08D"), ("Water", "#3D7FD1")):
    check(f"{element} houses use the approved tone {colour}", re.search(element + r': \{ base: "' + colour + '"', js))
signs = {"Aries": "Fire", "Leo": "Fire", "Sagittarius": "Fire", "Taurus": "Earth", "Virgo": "Earth", "Capricorn": "Earth",
         "Gemini": "Air", "Libra": "Air", "Aquarius": "Air", "Cancer": "Water", "Scorpio": "Water", "Pisces": "Water"}
check("all 12 signs map to their element", all(f'{s}: "{e}"' in js for s, e in signs.items()))
check("planets are named through the catalogue", 'term("planet", p.name)' in js)
check("no two-letter abbreviations", '"Ju"' not in js and "abbr_" not in js)
check("tattva shape drawn in each house label", "tattva(e, x0" in js)

check("sign labels are black", 'class: "qmk-label", fill: "#111111"' in js)

print("One set of tattva colours everywhere")
OLD = ("#4C78A8", "#7E95A8")
for f in ("static/css/home.css", "static/css/about_book.css", "static/js/home_clock.js", "static/js/home_stats.js",
          "static/js/dashboard.js", "static/js/qm_kundali_chart.js"):
    text = read(*f.split("/"))
    check(f"{f}: new Air/Water, no old ones", "#A8D08D" in text and "#3D7FD1" in text and not any(o.lower() in text.lower() for o in OLD))

print("Pages load it before the script that draws")
home = read("templates", "home.html")
check("homepage: chart script before home_clock.js", 0 < home.find("js/qm_kundali_chart.js") < home.find("js/home_clock.js"))
check("homepage: key under the chart", 'id="hm-chart-key"' in home)
dash = read("templates", "dashboard.html")
check("dashboard: chart script before dash_extras.js", 0 < dash.find("js/qm_kundali_chart.js") < dash.find("js/dash_extras.js"))
check("both pages load the chart CSS", "css/qm_kundali_chart.css" in home and "css/qm_kundali_chart.css" in dash)
extras = read("static", "js", "dash_extras.js")
check("Time-box draws the chart with the Ascendant in House 1", "ascHouse: 1" in extras)
check("Kundali draws the chart, server SVG kept as fallback", "QM.kundaliChart.draw(svg, { houses: houses" in extras and "k.chart_svg" in extras)
check("home_clock.js draws with the shared chart", "QM.kundaliChart.draw($(\"hm-chart\")" in read("static", "js", "home_clock.js"))

print("Retrograde flag in the Time-box sky")
import timebox_core  # noqa: E402
sky = timebox_core.sky_now(dt.datetime(2026, 12, 26, 5, 0, tzinfo=dt.timezone.utc), 28.61, 77.21)
occ = {p["planet"]: p for h in sky["houses"] for p in h["planets"]}
check("all 9 grahas placed", len(occ) == 9)
check("every planet has a retro flag", all(isinstance(p.get("retro"), bool) for p in occ.values()))
check("Rahu and Ketu are retrograde", occ["Rahu"]["retro"] and occ["Ketu"]["retro"])
check("the Sun is never retrograde", occ["Sun"]["retro"] is False)

print("Chart types: Lagna, Chandra, Surya")
import kundali_analyser  # noqa: E402
import zodiac_core  # noqa: E402
raw = zodiac_core.generate_kundali(dt.date(1985, 3, 14), dt.time(5, 40), 28.61, 77.21)
view = kundali_analyser.analyse("1985-03-14", raw, basis="lagna", birth_time_known=True)
check("all three chart types sent", set(view["charts"]) == {"lagna", "chandra", "surya"})
check("top level follows the basis asked for", view["basis"] == "lagna" and view["houses"] == view["charts"]["lagna"]["houses"])
for basis, point in (("lagna", "ascendant"), ("chandra", "moon"), ("surya", "sun")):
    c = view["charts"][basis]
    check(f"{basis}: House 1 is the {point}'s sign", c["houses"][1]["sign"] == raw[point]["sign"])
    rows = {r["point"]: r for r in c["table"]}
    check(f"{basis}: table houses match the chart's houses",
          all(rows[p]["house"] == n for n, h in c["houses"].items() for p in h["points"]))
    check(f"{basis}: House strength uses the same signs", all(c["house_strength"][n]["sign"] == c["houses"][n]["sign"] for n in range(1, 13)))
lagna_rows = {r["point"]: r for r in view["charts"]["lagna"]["table"]}
check("Lagna chart: Ascendant is in House 1", lagna_rows["Ascendant"]["house"] == 1)
sun_house = lagna_rows["Sun"]["house"]
check("Lagna chart: the Sun aspects the 7th house from itself", ((sun_house + 5) % 12) + 1 in view["charts"]["lagna"]["aspects"]["Sun"])
mars_house = lagna_rows["Mars"]["house"]
want = {((mars_house - 1 + off - 1) % 12) + 1 for off in (4, 7, 8)}
check("Lagna chart: Mars aspects the 4th, 7th and 8th houses from itself", set(view["charts"]["lagna"]["aspects"]["Mars"]) == want)
check("API default stays Moon-based", kundali_analyser.analyse("1985-03-14", raw)["basis"] == "chandra")
nt = kundali_analyser.analyse("1985-03-14", raw, basis="lagna", birth_time_known=False)
check("no birth time: no Lagna chart sent, opens on the Moon chart", "lagna" not in nt["charts"] and nt["basis"] == "chandra")
check("no birth time: no Ascendant row in any table",
      all(r["point"] != "Ascendant" for c in nt["charts"].values() for r in c["table"]) and all(r["point"] != "Ascendant" for r in nt["table"]))
check("no birth time: the Moon row is marked approximate", all(r.get("approx") for r in nt["table"] if r["point"] == "Moon"))
check("no birth time: no rising-sign boundary warning", "Ascendant" not in nt["ascendant_note"])
check("dashboard: Lagna shown as pending with a way to add the birth time", 'b.classList.toggle("is-pending", locked)' in extras
      and "addBirthTime" in extras and 'id="kd-add-birth-time"' in dash and "QM_openBirthDetails" in extras)
check("dashboard: approx marks, Dasha marked", True and 'r.approx ? "≈ " : ""' in extras and "da + k.dasha.current.start" in extras)
app_src = read("app.py")
check("dashboard summary leaves out the rising sign without a birth time", '"ascendant_sign": None})) if zodiac else None' in app_src)
check("/kundali page hides the rising sign without a birth time", "z.birth_time_known === false" in read("static", "js", "kundali-view.js"))
check("dashboard opens Lagna, or Moon without a birth time", 'basis="lagna" if user["birth_time_known"] else "chandra"' in app_src)
check("dashboard has the chart type switch", all(f'data-basis="{b}"' in dash for b in ("lagna", "chandra", "surya")) and 'id="kd-basis-note"' in dash)
check("table, House strength and Drishti read the chart shown", "v.table.forEach" in extras and "v.house_strength[n]" in extras and "v.aspects[planet]" in extras)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
