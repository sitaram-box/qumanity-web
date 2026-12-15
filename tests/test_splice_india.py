"""splice_india.py (2026-12-15): carrying an edited India into a master that also holds global data
must change nothing outside India's "Zones" -- not a byte. Builds throwaway masters (other
countries before and after India, non-ASCII and bracket characters in names, indent 2 and 4,
escaped and unescaped), splices, and checks bytes, parsed data and the outside-India hash. Also
checks edit_master_location.py refuses --apply on such a file. Run: python3 tests/test_splice_india.py
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPLICE = ROOT / "india-geo-audit" / "phaseB" / "splice_india.py"
FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


def india(m):
    return next(c for a in m["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")


tmp = Path(tempfile.mkdtemp())
base = {"name": "Earth", "id": "O", "Continents": [
    {"name": "Asia", "id": "O_AS", "Countries": [
        {"name": "Nepal [x] {y}", "id": "O_AS_NPL", "Zones": [{"id": "NP.Z", "name": "Bāgmatī \"q\" \\ /", "States": []}]},
        {"name": "India", "id": "O_AS_IND", "code": "IND", "Zones": [{"id": "IND/CS", "name": "Central", "States": [
            {"id": "CS.DL", "name": "Delhi", "Districts": [{"id": "CS.DL.7", "name": "Chandni Chowk", "tehsils": [
                {"id": "CS.DL.7.4", "name": "Tri Nagar", "villages": [{"id": "CS.DL.7.4.1", "name": "Raja Enclave"}]},
                {"id": "CS.DL.7.14", "name": "Tri Nagar", "villages": [{"id": "CS.DL.7.14.1", "name": "Onkar Nagar"}]}]}]}]}]},
        {"name": "Bhutan", "id": "O_AS_BTN", "Zones": []}]},
    {"name": "Africa", "id": "O_AF", "Countries": [{"name": "Côte d'Ivoire", "id": "O_AF_CIV", "note": "ünïcode ✓"}]}]}
edited = copy.deepcopy(base)  # the India-only working copy after a merge + a new village
tri = india(edited)["Zones"][0]["States"][0]["Districts"][0]["tehsils"]
tri[0]["villages"] += tri[1]["villages"] + [{"id": "CS.DL.7.4.C", "name": "Ganesh Pura Tri Nagar"}]
del tri[1]
src = tmp / "src.json"
src.write_text(json.dumps({"name": "Earth", "id": "O", "Continents": [{"name": "Asia", "id": "O_AS", "Countries": [india(edited)]}]},
                          ensure_ascii=False), encoding="utf-8")

for indent, ea in ((2, True), (2, False), (4, False), (4, True)):
    print(f"indent={indent} ensure_ascii={ea}")
    tgt = tmp / f"t{indent}{ea}.json"
    original = json.dumps(base, indent=indent, ensure_ascii=ea).encode("utf-8")
    tgt.write_bytes(original)
    dry = subprocess.run([sys.executable, str(SPLICE), str(tgt), str(src)], capture_output=True, text=True)
    check("dry run exits 0, reports outside-India hash EQUAL, writes nothing",
          dry.returncode == 0 and "EQUAL" in dry.stdout and tgt.read_bytes() == original)
    res = subprocess.run([sys.executable, str(SPLICE), str(tgt), str(src), "--apply"], capture_output=True, text=True)
    after = tgt.read_bytes()
    new = json.loads(after)
    check("apply exits 0 and keeps a byte-identical backup",
          res.returncode == 0 and any(p.read_bytes() == original for p in tmp.glob(f"t{indent}{ea}.before_splice_india_*")))
    check("India's Zones now equal the source", india(new)["Zones"] == india(edited)["Zones"])
    rest_new, rest_old = copy.deepcopy(new), copy.deepcopy(base)
    india(rest_new)["Zones"] = india(rest_old)["Zones"] = None
    check("everything else parses equal (Nepal, Bhutan, Africa, India's own fields)", rest_new == rest_old)
    s_old, s_new = original.decode(), after.decode()
    i, j = s_old.index('"Zones"', s_old.index('"O_AS_IND"')), s_new.index('"Zones"', s_new.index('"O_AS_IND"'))
    tail_old, tail_new = s_old[s_old.index('"name": "Bhutan"') - 200:], s_new[s_new.index('"name": "Bhutan"') - 200:]
    check("bytes before India's Zones identical", s_old[:i] == s_new[:j] and i == j)
    check("bytes after India (Bhutan, Africa) identical", tail_old[200:] == tail_new[200:])
    again = subprocess.run([sys.executable, str(SPLICE), str(tgt), str(src)], capture_output=True, text=True)
    check("re-running is a no-op (India unchanged, same sha)", "India unchanged" in again.stdout)

pretty = tmp / "pretty.json"
pretty.write_text(json.dumps(base, indent=2), encoding="utf-8")
before = hashlib.sha256(pretty.read_bytes()).hexdigest()
db = tmp / "x.db"
import sqlite3  # noqa: E402
sqlite3.connect(db).close()
res = subprocess.run([sys.executable, str(ROOT / "scripts" / "edit_master_location.py"), "merge", "--category", "Tehsil",
                      "--id", "CS.DL.7.14", "--into", "CS.DL.7.4", "--evidence", "t", "--approved-by", "t",
                      "--master", str(pretty), "--db-path", str(db), "--apply"], capture_output=True, text=True, cwd=ROOT)
check("edit tool refuses --apply on an indented India+global master, file untouched",
      res.returncode != 0 and "formatting would change" in res.stdout + res.stderr
      and hashlib.sha256(pretty.read_bytes()).hexdigest() == before)
print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)
