#!/bin/bash
# Phase B APPLY: the 63 Delhi duplicate-tehsil merges, one at a time, through
# scripts/edit_master_location.py merge --apply (each run: master + DB backup, crosswalk row,
# re-pointing in one transaction). Stops at the first pair that does not apply cleanly; pairs
# already applied are skipped on a re-run (the tool refuses an id already in the crosswalk, so
# they are detected first). Colony name clashes are only reported and saved, never merged.
#
# Usage, from the repo folder:
#   bash india-geo-audit/phaseB/apply_delhi_63.sh <master.json> <database.db> "<approved by>"
# Writes <output dir>/apply.txt and colony_clashes.txt (default /tmp/qm_phaseB_apply, or $OUT_DIR).
set -u
M="$1"; DB="$2"; WHO="$3"
source "$(dirname "$0")/qm_env.sh" --lib
PRE=$(mktemp); qm_preflight "$M" "$DB" > "$PRE"; rc=$?; cat "$PRE"; [ $rc -eq 0 ] || exit 2
CSV="india-geo-audit/phaseB/delhi_tehsil_merges_63.csv"
W="${OUT_DIR:-/tmp/qm_phaseB_apply}"; mkdir -p "$W"
OUT="$W/apply.txt"; CL="$W/colony_clashes.txt"
sha() { if command -v shasum >/dev/null; then shasum -a 256 "$1"; else sha256sum "$1"; fi; }
size_kb=$(du -k "$M" | cut -f1); free_kb=$(df -k "$(dirname "$M")" | awk 'NR==2{print $4}')
echo "master $(du -h "$M" | cut -f1); 63 backups need ~$((size_kb*63/1024)) MB; free $((free_kb/1024)) MB"
need=$((size_kb*64)); [ "${PRUNE_BACKUPS:-0}" = "1" ] && need=$((size_kb*3))
if [ "$need" -gt "$free_kb" ]; then echo "STOP: not enough disk for the master backups"; exit 2; fi
{ cat "$PRE"; echo "master: $M"; sha "$M"; echo "db: $DB"; echo "repo: $(git log --oneline -1 2>/dev/null || echo deployed image)"; echo "approved by: $WHO"; echo; } > "$OUT"
: > "$CL"
applied=0; skipped=0
while IFS=, read -r did dname sid sname rid rname differs rest; do
  [ "$did" = "district_id" ] && continue
  if "$PY" -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); r=c.execute(\"SELECT 1 FROM sqlite_master WHERE name='location_id_history'\").fetchone() and c.execute('SELECT 1 FROM location_id_history WHERE retired_id=? AND approval_status=\"approved\"',(sys.argv[2],)).fetchone(); sys.exit(0 if r else 1)" "$DB" "$rid"; then
    echo "== $rid already retired, skipped" >> "$OUT"; skipped=$((skipped+1)); continue
  fi
  echo "== $rid '$rname' -> $sid '$sname' ($dname)" >> "$OUT"
  res=$("$PY" scripts/edit_master_location.py merge --category Tehsil --id "$rid" --into "$sid" \
    --evidence "Delhi assembly seat imported twice (Step 1 dup group, district $did); owner approved Phase B 2026-12-15" \
    --reason "duplicate tehsil (same seat listed twice)" --approved-by "$WHO" \
    --master "$M" --db-path "$DB" --apply 2>&1); code=$?
  echo "$res" >> "$OUT"; echo "exit=$code" >> "$OUT"
  echo "$res" | awk -v r="$rid" -v s="$sid" '/already exist under the survivor/{on=1;next} on && /^    [A-Z]/{print r" -> "s": "$0; next} {on=0}' >> "$CL"
  if [ $code -ne 0 ]; then echo "STOPPED at $rid (exit $code); see $OUT"; break; fi
  if [ "${PRUNE_BACKUPS:-0}" = "1" ]; then
    # production: one full backup is taken by hand before the run; drop the per-merge copies so 63
    # copies of a ~120 MB master (and of the database) do not fill the volume
    echo "$res" | awk '/^Backups: /{print $2} /^         \//{print $1}' | while read -r f; do rm -f -- "$f"; done
  fi
  applied=$((applied+1))
done < "$CSV"
echo >> "$OUT"; sha "$M" >> "$OUT"
echo "applied: $applied  skipped (already done): $skipped  colony clashes saved: $(wc -l < "$CL")  -> $OUT, $CL" | tee -a "$OUT"
