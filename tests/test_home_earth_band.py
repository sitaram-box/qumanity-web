"""Owner 26 Dec 2026: the homepage Earth's light-yellow sub-continent gets its own clear band directly
above the Q (or below it), never behind the Q, the tagline or the sign-in; the date shows with the
clock as DD-MMM-YYYY in India time."""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
def check(name, ok):
    print(("  [PASS] " if ok else "  [FAIL] ") + name)
    if not ok: FAILS.append(name)
def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

svg = read("static", "images", "vedic", "earth-subcontinent-colour.svg")
pts = [tuple(map(float, m)) for m in re.findall(r"(-?\d+\.?\d*),(-?\d+\.?\d*)",
       re.search(r'fill="#FAEAB4" d="([^"]*)"', svg).group(1))]
box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
js = read("static", "js", "home_earth.js")
m = re.search(r"SUB = \{ x0: ([\d.]+), y0: ([\d.]+), x1: ([\d.]+), y1: ([\d.]+) \}", js)
check("home_earth.js knows where the yellow area is in the picture",
      m and all(abs(float(a) - b) < 0.6 for a, b in zip(m.groups(), box)))
html = read("templates", "home.html")
i_above, i_q, i_below, i_tag = (html.index(s) for s in ('hm-band-above', 'id="hm-q"', 'hm-band-below', 'class="hm-tagline"'))
check("bands sit directly above and below the Q, before the tagline", i_above < i_q < i_below < i_tag)
check("bands are hidden from screen readers", html.count('class="hm-band') == 2 and 'hm-band hm-band-above" aria-hidden="true"' in html)
check("home_earth.js is loaded", "js/home_earth.js" in html)
css = read("static", "css", "home.css")
check("the band gives way when space is short and drops in the typing layout",
      ".hm-band { flex: 0 1 var(--hm-band" in css and "body.hm.hm-typing .hm-band { display: none; }" in css)
check("the Earth fades instead of sitting behind the Q", ".hm-earth.is-hidden { opacity: 0; }" in css and 'classList.add("is-hidden")' in js)
check("the Earth no longer uses fixed Option A placement", "top: 70%" not in css and "top: 66%" not in css)
cj = read("static", "js", "home_clock.js")
check("date is DD-MMM-YYYY in India time",
      'pad(ist.getUTCDate()) + "-" + MON[ist.getUTCMonth()] + "-" + ist.getUTCFullYear()' in cj and '"Jan"' in cj)
check("date sits with the digital time", 'id="hm-date"' in html and html.index('id="hm-date"') < html.index('id="hm-time-digital"'))
print()
if FAILS:
    print(f"{len(FAILS)} FAILED"); sys.exit(1)
print("ALL PASS")
