"""Board translation plan, Step 2 (2026-12-06, owner decision B4): the language of each board post.

  - post_lang_core.detect(): one script = one language; Devanagari (Hindi/Marathi) and Bengali
    script (Bengali/Assamese) decided by the author's mother tongue, Assamese-only letters, URLs
    and numbers ignored, no letters = unknown.
  - create_post / edit_post / council updates store lang_code + lang_source; the author's choice
    wins and survives an edit; a detected language is detected again on edit; an elevated copy
    keeps the language.
  - The routes: POST /api/board/post and /edit accept lang_code and return what was stored; a bad
    code is refused; POST /api/board/detect-language answers the compose chip.
  - Migration 062 fills old posts (lang_source='backfill'), leaves the author's own choices alone,
    and can run twice.
  - The compose chip exists in the page and board.js sends lang_code only when the author chose.

Standalone script like the other tests here. Run with: python3 tests/test_post_language.py
"""
from __future__ import annotations

import datetime as dt
import importlib.util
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

import app as appmod  # noqa: E402
import board_core  # noqa: E402
import i18n_core  # noqa: E402
import db as dbmod  # noqa: E402
import post_lang_core as P  # noqa: E402

_seed = dbmod.get_db()
_seed.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_seed.commit()
_seed.close()

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


# ------------------------------------------------------------------ detector

def test_detector():
    print("Detector")
    cases = [
        ("गली नंबर 4 की स्ट्रीट लाइटें बंद हैं", None, "hi"),
        ("गली नंबर 4 की स्ट्रीट लाइटें बंद हैं", "mr", "mr"),
        ("टोलको बत्ती अझै बलेको छैन", "ne", "ne"),
        ("අපේ ගමේ වතුර නැහැ", None, "si"),
        ("आमच्या गावात पाणी नाही", "hi", "hi"),            # Devanagari + Hindi author: Hindi (the author can change it)
        ("आमच्या गावात पाणी नाही", "kn", "hi"),            # tie-break not in the pair: Hindi
        ("আমাদের গ্রামে জল নেই", None, "bn"),
        ("আমাদের গ্রামে জল নেই", "as", "as"),
        ("আমাৰ গাঁৱত পানী নাই", None, "as"),               # ৰ / ৱ: Assamese whoever writes it
        ("আমাৰ গাঁৱত পানী নাই", "bn", "as"),
        ("ನಮ್ಮ ಬಡಾವಣೆಯಲ್ಲಿ ಬೀದಿ ದೀಪಗಳು ಆರಿವೆ", None, "kn"),
        ("எங்கள் தெருவில் விளக்குகள் இல்லை", None, "ta"),
        ("మా వీధిలో దీపాలు లేవు", None, "te"),
        ("ഞങ്ങളുടെ തെരുവിൽ വിളക്കില്ല", None, "ml"),
        ("ਸਾਡੀ ਗਲੀ ਵਿੱਚ ਬੱਤੀਆਂ ਨਹੀਂ", None, "pa"),
        ("અમારી શેરીમાં લાઇટ નથી", None, "gu"),
        ("ଆମ ଗାଁରେ ପାଣି ନାହିଁ", None, "or"),
        ("ہماری گلی میں بتیاں نہیں ہیں", None, "ur"),
        ("ہماری گلی میں بتیاں نہیں ہیں", "ar", "ur"),      # ں ے are Urdu letters, whoever writes
        ("لا توجد إنارة في شارعنا", None, "ar"),           # ة ي: Arabic letters
        ("أصلحوا الشارع", "ar", "ar"),                      # no telling letter: the Arabic author's mother tongue
        ("أصلحوا الشارع", None, "ur"),                      # ...and Urdu for anyone else
        ("Arreglad las farolas de la calle", "es", "es"),   # Latin + Spanish author: Spanish
        ("Réparez les lampadaires", "fr", "fr"),
        ("Fix the street lights", "es", "es"),             # the author can change it on the chip
        ("Conserte as luzes da rua", "pt", "pt"),          # Portuguese author, Latin script: Portuguese
        ("Почините фонари на нашей улице", None, "ru"),    # Cyrillic: Russian, whoever writes
        ("Reparieren Sie die Straßenlampen", "de", "de"),  # German author, Latin script: German
        ("Fix the street lights in lane 4", None, "en"),
        ("Gali number 4 ki lights band hain", "hi", "en"),  # Hinglish reads as English; the chip lets the author fix it
        ("12345 !!! 🙂", None, None),
        ("https://example.org/very/long/english/path?x=1", None, None),
        ("", None, None),
    ]
    for text, mother, want in cases:
        check(f"{text[:28]!r} + {mother} -> {want}", P.detect(text, mother) == want)
    mixed = "हमारे गाँव में Water Supply की समस्या है, कृपया जल्दी देखें"
    check("mostly Hindi with a few English words is Hindi", P.detect(mixed) == "hi")
    with_link = "पानी की समस्या [map](https://maps.example.org/a/very/long/english/url/with/words)"
    check("an English URL does not outweigh the Hindi text", P.detect(with_link) == "hi")
    check("same answer every time on a tie", len({P.detect("ab कख") for _ in range(5)}) == 1)


# ------------------------------------------------------------------ board_core and routes

client = appmod.app.test_client()
DELHI = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"},
}
_n = [0]


def db():
    return dbmod.get_db()


def register(language):
    _n[0] += 1
    birth = {k: DELHI[k] for k in ("continent", "country", "zone", "state")}
    res = client.post("/api/auth/register", json={
        "name": f"Lang Tester {_n[0]}", "gender": "female", "dob": "1990-06-15", "tob": "06:00",
        "language": language, "email": "", "phone": "", "pin": "12345",
        "birth_location": birth, "present_location": DELHI, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    reg = res.get_json()
    conn = db()
    reg["id"] = conn.execute("SELECT id FROM users WHERE private_id_9digit = ?", (reg["private_code"],)).fetchone()[0]
    conn.close()
    return reg


def login(reg):
    client.get("/logout")
    res = client.post("/login", json={"private_id": reg["private_code"], "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:300]}")


def post_row(pid):
    conn = db()
    row = conn.execute("SELECT lang_code, lang_source, level FROM board_posts WHERE id = ?", (pid,)).fetchone()
    conn.close()
    return row


def test_board_core():
    print("board_core")
    marathi = register("Marathi")
    conn = db()
    now = dt.datetime.now(dt.timezone.utc)
    pid = board_core.create_post(conn, marathi["id"], DELHI, "आमच्या गावात पाणी नाही", title="पाणी", now=now)
    check("Marathi author, Devanagari text: mr, detected", tuple(post_row(pid)) == ("mr", "detected", "village"))
    pid2 = board_core.create_post(conn, marathi["id"], DELHI, "Gali 4 ki lights band hain", lang_code="hi", now=now)
    check("author's choice kept as 'author'", tuple(post_row(pid2))[:2] == ("hi", "author"))
    board_core.edit_post(conn, marathi["id"], pid2, None, "Gali 4 ki lights abhi bhi band hain", now=now)
    check("edit without lang_code keeps the author's choice", tuple(post_row(pid2))[:2] == ("hi", "author"))
    board_core.edit_post(conn, marathi["id"], pid, None, "Water has not come for a week", now=now)
    check("edit of a detected post detects again", tuple(post_row(pid))[:2] == ("en", "detected"))
    board_core.edit_post(conn, marathi["id"], pid, None, "Water has not come for a week", now=now, lang_code="mr")
    check("edit with lang_code makes it the author's choice", tuple(post_row(pid))[:2] == ("mr", "author"))
    try:
        board_core.create_post(conn, marathi["id"], DELHI, "text", lang_code="ja", now=now)
        check("a language with no screens is refused", False)
    except ValueError:
        check("a language with no screens is refused", True)
    cu = board_core.create_council_update(conn, marathi["id"], DELHI, "ಸಭೆ ನಾಳೆ ಸಂಜೆ", now=now)
    check("council update gets its language too", tuple(post_row(cu))[:2] == ("kn", "detected"))
    view = board_core.board_view(conn, marathi["id"], DELHI, "village", now=now)
    check("board feed carries lang_code", any(p.get("lang_code") == "mr" for p in view["posts"]))
    # Elevation: force the post over the Village threshold and settle after the window.
    conn.execute("UPDATE board_posts SET score = 50 WHERE id = ?", (pid2,))
    conn.commit()
    board_core.settle(conn, now + dt.timedelta(days=board_core.WINDOW_DAYS["village"] + 1))
    up = conn.execute("SELECT elevated_to FROM board_posts WHERE id = ?", (pid2,)).fetchone()["elevated_to"]
    check("elevated copy keeps the language and its source", up and tuple(post_row(up))[:3] == ("hi", "author", "tehsil"))
    conn.close()


def test_routes():
    print("Routes")
    kannada = register("Kannada")
    login(kannada)
    r = client.post("/api/board/post", json={"title": "स्ट्रीट लाइट", "content": "गली नंबर 4 की लाइटें बंद हैं", "level": "village"})
    body = r.get_json()
    check("create detects and returns the language", r.status_code == 201 and body["lang_code"] == "hi" and body["lang_source"] == "detected")
    r = client.post("/api/board/post", json={"content": "Gali 4 ki lights band hain", "level": "village", "lang_code": "hi"})
    check("create with lang_code keeps the author's choice", r.get_json()["lang_source"] == "author")
    pid = r.get_json()["id"]
    r = client.post(f"/api/board/{pid}/edit", json={"content": "Gali 4 ki lights abhi bhi band hain"})
    check("edit returns the language it kept", r.status_code == 200 and r.get_json()["lang_code"] == "hi")
    r = client.post("/api/board/post", json={"content": "x", "level": "village", "lang_code": "xx"})
    check("unknown lang_code refused with 400", r.status_code == 400)
    r = client.post("/api/board/detect-language", json={"title": "", "content": "ನಮ್ಮ ಬೀದಿ"})
    d = r.get_json()
    check("detect-language answers for the chip", r.status_code == 200 and d["lang_code"] == "kn"
          and d["language"]["native"] and len(d["choices"]) == len(i18n_core.public_languages()))
    r = client.post("/api/board/detect-language", json={"content": "123"})
    check("no letters: lang_code null", r.get_json()["lang_code"] is None)
    client.get("/logout")
    r = client.post("/api/board/detect-language", json={"content": "x"})
    check("detect-language needs sign-in", r.status_code in (302, 401, 403))


def test_migration():
    print("Migration 062")
    author = register("Bengali")
    conn = db()
    now = board_core._iso(dt.datetime.now(dt.timezone.utc))
    ids = []
    for content in ("আমাদের গ্রামে জল নেই", "Plain English post", "12345"):
        cur = conn.execute(
            """INSERT INTO board_posts (author_id, level, group_id, group_name, content, status, score, voting_start,
                                        voting_end, chain_json, created_at) VALUES (?, 'village', 'X', 'X', ?, 'active', 0, ?, ?, '[]', ?)""",
            (author["id"], content, now, now, now))
        ids.append(cur.lastrowid)
    cur = conn.execute(
        """INSERT INTO board_posts (author_id, level, group_id, group_name, content, status, score, voting_start, voting_end,
                                    chain_json, created_at, lang_code, lang_source) VALUES (?, 'village', 'X', 'X', 'Hinglish text',
                                    'active', 0, ?, ?, '[]', ?, 'hi', 'author')""", (author["id"], now, now, now))
    chosen = cur.lastrowid
    conn.commit()
    spec = importlib.util.spec_from_file_location("m062", os.path.join(ROOT, "migrations", "062_board_post_language.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.run(conn)
    rows = {r["id"]: (r["lang_code"], r["lang_source"]) for r in conn.execute(
        f"SELECT id, lang_code, lang_source FROM board_posts WHERE id IN ({','.join('?' * 4)})", ids + [chosen])}
    check("old Bengali post filled", rows[ids[0]] == ("bn", "backfill"))
    check("old English post filled", rows[ids[1]] == ("en", "backfill"))
    check("old post with no letters: unknown, still marked done", rows[ids[2]] == (None, "backfill"))
    check("an author's choice is not touched", rows[chosen] == ("hi", "author"))
    mod.run(conn)
    check("running it again changes nothing", conn.execute(
        "SELECT COUNT(*) FROM board_posts WHERE lang_source IS NULL").fetchone()[0] == 0)
    applied = conn.execute("SELECT 1 FROM migrations WHERE filename = '062_board_post_language.py'").fetchone()
    check("migration ran at boot", applied is not None)
    conn.close()


def test_page_contract():
    print("Compose chip in the page")
    html = open(os.path.join(ROOT, "templates", "dashboard.html"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "static", "js", "board.js"), encoding="utf-8").read()
    check("chip markup present", 'id="bd-compose-lang"' in html and 'data-i18n="board.compose.written_in"' in html)
    check("board.js asks the server", "/api/board/detect-language" in js)
    check("lang_code sent only when the author chose", "if (langState.chosen) postBody.lang_code = langState.chosen;" in js)
    en = json.load(open(os.path.join(ROOT, "static", "locales", "en", "dash.json"), encoding="utf-8"))
    check("chip text in the catalog", en.get("board.compose.written_in") == "Written in:")


if __name__ == "__main__":
    test_detector()
    test_board_core()
    test_routes()
    test_migration()
    test_page_contract()
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED:")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("All passed.")
