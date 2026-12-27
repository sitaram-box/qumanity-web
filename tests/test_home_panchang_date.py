"""Owner 28 Dec 2026: the homepage Panchang date must read right in every language.
- The Day row and the pop-up show the Panchang day (sunrise to sunrise) and its vaar, matching
  the Vedic date line.
- Where the browser has no date words (Chrome: Odia, Assamese, Punjabi) our own month names are used.
- The date no longer carries a weekday: the Panchang vaar is added after it, so the weekday
  showed twice ("Monday · Monday").
- Digits are always 0-9 (Bengali, Assamese and Marathi would otherwise get their own digits).
- Tamil lunar months use the panchangam's chandramana names (பௌஷம்...), not the Tamil solar
  month names (தை...), which name a different, later month."""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
def check(name, ok):
    print(("  [PASS] " if ok else "  [FAIL] ") + name)
    if not ok: FAILS.append(name)
def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

js = read("static", "js", "home_clock.js")
fmt = js[js.index("function fmtDate"):js.index("function riseSet")]
check("fmtDate prints no weekday", "weekday" not in fmt)
check("fmtDate uses the shared formatter (0-9, own month names)", "QM.i18n.fmtDate" in fmt and 'numberingSystem = "latn"' in fmt)
check("plain() uses Latin digits", re.search(r'function plain\(n\).*numberingSystem: "latn"', js) is not None)
check("Day row and pop-up use the Panchang day (sunrise to sunrise)", "d.vedic ? d.vedic.day : d.date" in js
      and js.count('" · " + vaarName(pvaar)') == 2)
i18n = read("static", "js", "qm_i18n.js")
check("shared formatter falls back to our own month names", "function ownDate" in i18n
      and "got !== lang" in i18n and "bM" in i18n)
for lang in ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"):
    c = json.load(open(os.path.join(ROOT, "static", "locales", lang, "common.json"), encoding="utf-8"))
    en = json.load(open(os.path.join(ROOT, "static", "locales", "en", "common.json"), encoding="utf-8"))
    check(f"{lang}: 12 own month names", all(c.get(f"common.date.month_{i}") not in (None, en[f"common.date.month_{i}"]) for i in range(1, 13)))

ta = json.load(open(os.path.join(ROOT, "static", "locales", "ta", "common.json"), encoding="utf-8"))
solar = {"சித்திரை", "வைகாசி", "ஆனி", "ஆடி", "ஆவணி", "புரட்டாசி", "ஐப்பசி", "கார்த்திகை", "மார்கழி", "தை", "மாசி", "பங்குனி"}
lunar = {k: v for k, v in ta.items() if k.startswith("zodiac.lunar_month.")}
check("Tamil has all 12 lunar months", len(lunar) == 12)
check("Tamil lunar months are not Tamil solar month names", not (set(lunar.values()) & solar))
check("Tamil Pausha = பௌஷம்", ta.get("zodiac.lunar_month.pausha") == "பௌஷம்")

if FAILS:
    print(f"{len(FAILS)} FAILED"); sys.exit(1)
print("ALL PASS")
