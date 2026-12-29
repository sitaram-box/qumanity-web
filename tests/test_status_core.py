"""Status on the Collective Board (owner approved 29 Dec 2026): the engine, the daily round, Qoins,
the Freeze archive, family votes and hidden scores.

  - Lifecycle: post, 24 hours, close, the 06:00 IST round ranks; Top-5 open the next level at the
    round time from score 0; Earth stops; a positive non-Top-5 freezes; 0 or less at Village is
    deleted with its votes; 0 or less higher up ends the run and keeps the earlier records.
  - Votes: one per member per level, never changed (the database trigger refuses UPDATE), no vote
    on your own status, under-18 and accounts under 24 hours refused, remembrance takes Pranam only.
  - Family: votes at Village only, kinship walk, 72-hour link age, not linked by the author, cap 25.
  - Hidden score: the open-round JSON has no score or counts, for viewer and author alike.
  - Qoins: the approved table, the village ceiling of 40 a day, a second run pays nothing more,
    demo statuses never mint, mint_log rows match.
  - Freeze: kept one year, then deleted by the purge; counters stay; <5 rule for small places.

Standalone script like the other tests here. Run with: python3 tests/test_status_core.py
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
os.environ["QM_STATUS_MEDIA_DB_PATH"] = _DB_PATH + ".status_media.db"

import app as appmod  # noqa: E402
import db as dbmod  # noqa: E402
import settings_core  # noqa: E402
import status_core as sc  # noqa: E402
import status_rewards_core as rw  # noqa: E402
import wallet_core  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def raises(label, fn, code=None):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        got = getattr(e, "error_code", type(e).__name__)
        check(f"{label} ({got})", code is None or got == code)
        return
    check(f"{label} (no error raised)", False)


BASE = {
    "continent": {"id": "O_AS", "name": "Asia"}, "country": {"id": "O_AS_IND", "name": "India"},
    "zone": {"id": "IND/ES", "name": "East"}, "state": {"id": "ES.OR", "name": "Odisha"},
    "district": {"id": "ES.OR.D", "name": "Puri"}, "tehsil": {"id": "ES.OR.D.1", "name": "Puri"},
}


def village(vid, name, tehsil=None):
    loc = dict(BASE, village={"id": vid, "name": name})
    if tehsil:
        loc["tehsil"] = tehsil
    return loc


V1 = village("ES.OR.D.1.1", "Chandanpur")
V2 = village("ES.OR.D.1.2", "Gopinathpur")
V3 = village("ES.OR.D.2.1", "Satyabadi village", {"id": "ES.OR.D.2", "name": "Satyabadi"})

conn = dbmod.get_db()
for loc in (V1, V2, V3):
    conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                 (loc["village"]["id"], loc["tehsil"]["id"], loc["village"]["name"]))
conn.commit()
sc.ensure_tables(conn)

_n = [0]
T0 = dt.datetime(2027, 1, 2, 13, 30, tzinfo=dt.timezone.utc)  # 19:00 IST on 2 Jan 2027
ROUND1 = dt.datetime(2027, 1, 4, 0, 30, tzinfo=dt.timezone.utc)  # 06:00 IST on 4 Jan


def member(loc=V1, dob="1990-06-15", demo=False, age_hours=200, base=None):
    _n[0] += 1
    cur = conn.execute(
        """INSERT INTO users (name, gender, dob, tob, birth_location_json, present_location_json, created_at, is_demo)
           VALUES (?, 'female', ?, '06:00', ?, ?, ?, ?)""",
        (f"Member {_n[0]}", dob, json.dumps({k: loc[k] for k in ("continent", "country", "zone", "state")}),
         json.dumps(loc), ((base or T0) - dt.timedelta(hours=age_hours)).strftime("%Y-%m-%d %H:%M:%S"),
         1 if demo else 0))
    conn.commit()
    return cur.lastrowid


def users_cols():
    return {r["name"] for r in conn.execute("PRAGMA table_info(users)")}




def balance(uid):
    return wallet_core.wallet_balance(conn, "user", str(uid))


def test_amounts():
    print("Reward table (decision 1)")
    cfg = rw.config(conn)
    want = {"village": [6, 5, 4, 3, 2], "tehsil": [12, 10, 7, 5, 4], "district": [25, 20, 15, 11, 8],
            "state": [50, 40, 30, 23, 15], "zone": [75, 60, 45, 34, 23], "country": [120, 96, 72, 54, 36],
            "continent": [180, 144, 108, 81, 54], "earth": [300, 240, 180, 135, 90]}
    check("Top-5 amounts at every level", all([rw.top_amount(cfg, lv, r) for r in range(1, 6)] == v for lv, v in want.items()))
    check("Village band is 1 whatever the score", {rw.band_amount(cfg, "village", s) for s in (1, 9, 50, 500)} == {1})
    check("Tehsil band 1 + score/10, at most 3", [rw.band_amount(cfg, "tehsil", s) for s in (1, 10, 25, 99)] == [1, 2, 3, 3])
    check("Earth band at most 89", rw.band_amount(cfg, "earth", 10_000_000) == 89)
    check("score 0 earns nothing", rw.band_amount(cfg, "district", 0) == 0)


def test_post_rules():
    print("Posting rules")
    a = member()
    raises("account under 24 hours cannot post", lambda: sc.post_status(conn, member(age_hours=2), V1, "Hi", now=T0),
           "status.account_too_new")
    raises("under-18 cannot post", lambda: sc.post_status(conn, member(dob="2012-01-01"), V1, "Hi", now=T0), "status.minor")
    raises("empty status refused", lambda: sc.post_status(conn, a, V1, "  ", now=T0), "status.empty")
    raises("over 700 characters refused", lambda: sc.post_status(conn, a, V1, "x" * 701, now=T0), "status.text_too_long")
    raises("more than 5 images refused", lambda: sc.post_status(conn, a, V1, "", media_count=6, now=T0),
           "status.too_many_images")
    sid = sc.post_status(conn, a, V1, "शुभ प्रभात", now=T0)
    check("a status is posted", sid > 0)
    raises("second status inside 24 hours refused", lambda: sc.post_status(conn, a, V1, "again", now=T0 + dt.timedelta(hours=5)),
           "status.daily_limit")
    rnd = conn.execute("SELECT * FROM status_rounds WHERE status_id = ?", (sid,)).fetchone()
    check("Village round open for 24 hours", rnd["level"] == "village" and
          sc._parse(rnd["closes_at"]) - sc._parse(rnd["opens_at"]) == dt.timedelta(hours=24))
    sc.delete_own(conn, a, sid, now=T0 + dt.timedelta(hours=1))
    check("author can delete while open", conn.execute("SELECT COUNT(*) FROM status_posts WHERE id = ?", (sid,)).fetchone()[0] == 0)


def test_votes_and_hidden_score():
    print("Votes and hidden score")
    a, r1, r2, other = member(), member(), member(), member(V2)
    sid = sc.post_status(conn, a, V1, "Village meeting at 5", now=T0)
    sc.cast_vote(conn, r1, V1, sid, 1, now=T0 + dt.timedelta(hours=1))
    raises("second vote refused", lambda: sc.cast_vote(conn, r1, V1, sid, -1, now=T0 + dt.timedelta(hours=2)),
           "status.already_voted")
    raises("database trigger refuses changing a vote",
           lambda: conn.execute("UPDATE status_votes SET value = -1 WHERE voter_id = ?", (r1,)))
    conn.rollback()
    raises("database trigger refuses deleting a vote while open",
           lambda: conn.execute("DELETE FROM status_votes WHERE voter_id = ?", (r1,)))
    conn.rollback()
    raises("own status refused", lambda: sc.cast_vote(conn, a, V1, sid, 1, now=T0 + dt.timedelta(hours=1)), "status.own")
    raises("another village refused", lambda: sc.cast_vote(conn, other, V2, sid, 1, now=T0 + dt.timedelta(hours=1)),
           "status.not_allowed")
    raises("under-18 resident cannot vote", lambda: sc.cast_vote(conn, member(dob="2011-03-03"), V1, sid, 1,
                                                                 now=T0 + dt.timedelta(hours=1)), "status.minor")
    raises("vote value 2 refused", lambda: sc.cast_vote(conn, r2, V1, sid, 2, now=T0), "status.bad_vote")
    view = sc.list_for_level(conn, a, V1, "village", now=T0 + dt.timedelta(hours=3))
    mine = next(s for s in view["statuses"] if s["id"] == sid)
    check("author's own view has no score while open", "score" not in mine["round"] and "counts" not in mine["round"])
    check("own status pinned first", view["statuses"][0]["id"] == sid)
    v = sc.open_status(conn, r2, V1, sid, now=T0 + dt.timedelta(hours=3))
    check("resident's view has no score while open", "score" not in v["round"] and v["can_vote"] is True)
    raw = json.dumps(v)
    check("no score anywhere in the open JSON", '"score"' not in raw and '"up"' not in raw)
    raises("just looking is not a vote (0 refused on a normal status)",
           lambda: sc.cast_vote(conn, r2, V1, sid, 0, now=T0 + dt.timedelta(hours=3)), "status.bad_vote")
    sc.cast_vote(conn, r2, V1, sid, 1, now=T0 + dt.timedelta(hours=4))
    check("a member who only looked can come back and vote later", True)
    r3 = member()
    sc.open_status(conn, r3, V1, sid, now=T0 + dt.timedelta(hours=5))
    sc.open_status(conn, r3, V1, sid, now=T0 + dt.timedelta(hours=6))
    sc.open_status(conn, a, V1, sid, now=T0 + dt.timedelta(hours=6))
    raises("voting after 24 hours refused", lambda: sc.cast_vote(conn, r2, V1, sid, 1, now=T0 + dt.timedelta(hours=25)),
           "status.closed")
    v = sc.open_status(conn, r2, V1, sid, now=T0 + dt.timedelta(hours=25))
    check("after the close the score is shown", v["round"]["score"] == 2 and v["round"]["state"] == "closed")
    rr = conn.execute("SELECT * FROM status_rounds WHERE status_id = ?", (sid,)).fetchone()
    check(f"round keeps score, positive, negative and views (views {rr['views_n']}: 2 voters + 1 looker, once each, author not counted)",
          rr["score"] == 2 and rr["up_n"] == 2 and rr["down_n"] == 0 and rr["views_n"] == 3)
    check("counts use the <5 rule", v["round"]["counts"]["up"] == "<5")
    sc.run_round(conn, ROUND1)  # tidy up for the later tests


def test_remembrance():
    print("Remembrance (decision 10)")
    a, r1 = member(), member()
    sid = sc.post_status(conn, a, V1, "श्रद्धांजलि", kind="remembrance", now=T0)
    raises("up vote refused on remembrance", lambda: sc.cast_vote(conn, r1, V1, sid, 1, now=T0), "status.remembrance_only")
    sc.cast_vote(conn, r1, V1, sid, 0, now=T0)
    before = balance(a)
    sc.run_round(conn, ROUND1 + dt.timedelta(days=10))
    check("remembrance deleted at the round, no Qoins", conn.execute("SELECT COUNT(*) FROM status_posts WHERE id = ?",
                                                                    (sid,)).fetchone()[0] == 0 and balance(a) == before)


def fresh_place(n):
    """A new tehsil with n villages, so each scenario has its own cohort."""
    tid = f"ES.OR.Q{n}"
    t = {"id": tid, "name": f"Test tehsil {n}"}
    out = []
    for i in range(1, 4):
        loc = village(f"{tid}.{i}", f"Village {n}.{i}", t)
        conn.execute("INSERT OR REPLACE INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)",
                     (loc["village"]["id"], tid, loc["village"]["name"]))
        out.append(loc)
    conn.commit()
    return out


def test_round_ladder():
    print("Daily round: Top-5 climb, Freeze, removal, Qoins")
    v1, v2, _v3 = fresh_place(1)
    voters = [member(v1) for _ in range(12)]
    authors = [member(v1) for _ in range(8)]
    sids = []
    for i, a in enumerate(authors):
        sids.append(sc.post_status(conn, a, v1, f"Status {i}", now=T0 + dt.timedelta(minutes=i)))
    # scores: 8, 7, 6, 5, 4, 3, 0, -2 ; status 5 (score 3) has 3 votes, status 4 has 4 votes
    plan = [8, 7, 6, 5, 4, 3, 0, -2]
    for sid, score in zip(sids, plan):
        ups = max(score, 0)
        for j in range(ups):
            sc.cast_vote(conn, voters[j], v1, sid, 1, now=T0 + dt.timedelta(hours=2))
        if score == 0:
            sc.open_status(conn, voters[0], v1, sid, now=T0 + dt.timedelta(hours=2))   # looked, did not vote
        if score < 0:
            for j in range(2):
                sc.cast_vote(conn, voters[j], v1, sid, -1, now=T0 + dt.timedelta(hours=2))
    before = [balance(a) for a in authors]
    summary = sc.run_round(conn, ROUND1)
    check("round summary counts", summary["top5"] >= 5 and summary["removed"] >= 2)
    out = {sid: conn.execute("SELECT outcome, rank, score FROM status_rounds WHERE status_id = ? AND level = 'village'",
                             (sid,)).fetchone() for sid in sids}
    check("top five are Top-5 with ranks 1-5", [out[s]["outcome"] for s in sids[:5]] == ["top5"] * 5
          and [out[s]["rank"] for s in sids[:5]] == [1, 2, 3, 4, 5])
    check("6th (positive) is frozen", out[sids[5]]["outcome"] == "frozen")
    check("score 0 and -2 are deleted", out[sids[6]] is None and out[sids[7]] is None and
          conn.execute("SELECT COUNT(*) FROM status_posts WHERE id IN (?, ?)", (sids[6], sids[7])).fetchone()[0] == 0)
    gained = [balance(a) - b for a, b in zip(authors, before)]
    check(f"Qoins 6,5,4,3,2 then band 1, then 0 (got {gained})", gained == [6, 5, 4, 3, 2, 1, 0, 0])
    teh = conn.execute("SELECT * FROM status_rounds WHERE status_id = ? AND level = 'tehsil'", (sids[0],)).fetchone()
    check("Top-5 opened at tehsil from the round time, score 0", teh and teh["state"] == "open" and teh["opens_at"] == sc._iso(ROUND1)
          and teh["closes_at"] == sc._iso(ROUND1 + dt.timedelta(days=1)) and teh["score"] is None)
    raises("a status that climbed to the tehsil cannot be deleted",
           lambda: sc.delete_own(conn, authors[0], sids[0], now=ROUND1 + dt.timedelta(hours=1)), "status.delete_closed")
    raises("nor edited", lambda: sc.edit_status(conn, authors[0], sids[0], text="x", now=ROUND1 + dt.timedelta(hours=1)),
           "status.edit_closed")
    check("frozen status has a one-year purge date", conn.execute("SELECT purge_after FROM status_posts WHERE id = ?",
                                                                  (sids[5],)).fetchone()[0] == sc._iso(ROUND1 + dt.timedelta(days=365)))
    again = sc.run_round(conn, ROUND1 + dt.timedelta(minutes=5))
    check("second run the same morning pays and ranks nothing", again["ranked"] == 0 and
          [balance(a) - b for a, b in zip(authors, before)] == gained)
    mints = conn.execute("SELECT COUNT(*) FROM mint_log WHERE reason LIKE 'status:village:%'").fetchone()[0]
    check("one mint_log row per paid Village round so far", mints >= 6)
    # Tehsil: residents of the whole tehsil vote, family cannot
    tv = [member(v2) for _ in range(4)]
    for j, sid in enumerate(sids[:5]):
        for k in range(4 if j == 0 else (1 if j < 4 else 0)):
            sc.cast_vote(conn, tv[k], v2, sid, 1 if j < 4 else -1, now=ROUND1 + dt.timedelta(hours=1))
    raises("a resident of another tehsil cannot vote at this tehsil",
           lambda: sc.cast_vote(conn, member(V3), V3, sids[0], 1, now=ROUND1 + dt.timedelta(hours=1)), "status.not_allowed")
    r2 = ROUND1 + dt.timedelta(days=1)
    sc.run_round(conn, r2)
    t0 = conn.execute("SELECT outcome FROM status_rounds WHERE status_id = ? AND level = 'tehsil'", (sids[0],)).fetchone()
    check("4 votes, score 4: Top-5 at tehsil, climbs to district", t0["outcome"] == "top5" and
          conn.execute("SELECT 1 FROM status_rounds WHERE status_id = ? AND level = 'district'", (sids[0],)).fetchone())
    t1 = conn.execute("SELECT outcome FROM status_rounds WHERE status_id = ? AND level = 'tehsil'", (sids[1],)).fetchone()
    check("1 vote only: positive but under 3 votes, frozen not climbing (decision 6)", t1["outcome"] == "frozen")
    t4 = conn.execute("SELECT outcome FROM status_rounds WHERE status_id = ? AND level = 'tehsil'", (sids[4],)).fetchone()
    vill4 = conn.execute("SELECT outcome FROM status_rounds WHERE status_id = ? AND level = 'village'", (sids[4],)).fetchone()
    check("score 0 at tehsil ends the run, keeps the Village Top-5 record (decision 7)",
          t4["outcome"] == "ended" and vill4["outcome"] == "top5")
    hist = sc.user_history(conn, authors[0], now=r2)
    lv = {x["level"]: x for x in hist["levels"]}
    check("history: reached village, tehsil, district; Top-5 village + tehsil", lv["village"]["reached"] == 1 and
          lv["tehsil"]["reached"] == 1 and lv["district"]["reached"] == 1 and lv["village"]["top5"] == 1 and lv["tehsil"]["top5"] == 1)
    check("history keeps Qoins from Status", hist["qoins"] == 6 + 12)
    check("history has numbers only, no status text", "Status 0" not in json.dumps(hist))
    # The year in the Freeze archive
    fz = sc.freeze_view(conn, authors[5], v1, "village", now=r2)
    check("Freeze archive lists Top-5 and frozen with tags", {s["id"] for s in fz["statuses"]} >= set(sids[:6]) and
          any(s["round"]["top5"] for s in fz["statuses"]))
    raises("a non-resident cannot open a village Freeze archive",
           lambda: sc.freeze_view(conn, member(V3), V3, "village", v1["village"]["id"], now=r2), "status.not_allowed")
    later = r2 + dt.timedelta(days=400)
    sc.run_round(conn, later)
    n = sc.purge_due(conn, later)
    n += sc.purge_due(conn, later + dt.timedelta(days=400))  # the one that ended at district later
    check("after a year frozen statuses are deleted", n >= 1 and conn.execute(
        "SELECT COUNT(*) FROM status_posts WHERE id IN (%s)" % ",".join("?" * 6), sids[:6]).fetchone()[0] == 0)
    c = sc.place_counts(conn, "village", v1["village"]["id"])
    check("counts kept after the purge", c["frozen_now"] == 0 and any(d.get("purged") for d in c["years"].values()))


def test_village_cap():
    print("Village ceiling of 40 Qoins a day")
    v1, _v2, _v3 = fresh_place(2)
    voters = [member(v1) for _ in range(3)]
    authors = [member(v1) for _ in range(45)]
    for i, a in enumerate(authors):
        sid = sc.post_status(conn, a, v1, f"S{i}", now=T0)
        for v in voters:
            sc.cast_vote(conn, v, v1, sid, 1, now=T0 + dt.timedelta(hours=1))
    sc.run_round(conn, ROUND1)
    paid = conn.execute("SELECT SUM(qoins) FROM status_rewards WHERE location_id = ?", (v1["village"]["id"],)).fetchone()[0]
    top = conn.execute("SELECT SUM(qoins) FROM status_rewards WHERE location_id = ? AND rule LIKE 'top5:%'",
                       (v1["village"]["id"],)).fetchone()[0]
    check(f"total paid is exactly the cap (got {paid})", paid == 40)
    check("Top-5 paid in full (20)", top == 20)
    settings_core.set_value(conn, "status.village_daily_cap", 60, 40, changed_by=1)
    check("Founder setting changes the cap, logged", rw.config(conn)["status.village_daily_cap"] == 60 and
          settings_core.history(conn, "status.")[0]["new_json"] == "60")
    raises("setting refuses a wrong shape", lambda: settings_core.set_value(conn, "status.village_daily_cap", "lots", 40, 1))
    settings_core.reset(conn, "status.village_daily_cap", 1)


def tree(people, claimed_hours=200):
    """people: dict name -> user_id. Builds Father+Mother with children Author, Sibling."""
    when = (T0 - dt.timedelta(hours=claimed_hours)).isoformat(timespec="seconds")
    N = {}
    for name, uid in people.items():
        N[name] = conn.execute(
            "INSERT INTO family_nodes (claimed_user_id, created_by_user_id, display_name, gender, status, created_at, claimed_at) "
            "VALUES (?, ?, ?, ?, 'claimed', ?, ?)",
            (uid, people["Author"], name, "male" if name in ("Father", "Author") else "female", when, when)).lastrowid
    g = conn.execute("INSERT INTO family_groups (name, created_by_user_id, kind, husband_node_id, wife_node_id, marriage_status, created_at) "
                     "VALUES ('T', ?, 'unit', ?, ?, 'active', ?)", (people["Author"], N["Father"], N["Mother"], when)).lastrowid
    for i, name in enumerate(("Father", "Mother", "Author", "Sister")):
        conn.execute("INSERT INTO family_group_nodes (group_id, node_id, added_by_user_id, added_at) VALUES (?, ?, ?, ?)",
                     (g, N[name], people["Author"], f"2026-01-01T00:00:0{i}+00:00"))
    for name in ("Father", "Author"):
        conn.execute("UPDATE users SET gender = 'male' WHERE id = ?", (people[name],))
    conn.commit()
    return N


def test_family():
    print("Family votes (decisions 3 and 5)")
    v1, v2, _ = fresh_place(3)
    people = {"Author": member(v1), "Father": member(v2), "Mother": member(V3), "Sister": member(v1)}
    tree(people)
    stranger = member(v2)
    sid = sc.post_status(conn, people["Author"], v1, "Happy birthday Maa", now=T0)
    fam = sc.family_list(conn, people["Father"], now=T0)
    check("father in another village sees it in Family Status", [s["id"] for s in fam] == [sid] and fam[0]["role"] == "family"
          and fam[0]["relation"] == "Son")   # what the author is to the viewer, from the viewer's own walk
    check("stranger sees nothing", sc.family_list(conn, stranger, now=T0) == [])
    sc.cast_vote(conn, people["Father"], v2, sid, 1, now=T0 + dt.timedelta(hours=1))
    sc.cast_vote(conn, people["Mother"], V3, sid, 1, now=T0 + dt.timedelta(hours=1))
    sc.cast_vote(conn, people["Sister"], v1, sid, 1, now=T0 + dt.timedelta(hours=1))
    types = dict(conn.execute("SELECT voter_id, voter_type FROM status_votes v JOIN status_rounds r ON r.id = v.round_id "
                              "WHERE r.status_id = ?", (sid,)).fetchall())
    check("sister who lives in the village counts once, as a resident", types[people["Sister"]] == "resident"
          and types[people["Father"]] == "family")
    raises("stranger cannot vote", lambda: sc.cast_vote(conn, stranger, v2, sid, 1, now=T0), "status.not_allowed")
    sc.run_round(conn, ROUND1)
    r = conn.execute("SELECT score, family_up_n, outcome FROM status_rounds WHERE status_id = ? AND level = 'village'",
                     (sid,)).fetchone()
    check("Village score = residents + family", r["score"] == 3 and r["family_up_n"] == 2 and r["outcome"] == "top5")
    raises("family cannot vote at tehsil (Father lives in the same tehsil but votes as resident only if resident)",
           lambda: sc.cast_vote(conn, people["Mother"], V3, sid, 1, now=ROUND1 + dt.timedelta(hours=1)), "status.not_allowed")
    # 72-hour link age and one-sided links
    v4 = fresh_place(4)[0]
    p2 = {"Author": member(v4), "Father": member(V3), "Mother": member(V3), "Sister": member(V3)}
    tree(p2, claimed_hours=10)
    sid2 = sc.post_status(conn, p2["Author"], v4, "New link", now=T0)
    raises("link younger than 72 hours refused", lambda: sc.cast_vote(conn, p2["Father"], V3, sid2, 1, now=T0),
           "status.family_not_confirmed")
    v5 = fresh_place(5)[0]
    p3 = {"Author": member(v5), "Father": member(V3), "Mother": member(V3), "Sister": member(V3)}
    tree(p3)
    import minor_core
    minor_core.ensure_tables(conn)
    conn.execute("INSERT INTO family_unilateral_links (target_user_id, acted_by_user_id, created_at) VALUES (?, ?, '2026-01-01')",
                 (p3["Father"], p3["Author"]))
    conn.commit()
    sid3 = sc.post_status(conn, p3["Author"], v5, "Linked by me", now=T0)
    raises("someone the author linked into the tree alone cannot vote", lambda: sc.cast_vote(conn, p3["Father"], V3, sid3, 1, now=T0),
           "status.family_not_confirmed")
    settings_core.set_value(conn, "status.family_vote_cap", 1, 25, changed_by=1)
    sid3b = sid3
    sc.cast_vote(conn, p3["Mother"], V3, sid3b, 1, now=T0)
    raises("family vote cap", lambda: sc.cast_vote(conn, p3["Sister"], V3, sid3b, 1, now=T0), "status.family_cap")
    settings_core.reset(conn, "status.family_vote_cap", 1)


def test_demo_and_privacy():
    print("Demo statuses and the <5 rule")
    d1, d2 = member(V2, demo=True), member(V2, demo=True)
    real = member(V2)
    sid = sc.post_status(conn, d1, V2, "demo", now=T0)
    check("real member does not see a demo status", all(s["id"] != sid for s in sc.list_for_level(conn, real, V2, "village", now=T0)["statuses"]))
    for v in (d2, member(V2, demo=True), member(V2, demo=True)):
        sc.cast_vote(conn, v, V2, sid, 1, now=T0)
    before = balance(d1)
    sc.run_round(conn, ROUND1 + dt.timedelta(days=30))
    rew = conn.execute("SELECT qoins, minted FROM status_rewards WHERE status_id = ?", (sid,)).fetchone()
    check("demo reward worked out but never minted", rew and rew["minted"] == 0 and balance(d1) == before)
    c = sc.place_counts(conn, "village", "ES.OR.D.1.9")
    check("an empty place shows 0s", c["frozen_now"] == 0)


def test_api():
    print("API: hidden score and error codes")
    client = appmod.app.test_client()
    now = dt.datetime.now(dt.timezone.utc)
    a, r = member(base=now), member(base=now)
    with client.session_transaction() as s:
        s["user_id"] = r
    sid = sc.post_status(conn, a, V1, "API check", now=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1))
    res = client.get(f"/api/status/{sid}")
    check("GET status 200 and no score", res.status_code == 200 and "score" not in res.get_json()["round"])
    res = client.post(f"/api/status/{sid}/vote", json={"value": 1})
    check("vote 200", res.status_code == 200 and res.get_json()["my_vote"] == 1)
    res = client.post(f"/api/status/{sid}/vote", json={"value": -1})
    check("second vote 403 status.already_voted", res.status_code == 403 and res.get_json()["error_code"] == "status.already_voted")
    res = client.get("/api/status/level/village")
    check("level list 200", res.status_code == 200 and any(s["id"] == sid for s in res.get_json()["statuses"]))
    check("history 200", client.get("/api/status/history").status_code == 200)
    check("freeze 200", client.get("/api/status/freeze/village").status_code == 200)
    res = client.get("/api/status/stats/village/" + V1["village"]["id"])
    j = res.get_json() or {}
    check("statistics numbers 200, numbers only", res.status_code == 200 and "open_now" in j and "statuses" not in j
          and "API check" not in res.get_data(as_text=True))
    check("statistics unknown level 404", client.get("/api/status/stats/moon/X").status_code == 404)

def test_edit_and_delete_windows():
    print("Edit for 1 hour, delete only during the village 24 hours (owner 29 Dec 2026)")
    a, voter, other = member(), member(), member()
    sid = sc.post_status(conn, a, V1, "first words", now=T0)
    sc.cast_vote(conn, voter, V1, sid, 1, now=T0 + dt.timedelta(minutes=10))
    sc.edit_status(conn, a, sid, text="better words", now=T0 + dt.timedelta(minutes=59))
    row = conn.execute("SELECT text, edited_at, edit_count FROM status_posts WHERE id = ?", (sid,)).fetchone()
    check("author edits inside the hour", row["text"] == "better words" and row["edited_at"] and row["edit_count"] == 1)
    check("the vote given before the edit stays", conn.execute(
        "SELECT value FROM status_votes v JOIN status_rounds r ON r.id = v.round_id WHERE r.status_id = ? AND v.voter_id = ?",
        (sid, voter)).fetchone()[0] == 1)
    raises("someone else cannot edit", lambda: sc.edit_status(conn, other, sid, text="x", now=T0 + dt.timedelta(minutes=5)))
    raises("edit after 1 hour refused", lambda: sc.edit_status(conn, a, sid, text="late", now=T0 + dt.timedelta(minutes=61)),
           "status.edit_closed")
    raises("edit cannot empty the status", lambda: sc.edit_status(conn, a, sid, text=" ", now=T0 + dt.timedelta(minutes=30)),
           "status.empty")
    st = sc.status_json(conn, a, conn.execute("SELECT * FROM status_posts WHERE id = ?", (sid,)).fetchone(),
                        conn.execute("SELECT * FROM status_rounds WHERE status_id = ?", (sid,)).fetchone(), "author",
                        T0 + dt.timedelta(hours=3))
    check("after the hour: shown as edited, no Edit, Delete still offered", st["edited"] and not st["can_edit"] and st["can_delete"])
    sc.delete_own(conn, a, sid, now=T0 + dt.timedelta(hours=23, minutes=50))
    check("author deletes late in the 24 hours", conn.execute("SELECT COUNT(*) FROM status_posts WHERE id = ?", (sid,)).fetchone()[0] == 0)
    b = member()
    sid2 = sc.post_status(conn, b, V1, "kept", now=T0)
    raises("no delete after the village 24 hours", lambda: sc.delete_own(conn, b, sid2, now=T0 + dt.timedelta(hours=24, minutes=1)),
           "status.delete_closed")


def test_outside_viewers_never_see_statuses():
    print("Viewers of another place see its board and statistics, never its statuses (owner 29 Dec 2026)")
    import types
    stub = types.ModuleType("location_access_core")
    stub.can_view_board = lambda *a, **k: True     # even a paid subscription to the place opens nothing here
    sys.modules["location_access_core"] = stub
    try:
        a, outsider = member(V1), member(V3)
        sid = sc.post_status(conn, a, V1, "Only for Chandanpur", now=T0 - dt.timedelta(days=3))
        raises("outsider cannot open a live status", lambda: sc.open_status(conn, outsider, V3, sid, now=T0 - dt.timedelta(days=3, hours=-1)),
               "status.not_allowed")
        check("outsider cannot load its pictures", not sc.can_see(conn, outsider, V3, sid, now=T0 - dt.timedelta(days=3, hours=-1)))
        raises("outsider cannot open the village Freeze archive",
               lambda: sc.freeze_view(conn, outsider, V3, "village", V1["village"]["id"], now=T0), "status.not_allowed")
        raises("outsider cannot open the tehsil Freeze archive",
               lambda: sc.freeze_view(conn, outsider, V3, "tehsil", V1["tehsil"]["id"], now=T0), "status.not_allowed")
        check("the level list shows only the viewer's own place",
              all(x["id"] != sid for x in sc.list_for_level(conn, outsider, V3, "village", now=T0 - dt.timedelta(days=3, hours=-1))["statuses"]))
    finally:
        sys.modules.pop("location_access_core", None)


def test_reports_hide_and_staff():
    print("Reports: 3 members hide a status; a Mentor restores or removes it")
    import safety_core
    now = dt.datetime.now(dt.timezone.utc)
    a = member(base=now)
    rs = [member(base=now) for _ in range(4)]
    staff = member(base=now)
    sid = sc.post_status(conn, a, V1, "Reported status", now=now - dt.timedelta(minutes=2))
    yes = lambda *_a, **_k: True
    for r in rs[:2]:
        safety_core.report(conn, r, "status", sid, "spam", can_see_status=yes)
    st = conn.execute("SELECT state FROM status_posts WHERE id = ?", (sid,)).fetchone()["state"]
    check("two reports do not hide it", st == "live")
    again = safety_core.report(conn, rs[0], "status", sid, "spam", can_see_status=yes)
    check("the same member reporting again counts once", again["already"] and
          conn.execute("SELECT state FROM status_posts WHERE id = ?", (sid,)).fetchone()["state"] == "live")
    safety_core.report(conn, rs[2], "status", sid, "spam", can_see_status=yes)
    st = conn.execute("SELECT state, hidden_reason FROM status_posts WHERE id = ?", (sid,)).fetchone()
    check("three members' reports hide it", st["state"] == "hidden" and st["hidden_reason"] == "reports")
    check("hidden from other members", all(x["id"] != sid for x in sc.list_for_level(conn, rs[3], V1, "village", now=now)["statuses"]))
    check("its author still sees it", any(x["id"] == sid for x in sc.list_for_level(conn, a, V1, "village", now=now)["statuses"]))
    sc.staff_restore(conn, sid, staff, "nothing wrong")
    check("a Mentor restores it", conn.execute("SELECT state FROM status_posts WHERE id = ?", (sid,)).fetchone()["state"] == "live")
    check("restore is in the staff log", conn.execute(
        "SELECT COUNT(*) FROM staff_actions WHERE action = 'status_restore' AND CAST(target_id AS TEXT) = ?", (str(sid),)).fetchone()[0] == 1)
    sc.staff_hide(conn, sid, staff, "rule break")
    gone = conn.execute("SELECT state FROM status_posts WHERE id = ?", (sid,)).fetchone()
    check("a Mentor removes it", gone is None or gone["state"] not in ("live", "hidden"))
    raises("a removed status cannot be voted on", lambda: sc.cast_vote(conn, rs[3], V1, sid, 1, now=now))


def test_settings_founder_only():
    print("Status settings: Founder only")
    client = appmod.app.test_client()
    m = member(base=dt.datetime.now(dt.timezone.utc))
    with client.session_transaction() as s:
        s["user_id"] = m
    check("a member gets no settings", client.get("/api/office/status/settings").status_code in (401, 403))
    check("a member cannot change one", client.post("/api/office/status/settings",
          json={"key": "status.edit_minutes", "value": 5}).status_code in (401, 403))


for t in (test_amounts, test_post_rules, test_votes_and_hidden_score, test_remembrance, test_round_ladder,
          test_village_cap, test_family, test_demo_and_privacy, test_api, test_edit_and_delete_windows,
          test_outside_viewers_never_see_statuses, test_reports_hide_and_staff, test_settings_founder_only):
    t()

conn.close()
os.remove(_DB_PATH)
if os.path.exists(_DB_PATH + ".status_media.db"):
    os.remove(_DB_PATH + ".status_media.db")
print()
if FAILS:
    print(f"FAILED {len(FAILS)}:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("All status checks passed.")
