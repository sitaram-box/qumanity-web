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

print("The Hindi word list ships with the site and is loaded at boot")
path = os.path.join(ROOT, "static", "data", "place_words", "hi.tsv.gz")
with gzip.open(path, "rt", encoding="utf-8") as f:
    file_words = dict(line.rstrip("\n").split("\t", 1) for line in f)
check(f"hi.tsv.gz has over 300,000 words ({len(file_words)})", len(file_words) > 300000)
loaded = conn.execute("SELECT COUNT(*) FROM place_words WHERE lang_code = 'hi'").fetchone()[0]
check(f"all of them are in place_words ({loaded})", loaded == len(file_words))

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

print("A word in no list still gets a spelling; digits stay 0-9")
odd = L.translate_many(conn, [("CS.DL.9.1.99", "Qzxv Rohini 7")], "hi")["CS.DL.9.1.99"]
check(f"unknown word spelled by rule, known word from the list ({odd})", odd.endswith(" रोहिणी 7") and not any(c.isascii() and c.isalpha() for c in odd))
check("rule spelling gives a final long i in Hindi", L._transliterate_fallback("Zzhini", "hi").endswith("ी"))

print("Migration 086 clears only cached machine names of the languages it loads")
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
check("Tamil (no word list yet) keeps its cached name", left.get("CS.ZZ.3") == "தமிழ் பெயர்")
again = L.translate_many(conn, [("CS.ZZ.1", "Rohini Sector 24")], "hi")
check(f"remade from the word list ({again.get('CS.ZZ.1')})", again.get("CS.ZZ.1") == "रोहिणी सेक्टर 24")

conn.close()
os.remove(_DB_PATH)
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("All place-words checks passed.")
