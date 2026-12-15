"""Phase C runner + verifier on a small Haryana fixture (2026-12-15)."""
import csv
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "india-geo-audit" / "phaseC" / "run_phase_c.py"
VERIFY = ROOT / "india-geo-audit" / "phaseC" / "verify_phase_c.py"
fails = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        fails.append(label)


def T(i, n, vs):
    return {"id": i, "name": n, "villages": [{"id": a, "name": b} for a, b in vs]}


tmp = Path(tempfile.mkdtemp())
hr = {"id": "NS.HR", "name": "Haryana", "Districts": [
    {"id": "NS.HR.1", "name": "Ambala", "tehsils": [T("NS.HR.1.8", "Jagadhri", [("NS.HR.1.8.1", "Buria")])]},
    {"id": "NS.HR.5", "name": "Hisar", "tehsils": [T("NS.HR.5.5", "Hansi", [("NS.HR.5.5.1", "Umra")]), T("NS.HR.5.7", "Hisar", [])]},
    {"id": "NS.HR.I", "name": "Panipat", "tehsils": [
        T("NS.HR.I.1", "Panipat City", [("NS.HR.3.7.2E", "Madlauda"), ("NS.HR.3.7.3", "Ali Asgharpur"), ("NS.HR.3.7.10", "Bhadaur")]),
        T("NS.HR.I.2", "Panipat Rural", [("NS.HR.3.6.2E", "Madlauda"), ("NS.HR.3.6.3", "Ali Asgharpur"), ("NS.HR.3.6.10", "Bhadaur")])]},
    {"id": "NS.HR.K", "name": "Yamunanagar", "tehsils": [T("NS.HR.K.1", "Yamunanagar", [])]}]}
M = tmp / "master.json"
M.write_text(json.dumps({"Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
    {"id": "IND/NS", "name": "North", "States": [hr]}]}]}]}, ensure_ascii=False), encoding="utf-8")
D = tmp / "db.db"
c = sqlite3.connect(D)
c.executescript("""CREATE TABLE india_villages (id TEXT PRIMARY KEY, tehsil_id TEXT, name TEXT);
CREATE TABLE users (id INTEGER PRIMARY KEY, birth_location_json TEXT, present_location_json TEXT);
CREATE TABLE location_translations (location_id TEXT NOT NULL, lang_code TEXT NOT NULL, translated_name TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'machine', created_at TEXT NOT NULL, PRIMARY KEY (location_id, lang_code));""")
for d in hr["Districts"]:
    for t in d["tehsils"]:
        for v in t["villages"]:
            c.execute("INSERT INTO india_villages VALUES (?,?,?)", (v["id"], t["id"], v["name"]))
c.execute("INSERT INTO users VALUES (1, ?, ?)", (
    json.dumps({"district": {"id": "NS.HR.5", "name": "Hisar"}, "tehsil": {"id": "NS.HR.5.5", "name": "Hansi"}}),
    json.dumps({"district": {"id": "NS.HR.I", "name": "Panipat"}, "tehsil": {"id": "NS.HR.I.2", "name": "Panipat Rural"},
                "village": {"id": "NS.HR.3.6.2E", "name": "Madlauda"}})))
c.execute("INSERT INTO location_translations VALUES ('NS.HR.3.6.2E','hi','x','machine','t'), ('NS.HR.3.7.2E','hi','y','machine','t')")
c.commit()
c.close()
ops = list(csv.DictReader(open(ROOT / "india-geo-audit" / "phaseC" / "phase_c_ops.csv", encoding="utf-8")))
keep = {"NS.HR.10", "NS.HR.I.5", "NS.HR.5.5", "NS.HR.1.8", "NS.HR.3.6.2E", "NS.HR.3.6.3", "NS.HR.3.7.10", "NS.HR.3.7.2E", "NS.HR.K.1"}
OPS = tmp / "ops.csv"
with open(OPS, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(ops[0]))
    w.writeheader()
    w.writerows([r for r in ops if r["id"] in keep])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
m0, d0 = sha(M), sha(D)


def run(*extra):
    return subprocess.run([sys.executable, str(RUN), str(M), str(D), "--approved-by", "Tester", "--ops", str(OPS), *extra],
                          capture_output=True, text=True, cwd=ROOT)


def verify(m, d):
    return subprocess.run([sys.executable, str(VERIFY), str(m), str(d), str(OPS)], capture_output=True, text=True, cwd=ROOT)


print("phase C runner")
check("ops file in repo: 151 rows (2 adds, 31 tehsil moves, 68 + 19 village merges, 26 village moves, 5 seat folds)", len(ops) == 151)
r = run()
check("rehearsal: all ops done on the copies", r.returncode == 0 and "RESULT: ALL OPS DONE" in r.stdout)
check("rehearsal: real master and database untouched", sha(M) == m0 and sha(D) == d0)
rehearsed = sha("/tmp/qm_phaseC/master.json")
check("verify on the rehearsed copies: PASS", verify("/tmp/qm_phaseC/master.json", "/tmp/qm_phaseC/copy.db").returncode == 0)
check("verify on the untouched real files: FAIL (not done yet)", verify(M, D).returncode == 1)
r = run("--apply", "--prune-backups")
check("apply: all ops done", r.returncode == 0 and "RESULT: ALL OPS DONE" in r.stdout)
check("apply gives the same master as the rehearsal (deterministic)", sha(M) == rehearsed)
check("apply with --prune-backups leaves no per-op backups", not list(tmp.glob("*.before_edit_master_location_*")))
check("verify after apply: PASS", verify(M, D).returncode == 0)
c = sqlite3.connect(D)
b, p = (json.loads(x) for x in c.execute("SELECT birth_location_json, present_location_json FROM users").fetchone())
check("member on moved tehsil Hansi: tehsil NS.HR.10.2, district NS.HR.10", b["tehsil"]["id"] == "NS.HR.10.2" and b["district"]["id"] == "NS.HR.10")
check("member on merged village 3.6.2E: now 3.7.2E", p["village"]["id"] == "NS.HR.3.7.2E")
check("translation clash resolved (survivor kept)", c.execute("SELECT location_id, translated_name FROM location_translations").fetchall() == [("NS.HR.3.7.2E", "y")])
check("Matlauda village row under NS.HR.I.5", c.execute("SELECT tehsil_id FROM india_villages WHERE id='NS.HR.3.7.2E'").fetchone() == ("NS.HR.I.5",))
c.close()
r = run("--apply")
check("re-run: every op skipped as already done, master unchanged", r.returncode == 0 and r.stdout.count("already done") == 9 and sha(M) == rehearsed)
hr["Districts"].append({"id": "NS.HR.Q", "name": "X", "tehsils": [T("NS.HR.Q.1", "X", [])]})
M3 = tmp / "m3.json"
M3.write_text(json.dumps({"Continents": [{"name": "Asia", "id": "O_AS", "Countries": [{"name": "India", "id": "O_AS_IND", "Zones": [
    {"id": "IND/NS", "name": "North", "States": [hr]}]}]}]}, ensure_ascii=False), encoding="utf-8")
with open(OPS, encoding="utf-8") as f:
    bad = [dict(r, new_id="NS.HR.Q.1", parent="NS.HR.Q") for r in csv.DictReader(f) if r["id"] == "NS.HR.5.5"]
with open(tmp / "bad.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(bad[0]))
    w.writeheader()
    w.writerows(bad)
r = subprocess.run([sys.executable, str(RUN), str(M3), str(D), "--approved-by", "T", "--ops", str(tmp / "bad.csv")],
                   capture_output=True, text=True, cwd=ROOT)
check("state conflict (target id taken by something else) stops the run", r.returncode == 2 and "STOP, conflict" in r.stdout)
print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
