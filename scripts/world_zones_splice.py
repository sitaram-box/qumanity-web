"""Add Zones and States to the countries outside the 10 in a Qumanity_Master.json, changing
nothing else (plan "Zones and states for every country", owner approved G0-G8 on 28 Dec 2026).

Used by `scripts/edit_master_location.py world-batch`. Works on both masters as they are stored:
the Mac's compact one-line file and production's pretty-printed India + world file. It never
re-writes the whole file: for each country in the ops file it finds that country object's exact
byte span (a string-aware scan), works out the file's own formatting by re-producing that span
byte-for-byte from its parsed value, and writes the same country with "Zones" added, in that same
formatting, into that span only. Every byte outside the changed country objects is copied as it
is, so India and the 9 neighbours stay byte-identical; the checks below prove it.

Refuses (nothing written) when:
  * an ops country is one of the 10 Public Account countries, or is missing, or appears twice;
  * a country already has Zones that differ from the ops (equal ones are "already done");
  * any new zone or state ID is already used anywhere in the master, or is in the database's
    location_id_history (a retired ID is never reused);
  * the file's formatting cannot be re-produced exactly;
  * after building the new text: it does not parse, something other than the added Zones differs,
    or India's / a neighbour's bytes changed.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

TEN = ("O_AS_IND", "O_AS_NPL", "O_AS_BTN", "O_AS_BGD", "O_AS_MMR",
       "O_AS_LKA", "O_AS_PAK", "O_AS_BLC", "O_AS_AFG", "O_AS_MDV")
OPS_FORMAT = "qumanity-world-zones-states"
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"\s*:|"(?:[^"\\]|\\.)*"|[{}\[\]]')
ID_KEY = re.compile(r'"id"\s*:\s*"((?:[^"\\]|\\.)*)"')


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def country_spans(text: str) -> dict:
    """{country id: [(start, end), ...]} for every object directly in a "Countries" list."""
    spans: dict = {}
    stack = []
    for m in TOKEN.finditer(text):
        tok = m.group(0)
        top = stack[-1] if stack else None
        if tok[0] == '"':
            if tok.endswith(":") and top and top["kind"] == "{":
                top["pending"] = json.loads(tok[:-1].rstrip())
                continue
            if top and top["kind"] == "{":
                if top.get("pending") == "id":
                    top["id"] = json.loads(tok)
                top["pending"] = None
            continue
        if tok in "{[":
            key = top.get("pending") if top and top["kind"] == "{" else (top["key"] if top else None)
            stack.append({"kind": tok, "key": key, "start": m.start(), "id": None, "pending": None})
            continue
        node = stack.pop()
        parent = stack[-1] if stack else None
        if parent and parent["kind"] == "{":
            parent["pending"] = None
        if tok == "}" and node["key"] == "Countries" and node["id"]:
            spans.setdefault(node["id"], []).append((node["start"], m.end()))
    return spans


def _prefix(text: str, start: int) -> str:
    line_start = text.rfind("\n", 0, start) + 1
    return re.match(r"[ \t]*", text[line_start:start]).group(0)


def _render(value, style, prefix: str) -> str:
    indent, ensure_ascii, seps = style
    if indent is None:
        return json.dumps(value, ensure_ascii=ensure_ascii, separators=seps)
    return json.dumps(value, indent=indent, ensure_ascii=ensure_ascii).replace("\n", "\n" + prefix)


def detect_style(span: str, prefix: str):
    value = json.loads(span)
    for indent in (None, 2, 4, 1, 3, "\t"):
        for ea in (False, True):
            for seps in ((", ", ": "), (",", ":")):
                style = (indent, ea, seps)
                if indent is not None and seps != (", ", ": "):
                    continue
                if _render(value, style, prefix) == span:
                    return style
    return None


def _zones_for_master(zones: list) -> list:
    return [{"name": z["name"], "id": z["id"],
             "States": [{"name": s["name"], "id": s["id"]} for s in z["states"]]} for z in zones]


def _retired_ids(db_path: Path | None) -> set:
    if not db_path or not Path(db_path).is_file():
        return set()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='location_id_history'").fetchone():
            return set()
        out = set()
        for row in conn.execute("SELECT * FROM location_id_history"):
            out.update(v for v in row if isinstance(v, str))
        return out
    finally:
        conn.close()


def plan(master_text: str, ops: dict, db_path: Path | None = None) -> dict:
    """Builds the new text in memory and runs every check. Writes nothing."""
    blockers, done, todo = [], [], []
    if ops.get("format") != OPS_FORMAT:
        return {"ok": False, "blockers": [f"ops file is not {OPS_FORMAT}"]}
    spans = country_spans(master_text)
    used = set(ID_KEY.findall(master_text))
    retired = _retired_ids(db_path)
    new_ids = set()
    for c in ops["countries"]:
        cid = c["id"]
        if cid in TEN:
            blockers.append(f"{cid}: one of the 10 Public Account countries; this tool never touches them")
            continue
        found = spans.get(cid, [])
        if len(found) != 1:
            blockers.append(f"{cid}: found {len(found)} times in the master (need exactly 1)")
            continue
        start, end = found[0]
        obj = json.loads(master_text[start:end])
        zones = _zones_for_master(c["zones"])
        if "Zones" in obj:
            if obj["Zones"] == zones:
                done.append(cid)
            else:
                blockers.append(f"{cid}: already has different Zones in the master")
            continue
        for z in zones:
            for i in [z["id"]] + [s["id"] for s in z["States"]]:
                if i in used:
                    blockers.append(f"{i}: ID already used in the master")
                if i in retired:
                    blockers.append(f"{i}: ID is in location_id_history (retired IDs are never reused)")
                if i in new_ids:
                    blockers.append(f"{i}: ID twice in the ops file")
                new_ids.add(i)
        todo.append((cid, start, end, obj, zones))
    if blockers:
        return {"ok": False, "blockers": blockers, "done": done}

    pieces, pos, styles = [], 0, set()
    for cid, start, end, obj, zones in sorted(todo, key=lambda t: t[1]):
        span = master_text[start:end]
        prefix = _prefix(master_text, start)
        style = detect_style(span, prefix)
        if style is None:
            return {"ok": False, "blockers": [f"{cid}: could not re-produce the file's formatting byte-for-byte"]}
        styles.add(repr(style))
        new_obj = dict(obj)
        new_obj["Zones"] = zones
        pieces.append(master_text[pos:start])
        pieces.append(_render(new_obj, style, prefix))
        pos = end
    pieces.append(master_text[pos:])
    new_text = "".join(pieces)

    # Checks on the result
    before = json.loads(master_text)
    after = json.loads(new_text)
    expected = json.loads(master_text)
    want = {cid: zones for cid, _, _, _, zones in todo}
    for cont in expected.get("Continents", []):
        for country in cont.get("Countries", []):
            if country.get("id") in want:
                country["Zones"] = want[country["id"]]
    if after != expected:
        blockers.append("something other than the added Zones differs in the result")
    protected = {}
    new_spans = country_spans(new_text)
    for cid in TEN:
        old = [master_text[s:e] for s, e in spans.get(cid, [])]
        new = [new_text[s:e] for s, e in new_spans.get(cid, [])]
        same = old == new
        protected[cid] = (sha("".join(old).encode()), same)
        if not same:
            blockers.append(f"{cid}: bytes changed (must stay identical)")
    n_states = sum(len(z["States"]) for *_, zones in todo for z in zones)
    n_zones = sum(len(zones) for *_, zones in todo)
    return {"ok": not blockers, "blockers": blockers, "done": done, "todo": [t[0] for t in todo],
            "zones": n_zones, "states": n_states, "styles": sorted(styles), "protected": protected,
            "new_text": new_text, "countries_before": sum(len(c.get("Countries", [])) for c in before["Continents"])}


def run(master_path: Path, ops_path: Path, db_path: Path | None, *, apply: bool,
        approved_by: str | None, evidence: str | None) -> int:
    raw = master_path.read_bytes()
    text = raw.decode("utf-8")
    ops = json.loads(ops_path.read_text(encoding="utf-8"))
    print(f"Master: {master_path}  {len(raw)} bytes  sha256 {sha(raw)}")
    print(f"Ops: {ops_path}  {len(ops.get('countries', []))} countries")
    p = plan(text, ops, db_path)
    for b in p["blockers"][:60]:
        print(f"BLOCKER: {b}")
    if len(p["blockers"]) > 60:
        print(f"BLOCKER: ... and {len(p['blockers']) - 60} more")
    if not p["ok"]:
        print("\nNo file was modified.")
        return 1
    print(f"To add: {len(p['todo'])} countries, {p['zones']} zones, {p['states']} states; "
          f"already done: {len(p['done'])}")
    print(f"File formatting reproduced as: {', '.join(p['styles']) or '(nothing to add)'}")
    for cid, (h, same) in p["protected"].items():
        print(f"  {cid}: bytes {'UNCHANGED' if same else 'CHANGED'} (sha256 {h[:16]})")
    out = p["new_text"].encode("utf-8")
    print(f"Result: {len(out)} bytes (+{len(out) - len(raw)}), sha256 {sha(out)}")
    if not p["todo"]:
        print("\nNothing to do. No file was modified.")
        return 0
    if not apply:
        print("\nDry run: no file was modified.")
        return 0
    if not approved_by or not evidence:
        print("BLOCKER: --approved-by and --evidence are required with --apply\n\nNo file was modified.")
        return 1
    free = shutil.disk_usage(master_path.parent).free
    if free < 3 * len(out):
        print(f"BLOCKER: only {free // 2**20} MB free next to the master; need {3 * len(out) // 2**20} MB "
              "(backup + temp file + margin)\n\nNo file was modified.")
        return 2
    if sha(master_path.read_bytes()) != sha(raw):
        print("BLOCKER: master changed on disk since it was read\n\nNo file was modified.")
        return 2
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = master_path.with_name(f"{master_path.stem}.before_world_zones_{stamp}{master_path.suffix}")
    shutil.copy2(master_path, backup)
    if sha(backup.read_bytes()) != sha(raw):
        print("BLOCKER: backup checksum mismatch\n\nNo file was modified.")
        return 2
    tmp = master_path.with_suffix(master_path.suffix + ".tmp")
    tmp.write_bytes(out)
    if sha(tmp.read_bytes()) != sha(out):
        tmp.unlink(missing_ok=True)
        print("BLOCKER: temp file checksum mismatch\n\nNo file was modified.")
        return 2
    tmp.replace(master_path)
    log = master_path.with_name(f"{master_path.stem}.world_zones_{stamp}.log")
    log.write_text(json.dumps({"applied_utc": stamp, "approved_by": approved_by, "evidence": evidence,
                               "ops_sha256": sha(ops_path.read_bytes()), "before_sha256": sha(raw),
                               "after_sha256": sha(out), "backup": str(backup),
                               "countries": p["todo"], "zones": p["zones"], "states": p["states"]},
                              indent=1) + "\n", encoding="utf-8")
    print(f"Applied. Backup: {backup}\nLog: {log}\nSHA-256 after: {sha(master_path.read_bytes())}")
    return 0
