"""Q-Map hidden for now (owner, 27 Dec 2026).

While QM_QMAP_ENABLED is unset (the default), Q-Map must not be reachable or visible anywhere:
/qmap and /api/qmap/* answer "page not found", the homepage Statistics panel has no Q-Map link,
the registration "Help build Q-Map" box is not drawn, and no public page shows the words Q-Map.
Setting QM_QMAP_ENABLED=1 brings all of it back unchanged.

Standalone script, same conventions as the other test files. Run with: python3 tests/test_qmap_hidden.py
"""
from __future__ import annotations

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
os.environ.pop("QM_QMAP_ENABLED", None)

import app as appmod  # noqa: E402

FAILS = []


def check(label, cond):
    ok = bool(cond)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    if not ok:
        FAILS.append(label)


def visible(html):
    """The page as a visitor's browser shows it: HTML comments removed."""
    return re.sub(r"<!--.*?-->", "", html, flags=re.S)


client = appmod.app.test_client()
PUBLIC = ("/", "/about", "/register", "/privacy", "/terms", "/copyright/gita-press",
          "/copyright/religious-texts", "/forgot-pin", "/recover-id", "/future", "/elements",
          "/india-map", "/location-select")

print("Switch reads the environment")
for val, want in (("", False), ("0", False), ("off", False), ("1", True), ("true", True), ("ON", True)):
    os.environ["QM_QMAP_ENABLED"] = val
    check(f"QM_QMAP_ENABLED={val!r} -> {want}", appmod.qmap_enabled() is want)
os.environ.pop("QM_QMAP_ENABLED")

print("Hidden by default")
r = client.get("/qmap")
check("/qmap answers 404", r.status_code == 404)
check("/qmap shows the site's own not-found page, no map", "leaflet" not in r.get_data(as_text=True).lower())
member = appmod.app.test_client()
with member.session_transaction() as sess:
    sess["user_id"] = 1
r = member.get("/api/qmap/user-nearby/1")
check("/api/qmap/user-nearby answers 404 JSON, even for the member's own id", r.status_code == 404 and r.is_json)
for path in PUBLIC:
    r = client.get(path)
    html = visible(r.get_data(as_text=True))
    if r.status_code != 200:
        check(f"{path} renders", False)
        continue
    check(f"{path}: no Q-Map link or words", "/qmap" not in html and not re.search(r"q-?map", html, re.I))
reg = client.get("/register").get_data(as_text=True)
check("register: no GPS/Q-Map consent box", 'id="gps-consent-card"' not in reg and "gps-consent-storage" not in reg)
js = open(os.path.join(ROOT, "static/js/register.js"), encoding="utf-8").read()
check("register.js copes with the box being absent", 'if ($id("gps-consent-card"))' in js)

print("Back when switched on")
os.environ["QM_QMAP_ENABLED"] = "1"
check("/qmap answers 200", client.get("/qmap").status_code == 200)
check("homepage Q-Map link back", 'href="/qmap"' in client.get("/").get_data(as_text=True))
check("register consent box back", 'id="gps-consent-card"' in client.get("/register").get_data(as_text=True))
os.environ.pop("QM_QMAP_ENABLED")

try:
    os.unlink(_DB_PATH)
except OSError:
    pass
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
