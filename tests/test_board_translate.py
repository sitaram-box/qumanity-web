"""Board translation plan, Step 4 (2026-12-07, owner decisions B3, B5, B11, B12): the server side
of the board screens.

  - The board list gives each post lang_name and translate_to (the reader's mother tongue, only
    when it is one of the 12 and differs from the post's language; never for council updates).
  - POST /api/board/<id>/translate part=head: title (or the start of an untitled post) translated,
    the author's name re-spelled offline in the reader's script; part=body: the whole post, for a
    post still to vote on only after it was opened (403 board.open_first).
  - Errors carry error_code: translate.unavailable (503), translate.limit (429).
  - A vote that releases a lock is logged with how long the post was open.
  - The dashboard carries the vote popup and the waiting bar; the Privacy page says what is sent.

Standalone script like the other tests here. Run with: python3 tests/test_board_translate.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ["QM_BOARD_STRICT_OPEN"] = "0"  # most checks here use the flag-off path; test_strict_flag covers on

import app as appmod  # noqa: E402
import board_core  # noqa: E402
import db as dbmod  # noqa: E402

_seed = dbmod.get_db()
_seed.executemany("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                  [("CS.DL.3.4.1A", "CS.DL.3.4", "Rohini Sector 24"), ("CS.DL.3.4.1B", "CS.DL.3.4", "Rohini Sector 25")])
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


VILLAGE_A = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
VILLAGE_B = dict(VILLAGE_A, village={"id": "CS.DL.3.4.1B", "name": "Rohini Sector 25"})
_n = [0]
setup_client = appmod.app.test_client()


def sql(q, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(q, params)
    rows = cur.fetchall()
    conn.commit()
    conn.close()
    return rows


def register(village=VILLAGE_A, language="Kannada"):
    _n[0] += 1
    birth = {k: village[k] for k in ("continent", "country", "zone", "state")}
    res = setup_client.post("/api/auth/register", json={
        "name": f"Ravi Kumar {_n[0]}", "gender": "female", "dob": "1990-06-15", "tob": "06:00",
        "language": language, "email": "", "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": village, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:400]}")
    reg = res.get_json()
    reg["id"] = sql("SELECT id FROM users WHERE private_id_9digit = ?", (reg["private_code"],))[0][0]
    return reg


def signed_in(reg):
    c = appmod.app.test_client()
    r = c.post("/login", json={"private_id": reg["private_code"], "pin": "12345"})
    if r.status_code != 200:
        sys.exit(f"LOGIN FAILED: {r.status_code}")
    return c


def make_post(author, title, content, location=VILLAGE_A):
    conn = dbmod.get_db()
    pid = board_core.create_post(conn, author["id"], location, content, title=title)
    conn.close()
    return pid


import ugc_translate_core as U  # noqa: E402


class FakeEngine:
    name = "fake"

    def __init__(self):
        self.calls = 0

    def translate_chunk(self, text, source_lang, target_lang, kind):
        self.calls += 1
        out = "\n".join(f"[{target_lang}] {line}" if line.strip() else line for line in text.split("\n"))
        return U.EngineResult(text=out, model="fake-model", input_tokens=len(text), output_tokens=len(out), cost_usd=0.001)


author = register(language="Hindi")
reader = register(language="Kannada")
english_reader = register(language="English")
hindi_reader = register(language="Hindi")
neighbour = register(VILLAGE_B, language="Hindi")
hi_post = make_post(author, "स्ट्रीट लाइट", "गली नंबर 4 की लाइटें बंद हैं")
en_post = make_post(author, None, "Water supply has been off since Monday in lanes 2 and 3, please raise it with the council quickly")
far = make_post(neighbour, "Sector 25 only", "सिर्फ़ सेक्टर 25", VILLAGE_B)
conn = dbmod.get_db()
council = board_core.create_council_update(conn, author["id"], VILLAGE_A, "परिषद की बैठक कल है")
conn.close()


def feed(client):
    return {p["id"]: p for p in client.get("/api/board/village").get_json()["posts"]}


def test_feed():
    print("Board list: post language and the link's language")
    f = feed(signed_in(reader))
    check("Hindi post: lang_name is Hindi", f[hi_post]["lang_name"]["code"] == "hi")
    check("Kannada reader is offered Kannada", f[hi_post]["translate_to"] == {"code": "kn", "name": "Kannada", "native": f[hi_post]["translate_to"]["native"]}
          and f[hi_post]["translate_to"]["native"] != "Kannada")
    check("...on the English post too", f[en_post]["translate_to"]["code"] == "kn")
    check("council update: no link", f[council]["translate_to"] is None)
    f = feed(signed_in(english_reader))
    check("English mother tongue: no link at all", all(p["translate_to"] is None for p in f.values()))
    f = feed(signed_in(hindi_reader))
    check("Hindi reader: no link on a Hindi post", f[hi_post]["translate_to"] is None)
    check("...but one on the English post", f[en_post]["translate_to"]["code"] == "hi")


def test_translate():
    print("Translate: heading, then body")
    eng = FakeEngine()
    U.set_engine(eng)
    c = signed_in(reader)
    r = c.post(f"/api/board/{hi_post}/translate", json={"part": "head"})
    d = r.get_json()
    check("head: title translated", r.status_code == 200 and d["title"] == "[kn] स्ट्रीट लाइट")
    check("head: author's name in Kannada script, digits kept",
          d["author"] != author_name and any("\u0C80" <= ch <= "\u0CFF" for ch in d["author"]) and d["author"].endswith("1"))
    check("head: source and target named", d["source"]["code"] == "hi" and d["target"]["code"] == "kn")
    r = c.post(f"/api/board/{en_post}/translate", json={"part": "head"})
    d = r.get_json()
    check("untitled post: the first 90 characters, marked as cut", d["untitled"] is True and d["title"].endswith("…")
          and "Monday" in d["title"] and "quickly" not in d["title"])
    calls = eng.calls
    signed_in(reader).post(f"/api/board/{hi_post}/translate", json={"part": "head"})
    check("second time comes from the cache", eng.calls == calls)
    r = c.post(f"/api/board/{hi_post}/translate", json={"part": "body"})
    check("body before opening a post still to vote on: 403 board.open_first",
          r.status_code == 403 and r.get_json()["error_code"] == "board.open_first")
    c.post(f"/api/board/{hi_post}/open")
    r = c.post(f"/api/board/{hi_post}/translate", json={"part": "body"})
    check("body after opening: translated", r.status_code == 200 and r.get_json()["content"] == "[kn] गली नंबर 4 की लाइटें बंद हैं")
    v = c.post("/api/board/vote", json={"post_id": hi_post, "value": 0})
    row = sql("SELECT value, open_seconds FROM board_lock_votes WHERE post_id = ? AND user_id = ?", (hi_post, reader["id"]))
    check("the vote that released the lock is logged with the open time", v.status_code == 200 and row and row[0][0] == 0 and row[0][1] >= 0)
    a = signed_in(author)
    sql("UPDATE users SET language = 'Kannada' WHERE id = ?", (author["id"],))
    r = a.post(f"/api/board/{hi_post}/translate", json={"part": "body"})
    check("the author may read their own post translated without opening it", r.status_code == 200)
    sql("UPDATE users SET language = 'Hindi' WHERE id = ?", (author["id"],))
    r = c.post(f"/api/board/{far}/translate", json={"part": "head"})
    check("another village's post: 404", r.status_code == 404)
    r = signed_in(english_reader).post(f"/api/board/{hi_post}/translate", json={"part": "head"})
    check("English mother tongue: translate.bad_language", r.status_code == 400 and r.get_json()["error_code"] == "translate.bad_language")
    r = c.post(f"/api/board/{hi_post}/translate", json={"part": "everything"})
    check("unknown part: 400", r.status_code == 400)


def test_errors():
    print("Errors the page shows")
    U.set_engine(None)
    os.environ["QM_TRANSLATE_ENGINE"] = "none"
    fresh = make_post(author, "नई पोस्ट", "नया पाठ")
    r = signed_in(reader).post(f"/api/board/{fresh}/translate", json={"part": "head"})
    check("no engine configured: 503 translate.unavailable", r.status_code == 503 and r.get_json()["error_code"] == "translate.unavailable")
    U.set_engine(FakeEngine())
    os.environ["QM_TRANSLATE_HOURLY_PER_MEMBER"] = "1"
    m = register(language="Tamil")
    c = signed_in(m)
    a = make_post(author, "पहली", "एक")
    b = make_post(author, "दूसरी", "दो")
    r1 = c.post(f"/api/board/{a}/translate", json={"part": "head"})
    r2 = c.post(f"/api/board/{b}/translate", json={"part": "head"})
    check("past the hourly limit: 429 translate.limit", r1.status_code == 200 and r2.status_code == 429
          and r2.get_json()["error_code"] == "translate.limit")
    os.environ.pop("QM_TRANSLATE_HOURLY_PER_MEMBER", None)


def test_pages():
    print("Pages")
    html = signed_in(reader).get("/dashboard", follow_redirects=True).get_data(as_text=True)
    check("dashboard has the vote popup with Support / Neutral / Oppose",
          'id="bd-vote-popup"' in html and 'data-i18n="board.support"' in html and 'data-i18n="board.oppose"' in html)
    check("dashboard has the waiting bar and the minimise button", 'id="bd-pending-bar"' in html and 'id="bd-read-min"' in html)
    page = appmod.app.test_client().get("/privacy").get_data(as_text=True)
    check("Privacy page says post text goes to a translation service (B12)", "legal.privacy.board_translation" in page)


if __name__ == "__main__":
    author_name = sql("SELECT name FROM users WHERE id = ?", (author["id"],))[0][0]
    try:
        test_feed()
        test_translate()
        test_errors()
        test_pages()
    finally:
        os.remove(_DB_PATH)
    if FAILS:
        print(f"\n{len(FAILS)} FAILED:")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("\nAll passed.")
