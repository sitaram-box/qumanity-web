"""Phase C (Haryana) runner, 2026-12-15. Runs india-geo-audit/phaseC/phase_c_ops.csv IN ORDER through
scripts/edit_master_location.py (each op: its own checks, backup, crosswalk row, re-pointing in one
transaction, rollback on any error). Stops at the first op that does not apply cleanly.

Each row's state is read from the master first: an op already done is skipped (so a re-run after
a stop continues where it stopped); an op whose state is neither "to do" nor "done" stops the run.

Default = REHEARSAL: copies the master and the database to /tmp/qm_phaseC/ and applies every op
there (the steps depend on each other, so a per-op dry run against the unchanged master cannot
show the real result). The real master and database are only read.
--apply = the real run, on the given master + database (production: the India-only working copy).

Usage, from the repo folder (after `source india-geo-audit/phaseB/qm_env.sh <master> <db>`):
  "$PY" india-geo-audit/phaseC/run_phase_c.py <master.json> <database.db> --approved-by "Name"
  "$PY" india-geo-audit/phaseC/run_phase_c.py <master.json> <database.db> --approved-by "Name" --apply [--prune-backups]
Output: printed and saved to <work dir>/run.txt (rehearsal: /tmp/qm_phaseC; apply: $OUT_DIR or /tmp/qm_phaseC_apply).
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TOOL = ROOT / "scripts" / "edit_master_location.py"
OPS = HERE / "phase_c_ops.csv"
KEEP = ("Operation:", "BLOCKER", "Crosswalk row", "Re-pointed", "Applied.", "Would ", "already exist",
        "References", "outside the catalogue", "left on the retired", "search index", "NOTE: this master", "WARNING")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def india_index(master_path):
    m = json.loads(Path(master_path).read_text(encoding="utf-8"))
    india = next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    idx = {}
    for z in india.get("Zones") or []:
        for s in z.get("States") or []:
            idx[s["id"]] = ("State", z.get("id"))
            for d in s.get("Districts") or []:
                idx[d["id"]] = ("District", s["id"])
                for v in d.get("villages") or []:
                    idx[v["id"]] = ("Village", d["id"])
                for t in d.get("tehsils") or []:
                    idx[t["id"]] = ("Tehsil", d["id"])
                    for v in t.get("villages") or []:
                        idx[v["id"]] = ("Village", t["id"])
    return idx


def state_of(row, idx, renamed=None):
    """'todo', 'done' or 'conflict: ...' for one op, read from the master. `renamed` = {old id: new id}
    of the tehsil reparents in the ops file: a merge whose survivor later moved (Phase D twins) is
    still recognised as done on a re-run."""
    op, cat, i = row["op"], row["category"], row["id"]
    has = lambda x: x in idx and idx[x][0] == cat  # noqa: E731
    if op == "add":
        return "done" if has(i) else "todo"
    if op == "merge":
        into = row["into"]
        if not has(into):
            if not has(i) and (renamed or {}).get(into) and has(renamed[into]):
                return "done"
            return f"conflict: survivor {into} not in master"
        return "done" if not has(i) else "todo"
    if op == "reparent" and cat == "Tehsil":
        if has(i) and not has(row["new_id"]):
            return "todo"
        if not has(i) and has(row["new_id"]) and idx[row["new_id"]][1] == row["parent"]:
            return "done"
        return f"conflict: {i} present={has(i)}, {row['new_id']} present={has(row['new_id'])}"
    if op == "reparent" and cat == "Village":
        if not has(i):
            return f"conflict: village {i} not in master"
        return "done" if idx[i][1] == row["parent"] else "todo"
    return f"conflict: unknown op {op} {cat}"


def tool_args(row, master, db, who):
    a = [sys.executable, str(TOOL), row["op"], "--category", row["category"], "--id", row["id"],
         "--master", str(master), "--db-path", str(db), "--apply"]
    if row["op"] == "add":
        a += ["--name", row["name"], "--parent", row["parent"]]
    else:
        a += ["--evidence", row["evidence"], "--reason", row["reason"], "--approved-by", who]
        if row["op"] == "merge":
            a += ["--into", row["into"]]
        else:
            a += ["--parent", row["parent"]]
            if row["category"] == "Tehsil":
                a += ["--new-id", row["new_id"]]
    return a


def backups_in(output):
    out = []
    for line in output.splitlines():
        s = line.strip()
        for tag in ("Backups:", "Backup written to:"):
            if s.startswith(tag):
                s = s[len(tag):].strip()
        if s.startswith("/") and ".before_edit_master_location_" in s:
            out.append(s)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("master")
    ap.add_argument("db")
    ap.add_argument("--approved-by", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--prune-backups", action="store_true", help="delete each op's own backups after it succeeds "
                    "(take one full backup by hand first); always on in a rehearsal")
    ap.add_argument("--ops", default=str(OPS))
    a = ap.parse_args()
    master, db = Path(a.master).expanduser(), Path(a.db).expanduser()
    rows = list(csv.DictReader(open(a.ops, encoding="utf-8")))
    if a.apply:
        work = Path(os.environ.get("OUT_DIR", "/tmp/qm_phaseC_apply"))
        work.mkdir(parents=True, exist_ok=True)
        M, D, prune = master, db, a.prune_backups
    else:
        work = Path("/tmp/qm_phaseC")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        M, D, prune = work / "master.json", work / "copy.db", True
        shutil.copy2(master, M)
        s = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        d = sqlite3.connect(str(D))
        s.backup(d)
        d.close()
        s.close()
    log = open(work / "run.txt", "w", encoding="utf-8")

    def say(line=""):
        print(line)
        log.write(line + "\n")
        log.flush()

    say(f"Phase C {'APPLY' if a.apply else 'REHEARSAL on copies in ' + str(work)}; ops file {a.ops} ({len(rows)} ops)")
    say(f"master {master}  sha256 {sha(master)}")
    say(f"database {db}")
    if not a.apply:
        say(f"copies: {M}, {D} (the real files are only read)")
    count, rc = Counter(), 0
    renamed = {r["id"]: r["new_id"] for r in rows if r["op"] == "reparent" and r["category"] == "Tehsil"}
    for n, row in enumerate(rows, 1):
        st = state_of(row, india_index(M), renamed)
        label = f"[{n}/{len(rows)}] step {row['step']} {row['op']} {row['category']} {row['id']}" + \
                (f" -> {row['into']}" if row["into"] else "") + (f" -> {row['new_id'] or row['parent']}" if row["op"] in ("reparent", "add") else "")
        if st == "done":
            say(f"{label}: already done, skipped")
            count["skipped"] += 1
            continue
        if st != "todo":
            say(f"{label}: STOP, {st}")
            rc = 2
            break
        res = subprocess.run(tool_args(row, M, D, a.approved_by), capture_output=True, text=True, cwd=ROOT)
        out = res.stdout + res.stderr
        say(f"{label}: exit {res.returncode}")
        for line in out.splitlines():
            if any(k in line for k in KEEP) or line.startswith("    ") and line.strip()[:5].isupper():
                say("    " + line.strip())
        if res.returncode != 0 or state_of(row, india_index(M), renamed) != "done":
            say(f"STOPPED at op {n}; full tool output follows")
            say(out)
            rc = 1
            break
        count[f"{row['op']} {row['category']}"] += 1
        if prune:
            for b in backups_in(out):
                Path(b).unlink(missing_ok=True)
    say("")
    say("applied: " + ", ".join(f"{k} {v}" for k, v in sorted(count.items())))
    say(f"master after: {M}  sha256 {sha(M)}")
    say("RESULT: " + ("ALL OPS DONE" if rc == 0 else "STOPPED (see above)"))
    log.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
