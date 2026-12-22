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


UNTOUCHED = {"home.html", "about.html", "future.html"}  # owner 2026-12-22: Future is held with Home/About
PAGES = {os.path.basename(p): read("templates", os.path.basename(p))
         for p in glob.glob(os.path.join(ROOT, "templates", "*.html"))
         if "<html" in read("templates", os.path.basename(p))}

print("Home and About are untouched")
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

print("Status tokens elsewhere keep their old colour as a fallback")
bare = []
for path in glob.glob(os.path.join(ROOT, "static", "css", "*.css")) + glob.glob(os.path.join(ROOT, "templates", "*.html")):
    if path.endswith(("vedic.css", "vedic_preview.html")):  # these always load vedic.css
        continue
    text = open(path, encoding="utf-8").read()
    for m in re.finditer(r"var\(--qm-status-[\w-]+\s*\)", text):
        bare.append(f"{os.path.basename(path)}: {m.group(0)}")
check("every var(--qm-status-*) outside vedic.css has a fallback" + (f" ({bare})" if bare else ""), not bare)
check("home.css and about.css are not touched by the status sweep",
      "--qm-status-" not in read("static", "css", "home.css") and "--qm-status-" not in read("static", "css", "about.css"))

print("Motif and icon files are ink only")
for path in sorted(glob.glob(os.path.join(ROOT, "static", "images", "vedic", "*.svg"))
                   + glob.glob(os.path.join(ROOT, "static", "images", "q-v4", "*.svg"))):
    text = open(path, encoding="utf-8").read()
    colours = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}\b", text)}
    rgb = re.findall(r"rgb\(([^)]*)\)", text)
    check(f"{os.path.basename(path)}: only black, white or ink",
          colours <= {"#111111", "#fff", "#ffffff", "#000", "#000000"} and all(v.replace(" ", "") in ("0%,0%,0%", "100%,100%,100%") for v in rgb))
for name in ("favicon-32.png", "apple-touch-icon-180.png"):
    check(f"q-v4/{name} exists", os.path.exists(os.path.join(ROOT, "static", "images", "q-v4", name)))

print("Fonts")
import i18n_core  # noqa: E402
import theme_core  # noqa: E402
check("every one of the 12 languages has a font set", set(theme_core.LANG_FAMILIES) == set(i18n_core.LANGS))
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
check("Home renders the Orbital favicon and no theme",
      "logo-qumanity-icon.svg" in home and "q-v4/" not in home and "vedic.css" not in home and "qm-vedic" not in home)
about = client.get("/about").get_data(as_text=True)
fut = client.get("/future").get_data(as_text=True)
check("Future renders the Orbital favicon and no theme", "logo-qumanity-icon.svg" in fut and "q-v4/" not in fut and "vedic.css" not in fut)
check("About renders the Orbital favicon and no theme", "logo-qumanity-icon.svg" in about and "q-v4/" not in about and "vedic.css" not in about)
forgot = client.get("/forgot-pin").get_data(as_text=True)
check("Forgot PIN renders the new favicon and header Q", "q-v4/q-favicon.svg" in forgot and "q-v4/q-mark-black.svg" in forgot)
check("Forgot PIN is not black-and-white yet (Phase 2)", "vedic.css" not in forgot and "qm-vedic" not in forgot)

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
