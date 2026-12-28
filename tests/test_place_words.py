"""Hindi place names fix (owner 28 Dec 2026): place names are spelled word by word from
static/data/place_words/<lang>.tsv.gz, not letter by letter from English.

  - "Rohini Sector 24" (the owner's screenshot) reads रोहिणी सेक्टर 24, not रोहिनि सेक्तोर 24.
  - Common words and abbreviations: Khurd, Kalan, No, Bk, Pt; Roman numerals stay I, II.
  - Migration 086 loads the word list and clears only cached machine names of that language;
    manual names stay.
  - A word in no list still gets a spelling (letter rules), and digits stay 0-9.

Standalone script like the other tests here. Run with: python3 tests/test_place_words.py
"""
from __future__ import annotations

import datetime as dt
import gzip
import importlib.util
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import app as appmod  # noqa: E402
import location_i18n_core as L  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


conn = appmod.get_db()
L.ensure_tables(conn)
now = dt.datetime.now(dt.timezone.utc).isoformat()

print("The Hindi word list ships with the site; the word lists get their own file, not the main database")
path = os.path.join(ROOT, "static", "data", "place_words", "hi.tsv.gz")
with gzip.open(path, "rt", encoding="utf-8") as f:
    file_words = dict(line.rstrip("\n").split("\t", 1) for line in f)
check(f"hi.tsv.gz has over 300,000 words ({len(file_words)})", len(file_words) > 300000)
pw = L.ensure_place_words()
check(f"place-words file built at boot ({pw})", pw is not None and pw.exists())
import sqlite3  # noqa: E402
side = sqlite3.connect(pw)
loaded = side.execute("SELECT COUNT(*) FROM place_words WHERE lang_code = 'hi'").fetchone()[0]
side.close()
check(f"all Hindi words are in it ({loaded})", loaded == len(file_words))
check("no place_words table in the main database",
      not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'place_words'").fetchone())

print("Names spelled word by word")
CASES = {
    "CS.DL.9.1.1": ("Rohini Sector 24", "रोहिणी सेक्टर 24"),
    "CS.DL.9.1.2": ("Rampur Khurd", "रामपुर खुर्द"),
    "CS.DL.9.1.3": ("Sultanpur Kalan", "सुल्तानपुर कलां"),
    "CS.DL.9.1.4": ("Kalsi No 3", "कलसी नं. 3"),
    "CS.DL.9.1.5": ("Galotha Bk", "गलोथा बु."),
    "CS.DL.9.1.6": ("Ganesh Nagar I Ii", "गणेश नगर I II"),
    "CS.DL.9.1.7": ("Bargarh", "बरगढ़"),
    "CS.DL.9.1.8": ("Puri", "पुरी"),
    "CS.DL.9.1.9": ("Chandanpur", "चंदनपुर"),
    "CS.DL.9.1.10": ("Narayanpur", "नारायणपुर"),
}
got = L.translate_many(conn, {k: v[0] for k, v in CASES.items()}, "hi")
for loc_id, (english, hindi) in CASES.items():
    check(f"{english} -> {hindi} ({got.get(loc_id)})", got.get(loc_id) == hindi)

print("District names translate the compass words")
d = L.translate_many(conn, [("CS.DL.3", "North West Delhi"), ("CS.AP.9", "East Godavari"), ("CS.DL.3.9", "Nagpur North")], "hi")
check(f"North West Delhi -> उत्तर पश्चिमी दिल्ली ({d.get('CS.DL.3')})", d.get("CS.DL.3") == "उत्तर पश्चिमी दिल्ली")
check(f"East Godavari -> पूर्वी गोदावरी ({d.get('CS.AP.9')})", d.get("CS.AP.9") == "पूर्वी गोदावरी")
check(f"a tehsil: Nagpur North -> नागपुर उत्तर ({d.get('CS.DL.3.9')})", d.get("CS.DL.3.9") == "नागपुर उत्तर")

print("Odia: the same word list, with Odia spelling habits")
o = L.translate_many(conn, [("ES.OR.D.1.1", "Chandanpur"), ("ES.OR.D.1.2", "Nimapara"), ("ES.OR.F.1", "Rayagada"),
                            ("ES.OR.D.1.3", "Kalikanuapada"), ("ES.OR.D.1.4", "Atharanala Alias Samang")], "or")
check(f"Chandanpur -> ଚନ୍ଦନପୁର ({o.get('ES.OR.D.1.1')})", o.get("ES.OR.D.1.1") == "ଚନ୍ଦନପୁର")
check(f"-para of an Odisha place -> ପଡ଼ା ({o.get('ES.OR.D.1.2')})", o.get("ES.OR.D.1.2") == "ନିମାପଡ଼ା")
check(f"ଡ between letters -> ଡ଼ ({o.get('ES.OR.F.1')})", o.get("ES.OR.F.1") == "ରାୟଗଡ଼ା")
check(f"Alias -> ଉର୍ଫ ({o.get('ES.OR.D.1.4')})", "ଉର୍ଫ" in (o.get("ES.OR.D.1.4") or ""))

print("A word in no list still gets a spelling; digits stay 0-9")
odd = L.translate_many(conn, [("CS.DL.9.1.99", "Qzxv Rohini 7")], "hi")["CS.DL.9.1.99"]
check(f"unknown word spelled by rule, known word from the list ({odd})", odd.endswith(" रोहिणी 7") and not any(c.isascii() and c.isalpha() for c in odd))
check("rule spelling gives a final long i in Hindi", L._transliterate_fallback("Zzhini", "hi").endswith("ी"))

print("Migration 086 clears only cached machine Hindi names")
conn.execute("DELETE FROM location_translations WHERE location_id LIKE 'CS.ZZ.%'")
conn.executemany(
    "INSERT INTO location_translations (location_id, lang_code, translated_name, source, created_at) VALUES (?, ?, ?, ?, ?)",
    [("CS.ZZ.1", "hi", "रोहिनि सेक्तोर 24", "machine", now),
     ("CS.ZZ.2", "hi", "हाथ से लिखा नाम", "manual", now),
     ("CS.ZZ.3", "ta", "தமிழ் பெயர்", "machine", now)])
conn.commit()
spec = importlib.util.spec_from_file_location("m086", os.path.join(ROOT, "migrations", "086_place_words.py"))
m086 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m086)
m086.run(conn)
left = {r[0]: r[1] for r in conn.execute("SELECT location_id, translated_name FROM location_translations WHERE location_id LIKE 'CS.ZZ.%'")}
check("old Hindi machine name removed", "CS.ZZ.1" not in left)
check("manual Hindi name kept", left.get("CS.ZZ.2") == "हाथ से लिखा नाम")
check("other languages keep their cached names", left.get("CS.ZZ.3") == "தமிழ் பெயர்")
again = L.translate_many(conn, [("CS.ZZ.1", "Rohini Sector 24")], "hi")
check(f"remade from the word list ({again.get('CS.ZZ.1')})", again.get("CS.ZZ.1") == "रोहिणी सेक्टर 24")

print("From villages to Earth: countries, Earth and neighbour provinces in every language")
LANGS = ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as")
world = {"O": "Earth", "O_AS_CHN": "China", "O_EU_DEU": "Germany", "O_NA_USA": "United States of America",
         "O_AF_EGY": "Egypt", "O_SA_BRA": "Brazil", "O_OC_AUS": "Australia"}
for lang in LANGS:
    got = L.translate_many(conn, world, lang)
    check(f"{lang}: Earth and 6 countries have their own names ({got.get('O')}, {got.get('O_AS_CHN')})",
          len(got) == len(world) and all(v != world[k] for k, v in got.items()))
got = L.translate_many(conn, world, "hi")
check("Hindi: पृथ्वी, चीन, जर्मनी, अमेरिका, मिस्र",
      [got[k] for k in ("O", "O_AS_CHN", "O_EU_DEU", "O_NA_USA", "O_AF_EGY")] == ["पृथ्वी", "चीन", "जर्मनी", "अमेरिका", "मिस्र"])
regions = {"NP.KO": "Koshi Province", "BD.1": "Dhaka Division", "LK.6": "North Western Province",
           "PK.4": "Islamabad Capital Territory"}
got = L.translate_many(conn, regions, "hi")
check(f"Hindi neighbour provinces in Hindi words ({', '.join(got.values())})",
      got.get("NP.KO") == "कोशी प्रांत" and got.get("BD.1") == "ढाका संभाग"
      and got.get("LK.6") == "उत्तर पश्चिमी प्रांत" and got.get("PK.4", "").endswith("राजधानी क्षेत्र"))
got = L.translate_many(conn, {"BD.1": "Dhaka Division"}, "bn")
check(f"Bengali: ঢাকা বিভাগ ({got.get('BD.1')})", got.get("BD.1") == "ঢাকা বিভাগ")

print("Urdu: names from its word list, only when every word is known")
if (L.PLACE_WORDS_DIR / "ur.tsv.gz").is_file():
    got = L.translate_many(conn, {"CS.ZZ.7": "Rampur Khurd", "CS.ZZ.8": "Zzqxvillage Ghrrkt"}, "ur")
    check(f"Rampur Khurd in Urdu ({got.get('CS.ZZ.7')})", got.get("CS.ZZ.7", "").endswith("خورد"))
    check("a name with an unknown word stays English", "CS.ZZ.8" not in got)

print("Every language: a few names spelled from its word list")
SAMPLES = {
    "bn": {"Chandanpur": "চন্দনপুর", "Rampur Khurd": "রামপুর খুর্দ", "North 24 Parganas": "উত্তর 24 পরগনা"},
    "mr": {"Nagpur": "नागपूर", "Pune": "पुणे", "Kolhapur": "कोल्हापूर"},
    "ml": {"Thrissur": "തൃശ്ശൂർ", "Coimbatore": "കോയമ്പത്തൂർ", "South Goa": "തെക്കൻ ഗോവ"},
    "kn": {"Belgaum": "ಬೆಳಗಾವಿ"},
    "ta": {"Chennai": "சென்னை"},
    "gu": {"North Goa": "ઉત્તર ગોવા"},
}
for lang, names in SAMPLES.items():
    if not (L.PLACE_WORDS_DIR / f"{lang}.tsv.gz").is_file():
        continue
    places = {f"CS.ZZ.{9 + i}" if " 24 " not in en else "ES.WB.9": en for i, en in enumerate(names)}
    got = L.translate_many(conn, places, lang)
    for loc_id, en in places.items():
        check(f"{lang}: {en} -> {names[en]} ({got.get(loc_id)})", got.get(loc_id) == names[en])
    conn.execute("DELETE FROM location_translations WHERE location_id LIKE 'CS.ZZ.%' OR location_id = 'ES.WB.9'")
    conn.commit()

print("Migration 087 clears cached machine names in every language with a word list")
conn.executemany(
    "INSERT OR REPLACE INTO location_translations (location_id, lang_code, translated_name, source, created_at) VALUES (?, ?, ?, ?, ?)",
    [("CS.ZZ.1", "bn", "পুরোনো নাম", "machine", now), ("CS.ZZ.2", "bn", "হাতে লেখা", "manual", now)])
conn.execute("CREATE TABLE IF NOT EXISTS place_words (lang_code TEXT, word TEXT, native TEXT)")
conn.commit()
spec = importlib.util.spec_from_file_location("m087", os.path.join(ROOT, "migrations", "087_place_words_every_language.py"))
m087 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m087)
m087.run(conn)
left = {r[0]: r[1] for r in conn.execute("SELECT location_id, translated_name FROM location_translations WHERE lang_code = 'bn' AND location_id LIKE 'CS.ZZ.%'")}
check("old Bengali machine name removed, hand-written one kept", "CS.ZZ.1" not in left and left.get("CS.ZZ.2") == "হাতে লেখা")
check("an old place_words table in the main database is dropped",
      not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'place_words'").fetchone())

conn.close()
os.remove(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("All place-words checks passed.")
