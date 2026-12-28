"""Board Statistics and Q-Punch sheets (redesign, 28 Dec 2026): the two windows behind the
Stats and Q-Punch buttons on the collective board are ocean-headed sheets with tabs, built by
static/js/board_stats.js and static/js/board_qpunch.js with static/css/board_sheets.css.
This checks the page markup, that the old popup code is gone, and that every new word exists
in all 12 languages with its placeholders.

Standalone script like the other tests here. Run with: python3 tests/test_board_sheets.py
"""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


import app as appmod  # noqa: E402

_c = appmod.get_db()
_c.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES ('CS.DL.3.4.1A', 'CS.DL.3.4', 'Rohini Sector 24')")
_c.commit()
_c.close()
_loc = {"continent": {"id": "O_AS", "code": "AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "code": "IND", "name": "India"},
        "zone": {"id": "IND/CS", "name": "Central State"}, "state": {"id": "CS.DL", "name": "Delhi"},
        "district": {"id": "CS.DL.3", "name": "North West Delhi"}, "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
        "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}}
r = appmod.app.test_client().post("/api/auth/register", json={
    "name": "Asha Verma", "gender": "female", "dob": "1990-06-15", "tob": "06:00", "language": "English",
    "email": "", "phone": "", "pin": "12345", "assisted": False, "present_location": _loc,
    "birth_location": {k: _loc[k] for k in ("continent", "country", "zone", "state")}})
c = appmod.app.test_client()
c.post("/login", json={"private_id": r.get_json()["private_code"], "pin": "12345"})
page = c.get("/dashboard", follow_redirects=True).get_data(as_text=True)

print("1. Both sheets are on the dashboard")
check("sheet stylesheet and both scripts load", all(x in page for x in ("css/board_sheets.css", "js/board_stats.js", "js/board_qpunch.js")))
check("scripts load before board.js", page.index("js/board_qpunch.js") < page.index("js/board.js"))
check("Statistics sheet with three tabs", 'class="dq-modal bsh" id="qm-stats-modal"' in page
      and all(f'data-tab="{t}"' in page for t in ("overview", "people", "qoins")))
check("Statistics panes are there", all(f'id="{i}"' in page for i in ("bst-overview-main", "bst-people-main", "bst-qoins-main")))
check("Request to join keeps its ids", all(page.count(f'id="{i}"') == 1 for i in (
    "qm-stats-modal-request-join", "qm-stats-modal-request-join-btn", "qm-stats-modal-request-join-status")))
check("Q-Punch sheet with four tabs", 'class="dq-modal bsh" id="qp-modal"' in page
      and all(f'id="bqp-{t}-main"' in page for t in ("council", "election", "vote", "wallet")))
check("both sheets close with a button", page.count('class="bsh-close"') >= 2 or page.count("bsh-close") >= 2)

print("2. The old popup code is gone")
board = open(os.path.join(ROOT, "static/js/board.js"), encoding="utf-8").read()
dash = open(os.path.join(ROOT, "static/js/dashboard.js"), encoding="utf-8").read()
check("board.js hands Q-Punch to the new sheet", "QMOpenQpunch" in board and "function openQp" not in board
      and "function electionBlock" not in board and "function peopleVoteBlock" not in board)
check("dashboard.js hands Stats to the new sheet", "QMBoardStats" in dash and "loadWalletHistoryFor" not in dash)

stats_js = open(os.path.join(ROOT, "static/js/board_stats.js"), encoding="utf-8").read()
check("age groups are Balak, Yuvak, Varishth, Vridh (Mentor is only a council role)",
      'A3: "dash.age_short.varishth", A4: "dash.age_short.vridh"' in stats_js and "age_short.mentor" not in stats_js
      and '"Mentor"' not in stats_js)

import board_core as _bc  # noqa: E402
check("a village council election opens at 120 members, the same as the Road to the village council",
      _bc.MIN_RESIDENTS["village"] == 120 and "var VILLAGE_GOAL = 120;" in stats_js
      and "var VILLAGE_GOAL = 120;" in dash)
qp = c.get("/api/qpunch/village").get_json() or {}
check("Q-Punch reports 120 for the village", qp.get("election_min") == 120)

print("3. Sheet colours follow the owner rule (white on ocean)")
css = open(os.path.join(ROOT, "static/css/board_sheets.css"), encoding="utf-8").read()
check("ocean token and white header text", "#0C2D52" in css and re.search(r"bsh-head[^{]*\{[^}]*color:\s*#fff", css, re.I) is not None)
check("no yellow or black boxes", not re.search(r"background[^;]*#(000|000000|FFD54A|F2B705)\b", css, re.I))

print("4. Every new word in all 12 languages")
en = json.load(open(os.path.join(ROOT, "static/locales/en/board.json"), encoding="utf-8"))
new = {k: v for k, v in en.items() if k.startswith(("board.st.", "board.qp."))}
check("about 180 new words", len(new) >= 170)
same_ok = {"board.st.karma", "board.st.qoins", "board.st.tab_qoins", "board.st.n_qoins", "board.st.one_qoin", "board.st.times"}
for lang in ("hi", "bn", "ur", "mr", "te", "ta", "gu", "kn", "or", "ml", "pa", "as"):
    d = json.load(open(os.path.join(ROOT, f"static/locales/{lang}/board.json"), encoding="utf-8"))
    missing = [k for k in new if k not in d]
    english = [k for k in new if k not in same_ok and d.get(k) == new[k]]
    ph = [k for k in new if k in d and set(re.findall(r"\{\w+\}", d[k])) != set(re.findall(r"\{\w+\}", new[k]))]
    check(f"{lang}: all present, written in the language, placeholders kept", not missing and not english and not ph)

os.remove(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("\nAll board sheet checks passed.")
