"""The Qumanity brand lockup and brand mantra (owner brief, 2026-12-26).

The logo is one row with the same order and colours everywhere (website, phone app, emails,
PDFs, Q-Cards):

    [ Q icon ]  umanity           <- big icon left; "umanity" in red, smaller than the icon
    The mantra is NOT under the logo (owner 26 Dec 10:26 IST). It closes things instead: the
    bottom of the homepage, other page footers (never the dashboard), the end of every email,
    and the bottom of PDFs and Q-Cards.

The text beside the icon is literally "umanity": the Q icon is the Q of Qumanity. (Owner brief
2026-12-26 03:32 IST had the web address after it; 09:37 IST: bigger icon, smaller word, no ".in";
10:16 IST: the logo never shows ".in" anywhere, while the web address may appear elsewhere.)

BRAND_MANTRA is the only brand mantra. It is always printed in Devanagari, whatever language the
reader has chosen, and it is never translated: it has no key in any locale file, and every element
that shows it carries translate="no" and data-no-translate="true" (see tests/test_brand_lockup.py).
It replaces the old closing lines, which must not come back (OLD_SLOGANS).

Change the mantra, the wordmark or the colours HERE only: templates read them through the Jinja
globals registered in app.py, emails through email_signature_html(), PDFs through the constants.
"""
from __future__ import annotations

from pathlib import Path

BRAND_MANTRA = "राम नाम सत्य है"
BRAND_MANTRA_LANG = "hi"
BRAND_WORDMARK = "umanity"  # owner 26 Dec 09:37: no ".in" in the logo
BRAND_NAME = "Qumanity"
SITE_URL = "https://qumanity.in"

# Colours. Red is the site's AA red (7:1 on paper, 6.7:1 on the haldi-gold header); ink is black.
BRAND_RED = "#A52019"      # no longer a logo colour (owner 27 Dec: ocean on paper, white on ocean); kept for the name beside it
# Owner 27 Dec 2026 21:12 IST: the logo's chakra, feather and "umanity" are deep ocean blue everywhere
# the logo appears (web headers, app, Q-Card, emails, PDFs); the homepage keeps the red icon.
BRAND_OCEAN = "#0C2D52"    # the site's ocean (static/css/ocean_accents.css --qm-ocean), 13.9:1 on paper
BRAND_WORD_COLOUR = BRAND_OCEAN
BRAND_INK = "#111111"
BRAND_PAPER = "#FBFAF6"

# The Q icon is NOT drawn here (its artwork is handled separately). Swap the file in one place.
BRAND_ICON = "images/q-v4/q-mark-ocean.svg"
BRAND_ICON_HOME = "images/q-v4/q-mark-white.svg"  # owner 27 Dec 21:17 IST: on deep ocean blue the chakra and feather are white
BRAND_ICON_THEME_OFF = "images/logo-qumanity-icon.svg"  # QM_VEDIC_THEME=0 rollback only
BRAND_ICON_PNG = "images/q-v4/q-mark-ocean-128.png"  # mail apps do not show SVG

# Bold Devanagari subset (Noto Sans Devanagari 700, only the mantra's letters), for web and PDF.
MANTRA_FONT_FILE = "fonts/QumanityMantra-Bold.ttf"
MANTRA_FONT_PATH = Path(__file__).resolve().parent / "static" / MANTRA_FONT_FILE

# Every element showing the mantra carries these, so neither our catalogue loader nor a browser's
# own page translator touches it.
NO_TRANSLATE_ATTRS = 'lang="hi" translate="no" data-no-translate="true"'

# The closing lines the mantra replaced. Kept only so tests can prove they are gone.
OLD_SLOGANS = (
    "जय श्रीराम", "जय श्री राम", "जय हिन्द", "जय हिंद", "जय ह्यूमैनिटी",
    "Jai Shri Ram", "Jai Shree Ram", "Jai Hind", "Jai Humanity",
)


def mantra_html() -> str:
    """The mantra as one inline element, for HTML built in Python (emails, print views)."""
    return (f'<span class="qm-brand-mantra" {NO_TRANSLATE_ATTRS} '
            f'style="color:{BRAND_INK};font-weight:700">{BRAND_MANTRA}</span>')


def email_signature_html() -> str:
    """The email footer: table layout and inline styles only, because mail apps drop <style>
    blocks and SVG. Owner 26 Dec 10:26 IST: the mantra is NOT under the logo; it is the email's
    closing line, then the logo (the icon, a PNG on qumanity.in, and ocean-blue "umanity") below it.
    When a mail app blocks images the alt text "Q" keeps the logo reading "Q umanity"."""
    icon = f"{SITE_URL}/static/{BRAND_ICON_PNG}"
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
        'style="margin:24px 0 0;border-top:1px solid #E6E3DC"><tr>'
        f'<td {NO_TRANSLATE_ATTRS} style="padding-top:12px;font:700 15px/1.4 '
        f'\'Noto Sans Devanagari\',\'Nirmala UI\',Mangal,sans-serif;color:{BRAND_INK};'
        f'white-space:nowrap">{BRAND_MANTRA}</td></tr>'
        '<tr><td style="padding-top:10px"><table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td style="vertical-align:middle"><img src="{icon}" width="56" height="55" alt="Q" '
        'style="display:block;border:0;width:56px;height:55px"></td>'
        f'<td style="vertical-align:middle;padding-left:4px;font:700 22px/1 Georgia,\'Times New Roman\',serif;'
        f'color:{BRAND_WORD_COLOUR}" translate="no" data-no-translate="true">{BRAND_WORDMARK}</td>'
        '</tr></table></td></tr></table>'
    )


def jinja_globals() -> dict:
    """What templates read: {{ brand.mantra }}, {{ brand.wordmark }}, {{ brand.icon }}."""
    return {
        "mantra": BRAND_MANTRA,
        "mantra_lang": BRAND_MANTRA_LANG,
        "wordmark": BRAND_WORDMARK,
        "name": BRAND_NAME,
        "icon": BRAND_ICON,
        "icon_home": BRAND_ICON_HOME,
        "icon_theme_off": BRAND_ICON_THEME_OFF,
        "red": BRAND_RED,
        "ocean": BRAND_OCEAN,
        "ink": BRAND_INK,
    }


# ---------------------------------------------------------------- PDFs (ReportLab)
# Devanagari only prints correctly when ReportLab shapes it (uharfbuzz + a Paragraph with
# shaping=1); canvas.drawString never shapes. So the mantra is always drawn through draw_pdf_mantra.

PDF_MANTRA_FONT = "QumanityMantraBold"


def pdf_mantra_font() -> str:
    """Registers (once) and returns the bold Devanagari font the mantra is printed in. RuntimeError
    when uharfbuzz is missing, rather than printing broken letters."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    try:
        import uharfbuzz  # noqa: F401
    except ImportError as e:
        raise RuntimeError("The brand mantra needs the uharfbuzz package to print correctly") from e
    if PDF_MANTRA_FONT not in pdfmetrics.getRegisteredFontNames():
        font = TTFont(PDF_MANTRA_FONT, str(MANTRA_FONT_PATH))
        font.shapable = True
        pdfmetrics.registerFont(font)
    return PDF_MANTRA_FONT


def draw_pdf_mantra(c, cx: float, y: float, size: float, width: float | None = None) -> float:
    """The mantra, black and bold, centred on cx with its baseline near y. Returns its height."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph
    font = pdf_mantra_font()
    width = width or size * 9
    style = ParagraphStyle("qm_mantra", fontName=font, fontSize=size, leading=size * 1.2,
                           textColor=HexColor(BRAND_INK), alignment=1)
    style.shaping = 1
    para = Paragraph(BRAND_MANTRA, style)
    _w, h = para.wrap(width, size * 3)
    para.drawOn(c, cx - width / 2, y - size * 0.22)
    return h


def draw_pdf_wordmark(c, x: float, cy: float, icon_h: float, font: str = "Helvetica-Bold") -> float:
    """Ocean-blue "umanity" starting at x, vertically centred on cy, sized against an icon of height
    icon_h (0.40 of it, as on the website; owner 26 Dec 10:35: bold, clearly bigger Q). Returns its width."""
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    size = icon_h * 0.40
    c.saveState()
    c.setFillColor(HexColor(BRAND_WORD_COLOUR))
    c.setFont(font, size)
    # Helvetica: x-height 0.52 of the size. Centre the x-height band on cy.
    c.drawString(x, cy - size * 0.26, BRAND_WORDMARK)
    c.restoreState()
    return pdfmetrics.stringWidth(BRAND_WORDMARK, font, size)


def draw_pdf_lockup(c, x: float, y: float, icon_h: float, icon_path: str | None = None) -> tuple[float, float]:
    """The logo with its bottom-left at (x, y): the icon image (icon_path, default the brand PNG)
    and ocean-blue "umanity" beside it. No mantra under it (owner 26 Dec 10:26 IST): a PDF prints the
    mantra as its closing line with draw_pdf_mantra. Returns (width, height)."""
    icon_path = icon_path or str(Path(__file__).resolve().parent / "static" / BRAND_ICON_PNG)
    icon_w = icon_h * 132 / 130
    c.drawImage(icon_path, x, y, width=icon_w, height=icon_h, mask="auto", preserveAspectRatio=True)
    gap = icon_h * 0.06
    word_w = draw_pdf_wordmark(c, x + icon_w + gap, y + icon_h / 2, icon_h)
    return icon_w + gap + word_w, icon_h
