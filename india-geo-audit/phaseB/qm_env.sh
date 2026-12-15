# Source this first in a Railway (or Mac) shell, from the repo folder (/app on Railway):
#   source india-geo-audit/phaseB/qm_env.sh <master.json> <database.db>
# Finds a working Python (the shell's PATH may not have the app's one), checks the master and the
# database, prints what it found, and exports PY, M and DB for the other commands. Writes nothing.
# Returns non-zero (and the scripts that source it stop) if anything is missing.
qm_find_python() {
  local c p1
  for c in "${PYTHON:-}" python3 python /opt/venv/bin/python3 /opt/venv/bin/python /app/.venv/bin/python3 \
           /usr/local/bin/python3 /usr/bin/python3 /root/.nix-profile/bin/python3 /mise/shims/python3; do
    [ -n "$c" ] || continue
    if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sqlite3, json" >/dev/null 2>&1; then echo "$(command -v "$c")"; return 0; fi
  done
  # last resort: the PATH the running app (gunicorn) was started with
  for p1 in /proc/[0-9]*; do
    if tr '\0' ' ' < "$p1/cmdline" 2>/dev/null | grep -q gunicorn; then
      for d in $(tr '\0' '\n' < "$p1/environ" 2>/dev/null | sed -n 's/^PATH=//p' | tr ':' ' '); do
        for c in "$d/python3" "$d/python"; do
          if [ -x "$c" ] && "$c" -c "import sqlite3, json" >/dev/null 2>&1; then echo "$c"; return 0; fi
        done
      done
    fi
  done
  return 1
}
qm_sha() { if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1; else sha256sum "$1" | cut -d' ' -f1; fi; }
qm_preflight() {
  M="$1"; DB="$2"
  PY="$(qm_find_python)" || { echo "PREFLIGHT FAIL: no Python with sqlite3 found (set PYTHON=/path/to/python3)"; return 1; }
  echo "python:  $PY ($("$PY" -c 'import sys, sqlite3; print(sys.version.split()[0], "sqlite", sqlite3.sqlite_version)'))"
  [ -r "$M" ] || { echo "PREFLIGHT FAIL: master not readable: $M"; return 1; }
  echo "master:  $M  $(wc -c < "$M" | tr -d ' ') bytes  sha256 $(qm_sha "$M")"
  [ -r "$DB" ] || { echo "PREFLIGHT FAIL: database not readable: $DB"; return 1; }
  "$PY" -c "import sqlite3, sys; c = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True); print('db:     ', sys.argv[1], c.execute('SELECT COUNT(*) FROM users').fetchone()[0], 'users,', c.execute('SELECT COUNT(*) FROM india_villages').fetchone()[0], 'india_villages rows')" "$DB" \
    || { echo "PREFLIGHT FAIL: database cannot be opened/read: $DB"; return 1; }
  echo "db size: $(wc -c < "$DB" | tr -d ' ') bytes"
  export PY M DB
}
if [ "${BASH_SOURCE[0]}" != "$0" ] && [ "${1:-}" != "--lib" ] && [ $# -ge 2 ]; then qm_preflight "$1" "$2"; fi
