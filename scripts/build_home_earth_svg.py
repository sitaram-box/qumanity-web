#!/usr/bin/env python3
"""Builds static/images/vedic/earth-subcontinent.svg: the faint Earth behind the homepage
(UI/UX Phase 1, 2026-12-26).

It is the same picture as the blank Q-Card's background (q_card_blank._draw_globe): an
orthographic Earth centred on the Indian sub-continent, a 20-degree graticule, country outlines,
and the sub-continent as one light-grey shape with no inner borders. Same data files, same
projection, same greys, drawn as SVG instead of into a PDF. Re-run if the data files change:

    python3 scripts/build_home_earth_svg.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "static" / "data"
OUT = ROOT / "static" / "images" / "vedic" / "earth-subcontinent.svg"
R = C = 500  # radius and centre in a 1000 x 1000 box


def ortho(lon, lat, lon0=80.0, lat0=-30.0):
    """q_card_blank._ortho, unchanged: (x, y, visible), x and y in -1..1 with y up."""
    l, p, l0, p0 = map(math.radians, (lon, lat, lon0, lat0))
    cosc = math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l - l0)
    x = math.cos(p) * math.sin(l - l0)
    y = math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l - l0)
    return x, y, cosc >= 0


def rings(geom):
    return geom["coordinates"] if geom["type"] == "Polygon" else [r for poly in geom["coordinates"] for r in poly]


def path(points, close=False):
    """Visible runs only. A run also breaks on a long jump (a ring crossing the far side or the
    180th meridian), so no straight chord is drawn across the globe."""
    out, last = [], None
    for x, y, vis in points:
        if not vis:
            last = None
            continue
        px, py = C + x * R, C - y * R
        jump = last is not None and math.hypot(px - last[0], py - last[1]) > 60
        out.append(("M" if last is None or jump else "L") + f"{px:.1f},{py:.1f}")
        last = (px, py)
    d = "".join(out)
    return d + "Z" if close and d else d


def build() -> str:
    with open(DATA / "world_borders.geojson", encoding="utf-8") as fh:
        world = json.load(fh)["features"]
    with open(DATA / "subcontinent_countries.geojson", encoding="utf-8") as fh:
        sub = json.load(fh)["features"]
    grid = [path([ortho(lon, la) for la in range(-90, 91, 3)]) for lon in range(-180, 180, 20)]
    grid += [path([ortho(lo, lat) for lo in range(-180, 181, 3)]) for lat in range(-60, 90, 20)]
    borders = [path([ortho(*pt[:2]) if pt[1] < 66 else (0, 0, False) for pt in ring[::3]])
               for f in world for ring in rings(f["geometry"])]
    land = [path([ortho(*pt[:2]) for pt in ring], close=True)
            for f in sub for ring in rings(f["geometry"]) if len(ring) > 8]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" aria-hidden="true">'
        '<defs><clipPath id="g"><circle cx="500" cy="500" r="500"/></clipPath></defs>'
        '<g clip-path="url(#g)" fill="none" stroke-linejoin="round">'
        f'<path stroke="#EFEDE7" stroke-width="1.2" d="{"".join(grid)}"/>'
        f'<path stroke="#E6E3DC" stroke-width="1.3" d="{"".join(borders)}"/>'
        f'<path fill="#ECE9E2" stroke="#E2DFD7" stroke-width="1.2" d="{"".join(land)}"/>'
        '</g><circle cx="500" cy="500" r="498" fill="none" stroke="#E2DFD7" stroke-width="2"/></svg>\n')


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes)")
