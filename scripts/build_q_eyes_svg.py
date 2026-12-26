#!/usr/bin/env python3
"""Builds templates/partials/_q_eyes.svg.html: the Q icon v4 (black, peacock-feather tail) as an
inline SVG for the homepage (UI/UX Phase 1, 2026-12-26).

The homepage needs the icon inline, not as an <img>, because the eyes move: the pupils turn a
little towards the field being typed in and the eyes close while the PIN box has focus
(static/js/home_signin.js, static/css/home.css). So each eye is its own group:

    <g class="qe-eye"> white disc, then <g class="qe-pupil"> black pupil + glint </g> </g>

Geometry is the approved Q icon v4 drawing (option B, "feather black", 22 Dec 2026) ported from
the design file's reportlab calls to SVG paths, unchanged in shape and proportion. Re-run after
any change to the icon art:

    python3 scripts/build_q_eyes_svg.py
"""
from __future__ import annotations

import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "templates" / "partials" / "_q_eyes.svg.html"
S = 1000.0                      # drawing size; the design file's `s`
CX, CY = 0.42 * S, 0.58 * S     # chakra centre, y up (flipped once, on the outer group)
INK, PAPER = "#111111", "#FFFFFF"
# Owner 26 Dec 2026: chakra edge and peacock-feather tail red; the ring between chakra and face, the
# U tilak and the space inside the feather's eye yellow (haldi gold, the site highlight); face stays ink.
RED, GOLD = "#A52019", "#F2B705"


def f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def pts(points) -> str:
    return "M" + "L".join(f"{f(x)},{f(y)}" for x, y in points) + "Z"


def chakra(blades: int = 20) -> str:
    r_in, r_out, r_tip = 0.385 * S, 0.415 * S, 0.50 * S
    w = 2 * math.pi / blades
    d = []
    for i in range(blades):
        a = i * w
        base0 = (CX + r_out * math.cos(a), CY + r_out * math.sin(a))
        base1 = (CX + r_out * math.cos(a + w * 0.62), CY + r_out * math.sin(a + w * 0.62))
        ta = a + w * 1.05
        tip = (CX + r_tip * math.cos(ta), CY + r_tip * math.sin(ta))
        back = (CX + (r_out + 0.035 * S) * math.cos(a + w * 0.50), CY + (r_out + 0.035 * S) * math.sin(a + w * 0.50))
        d.append(pts([base0, back, tip, base1]))
    ro = r_out + 0.002 * S
    ring = (f"M{f(CX + ro)},{f(CY)}A{f(ro)},{f(ro)} 0 1 0 {f(CX - ro)},{f(CY)}A{f(ro)},{f(ro)} 0 1 0 {f(CX + ro)},{f(CY)}Z"
            f"M{f(CX + r_in)},{f(CY)}A{f(r_in)},{f(r_in)} 0 1 1 {f(CX - r_in)},{f(CY)}A{f(r_in)},{f(r_in)} 0 1 1 {f(CX + r_in)},{f(CY)}Z")
    return (f'<path fill="{RED}" d="{"".join(d)}"/><path fill="{RED}" fill-rule="evenodd" d="{ring}"/>'
            f'<circle cx="{f(CX)}" cy="{f(CY)}" r="{f(r_in)}" fill="{GOLD}"/>')


def face() -> str:
    out = [f'<circle cx="{f(CX)}" cy="{f(CY)}" r="{f(0.352 * S)}" fill="{INK}"/>']
    er = 0.140 * S
    for side, dx in (("l", -0.165), ("r", 0.165)):
        ex, ey = CX + dx * S, CY - 0.045 * S
        out.append(
            f'<g class="qe-eye qe-eye-{side}">'
            f'<circle cx="{f(ex)}" cy="{f(ey)}" r="{f(er)}" fill="{PAPER}"/>'
            f'<g class="qe-pupil">'
            f'<circle cx="{f(ex)}" cy="{f(ey)}" r="{f(er * 0.46)}" fill="{INK}"/>'
            f'<circle cx="{f(ex + er * 0.17)}" cy="{f(ey + er * 0.17)}" r="{f(er * 0.11)}" fill="{PAPER}"/>'
            f'</g></g>')
    # Urdhva Pundra: a tall, narrow white U on the forehead
    ux, uy, uw, uh = CX, CY + 0.075 * S, 0.032 * S, 0.195 * S
    out.append(f'<path fill="none" stroke="{GOLD}" stroke-width="{f(0.030 * S)}" '
               f'd="M{f(ux - uw)},{f(uy + uh)}L{f(ux - uw)},{f(uy + uw)}'
               f'A{f(uw)},{f(uw)} 0 0 1 {f(ux + uw)},{f(uy + uw)}L{f(ux + uw)},{f(uy + uh)}"/>')
    return "".join(out)


def feather(bx: float, by: float, ang: float, length: float, bend: float = 0.18) -> str:
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    L = length * S

    def at(t, off):
        bow = bend * L * math.sin(math.pi * t) * 0.5
        return (bx + ux * L * t + nx * (off + bow), by + uy * L * t + ny * (off + bow))

    def width(t):
        u = (t - 0.30) / 0.70
        return 0.25 * L * math.sin(math.pi * u) ** 0.8 * (0.35 + 0.65 * u) if 0 <= u <= 1 else 0

    shaft = "M" + "L".join(f"{f(x)},{f(y)}" for x, y in (at(0.42 * k / 20, 0) for k in range(21)))
    vane = [at(0.30 + 0.70 * k / 80, width(0.30 + 0.70 * k / 80)) for k in range(81)]
    vane += [at(0.30 + 0.70 * k / 80, -width(0.30 + 0.70 * k / 80)) for k in range(80, -1, -1)]
    barbs = []
    for k in range(6):
        t = 0.36 + 0.05 * k
        for side in (1, -1):
            x0, y0 = at(t, side * width(t) * 0.8)
            x1, y1 = at(t + 0.09, side * (width(t) + 0.045 * L))
            barbs.append(f"M{f(x0)},{f(y0)}L{f(x1)},{f(y1)}")
    ex, ey = at(0.74, 0)
    eye = (f'<ellipse cx="{f(ex)}" cy="{f(ey)}" rx="{f(0.15 * L)}" ry="{f(0.12 * L)}" fill="{GOLD}"/>' if abs(ux) > 0.7
           else f'<circle cx="{f(ex)}" cy="{f(ey)}" r="{f(0.135 * L)}" fill="{GOLD}"/>')
    return (f'<path fill="none" stroke="{RED}" stroke-width="{f(0.022 * S)}" stroke-linecap="round" d="{shaft}"/>'
            f'<path fill="{RED}" d="{pts(vane)}"/>'
            f'<path fill="none" stroke="{RED}" stroke-width="{f(0.006 * S)}" d="{"".join(barbs)}"/>'
            + eye +
            f'<circle cx="{f(ex)}" cy="{f(ey)}" r="{f(0.075 * L)}" fill="{INK}"/>'
            f'<circle cx="{f(ex + 0.02 * L * ux)}" cy="{f(ey + 0.02 * L * uy)}" r="{f(0.02 * L)}" fill="{PAPER}"/>')


def build() -> str:
    # Drawing bounds, y up: the blade tips reach 0.5 s round the centre, the feather runs down-right.
    x0, x1, y0, y1 = CX - 0.52 * S, CX + 0.84 * S, CY - 0.70 * S, CY + 0.52 * S
    w, h = x1 - x0, y1 - y0
    body = chakra() + face() + feather(CX + 0.24 * S, CY - 0.30 * S, math.radians(-35), 0.56)
    return (
        "{#- GENERATED by scripts/build_q_eyes_svg.py -- do not edit by hand. The Q icon v4 with movable\n"
        "    eyes, for the homepage. Pass q_eyes_label (already translated text) or it stays decorative. -#}\n"
        f'<svg class="qe" viewBox="0 0 {f(w)} {f(h)}" xmlns="http://www.w3.org/2000/svg" focusable="false"'
        ' {% if q_eyes_label %}role="img" aria-label="{{ q_eyes_label }}"{% else %}aria-hidden="true"{% endif %}>'
        f'<g transform="matrix(1 0 0 -1 {f(-x0)} {f(y1)})">{body}</g></svg>\n')


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(OUT.parent.parent.parent)} ({OUT.stat().st_size} bytes)")
