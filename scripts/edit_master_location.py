#!/usr/bin/env python3
"""Safe, narrow, single-record editor for the canonical Qumanity_Master.json, 2026-11.

This is the missing tool identified in docs/location_architecture_decision.md: the existing
one-off correction scripts in this directory (scripts/add_navi_mumbai_locations.py,
scripts/add_ganesh_pura_tri_nagar.py, scripts/migrate_haryana_location_ids.py,
scripts/fix_haryana_districts.py) each write Qumanity_Master.json directly, each with its own
bespoke backup convention -- real, working, but each a fresh one-off. This tool generalizes that
same safety pattern (backup, SHA-256 verify, atomic write, dry-run by default) into one reusable
command, for the common case of adding, renaming, or removing exactly ONE location record.

It does NOT perform or enable bulk deduplication. Removing a duplicate requires the SAME kind of
real, read-only reference audit `scripts/dedupe_bawana_tehsil.py` did for Bawana -- this tool
automates exactly that audit as a safety gate, but still refuses any removal with a live
reference, and still requires a human to have already decided which of a duplicate pair survives
(this tool never picks a survivor). The 74 Tehsil-level and 15 Village-level duplicate groups
found by scripts/audit_all_india_duplicates.py are NOT touched by this tool and are not
authorized for removal here -- see docs/india_dedup_migration_plan.md (AWAITING APPROVAL).

ID CONVENTION (established by inspecting the real Master JSON and the existing add-location
scripts, not invented): a location's own id suffix is hexadecimal, uppercase, 1-indexed (no
leading zero, never "0"), counting 1,2,...,9,A,B,...,F,10,11,...  -- i.e. ordinary hex counting
starting at 1. A new "add" must supply an explicit id; this tool validates it matches
<parent_id>.<hex_suffix> and is not already in use -- it never invents the next free suffix for
you, since picking the "right" next id is a decision, not a mechanical default.

OPERATIONS:
  add     -- insert a new record (State/District/Tehsil/Village) under an existing parent.
  rename  -- change an existing record's own `name` field only. The id, parent, and children are
             never touched by rename.
  remove  -- delete an existing record, ONLY if it has zero children and zero live references
             anywhere in the application database (see --help's own safety-gate description).

  reparent -- (2026-12-14, India revenue-geography plan Phase A) move ONE Tehsil to its real
             District. The tehsil gets a NEW id under the new district (the dot-suffix convention
             geography_core relies on), its old id is retired into location_id_history first, and
             its villages keep their own ids. Every catalogued reference is re-pointed in the same
             database transaction (members' saved locations get the new tehsil AND district).
             (2026-12-15) reparent --category Village moves ONE village to another tehsil with its
             id UNCHANGED (no --new-id, no crosswalk row: nothing is retired). The master record,
             india_villages.tehsil_id and every saved location whose village is this one follow;
             refused if a village of the same name already sits under the new tehsil.
  merge    -- (same date) retire ONE Tehsil or Village into a surviving record of the same level.
             A merged tehsil's villages move under the survivor with their ids unchanged; a merged
             village's row is removed and its id resolves to the survivor through the crosswalk.

  batch    -- (2026-12-22, Phase E prerequisite) many VILLAGE adds and/or village reparents from one
             CSV (header: op,category,id,name,parent,evidence; op = add | reparent, category =
             Village). Every row is checked first (parent tehsil exists, id format, id not in use
             and never retired, no same-name village under the target, no id twice), each row
             against the master as it will be after the rows before it; a row already done (same
             id under the same tehsil) is skipped, so a re-run after a stop continues. Then
             india_villages rows for the adds and the re-pointing for the moves run in ONE database
             transaction, the master is written ONCE, and the search index is rebuilt once. Any
             refused row or database error -> nothing is written. Ids never change, so no crosswalk
             row. Applying needs --approved-by and --evidence; --log writes one line per row.
  add --category Village now goes through the same path with one row, so the new village also
             gets its india_villages row (before 2026-12-22 only the master was written).

  world-batch -- (2026-12-29, plan "Zones and states for every country", owner approved G0-G8)
             adds Zones and States to the countries OUTSIDE the 10 Public Account countries, from the
             ops file scripts/build_world_states.py writes (--ops; kept in the repo as
             scripts/world_states_ops.json). Only those country objects are
             re-written, in the file's own formatting, so it works on the compact Mac master and on
             production's pretty-printed one; India and the 9 neighbours stay byte-identical and the
             dry run prints that check. Refuses any ID already in the master or in
             location_id_history. Nothing is retired, so no crosswalk rows. Applying needs
             --approved-by and --evidence, 3x the file size free on disk, and writes a backup and a
             log next to the master. Logic: scripts/world_zones_splice.py.

reparent/merge never pick a survivor or an id for you, need --approved-by and --evidence to apply,
refuse any id that is (or ever was) in location_id_history, refuse --apply while any column the
reference catalogue does not know still holds the id (location_history_core.sweep_unlisted), and
refuse a wallet that holds Qoins on both sides (that needs a ledger transfer, not a relabel).
District/State moves are not supported here: they come with the per-state Phase D migrations.

Usage:
    python3 scripts/edit_master_location.py add    --category village --id CS.DL.3.4.99 --name "New Village" --parent CS.DL.3.4 [--master PATH] [--apply]
    python3 scripts/edit_master_location.py rename --category tehsil  --id CS.DL.3.4 --name "Bawana (renamed)" [--master PATH] [--apply]
    python3 scripts/edit_master_location.py remove --category village --id CS.DL.3.4.99 [--master PATH] [--apply]
    python3 scripts/edit_master_location.py reparent --category Tehsil --id NS.HR.8.5 --parent NS.HR.C --new-id NS.HR.C.3 \
        --evidence "LGD subdistrict 408 (Jhajjar 64)" [--approved-by NAME --apply]
    python3 scripts/edit_master_location.py reparent --category Village --id NS.HR.3.6.3 --parent NS.HR.I.1 \
        --evidence "LGD village 59450, subdistrict Panipat 375" [--approved-by NAME --apply]
    python3 scripts/edit_master_location.py merge --category Tehsil --id CS.DL.7.14 --into CS.DL.7.4 \
        --evidence "same assembly seat imported twice" [--approved-by NAME --apply]
    python3 scripts/edit_master_location.py batch --ops puri_villages.csv --log /tmp/puri_log.csv \
        --evidence "LGD 2026-12-08, Phase E Puri" [--approved-by NAME --apply]
    python3 scripts/edit_master_location.py world-batch --ops scripts/world_states_ops.json \
        --evidence "Natural Earth admin-1 + ISO 3166-2, plan G0-G8" [--approved-by NAME --apply]

Dry-run for reparent/merge also performs the database re-pointing inside a transaction and rolls
it back, so the printed row counts are the exact ones --apply would change.

Dry-run by default (prints the full plan and every validation result, writes nothing). Pass
--apply only once the dry-run output looks correct.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import import_india_villages as iiv  # noqa: E402 -- reuses the established Master-path resolver
import audit_all_india_duplicates as audit  # noqa: E402 -- reuses normalize_name(), not reinvented
sys.path.insert(0, str(ROOT))
import location_history_core as lhc  # noqa: E402 -- crosswalk + reference catalogue (Phase A)

CATEGORY_CHILD_KEY = {"State": "Districts", "District": "tehsils", "Tehsil": "villages", "Village": None}
CATEGORY_PARENT_OF = {"District": "State", "Tehsil": "District", "Village": "Tehsil"}  # State has no parent category here
ID_SUFFIX_RE = re.compile(r"^[1-9A-F][0-9A-F]*$")  # hex, uppercase, 1-indexed, no leading zero -- see module docstring

REFERENCE_QUERIES = [
    # (description, SQL template with one '?' placeholder for the id)
    ("qpunch_addresses.location_id", "SELECT COUNT(*) FROM qpunch_addresses WHERE location_id = ?"),
    ("qpunch_queue_messages.location_id", "SELECT COUNT(*) FROM qpunch_queue_messages WHERE location_id = ?"),
    ("announcements.location_id", "SELECT COUNT(*) FROM announcements WHERE location_id = ?"),
    ("collective_karma.location_id", "SELECT COUNT(*) FROM collective_karma WHERE location_id = ?"),
    ("collective_karma_log.location_id", "SELECT COUNT(*) FROM collective_karma_log WHERE location_id = ?"),
    ("election_cycles.village_id", "SELECT COUNT(*) FROM election_cycles WHERE village_id = ?"),
    ("location_elements.location_id", "SELECT COUNT(*) FROM location_elements WHERE location_id = ?"),
    ("profile_change_requests.location_id", "SELECT COUNT(*) FROM profile_change_requests WHERE location_id = ?"),
    ("recognition_stars.location_id", "SELECT COUNT(*) FROM recognition_stars WHERE location_id = ?"),
    ("reports.location_id", "SELECT COUNT(*) FROM reports WHERE location_id = ?"),
    ("subgroups.village_id", "SELECT COUNT(*) FROM subgroups WHERE village_id = ?"),
    ("village_council.village_id", "SELECT COUNT(*) FROM village_council WHERE village_id = ?"),
    ("zone_sentiment.zone_id", "SELECT COUNT(*) FROM zone_sentiment WHERE zone_id = ?"),
    ("zone_sentiment_stats.zone_id", "SELECT COUNT(*) FROM zone_sentiment_stats WHERE zone_id = ?"),
    ("admin_export_log.location_id", "SELECT COUNT(*) FROM admin_export_log WHERE location_id = ?"),
    ("india_villages.tehsil_id", "SELECT COUNT(*) FROM india_villages WHERE tehsil_id = ?"),
]


def sha256_of(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_master(master_path: Path) -> dict:
    with open(master_path, encoding="utf-8") as f:
        return json.load(f)


def _india_tree(master: dict) -> dict:
    asia = next(c for c in master["Continents"] if c["name"] == "Asia")
    return next(c for c in asia["Countries"] if c.get("name") == "India")


def find_record(master: dict, category: str, record_id: str):
    """Returns (record_dict, parent_dict_or_None, siblings_list_or_None, zone_dict_or_None) for
    the given category/id, or (None, None, None, None) if not found. Walks only the India tree --
    this tool is India-scoped, matching scripts/audit_all_india_duplicates.py's own scope."""
    india = _india_tree(master)
    if category == "State":
        for zone in india.get("Zones", []):
            for state in zone.get("States", []):
                if state["id"] == record_id:
                    return state, zone, zone["States"], zone
        return None, None, None, None
    if category == "District":
        for zone in india.get("Zones", []):
            for state in zone.get("States", []):
                for d in state.get("Districts") or []:
                    if d["id"] == record_id:
                        return d, state, state.get("Districts"), zone
        return None, None, None, None
    if category == "Tehsil":
        for zone in india.get("Zones", []):
            for state in zone.get("States", []):
                for d in state.get("Districts") or []:
                    for t in d.get("tehsils") or []:
                        if t["id"] == record_id:
                            return t, d, d.get("tehsils"), zone
        return None, None, None, None
    if category == "Village":
        for zone in india.get("Zones", []):
            for state in zone.get("States", []):
                for d in state.get("Districts") or []:
                    for t in d.get("tehsils") or []:
                        for v in t.get("villages") or []:
                            if v["id"] == record_id:
                                return v, t, t.get("villages"), zone
        return None, None, None, None
    raise ValueError(f"Unknown category {category!r}")


def validate_id_format(record_id: str, parent_id: str | None) -> str | None:
    """Returns an error string, or None if valid. Checks the hex-suffix convention and (for a
    child category) that the id is genuinely <parent_id>.<suffix>."""
    if parent_id is not None:
        prefix = parent_id + "."
        if not record_id.startswith(prefix):
            return f"id {record_id!r} does not start with the required parent prefix {prefix!r}"
        suffix = record_id[len(prefix):]
    else:
        suffix = record_id.rsplit(".", 1)[-1]
    if not ID_SUFFIX_RE.match(suffix):
        return (f"id suffix {suffix!r} does not match the established convention (hex, "
                f"uppercase, 1-indexed, e.g. 1, 2, ..., 9, A, B, ..., F, 10, 11, ...)")
    return None


def check_duplicate_would_result(siblings: list, new_name: str, exclude_id: str | None = None) -> str | None:
    """Reuses audit_all_india_duplicates.normalize_name() -- the one duplicate definition this
    project uses, not a second one. Returns an error string, or None if no duplicate would
    result."""
    norm = audit.normalize_name(new_name)
    for sib in siblings or []:
        if exclude_id is not None and sib["id"] == exclude_id:
            continue
        if audit.normalize_name(sib.get("name", "")) == norm:
            return (f"would create a duplicate: sibling {sib['id']!r} is already named "
                    f"{sib['name']!r} (normalized: {norm!r})")
    return None


def _structured_user_location_refs(db_path: Path, record_id: str) -> dict:
    """Read-only, structured (never substring) check against users/account_ids -- same method
    scripts/dedupe_bawana_tehsil.py already validated against the real denormalization false-
    positive this project has. Returns counts; never prints a user's own data."""
    if not db_path.is_file():
        return {"error": f"database not found at {db_path}"}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    out = {"users_eligible": 0, "users_ineligible": 0, "account_ids": 0, "provisional_locations": 0}
    for row in conn.execute("SELECT present_location_json, birth_location_json, is_demo, is_removed FROM users"):
        hit = False
        for blob_name in ("present_location_json", "birth_location_json"):
            raw = row[blob_name]
            if not raw:
                continue
            try:
                loc = json.loads(raw)
            except Exception:
                continue
            for level in ("village", "tehsil", "district", "state"):
                node = loc.get(level) or {}
                if isinstance(node, dict) and node.get("id") == record_id:
                    hit = True
        if hit:
            if row["is_demo"] or row["is_removed"]:
                out["users_ineligible"] += 1
            else:
                out["users_eligible"] += 1
    for row in conn.execute("SELECT present_location_json FROM account_ids"):
        raw = row["present_location_json"]
        if not raw:
            continue
        try:
            loc = json.loads(raw)
        except Exception:
            continue
        for level in ("village", "tehsil", "district", "state"):
            node = loc.get(level) or {}
            if isinstance(node, dict) and node.get("id") == record_id:
                out["account_ids"] += 1
    try:
        out["provisional_locations"] = conn.execute(
            "SELECT COUNT(*) FROM provisional_locations WHERE parent_verified_tehsil_id = ? OR parent_verified_state_id = ?",
            (record_id, record_id),
        ).fetchone()[0]
    except sqlite3.OperationalError:
        pass  # table may not exist in every environment this tool could run against
    conn.close()
    return out


def audit_references(db_path: Path, record_id: str) -> dict:
    """The full, read-only reference audit a 'remove' must pass. mode=ro -- physically cannot
    write. Returns {"total_references": int, "detail": {...}}."""
    result = {"structured": _structured_user_location_refs(db_path, record_id), "plain_columns": {}}
    if not db_path.is_file():
        return result
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    for label, sql in REFERENCE_QUERIES:
        try:
            count = conn.execute(sql, (record_id,)).fetchone()[0]
        except sqlite3.OperationalError:
            count = None  # table/column not present in this environment -- reported, not hidden
        result["plain_columns"][label] = count
    conn.close()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    catalogue = lhc.count_references(conn, [record_id])
    result["catalogue"] = {f"{t}.{c}": v.get(record_id, 0) for (t, c, how), v in catalogue.items()
                           if how not in ("missing", "keep", "self")}
    result["unlisted"] = {f"{t}.{c}": v for (t, c), v in lhc.sweep_unlisted(conn, [record_id]).items()}
    conn.close()
    structured = result["structured"]
    total = (0 if "error" in structured else
              structured["users_eligible"] + structured["account_ids"] + structured["provisional_locations"])
    total += sum(c for c in result["plain_columns"].values() if isinstance(c, int))
    total += sum(sum(v.values()) for v in result["unlisted"].values())
    result["total_eligible_references"] = total
    result["total_ineligible_references"] = structured.get("users_ineligible", 0) if "error" not in structured else 0
    return result


def plan_add(master: dict, args) -> dict:
    existing, _, _, _ = find_record(master, args.category, args.id)
    if existing is not None:
        return {"ok": False, "reason": f"id {args.id!r} already exists"}
    retired = _crosswalk_row(getattr(args, "_db_path", None), args.id)
    if retired:
        return {"ok": False, "reason": f"id {args.id!r} is a retired id in location_id_history "
                                        f"(now {retired['surviving_id']!r}); retired ids are never reused"}
    if args.category == "State":
        return {"ok": False, "reason": "adding a new State/UT is not supported by this tool -- that is a structural change, not a narrow edit"}
    parent_category = CATEGORY_PARENT_OF[args.category]
    parent, _, _, _ = find_record(master, parent_category, args.parent)
    if parent is None:
        return {"ok": False, "reason": f"parent {args.parent!r} ({parent_category}) not found"}
    id_err = validate_id_format(args.id, args.parent)
    if id_err:
        return {"ok": False, "reason": id_err}
    child_key = CATEGORY_CHILD_KEY[parent_category]
    siblings = parent.get(child_key) or []
    dup_err = check_duplicate_would_result(siblings, args.name)
    if dup_err:
        return {"ok": False, "reason": dup_err}
    new_record = {"id": args.id, "name": args.name}
    if args.category != "Village":
        new_record[CATEGORY_CHILD_KEY[args.category]] = []
    return {"ok": True, "op": "add", "category": args.category, "parent": parent,
            "parent_child_key": child_key, "new_record": new_record}


def plan_rename(master: dict, args) -> dict:
    record, parent, siblings, _ = find_record(master, args.category, args.id)
    if record is None:
        return {"ok": False, "reason": f"id {args.id!r} ({args.category}) not found"}
    dup_err = check_duplicate_would_result(siblings, args.name, exclude_id=args.id)
    if dup_err:
        return {"ok": False, "reason": dup_err}
    return {"ok": True, "op": "rename", "category": args.category, "record": record,
            "old_name": record["name"], "new_name": args.name}


def plan_remove(master: dict, args, db_path: Path) -> dict:
    record, parent, siblings, _ = find_record(master, args.category, args.id)
    if record is None:
        return {"ok": False, "reason": f"id {args.id!r} ({args.category}) not found"}
    child_key = CATEGORY_CHILD_KEY[args.category]
    children = (record.get(child_key) or []) if child_key else []
    if children:
        return {"ok": False, "reason": f"refuses to remove: {len(children)} child record(s) still exist "
                                        f"under {args.id!r} -- reconcile children first (see docs/india_dedup_migration_plan.md)"}
    refs = audit_references(db_path, args.id)
    if refs["total_eligible_references"] > 0:
        return {"ok": False, "reason": f"refuses to remove: {refs['total_eligible_references']} real, eligible "
                                        f"reference(s) found -- see detail below", "reference_detail": refs}
    return {"ok": True, "op": "remove", "category": args.category, "record": record,
            "parent": parent, "siblings": siblings, "reference_detail": refs}


def _crosswalk_row(db_path, location_id):
    """The location_id_history row for an id (any status), or None. Read-only; a database without
    the table (before migration 064) simply has no retired ids."""
    if not db_path or not Path(db_path).is_file():
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return lhc.row_for(conn, location_id)
    finally:
        conn.close()


def _master_ids(master: dict) -> set:
    ids = set()
    india = _india_tree(master)
    for zone in india.get("Zones", []):
        for state in zone.get("States", []):
            ids.add(state["id"])
            for d in state.get("Districts") or []:
                ids.add(d["id"])
                for t in d.get("tehsils") or []:
                    ids.add(t["id"])
                    for v in t.get("villages") or []:
                        ids.add(v["id"])
    return ids


def plan_reparent_village(master: dict, args, db_path: Path) -> dict:
    """A village moves to another tehsil with its id UNCHANGED (village ids do not encode their
    parent: india_villages.tehsil_id is the link). Nothing is retired, so no crosswalk row."""
    record, old_parent, old_siblings, _ = find_record(master, "Village", args.id)
    if record is None:
        return {"ok": False, "reason": f"village {args.id!r} not found"}
    if args.new_id and args.new_id != args.id:
        return {"ok": False, "reason": "a village keeps its id when it moves; leave out --new-id"}
    new_parent, new_district, _, _ = find_record(master, "Tehsil", args.parent)
    if new_parent is None:
        return {"ok": False, "reason": f"new parent tehsil {args.parent!r} not found"}
    if old_parent["id"] == new_parent["id"]:
        return {"ok": False, "reason": f"{args.id!r} is already under {args.parent!r}"}
    row = _crosswalk_row(db_path, args.id)
    if row:
        return {"ok": False, "reason": f"{args.id!r} is in location_id_history "
                                        f"(-> {row['surviving_id']!r}, {row['approval_status']})"}
    loose = lambda n: re.sub(r"[^0-9a-z]", "", audit.normalize_name(n or ""))  # noqa: E731
    same = [v["id"] for v in new_parent.get("villages") or [] if loose(v.get("name")) == loose(record.get("name"))]
    if same:
        return {"ok": False, "reason": f"a village named {record['name']!r} already exists under {args.parent!r} "
                                        f"({', '.join(same)}); decide merge or separate first"}
    _, old_district, _, _ = find_record(master, "Tehsil", old_parent["id"])
    return {"ok": True, "op": "reparent", "category": "Village", "record": record, "old_parent": old_parent,
            "old_district": old_district, "old_siblings": old_siblings, "new_parent": new_parent,
            "new_district": new_district, "moved": record, "crosswalk": [], "ids": [args.id],
            "tehsil": (new_parent["id"], new_parent["name"]),
            "district": (new_district["id"], new_district["name"])}


def plan_reparent(master: dict, args, db_path: Path) -> dict:
    if args.category == "Village":
        return plan_reparent_village(master, args, db_path)
    if args.category != "Tehsil":
        return {"ok": False, "reason": "reparent supports Tehsil and Village (District/State moves come with Phase D)"}
    record, old_parent, old_siblings, _ = find_record(master, "Tehsil", args.id)
    if record is None:
        return {"ok": False, "reason": f"tehsil {args.id!r} not found"}
    new_parent, _, _, _ = find_record(master, "District", args.parent)
    if new_parent is None:
        return {"ok": False, "reason": f"new parent district {args.parent!r} not found"}
    if old_parent["id"] == new_parent["id"]:
        return {"ok": False, "reason": f"{args.id!r} is already under {args.parent!r}"}
    id_err = validate_id_format(args.new_id, args.parent)
    if id_err:
        return {"ok": False, "reason": id_err}
    if args.new_id in _master_ids(master):
        return {"ok": False, "reason": f"new id {args.new_id!r} already exists in the master"}
    for cid in (args.id, args.new_id):
        row = _crosswalk_row(db_path, cid)
        if row:
            return {"ok": False, "reason": f"{cid!r} is already in location_id_history "
                                            f"(-> {row['surviving_id']!r}, {row['approval_status']})"}
    dup_err = check_duplicate_would_result(new_parent.get("tehsils"), args.name or record["name"])
    if dup_err:
        return {"ok": False, "reason": dup_err}
    moved = {**record, "id": args.new_id}
    if args.name:
        moved["name"] = args.name
    return {"ok": True, "op": "reparent", "category": "Tehsil", "record": record, "old_parent": old_parent,
            "old_siblings": old_siblings, "new_parent": new_parent, "moved": moved,
            "crosswalk": [dict(retired_id=args.id, surviving_id=args.new_id, category="Tehsil",
                               historical_name=record["name"], historical_parent_id=old_parent["id"],
                               surviving_parent_id=new_parent["id"])],
            "moves": {args.id: (args.new_id, moved["name"])},
            "parents": {args.new_id: (new_parent["id"], new_parent["name"])},
            "village_parent_moves": {args.id: args.new_id},
            "ids": [args.id]}


def plan_merge(master: dict, args, db_path: Path) -> dict:
    if args.category not in ("District", "Tehsil", "Village"):
        return {"ok": False, "reason": "merge supports District, Tehsil and Village"}
    record, parent, siblings, _ = find_record(master, args.category, args.id)
    if record is None:
        return {"ok": False, "reason": f"{args.category} {args.id!r} not found"}
    if args.category == "District" and record.get("tehsils"):
        # Phase D (2026-12-15): a district retires only once every tehsil has moved out (each move
        # has its own crosswalk row); the district's own row then only redirects old links
        return {"ok": False, "reason": f"district {args.id!r} still holds {len(record['tehsils'])} tehsil(s); "
                                        "move or retire them first"}
    survivor, s_parent, _, _ = find_record(master, args.category, args.into)
    if survivor is None:
        return {"ok": False, "reason": f"survivor {args.category} {args.into!r} not found"}
    if args.id == args.into:
        return {"ok": False, "reason": "an id cannot be merged into itself"}
    for cid in (args.id, args.into):
        row = _crosswalk_row(db_path, cid)
        if row:
            return {"ok": False, "reason": f"{cid!r} is already in location_id_history "
                                            f"(-> {row['surviving_id']!r}, {row['approval_status']})"}
    notes = []
    if parent["id"] != s_parent["id"]:
        notes.append(f"parents differ: {parent['id']} vs {s_parent['id']} (evidence required)")
    moving_children, clashes = [], []
    if args.category == "Tehsil":
        moving_children = record.get("villages") or []
        # spacing/punctuation-blind ("Ganesh Pura Tri Nagar" = "Ganesh Pura, Tri Nagar")
        loose = lambda n: re.sub(r"[^0-9a-z]", "", audit.normalize_name(n or ""))  # noqa: E731
        have = {loose(v.get("name", "")): v["id"] for v in survivor.get("villages") or []}
        for v in moving_children:
            k = loose(v.get("name", ""))
            if k in have:
                clashes.append((v["id"], v["name"], have[k]))
    return {"ok": True, "op": "merge", "category": args.category, "record": record, "parent": parent,
            "siblings": siblings, "survivor": survivor, "moving_children": moving_children,
            "name_clashes": clashes, "notes": notes,
            "crosswalk": [dict(retired_id=args.id, surviving_id=args.into, category=args.category,
                               historical_name=record["name"], historical_parent_id=parent["id"],
                               surviving_parent_id=s_parent["id"])],
            "moves": {args.id: (args.into, survivor["name"])},
            "parents": {},
            "village_parent_moves": {args.id: args.into} if args.category == "Tehsil" else {},
            "ids": [args.id]}


def apply_structural(master: dict, plan: dict) -> None:
    if plan["op"] == "reparent":
        plan["old_siblings"].remove(plan["record"])
        key = "villages" if plan["category"] == "Village" else "tehsils"
        plan["new_parent"].setdefault(key, []).append(plan["moved"])
    elif plan["op"] == "merge":
        if plan["category"] == "Tehsil":
            plan["survivor"].setdefault("villages", []).extend(plan["moving_children"])
        plan["siblings"].remove(plan["record"])


def db_phase(db_path: Path, plan: dict, args, *, apply: bool) -> dict:
    """Crosswalk rows + re-pointing in ONE transaction. Dry-run: performed then rolled back, so the
    counts are exact. Apply: committed only by the caller via the returned connection."""
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    report = {"references_before": {}, "unlisted": {}, "repointed": {}, "crosswalk_ids": []}
    ids = plan["ids"]
    for (t, c, how), v in lhc.count_references(conn, ids).items():
        if how == "missing":
            continue
        n = sum(v.values())
        if n:
            report["references_before"][f"{t}.{c} [{how}]"] = n
    report["unlisted"] = {f"{t}.{c}": v for (t, c), v in lhc.sweep_unlisted(conn, ids).items()}
    conn.execute("BEGIN IMMEDIATE")
    try:
        lhc.ensure_table(conn)
        for row in plan["crosswalk"]:
            rid = lhc.record_retirement(
                conn, **row, reason=args.reason or plan["op"], evidence_ref=args.evidence,
                approval_status="approved", approved_by=args.approved_by or "(dry run)",
                surviving_category=row["category"])
            report["crosswalk_ids"].append(rid)
        if plan["op"] == "reparent" and plan["category"] == "Village":
            report["repointed"] = lhc.repoint_village_parent(conn, plan["ids"][0], plan["tehsil"], plan["district"])
        else:
            report["repointed"] = lhc.repoint(conn, plan["moves"], plan["parents"], plan["village_parent_moves"])
        if plan["op"] == "merge" and plan["category"] == "Village":
            n = conn.execute("DELETE FROM india_villages WHERE id = ?", (plan["ids"][0],)).rowcount \
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'india_villages'").fetchone() else 0
            report["repointed"]["india_villages (merged village row removed)"] = n
        for row in plan["crosswalk"]:
            lhc.mark_effective(conn, row["retired_id"])
        # after: the retired ids must have no catalogued, re-pointable reference left
        left = {}
        for (t, c, how), v in lhc.count_references(conn, ids).items():
            if how in ("missing", "keep", "self") or plan["category"] == "Village" and plan["op"] == "reparent":
                continue  # a moved village keeps its id: its references stay on purpose
            if sum(v.values()):
                left[f"{t}.{c}"] = sum(v.values())
        report["left_after"] = left
    except Exception as exc:
        conn.execute("ROLLBACK")
        conn.close()
        report["error"] = f"{type(exc).__name__}: {exc}"
        return report
    if not apply:
        conn.execute("ROLLBACK")
        conn.close()
    else:
        report["_conn"] = conn
    return report


def _rebuild_search_index(db_path: Path) -> str:
    """After a village moves, the search index (and staff coverage, which reads the chain from it)
    must show the new parent. Its staleness signature only notices india_villages rows being added
    or removed, not a parent change, so the tool rebuilds the index file next to this database
    itself. Tehsil moves are different: their parent comes from the derived JSON files, which
    must be regenerated first (the index then rebuilds on its own when their digest changes)."""
    index_file = db_path.with_name(db_path.stem + ".search.db")
    if not index_file.exists():
        return f"no search index at {index_file}; the app builds one on its next start"
    old = os.environ.get("QM_SEARCH_INDEX_PATH")
    os.environ["QM_SEARCH_INDEX_PATH"] = str(index_file)
    try:
        import search_core
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            n = search_core.build_index(conn)
        finally:
            conn.close()
    finally:
        if old is None:
            os.environ.pop("QM_SEARCH_INDEX_PATH", None)
        else:
            os.environ["QM_SEARCH_INDEX_PATH"] = old
    return f"search index rebuilt ({n} places) at {index_file}"


def _backup_db(db_path: Path) -> Path:
    dest = db_path.with_name(f"{db_path.stem}.before_edit_master_location_"
                             f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{db_path.suffix}")
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(str(dest))
    src.backup(dst)
    dst.close()
    src.close()
    return dest


def run_structural(master: dict, master_path: Path, before_hash: str, db_path: Path, args) -> int:
    plan = plan_reparent(master, args, db_path) if args.op == "reparent" else plan_merge(master, args, db_path)
    print(f"\nOperation: {args.op} {args.category} {args.id!r}")
    if not plan["ok"]:
        print(f"BLOCKER: {plan['reason']}\n\nNo file was modified.")
        return 1
    if plan["op"] == "reparent" and plan["category"] == "Village":
        print(f"Master: move village {args.id!r} {plan['record']['name']!r} from tehsil {plan['old_parent']['id']} "
              f"{plan['old_parent']['name']!r} (district {plan['old_district']['id']}) to {plan['new_parent']['id']} "
              f"{plan['new_parent']['name']!r} (district {plan['new_district']['id']}); village id unchanged")
        print("Crosswalk row: none (no id is retired)")
        print("Search index: rebuilt by the tool right after --apply (not in a dry run)")
    elif plan["op"] == "reparent":
        print(f"Master: move tehsil {args.id!r} {plan['record']['name']!r} from district "
              f"{plan['old_parent']['id']} {plan['old_parent']['name']!r} to {plan['new_parent']['id']} "
              f"{plan['new_parent']['name']!r} as {args.new_id!r}; its {len(plan['record'].get('villages') or [])} "
              f"village(s) keep their ids")
    else:
        what = (f"{len(plan['moving_children'])} village(s) move under the survivor with ids unchanged"
                if plan["category"] == "Tehsil" else "the village row is removed" if plan["category"] == "Village"
                else "the empty district is removed")
        print(f"Master: merge {plan['category']} {args.id!r} {plan['record']['name']!r} into {args.into!r} "
              f"{plan['survivor']['name']!r}; {what}")
        for note in plan["notes"]:
            print(f"  NOTE: {note}")
        if plan["name_clashes"]:
            print(f"  {len(plan['name_clashes'])} moving village name(s) already exist under the survivor "
                  f"(NOT merged here; each needs its own village merge):")
            for vid, name, other in plan["name_clashes"]:
                print(f"    {vid} {name!r} = {other}")
    for row in plan["crosswalk"]:
        print(f"Crosswalk row: {row['retired_id']} -> {row['surviving_id']} ({row['category']}, "
              f"parent {row['historical_parent_id']} -> {row['surviving_parent_id']})")
    if not db_path.is_file():
        print(f"BLOCKER: database not found at {db_path}")
        return 2
    report = db_phase(db_path, plan, args, apply=False)
    print(f"\nDatabase: {db_path}")
    print(f"  References to {plan['ids']} before: {report['references_before'] or 'none'}")
    print(f"  Columns outside the catalogue holding the id: {report['unlisted'] or 'none'}")
    if "error" in report:
        print(f"BLOCKER: database step failed and was rolled back: {report['error']}")
        return 1
    print(f"  Re-pointed (dry run, rolled back): " +
          (", ".join(f"{k}={v}" for k, v in report["repointed"].items() if v) or "nothing to re-point"))
    print(f"  Catalogued references left on the retired id afterwards: {report['left_after'] or 'none'}")
    blockers = []
    if report["unlisted"]:
        blockers.append("the id is held by a column the reference catalogue does not know -- extend "
                        "location_history_core.REFERENCE_CATALOGUE first")
    if report["left_after"]:
        blockers.append("references would be left behind")
    if plan.get("notes") and not args.evidence:
        blockers.append("parents differ and no --evidence was given")
    if args.apply and not args.evidence:
        blockers.append("--evidence is required to apply")
    if args.apply and not args.approved_by:
        blockers.append("--approved-by is required to apply")
    if args.apply and not getattr(args, "_format_safe", True):
        blockers.append("this master's formatting would change on write (not compact JSON); use splice_india.py")
    for b in blockers:
        print(f"BLOCKER: {b}")
    if not args.apply:
        print("\nDry-run complete (no --apply given). No file and no database row was modified.")
        return 1 if blockers else 0
    if blockers:
        print("\nNo file was modified.")
        return 1

    if sha256_of(master_path) != before_hash:
        print("BLOCKER: master changed on disk since it was read -- refusing.", file=sys.stderr)
        return 2
    backup_path = master_path.with_name(
        f"{master_path.stem}.before_edit_master_location_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{master_path.suffix}")
    shutil.copy2(master_path, backup_path)
    if sha256_of(backup_path) != before_hash:
        print("BLOCKER: backup checksum mismatch -- refusing to proceed.", file=sys.stderr)
        return 2
    db_backup = _backup_db(db_path)
    print(f"\nBackups: {backup_path}\n         {db_backup}")

    apply_structural(master, plan)
    tmp_path = master_path.with_suffix(master_path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(master, ensure_ascii=False))
    with open(tmp_path, encoding="utf-8") as f:
        reparsed = json.load(f)
    if plan["op"] == "reparent" and plan["category"] == "Village":
        rec, par, _, _ = find_record(reparsed, "Village", args.id)
        bad = rec is None or par["id"] != plan["new_parent"]["id"]
    else:
        gone, _, _, _ = find_record(reparsed, plan["category"], args.id)
        target = args.new_id if plan["op"] == "reparent" else args.into
        there, _, _, _ = find_record(reparsed, plan["category"], target)
        bad = gone is not None or there is None
    if bad:
        tmp_path.unlink(missing_ok=True)
        print("BLOCKER: re-parsed master does not show the change -- nothing written.", file=sys.stderr)
        return 2

    report = db_phase(db_path, plan, args, apply=True)
    if "error" in report:
        tmp_path.unlink(missing_ok=True)
        print(f"BLOCKER: database step failed and was rolled back: {report['error']}")
        return 2
    conn = report.pop("_conn")
    conn.execute("COMMIT")
    conn.close()
    try:
        tmp_path.replace(master_path)
    except OSError as exc:
        shutil.copy2(db_backup, db_path)
        print(f"BLOCKER: could not replace the master ({exc}); database restored from {db_backup}.", file=sys.stderr)
        return 2
    print(f"Applied. SHA-256 after: {sha256_of(master_path)}")
    print("  Re-pointed: " + (", ".join(f"{k}={v}" for k, v in report["repointed"].items() if v) or "nothing"))
    if plan["op"] == "reparent" and plan["category"] == "Village":
        try:
            print("  " + _rebuild_search_index(db_path))
        except Exception as exc:  # the move itself is done; say so plainly
            print(f"WARNING: the village moved, but the search index rebuild failed ({exc}); "
                  "restart the app or run search_core.build_index() before relying on search/coverage")
        return 0
    print("NOTE: regenerate static/data/subcontinent_districts.json and india_districts_tehsils.json "
          "and rebuild the search index next; this tool does not do that automatically.")
    return 0


# ---------------------------------------------------------------------------------------------
# Village batch (2026-12-22, India geography Phase E prerequisite, owner decision PE-2).
#
# Phase E adds thousands of LGD villages and moves thousands of existing ones into newly added
# sub-district tehsils. Running each of those through the single-record path above rewrites the
# whole master and backs up the whole database once per village, and a village "add" there wrote
# only the master: india_villages (registration, search, coverage) never learned of it. The batch
# below does BOTH kinds of village op in one pass: every row is checked first against the master
# as it will look after the rows before it, then the database step (india_villages rows +
# catalogued re-pointing) runs in ONE transaction, then the master is written ONCE. Any failed
# check or database error -> nothing is written. Village ids never change here, so no op in a
# batch retires an id and none writes a crosswalk row.
# ---------------------------------------------------------------------------------------------

BATCH_FIELDS = ("op", "category", "id", "name", "parent", "evidence")
_loose_name = lambda n: re.sub(r"[^0-9a-z]", "", audit.normalize_name(n or ""))  # noqa: E731


def read_village_batch(path: Path) -> list:
    """Rows of a village batch CSV (header: op,category,id,name,parent,evidence). Blank lines and
    rows whose op starts with '#' are skipped. Values are stripped."""
    import csv
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in ("op", "category", "id", "parent") if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"batch file {path} is missing column(s): {', '.join(missing)}")
        for n, raw in enumerate(reader, 2):
            row = {k: (raw.get(k) or "").strip() for k in BATCH_FIELDS}
            if not row["op"] or row["op"].startswith("#"):
                continue
            row["line"] = n
            rows.append(row)
    return rows


def _india_village_index(master: dict):
    """tehsils: id -> (tehsil, district); villages: id -> (village, tehsil). One walk of the tree."""
    tehsils, villages = {}, {}
    india = _india_tree(master)
    for zone in india.get("Zones", []):
        for state in zone.get("States", []):
            for d in state.get("Districts") or []:
                for t in d.get("tehsils") or []:
                    tehsils[t["id"]] = (t, d)
                    for v in t.get("villages") or []:
                        villages[v["id"]] = (v, t)
    return tehsils, villages


def _retired_ids(db_path) -> set:
    """Every retired_id in location_id_history, any status (a rejected proposal still reserves
    its id). Read-only; a database without the table has none."""
    if not db_path or not Path(db_path).is_file():
        return set()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        if not lhc.table_exists(conn):
            return set()
        return {r[0] for r in conn.execute("SELECT retired_id FROM location_id_history")}
    finally:
        conn.close()


def plan_village_batch(master: dict, rows: list, db_path) -> dict:
    """Checks every row against the master as it will be after the rows before it. Returns
    {"ok", "todo": [...], "done": [...], "blockers": [(line, id, reason)]}. Each todo entry carries
    what the database and master steps need. Never writes."""
    tehsils, villages = _india_village_index(master)
    retired = _retired_ids(db_path)
    names = {tid: {_loose_name(v.get("name")): v["id"] for v in (t.get("villages") or [])}
             for tid, (t, _) in tehsils.items()}
    where = {vid: t["id"] for vid, (v, t) in villages.items()}  # simulated parent of every village
    seen, todo, done, blockers = set(), [], [], []

    def block(row, reason):
        blockers.append((row["line"], row["id"], reason))

    for row in rows:
        op, cat, vid, parent = row["op"], row["category"], row["id"], row["parent"]
        if cat != "Village":
            block(row, f"category {cat!r}: a batch holds Village rows only (tehsil ops keep the single-record path)")
            continue
        if op not in ("add", "reparent"):
            block(row, f"op {op!r}: a batch supports add and reparent only")
            continue
        if vid in seen:
            block(row, "the same village id appears twice in the batch")
            continue
        seen.add(vid)
        if parent not in tehsils:
            block(row, f"tehsil {parent!r} not found")
            continue
        if vid in retired:
            block(row, "id is in location_id_history (retired ids are never reused or moved)")
            continue
        tehsil, district = tehsils[parent]
        key = _loose_name(row["name"] if op == "add" else (villages[vid][0].get("name") if vid in villages else ""))
        if op == "add":
            if not row["name"]:
                block(row, "add needs a name")
                continue
            if vid in villages:
                v, t = villages[vid]
                if t["id"] == parent and v.get("name") == row["name"]:
                    done.append(row)  # already added by an earlier run
                else:
                    block(row, f"id already exists (as {v.get('name')!r} under {t['id']})")
                continue
            id_err = validate_id_format(vid, parent)
            if id_err:
                block(row, id_err)
                continue
            if not key:
                block(row, "name has no letters or digits")
                continue
            if key in names[parent]:
                block(row, f"a village named like {row['name']!r} already sits under {parent} "
                           f"({names[parent][key]}); decide merge or separate first")
                continue
            names[parent][key] = vid
            where[vid] = parent
            todo.append({**row, "tehsil": (tehsil["id"], tehsil["name"]), "district": (district["id"], district["name"])})
        else:
            if vid not in where:
                block(row, "village not found")
                continue
            if where[vid] == parent:
                done.append(row)  # already under this tehsil
                continue
            if key in names[parent]:
                block(row, f"a village named like {villages[vid][0].get('name')!r} already sits under {parent} "
                           f"({names[parent][key]}); decide merge or separate first")
                continue
            names[where[vid]].pop(key, None)
            names[parent][key] = vid
            old = where[vid]
            where[vid] = parent
            todo.append({**row, "name": villages[vid][0].get("name"), "old_parent": old,
                         "tehsil": (tehsil["id"], tehsil["name"]), "district": (district["id"], district["name"])})
    return {"ok": not blockers, "todo": todo, "done": done, "blockers": blockers}


def db_village_batch(db_path: Path, plan: dict, *, apply: bool) -> dict:
    """india_villages rows for the adds + catalogued re-pointing for the moves, in ONE transaction.
    Dry run: performed, counted, rolled back. Apply: the open connection is returned for the caller
    to COMMIT once the master is safely written."""
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    report = {"added_rows": 0, "moved_rows": 0, "repointed": {}}
    has_table = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'india_villages'").fetchone()
    if not has_table:
        conn.close()
        report["error"] = "the database has no india_villages table (wrong database?)"
        return report
    cols = {r[1] for r in conn.execute("PRAGMA table_info(india_villages)")}
    conn.execute("BEGIN IMMEDIATE")
    try:
        for item in plan["todo"]:
            vid, (tid, tname), dist = item["id"], item["tehsil"], item["district"]
            if item["op"] == "add":
                row = conn.execute("SELECT tehsil_id FROM india_villages WHERE id = ?", (vid,)).fetchone()
                if row is not None:
                    raise sqlite3.IntegrityError(f"india_villages already has {vid} (under {row[0]}) but the master does not")
                if "name" in cols:
                    conn.execute("INSERT INTO india_villages (id, tehsil_id, name) VALUES (?, ?, ?)", (vid, tid, item["name"]))
                else:
                    conn.execute("INSERT INTO india_villages (id, tehsil_id) VALUES (?, ?)", (vid, tid))
                report["added_rows"] += 1
            else:
                for k, n in lhc.repoint_village_parent(conn, vid, (tid, tname), dist).items():
                    report["repointed"][k] = report["repointed"].get(k, 0) + n
                report["moved_rows"] += 1
    except Exception as exc:
        conn.execute("ROLLBACK")
        conn.close()
        report["error"] = f"{type(exc).__name__}: {exc}"
        return report
    if not apply:
        conn.execute("ROLLBACK")
        conn.close()
    else:
        report["_conn"] = conn
    return report


def apply_village_batch(master: dict, plan: dict) -> None:
    tehsils, villages = _india_village_index(master)
    for item in plan["todo"]:
        new_parent = tehsils[item["tehsil"][0]][0]
        if item["op"] == "add":
            new_parent.setdefault("villages", []).append({"id": item["id"], "name": item["name"]})
        else:
            rec, old_parent = villages[item["id"]]
            old_parent["villages"].remove(rec)
            new_parent.setdefault("villages", []).append(rec)
            villages[item["id"]] = (rec, new_parent)


def _check_written(reparsed: dict, plan: dict) -> list:
    _, villages = _india_village_index(reparsed)
    bad = []
    for item in plan["todo"]:
        got = villages.get(item["id"])
        if got is None or got[1]["id"] != item["tehsil"][0]:
            bad.append(item["id"])
    return bad


def run_village_batch(master: dict, master_path: Path, before_hash: str, db_path: Path, rows: list, args,
                      *, single: bool = False) -> int:
    """single=True is the one-row `add --category Village` path: it keeps that command's long-standing
    behaviour (no --approved-by needed, exit 0 on a clean dry run) but now also writes india_villages."""
    plan = plan_village_batch(master, rows, db_path)
    adds = sum(1 for i in plan["todo"] if i["op"] == "add")
    moves = len(plan["todo"]) - adds
    print(f"\nVillage batch: {len(rows)} row(s): {adds} add, {moves} move, {len(plan['done'])} already done, "
          f"{len(plan['blockers'])} refused")
    for line, vid, reason in plan["blockers"][:50]:
        print(f"BLOCKER: line {line} {vid}: {reason}")
    if len(plan["blockers"]) > 50:
        print(f"BLOCKER: ... and {len(plan['blockers']) - 50} more (see --log)")
    if single and plan["done"]:
        print(f"BLOCKER: id {rows[0]['id']!r} already exists")
    log_path = getattr(args, "log", None)
    if log_path:
        import csv
        with open(log_path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["line", "op", "id", "name", "from_tehsil", "to_tehsil", "status"])
            for i in plan["todo"]:
                w.writerow([i["line"], i["op"], i["id"], i["name"], i.get("old_parent", ""), i["tehsil"][0], "todo"])
            for r in plan["done"]:
                w.writerow([r["line"], r["op"], r["id"], r["name"], "", r["parent"], "already done"])
            for line, vid, reason in plan["blockers"]:
                w.writerow([line, "", vid, "", "", "", "refused: " + reason])
        print(f"Per-row log: {log_path}")
    if not plan["ok"] or (single and plan["done"]):
        print("\nNo file was modified.")
        return 1
    if not plan["todo"]:
        print("\nNothing to do: every row is already done. No file was modified.")
        return 0
    for i in plan["todo"][:20]:
        what = f"add {i['id']} {i['name']!r}" if i["op"] == "add" else f"move {i['id']} {i['name']!r} from {i['old_parent']}"
        print(f"  {what} -> {i['tehsil'][0]} {i['tehsil'][1]!r} ({i['district'][0]})")
    if len(plan["todo"]) > 20:
        print(f"  ... {len(plan['todo']) - 20} more")
    print("Crosswalk rows: none (village ids never change in a batch)")
    if not db_path.is_file():
        print(f"BLOCKER: database not found at {db_path}\n\nNo file was modified.")
        return 2
    report = db_village_batch(db_path, plan, apply=False)
    print(f"\nDatabase: {db_path}")
    if "error" in report:
        print(f"BLOCKER: database step failed and was rolled back: {report['error']}\n\nNo file was modified.")
        return 1
    print(f"  india_villages rows added (dry run, rolled back): {report['added_rows']}")
    print("  Re-pointed (dry run, rolled back): " +
          (", ".join(f"{k}={v}" for k, v in report["repointed"].items() if v) or "nothing to re-point"))
    blockers = []
    if args.apply and not single and not args.approved_by:
        blockers.append("--approved-by is required to apply a batch")
    if args.apply and not single and not args.evidence:
        blockers.append("--evidence is required to apply a batch (e.g. 'LGD 2026-12-08, Phase E <state>')")
    if args.apply and not getattr(args, "_format_safe", True):
        blockers.append("this master's formatting would change on write (not compact JSON); use splice_india.py")
    for b in blockers:
        print(f"BLOCKER: {b}")
    if not args.apply:
        print("\nDry-run complete (no --apply given). No file was modified and no database row was changed.")
        return 1 if blockers else 0
    if blockers:
        print("\nNo file was modified.")
        return 1

    if sha256_of(master_path) != before_hash:
        print("BLOCKER: master changed on disk since it was read -- refusing.", file=sys.stderr)
        return 2
    backup_path = master_path.with_name(
        f"{master_path.stem}.before_edit_master_location_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{master_path.suffix}")
    shutil.copy2(master_path, backup_path)
    if sha256_of(backup_path) != before_hash:
        print("BLOCKER: backup checksum mismatch -- refusing to proceed.", file=sys.stderr)
        return 2
    db_backup = _backup_db(db_path)
    print(f"\nBackups: {backup_path}\n         {db_backup}")

    apply_village_batch(master, plan)
    tmp_path = master_path.with_suffix(master_path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(master, ensure_ascii=False))
    with open(tmp_path, encoding="utf-8") as f:
        bad = _check_written(json.load(f), plan)
    if bad:
        tmp_path.unlink(missing_ok=True)
        print(f"BLOCKER: re-parsed master does not show {len(bad)} change(s) (first: {bad[0]}) -- nothing written.",
              file=sys.stderr)
        return 2

    report = db_village_batch(db_path, plan, apply=True)
    if "error" in report:
        tmp_path.unlink(missing_ok=True)
        print(f"BLOCKER: database step failed and was rolled back: {report['error']}")
        return 2
    conn = report.pop("_conn")
    conn.execute("COMMIT")
    conn.close()
    try:
        tmp_path.replace(master_path)
    except OSError as exc:
        shutil.copy2(db_backup, db_path)
        print(f"BLOCKER: could not replace the master ({exc}); database restored from {db_backup}.", file=sys.stderr)
        return 2
    print(f"Applied. SHA-256 after: {sha256_of(master_path)}")
    print(f"  india_villages rows added: {report['added_rows']}; villages moved: {report['moved_rows']}")
    print("  Re-pointed: " + (", ".join(f"{k}={v}" for k, v in report["repointed"].items() if v) or "nothing"))
    try:
        print("  " + _rebuild_search_index(db_path))
    except Exception as exc:  # the change itself is done; say so plainly
        print(f"WARNING: the villages are written, but the search index rebuild failed ({exc}); "
              "restart the app or run search_core.build_index() before relying on search/coverage")
    print("NOTE: regenerate static/data/subcontinent_districts.json and india_districts_tehsils.json if a "
          "tehsil's village count is shown anywhere; tehsil and district ids did not change.")
    return 0


def apply_change(master: dict, plan: dict) -> None:
    if plan["op"] == "add":
        plan["parent"].setdefault(plan["parent_child_key"], []).append(plan["new_record"])
    elif plan["op"] == "rename":
        plan["record"]["name"] = plan["new_name"]
    elif plan["op"] == "remove":
        plan["siblings"].remove(plan["record"])
    else:
        raise ValueError(f"unknown op {plan['op']!r}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("op", choices=["add", "rename", "remove", "reparent", "merge", "batch", "world-batch"])
    ap.add_argument("--category", choices=["State", "District", "Tehsil", "Village"],
                    help="Required for every op except batch")
    ap.add_argument("--id", help="The record's own dotted id (for 'add', the NEW id to create); not for batch")
    ap.add_argument("--ops", help="batch: CSV of village rows (op,category,id,name,parent,evidence); "
                                  "world-batch: the JSON ops file from scripts/build_world_states.py")
    ap.add_argument("--log", help="batch: write one line per row (todo / already done / refused) to this CSV")
    ap.add_argument("--name", help="Required for 'add' and 'rename'")
    ap.add_argument("--parent", help="Required for 'add' -- the immediate parent's own id")
    ap.add_argument("--master", help="Override the Master JSON path (for tests, point at a fixture file)")
    ap.add_argument("--db-path", help="Override the application database path (defaults to db.DB_PATH)")
    ap.add_argument("--new-id", help="reparent: the tehsil's new id under --parent (you choose it)")
    ap.add_argument("--into", help="merge: the surviving record's id")
    ap.add_argument("--evidence", help="reparent/merge: source that justifies it (e.g. an LGD code)")
    ap.add_argument("--reason", help="reparent/merge: short reason stored in the crosswalk row")
    ap.add_argument("--approved-by", help="reparent/merge: who approved it (required with --apply)")
    ap.add_argument("--apply", action="store_true", help="Write the change. Without this, dry-run only.")
    args = ap.parse_args()
    if args.op == "world-batch":
        if not args.ops:
            print("BLOCKER: world-batch needs --ops <json>", file=sys.stderr)
            return 2
        import world_zones_splice as wzs
        master_path = Path(args.master).expanduser() if args.master else iiv.resolve_master_json_path()
        if not master_path.is_file():
            print(f"BLOCKER: {master_path} not found", file=sys.stderr)
            return 2
        sys.path.insert(0, str(ROOT))
        import db as dbmod
        db_path = Path(args.db_path) if args.db_path else Path(dbmod.DB_PATH)
        return wzs.run(master_path, Path(args.ops).expanduser(), db_path, apply=args.apply,
                       approved_by=args.approved_by, evidence=args.evidence)
    if args.op == "batch":
        if not args.ops:
            print("BLOCKER: batch needs --ops <csv>", file=sys.stderr)
            return 2
    elif not (args.category and args.id):
        print("BLOCKER: --category and --id are required", file=sys.stderr)
        return 2
    if args.op == "reparent" and not (args.parent and (args.new_id or args.category == "Village")):
        print("BLOCKER: reparent needs --parent, and --new-id for a Tehsil", file=sys.stderr)
        return 2
    if args.op == "merge" and not args.into:
        print("BLOCKER: merge needs --into", file=sys.stderr)
        return 2

    if args.op in ("add", "rename") and not args.name:
        print("BLOCKER: --name is required for add/rename", file=sys.stderr)
        return 2
    if args.op == "add" and not args.parent:
        print("BLOCKER: --parent is required for add", file=sys.stderr)
        return 2

    master_path = Path(args.master).expanduser() if args.master else iiv.resolve_master_json_path()
    print(f"Master JSON: {master_path}")
    if not master_path.is_file():
        print(f"BLOCKER: {master_path} not found", file=sys.stderr)
        return 2
    before_hash = sha256_of(master_path)
    print(f"SHA-256 before: {before_hash}")
    master = load_master(master_path)
    # 2026-12-15: the tool rewrites the WHOLE file as compact JSON. That is only safe when the file
    # is already exactly that (the Mac India master): then every byte outside the edited record is
    # unchanged. A pretty-printed master (production's India+global file) would be reformatted
    # end to end, global data included, so --apply is refused for it (dry runs still work); use
    # india-geo-audit/phaseB/splice_india.py to carry an edited India into such a file instead.
    args._format_safe = json.dumps(master, ensure_ascii=False).encode("utf-8") == master_path.read_bytes()
    if not args._format_safe:
        print("NOTE: this master is not stored as compact JSON; writing it would reformat the whole file "
              "(global data included). Dry run only: --apply is refused for this file.")

    sys.path.insert(0, str(ROOT))
    import db as dbmod
    db_path = Path(args.db_path) if args.db_path else Path(dbmod.DB_PATH)
    args._db_path = db_path

    if args.op == "batch":
        try:
            rows = read_village_batch(Path(args.ops).expanduser())
        except (OSError, ValueError) as exc:
            print(f"BLOCKER: {exc}\n\nNo file was modified.")
            return 2
        return run_village_batch(master, master_path, before_hash, db_path, rows, args)
    if args.op == "add" and args.category == "Village":
        # 2026-12-22: a new village also needs its india_villages row (registration, search and
        # coverage read that table), so it goes through the village batch with one row.
        row = {"op": "add", "category": "Village", "id": args.id, "name": args.name.strip(),
               "parent": args.parent, "evidence": args.evidence or "", "line": 0}
        return run_village_batch(master, master_path, before_hash, db_path, [row], args, single=True)
    if args.op in ("reparent", "merge"):
        return run_structural(master, master_path, before_hash, db_path, args)

    if args.op == "add":
        plan = plan_add(master, args)
    elif args.op == "rename":
        plan = plan_rename(master, args)
    else:
        plan = plan_remove(master, args, db_path)

    print(f"\nOperation: {args.op} {args.category} {args.id!r}")
    if not plan["ok"]:
        print(f"BLOCKER: {plan['reason']}")
        if "reference_detail" in plan:
            print(f"  Reference detail: {plan['reference_detail']}")
        print("\nNo file was modified.")
        return 1

    if plan["op"] == "add":
        print(f"Would add under parent {args.parent!r}: {plan['new_record']}")
    elif plan["op"] == "rename":
        print(f"Would rename: {plan['old_name']!r} -> {plan['new_name']!r}")
    elif plan["op"] == "remove":
        print(f"Would remove: {plan['record']} (0 children, 0 eligible references confirmed)")
        print(f"  Reference audit: {plan['reference_detail']}")

    if not args.apply:
        print("\nDry-run complete (no --apply given). No file was modified.")
        return 0
    if not args._format_safe:
        print("BLOCKER: this master's formatting would change on write (not compact JSON); use splice_india.py."
              "\n\nNo file was modified.")
        return 1

    # Re-read and re-hash immediately before writing -- refuses if the file changed since we
    # first read it (optimistic concurrency control against a concurrent editor).
    current_hash = sha256_of(master_path)
    if current_hash != before_hash:
        print(f"\nBLOCKER: {master_path} changed on disk since this tool read it "
              f"(before={before_hash}, now={current_hash}) -- another process may have edited it. "
              f"Refusing to proceed. Re-run from scratch.", file=sys.stderr)
        return 2

    backup_path = master_path.with_name(
        f"{master_path.stem}.before_edit_master_location_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{master_path.suffix}")
    shutil.copy2(master_path, backup_path)
    if sha256_of(backup_path) != before_hash:
        print(f"BLOCKER: backup checksum mismatch -- refusing to proceed.", file=sys.stderr)
        return 2
    print(f"\nBackup written to: {backup_path}")

    apply_change(master, plan)

    tmp_path = master_path.with_suffix(master_path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(master, ensure_ascii=False))  # matches the real file's own on-disk format exactly

    # Validate the temp file before replacing the original.
    with open(tmp_path, encoding="utf-8") as f:
        reparsed = json.load(f)
    reparsed_record, _, _, _ = find_record(reparsed, args.category, args.id)
    if plan["op"] in ("add", "rename") and reparsed_record is None:
        tmp_path.unlink(missing_ok=True)
        print("BLOCKER: re-parsed temp file does not contain the expected change -- refusing to replace the original.", file=sys.stderr)
        return 2
    if plan["op"] == "remove" and reparsed_record is not None:
        tmp_path.unlink(missing_ok=True)
        print("BLOCKER: re-parsed temp file still contains the record meant to be removed -- refusing to replace the original.", file=sys.stderr)
        return 2

    tmp_path.replace(master_path)  # atomic on the same filesystem
    after_hash = sha256_of(master_path)
    print(f"SHA-256 after:  {after_hash}")
    print(f"Wrote: {master_path}")
    print(f"\nNOTE: derived files (static/data/subcontinent_districts.json, "
          f"static/data/india_districts_tehsils.json, india_villages) are now stale relative to "
          f"this change. Regenerate them via the project's established process once this change "
          f"is reviewed -- this tool deliberately does not do that automatically.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
