"""Brand lockup and brand mantra (owner brief 2026-12-26, brand_core.py).

Checks:
- the mantra is the one constant brand_core.BRAND_MANTRA = "राम नाम सत्य है";
- no old closing line (Jai Shri Ram / Jai Hind / Jai Humanity, in Latin or Devanagari) is left in
  code, templates, scripts, locale files or docs (place names in geography data are not slogans
  and are skipped);
- the mantra is in no locale/translation file and no template spells it out (they read the constant);
- every page that is served shows the logo (Q icon + "umanity", never ".in") with NO mantra under
  it (owner 26 Dec 10:26 IST); the mantra closes pages instead: once at the bottom of the
  homepage, in other footers, never on the dashboard; EVERY element showing the mantra carries
  lang="hi" translate="no" data-no-translate="true", in English, Hindi and Odia;
- every email ends with the lockup signature (checked on the payload sent to SendGrid);
- both Q-Card PDFs embed the bold Devanagari mantra font;
- old founder-message rows lose any old closing line.

Standalone script like the other tests here. Run with: python3 tests/test_brand_lockup.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_fd, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["QM_DB_PATH"] = _DB_PATH
os.environ["QM_DISABLE_SCHEDULER"] = "1"
os.environ["QM_QMAP_ENABLED"] = "1"  # Q-Map is hidden by default (27 Dec 2026); these checks cover it switched on

import brand_core  # noqa: E402

FAILS = []


def check(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    if not cond:
        FAILS.append(label)


MANTRA = "राम नाम सत्य है"
check("BRAND_MANTRA is exactly राम नाम सत्य है", brand_core.BRAND_MANTRA == MANTRA)
check("wordmark beside the icon is 'umanity' (no leading q, no .in; owner 26 Dec 09:37)", brand_core.BRAND_WORDMARK == "umanity")

# ---------------------------------------------------------------- old slogans are gone
tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
SKIP_PREFIX = ("india-geo-audit/", "static/data/", "tests/fixtures/", "docs/dpg_evidence/data/")
SKIP_FILES = {"brand_core.py", "tests/test_brand_lockup.py"}
TEXT_EXT = (".py", ".html", ".js", ".css", ".json", ".md", ".txt", ".sql", ".csv", ".ts", ".tsx")
old_re = re.compile("|".join(re.escape(s) for s in brand_core.OLD_SLOGANS), re.IGNORECASE)
hits = []
for rel in tracked:
    if not rel or rel in SKIP_FILES or rel.startswith(SKIP_PREFIX) or not rel.endswith(TEXT_EXT):
        continue
    if os.path.basename(rel).startswith("Qumanity_Master"):
        continue  # geography master: village names such as "Jangal Jai Shri Devi" are places
    path = os.path.join(ROOT, rel)
    if not os.path.isfile(path) or os.path.getsize(path) > 8_000_000:
        continue
    with open(path, encoding="utf-8", errors="ignore") as f:
        if old_re.search(f.read()):
            hits.append(rel)
check(f"no old closing line in code, templates, locales or docs (hits: {hits[:8]})", not hits)

# ---------------------------------------------------------------- never a translation key
locale_hits = []
for base in ("static/locales", "translations", "i18n"):
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, base)):
        for name in files:
            p = os.path.join(dirpath, name)
            with open(p, encoding="utf-8", errors="ignore") as f:
                if MANTRA in f.read():
                    locale_hits.append(os.path.relpath(p, ROOT))
check(f"mantra is in no locale or translation file ({locale_hits[:5]})", not locale_hits)

tpl_hits = []
for dirpath, _dirs, files in os.walk(os.path.join(ROOT, "templates")):
    for name in files:
        with open(os.path.join(dirpath, name), encoding="utf-8") as f:
            if MANTRA in f.read():
                tpl_hits.append(name)
check(f"no template spells the mantra out; all read brand_core ({tpl_hits})", not tpl_hits)


# ---------------------------------------------------------------- served pages
class MantraScan(HTMLParser):
    """Collects every mantra element (class qm-brand-mantra) with its attributes and the text of
    its word spans, and counts "umanity" wordmarks."""

    def __init__(self):
        super().__init__()
        self.stack, self.found, self.words, self.texts, self.bad_word = [], [], 0, [], False
        self.in_logo = 0  # mantra elements found inside a .qm-brand logo (must stay 0)
        self._open = None

    def handle_starttag(self, tag, attrs):
        if tag in ("img", "br", "meta", "link", "input", "hr", "source"):
            return
        a = dict(attrs)
        if "qm-brand-mantra" in (a.get("class") or "").split() and self._open is None:
            self.found.append(a)
            if any("qm-brand" in (s.get("class") or "").split() for s in self.stack):
                self.in_logo += 1
            self._open = len(self.stack)
            self.texts.append("")
        self.stack.append(a)

    def handle_endtag(self, tag):
        if self.stack and tag not in ("img", "br", "meta", "link", "input", "hr", "source"):
            self.stack.pop()
            if self._open is not None and len(self.stack) == self._open:
                self._open = None

    def handle_data(self, data):
        if self._open is not None:
            self.texts[-1] += data
        if self.stack and "qm-brand-word" in (self.stack[-1].get("class") or ""):
            if data.strip() == "umanity":
                self.words += 1
            else:
                self.bad_word = True


import app as appmod  # noqa: E402

client = appmod.app.test_client()
PAGES = ["/", "/about", "/register", "/privacy", "/terms", "/community-rules", "/forgot-pin",
         "/recover-id", "/copyright/gita-press", "/copyright/religious-texts", "/qmap", "/elements"]
FOOTER_PAGES = {"/", "/about", "/register", "/elements"}
for lang in ("en", "hi", "or"):
    for path in PAGES:
        res = client.get(f"{path}?lang={lang}")
        if res.status_code != 200:
            check(f"{path}?lang={lang} is served", False)
            continue
        scan = MantraScan()
        scan.feed(res.get_data(as_text=True))
        ok_attrs = all(a.get("translate") == "no" and a.get("data-no-translate") == "true"
                       and a.get("lang") == "hi" for a in scan.found)
        ok_text = all(" ".join(t.split()) == MANTRA for t in scan.texts)
        need = 1 if path in FOOTER_PAGES else 0
        check(f"{path} [{lang}]: logo shown (umanity x{scan.words}), no mantra under it, "
              f"mantra x{len(scan.found)} in the page's closing lines, Devanagari and non-translatable",
              scan.words >= 1 and not scan.bad_word and scan.in_logo == 0 and len(scan.found) >= need
              and ok_attrs and ok_text)
        if path == "/":
            check(f"homepage [{lang}]: the mantra shows exactly once, at the bottom", len(scan.found) == 1)

about = client.get("/about").get_data(as_text=True)
check("About: Founder's Message closes with the mantra", "ab-founder-closing" in about)
home = client.get("/").get_data(as_text=True)
check("Homepage footer carries the mantra line", "qm-foot-mantra" in home)
check("brand_lockup.css is linked", "css/brand_lockup.css" in home)
with open(os.path.join(ROOT, "static", "css", "brand_lockup.css"), encoding="utf-8") as f:
    css = f.read()
# Owner 26 Dec 10:16 IST: the LOGO never shows ".in" (website, app, Q-Card, letterhead, emails).
# "qumanity.in" as a web address (links, the blank card's small address, marketing) is fine.
import re as _re
_logo_in = _re.compile(r"(?<![qQ/@.\w])umanity\.in")
for _f in ("brand_core.py", "email_core.py", "q_card_core.py", "q_card_blank.py",
           "templates/partials/_brand_lockup.html", "templates/partials/_logo_inline.html",
           "static/css/brand_lockup.css"):
    _src = open(os.path.join(ROOT, _f), encoding="utf-8").read()
    _code = "\n".join(l for l in _src.splitlines() if not l.lstrip().startswith(("#", "/*", "*", "{#")))
    check(f"{_f}: no 'umanity.in' logo text", not _logo_in.search(_code))
check("email signature logo has no 'umanity.in' (the qumanity.in icon URL is an address)", not _logo_in.search(brand_core.email_signature_html()))
check("CSS: owner 27 Dec: umanity is deep ocean blue and on one row", "--qm-brand-ocean: #0C2D52" in css and "color: var(--qm-brand-ocean)" in css and "flex-wrap: nowrap" in css)
check("CSS: owner 27 Dec: on deep ocean blue (homepage) the word is white", ".qm-brand--home .qm-brand-word { color: var(--qm-brand-white) !important; }" in css)
check("brand_core: the logo is ocean blue, the homepage keeps the red Q", brand_core.BRAND_WORD_COLOUR == "#0C2D52" and brand_core.BRAND_ICON.endswith("q-mark-ocean.svg") and brand_core.BRAND_ICON_HOME.endswith("q-mark-white.svg") and brand_core.BRAND_ICON_PNG.endswith("q-mark-ocean-128.png"))
_macro = open(os.path.join(ROOT, "templates", "partials", "_brand_lockup.html"), encoding="utf-8").read()
_lockup_body = _macro[_macro.index("macro brand_lockup"):]
check("owner 26 Dec 10:26: the brand_lockup macro has no mantra row", "brand_mantra()" not in _lockup_body)
_dash = [f for f in os.listdir(os.path.join(ROOT, "templates")) if f.startswith("dashboard")] + ["partials/_logo_inline.html"]
_dash_hits = [f for f in _dash if "brand_mantra" in open(os.path.join(ROOT, "templates", f), encoding="utf-8").read()]
check(f"owner 26 Dec 10:26: the dashboard shows no mantra, top or bottom ({_dash_hits})", not _dash_hits)
check("CSS: the lockup is one row (inline-grid)", "display: inline-grid" in css)
check("CSS: mantra is black and bold", "color: var(--qm-brand-ink) !important" in css and "font-weight: 700 !important" in css)
check("CSS: owner 27 Dec logo spacing (word at the ring, level with the eyes)", "margin-left: calc(var(--qm-brand-h) * -0.18)" in css and "top: calc(var(--qm-brand-h) * -0.065)" in css)

# ---------------------------------------------------------------- emails
import email_core  # noqa: E402

sig = brand_core.email_signature_html()
check("email signature: ocean-blue umanity (no .in) and the mantra, non-translatable",
      ">umanity<" in sig and brand_core.BRAND_WORD_COLOUR in sig and brand_core.BRAND_RED not in sig and all(w in sig for w in MANTRA.split()) and 'translate="no"' in sig)
check("email signature is added once", email_core.with_signature(email_core.with_signature("<p>x</p>")).count(MANTRA) == 1)


class _Resp:
    status = 202
    headers = {"X-Message-Id": "t"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


sent = {}


def _fake_urlopen(req, timeout=None):
    sent["body"] = json.loads(req.data.decode("utf-8"))
    return _Resp()


with patch.dict(os.environ, {"SENDGRID_API_KEY": "k", "SENDGRID_FROM_EMAIL": "f@x.in"}), \
        patch("urllib.request.urlopen", _fake_urlopen):
    email_core._send("a@b.in", "s", email_core.ticket_reply_html(7, "hello", "or"), operation="test")
html_sent = sent.get("body", {}).get("content", [{}])[0].get("value", "")
check("a sent email (Odia reader) ends with the lockup and the Devanagari mantra",
      html_sent.rstrip().endswith("</table>") and MANTRA in html_sent and ">umanity<" in html_sent)

# ---------------------------------------------------------------- PDFs
try:
    import q_card_blank
    import q_card_core
    pdf_blank = q_card_blank.render_blank_sheet("ES.OR", lang="or", count=10)
    pdf_card = q_card_core.render_card_pdf("QC-1", "123456789012", "Test")
    check("blank Odia Q-Card embeds the bold Devanagari mantra font", b"QumanityMantra-Bold" in pdf_blank)
    check("member Q-Card embeds the bold Devanagari mantra font", b"QumanityMantra-Bold" in pdf_card)
    import io
    from pypdf import PdfReader
    card_text = "".join(pg.extract_text() or "" for pg in PdfReader(io.BytesIO(pdf_card)).pages)
    check("owner 26 Dec 10:16 IST: the member Q-Card logo reads 'umanity', never 'umanity.in'",
          "umanity" in card_text and "umanity.in" not in card_text)
except RuntimeError as e:
    check(f"PDF shaping available ({e})", False)

# ---------------------------------------------------------------- old database rows
import founder_core  # noqa: E402

check("old founder-message closing lines are dropped",
      founder_core.strip_old_closings("Text.\n\nजय श्री राम\nJai Hind\nJai Humanity") == "Text.")

os.unlink(_DB_PATH)
if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASSED")
