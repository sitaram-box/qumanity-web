"""Blank Standard Q-Cards (card layout v8A): q_card_blank.render_blank_sheet() and the admin download
GET /api/admin/q-cards/blank.pdf.

Covers: 10 cards per A4 sheet and the count rounded up to whole sheets; the state prefix and the
O_AS_IND/ reading aid printed in Latin; no filled-in sample codes, no Private ID, no temporary ID
and no Sun element anywhere; the card language following the state (Odisha -> Odia, Delhi ->
Hindi, a state with no card font -> English) with an override; Hindi and Odia labels drawn with the
bundled fonts and shaped; unknown state, language or count refused; signed-out 401, non-admin 403;
every admin download written to the staff audit log.

Standalone script (no test framework in this project): PASS/FAIL printing, exit 1 on failure.
Run with: python3 tests/test_q_card_blank.py
"""
from __future__ import annotations

import io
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
os.environ.pop("QM_ADMIN_PRIVATE_IDS", None)

from pypdf import PdfReader  # noqa: E402

import app as appmod  # noqa: E402
import q_card_blank  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def raises(exc, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


def pdf_info(data: bytes):
    reader = PdfReader(io.BytesIO(data))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    fonts = set()
    forms = 0
    for page in reader.pages:
        xobjs = page["/Resources"].get("/XObject", {})
        for name in xobjs:
            xo = xobjs[name].get_object()
            if xo.get("/Subtype") == "/Form":
                forms += 1
                for f in xo.get("/Resources", {}).get("/Font", {}).values():
                    fonts.add(str(f.get_object().get("/BaseFont")))
    placements = sum(page.get_contents().get_data().count(b" Do") for page in reader.pages)
    return reader, text, fonts, placements


def drawn_strings(data: bytes):
    """The Latin strings the card draws one by one (Tj operators in the card form), read from the
    content stream itself. extract_text() lays the same strings out differently from one pypdf
    version to the next (one line in 7.x, one string per line in 6.x), so order-sensitive checks
    must not depend on it."""
    from pypdf.generic import ContentStream
    reader = PdfReader(io.BytesIO(data))
    xobjs = reader.pages[0]["/Resources"]["/XObject"]
    out = []
    for name in xobjs:
        xo = xobjs[name].get_object()
        if xo.get("/Subtype") != "/Form":
            continue
        for operands, op in ContentStream(xo, reader).operations:
            if op == b"Tj" and operands:
                val = operands[0]
                out.append(val.decode("latin-1") if isinstance(val, bytes) else str(val))
    return out


def has_run(items, run):
    """True when `run` appears in `items` as consecutive entries."""
    return any(items[i:i + len(run)] == run for i in range(len(items) - len(run) + 1))


print("Renderer: sheets, state prefix, nothing filled in")
pdf = q_card_blank.render_blank_sheet("ES.OR", count=10)
reader, text, fonts, placements = pdf_info(pdf)
check("10 cards -> 1 A4 page", len(reader.pages) == 1)
page = reader.pages[0]
check("page is A4", abs(float(page.mediabox.width) - 595.27) < 1 and abs(float(page.mediabox.height) - 841.89) < 1)
check("10 card placements on the page", placements == 10)
check("Odisha state prefix printed", "ES.OR." in text)
check("O_AS_IND/ reading aid printed", "O_AS_IND/" in text)
check("Odisha follows Odia: Odia font embedded", any("NotoSansOriya" in f for f in fonts))
check("Odia labels printed (Name)", "ନାମ" in text)
check("no Private ID label", "Private ID" not in text and "ପ୍ରାଇଭେଟ" not in text)
check("no temporary ID", "Temporary" not in text)
for word in ("Sun element", "Surya", "सूर्य", "राशि", "Rashi", "ସୂର୍ଯ୍ୟ", "ରାଶି"):
    check(f"no Sun element text ({word})", word not in text)
for sample in ("79A", "RM", "K2P", "SD", "CS.DL.3", "ES.OR.12"):
    check(f"no filled-in sample code ({sample})", sample not in text)
check("not a review sample sheet", "SAMPLE" not in text and "DRAFT" not in text)

pdf25 = q_card_blank.render_blank_sheet("CS.DL", count=25)
reader25, text25, fonts25, placements25 = pdf_info(pdf25)
check("25 cards -> rounded up to 3 sheets", len(reader25.pages) == 3 and q_card_blank.pages_for(25) == 3)
check("30 card placements over 3 sheets", placements25 == 30)
check("Delhi state prefix printed", "CS.DL." in text25 and "ES.OR." not in text25)
check("Delhi follows Hindi: Devanagari font embedded", any("NotoSansDevanagari" in f for f in fonts25))
check("Hindi labels printed (Name, Account ID)", "नाम" in text25 and "खाता पहचान" in text25)

pdf_en = q_card_blank.render_blank_sheet("ES.OR", "en", 10)
_r, text_en, fonts_en, _p = pdf_info(pdf_en)
check("language override: Odisha batch in English", "Public ID" in text_en and "Account ID" in text_en)
check("English labels need no Indic font", not any("Noto" in f for f in fonts_en))
check("English card label wording", "Agent stamp (valid only when stamped)" in text_en
      and "Referral / Volunteer ID" in text_en and "Scan to get started" in text_en)
check("wordmark printed", "qumanity.in" in text_en)
drawn_en = drawn_strings(pdf_en)
check("G / A / Z letters printed", has_run(drawn_en, ["G", "A", "Z"]))
check("Account ID line: prefix, dash guide, state, slash guides",
      has_run(drawn_en, ["O_AS_IND/", "-", "ES.OR.", "/", "/"]))
check("Delhi batch prints the Delhi prefix on the Account ID line",
      has_run(drawn_strings(pdf25), ["O_AS_IND/", "-", "CS.DL.", "/", "/"]))

print("Languages follow the state")
check("ES.OR -> or", q_card_blank.default_lang("ES.OR") == "or")
check("CS.DL -> hi", q_card_blank.default_lang("CS.DL") == "hi")
check("SS.TN (Tamil, no card font yet) -> en", q_card_blank.default_lang("SS.TN") == "en")
check("37 states known", len(q_card_blank.states()) == 37)
check("labels exist for every card language", set(q_card_blank.CARD_LABELS) == set(q_card_blank.CARD_LANGS))
for lang in q_card_blank.CARD_LANGS:
    check(f"{lang}: no Private ID / Sun label keys", not {"private_id", "sun", "temp_id"} & set(q_card_blank.CARD_LABELS[lang]))

print("Shaping")
check("Hindi font registered as shapable", (q_card_blank.card_font("hi") and
      __import__("reportlab.pdfbase.pdfmetrics", fromlist=["x"]).getFont("QCNotoSansDevanagari").shapable))
check("Odia font registered as shapable", (q_card_blank.card_font("or") and
      __import__("reportlab.pdfbase.pdfmetrics", fromlist=["x"]).getFont("QCNotoSansOriya").shapable))
check("bundled fonts and licences present", all(os.path.exists(os.path.join(ROOT, p)) for p in (
    "static/fonts/NotoSansDevanagari.ttf", "static/fonts/NotoSansOriya.ttf",
    "licenses/fonts/notosansdevanagari-OFL.txt", "licenses/fonts/notosansoriya-OFL.txt")))

print("Refusals")
check("unknown state refused", raises(ValueError, q_card_blank.render_blank_sheet, "XX.YY"))
check("lower-case / partial state refused", raises(ValueError, q_card_blank.render_blank_sheet, "ES.OR.1"))
check("unknown language refused", raises(ValueError, q_card_blank.render_blank_sheet, "ES.OR", "ta"))
check("count 0 refused", raises(ValueError, q_card_blank.render_blank_sheet, "ES.OR", "or", 0))
check("count over max refused", raises(ValueError, q_card_blank.render_blank_sheet, "ES.OR", "or",
                                       q_card_blank.MAX_CARDS + 1))
check("bool count refused", raises(ValueError, q_card_blank.render_blank_sheet, "ES.OR", "or", True))

print("Admin route")
client = appmod.app.test_client()
URL = "/api/admin/q-cards/blank.pdf?state=ES.OR&count=20"
res = client.get(URL)
check("signed out -> 401", res.status_code == 401)

conn = appmod.get_db()
for name, gender, pid in (("Blank Card Admin", "male", "900000001"), ("Blank Card Member", "female", "900000002")):
    conn.execute("INSERT INTO users (name, gender, dob, tob, private_id_9digit, birth_location_json, "
                 "present_location_json, is_demo, is_removed) VALUES (?, ?, '1990-01-01', '06:00', ?, '{}', '{}', 0, 0)",
                 (name, gender, pid))
conn.commit()
admin_id = conn.execute("SELECT id FROM users WHERE private_id_9digit = '900000001'").fetchone()[0]
member_id = conn.execute("SELECT id FROM users WHERE private_id_9digit = '900000002'").fetchone()[0]
conn.close()
os.environ["QM_ADMIN_PRIVATE_IDS"] = "900000001"

with client.session_transaction() as s:
    s["user_id"] = member_id
res = client.get(URL)
check("signed-in non-admin -> 403", res.status_code == 403)

with client.session_transaction() as s:
    s["user_id"] = admin_id
res = client.get(URL)
check("admin -> 200 PDF", res.status_code == 200 and res.mimetype == "application/pdf")
check("download name names state, language and cards",
      "qumanity_blank_q_cards_ES.OR_or_20.pdf" in res.headers.get("Content-Disposition", ""))
r_route, text_route, fonts_route, placements_route = pdf_info(res.data)
check("20 cards -> 2 sheets", len(r_route.pages) == 2 and placements_route == 20)
check("route PDF has the Odisha prefix", "ES.OR." in text_route)

res = client.get("/api/admin/q-cards/blank.pdf?state=es.or&lang=hi&count=10")
_r, text_hi, fonts_hi, _p = pdf_info(res.data)
check("state is case-insensitive, lang override to Hindi", res.status_code == 200
      and any("NotoSansDevanagari" in f for f in fonts_hi))

for bad, label in (("state=XX.YY", "unknown state"), ("", "missing state"),
                   ("state=ES.OR&lang=ta", "unavailable language"), ("state=ES.OR&count=0", "count 0"),
                   ("state=ES.OR&count=abc", "count not a number"), ("state=ES.OR&count=1001", "count too big")):
    res = client.get("/api/admin/q-cards/blank.pdf?" + bad)
    check(f"{label} -> 400 with an error", res.status_code == 400 and res.is_json and res.get_json().get("error"))

conn = appmod.get_db()
rows = conn.execute("SELECT actor_user_id, action, target_type, location_id, after_json FROM staff_actions "
                    "WHERE action = 'download_blank_standard' ORDER BY id").fetchall()
conn.close()
check("two successful downloads audit-logged (refusals are not)", len(rows) == 2)
if rows:
    after = json.loads(rows[0]["after_json"])
    check("audit row: admin, q_card, state as location", rows[0]["actor_user_id"] == admin_id
          and rows[0]["target_type"] == "q_card" and rows[0]["location_id"] == "ES.OR")
    check("audit row: state, lang, pages, cards", after == {"state": "ES.OR", "lang": "or", "pages": 2, "cards": 20})

print("Admin page")
res = client.get("/admin/q-cards")
html = res.get_data(as_text=True)
check("Q-Cards page renders for admin", res.status_code == 200)
check("page has the blank-card form", 'action="/api/admin/q-cards/blank.pdf"' in html)
check("page lists Odisha and Delhi", 'value="ES.OR"' in html and 'value="CS.DL"' in html)
check("page offers en / hi / or", all(f'value="{code}"' in html for code in ("en", "hi", "or")))

os.remove(_DB_PATH)
print()
if FAILS:
    print(f"FAILED: {len(FAILS)} check(s)")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1)
print("ALL PASS")
