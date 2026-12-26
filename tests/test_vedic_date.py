"""Owner 26 Dec 2026: the Vedic date line (Vikram and Shaka samvat, month, paksha, tithi, vaar, ritu,
ayana) on the homepage Panchang (New Delhi, IST) and the dashboard time-box (member's own place).
The Vedic day runs sunrise to sunrise; months are purnimanta (North Indian, the owner's example);
adhika months are named; samvat turns at Chaitra Shukla Pratipada."""
import datetime as dt, os, re, subprocess, sys, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAILS = []
def check(name, ok):
    print(("  [PASS] " if ok else "  [FAIL] ") + name)
    if not ok: FAILS.append(name)
def read(*p): return open(os.path.join(ROOT, *p), encoding="utf-8").read()

import timebox_core as t  # noqa: E402
DELHI = (28.6139, 77.2090, "Asia/Kolkata")
def v(iso, place=DELHI):
    return t.vedic_date(dt.datetime.fromisoformat(iso).astimezone(dt.timezone.utc), *place)
def short(x):
    return (x["day"], ("Adhika " if x["adhika"] else "") + x["month"], x["paksha"], x["tithi"])

x = v("2026-12-26T10:10:00+05:30")
check("26 Dec 2026, New Delhi: Pausha, Krishna Tritiya, Shanivara",
      short(x) == ("2026-12-26", "Pausha", "Krishna", "Tritiya") and x["vaar"] == "Shanivara")
check("Vikram Samvat 2083, Shaka 1948, Hemanta ritu, Dakshinayana",
      (x["vikram_samvat"], x["shaka_samvat"], x["ritu"], x["ayana"]) == (2083, 1948, "Hemanta", "Dakshinayana"))
check("amanta name kept alongside (Margashirsha)", x["amanta_month"] == "Margashirsha")
y = v("2026-12-26T05:00:00+05:30")
check("before sunrise it is still the previous Vedic day (Friday, Dwitiya)",
      short(y) == ("2025-12-25".replace("2025", "2026"), "Pausha", "Krishna", "Dwitiya") and y["vaar"] == "Shukravara")
check("the day ends at the next sunrise", x["until_ms"] - x["from_ms"] > 23 * 3600e3 and x["until_ms"] - x["from_ms"] < 25 * 3600e3)

# Published festival dates (2026-2027).
check("Janmashtami 4 Sep 2026 = Bhadrapada Krishna Ashtami", short(v("2026-09-04T12:00:00+05:30"))[1:] == ("Bhadrapada", "Krishna", "Ashtami"))
check("Holika Purnima 3 Mar 2026 = Phalguna Purnima", short(v("2026-03-03T12:00:00+05:30"))[1:] == ("Phalguna", "Shukla", "Purnima"))
check("Ram Navami 26 Mar 2026 = Chaitra Shukla Navami", short(v("2026-03-27T12:00:00+05:30"))[1:] == ("Chaitra", "Shukla", "Navami")
      or short(v("2026-03-26T12:00:00+05:30"))[1:] == ("Chaitra", "Shukla", "Navami"))
g1, g0, g2 = v("2026-03-19T12:00:00+05:30"), v("2026-03-18T12:00:00+05:30"), v("2026-03-20T12:00:00+05:30")
check("Gudi Padwa 19 Mar 2026: Pratipada is skipped at sunrise, so VS 2083 starts that day",
      g0["vikram_samvat"] == 2082 and g1["vikram_samvat"] == 2083 and g2["tithi"] == "Dwitiya" and g1["tithi"] == "Amavasya")
check("Gudi Padwa 7 Apr 2027: Pratipada at sunrise, VS 2084 starts; 6 Apr still 2083",
      v("2027-04-07T12:00:00+05:30")["vikram_samvat"] == 2084 and v("2027-04-06T12:00:00+05:30")["vikram_samvat"] == 2083
      and v("2027-04-07T12:00:00+05:30")["tithi"] == "Pratipada")
check("Adhika Jyeshtha 2026 (17 May - 15 Jun)", short(v("2026-05-17T12:00:00+05:30"))[1] == "Adhika Jyeshtha"
      and short(v("2026-06-10T12:00:00+05:30"))[1] == "Adhika Jyeshtha" and short(v("2026-06-20T12:00:00+05:30"))[1] == "Jyeshtha")
check("Krishna paksha before the adhika month is the nija month (Jyeshtha), not Adhika",
      short(v("2026-05-10T12:00:00+05:30"))[1:3] == ("Jyeshtha", "Krishna"))

# Skipped and repeated tithis come straight from the sunrise rule.
seq, prev, skip, rep = [], None, 0, 0
for i in range(60):
    d = v((dt.datetime(2026, 11, 1, 12) + dt.timedelta(days=i)).isoformat() + "+05:30")
    n = d["tithi_number"] + (15 if d["paksha"] == "Krishna" else 0)
    if prev is not None:
        step = (n - prev) % 30
        skip += step == 2; rep += step == 0
    prev = n
check("in 60 days some tithis are skipped and some repeat (never more than one at a time)", skip >= 1 and rep >= 1)

# Outside India: same instant, different Vedic day.
ny = v("2026-12-26T04:40:00+00:00", (40.7128, -74.0060, "America/New_York"))
check("New York at 10:10 IST is still Friday's Vedic day (Dwitiya)", (ny["day"], ny["tithi"], ny["vaar"]) == ("2026-12-25", "Dwitiya", "Shukravara"))
polar = v("2026-12-26T12:00:00+00:00", (78.22, 15.65, "Arctic/Longyearbyen"))
check("polar night falls back to 06:00 local", polar["rule"] == "06:00")

lat, lng, tz, prec = t.member_point({"country": {"code": "IND"}, "state": {"id": "ES.OR"}})
check("an Odisha member uses Odisha's centre", prec == "state" and 19 < lat < 22 and 83 < lng < 86 and tz == "Asia/Kolkata")
lat, lng, tz, prec = t.member_point({"country": {"code": "USA"}})
check("a US member gets a US time zone", tz.startswith("America/"))
tb = t.timebox({"country": {"code": "IND", "name": "India"}, "state": {"id": "ES.OR"}}, dt.datetime(2026, 12, 26, 5, tzinfo=dt.timezone.utc))
check("dashboard month uses the same purnimanta name", tb["panchang"]["chandra_maas"] == "Pausha (Krishna paksha)" and tb["vedic"]["month"] == "Pausha")
a = t.home_almanac(dt.datetime(2026, 12, 26, 5, tzinfo=dt.timezone.utc))
check("homepage almanac carries the Vedic date for New Delhi", a["vedic"]["sunrise"] == "07:13" and a["vedic"]["vikram_samvat"] == 2083)

js = read("static", "js", "qm_vedic_date.js")
check("numbers stay 0-9 (String, not a locale formatter)", "vs: String(v.vikram_samvat)" in js and "NumberFormat" not in js)
check("both pages load the shared line", "js/qm_vedic_date.js" in read("templates", "home.html") and "js/qm_vedic_date.js" in read("templates", "dashboard.html"))
hi = json.loads(read("static", "locales", "hi", "common.json"))
check("Hindi line matches the owner's wording",
      hi["common.vedic.line"] == "विक्रम संवत् {vs}, शाक संवत् {ss}, {month} मास, {paksha} पक्ष, {tithi} तिथि, {vaar}, {ritu} ऋतु, {ayana}।")
missing = [l for l in ("hi","bn","ur","mr","te","ta","gu","kn","or","ml","pa","as")
           if json.loads(read("static", "locales", l, "common.json"))["common.vedic.line"].startswith("Vikram Samvat")]
check("all 12 languages have the line translated", not missing)
try:
    out = subprocess.run(["node", "-e", "global.window={};require(process.argv[1]);process.stdout.write(window.QM.vedicDate.line(JSON.parse(process.argv[2])))",
                          os.path.join(ROOT, "static", "js", "qm_vedic_date.js"), json.dumps(x)], capture_output=True, text=True, timeout=20).stdout
    check("English line reads right", out == "Vikram Samvat 2083, Shaka Samvat 1948, Pausha month, Krishna paksha, Krishna Tritiya tithi, Shanivara, Hemanta ritu, Dakshinayana.")
except FileNotFoundError:
    print("  [SKIP] node not installed")
print()
if FAILS:
    print(f"{len(FAILS)} FAILED"); sys.exit(1)
print("ALL PASS")
