"""Bug fixes 29 Dec 2026 (owner's live test of f617afe).

1. Public dashboard: the side Statistics panel names and counts the place of the level tab that is
   open (Village / Tehsil / District / State / Zone), never a place picked earlier in the
   Sub-Groups drawer. Before: a member in Rohini Sector 24 > Bawana > North West Delhi > Delhi >
   Central State saw "Dadra and Nagar Haveli statistics" (0 users) on the Central State board,
   because a drawer click silently turned the side panel to the picked place. The picked row in
   the drawer was also drawn ink-on-ink (a solid black bar).
2. About page (owner, 29 Dec 2026, second look): a Home icon first, left of Language (Dashboard
   when signed in), and a round close (x) in the About section's own top-right corner, labelled in
   all 13 languages.

Run: python3 tests/test_stats_follow_level.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


import app as appmod  # noqa: E402

_c = appmod.get_db()
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_c.commit()
_c.close()
CHAIN = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
         "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
         "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
         "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}}


def register(name, gender, chain):
    r = appmod.app.test_client().post("/api/auth/register", json={
        "name": name, "gender": gender, "dob": "1990-06-15", "tob": "06:00", "language": "English",
        "email": "", "phone": "", "pin": "12345", "assisted": False, "present_location": chain,
        "birth_location": {k: chain[k] for k in ("continent", "country", "zone", "state")}})
    return r.get_json()["private_code"]


# Ten members in Rohini Sector 24 (clears the <5 rule; public counts round to the nearest 5) and
# none in Dadra and Nagar Haveli or North East Delhi.
codes = [register(f"Member {i}", "female" if i % 2 else "male", CHAIN) for i in range(10)]
c = appmod.app.test_client()
c.post("/login", json={"private_id": codes[0], "pin": "12345"})
page = c.get("/dashboard", follow_redirects=True).get_data(as_text=True)
pub = page[page.index('id="qm-dash-public"'):]

print("1. The member's own chain is what the level tabs carry")
tabs = pub[pub.index('id="public-root-tabs"'):]
tabs = tabs[:tabs.index("</div>")]
for level, name in (("village", "Rohini Sector 24"), ("tehsil", "Bawana"), ("district", "North West Delhi"),
                    ("state", "Delhi"), ("zone", "Central State")):
    btn = re.search(r'data-root="%s"[^>]*>.*?<span class="qm-lvl-name">([^<]*)</span>' % level, tabs, re.S)
    check(f"{level} tab names {name}", bool(btn) and btn.group(1).strip() == name)
_m = re.search(r"var QM_PRESENT_LOCATION = (\{.*?\});\n", page)
present = json.loads(_m.group(1)) if _m else None
check("the page hands the same chain to dashboard.js", bool(present) and present.get("zone", {}).get("id") == "IND/CS"
      and present.get("village", {}).get("id") == "CS.DL.3.4.1A")

print("2. The numbers the panel asks for: Central State on Zone, not a sibling")
zone = c.get("/api/location/stats/zone/IND/CS?basis=present").get_json()
dnh = c.get("/api/location/stats/state/CS.DN?basis=present").get_json()
ned = c.get("/api/location/stats/district/CS.DL.2?basis=present").get_json()
check("Central State counts the ten members", zone.get("total_humans") == 10)
check("Dadra and Nagar Haveli counts none of them", dnh.get("total_humans") in (0, None))
check("North East Delhi counts none of them", ned.get("total_humans") in (0, None))
for level, lid in (("state", "CS.DL"), ("district", "CS.DL.3"), ("tehsil", "CS.DL.3.4"), ("village", "CS.DL.3.4.1A")):
    n = c.get(f"/api/location/stats/{level}/{lid}?basis=present").get_json().get("total_humans")
    check(f"{level} {lid} counts the ten members", n == 10)

print("3. dashboard.js: the side panel follows the level tab only")
js = read("static/js/dashboard.js")
rpe = js[js.index("function renderPublicExplorer(root)"):js.index("function activeRoot(")]
for level in ("zone", "state", "district", "tehsil", "village"):
    check(f"the {level} tab points the panel at the member's own {level}",
          f'selectLocation("public", "{level}", p.{level}.id, placeName(p.{level}))' in rpe)
nodes = js[js.index("function villageNode(tab, village, depth)"):js.index("function renderTreeRoot(containerId")]
check("no Sub-Groups (drawer) place calls selectLocation any more", "selectLocation(" not in nodes)
check("every drawer place opens previewPlace instead", nodes.count("previewPlace(tab, ") == 6)
glob = js[js.index("function renderGlobalExplorer(root)"):js.index("function renderPublicExplorer(root)")]
check("Global drawer zones also open previewPlace", 'previewPlace("global", "zone", z.id' in glob
      and not re.search(r'buildNode\("global", z, z\.id, function \(\) \{ selectLocation', glob))
pp = js[js.index("function previewPlace(tab, level, id, name)"):]
pp = pp[:pp.index("\n  }\n")]
check("previewPlace opens the place's Statistics sheet (or a later hook)", "openStatsModal(level, id, name)" in pp
      and "window.QMPreviewPlace" in pp)
check("the sheet still opens when the hook declines (returns false)", "window.QMPreviewPlace(tab, level, id, name) !== false" in pp)
check("selectLocation starts a new panel turn", re.search(
    r"function selectLocation\(tab, level, id, name\) \{\s*var prefix[^\n]*\n\s*nextPanelTurn\(prefix\);", js) is not None)
for fn in ("function loadStatsFor(", "function loadWalletBalanceFor(", "function loadCollectiveKarmaFor(", "function renderWhere("):
    body = js[js.index(fn):]
    body = body[:body.index("\n  }\n")]
    check(f"{fn[9:-1]} drops an answer for a place the panel has left",
          "var turn = panelTurn[prefix];" in body and "panelTurn[prefix]" in body.split("var turn = panelTurn[prefix];", 1)[1])

print("4. The picked drawer row stays readable in the Vedic theme")
vd = read("static/css/vedic_dashboard.css")
rule = re.search(r"body\.qm-vedic \.qm-explorer-label\.is-active \{([^}]*)\}", vd)
check("a theme rule for the picked row exists", bool(rule))
check("its text is ink and its background is not ink", bool(rule) and "color: var(--v-ink)" in rule.group(1)
      and "background: var(--v-ink)" not in rule.group(1))

print("5. About: Home icon top right, a close (x) in the About section")
about = c.get("/about").get_data(as_text=True)
anon = appmod.app.test_client().get("/about").get_data(as_text=True)
for label, html, dest, key, word in (("signed out", anon, "/", "about.v3.close_home", ("about.page.home", "Home")),
                                     ("signed in", about, "/dashboard", "about.v3.close_dash", ("about.v3.nav_dashboard", "Dashboard"))):
    icons = html[html.index('class="ab-icons"'):html.index("</nav>", html.index('class="ab-icons"'))]
    home = re.search(r'<a class="ab-icon ab-icon-home" href="([^"]+)" id="ab-home">.*?</a>', icons, re.S)
    check(f"{label}: Home is the first icon, left of Language, and goes to {dest}", bool(home) and home.group(1) == dest
          and icons.index('id="ab-home"') < icons.index('class="ab-icon ab-icon-lang"')
          and re.search(r'class="ab-icon[ "]', icons).start() == icons.index('class="ab-icon ab-icon-home"'))
    check(f"{label}: it reads {word[1]}", bool(home) and f'data-i18n="{word[0]}">{word[1]}</span>' in home.group(0))
    check(f"{label}: no close (x) left in the icon row", "ab-close" not in icons and "ab-icon-close" not in icons)
    hero = html[html.index('<section class="a3-hero" id="overview">'):html.index('<div class="a3-hero-in">')]
    x = re.search(r'<a class="a3-close" id="ab-close" href="([^"]+)" data-i18n-attr="([^"]+)"', hero)
    check(f"{label}: the About section opens with its own close (x) to {dest}", bool(x) and x.group(1) == dest)
    check(f"{label}: the close is labelled ({key})", bool(x) and x.group(2) == f"aria-label:{key}|title:{key}")
check("signed-in / still leads to the Dashboard", c.get("/").status_code in (301, 302))
css = read("static/css/about_v3.css")
rule = css.split("\n.a3-close {\n", 1)[1].split("}", 1)[0] if "\n.a3-close {\n" in css else ""
check("the close is a round ocean button with a white cross", "background: #0C2D52" in rule and "#FFFFFF" in rule and "border-radius: 50%" in rule)
check("it sits in the section's top-right corner", "position: absolute" in rule and "right: 20px" in rule)
check("the close is hidden in print", ".a3-close { display: none !important; }" in css)
langs = ["hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"]
en = json.loads(read("static/locales/en/about.json"))
NEW = {"about.v3.close_home": "Close and go back to the homepage", "about.v3.close_dash": "Close and go back to your Dashboard",
       "about.v3.nav_dashboard": "Dashboard", "about.page.home": "Home"}
for k, v in NEW.items():
    check(f"English: {k}", en.get(k) == v)
for lang in langs:
    vals = json.loads(read(f"static/locales/{lang}/about.json"))
    check(f"{lang}: Home, Dashboard and both close labels written in the language",
          all(vals.get(k) not in (None, "", v) for k, v in NEW.items()))
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "i18n_extract.py"), "--check"], capture_output=True, text=True, cwd=ROOT)
check("catalog is up to date (i18n_extract --check)", r.returncode == 0)

if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASS")
