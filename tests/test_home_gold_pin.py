"""Owner 26 Dec 2026: homepage gold/red details, Sun and Moon switching colour at the exact moment
of a sign change, red Private ID digits, PIN states (ink / green + transition / red) and a black
Sign in button."""
import datetime as dt, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAILS = []
def check(name, ok):
    print(("  [PASS] " if ok else "  [FAIL] ") + name)
    if not ok: FAILS.append(name)
def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

import swisseph as swe  # noqa: E402
import timebox_core  # noqa: E402
now = dt.datetime(2026, 12, 27, 12, 0, tzinfo=dt.timezone.utc)
alm = timebox_core.home_almanac(now)        # sets the sidereal mode the homepage uses
ch = alm["sky"]["changes"]
check("sky.changes has the Sun and the Moon", set(ch) == {"Sun", "Moon"})
for name, body in (("Sun", swe.SUN), ("Moon", swe.MOON)):
    at = dt.datetime.fromisoformat(ch[name]["at"].replace("Z", "+00:00"))
    before = int(timebox_core._lon(timebox_core._jd(at - dt.timedelta(seconds=2)), body) // 30)
    after = int(timebox_core._lon(timebox_core._jd(at + dt.timedelta(seconds=2)), body) // 30)
    check(f"{name} changes sign within 2 seconds of the time given", after == (before + 1) % 12)
    check(f"{name} next sign and element match", ch[name]["sign"] == timebox_core.SIGNS[after]
          and ch[name]["element"] == timebox_core.ELEMENT_OF_SIGN[ch[name]["sign"]])
check("the Moon on 27 Dec 2026 goes from Cancer to Leo (Water to Fire)",
      [p["sign"] for p in alm["sky"]["planets"] if p["name"] == "Moon"] == ["Cancer"] and ch["Moon"]["sign"] == "Leo")

js = read("static", "js", "home_clock.js")
check("the clock tick switches the icon at the change time", "signChanges(Date.now() + offset);" in js and "nowMs < c.at_ms" in js)
check("then fetches the fresh sky", "setTimeout(load, 2000)" in js)
css = read("static", "css", "home.css")
tail = css[css.index("---- 10. Owner 26 Dec 2026"):]
check("icons and clock are white with red symbols, thick ink clock ring (owner 09:52 IST)",
      ".hm-dial-rim { fill: var(--h-white); stroke: var(--h-ink); stroke-width: 4; }" in tail
      and ".hm-icon-btn, .hm-icons .qm-lang-pop .hm-icon-btn { background: var(--h-white); color: var(--h-red);" in tail
      and ".hm-hand-s { stroke: var(--h-red);" in tail)
check("Sun and Moon take their element colour", "background: var(--sky-el, var(--h-hl))" in tail)
check("Private ID digits red", ".hm-slots i { color: var(--h-red);" in tail)
check("PIN green on success, red when wrong", ".hm-form.pin-ok .hm-boxes i { color: var(--h-ok);" in tail and ".hm-form.pin-bad .hm-boxes i.is-filled { color: var(--h-error);" in tail)
check("Sign in is black with white text", ".hm-btn-solid.hm-submit { background: var(--h-ink); color: var(--h-white) !important;" in tail)
check("the transition respects reduced motion", "prefers-reduced-motion: reduce" in tail)
sj = read("static", "js", "home_signin.js")
check("success runs the transition, reduced motion skips it", "signInMagic(next);" in sj and 'prefers-reduced-motion: reduce' in sj)
check("a wrong PIN stays red until the next key", 'form.classList.add("pin-bad")' in sj and 'addEventListener("beforeinput", clearBadPin)' in sj)
check("the error line still says it in words", "showError(err && err.fromServer ? err.message" in sj)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED"); sys.exit(1)
print("ALL PASS")
