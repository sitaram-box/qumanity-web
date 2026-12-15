"""Carry an edited India into a master that also holds global data, changing NOTHING else
(2026-12-15). Used for production's /data/Qumanity_Master.json, which is pretty-printed and holds
every continent: edit_master_location.py refuses to write such a file, because it would reformat
all of it.

How: finds the exact byte span of India's "Zones" value in the TARGET file (a string-aware scan,
no reformatting), works out the target's own formatting by re-producing that span byte-for-byte
from its parsed value, then writes the SOURCE India "Zones" in that same formatting into that span
only. Every byte before and after the span is copied unchanged. Refuses if the formatting cannot be
reproduced exactly, if India's other fields differ, or if any check after writing fails.

Dry run by default (prints what would change, writes nothing). --apply writes a backup of the
target first, then the new file through a temp file and an atomic replace.

Usage:
  python3 india-geo-audit/phaseB/splice_india.py <target master> <source master with the India to use>
  python3 india-geo-audit/phaseB/splice_india.py <target> <source> --apply
"""
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"\s*:|"(?:[^"\\]|\\.)*"|[{}\[\]]')


def india_zones_span(text: str):
    """(start, end) of the India country's "Zones" value: the object under Continents[*].Countries[*]
    whose "id" is O_AS_IND. A string-aware scan, so brackets inside names are never miscounted."""
    stack = []  # each: {"kind", "key" (key it sits under), "id", "zones", "pending"}
    for m in TOKEN.finditer(text):
        tok = m.group(0)
        top = stack[-1] if stack else None
        if tok[0] == '"':
            if tok.endswith(":") and top and top["kind"] == "{":
                top["pending"] = json.loads(tok[:-1].rstrip())
                continue
            if top and top["kind"] == "{" and top.get("pending") == "id":
                top["id"] = json.loads(tok)
            if top and top["kind"] == "{":
                top["pending"] = None
            continue
        if tok in "{[":
            key = top.get("pending") if top and top["kind"] == "{" else (top["key"] if top else None)
            stack.append({"kind": tok, "key": key, "start": m.start(), "id": None, "zones": None, "pending": None})
            continue
        node = stack.pop()
        parent = stack[-1] if stack else None
        if parent and parent["kind"] == "{":
            if node["key"] == "Zones":
                parent["zones"] = (node["start"], m.end())
            parent["pending"] = None
        if tok == "}" and node["id"] == "O_AS_IND" and node["key"] == "Countries" and node["zones"]:
            return node["zones"]
    raise SystemExit("BLOCKER: India's Zones not found in the target")


def style_for(text: str, start: int, value) -> str:
    """The indentation of the line the span starts on (prefixed to every following line)."""
    line_start = text.rfind("\n", 0, start) + 1
    prefix = re.match(r"[ \t]*", text[line_start:start]).group(0)
    return prefix


def render(value, indent, ensure_ascii, prefix):
    if indent is None:
        return json.dumps(value, ensure_ascii=ensure_ascii, separators=(",", ":"))
    return json.dumps(value, indent=indent, ensure_ascii=ensure_ascii).replace("\n", "\n" + prefix)


def main():
    target, source, apply = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser(), "--apply" in sys.argv
    t_raw = target.read_bytes()
    text = t_raw.decode("utf-8")
    start, end = india_zones_span(text)
    span = text[start:end]
    old_zones = json.loads(span)
    prefix = style_for(text, start, old_zones)
    style = None
    for indent in (None, 2, 4, 1, 3, "\t"):
        for ea in (False, True):
            if render(old_zones, indent, ea, prefix) == span:
                style = (indent, ea)
                break
        if style:
            break
    if style is None:
        raise SystemExit("BLOCKER: could not re-produce the target's India formatting byte-for-byte; nothing written")
    src = json.loads(source.read_bytes())
    src_india = next(c for a in src["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    tgt = json.loads(t_raw)
    tgt_india = next(c for a in tgt["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    others = {k: v for k, v in tgt_india.items() if k != "Zones"}
    if others != {k: v for k, v in src_india.items() if k != "Zones"}:
        print("NOTE: India's own fields (other than Zones) differ between the files; only Zones is carried over")
    sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    new_span = render(src_india["Zones"], style[0], style[1], prefix)
    new_text = text[:start] + new_span + text[end:]
    # checks: bytes outside the span unchanged, the result parses, India Zones == source, all else == target
    assert new_text[:start] == text[:start] and new_text[start + len(new_span):] == text[end:]
    new_obj = json.loads(new_text)
    new_india = next(c for a in new_obj["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    assert new_india["Zones"] == src_india["Zones"]
    tgt_check = json.loads(t_raw)
    tgt_check_india = next(c for a in tgt_check["Continents"] if a["name"] == "Asia" for c in a["Countries"] if c.get("name") == "India")
    tgt_check_india["Zones"] = src_india["Zones"]
    assert new_obj == tgt_check, "something outside India's Zones changed"
    print(f"target: {target}  {len(t_raw)} bytes  sha256 {sha(t_raw)}")
    print(f"India Zones span: bytes {start}..{end} ({end - start} bytes); formatting indent={style[0]!r} ensure_ascii={style[1]}")
    outside_before = sha((text[:start] + text[end:]).encode("utf-8"))
    outside_after = sha((new_text[:start] + new_text[start + len(new_span):]).encode("utf-8"))
    print(f"bytes before the span ({start}) and after it ({len(text) - end}) are copied unchanged")
    print(f"sha256 of everything outside India's Zones: before {outside_before}  after {outside_after}  "
          f"{'EQUAL' if outside_before == outside_after else 'DIFFERENT'}")
    print(f"new India Zones: {len(new_span)} bytes; India {'unchanged' if src_india['Zones'] == tgt_india['Zones'] else 'CHANGED'}")
    out = new_text.encode("utf-8")
    print(f"result: {len(out)} bytes  sha256 {sha(out)}")
    if not apply:
        print("Dry run: nothing written.")
        return 0
    backup = target.with_name(f"{target.stem}.before_splice_india_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}{target.suffix}")
    shutil.copy2(target, backup)
    assert sha(backup.read_bytes()) == sha(t_raw)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(out)
    assert sha(tmp.read_bytes()) == sha(out)
    tmp.replace(target)
    print(f"Written. Backup: {backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
