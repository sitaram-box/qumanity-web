#!/bin/bash
# Phase B read-only dry run: the 63 Delhi duplicate-tehsil merges, one at a time, against the
# real master. Nothing is written: no --apply anywhere; the DB is a throwaway COPY in /tmp.
# Usage, from the repo folder after `git pull --ff-only origin main`:
#   bash india-geo-audit/phaseB/dryrun_delhi_63.sh ~/Desktop/0_Earth/Qumanity_Master.json qumanity_prototype.db india-geo-audit/phaseB/delhi_tehsil_merges_63.csv
# Output: /tmp/qm_phaseB/dryrun.txt (paste it back).
set -u
M="$1"; DB="$2"; CSV="$3"
source "$(dirname "$0")/qm_env.sh" --lib
PRE=$(mktemp); qm_preflight "$M" "$DB" > "$PRE"; rc=$?; cat "$PRE"; [ $rc -eq 0 ] || exit 2
W=/tmp/qm_phaseB; rm -rf "$W"; mkdir -p "$W"
"$PY" -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" "$DB" "$W/copy.db"  # consistent copy even while the app runs
OUT="$W/dryrun.txt"
sha() { if command -v shasum >/dev/null; then shasum -a 256 "$1"; else sha256sum "$1"; fi; }
{ cat "$PRE"; echo "master: $M"; sha "$M"; echo "repo: $(git log --oneline -1 2>/dev/null || echo deployed image)"; echo; } > "$OUT"
tail -n +2 "$CSV" | while IFS=, read -r did dname sid sname rid rname differs rest; do
  echo "== $rid '$rname' -> $sid '$sname' ($dname)" >> "$OUT"
  "$PY" scripts/edit_master_location.py merge --category Tehsil --id "$rid" --into "$sid" \
    --evidence "Delhi assembly seat imported twice (Step 1 dup group, district $did)" \
    --master "$M" --db-path "$W/copy.db" 2>&1 \
    | grep -E "^(Master:|Crosswalk|BLOCKER)|NOTE:|already exist|^    [A-Z]{2}\.|References .* before|outside the catalogue|left on the retired|Dry-run complete" >> "$OUT"
  echo "exit=${PIPESTATUS[0]}" >> "$OUT"
done
echo >> "$OUT"; sha "$M" >> "$OUT"   # must equal the first hash: master unchanged
echo "blocked: $(grep -c '^BLOCKER' "$OUT")  clashes: $(grep -c 'already exist' "$OUT")  ok: $(grep -c '^exit=0' "$OUT")" | tee -a "$OUT"
