"""Reading other places' Boards, watching for Qoins and the Community Rating (owner, 28 Dec 2026).

Covers location_access_core (heritage, viewing levels, watching) and location_rating_core through
the real routes: /api/explore, /api/watch, /api/watch/mine and /api/places/<id>/rating.

Standalone script like the other tests here. Run with: python3 tests/test_location_watch.py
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
import board_core  # noqa: E402
import db as dbmod  # noqa: E402
import location_access_core as lac  # noqa: E402
import location_rating_core as lrc  # noqa: E402
import search_core  # noqa: E402
import wallet_core  # noqa: E402

VILLAGES = [
    ("SS.KL.C.1.1", "SS.KL.C.1", "Kadavanthra"),
    ("NS.HP.4.B.1", "NS.HP.4.B", "Shimla Ward 1"),
    ("NS.PB.1.1.1", "NS.PB.1.1", "Punjab Village"),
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

ASIA = {"id": "O_AS", "name": "Asia"}
INDIA = {"id": "O_AS_IND", "name": "India"}
KOCHI = {
    "continent": ASIA, "country": INDIA, "zone": {"id": "IND/SS", "name": "South India State"},
    "state": {"id": "SS.KL", "name": "Kerala"}, "district": {"id": "SS.KL.C", "name": "Ernakulam"},
    "tehsil": {"id": "SS.KL.C.1", "name": "Kochi"}, "village": {"id": "SS.KL.C.1.1", "name": "Kadavanthra"},
}
SHIMLA = {
    "continent": ASIA, "country": INDIA, "zone": {"id": "IND/NS", "name": "North India State"},
    "state": {"id": "NS.HP", "name": "Himachal Pradesh"}, "district": {"id": "NS.HP.4", "name": "Shimla"},
    "tehsil": {"id": "NS.HP.4.B", "name": "Shimla"}, "village": {"id": "NS.HP.4.B.1", "name": "Shimla Ward 1"},
}
PUNJAB_BIRTH = {"continent": ASIA, "country": INDIA, "zone": {"id": "IND/NS", "name": "North India State"},
                "state": {"id": "NS.PB", "name": "Punjab"}}
ODISHA_BIRTH = {"continent": ASIA, "country": INDIA, "zone": {"id": "IND/ES", "name": "East India"},
                "state": {"id": "ES.OR", "name": "Odisha"}}
UK = {"continent": {"id": "O_EU", "name": "Europe"}, "country": {"id": "O_EU_GBR", "name": "United Kingdom"}}
_n = [0]


def register(prefix, present, birth=None, gender="female", dob="1990-06-15"):
    _n[0] += 1
    res = client.post("/api/auth/register", json={
        "name": f"{prefix} {_n[0]}", "gender": gender, "dob": dob, "tob": "06:00",
        "language": "English", "email": "", "phone": "", "pin": "12345",
        "birth_location": birth or {k: present[k] for k in ("continent", "country", "zone", "state") if k in present},
        "present_location": present, "assisted": False,
    })
    if res.status_code != 201:
        sys.exit(f"REGISTER FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")
    return res.get_json()


def login(reg):
    client.get("/logout")
    res = client.post("/login", json={"private_id": reg["private_code"], "pin": "12345"})
    if res.status_code != 200:
        sys.exit(f"LOGIN FAILED: {res.status_code} {res.get_data(as_text=True)[:500]}")


def raw(sql, params=()):
    conn = dbmod.get_db()
    row = conn.execute(sql, params).fetchone()
    conn.close()
    return row


def raw_exec(sql, params=()):
    conn = dbmod.get_db()
    cur = conn.execute(sql, params)
    conn.commit()
    conn.close()
    return cur.lastrowid


def uid(reg):
    return raw("SELECT id FROM users WHERE private_id_9digit = ?", (reg["private_code"],))[0]


def give_qoins(reg, n):
    conn = dbmod.get_db()
    wallet_core.mint_qoins(conn, "user", str(uid(reg)), n, "test grant")
    conn.commit()
    conn.close()


def balance(owner_type, owner_id):
    conn = dbmod.get_db()
    b = wallet_core.wallet_balance(conn, owner_type, owner_id)
    conn.close()
    return b


def age_account(reg, days=10):
    raw_exec("UPDATE users SET created_at = ? WHERE id = ?",
             ((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S"), uid(reg)))


def explore(location_id):
    res = client.get("/api/explore/" + location_id)
    return res.status_code, res.get_json()


def watch(location_id, days, key=None):
    res = client.post("/api/watch", json={"location_id": location_id, "days": days, "idem_key": key})
    return res.status_code, res.get_json()


def rate(location_id, stars):
    res = client.post(f"/api/places/{location_id}/rating", json={"stars": stars})
    return res.status_code, res.get_json()


def add_post(author_id, level, group_id, content):
    now = dt.datetime.now(dt.timezone.utc)
    return raw_exec(
        """INSERT INTO board_posts (author_id, level, group_id, group_name, content, status, score,
               voting_start, voting_end, chain_json, created_at, post_kind, is_test, is_demo_post)
           VALUES (?, ?, ?, ?, ?, 'active', 0, ?, ?, '[]', ?, 'member', 0, 0)""",
        (author_id, level, group_id, group_id, content, now.isoformat(), (now + dt.timedelta(days=3)).isoformat(), now.isoformat()))


kerala = register("Kerala", KOCHI, birth=PUNJAB_BIRTH)          # lives in Kochi, born in Punjab
shimla = register("Shimla", SHIMLA)                             # lives in Shimla
londoner = register("London", UK, birth=PUNJAB_BIRTH)           # Global Account, born in Punjab
mother = register("Mother", KOCHI, birth=ODISHA_BIRTH, gender="female", dob="1960-01-01")
kid = register("Kid", KOCHI, dob=str(dt.date.today().replace(year=dt.date.today().year - 15)))
for r in (kerala, shimla, londoner, mother, kid):
    age_account(r)

conn = dbmod.get_db()
board_core.ensure_tables(conn)
board_core.ensure_sub_tables(conn)
conn.close()
p_dist = add_post(uid(shimla), "district", "NS.HP.4", "Shimla district water plan")
add_post(uid(shimla), "village", "NS.HP.4.B.1", "Ward 1 street lights")

print("Statistics stay open; the Board is locked for a stranger")
login(kerala)
status, d = explore("NS.HP.4")
check("Shimla District opens", status == 200 and d["place"]["level"] == "district")
check("board is withheld", d["board"] is None and d["access"]["mode"] == "none")
check("statistics still there", "total_humans" in d["stats"])
check("locked block counts this week's posts, rounded", d["locked"]["posts_week"] == "<5")
check("prices 10 / 20 / 50", [(p["days"], p["qoins"]) for p in d["access"]["plans"]["plans"]] == [(1, 10), (7, 20), (30, 50)])
check("header members rounded", d["summary"]["members"] == "<5")
check("no post text anywhere in the answer", "water plan" not in str(d))

print("Tehsil and Village are closed to every outsider")
status, d = explore("NS.HP.4.B")
check("tehsil: no board, closed", d["board"] is None and d["access"]["closed"] == "closed_level" and d["access"]["plans"] is None)
status, d = explore("NS.HP.4.B.1")
check("village: no board, closed", d["board"] is None and d["access"]["closed"] == "closed_level")
check("village watch refused", watch("NS.HP.4.B.1", 7)[1].get("error_code") == "watch.err.closed_level")
check("tehsil watch refused", watch("NS.HP.4.B", 7)[1].get("error_code") == "watch.err.closed_level")
check("village rating refused", rate("NS.HP.4.B.1", 5)[0] == 400)

print("Own village still fully readable")
status, d = explore("SS.KL.C.1.1")
check("own village: resident with board", d["access"]["mode"] == "resident" and d["board"] is not None)

print("Birthplace is not free (owner, 29 Dec 2026): born in Punjab, living in Kerala")
status, d = explore("NS.PB")
check("Punjab State board locked, own-country prices", d["access"]["mode"] == "none" and d["board"] is None
      and [(p["days"], p["qoins"]) for p in d["access"]["plans"]["plans"]] == [(1, 10), (7, 20), (30, 50)])
status, d = explore("IND/NS")
check("North India zone locked too", d["access"]["mode"] == "none" and d["board"] is None)
status, d = explore("NS.PB.1")
check("a Punjab district is not heritage", d["access"]["mode"] == "none")

print("Watching for Qoins (owner, 29 Dec 2026: 10 / 20 / 50 Qoins, one place at a time)")
check("not enough Qoins", watch("NS.HP.4", 7)[1].get("error_code") == "watch.err.qoins")
give_qoins(kerala, 100)
before_user, before_place = balance("user", str(uid(kerala))), balance("district", "NS.HP.4")
status, w = watch("NS.HP.4", 7, key="k1")
check("watch bought for 20", status == 201 and w["qoins"] == 20)
check("member paid 20", balance("user", str(uid(kerala))) == before_user - 20)
check("Shimla's wallet got 20", balance("district", "NS.HP.4") == before_place + 20)
status, w2 = watch("NS.HP.4", 7, key="k1")
check("double tap pays once", balance("user", str(uid(kerala))) == before_user - 20)
check("the place's wallet history names no member",
      raw("""SELECT related_user_id FROM wallet_transactions wt JOIN wallets w ON w.id = wt.wallet_id
             WHERE w.owner_type = 'district' AND w.owner_id = 'NS.HP.4' ORDER BY wt.id DESC LIMIT 1""")[0] is None)
status, d = explore("NS.HP.4")
check("board now readable, read only", d["access"]["mode"] == "watch" and d["board"] and d["board"]["readonly"])
check("no plans offered while watching", d["access"]["plans"] is None)
check("post visible", any(p["content"] == "Shimla district water plan" for p in d["board"]["posts"]))
check("still no vote", all(not p["can_vote"] for p in d["board"]["posts"]))
res = client.post("/api/board/vote", json={"post_id": p_dist, "value": 1})
check("vote refused server-side", res.status_code == 403)
check("the same place cannot be bought again before the end",
      watch("NS.HP.4", 7, key="k2")[1].get("error_code") == "watch.err.one_at_a_time")
check("another place cannot be bought while one runs",
      watch("NS.HP", 1, "a")[1].get("error_code") == "watch.err.one_at_a_time")
status, d = explore("NS.HP")
check("another place shows its plans as busy, naming the running watch",
      d["access"]["plans"] is not None and d["access"]["busy"]["id"] == "NS.HP.4" and d["access"]["busy"]["name"] == "Shimla")
check("the birthplace waits like any place", watch("NS.PB", 1)[1].get("error_code") == "watch.err.one_at_a_time")
check("own place cannot be bought", watch("SS.KL", 1)[1].get("error_code") == "watch.err.resident")
mine = client.get("/api/watch/mine").get_json()
check("my watches lists the one place with its name", len(mine["watching"]) == 1 and mine["watching"][0]["name"] == "Shimla"
      and mine["max_places"] == 1)
check("no free birthplace list any more", mine["heritage"] == [])
check("abroad: a Nepal district is refused", watch("NP.KO.1", 1)[1].get("error_code") == "watch.err.abroad_district")
check("no rating while the watch runs (owner, 29 Dec 2026)", rate("NS.HP.4", 5)[1].get("error_code") == "rating.err.watching")
# Owner, 29 Dec 2026: a subscription opens only the one place bought, never the levels above or below it.
_, d = explore("NS.HP")
check("subscribing to Shimla does not open Himachal Pradesh above it", d["board"] is None and d["access"]["mode"] == "none")
_, d = explore("NS.HP.4.B")
check("nor a tehsil below it", d["board"] is None)
w0 = client.get("/api/watch/mine").get_json()["watching"][0]
check("the side list gets the plan, start and end", w0["days"] == 7 and w0["qoins"] == 20 and w0["starts_at"] < w0["ends_at"])


def end_watches(reg):
    raw_exec("UPDATE location_watch SET ends_at = ? WHERE user_id = ? AND ends_at > ?",
             ((dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat(timespec="seconds"), uid(reg),
              dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")))


print("After a watch ends: rating (and Perception) first, then the next watch")
end_watches(kerala)
status, d = explore("NS.HP.4")
check("after the end the Board locks again", d["board"] is None and d["access"]["mode"] == "none" and d["access"]["busy"] is None)
check("the ended place says it may be rated now", d["access"]["ended"] and d["rating"]["me"]["can_rate"])
fb = d["access"]["feedback"]
check("the rating is owed for Shimla (a district has no Perception)",
      fb and fb["id"] == "NS.HP.4" and fb["needs_rating"] and not fb["needs_perception"])
check("no new watch until it is rated", watch("ES.OR", 1, "b")[1].get("error_code") == "watch.err.feedback_needed")
check("the dashboard list carries what is owed", client.get("/api/watch/mine").get_json()["feedback"]["id"] == "NS.HP.4")
status, r = rate("NS.HP.4", 5)
check("watcher rates Shimla after the end", status == 200 and r["me"]["my_stars"] == 5 and r["feedback"] is None)
status, w = watch("ES.OR", 1, "b")
check("then a new place can be bought, 1 day for 10", status == 201 and w["qoins"] == 10)
end_watches(kerala)
check("Odisha must be rated too", watch("NS.HP.4", 30, "c")[1].get("error_code") == "watch.err.feedback_needed")
check("rate Odisha", rate("ES.OR", 3)[0] == 200)

import perception_core  # noqa: E402
if perception_core.current_window()["status"] == "voting":
    print("Perception is owed too where the place has it (window open)")
    status, w = watch("IND/ES", 1, "z1")
    check("East India zone watched", status == 201)
    end_watches(kerala)
    fb = client.get("/api/watch/mine").get_json()["feedback"]
    check("zone: rating and Perception both owed", fb and fb["needs_rating"] and fb["needs_perception"])
    rate("IND/ES", 4)
    check("rating alone is not enough", watch("NS.HP.4", 30, "c")[1].get("error_code") == "watch.err.feedback_needed")
    res = client.post("/api/perception/zone/IND/ES/vote", json={"vote": "pro"})
    check("Perception vote accepted", res.status_code == 200)
else:
    print("(Perception window closed today: nothing owed for it)")
status, w = watch("NS.HP.4", 30, "c")
check("30 days for 50, Shimla again", status == 201 and w["qoins"] == 50)

print("Member living abroad (Global Account, born in Punjab)")
login(londoner)
status, d = explore("O_AS_IND")
check("India: locked, other-country prices because born there", d["board"] is None
      and d["access"]["plans"]["group"] == "abroad" and d["access"]["plans"]["plans"][2]["qoins"] == 100)
status, d = explore("NS.PB")
check("Punjab: locked, can be subscribed", d["board"] is None and d["access"]["plans"] is not None)
status, d = explore("NS.HP")
check("another Indian state from abroad: 20 / 50 / 100",
      d["access"]["plans"]["group"] == "abroad" and [(p["days"], p["qoins"]) for p in d["access"]["plans"]["plans"]] == [(1, 20), (7, 50), (30, 100)])
status, d = explore("NS.HP.4")
check("Indian district closed to a member abroad", d["access"]["closed"] == "abroad_district" and d["access"]["plans"] is None)
give_qoins(londoner, 60)
check("abroad state watch, 7 days costs 50", watch("NS.HP", 7)[1].get("qoins") == 50)

print("Members abroad with no birth link (owner, 29 Dec 2026)")
brit = register("Brit", UK)                                     # lives in and was born in the UK
age_account(brit)
login(brit)
give_qoins(brit, 100)
status, d = explore("NS.PB")
check("India closed to a member with no birth link", d["board"] is None and d["access"]["plans"] is None
      and d["access"]["closed"] == "no_birth_link")
check("and the server refuses the purchase", watch("NS.PB", 1)[1].get("error_code") == "watch.err.no_birth_link")
status, d = explore("NS.PB")
check("statistics stay open", "total_humans" in d["stats"])
login(kerala)
status, d = explore("O_EU_GBR")
check("from India the UK is closed without a birth link", d["access"]["closed"] == "no_birth_link")

print("A parent's birth country")
ukkid = register("UKKid", UK)
age_account(ukkid)
kid_reg = kid
kid = ukkid
login(kid)
conn = dbmod.get_db()
import family_core  # noqa: E402
family_core.ensure_tables(conn)
now = dt.datetime.now(dt.timezone.utc).isoformat()
kid_node = conn.execute("INSERT INTO family_nodes (claimed_user_id, created_by_user_id, display_name, status, created_at) VALUES (?, ?, 'Kid', 'claimed', ?)",
                        (uid(kid), uid(kid), now)).lastrowid
mom_node = conn.execute("INSERT INTO family_nodes (claimed_user_id, created_by_user_id, display_name, gender, status, created_at) VALUES (?, ?, 'Mother', 'female', 'claimed', ?)",
                        (uid(mother), uid(kid), now)).lastrowid
empty_dad = conn.execute("INSERT INTO family_nodes (created_by_user_id, display_name, gender, status, created_at) VALUES (?, 'Dad', 'male', 'empty', ?)",
                         (uid(kid), now)).lastrowid
link = conn.execute("INSERT INTO family_parent_links (parent_node_id, child_node_id, created_by_user_id, created_at) VALUES (?, ?, ?, ?)",
                    (mom_node, kid_node, uid(kid), now)).lastrowid
conn.execute("INSERT INTO family_parent_links (parent_node_id, child_node_id, created_by_user_id, created_at) VALUES (?, ?, ?, ?)",
             (empty_dad, kid_node, uid(kid), now))
conn.commit()
conn.close()
status, d = explore("ES.OR")
check("a link only the child made gives no birth link", d["access"]["closed"] == "no_birth_link")
raw_exec("UPDATE family_parent_links SET created_by_user_id = ? WHERE id = ?", (uid(mother), link))
status, d = explore("ES.OR")
check("a link the mother made lets India be subscribed", d["access"]["plans"] is not None and d["board"] is None)
conn = dbmod.get_db()
_kid_row = conn.execute("SELECT * FROM users WHERE id = ?", (uid(kid),)).fetchone()
check("the birth link names her as mother, the empty father node adds nothing",
      lac.birth_countries(conn, _kid_row) == {"O_EU_GBR": "self", "O_AS_IND": "mother"})
conn.close()
kid = kid_reg
login(kid)
give_qoins(kid, 15)
res = watch("NS.HP.4", 1)
check("under 18: buying needs approval", res[0] == 403 and res[1].get("error_code") == "minor.spend" and res[1].get("purpose") == "watch:NS.HP.4:1")
conn = dbmod.get_db()
conn.execute("INSERT INTO location_watch (user_id, location_id, level, country_id, days, price_group, qoins, starts_at, ends_at, created_at) "
             "VALUES (?, 'NS.HP.4', 'district', 'O_AS_IND', 1, 'home', 10, ?, ?, ?)",
             (uid(kid), now, (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)).isoformat(timespec="seconds"), now))
conn.commit()
conn.close()
check("under 18: an ended watch owes no rating, so buying is never stuck",
      client.get("/api/watch/mine").get_json()["feedback"] is None)
check("under 18: cannot rate", rate("NS.HP.4", 4)[1].get("error_code") == "rating.err.minor")

print("Community Rating")
login(kerala)
check("resident cannot rate own state", rate("SS.KL", 5)[1].get("error_code") == "rating.err.resident")
check("cannot change again within 30 days", rate("ES.OR", 4)[1].get("error_code") == "rating.err.wait")
check("a birthplace is not rated without a subscription", rate("NS.PB", 4)[1].get("error_code") == "rating.err.no_access")
check("no access, no rating", rate("WS.GJ", 3)[1].get("error_code") == "rating.err.no_access")
fresh = register("Fresh", KOCHI, birth=PUNJAB_BIRTH)
login(fresh)
raw_exec("INSERT INTO location_watch (user_id, location_id, level, country_id, days, price_group, qoins, starts_at, ends_at, created_at) "
         "VALUES (?, 'NS.HP.4', 'district', 'O_AS_IND', 1, 'home', 10, ?, ?, ?)",
         (uid(fresh), now, (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)).isoformat(timespec="seconds"), now))
check("new account: an ended watch owes no rating either", client.get("/api/watch/mine").get_json()["feedback"] is None)
check("account under 7 days old cannot rate", rate("NS.HP.4", 4)[1].get("error_code") == "rating.err.new_account")
login(shimla)
status, d = explore("NS.HP.4")
check("resident sees the rating box but cannot rate", d["rating"] is not None and d["rating"]["me"]["can_rate"] is False
      and d["rating"]["me"]["reason"] == "resident")

print("Score formula and the 5-rater rule")
conn = dbmod.get_db()
t = dt.datetime.now(dt.timezone.utc).isoformat()
fakes = []
for i in range(24):
    fakes.append(conn.execute(
        "INSERT INTO users (name, gender, dob, tob, present_location_json, birth_location_json, is_demo, is_removed) "
        "VALUES (?, 'male', '1980-01-01', '06:00', ?, '{}', 0, 0)", (f"R{i}", '{"country": {"id": "O_AS_IND"}}')).lastrowid)
for i, u in enumerate(fakes):
    conn.execute("INSERT INTO location_ratings (location_id, level, user_id, stars, basis, created_at, updated_at) VALUES ('NS.HP.4', 'district', ?, ?, 'watch', ?, ?)",
                 (u, 4 if i < 12 else 5, t, t))
old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=400)).isoformat()
conn.execute("INSERT INTO location_ratings (location_id, level, user_id, stars, basis, created_at, updated_at) VALUES ('NS.HP.4', 'district', ?, 1, 'watch', ?, ?)",
             (uid(londoner), old, old))
conn.commit()
s = lrc.score_for(conn, "NS.HP.4")
conn.close()
# 25 counting ratings: kerala 5 + 12 x 4 + 12 x 5 = 113; (30 + 113) / 35 = 4.09
check("Bayesian score 4.1 from 25 ratings", s["shown"] and s["score"] == 4.1)
check("raters rounded to 25", s["raters"] == 25)
check("a rating older than 12 months does not count", s["bars"][1] == 0)
check("Bayesian of one 5-star rating is 3.2", round(lrc.bayesian(5, 1), 1) == 3.2)
raw_exec("UPDATE users SET present_location_json = ? WHERE id = ?",
         ('{"country": {"id": "O_AS_IND"}, "district": {"id": "NS.HP.4"}}', fakes[0]))
conn = dbmod.get_db()
s2 = lrc.score_for(conn, "NS.HP.4")
conn.close()
check("a rater who moves in stops counting", s2["raters"] == 25 and abs(s2["score"] - round((30 + 109) / 34, 1)) < 0.05)

print("A paid watch runs to its end after moving abroad (D16)")
raw_exec("UPDATE users SET present_location_json = ? WHERE id = ?",
         ('{"continent": {"id": "O_EU"}, "country": {"id": "O_EU_GBR"}}', uid(kerala)))
login(kerala)
status, d = explore("NS.HP.4")
check("district still readable until the watch ends", d["access"]["mode"] == "watch" and d["board"] is not None)
check("but no new district purchase from abroad", watch("NS.HP.4", 1, "z")[1].get("error_code") == "watch.err.abroad_district")

print("Reminder a day before the end")
conn = dbmod.get_db()
soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5)).isoformat(timespec="seconds")
conn.execute("UPDATE location_watch SET ends_at = ? WHERE location_id = 'NS.HP.4' AND user_id = ? AND days = 30", (soon, uid(kerala)))
conn.commit()
due = [w["location_id"] for w in lac.due_reminders(conn)]
conn.close()
check("the Shimla watch is due a reminder", "NS.HP.4" in due)

print("Data rights")
import data_rights_core  # noqa: E402
conn = dbmod.get_db()
bundle = data_rights_core.export_bundle(conn, uid(kerala))
conn.close()
check("export lists watched places and ratings",
      len(bundle.get("places_watched") or bundle.get("sections", {}).get("places_watched", [])) >= 1
      or "places_watched" in str(bundle))

client.get("/logout")
print()
if FAILS:
    print(f"{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("ALL PASS")
