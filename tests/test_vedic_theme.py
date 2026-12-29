"""The Vedic black-and-white theme, Phase 1 (plan approved 2026-12-22).

Checks that Home and About are untouched (no theme, still the Orbital Q favicon), every other page
has the Q icon v4 favicon, vedic.css never redefines the status colours and draws no gradients,
every status-token use elsewhere keeps its old colour as a fallback, the motif and icon files are
ink only, the fonts cover the 12 languages, QM_VEDIC_THEME switches the theme off, and the staff
preview page renders and is closed to members without a staff role.

Run: python3 tests/test_vedic_theme.py
"""
from __future__ import annotations

import glob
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

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


UNTOUCHED = {"future.html"}  # owner 2026-12-22: Future is held; Home and About turned B/W in UI/UX Phase 1 (owner 2026-12-25 D1, Steps 1 and 4)
PAGES = {os.path.basename(p): read("templates", os.path.basename(p))
         for p in glob.glob(os.path.join(ROOT, "templates", "*.html"))
         if "<html" in read("templates", os.path.basename(p))}

print("Future is untouched")
for name in sorted(UNTOUCHED):
    page = PAGES[name]
    check(f"{name}: no theme include, body class or new icon",
          "_vedic_head" not in page and "vedic_body_class" not in page and "q-v4/" not in page and "_q_favicon" not in page)
    check(f"{name}: keeps the Orbital Q favicon", "images/logo-qumanity-icon.svg" in page)

print("Every other page has the Q icon v4 favicon")
others = sorted(set(PAGES) - UNTOUCHED)
check(f"{len(others)} other pages found", len(others) >= 23)
for name in others:
    page = PAGES[name]
    check(f"{name}: favicon partial, no Orbital favicon or small Orbital logo",
          '{% include "partials/_q_favicon.html" %}' in page
          and 'rel="icon" type="image/svg+xml" href="{{ static_versioned(\'images/logo-qumanity-icon.svg\') }}"' not in page
          and "logo-qumanity-sm.svg" not in page)

print("vedic.css")
css = read("static", "css", "vedic.css")
blocks = re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
scoped = [(sel, body) for sel, body in blocks if "qm-vedic" in sel]
check("rules are scoped to body.qm-vedic, except the :root status tokens and @keyframes",
      all("qm-vedic" in sel or sel.strip() in (":root", "to") for sel, _ in blocks))
check("no body.qm-vedic rule redefines a --qm-status-* token",
      not any(re.search(r"--qm-status-[\w-]+\s*:", body) for _, body in scoped))
check(":root declares the three status colours",
      all(f"--qm-status-{n}:" in css for n in ("error", "ok", "warn")))
check("no gradients in vedic.css or vedic_motifs.css",
      "gradient(" not in css and "gradient(" not in read("static", "css", "vedic_motifs.css"))

print("Phase 2 pages: Dashboard, Register, Forgot PIN, Recover ID")
PHASE2 = {"dashboard.html": "css/vedic_dashboard.css", "register.html": "css/vedic_register.css",
          "forgot_pin.html": "css/vedic_register.css", "recover_id.html": "css/vedic_register.css"}
for name, sheet in PHASE2.items():
    page = PAGES[name]
    check(f"{name}: theme head, body class and its page sheet behind the switch",
          '{% include "partials/_vedic_head.html" %}' in page and "{{ vedic_body_class() }}" in page
          and "{% if theme.enabled() %}<link rel=\"stylesheet\" href=\"{{ static_versioned('" + sheet + "') }}\" />{% endif %}" in page)
print("Phase 3 pages: Q-Mail, Explore, Back Office, Admin, Card, Kundali, Elements")
PHASE3 = {"qmail.html", "explore.html", "office.html", "admin_database.html", "admin_q_cards.html",
          "card_resolve.html", "kundali_view.html", "kundali_not_found.html", "elements.html"}
for name in sorted(PHASE3):
    page = PAGES[name]
    check(f"{name}: theme head, body class and vedic_tools.css behind the switch",
          '{% include "partials/_vedic_head.html" %}' in page and "{{ vedic_body_class() }}" in page
          and "{% if theme.enabled() %}" in page and "css/vedic_tools.css" in page
          and page.index('{% include "partials/_vedic_head.html" %}') > page.rfind("</style>"))
for name in ("explore.html", "office.html"):
    # 2026-12-26: the header Q is the shared brand lockup, which swaps the icon on the switch.
    check(f"{name}: reuses the Dashboard sheet and shows the brand lockup in the header",
          "css/vedic_dashboard.css" in PAGES[name] and "brand_lockup(" in PAGES[name])
check("the brand lockup swaps the Q icon only when the switch is on",
      "(brand.icon_home if tone == 'home' else brand.icon) if theme.enabled() else brand.icon_theme_off" in read("templates", "partials", "_brand_lockup.html"))
themed = {n for n, page in PAGES.items() if "vedic_body_class" in page}
NEW_THEMED = {"my_data.html", "guardians.html", "home.html", "about.html",
              # UI/UX review, 27 Dec 2026: the legal pages and the site's own 404 page
              "privacy.html", "terms.html", "community_rules.html", "copyright_gita_press.html", "copyright_religious_texts.html", "not_found.html"}  # Your data and safety (P0-2/P0-3) and Guardians and Qoins (under-18), 24 Dec 2026, were built in the theme from the start; Home: UI/UX Phase 1
check("only the Phase 2 and 3 pages, new themed pages and the preview are black-and-white so far",
      themed == set(PHASE2) | PHASE3 | NEW_THEMED | {"vedic_preview.html"})
for sheet in ("vedic_dashboard.css", "vedic_register.css", "vedic_tools.css"):
    page_css = read("static", "css", sheet)
    plain = re.sub(r"/\*.*?\*/", "", page_css, flags=re.S)
    sels = [sel.strip() for sel, _ in re.findall(r"([^{}]+)\{([^{}]*)\}", plain)]
    check(f"{sheet}: every rule is scoped to body.qm-vedic", sels and all("qm-vedic" in sel for sel in sels))
    check(f"{sheet}: no gradients", "gradient(" not in plain)
    check(f"{sheet}: never redefines a --qm-status-* token", not re.search(r"--qm-status-[\w-]+\s*:", plain))
check("the dashboard header uses the shared brand lockup",
      "brand_lockup(" in read("templates", "partials", "_logo_inline.html"))

print("Status tokens elsewhere keep their old colour as a fallback")
bare = []
for path in glob.glob(os.path.join(ROOT, "static", "css", "*.css")) + glob.glob(os.path.join(ROOT, "templates", "*.html")):
    if os.path.basename(path).startswith("vedic"):  # vedic*.css and the preview always load vedic.css
        continue
    text = open(path, encoding="utf-8").read()
    for m in re.finditer(r"var\(--qm-status-[\w-]+\s*\)", text):
        bare.append(f"{os.path.basename(path)}: {m.group(0)}")
check("every var(--qm-status-*) outside vedic.css has a fallback" + (f" ({bare})" if bare else ""), not bare)
check("about.css is not touched by the status sweep", "--qm-status-" not in read("static", "css", "about.css"))
# Errors, and since UI/UX Phase 1 Step 3 the Contact panel's "Received" (verified green).
check("home.css uses status tokens only for errors and the sent message, with fallbacks",
      set(re.findall(r"--qm-status-[\w-]+", read("static", "css", "home.css")))
      <= {"--qm-status-error", "--qm-status-error-bg", "--qm-status-ok", "--qm-status-ok-bg"})

print("Motif and icon files are ink only")
for path in sorted(glob.glob(os.path.join(ROOT, "static", "images", "vedic", "*.svg"))
                   + glob.glob(os.path.join(ROOT, "static", "images", "q-v4", "*.svg"))):
    text = open(path, encoding="utf-8").read()
    colours = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}\b", text)}
    rgb = re.findall(r"rgb\(([^)]*)\)", text)
    allowed = {"#111111", "#fff", "#ffffff", "#000", "#000000"}
    if os.path.basename(path) == "earth-subcontinent.svg":  # homepage background: faint paper greys only
        allowed = {"#efede7", "#e6e3dc", "#ece9e2", "#e2dfd7"}
    if os.path.basename(path) == "earth-subcontinent-colour.svg":  # homepage only (owner 27 Dec): blue ocean, light-brown land, light-yellow sub-continent
        allowed = {"#a9d3f0", "#7fb6e0", "#3f7cb2", "#1d4f82", "#b7d7ee", "#8fbce0", "#d8c29c", "#bfa57c", "#faeab4", "#e9cf78"}
    if os.path.basename(path).startswith("ocean-waves-"):  # homepage only (owner 27 Dec): wave bands use rgba() blues, no hex
        allowed = set()
    if os.path.basename(path) in ("q-mark-color.svg", "q-favicon.svg"):  # owner 26 Dec 2026: red chakra + feather, yellow ring (homepage)
        allowed = allowed | {"#a52019", "#f2b705"}
    if os.path.basename(path) == "q-mark-white.svg":  # owner 27 Dec 2026: white chakra + feather on deep ocean blue
        allowed = allowed | {"#f2b705"}
    if os.path.basename(path) in ("q-mark-ocean.svg", "q-favicon-ocean.svg"):  # owner 27 Dec 2026: ocean-blue chakra + feather, gold ring
        allowed = allowed | {"#0c2d52", "#f2b705"}
    check(f"{os.path.basename(path)}: only black, white or ink" + (" (or its paper greys)" if len(allowed) == 4 else (" (and the Q icon's red and yellow)" if len(allowed) == 7 else "")),
          colours <= allowed and all(v.replace(" ", "") in ("0%,0%,0%", "100%,100%,100%") for v in rgb))
for name in ("favicon-32.png", "apple-touch-icon-180.png", "favicon-ocean-32.png", "apple-touch-icon-ocean-180.png", "q-mark-ocean-128.png"):
    check(f"q-v4/{name} exists", os.path.exists(os.path.join(ROOT, "static", "images", "q-v4", name)))

print("Fonts")
import i18n_core  # noqa: E402
import theme_core  # noqa: E402
check("every language outside the Latin/Cyrillic set has a font set", set(i18n_core.LANGS) - {"es", "fr", "pt", "de", "ru"} <= set(theme_core.LANG_FAMILIES))
check("English needs no extra set", theme_core.lang_font_url("en") is None)
check("Latin set has the heading, body and ID faces",
      all(f in theme_core.latin_font_url() for f in ("Tiro+Devanagari+Sanskrit", "Noto+Serif:", "Noto+Sans+Mono")))
check("Odia uses Noto Serif Oriya", "Noto+Serif+Oriya" in theme_core.lang_font_url("or"))

for d in sorted(theme_core.LATIN_FAMILIES + tuple(f for fams in theme_core.LANG_FAMILIES.values() for f in fams)):
    slug = d.split(":")[0].replace("+", "").lower()
    lic = os.path.join(ROOT, "licenses", "fonts", f"{slug}-OFL.txt")
    check(f"licence file for {slug}", os.path.exists(lic) and "SIL Open Font License, Version 1.1" in open(lic, encoding="utf-8").read())

print("Switch")
os.environ["QM_VEDIC_THEME"] = "0"
check("QM_VEDIC_THEME=0 turns it off", not theme_core.enabled())
os.environ["QM_VEDIC_THEME"] = "1"
check("QM_VEDIC_THEME=1 turns it on", theme_core.enabled())
os.environ.pop("QM_VEDIC_THEME")
check("on by default", theme_core.enabled())

print("Rendered pages")
import app as appmod  # noqa: E402

client = appmod.app.test_client()
home = client.get("/").get_data(as_text=True)
check("Home is black-and-white with the Q v4 favicon and no cosmic sheet",
      "q-v4/q-favicon-ocean.svg" in home and "css/vedic.css" in home and "qm-vedic" in home
      and "logo-qumanity-icon.svg" not in home and "cosmic.css" not in home and "leaflet" not in home.lower())
about = client.get("/about").get_data(as_text=True)
fut = client.get("/future").get_data(as_text=True)
check("Future renders the Orbital favicon and no theme", "logo-qumanity-icon.svg" in fut and "q-v4/" not in fut and "vedic.css" not in fut)
check("About is black-and-white with the Q v4 favicon and no cosmic sheet (UI/UX Phase 1 Step 4)",
      "q-v4/q-favicon-ocean.svg" in about and "css/vedic.css" in about and "qm-vedic" in about
      and "logo-qumanity-icon.svg" not in about and "cosmic.css" not in about)
forgot = client.get("/forgot-pin").get_data(as_text=True)
check("Forgot PIN renders the new favicon and header Q", "q-v4/q-favicon-ocean.svg" in forgot and "q-v4/q-mark-ocean.svg" in forgot)
check("Forgot PIN is black-and-white (Phase 2)", "css/vedic.css" in forgot and "css/vedic_register.css" in forgot and 'class="qm-vedic"' in forgot)
recover = client.get("/recover-id").get_data(as_text=True)
check("Recover ID is black-and-white (Phase 2)", "css/vedic_register.css" in recover and 'class="qm-vedic"' in recover)
reg = client.get("/register").get_data(as_text=True)
check("Register is black-and-white with the Q v4 lockup",
      "css/vedic_register.css" in reg and "qm-cosmic-register qm-vedic" in reg
      and "q-v4/q-mark-ocean.svg" in reg and "logo-qumanity-lockup-dark.svg" not in reg)
elements = client.get("/elements").get_data(as_text=True)
check("Elements is black-and-white", "css/vedic_tools.css" in elements and 'class="qm-vedic"' in elements)
card = client.get("/card/000000000000").get_data(as_text=True)
check("Card page is black-and-white and keeps the status class for invalid", "css/vedic_tools.css" in card and "qcr-title invalid" in card)
os.environ["QM_VEDIC_THEME"] = "0"
reg_off = client.get("/register").get_data(as_text=True)
check("with the switch off Register is as before",
      "css/vedic" not in reg_off and "qm-vedic" not in reg_off and "logo-qumanity-icon.svg" in reg_off
      and "q-v4/q-mark-ocean.svg" not in reg_off and "q-v4/q-mark-color.svg" not in reg_off and "qm-brand-word" in reg_off)
os.environ.pop("QM_VEDIC_THEME")

# A real member for the Dashboard (registration checks the village exists).
_c = appmod.get_db()
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_c.commit()
_c.close()
_loc = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
        "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
        "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
        "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}}
_reg = appmod.app.test_client().post("/api/auth/register", json={
    "name": "Theme Tester", "gender": "female", "dob": "1990-06-15", "tob": "06:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "present_location": _loc,
    "birth_location": {k: _loc[k] for k in ("continent", "country", "zone", "state")}})
check("test member registered", _reg.status_code == 201)
member = appmod.app.test_client()
member.post("/login", json={"private_id": _reg.get_json()["private_code"], "pin": "12345"})
dash = member.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("Dashboard is black-and-white with the Q v4 lockup",
      "css/vedic_dashboard.css" in dash and "qm-cosmic-dashboard qm-vedic" in dash
      and "qm-brand" in dash and "q-v4/q-mark-ocean.svg" in dash and "q-v4/q-mark-color.svg" not in dash and "logo-qumanity-lockup-dark.svg" not in dash)
os.environ["QM_VEDIC_THEME"] = "0"
dash_off = member.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("with the switch off the Dashboard is as before",
      "css/vedic" not in dash_off and "qm-vedic" not in dash_off and "logo-qumanity-icon.svg" in dash_off
      and "qm-brand-word" in dash_off)
os.environ.pop("QM_VEDIC_THEME")

with client.session_transaction() as s:
    s["user_id"] = 1
real_role = appmod._has_staff_role
appmod._has_staff_role = lambda: False
resp = client.get("/office/theme")
check("preview redirects a member without a staff role", resp.status_code == 302)
appmod._has_staff_role = lambda: True
preview = client.get("/office/theme").get_data(as_text=True)
check("preview loads the theme and is black-and-white", "css/vedic.css" in preview and 'class="qm-vedic"' in preview)
check("preview shows all 13 languages", all(f'lang="{c}"' in preview for c in ("en",) + i18n_core.LANGS))
os.environ["QM_VEDIC_THEME"] = "0"
off = client.get("/office/theme").get_data(as_text=True)
check("with the switch off the preview has no theme", "css/vedic.css" not in off and 'class="qm-vedic"' not in off)
os.environ.pop("QM_VEDIC_THEME")
appmod._has_staff_role = real_role

print()
os.remove(_DB_PATH)
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
