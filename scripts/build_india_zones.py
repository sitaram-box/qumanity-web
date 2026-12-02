"""Builds static/data/india_zones.geojson -- India's 5 zones as single outlines, merged from the
37 state polygons in static/data/india_states.geojson by their qm_zone_id (2026-12-02, homepage
redesign Step 2). The homepage hero map (static/js/home_hero_map.js) draws these as the bold
zone borders on top of the state fills.

A one-time build step, not a runtime one: the output is committed, and the app never imports
shapely. Re-run only if india_states.geojson changes:

    pip install shapely        # build-time only, deliberately not in requirements.txt
    python3 scripts/build_india_zones.py

Read-only on every source file. Zone ids, names and colours are copied straight from the state
features (qm_zone_id / qm_zone_name / qm_zone_color) -- no geography id is created or changed.
"""
from __future__ import annotations

import json
import os
import sys
from collections import OrderedDict

try:
    from shapely.geometry import MultiPolygon, Polygon, mapping, shape
    from shapely.ops import unary_union
except ImportError:
    sys.exit("shapely is required to build the zone outlines: pip install shapely")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "static", "data", "india_states.geojson")
OUT = os.path.join(ROOT, "static", "data", "india_zones.geojson")
# Closes hairline gaps between neighbouring states so a zone merges into one shape instead of
# keeping slivers along shared borders. ~10 m at India's latitudes -- invisible at map scale.
SNAP = 0.0001
DECIMALS = 4  # ~11 m; keeps the file small
# Drops vertices closer than ~300 m to the line -- far below one pixel at the hero map's zoom,
# and it keeps the file well under the state file's size. Outlines only, never used for lookup.
SIMPLIFY = 0.003


def _round(coords):
    if isinstance(coords[0], (int, float)):
        return [round(coords[0], DECIMALS), round(coords[1], DECIMALS)]
    return [_round(c) for c in coords]


def _drop_sliver_holes(geom, other_zone_shapes):
    """Keeps a hole only where a state from ANOTHER zone really sits (Delhi, Chandigarh,
    Puducherry, Dadra and Nagar Haveli / Daman and Diu are Central-zone enclaves). Every other
    hole is a hairline gap between two same-zone states that the snap didn't close -- dropped."""
    def keep(ring):
        hole = Polygon(ring)
        return any(o.intersection(hole).area > 0.5 * hole.area for o in other_zone_shapes)
    parts = list(getattr(geom, "geoms", [geom]))
    cleaned = [Polygon(p.exterior, [i for i in p.interiors if keep(i)]) for p in parts]
    return cleaned[0] if len(cleaned) == 1 else MultiPolygon(cleaned)


def main() -> None:
    with open(SRC, encoding="utf-8") as fh:
        states = json.load(fh)

    zones: "OrderedDict[str, dict]" = OrderedDict()
    for feat in states["features"]:
        props = feat["properties"]
        zone = zones.setdefault(props["qm_zone_id"], {
            "props": {"qm_zone_id": props["qm_zone_id"], "qm_zone_name": props["qm_zone_name"],
                      "qm_zone_color": props["qm_zone_color"], "state_count": 0},
            "shapes": [],
        })
        zone["props"]["state_count"] += 1
        zone["shapes"].append(shape(feat["geometry"]).buffer(0))

    features = []
    for zone_id in sorted(zones):
        z = zones[zone_id]
        merged = unary_union([s.buffer(SNAP, join_style="mitre") for s in z["shapes"]]).buffer(-SNAP, join_style="mitre")
        others = [sh for zid, oz in zones.items() if zid != zone_id for sh in oz["shapes"]]
        merged = _drop_sliver_holes(merged, others).simplify(SIMPLIFY, preserve_topology=True)
        geom = mapping(merged)
        features.append({"type": "Feature", "properties": z["props"],
                         "geometry": {"type": geom["type"], "coordinates": _round(geom["coordinates"])}})

    out = {"type": "FeatureCollection",
           "_source": "Merged by qm_zone_id from static/data/india_states.geojson by scripts/build_india_zones.py",
           "features": features}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
        fh.write("\n")
    total = sum(f["properties"]["state_count"] for f in features)
    print(f"Wrote {OUT}: {len(features)} zones from {total} states, {os.path.getsize(OUT) // 1024} KB")
    for f in features:
        p = f["properties"]
        print(f"  {p['qm_zone_id']:8} {p['qm_zone_name']:20} {p['state_count']:>2} states  {f['geometry']['type']}")


if __name__ == "__main__":
    main()
