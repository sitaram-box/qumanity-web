"""Owner 26 Dec 2026, "yellow and red everywhere": the homepage and sign-up pages have no black
filled buttons; they are haldi gold (#F2B705) with bold kumkum maroon text (#7B1E1E, 5.6:1), the
same values as the dashboard."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
def check(name, ok):
    print(("  [PASS] " if ok else "  [FAIL] ") + name)
    if not ok: FAILS.append(name)
def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

home = read("static", "css", "home.css")
check("homepage tokens: yellow, pressed yellow, deep red",
      "--h-hl: #F2B705;" in home and "--h-hl-press: #DDA600;" in home and "--h-hl-fg: #7B1E1E;" in home)
check("homepage filled buttons are yellow with red text",
      ".hm-btn-solid { background: var(--h-hl); color: var(--h-hl-fg) !important;" in home)
check("homepage filled buttons are no longer black", ".hm-btn-solid { background: var(--h-ink)" not in home)
reg = read("static", "css", "vedic_register.css")
tail = reg[reg.index('"yellow and red everywhere"'):]
check("sign-up tokens match the dashboard",
      "--qm-reg-hl: #F2B705;" in tail and "--qm-reg-hl-press: #DDA600;" in tail and "--qm-reg-hl-fg: #7B1E1E;" in tail)
for sel in (".qm-flow-btn", ".qm-rv-create-btn", ".qm-btn-primary.qm-form-submit", ".qm-seg-btn.is-active", ".qm-chip.is-on", ".ri-tab-btn.is-active"):
    check(f"{sel} is yellow with red text", sel in tail.split("background: var(--qm-reg-hl); color: var(--qm-reg-hl-fg)")[0])
check("keyboard focus: ink ring plus yellow halo", "outline: 3px solid var(--v-ink); outline-offset: 2px; box-shadow: 0 0 0 5px var(--qm-reg-hl);" in tail)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED"); sys.exit(1)
print("ALL PASS")
