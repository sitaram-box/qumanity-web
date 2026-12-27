"""Owner 27 Dec 2026: the homepage sits in a dark, calm ocean. The Earth's ocean joins the page's
ocean, the cards are dark ocean glass, the Private ID is yellow and other text bright white, the
waves stop for anyone who asks for less motion, and no script library is added for it."""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
def check(name, ok):
    print(("  [PASS] " if ok else "  [FAIL] ") + name)
    if not ok: FAILS.append(name)
def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

css = read("static", "css", "home.css")
html = read("templates", "home.html")
svg = read("static", "images", "vedic", "earth-subcontinent-colour.svg")
part = css[css.index("/* ---- 12. Ocean, Earth and glass"):]

print("Ocean")
check("deep-ocean gradient, dark at the bottom", "#0C2D52 0%" in part and "#020D1B 100%" in part)
check("two wave layers in the page, hidden from screen readers",
      '<div class="hm-waves" aria-hidden="true"><i class="hm-wave-a"></i><i class="hm-wave-b"></i></div>' in html)
for n in ("a", "b"):
    w = read("static", "images", "vedic", f"ocean-waves-{n}.svg")
    check(f"wave layer {n} is a plain SVG (no script, no image)", "<script" not in w and "<image" not in w and 'preserveAspectRatio="none"' in w)
check("waves drift slowly (38 s and 61 s)", "hm-wave 38s" in part and "hm-wave 61s" in part)
check("waves stop with reduced motion", re.search(r"prefers-reduced-motion: reduce\)\s*\{\s*\.hm-waves i \{ animation: none; \}", part) is not None)
check("no 3D or script library added", not any(x in html for x in ("three.js", "three.min.js", "THREE.", "webgl")))

print("Earth")
check("Earth has a light-blue ocean disc", 'radialGradient id="oc"' in svg and "#A9D3F0" in svg and 'fill="url(#oc)"' in svg)
check("land light brown, sub-continent light yellow", 'fill="#D8C29C"' in svg and 'fill="#FAEAB4"' in svg)
check("the Earth's ocean fades into the page ocean", "mask-image: radial-gradient(circle at 50% 50%, #000 52%" in part)

print("Glass and colours")
check("cards are dark ocean glass", "--oc-glass: rgba(8, 36, 66, 0.55)" in part and "backdrop-filter: blur(14px)" in part)
check("solid fallback where blur is missing", "@supports not ((backdrop-filter: blur(1px))" in part and "--oc-glass-solid" in part)
check("owner 27 Dec 21:44: Private ID digits white", "body.hm .hm-slots i { color: #FFFFFF;" in part and "--oc-yellow: #FFD54A" in part)
check("other text bright white with a glow", "--oc-white: #FFFFFF" in part and "text-shadow: var(--oc-glow)" in part)
check("mantra shining yellow, tagline white (owner 27 Dec 21:44)", "body.hm .hm-tagline, body.hm .hm-foot .qm-foot-mantra" in part and "--oc-glow-yellow" in part
      and "body.hm .hm-tagline { color: #FFFFFF !important;" in part)
check("owner 27 Dec 21:44: Sign in text white", ".hm-btn-solid.hm-submit { background: #0C2D52; border: 1.5px solid #FFD54A; color: #FFFFFF !important; }" in part and ".hm-submit:not(#qm-none) { color: #FFFFFF !important; }" in css)
check("clock card has inner padding", "body.hm .hm-time { padding: 12px 16px; }" in part and "body.hm .hm-new { flex-direction: row" in part)

print("New Account Registration")
check("button reads New Account Registration with an arrow",
      'data-i18n="home.main.new_account_registration">New Account Registration →</a>' in html)
check("button is plain yellow with no glow",
      "body.hm .hm-new .hm-btn-line { background: transparent; color: var(--oc-yellow) !important; border: 1.5px solid var(--oc-yellow); font-weight: 600; text-shadow: none; box-shadow: none; }" in part)
check("Hindi and Odia have the new words",
      "नया खाता पंजीकरण" in read("static", "locales", "hi", "home.json") and "ନୂଆ ଖାତା ପଞ୍ଜୀକରଣ" in read("static", "locales", "or", "home.json"))
print("Ocean boxes on every page (owner 27 Dec)")
acc = read("static", "css", "ocean_accents.css")
check("ocean_accents.css is loaded with the favicon partial", "css/ocean_accents.css" in read("templates", "partials", "_q_favicon.html"))
check("ocean blue, white text off the homepage, yellow on it",
      "--qm-ocean: #0C2D52" in acc and "--qm-ocean-fg: #FFFFFF" in acc and "body.hm { --qm-ocean-fg: #FFD54A; }" in acc)
check("dashboard time strip is ocean with white text", ".qm-timebox-box:not(#qm-none)" in acc and ".tb-inline-time" in acc)
check("old highlight tokens point at the ocean", "--qm-v2-hi-bg: var(--qm-ocean)" in acc and "--qm-reg-hl: var(--qm-ocean)" in acc)
check("primary buttons, open tabs and register buttons are covered",
      all(x in acc for x in (".qm-btn-primary", ".qm-ptab.is-active", ".qm-flow-btn", ".qm-bottom-nav-btn.is-active", ".ab-back-dashboard")))
check("vote colours are left alone", ".bd-card-vote" not in acc and ".bd-vp-btn" not in acc)
check("owner 27 Dec Phase 2: mantra is the tagline size", ".qm-brand-mantra { font-size: var(--hm-line-size)" in css and "font-size: var(--hm-line-size);" in css and "clamp(24px, 4vmin, 36px)" not in css)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED"); sys.exit(1)
print("ALL PASS")
