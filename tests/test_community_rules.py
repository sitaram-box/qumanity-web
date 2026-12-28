"""Community rules page + Grievance Officer (2026-12-24, launch item P1-6; IT Rules 2021 Rule 3(2)
as amended Feb 2026: acknowledge within 24 hours, resolve within 7 days).

Checks: /community-rules is public and lists the eight rules; the Grievance Officer block (name,
email, Delhi, the 24 h / 7 day / 36 h / 2 h times) shows on both /community-rules and /terms;
Terms links to the rules; the Report dialog links to the rules; Hindi is served; no page states a
minimum age.

Standalone script like the other tests here. Run with: python3 tests/test_community_rules.py
"""
from __future__ import annotations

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

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


client = appmod.app.test_client()
res = client.get("/community-rules")
page = res.get_data(as_text=True)
check("/community-rules is public (200 without sign-in)", res.status_code == 200)
for key in ("kind", "spam", "yourself", "respect", "political", "private", "legal", "report"):
    check(f"rule '{key}' is on the page", f'data-i18n-html="legal.rules.{key}"' in page)
terms = client.get("/terms").get_data(as_text=True)
for name, html in (("rules", page), ("terms", terms)):
    check(f"{name}: Grievance Officer named with email and city",
          "Grievance Officer" in html and "<strong>RM</strong>" in html and "Rohit Mudgal" not in html and "founder@qumanity.in" in html and "Delhi" in html)
    check(f"{name}: IT Rules times (24 hours, 7 days, 36 hours, 2 hours)",
          all(t in html for t in ("within 24 hours", "within 7 days", "within 36 hours", "within 2 hours")))
    check(f"{name}: no 30-day promise", "30 days" not in html)
check("Terms links to the community rules", 'href="/community-rules"' in terms)
hi = client.get("/community-rules?lang=hi").get_data(as_text=True)
check("Hindi page title", "समुदाय के नियम" in hi)
check("Hindi Grievance Officer heading", "शिकायत अधिकारी" in hi)
with open(os.path.join(ROOT, "static", "js", "safety.js"), encoding="utf-8") as f:
    js = f.read()
check("Report dialog links to the rules", '"/community-rules"' in js and "safety.rules_link" in js)
for path in ("/community-rules", "/terms", "/privacy"):
    html = client.get(path).get_data(as_text=True)
    check(f"{path} states no minimum age or 18+ rule", "18+" not in html and "minimum age of" not in html.lower())

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("\nAll checks passed.")
