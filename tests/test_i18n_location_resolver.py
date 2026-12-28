"""Localization plan Step 5 (2026-12-06): the batch location-name resolver.

  - translate_many() reads a whole list of places in one query and stores the new machine names in
    one write (one COMMIT), instead of a lookup and a commit per place.
  - The quality ladder manual > curated > official > machine: the best source wins when reading,
    and save_name() never lets a lower source overwrite a higher one.
  - Machine names keep digits 0-9, are made only below country level, and never for Urdu.
  - The place APIs add name_local (a board: group_local): villages, /api/me, the dashboard, boards;
    search and explore answers go through the same localize() (checked here on their shapes).
  - Person ids and names are never treated as places.

Standalone script like the other tests here. Run with: python3 tests/test_i18n_location_resolver.py
"""
from __future__ import annotations

import datetime as dt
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


now = dt.datetime.now(dt.timezone.utc).isoformat()
conn = appmod.get_db()
L.ensure_tables(conn)
VILLAGES = [(f"CS.DL.3.4.{i}", f"Village {chr(65 + i % 26)}{i}") for i in range(1, 301)]
conn.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, 'CS.DL.3.4', ?)", VILLAGES)
conn.commit()

print("One read and one write for a whole list")
trace = []
conn.set_trace_callback(trace.append)
names = L.translate_many(conn, VILLAGES, "or")
conn.set_trace_callback(None)
selects = [s for s in trace if s.lstrip().upper().startswith("SELECT")]
commits = [s for s in trace if s.strip().upper() == "COMMIT"]
check(f"300 villages resolved ({len(names)})", len(names) == 300)
check(f"one SELECT ({len(selects)}) on the main database (place words are read from their own file)", len(selects) == 1)
check(f"one COMMIT for all 300 new machine names ({len(commits)})", len(commits) == 1)
trace = []
conn.set_trace_callback(trace.append)
again = L.translate_many(conn, VILLAGES, "or")
conn.set_trace_callback(None)
check("second time: same names, read from the table, nothing written",
      again == names and not [s for s in trace if s.strip().upper() in ("COMMIT", "BEGIN")])
check("machine names keep digits 0-9 (D5)", names["CS.DL.3.4.24"].endswith("24") and "୨" not in names["CS.DL.3.4.24"])

print("Quality ladder: manual > curated > official > machine")
conn.execute("DELETE FROM location_translations WHERE location_id IN ('ES.OR', 'CS.DL.3', 'NS.PB')")
L.save_name(conn, "CS.DL.3", "or", "ମେସିନ ନାମ", "machine")
check("official replaces machine", L.save_name(conn, "CS.DL.3", "or", "ସରକାରୀ ନାମ", "official"))
check("machine never replaces official", not L.save_name(conn, "CS.DL.3", "or", "ମେସିନ ପୁଣି", "machine"))
check("manual replaces official", L.save_name(conn, "CS.DL.3", "or", "ଉତ୍ତର ପଶ୍ଚିମ ଦିଲ୍ଲୀ", "manual"))
check("official never replaces manual", not L.save_name(conn, "CS.DL.3", "or", "ସରକାରୀ ପୁଣି", "official"))
check("manual may correct manual", L.save_name(conn, "CS.DL.3", "or", "ଉତ୍ତର-ପଶ୍ଚିମ ଦିଲ୍ଲୀ", "manual"))
check("'curated' is never stored in the table", not L.save_name(conn, "CS.DL.3", "or", "x", "curated"))
L.save_name(conn, "NS.PB", "or", "ପୁନଜାବ", "official")
L.save_name(conn, "ES.OR", "or", "ଓଡିଶା (staff fix)", "manual")
conn.commit()
got = L.resolve_many(conn, {"CS.DL.3": "North West Delhi", "NS.PB": "Punjab", "ES.OR": "Odisha"}, "or")
check("manual row wins", got["CS.DL.3"] == ("ଉତ୍ତର-ପଶ୍ଚିମ ଦିଲ୍ଲୀ", "manual"))
check("curated beats official (Punjab)", got["NS.PB"] == ("ପଞ୍ଜାବ", "curated"))
check("manual beats curated (Odisha)", got["ES.OR"] == ("ଓଡିଶା (staff fix)", "manual"))

print("Where machine names are made")
got = L.resolve_many(conn, {"O_AS_JPN": "Japan", "O_EU": "Europe", "EARTH": "Earth", "NP.BA.1": "Kathmandu",
                            "O_AS_ZZZ": "Nowhereland"}, "hi")
check("no machine name for a country or Earth (an unlisted country stays English)", "O_AS_ZZZ" not in got and "EARTH" not in got)
check("every country of the world has a curated name (Japan = जापान)", got.get("O_AS_JPN") == ("जापान", "curated"))
check("a continent's name comes from the curated list (Europe)", got.get("O_EU", ("", ""))[1] == "curated")
check("a district gets one", got.get("NP.BA.1", ("", ""))[1] == "machine")
check("Urdu: a name with a word missing from its word list stays English",
      not L.resolve_many(conn, {"CS.DL.3.4.1": "Zzqxvillage Ghrrkt"}, "ur"))
check("English: nothing", L.translate_many(conn, VILLAGES[:3], "en") == {})
check("read-only mode makes nothing", "CS.DL.3.4.99" not in L.translate_many(conn, {"CS.DL.3.4.99": "Fresh"}, "ta", machine=False))
check("old single-name helper still works", L.get_or_translate_location_name(conn, "ES.OR", "Odisha", "hi") == "ओडिशा")
conn.close()

print("localize(): places only, never people")
payload = {
    "place": {"id": "ES.OR", "level": "state", "name": "Odisha"},
    "breadcrumb": [{"level": "earth", "id": "EARTH", "name": "Earth"}, {"level": "country", "id": "O_AS_IND", "name": "India"}],
    "people": [{"id": 7, "name": "Asha"}, {"id": "123456789012", "name": "Ravi"}],
    "board": {"group": "North West Delhi", "group_id": "CS.DL.3"},
}
conn = appmod.get_db()
L.localize(conn, payload, "hi")
conn.close()
check("place gets name_local", payload["place"].get("name_local") == "ओडिशा")
check("breadcrumb country gets one", payload["breadcrumb"][1].get("name_local") == "भारत")
check("people untouched", all("name_local" not in p for p in payload["people"]))
check("board place gets group_local", payload["board"].get("group_local"))

print("APIs")
client = appmod.app.test_client()
vil = client.get("/api/india-villages/CS.DL.3.4?lang=or").get_json()
check("every village in the tehsil has a native name", all(v.get("name_local") for v in vil["villages"]))
ASIA = {"id": "O_AS", "code": "AS", "name": "Asia"}
INDIA = {"id": "O_AS_IND", "code": "IND", "name": "India"}
HOME = {"continent": ASIA, "country": INDIA, "zone": {"id": "IND/CS", "name": "Central State"},
        "state": {"id": "CS.DL", "name": "Delhi"}, "district": {"id": "CS.DL.3", "name": "North West Delhi"},
        "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"}, "village": {"id": "CS.DL.3.4.1", "name": "Village B1"}}
res = client.post("/api/auth/register", json={
    "name": "Resolver Test", "middle_name": "", "gender": "female", "dob": "1991-04-04", "tob": "06:30",
    "tob_unknown": False, "language": "Odia", "religion_belief": "", "email": "", "phone": "", "pin": "12345",
    "assisted": False, "referred_by_public_id": "",
    "birth_location": {k: HOME[k] for k in ("continent", "country", "zone", "state")}, "present_location": HOME,
})
check(f"member registered ({res.status_code})", res.status_code == 201)
me = client.get("/api/me").get_json() or {}
pres = me.get("present_location_struct") or {}
check("/api/me: places carry name_local in Odia", pres.get("state", {}).get("name_local") == "ଦିଲ୍ଲୀ" and pres.get("village", {}).get("name_local"))
check("/api/me: stored English names unchanged", pres.get("village", {}).get("name") == "Village B1")
check("/api/me: the display line is in Odia", "ଭାରତ" in (me.get("present_location") or ""))
dash = client.get("/dashboard", follow_redirects=True).get_data(as_text=True)
check("dashboard place tabs: native name with English on hover", '<span title="Delhi">ଦିଲ୍ଲୀ</span>' in dash)
board = client.get("/api/board/village").get_json() or {}
check(f"village board carries group_local ({board.get('group')} / {board.get('group_local')})", board.get("group_local"))
client.set_cookie("qm_lang", "en")
client.post("/api/user/languages", json={"preferred": "en"})
me_en = client.get("/api/me").get_json() or {}
check("in English: no name_local", "name_local" not in str(me_en.get("present_location_struct")))

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASSED")
