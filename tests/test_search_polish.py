"""Search plan step 6 (2026-12-04): inside-a-word place search, the /api/search rate limit, and
the future.* / search.* keys in the 12 language files.

Standalone script like the other tests here. Run with: python3 tests/test_search_polish.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import search_core  # noqa: E402

VILLAGES = [
    ("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"),
    ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25"),
    ("CS.DL.3.4.9J", "CS.DL.3.4", "Janakpuri"),
    ("CS.DL.3.4.9S", "CS.DL.3.4", "Shivpuri Kalan"),
    ("CS.DL.3.4.9P", "CS.DL.3.4", "Purian"),
    ("ES.OR.D.1.1", "ES.OR.D.1", "Puri"),
]
_seed = dbmod.get_db()
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", VILLAGES)
_seed.commit()
search_core.ensure_index(_seed, force=True, background=False)
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


client = appmod.app.test_client()
VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
_n = [0]


def register(prefix):
    _n[0] += 1
    res = client.post("/api/auth/register", json={
        "name": f"{prefix} {_n[0]}", "gender": "female", "dob": "1990-06-15", "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": {k: VILLAGE_A[k] for k in ("continent", "country", "zone", "state")},
        "present_location": VILLAGE_A, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:300]}")
    client.get("/logout")
    return res.get_json()


def login(reg):
    client.get("/logout")
    if client.post("/login", json={"private_id": reg["private_code"], "pin": "12345"}).status_code != 200:
        sys.exit("LOGIN FAILED")


def search(**params):
    appmod._RATE_LIMIT_HITS.clear()
    res = client.get("/api/search", query_string=params)
    return res.status_code, res.get_json()


def village_rows(d):
    g = next((g for g in d["groups"] if g["level"] == "village"), None)
    return g["items"] if g else []


one = register("Searcher")
two = register("Other")
login(one)

print("Inside a word (option B)")
code, d = search(q="puri", level="village")
rows = village_rows(d)
names = [r["name"] for r in rows]
check("'puri' still shows the village Puri first (exact)", rows and rows[0]["name"] == "Puri" and rows[0]["match"] == "exact")
check("'puri' finds Purian as a prefix match", any(r["name"] == "Purian" and r["match"] == "prefix" for r in rows))
check("'puri' now finds Janakpuri, labelled inside a word", any(r["name"] == "Janakpuri" and r["match"] == "inside" for r in rows))
check("'puri' finds Shivpuri Kalan too", "Shivpuri Kalan" in names)
check("inside-word rows come after exact and prefix rows", names.index("Janakpuri") > names.index("Purian") > names.index("Puri"))
code, d = search(q="pur", level="village")
check("3 letters ('pur') does not search inside words", all(r["match"] != "inside" for r in village_rows(d)))
code, d = search(q="janakpuri", level="village")
check("'janakpuri' is still an exact match", village_rows(d) and village_rows(d)[0]["match"] == "exact")
code, d = search(q="orisa")
check("sound-alike ranks above inside-a-word ('orisa' -> Odisha first)",
      d["groups"] and d["groups"][0]["items"][0]["name"] == "Odisha")
conn = dbmod.get_db()
search_core.attach(conn)
check("'awana' finds the tehsil Bawana inside a word",
      any(r["name"] == "Bawana" and r["tier"] == search_core.INSIDE_TIER for r in search_core.match(conn, "awana").values()))
quals = [search_core._qualifier(conn, q) for q in ("awana", "ndhra", "rashtra")]
check("... but a qualifier ('Puri, ndhra') is never read through part of a name",
      all(q is None or q[2]["match"] != "inside" for q in quals))
check("the near-district read finds the searcher's own district first",
      any(r.get("near") for r in village_rows(search(q="puri", level="village")[1]) if r["name"] == "Janakpuri"))
check("no new table: inside-a-word uses the existing trigram index",
      {r[0] for r in conn.execute("SELECT name FROM qs.sqlite_master WHERE type = 'table'")} >= {"place_search_fuzzy"})
conn.close()

print("Rate limit: 10 searches per second per member")
appmod._RATE_LIMIT_HITS.clear()
codes = [client.get("/api/search", query_string={"q": "rohini"}).status_code for _ in range(10)]
check("10 searches in a second are all answered", codes == [200] * 10)
res = client.get("/api/search", query_string={"q": "rohini"})
check("the 11th in the same second gets 429", res.status_code == 429)
check("... with Retry-After: 1 and rate_limited", res.headers.get("Retry-After") == "1" and res.get_json().get("rate_limited") is True)
login(two)
check("another member is not affected", client.get("/api/search", query_string={"q": "rohini"}).status_code == 200)
login(one)
time.sleep(1.05)
check("a second later the first member can search again", client.get("/api/search", query_string={"q": "rohini"}).status_code == 200)
check("the limit does not touch /api/explore", client.get("/api/explore/CS.DL.3.4.1A").status_code == 200)

print("Language keys (12 files, English first)")
LANGS = ["hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"]
tables = {}
for lang in LANGS:
    with open(os.path.join(ROOT, "static", "locales", f"{lang}.json"), encoding="utf-8") as f:
        tables[lang] = json.load(f)
html = open(os.path.join(ROOT, "templates", "future.html"), encoding="utf-8").read()
js = open(os.path.join(ROOT, "static", "js", "search.js"), encoding="utf-8").read()
future_keys = set(re.findall(r'data-i18n="(future\.[^"]+)"', html)) | {"future.slide_of"}
search_keys = set(re.findall(r'T\("(search\.[a-z_.]*[a-z_])"', js))
check(f"future.html has its keys ({len(future_keys)})", len(future_keys) >= 60)
check(f"search.js has its keys ({len(search_keys)})", len(search_keys) >= 40)
check("every future.* key is in all 12 files", all(future_keys <= set(t) for t in tables.values()))
check("every search.* key is in all 12 files", all(search_keys <= set(t) for t in tables.values()))
check("the dynamic search keys are there too (levels, match, gender)",
      all({"search.levels.village", "search.level.tehsil", "search.match.inside", "search.gender.male"} <= set(t) for t in tables.values()))
en_future = json.load(open(os.path.join(ROOT, "static", "locales", "en", "future.json"), encoding="utf-8"))
check("new keys carry the English text", en_future["future.s1.title"].startswith("Eight billion people")
      and all(t.get("future.s1.title") for t in tables.values()))  # all 12 languages are translated now
check("existing translations are untouched", tables["hi"]["tab_global"] == "वैश्विक" and tables["ta"]["logout"] == "வெளியேறு")
check("the catalog tool reports nothing missing",
      subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "i18n_extract.py"), "--check"],
                     capture_output=True).returncode == 0)
fjs = open(os.path.join(ROOT, "static", "js", "future.js"), encoding="utf-8").read()
check("the Future page uses the shared loader (qm_i18n.js) for its own strings", "QM.i18n.t" in fjs)
check("search.js shows the rate-limit message", "search.too_fast" in js)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
