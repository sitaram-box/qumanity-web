#!/usr/bin/env python3
"""Build Zones and States for every country outside the 10 Public Account countries.

Plan "Zones and states for every country" (owner approved G0-G8 as recommended, 28 Dec 2026):

  * State = the country's first-level division as listed in ISO 3166-2 (read through the
    `pycountry` package, already in requirements.txt). Where that first level is only a
    "geographical" grouping (Indonesia, Cabo Verde, ...), the next level is used instead.
  * Names and middle points come from Natural Earth admin-1 (1:10m, public domain). Where
    Natural Earth is older than ISO (Kenya's 47 counties, Ghana's 16 regions, ...), the ISO
    name is used and the point is taken from the Natural Earth units that make up the state,
    or from scripts/world_states_overrides.json.
  * Zones (owner rule, 28 Dec 2026): North, East, West, South; a fifth, Central, only for a
    country of 2 million km2 or more with 10 or more states (G6). A zone with no state is never
    made. A country with no states gets one state named after itself, in one zone, Central (G3).
  * IDs: zone "<ISO3>/<N|E|W|S|C>", state "<ISO3>.<ISO 3166-2 ending>", or "<ISO3>.<n>"
    (numbered in English A-Z order) where there is no ISO code. The 3-letter start never clashes
    with India's zone codes (ES, SS, WS, NS, CS) or the neighbours' 2-letter state IDs.
  * Hand decisions (G4 regions, G5 duplicate rows, G8 French overseas, zone fixes after the
    hand check) live in scripts/world_states_overrides.json, never in code.

This script never writes Qumanity_Master.json. It writes:
  --out       the derived file static/data/world_states.json (same shape as
              subcontinent_states.json: countries -> zones -> states)
  --ops       the ops file that `scripts/edit_master_location.py world-batch` applies to a master
  --evidence  a folder with one CSV row per state and one per country, for review

Usage:
  python3 scripts/build_world_states.py --ne-admin1 /path/ne_10m_admin_1_states_provinces.geojson \\
      [--out static/data/world_states.json] [--ops scripts/world_states_ops.json] [--evidence DIR]
  python3 scripts/build_world_states.py --ne-admin1 ... --check   # exit 1 if --out would change

The Natural Earth admin-1 file (40 MB) is not kept in the repository. Download it from
https://github.com/nvkelso/natural-earth-vector (geojson/ne_10m_admin_1_states_provinces.geojson);
its SHA-256 must equal NE_ADMIN1_SHA256 below, so every build reads the same data.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import math
import re
import statistics
import sys
import unicodedata
from pathlib import Path

import pycountry

BASE = Path(__file__).resolve().parent.parent
WORLD_FILE = BASE / "static" / "data" / "global_countries.json"
SUBCONTINENT_STATES_FILE = BASE / "static" / "data" / "subcontinent_states.json"
SUBCONTINENT_DISTRICTS_FILE = BASE / "static" / "data" / "subcontinent_districts.json"
NE_ADMIN0_FILE = BASE / "scripts" / "_ne_50m_admin_0_countries.geojson"
OVERRIDES_FILE = BASE / "scripts" / "world_states_overrides.json"
DEFAULT_OUT = BASE / "static" / "data" / "world_states.json"

NE_ADMIN1_SHA256 = "22d0e3ad85eb3e27f17cabf8ba2d50e554fbc27a87796ff891d958185da62fb5"
FORMAT_VERSION = 1

# The 10 Public Account countries keep their own data (subcontinent_states.json).
TEN = ("O_AS_IND", "O_AS_NPL", "O_AS_BTN", "O_AS_BGD", "O_AS_MMR",
       "O_AS_LKA", "O_AS_PAK", "O_AS_BLC", "O_AS_AFG", "O_AS_MDV")

ZONES = ("N", "E", "W", "S", "C")
ZONE_WORD = {"N": "North", "E": "East", "W": "West", "S": "South", "C": "Central"}
CENTRAL_MIN_AREA_KM2 = 2_000_000
CENTRAL_MIN_STATES = 10
CENTRAL_RADIUS = 0.5          # share of the median distance from the country's middle
GEOGRAPHICAL_TYPES = {"Geographical region", "Geographical unit", "Geographical entity"}

# Natural Earth uses its own codes for a few countries.
NE_CODE = {"PSE": "PSX", "SSD": "SDS", "XKX": "KOS"}

ID_PART = re.compile(r"^[A-Z0-9]{1,4}$")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def clean_iso_name(name: str) -> str:
    """ISO names carry a second spelling in brackets ("Catalunya [Cataluña]"). Keep the first."""
    name = re.sub(r"\s*\[.*?\]\s*", "", name).strip()
    return name.split(", ")[0] if ", " in name else name


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ring_area_km2(ring) -> float:
    r = 6371.0
    total = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        total += math.radians(x2 - x1) * (2 + math.sin(math.radians(y1)) + math.sin(math.radians(y2)))
    return abs(total * r * r / 2)


def load_admin0():
    """{ISO3: (label_lon, label_lat, area_km2)} from the 1:50m country file already in scripts/."""
    data = json.loads(NE_ADMIN0_FILE.read_text(encoding="utf-8"))
    out = {}
    for f in data["features"]:
        p, geom = f["properties"], f["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        area = sum(ring_area_km2(pl[0]) - sum(ring_area_km2(h) for h in pl[1:]) for pl in polys)
        for key in (p["ADM0_A3"], p["GU_A3"], p["ISO_A3"]):
            if key and key != "-99":
                out.setdefault(key, (p["LABEL_X"], p["LABEL_Y"], area))
    return out


def world_rows():
    world = json.loads(WORLD_FILE.read_text(encoding="utf-8"))
    for cont in world["continents"]:
        for c in cont["countries"]:
            yield cont["id"], c


def existing_ids() -> set[str]:
    ids = set()
    states = json.loads(SUBCONTINENT_STATES_FILE.read_text(encoding="utf-8"))
    for c in states["countries"]:
        ids.add(c["id"])
        for z in c.get("zones", []):
            ids.add(z["id"])
            for s in z.get("states", []):
                ids.add(s["id"])
    districts = json.loads(SUBCONTINENT_DISTRICTS_FILE.read_text(encoding="utf-8"))
    for sid, entry in (districts.get("states") or {}).items():
        ids.add(sid)
        for d in entry.get("districts", []):
            ids.add(d["id"])
            for t in d.get("tehsils", []):
                ids.add(t["id"])
    for _, c in world_rows():
        ids.add(c["id"])
    return ids


def _state_entry(s: dict) -> dict:
    """The derived file's state: id and name, plus its middle point when known (registration uses
    it as the place of birth for the kundali, like the 10 countries' states). The master keeps
    only id and name."""
    out = {"id": s["id"], "name": s["name"]}
    if s.get("lat") is not None:
        out["lat"], out["lng"] = round(s["lat"], 4), round(s["lon"], 4)
    return out


def top_of(sd, first_codes):
    while sd is not None and sd.code not in first_codes and sd.parent_code:
        sd = pycountry.subdivisions.get(code=sd.parent_code)
    return sd.code if sd is not None and sd.code in first_codes else None


def build(ne_admin1: Path, overrides: dict):
    if sha256(ne_admin1) != NE_ADMIN1_SHA256:
        sys.exit(f"{ne_admin1}: SHA-256 is not the pinned Natural Earth file {NE_ADMIN1_SHA256}")
    ne = [f["properties"] for f in json.loads(ne_admin1.read_text(encoding="utf-8"))["features"]]
    admin0 = load_admin0()
    world_codes = {}
    for _, c in world_rows():
        world_codes.setdefault(c["code"], c["name"])
    a2_of_world = {}
    for code in world_codes:
        pc = pycountry.countries.get(alpha_3=code)
        if pc:
            a2_of_world[pc.alpha_2] = code

    skip_rows = set(overrides.get("skip_rows", {}))
    drop_codes = set(overrides.get("drop_units", {}))
    replace = overrides.get("replace_states", {})
    points = overrides.get("points", {})
    zone_fix = overrides.get("zone_fix", {})
    names = overrides.get("names", {})
    by_name_only = set(overrides.get("match_by_name_only", {}))

    countries, rows, flags_out = [], [], []
    seen = set()
    for cont_id, c in world_rows():
        cid, code = c["id"], c["code"]
        if cid in TEN or cid in skip_rows or cid in seen:
            continue
        seen.add(cid)
        flags = []
        pc = pycountry.countries.get(alpha_3=code)
        ne_key = NE_CODE.get(code, code)
        ne_units = [p for p in ne if p["adm0_a3"] == ne_key
                    and not (p["gu_a3"] and p["gu_a3"] not in (ne_key, code) and p["gu_a3"] in world_codes)]
        if not ne_units:
            ne_units = [p for p in ne if p["gu_a3"] == code]
        by_code = {}
        if code not in by_name_only:
            # A code that Natural Earth gives to two units is not trusted (it says nothing about
            # which unit is the ISO one); those states are matched by name below.
            code_count = collections.Counter(p["iso_3166_2"] for p in ne_units if p["iso_3166_2"])
            for p in ne_units:
                if p["iso_3166_2"] and code_count[p["iso_3166_2"]] == 1:
                    by_code[p["iso_3166_2"]] = p
        by_name = {}
        for p in ne_units:
            for n in (p["name"], p["name_en"], p["gn_name"]):
                if n:
                    by_name.setdefault(norm(n), p)

        states = []   # dicts: key, name, iso, type, lat, lon, zone(optional)
        rule = ""
        if code in replace:
            rule = "replaced by official regions (overrides)"
            for i, s in enumerate(replace[code]["states"]):
                states.append({"key": s.get("key"), "name": s["name"], "iso": s.get("iso", ""),
                               "type": replace[code].get("type", "Region"), "lat": s.get("lat"),
                               "lon": s.get("lon"), "zone": s["zone"]})
            flags.append(replace[code].get("why", "official regions"))
        else:
            subs = (pycountry.subdivisions.get(country_code=pc.alpha_2) or []) if pc else []
            first = [s for s in subs if s.parent_code is None]
            rule = "ISO 3166-2 first level"
            if first and all(s.type in GEOGRAPHICAL_TYPES for s in first):
                kids = [s for s in subs if s.parent_code in {f.code for f in first}]
                if kids:
                    first, rule = kids, "ISO 3166-2 second level (first level is only geographical)"
            own = []  # units that are their own country row are listed in drop_units (G8)
            dropped = [s for s in first if s.code in drop_codes]
            if dropped:
                flags.append("left out (overrides): " + ", ".join(s.code for s in dropped))
            first = [s for s in first if s not in own and s not in dropped]
            first_codes = {s.code for s in first}
            members = collections.defaultdict(list)
            for p in ne_units:
                ic = p["iso_3166_2"] or ""
                sd = pycountry.subdivisions.get(code=ic) if ic and "~" not in ic else None
                t = top_of(sd, first_codes) if sd else None
                if t:
                    members[t].append(p)
            # A Natural Earth unit gives its name and point to one state only: by ISO code first,
            # then by name, and a unit that already belongs to another state by code (or was taken
            # by name) is never reused (e.g. "Viangchan" is both LA-VT and LA-VI in ISO).
            taken = {id(by_code[s.code]) for s in first if s.code in by_code}
            for s in first:
                p = by_code.get(s.code)
                if not p:
                    p = by_name.get(norm(clean_iso_name(s.name)))
                    if p is not None and id(p) in taken:
                        p = None
                    if p is not None:
                        taken.add(id(p))
                ps = [p] if p else members.get(s.code, [])
                name = names.get(s.code) or (p["name_en"] or p["name"] if p else clean_iso_name(s.name))
                lat = statistics.mean(x["latitude"] for x in ps) if ps else None
                lon = statistics.mean(x["longitude"] for x in ps) if ps else None
                if s.code in points:
                    lat, lon = points[s.code]
                states.append({"key": s.code, "name": name, "iso": s.code, "type": s.type,
                               "lat": lat, "lon": lon, "source": "Natural Earth" if p else
                               ("Natural Earth parts" if ps else "ISO 3166-2 name")})
            if not first:
                rule = "no subdivisions: one state = the whole country"
                states = [{"key": None, "name": c["name"], "iso": "", "type": "Whole country",
                           "lat": None, "lon": None, "zone": "C"}]

        # IDs
        numbered = sorted((s for s in states if not s.get("iso")), key=lambda s: norm(s["name"]))
        for i, s in enumerate(numbered, 1):
            s["id"] = f"{code}.{i}"
        for s in states:
            if s.get("iso"):
                suffix = s["iso"].split("-", 1)[1]
                if not ID_PART.match(suffix):
                    sys.exit(f"{s['iso']}: ISO ending not usable as an ID part")
                s["id"] = f"{code}.{suffix}"

        # Zones
        lab = admin0.get(ne_key) or admin0.get(code)
        area = lab[2] if lab else 0.0
        big = area >= CENTRAL_MIN_AREA_KM2 and len(states) >= CENTRAL_MIN_STATES
        placed = [s for s in states if s.get("lat") is not None and not s.get("zone")]
        if len(states) == 1:
            states[0]["zone"] = "C"
        elif placed:
            ref_lon = lab[0] if lab else placed[0]["lon"]
            rel = [((s["lon"] - ref_lon + 540) % 360) - 180 for s in placed]
            mid_lon = ref_lon + statistics.median(rel)
            mid_lat = statistics.median(s["lat"] for s in placed)
            coslat = math.cos(math.radians(mid_lat))
            for s in placed:
                dx = (((s["lon"] - mid_lon + 540) % 360) - 180) * coslat
                dy = s["lat"] - mid_lat
                s["dist"] = math.hypot(dx, dy)
                ang = math.degrees(math.atan2(dy, dx)) % 360
                s["zone"] = "N" if 45 <= ang < 135 else "W" if 135 <= ang < 225 else "S" if 225 <= ang < 315 else "E"
            if big:
                med = statistics.median(s["dist"] for s in placed)
                for s in placed:
                    if s["dist"] < CENTRAL_RADIUS * med:
                        s["zone"] = "C"
        for s in states:
            if s["id"] in zone_fix:
                s["zone"] = zone_fix[s["id"]]
                s["hand"] = True
        missing = [s["id"] for s in states if not s.get("zone")]
        if missing:
            flags.append("NO ZONE (add to zone_fix or points): " + ", ".join(missing))
        if not big and any(s.get("zone") == "C" for s in states) and len(states) > 1:
            flags.append("Central used in a country that is not big")

        zones = []
        for z in ZONES:
            zs = sorted((s for s in states if s.get("zone") == z), key=lambda s: norm(s["name"]))
            if zs:
                zname = ZONE_WORD[z] if len(states) == 1 else f"{ZONE_WORD[z]} {c['name']}"
                zones.append({"id": f"{code}/{z}", "name": zname,
                              "states": [_state_entry(s) for s in zs]})
        countries.append({"id": cid, "code": code, "name": c["name"], "continent": cont_id,
                          "labels": {"zone": "Zone", "state": "State"}, "zones": zones})
        for s in states:
            rows.append({"continent": cont_id, "country_id": cid, "country": c["name"],
                         "zone": ZONE_WORD.get(s.get("zone"), "?"), "zone_id": f"{code}/{s.get('zone')}",
                         "state_id": s["id"], "state": s["name"], "iso_3166_2": s.get("iso", ""),
                         "type": s.get("type", ""), "name_source": s.get("source", "overrides"),
                         "zone_by_hand": "yes" if s.get("hand") or code in replace else ""})
        zc = collections.Counter(s.get("zone") for s in states)
        flags_out.append({"continent": cont_id, "country_id": cid, "code": code, "name": c["name"],
                          "rule": rule, "states": len(states), "area_km2": round(area),
                          "central_zone": "yes" if big else "", **{ZONE_WORD[z]: zc[z] for z in ZONES},
                          "flags": "; ".join(flags)})
    return countries, rows, flags_out


def validate(countries):
    problems = []
    old = existing_ids()
    seen = set()
    for c in countries:
        names_seen, points_seen = {}, {}
        if not c["zones"]:
            problems.append(f"{c['id']}: no zones")
        for z in c["zones"]:
            for i in [z["id"]] + [s["id"] for s in z["states"]]:
                if i in seen:
                    problems.append(f"duplicate id {i}")
                if i in old:
                    problems.append(f"id {i} already exists")
                seen.add(i)
            if not z["id"].startswith(c["code"] + "/"):
                problems.append(f"{z['id']}: zone id does not start with {c['code']}/")
            for s in z["states"]:
                if s["name"] in names_seen:
                    problems.append(f"{c['id']}: two states named {s['name']!r} ({names_seen[s['name']]}, {s['id']})")
                names_seen[s["name"]] = s["id"]
                if s.get("lat") is not None:
                    pt = (s["lat"], s["lng"])
                    if pt in points_seen:
                        problems.append(f"{c['id']}: {points_seen[pt]} and {s['id']} have the same point")
                    points_seen[pt] = s["id"]
                if not re.match(rf"^{c['code']}\.[A-Z0-9]{{1,4}}$", s["id"]):
                    problems.append(f"{s['id']}: bad state id")
    return problems


def ops_from(countries):
    return {"format": "qumanity-world-zones-states", "version": FORMAT_VERSION,
            "ne_admin1_sha256": NE_ADMIN1_SHA256,
            "countries": [{"id": c["id"], "zones": [{"id": z["id"], "name": z["name"],
                                                     "states": [{"id": s["id"], "name": s["name"]} for s in z["states"]]}
                                                    for z in c["zones"]]}
                          for c in countries]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ne-admin1", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--ops", type=Path)
    ap.add_argument("--evidence", type=Path)
    ap.add_argument("--check", action="store_true", help="exit 1 if --out would change; write nothing")
    args = ap.parse_args(argv)

    overrides = json.loads(OVERRIDES_FILE.read_text(encoding="utf-8"))
    countries, rows, summary = build(args.ne_admin1, overrides)
    problems = validate(countries)
    no_zone = [r for r in summary if "NO ZONE" in r["flags"]]
    if problems or no_zone:
        for p in problems:
            print("PROBLEM:", p)
        for r in no_zone:
            print("PROBLEM:", r["code"], r["flags"])
        return 1

    derived = {"id": "O", "name": "Earth", "format_version": FORMAT_VERSION,
               "source": "Natural Earth admin-1 1:10m (public domain), checked against ISO 3166-2. "
                         "Zones are Qumanity's own grouping, not official divisions.",
               "ne_admin1_sha256": NE_ADMIN1_SHA256, "countries": countries}
    text = json.dumps(derived, ensure_ascii=False, indent=1) + "\n"
    if args.check:
        same = args.out.exists() and args.out.read_text(encoding="utf-8") == text
        print("world_states.json is up to date" if same else "world_states.json would change")
        return 0 if same else 1
    args.out.write_text(text, encoding="utf-8")
    if args.ops:
        args.ops.write_text(json.dumps(ops_from(countries), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.evidence:
        args.evidence.mkdir(parents=True, exist_ok=True)
        for name, data in (("states_by_zone.csv", rows), ("country_summary.csv", summary)):
            with open(args.evidence / name, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
                w.writeheader()
                w.writerows(data)
    n_states = sum(len(z["states"]) for c in countries for z in c["zones"])
    n_zones = sum(len(c["zones"]) for c in countries)
    print(f"{len(countries)} countries, {n_zones} zones, {n_states} states -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
