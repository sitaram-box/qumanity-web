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


OUT_COLOUR = ROOT / "static" / "images" / "vedic" / "earth-subcontinent-colour.svg"
# Owner 27 Dec 2026 (ocean homepage): ocean light blue, land light brown, sub-continent light yellow.
LAND_BROWN, LAND_EDGE = "#D8C29C", "#BFA57C"     # other countries: light brown
SUB_YELLOW, SUB_EDGE = "#FAEAB4", "#E9CF78"      # the Indian sub-continent: light haldi yellow (unchanged)
GRID_BLUE, RIM_BLUE = "#B7D7EE", "#8FBCE0"       # lat/long lines and the rim on the ocean
# The Earth's ocean: light blue in the middle, darker towards the edge, where the page's CSS mask
# fades it into the homepage's deep ocean so the two oceans join with no hard rim.
OCEAN_STOPS = (("0", "#A9D3F0"), ("0.6", "#7FB6E0"), ("0.9", "#3F7CB2"), ("1", "#1D4F82"))


def filled(points):  # noqa: D401
    """A closed ring for filling: points on the far side are pulled to the edge of the globe, so a
    country cut by the horizon is filled up to the horizon instead of across it."""
    out = []
    for x, y, vis in points:
        if not vis:
            n = math.hypot(x, y) or 1.0
            x, y = x / n, y / n
        out.append(f"{C + x * R:.1f},{C - y * R:.1f}")
    return ("M" + "L".join(out) + "Z") if len(out) > 2 else ""


HOME_CENTRE = (80.0, 12.0)   # lon, lat at the globe's centre: the whole sub-continent just above the middle


def _parts(geom):
    """Shapely geometry -> list of rings (exterior and holes), each a list of (lon, lat)."""
    polys = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
    out = []
    for p in polys:
        if p.is_empty or p.geom_type != "Polygon":
            continue
        out.append(list(p.exterior.coords))
        out += [list(r.coords) for r in p.interiors]
    return out


def build_colour() -> str:
    """Homepage-only copy (owner 2026-12-26): the Earth turned so the whole Indian sub-continent sits
    just above the globe's middle; since 27 Dec on a light-blue ocean, other countries light brown,
    the sub-continent light yellow. India is drawn from india_outline.geojson (the app's India map: all of Jammu & Kashmir
    and Ladakh, including the areas under Pakistani and Chinese control, and Arunachal Pradesh),
    and every neighbour's shape has India cut out of it, so no line crosses India's own outline.
    The blank Q-Card and About keep the grey original."""
    from shapely.geometry import shape
    lon0, lat0 = HOME_CENTRE
    proj = lambda lo, la: ortho(lo, la, lon0, lat0)
    with open(DATA / "world_borders.geojson", encoding="utf-8") as fh:
        world = json.load(fh)["features"]
    with open(DATA / "subcontinent_countries.geojson", encoding="utf-8") as fh:
        sub_iso = {f["properties"]["iso3"] for f in json.load(fh)["features"]}
    with open(DATA / "india_outline.geojson", encoding="utf-8") as fh:
        india = shape(json.load(fh)["features"][0]["geometry"]).buffer(0)
    grid = [path([proj(lon, la) for la in range(-90, 91, 3)]) for lon in range(-180, 180, 20)]
    grid += [path([proj(lo, lat) for lo in range(-180, 181, 3)]) for lat in range(-60, 90, 20)]
    grey_fill, grey_line, sub_fill, sub_line = [], [], [], []
    shapes = [("IND", india)] + [(f["properties"]["iso3"], shape(f["geometry"]).buffer(0).difference(india))
                                 for f in world if f["properties"]["iso3"] != "IND"]
    for iso, g in shapes:
        in_sub = iso in sub_iso
        for ring in _parts(g):
            pts = [proj(lo, la) for lo, la in ring]
            if not any(v for _x, _y, v in pts) or len(ring) < 4:
                continue
            (sub_fill if in_sub else grey_fill).append(filled(pts))
            (sub_line if in_sub else grey_line).append(path([proj(lo, la) if la < 75 else (0, 0, False) for lo, la in ring]))
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in OCEAN_STOPS)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" aria-hidden="true">'
        '<defs><clipPath id="g"><circle cx="500" cy="500" r="500"/></clipPath>'
        f'<radialGradient id="oc" cx="45%" cy="40%" r="60%">{stops}</radialGradient></defs>'
        '<circle cx="500" cy="500" r="500" fill="url(#oc)"/>'
        '<g clip-path="url(#g)" fill="none" stroke-linejoin="round">'
        f'<path stroke="{GRID_BLUE}" stroke-width="1.2" d="{"".join(grid)}"/>'
        f'<path fill="{LAND_BROWN}" fill-rule="evenodd" d="{"".join(grey_fill)}"/>'
        f'<path stroke="{LAND_EDGE}" stroke-width="1.1" d="{"".join(grey_line)}"/>'
        f'<path fill="{SUB_YELLOW}" d="{"".join(sub_fill)}"/>'
        f'<path stroke="{SUB_EDGE}" stroke-width="1.2" d="{"".join(sub_line)}"/>'
        f'</g><circle cx="500" cy="500" r="498" fill="none" stroke="{RIM_BLUE}" stroke-width="2"/></svg>\n')

if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes)")
    OUT_COLOUR.write_text(build_colour(), encoding="utf-8")
    print(f"wrote {OUT_COLOUR.relative_to(ROOT)} ({OUT_COLOUR.stat().st_size} bytes)")
