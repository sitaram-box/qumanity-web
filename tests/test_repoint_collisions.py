"""lhc.repoint when a retired place's row collides with the survivor's on a UNIQUE key (2026-12-15,
after production's Phase B dry run: location_translations + Badli's location_elements)."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import location_history_core as lhc  # noqa: E402

fails = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
    CREATE TABLE location_translations (location_id TEXT NOT NULL, lang_code TEXT NOT NULL, translated_name TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'machine', created_at TEXT NOT NULL, PRIMARY KEY (location_id, lang_code));
    CREATE TABLE location_elements (id INTEGER PRIMARY KEY AUTOINCREMENT, location_id TEXT NOT NULL, location_type TEXT NOT NULL,
        fire_count INTEGER DEFAULT 0, earth_count INTEGER DEFAULT 0, air_count INTEGER DEFAULT 0, water_count INTEGER DEFAULT 0,
        space_count INTEGER DEFAULT 0, total_users INTEGER DEFAULT 0, updated_at TIMESTAMP DEFAULT '2020-01-01',
        birth_users INTEGER DEFAULT 0, UNIQUE (location_id, location_type));
    CREATE TABLE collective_karma (location_id TEXT, location_level TEXT, points INTEGER, updated_at TEXT,
        PRIMARY KEY (location_id, location_level));
    CREATE TABLE staff_roles (id INTEGER PRIMARY KEY, user_id INTEGER, role TEXT, location_level TEXT, location_id TEXT,
        revoked_at TEXT);
    CREATE UNIQUE INDEX idx_staff_roles_active ON staff_roles(user_id, role, location_id) WHERE revoked_at IS NULL;
    CREATE TABLE qpunch_councils (id INTEGER PRIMARY KEY, location_id TEXT, level TEXT, term_start TEXT,
        UNIQUE (location_id, level, term_start));
    """)
    return c


R, S = "CS.DL.3.C", "CS.DL.3.2"
MOVES = {R: (S, "Badli")}
T = "location_translations"

print("location_translations")
c = db()
c.executemany(f"INSERT INTO {T} VALUES (?,?,?,?,'t')", [
    (R, "hi", "बदली r", "machine"), (S, "hi", "बदली s", "machine"),        # tie -> survivor
    (R, "bn", "বাদলি r", "manual"), (S, "bn", "বাদলি s", "machine"),        # retired better -> retired kept
    (R, "ta", "ta r", "machine"), (S, "ta", "ta s", "official"),             # survivor better
    (R, "te", "te r", "machine"), (S, "te", "te s", "weird"),                # unknown ranks lowest -> retired
    (R, "mr", "mr r", "machine")])                                             # no clash -> re-pointed
done = lhc.repoint(c, MOVES)
rows = dict(((l, n) for l, n in c.execute(f"SELECT lang_code, translated_name FROM {T} WHERE location_id = ?", (S,))))
check("tie (machine/machine): survivor kept, retired deleted", rows["hi"] == "बदली s")
check("retired manual vs survivor machine: retired row now under survivor id, survivor's deleted", rows["bn"] == "বাদলি r")
check("retired machine vs survivor official: survivor kept", rows["ta"] == "ta s")
check("unknown source ranks lowest", rows["te"] == "te r")
check("no clash: re-pointed", rows["mr"] == "mr r")
check("nothing left under the retired id", c.execute(f"SELECT COUNT(*) FROM {T} WHERE location_id = ?", (R,)).fetchone()[0] == 0)
check("summary line", done[f"{T}.location_id"] == "1 re-pointed, 4 clashed (survivor kept 2, retired kept 2, deleted 4)")
print("   ", done[f"{T}.location_id"])

print("location_elements / collective_karma (counters)")
c = db()
c.execute("INSERT INTO location_elements (location_id, location_type, earth_count, total_users) VALUES (?, 'tehsil', 1, 1)", (S,))
c.execute("INSERT INTO location_elements (location_id, location_type, air_count, total_users, birth_users) VALUES (?, 'tehsil', 1, 1, 3)", (R,))
c.execute("INSERT INTO location_elements (location_id, location_type, fire_count, total_users) VALUES ('CS.DL.1.C', 'tehsil', 1, 1)")
c.execute("INSERT INTO collective_karma VALUES (?, 'tehsil', 10, 'x'), (?, 'tehsil', 5, 'x')", (S, R))
done = lhc.repoint(c, {**MOVES, "CS.DL.1.C": ("CS.DL.1.2", "Patel Nagar")})
e = c.execute("SELECT earth_count, air_count, fire_count, total_users, birth_users, updated_at FROM location_elements "
              "WHERE location_id = ?", (S,)).fetchone()
check("Badli: survivor earth=1 + retired air=1 -> earth 1, air 1, total 2, birth 3; updated_at now",
      e[:5] == (1, 1, 0, 2, 3) and e[5] != "2020-01-01")
check("retired element row deleted", c.execute("SELECT COUNT(*) FROM location_elements WHERE location_id = ?", (R,)).fetchone()[0] == 0)
check("element row with no clash re-pointed",
      c.execute("SELECT fire_count FROM location_elements WHERE location_id = 'CS.DL.1.2'").fetchone() == (1,))
check("karma points summed", c.execute("SELECT points FROM collective_karma WHERE location_id = ?", (S,)).fetchone() == (15,))
print("   ", done["location_elements.location_id"])
check("elements summary", done["location_elements.location_id"] ==
      "1 re-pointed, 1 clashed (survivor kept 1, retired kept 0, deleted 1) (counters summed into the survivor)")

print("staff_roles (partial unique index)")
c = db()
c.execute("INSERT INTO staff_roles VALUES (1, 7, 'mentor', 'tehsil', ?, NULL)", (S,))
c.execute("INSERT INTO staff_roles VALUES (2, 7, 'mentor', 'tehsil', ?, NULL)", (R,))
c.execute("INSERT INTO staff_roles VALUES (3, 7, 'mentor', 'tehsil', ?, '2026-01-01')", (R,))
lhc.repoint(c, MOVES)
ids = sorted(r[0] for r in c.execute("SELECT id FROM staff_roles WHERE location_id = ?", (S,)))
check("live duplicate dropped, revoked history row re-pointed (outside the partial index)", ids == [1, 3])

print("table with a unique key on the place but no rule")
c = db()
c.execute("INSERT INTO qpunch_councils VALUES (1, ?, 'tehsil', '2026-01')", (S,))
c.execute("INSERT INTO qpunch_councils VALUES (2, ?, 'tehsil', '2026-01')", (R,))
c.execute(f"INSERT INTO {T} VALUES (?, 'hi', 'x', 'machine', 't')", (R,))
c.commit()
try:
    c.execute("BEGIN")
    lhc.repoint(c, MOVES)
    blocked = False
except sqlite3.IntegrityError as ex:
    blocked = "qpunch_councils" in str(ex) and "no merge rule" in str(ex)
    c.rollback()
check("clash in qpunch_councils: hard block naming the table", blocked)
check("rolled back: nothing changed", c.execute("SELECT location_id FROM qpunch_councils ORDER BY id").fetchall() == [(S,), (R,)]
      and c.execute(f"SELECT location_id FROM {T}").fetchall() == [(R,)])

print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
