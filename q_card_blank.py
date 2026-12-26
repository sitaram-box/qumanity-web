"""Blank Standard Q-Cards: the admin batch PDF for sign-up drives (card layout v8A, frozen 2026-12-22).

One A4 sheet holds 10 blank CR80 cards (2 x 5) with crop marks; the back stays blank. A batch is for
one state: the Account ID line pre-prints that state's prefix (e.g. ``ES.OR.``) and the labels are in
the card language, which follows the state (Odisha -> Odia, Delhi -> Hindi) unless overridden.

Every write-in box is empty. Nothing about a member is printed and no q_cards row is created: the
member, an agent or a volunteer fills the card in by hand, and only an agent's stamp after
verification makes it valid. What is pre-printed:

- the Q icon v4 (chakra rim, black face, eyes, U mark, peacock-feather tail), drawn as vectors;
- Name line; G / A / Z letters, each with one box;
- Public ID: 12 boxes in groups of 4;
- Account ID: ``O_AS_IND/`` (a reading aid only, the stored ID has no country part), one box for the
  code and initials with a grey dash guide, the state prefix, one box for district/tehsil/village
  with two grey slash guides;
- the agent stamp box (29.4 x 19.6 mm, so every council stamp fits), Date / time and Referral /
  Volunteer ID lines, a QR code and the ``qumanity.in`` wordmark;
- the brand mantra ``राम नाम सत्य है`` (brand_core.BRAND_MANTRA), black bold Devanagari on every
  card language, under the Referral line (2026-12-26);
- a faint Earth view centred on the sub-continent and a lotus border.

No Private ID, no temporary ID and no Sun element are printed. Account ID and printed codes stay
Latin in every language; the labels are in the card language.

Indic labels only come out right when ReportLab shapes them, which needs the uharfbuzz package and a
Paragraph (``canvas.drawString`` never shapes). A card language whose script needs shaping is refused
with RuntimeError when shaping is missing, rather than printing broken letters on cards.
"""
from __future__ import annotations

import io
import json
import math
from functools import lru_cache
from pathlib import Path

import qrcode
from reportlab.lib.colors import Color, black, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import Paragraph

import brand_core

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "static" / "data"
FONTS_DIR = BASE_DIR / "static" / "fonts"

# PLACEHOLDER until the phone app is final: the proposed multilingual start page.
START_URL = "https://qumanity.in/start"
COUNTRY_PREFIX = "O_AS_IND/"  # letter O; printed as a reading aid only

CARD_W, CARD_H = 85.6 * mm, 54.0 * mm
COLS, ROWS = 2, 5
CARDS_PER_PAGE = COLS * ROWS
MAX_CARDS = 1000  # 100 sheets per download

# Card language -> font. English uses the built-in Helvetica; Hindi and Odia use bundled Noto Sans
# (OFL, see licenses/fonts/). More languages follow once their font is bundled and checked.
CARD_FONTS = {
    "en": ("Helvetica", None),
    "hi": ("QCNotoSansDevanagari", "NotoSansDevanagari.ttf"),
    "or": ("QCNotoSansOriya", "NotoSansOriya.ttf"),
}
CARD_LANGS = tuple(CARD_FONTS)
CARD_LANG_NAMES = {"en": "English", "hi": "हिन्दी", "or": "ଓଡ଼ିଆ"}
# location_languages.json language name -> card language
_LANG_BY_NAME = {"Hindi": "hi", "Odia": "or"}

# The approved printed wording (owner review, 2026-12-22). Print text, kept here rather than in the
# interface catalogue so a later catalogue edit can never silently change cards already in use.
CARD_LABELS = {
    "en": {"name": "Name", "public_id": "Public ID", "account_id": "Account ID",
           "stamp": "Agent stamp (valid only when stamped)", "datetime": "Date / time",
           "ref": "Referral / Volunteer ID", "scan": "Scan to get started"},
    "hi": {"name": "नाम", "public_id": "सार्वजनिक पहचान", "account_id": "खाता पहचान",
           "stamp": "एजेंट की मोहर (मोहर के बाद ही मान्य)", "datetime": "तारीख / समय",
           "ref": "रेफ़रल / स्वयंसेवक पहचान", "scan": "शुरू करने के लिए स्कैन करें"},
    "or": {"name": "ନାମ", "public_id": "ସାର୍ବଜନୀନ ପରିଚୟ", "account_id": "ଖାତା ପରିଚୟ",
           "stamp": "ଏଜେଣ୍ଟ ମୋହର (ମୋହର ପରେ ହିଁ ବୈଧ)", "datetime": "ତାରିଖ / ସମୟ",
           "ref": "ରେଫରାଲ୍ / ସ୍ୱେଚ୍ଛାସେବୀ ପରିଚୟ", "scan": "ଆରମ୍ଭ କରିବାକୁ ସ୍କାନ୍ କରନ୍ତୁ"},
}

MONO = "Courier-Bold"
_GUIDE_GREY = Color(0.45, 0.45, 0.45)


# ---------------------------------------------------------------- states and languages

@lru_cache(maxsize=1)
def states() -> dict:
    """State id -> state name, for the 37 states and union territories (e.g. 'ES.OR' -> 'Odisha')."""
    with open(DATA_DIR / "india_districts_tehsils.json", encoding="utf-8") as f:
        data = json.load(f)
    return {s["id"]: s["name"] for s in data["states"].values()}


@lru_cache(maxsize=1)
def _state_languages() -> dict:
    with open(DATA_DIR / "location_languages.json", encoding="utf-8") as f:
        return json.load(f).get("by_state", {})


def default_lang(state_code: str) -> str:
    """The card language a state's batch uses unless the admin overrides it: the state's first listed
    language that has a card font (Odisha -> Odia, Delhi -> Hindi), else English."""
    for name in _state_languages().get(state_code, []):
        if name in _LANG_BY_NAME:
            return _LANG_BY_NAME[name]
    return "en"


def pages_for(count: int) -> int:
    """Whole A4 sheets needed for `count` cards (always a multiple of 10 cards are printed)."""
    return -(-count // CARDS_PER_PAGE)


def card_font(lang: str) -> str:
    """Registers (once) and returns the font for a card language. ValueError for a language with no
    card font; RuntimeError when the script needs shaping and uharfbuzz is not installed."""
    if lang not in CARD_FONTS:
        raise ValueError(f"Card language '{lang}' is not available")
    font_name, font_file = CARD_FONTS[lang]
    if font_file is None:
        return font_name
    try:
        import uharfbuzz  # noqa: F401  (ReportLab shapes Indic text through it)
    except ImportError as e:
        raise RuntimeError("Hindi and Odia cards need the uharfbuzz package to print correctly") from e
    if font_name not in pdfmetrics.getRegisteredFontNames():
        font = TTFont(font_name, str(FONTS_DIR / font_file))
        font.shapable = True
        pdfmetrics.registerFont(font)
    return font_name


# ---------------------------------------------------------------- drawing helpers

def _label(c, text, x, y, font, size, width=40 * mm, align=0, bold=False):
    """A shaped label whose top line sits just under y."""
    fnt = "Helvetica-Bold" if (bold and font == "Helvetica") else font
    style = ParagraphStyle("qcb", fontName=fnt, fontSize=size, leading=size * 1.15, textColor=black,
                           alignment=align)
    style.shaping = 1
    para = Paragraph(text, style)
    _w, h = para.wrap(width, 20 * mm)
    para.drawOn(c, x, y - h + size * 0.25)


def _boxes(c, x, y, n, w=3.5 * mm, h=5 * mm, gap_every=0, gap=1.2 * mm):
    cx = x
    c.setLineWidth(0.5)
    c.setStrokeColor(black)
    c.setFillColor(white)
    for i in range(n):
        if gap_every and i and i % gap_every == 0:
            cx += gap
        c.rect(cx, y, w, h, stroke=1, fill=1)
        cx += w
    return cx


def _guide(c, x, y, h, ch):
    c.setFillColor(_GUIDE_GREY)
    c.setFont(MONO, 7)
    c.drawCentredString(x, y + h * 0.28, ch)


def _qr_image(url: str) -> ImageReader:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=1, box_size=10)
    qr.add_data(url)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


# ---- background: orthographic Earth view centred on the Indian sub-continent

def _ortho(lon, lat, lon0=80.0, lat0=-30.0):
    l, p, l0, p0 = map(math.radians, (lon, lat, lon0, lat0))
    cosc = math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l - l0)
    x = math.cos(p) * math.sin(l - l0)
    y = math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l - l0)
    return x, y, cosc >= 0


def _rings(geom):
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    return [r for poly in geom["coordinates"] for r in poly]


@lru_cache(maxsize=1)
def _geo():
    with open(DATA_DIR / "world_borders.geojson", encoding="utf-8") as f:
        world = json.load(f)["features"]
    with open(DATA_DIR / "subcontinent_countries.geojson", encoding="utf-8") as f:
        sub = json.load(f)["features"]
    return world, sub


def _poly(c, pts, cx, cy, r, fill=False):
    path = None
    started = False
    for x, y, vis in pts:
        if not vis:
            started = False
            continue
        px, py = cx + x * r, cy + y * r
        if path is None:
            path = c.beginPath()
        if not started:
            path.moveTo(px, py)
            started = True
        else:
            path.lineTo(px, py)
    if path is not None:
        if fill:
            path.close()
        c.drawPath(path, stroke=1, fill=1 if fill else 0)


def _draw_globe(c, cx, cy, r):
    world, sub = _geo()
    c.saveState()
    clip = c.beginPath()
    clip.circle(cx, cy, r)
    c.clipPath(clip, stroke=0, fill=0)
    c.setStrokeGray(0.94)  # graticule
    c.setLineWidth(0.25)
    for lon in range(-180, 180, 20):
        _poly(c, [_ortho(lon, la) for la in range(-90, 91, 3)], cx, cy, r)
    for lat in range(-60, 90, 20):
        _poly(c, [_ortho(lo, lat) for lo in range(-180, 181, 3)], cx, cy, r)
    c.setStrokeGray(0.91)  # country outlines
    c.setLineWidth(0.3)
    for f in world:
        for ring in _rings(f["geometry"]):
            _poly(c, [_ortho(*pt[:2]) if pt[1] < 66 else (0, 0, False) for pt in ring[::3]], cx, cy, r)
    c.setFillGray(0.92)  # the sub-continent as one faint shape, no inner borders
    c.setStrokeGray(0.92)
    c.setLineWidth(0.35)
    for f in sub:
        for ring in _rings(f["geometry"]):
            pts = [_ortho(*pt[:2]) for pt in ring]
            if len(pts) > 8:
                _poly(c, pts, cx, cy, r, fill=True)
    c.restoreState()
    c.setStrokeGray(0.88)
    c.setLineWidth(0.5)
    c.circle(cx, cy, r, stroke=1, fill=0)


# ---- decorative lotus border

def _flower(c, x, y, r):
    """A small 8-petal lotus rosette: black petals round a white heart."""
    c.setFillColor(black)
    for k in range(8):
        a = k * math.pi / 4
        c.saveState()
        c.translate(x + r * 0.55 * math.cos(a), y + r * 0.55 * math.sin(a))
        c.rotate(math.degrees(a))
        c.ellipse(-r * 0.45, -r * 0.2, r * 0.45, r * 0.2, stroke=0, fill=1)
        c.restoreState()
    c.setFillColor(white)
    c.circle(x, y, r * 0.22, stroke=0, fill=1)


def _draw_border(c):
    """Outer line, a hairline vine 0.8 mm inside it, lotus rosettes along the vine and at the corners."""
    w, h = CARD_W, CARD_H
    c.setStrokeColor(black)
    c.setLineWidth(0.6)
    c.roundRect(1.2 * mm, 1.2 * mm, w - 2.4 * mm, h - 2.4 * mm, 2.5 * mm, stroke=1, fill=0)
    ins = 2.0 * mm
    c.setLineWidth(0.25)
    c.roundRect(ins, ins, w - 2 * ins, h - 2 * ins, 1.7 * mm, stroke=1, fill=0)
    r, step = 0.55 * mm, 3.6 * mm
    corners = [(ins, ins), (w - ins, ins), (w - ins, h - ins), (ins, h - ins)]
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]):
        length = math.dist((ax, ay), (bx, by))
        n = int((length - 6 * mm) // step)
        off = (length - n * step) / 2
        for k in range(n + 1):
            t = (off + k * step) / length
            px, py = ax + (bx - ax) * t, ay + (by - ay) * t
            c.setFillColor(white)
            c.circle(px, py, r * 1.05, stroke=0, fill=1)
            _flower(c, px, py, r)
    for px, py in corners:
        c.setFillColor(white)
        c.circle(px, py, 1.0 * mm, stroke=0, fill=1)
        _flower(c, px, py, 0.8 * mm)


# ---- Q icon v4 (approved 2026-12-22): chakra rim, black face, eyes, U mark, peacock-feather tail

def _fill_poly(c, pts):
    p = c.beginPath()
    p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    p.close()
    c.drawPath(p, fill=1, stroke=0)


def _chakra(c, cx, cy, s, blades=20):
    """Thin rim (0.385-0.415 s) with sharp, swept blades out to 0.50 s."""
    r_in, r_out, r_tip = 0.385 * s, 0.415 * s, 0.50 * s
    c.setFillColor(black)
    w = 2 * math.pi / blades
    for i in range(blades):
        a = i * w
        base0 = (cx + r_out * math.cos(a), cy + r_out * math.sin(a))
        base1 = (cx + r_out * math.cos(a + w * 0.62), cy + r_out * math.sin(a + w * 0.62))
        ta = a + w * 1.05
        tip = (cx + r_tip * math.cos(ta), cy + r_tip * math.sin(ta))
        back = (cx + (r_out + 0.035 * s) * math.cos(a + w * 0.50), cy + (r_out + 0.035 * s) * math.sin(a + w * 0.50))
        _fill_poly(c, [base0, back, tip, base1])
    p = c.beginPath()
    p.circle(cx, cy, r_out + 0.002 * s)
    p.circle(cx, cy, r_in)
    c.drawPath(p, fill=1, stroke=0, fillMode=0)


def _face(c, cx, cy, s):
    """Solid black face inside the rim; big white eyes with small pupils and a glint; a tall narrow U."""
    c.setFillColor(black)
    c.circle(cx, cy, 0.352 * s, stroke=0, fill=1)
    er = 0.140 * s
    for dx in (-0.165, 0.165):
        ex, ey = cx + dx * s, cy - 0.045 * s
        c.setFillColor(white)
        c.circle(ex, ey, er, stroke=0, fill=1)
        c.setFillColor(black)
        c.circle(ex, ey, er * 0.40, stroke=0, fill=1)
        c.setFillColor(white)
        c.circle(ex + er * 0.17, ey + er * 0.17, er * 0.11, stroke=0, fill=1)
    c.setStrokeColor(white)
    c.setLineWidth(0.030 * s)
    c.setLineCap(0)
    ux, uy, uw, uh = cx, cy + 0.075 * s, 0.032 * s, 0.195 * s
    p = c.beginPath()
    p.moveTo(ux - uw, uy + uh)
    p.lineTo(ux - uw, uy + uw)
    p.arcTo(ux - uw, uy, ux + uw, uy + 2 * uw, startAng=180, extent=180)
    p.lineTo(ux + uw, uy + uh)
    c.drawPath(p, stroke=1, fill=0)


def _feather(c, bx, by, s, ang, length, bend=0.18):
    """Mor pankh: a curved shaft, a teardrop vane with fine barbs, and a smooth eye."""
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    L = length * s

    def at(t, off):
        bow = bend * L * math.sin(math.pi * t) * 0.5
        return (bx + ux * L * t + nx * (off + bow), by + uy * L * t + ny * (off + bow))

    c.setStrokeColor(black)
    c.setLineCap(1)
    c.setLineWidth(0.022 * s)
    p = c.beginPath()
    p.moveTo(*at(0, 0))
    for k in range(1, 21):
        p.lineTo(*at(0.42 * k / 20, 0))
    c.drawPath(p, stroke=1, fill=0)

    def width(t):
        u = (t - 0.30) / 0.70
        return 0.25 * L * math.sin(math.pi * u) ** 0.8 * (0.35 + 0.65 * u) if 0 <= u <= 1 else 0

    pts = [at(0.30 + 0.70 * k / 80, width(0.30 + 0.70 * k / 80)) for k in range(81)]
    pts += [at(0.30 + 0.70 * k / 80, -width(0.30 + 0.70 * k / 80)) for k in range(80, -1, -1)]
    c.setFillColor(black)
    _fill_poly(c, pts)
    c.setLineWidth(0.006 * s)
    for k in range(6):
        t = 0.36 + 0.05 * k
        for side in (1, -1):
            x0, y0 = at(t, side * width(t) * 0.8)
            x1, y1 = at(t + 0.09, side * (width(t) + 0.045 * L))
            c.line(x0, y0, x1, y1)
    ex, ey = at(0.74, 0)
    c.setFillColor(white)
    if abs(ux) > 0.7:
        c.ellipse(ex - 0.15 * L, ey - 0.12 * L, ex + 0.15 * L, ey + 0.12 * L, stroke=0, fill=1)
    else:
        c.circle(ex, ey, 0.135 * L, stroke=0, fill=1)
    c.setFillColor(black)
    c.circle(ex, ey, 0.075 * L, stroke=0, fill=1)
    c.setFillColor(white)
    c.circle(ex + 0.02 * L * ux, ey + 0.02 * L * uy, 0.02 * L, stroke=0, fill=1)


def draw_q_icon(c, x, y, s):
    """Q icon v4 with tail B in a box of size s whose bottom-left is (x, y); centre at (x+0.42s, y+0.58s)."""
    cx, cy = x + 0.42 * s, y + 0.58 * s
    _chakra(c, cx, cy, s)
    _face(c, cx, cy, s)
    _feather(c, cx + 0.24 * s, cy - 0.30 * s, s, math.radians(-35), 0.56)


# ---------------------------------------------------------------- the card

def _draw_account_id(c, x, y, state_code):
    """O_AS_IND/ [ code - initials ] <state>. [ D / T / V ]  -- boxes empty, guides grey."""
    h = 5.0 * mm
    cx = x
    c.setFillColor(black)
    c.setFont(MONO, 7.6)
    c.drawString(cx, y + 1.5 * mm, COUNTRY_PREFIX)
    cx += pdfmetrics.stringWidth(COUNTRY_PREFIX, MONO, 7.6) + 0.5 * mm
    w1 = 15.5 * mm
    _boxes(c, cx, y, 1, w=w1, h=h)
    _guide(c, cx + w1 * 0.58, y, h, "-")
    cx += w1 + 0.8 * mm
    prefix = state_code + "."
    c.setFillColor(black)
    c.setFont(MONO, 7.6)
    c.drawString(cx, y + 1.5 * mm, prefix)
    cx += pdfmetrics.stringWidth(prefix, MONO, 7.6) + 0.5 * mm
    w2 = 82 * mm - cx
    _boxes(c, cx, y, 1, w=w2, h=h)
    _guide(c, cx + w2 * 0.30, y, h, "/")
    _guide(c, cx + w2 * 0.60, y, h, "/")


def _draw_card(c, labels, font, state_code, qr):
    """One card, drawn with its bottom-left corner at (0, 0). Positions are the frozen v8A spec."""
    def at(x, y):
        return x * mm, y * mm

    c.setFillColor(white)
    c.rect(0, 0, CARD_W, CARD_H, stroke=0, fill=1)
    c.saveState()
    clip = c.beginPath()
    clip.roundRect(1.2 * mm, 1.2 * mm, CARD_W - 2.4 * mm, CARD_H - 2.4 * mm, 2.5 * mm)
    c.clipPath(clip, stroke=0, fill=0)
    _draw_globe(c, *at(54, 25), 26 * mm)
    c.restoreState()
    _draw_border(c)

    # Q icon, top-left, on a soft white halo so the globe lines never cut through it (no box).
    icon = 11.4
    c.setFillColor(white)
    c.circle(*at(3.4 + 0.42 * icon, 39.4 + 0.58 * icon), 0.46 * icon * mm, stroke=0, fill=1)
    draw_q_icon(c, *at(3.4, 39.4), icon * mm)

    # Name
    _label(c, labels["name"], *at(16.5, 50.0), font, 5.8, bold=True)
    c.setStrokeColor(black)
    c.setLineWidth(0.6)
    c.line(*at(16.5, 45.2), *at(82, 45.2))

    # G / A / Z: printed letter + one empty box each (Z holds two letters)
    gx, gy = at(21.5, 39.4)
    for letter, w in (("G", 3.6), ("A", 3.6), ("Z", 6.0)):
        c.setFillColor(black)
        c.setFont(MONO, 8)
        c.drawString(gx, gy + 1.0 * mm, letter)
        gx += pdfmetrics.stringWidth(letter, MONO, 8) + 0.6 * mm
        _boxes(c, gx, gy, 1, w=w * mm, h=3.8 * mm)
        gx += w * mm + 4.0 * mm

    # Public ID: 12 boxes, groups of 4
    _label(c, labels["public_id"], *at(4, 36.8), font, 5.8, bold=True)
    _boxes(c, *at(21.5, 32.4), 12, gap_every=4)

    # Account ID
    _label(c, labels["account_id"], *at(4, 29.4), font, 5.8, bold=True)
    _draw_account_id(c, *at(21.5, 25.0), state_code)

    # Date / time and Referral / Volunteer ID lines (kept 5 mm clear of the bottom edge)
    mx = 35.6
    _label(c, labels["datetime"], *at(mx, 21.0), font, 4.6, width=(63.4 - mx) * mm)
    c.setStrokeColor(black)
    c.setLineWidth(0.5)
    c.line(*at(mx, 16.0), *at(63.4, 16.0))
    _label(c, labels["ref"], *at(mx, 12.2), font, 4.6, width=(63.4 - mx) * mm)
    c.line(*at(mx, 7.2), *at(63.4, 7.2))

    # Agent stamp box (dashed): 29.4 x 19.6 mm so every council stamp (28 x 17 mm) fits
    sx, sy = at(4.0, 4.4)
    sw, sh = 29.4 * mm, 19.6 * mm
    c.setFillColor(white)
    c.rect(sx, sy, sw, sh, stroke=0, fill=1)
    c.setDash(1.4, 1.1)
    c.setLineWidth(0.5)
    c.setStrokeColor(black)
    c.rect(sx, sy, sw, sh, stroke=1, fill=0)
    c.setDash()
    _label(c, labels["stamp"], sx + 1.0 * mm, sy + sh - 0.8 * mm, font, 4.0, width=sw - 2 * mm)

    # QR, caption and wordmark, bottom-right
    qs = 15.6 * mm
    qx, qy = at(82 - 15.6, 9.2)
    c.drawImage(qr, qx, qy, qs, qs)
    _label(c, labels["scan"], qx - 3 * mm, qy - 0.4 * mm, font, 4.5, width=qs + 6 * mm, align=1)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 5.2)
    c.drawRightString(82 * mm, 4.6 * mm, "qumanity.in")

    # Closing: the brand mantra only (2026-12-26), black bold Devanagari on every card language,
    # centred under the Referral line. Never translated.
    brand_core.draw_pdf_mantra(c, mx * mm + (63.4 - mx) * mm / 2, 3.2 * mm, 5.6, width=(63.4 - mx) * mm)


def _crop_marks(c, left, bottom):
    c.setStrokeColor(black)
    c.setLineWidth(0.3)
    length = 4 * mm
    xs = [left + i * CARD_W for i in range(COLS + 1)]
    ys = [bottom + j * CARD_H for j in range(ROWS + 1)]
    for x in xs:
        c.line(x, bottom - 2 * mm - length, x, bottom - 2 * mm)
        c.line(x, ys[-1] + 2 * mm, x, ys[-1] + 2 * mm + length)
    for y in ys:
        c.line(left - 2 * mm - length, y, left - 2 * mm, y)
        c.line(xs[-1] + 2 * mm, y, xs[-1] + 2 * mm + length, y)


def render_blank_sheet(state_code: str, lang: str | None = None, count: int = CARDS_PER_PAGE,
                       qr_url: str = START_URL) -> bytes:
    """An A4 PDF of blank Standard Q-Cards for one state's batch.

    `count` is rounded up to whole sheets of 10. `lang` defaults to the state's card language.
    Raises ValueError for an unknown state, an unavailable language or a count outside
    1..MAX_CARDS, and RuntimeError when the language's script can't be shaped."""
    if state_code not in states():
        raise ValueError(f"Unknown state '{state_code}'")
    if lang is None:
        lang = default_lang(state_code)
    if lang not in CARD_LANGS:
        raise ValueError(f"Card language '{lang}' is not available")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_CARDS:
        raise ValueError(f"Number of cards must be between 1 and {MAX_CARDS}")
    font = card_font(lang)
    labels = CARD_LABELS[lang]
    pages = pages_for(count)

    page_w, page_h = A4
    left = (page_w - COLS * CARD_W) / 2
    bottom = (page_h - ROWS * CARD_H) / 2
    buf = io.BytesIO()
    c = pdfcanvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setTitle(f"Qumanity blank Standard Q-Cards - {state_code} - {lang}")
    c.setAuthor("Qumanity")
    # The card is drawn once as a reusable form, then placed 10 times on every sheet.
    c.beginForm("qcard")
    _draw_card(c, labels, font, state_code, _qr_image(qr_url))
    c.endForm()
    for page in range(pages):
        for i in range(COLS):
            for j in range(ROWS):
                c.saveState()
                c.translate(left + i * CARD_W, bottom + j * CARD_H)
                c.doForm("qcard")
                c.restoreState()
        _crop_marks(c, left, bottom)
        c.setFont("Helvetica", 6.5)
        c.setFillGray(0.45)
        c.drawString(left, bottom - 9 * mm,
                     f"Qumanity blank Standard Q-Cards  |  {state_code}  |  {lang}  |  "
                     f"sheet {page + 1} of {pages}  |  single-sided: leave the back blank")
        c.showPage()
    c.save()
    return buf.getvalue()
