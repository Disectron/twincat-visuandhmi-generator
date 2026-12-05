"""Reader for TF1800 PLC HMI visualisations (.TcVIS). Read-only.

What a .TcVIS file is (seen in 1,604 files of public projects): an XML file whose <XmlArchive> holds a tree
of <o> objects, <v> values, <l> lists and <d> dictionaries. Every visual element is an <o> with
    VisualElementTypeName   e.g. "VisuFbElemRectangle", "VisuFbProgressBar"
    VisualElementName       the element kind as the toolbox names it
    VisualElementIdentifier e.g. "GenElemInst_2"
    VisualElemMemberList    the element's properties as (Id, Value) pairs
The property Id is a number, not a name: the CRC-32 of the property's path in the element's function block
(found later, see members.py; the first attempt hashed the names shown in the editor, which are not those paths). So:

  * this module READS what is self-describing: element types, names, texts and variable expressions (string
    values), colours (unsigned 32-bit values), numbers, and the raw (Id, Value) pairs;
  * it does NOT write .TcVIS files, and it does not claim to know positions or sizes;
  * diff() compares two files element by element. Saving a visualisation twice with ONE property changed in
    the editor and diffing the two files shows which Id is that property. That is the way to a property map,
    and it needs TcXaeShell.

Version history
  1.0  2026-12-05  First version: parse, find, diff. Replaces the "planned, on hold" placeholder.
  1.1  2026-12-05  Members whose value is a structure are read too: kind "node" (a type-node tree), "style_colour"
                   (a named colour of the visualisation style) or "object". The member id
                   is the CRC-32 of the property path: see members.py.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

MAX_BYTES = 20_000_000
EXPRESSION = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\s*(\.|\[[^\]]*\]\.?)\s*[A-Za-z_]?[A-Za-z0-9_]*)+$")
SKIP_DIRS = {"node_modules", ".git", "bin", "obj", "_Boot", "_CompileInfo", "_Libraries"}


class TcVisError(ValueError):
    pass


def _value(v: ET.Element) -> dict[str, Any]:
    """Typed reading of a <v> text: {"kind": string|number|unsigned|long|bool|guid|other, "value", "raw"}."""
    raw = (v.text or "").strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return {"kind": "string", "value": raw[1:-1], "raw": raw}
    if raw in ("true", "false"):
        return {"kind": "bool", "value": raw == "true", "raw": raw}
    m = re.fullmatch(r"(-?\d+)([UL]?)", raw)
    if m:
        kind = {"U": "unsigned", "L": "long", "": "number"}[m.group(2)]
        return {"kind": kind, "value": int(m.group(1)), "raw": raw}
    if re.fullmatch(r"-?\d+\.\d+([eE][-+]?\d+)?", raw):
        return {"kind": "number", "value": float(raw), "raw": raw}
    if re.fullmatch(r"\{[0-9a-fA-F\-]{36}\}", raw):
        return {"kind": "guid", "value": raw, "raw": raw}
    return {"kind": "other", "value": raw, "raw": raw}


def argb(n: int) -> str:
    """32-bit colour value -> '#AARRGGBB'."""
    return f"#{n & 0xFFFFFFFF:08X}"


def _child_value(o: ET.Element, name: str) -> Optional[str]:
    for v in o.findall("v"):
        if v.get("n") == name:
            r = _value(v)
            return str(r["value"])
    return None


def _members(o: ET.Element) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ml in o.findall("o"):
        if ml.get("n") != "VisualElemMemberList":
            continue
        for lst in ml.findall("l"):
            for m in lst.findall("o"):
                mid, val = None, None
                for o in m.findall("o"):
                    if o.get("n") == "Value":
                        # a structured value: a type-node tree (see members.decode_type_nodes), a named style colour
                        # (a colour taken from the visualisation style), or another object
                        texts = {x.get("n"): (x.text or "").strip().strip('"') for x in o.findall("v")}
                        if "TypeNodeName" in texts:
                            val = {"kind": "node", "value": texts["TypeNodeName"], "raw": texts["TypeNodeName"], "type": o.get("t", "")}
                        elif o.get("t") == "NamedStyleColor":
                            val = {"kind": "style_colour", "value": texts.get("CanonicalName", ""), "raw": texts.get("CanonicalName", ""), "type": "NamedStyleColor"}
                        else:
                            val = {"kind": "object", "value": "", "raw": "", "type": o.get("t", "")}
                for v in m.findall("v"):
                    if v.get("n") == "Id":
                        mid = _value(v)["value"]
                    elif v.get("n") == "Value":
                        val = _value(v)
                        if v.get("t"):
                            val["type"] = v.get("t")
                if mid is not None and val is not None:
                    out.append({"id": mid, **val})
    return out


def parse_text(text: str, name: str = "<memory>") -> dict[str, Any]:
    """Visualisation -> {"name", "file", "elements": [...], "background_color"}. Raises TcVisError."""
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise TcVisError(f"{name}: document type declarations are not accepted")
    try:
        root = ET.fromstring(text.lstrip("﻿"))
    except ET.ParseError as e:
        raise TcVisError(f"{name}: not well-formed XML ({e})") from None
    visu = root.find("Visu")
    if visu is None:
        raise TcVisError(f"{name}: no <Visu> object; this is not a TF1800 visualisation")
    elements: list[dict[str, Any]] = []
    for o in visu.iter("o"):
        tname = _child_value(o, "VisualElementTypeName")
        if tname is None:
            continue
        members = _members(o)
        strings = [m["value"] for m in members if m["kind"] == "string" and m["value"]]
        elements.append({
            "type": tname, "name": _child_value(o, "VisualElementName") or "",
            "identifier": _child_value(o, "VisualElementIdentifier") or "",
            "element_id": _child_value(o, "VisualElementId") or "",
            "expressions": [s for s in strings if EXPRESSION.match(s)],
            "texts": [s for s in strings if not EXPRESSION.match(s)],
            "colours": sorted({argb(m["value"]) for m in members if m["kind"] == "unsigned" and m["value"] > 0xFFFFFF}),
            "members": members,
        })
    bg = None
    for v in visu.iter("v"):
        if v.get("n") == "BackgroundColor":
            r = _value(v)
            bg = argb(0xFF000000 | r["value"]) if isinstance(r["value"], int) else None
            break
    return {"name": visu.get("Name") or "", "file": name, "elements": elements, "background_color": bg}


def parse_file(path: Path) -> dict[str, Any]:
    if path.stat().st_size > MAX_BYTES:
        raise TcVisError(f"{path.name}: larger than {MAX_BYTES // 1_000_000} MB, not read")
    return parse_text(path.read_text(encoding="utf-8-sig", errors="replace"), str(path))


def collect(paths: list[Path]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        if p.is_dir():
            for cur, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                out += [Path(cur) / f for f in sorted(files) if f.lower().endswith(".tcvis")]
        else:
            out.append(p)
    return out


def summary(v: dict[str, Any], with_members: bool = False) -> dict[str, Any]:
    types: dict[str, int] = {}
    for e in v["elements"]:
        types[e["type"]] = types.get(e["type"], 0) + 1
    els = [{k: e[k] for k in ("type", "name", "identifier", "expressions", "texts", "colours") + (("members",) if with_members else ())}
           for e in v["elements"]]
    return {"name": v["name"], "file": v["file"], "background_color": v["background_color"], "element_count": len(v["elements"]),
            "element_types": dict(sorted(types.items(), key=lambda kv: -kv[1])), "elements": els}


def find(files: list[Path], element_type: str = "", text: str = "", limit: int = 50) -> dict[str, Any]:
    """Elements whose type contains `element_type` and that hold `text` in a text or expression."""
    if not (element_type or text):
        raise ValueError("Give at least one of: element_type, text.")
    hits: list[dict[str, Any]] = []
    unreadable = 0
    et, tx = element_type.lower(), text.lower()
    for f in files:
        try:
            v = parse_file(f)
        except (TcVisError, OSError):
            unreadable += 1
            continue
        for e in v["elements"]:
            if et and et not in e["type"].lower() and et not in e["name"].lower():
                continue
            if tx and not any(tx in s.lower() for s in e["texts"] + e["expressions"]):
                continue
            hits.append({"file": str(f), "visualisation": v["name"], "type": e["type"], "name": e["name"], "identifier": e["identifier"],
                         "expressions": e["expressions"][:8], "texts": e["texts"][:8], "colours": e["colours"][:8]})
    return {"files": len(files), "unreadable": unreadable, "total": len(hits), "hits": hits[:limit]}


def diff(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Compare two visualisations element by element (matched by identifier). For each changed element the
    member ids whose value differs: change ONE property in the editor, save, diff - the id is that property."""
    ea = {e["identifier"]: e for e in a["elements"]}
    eb = {e["identifier"]: e for e in b["elements"]}
    changed = []
    for ident in sorted(set(ea) & set(eb)):
        ma = {m["id"]: m for m in ea[ident]["members"]}
        mb = {m["id"]: m for m in eb[ident]["members"]}
        rows = [{"member_id": mid, "before": ma[mid]["raw"] if mid in ma else None, "after": mb[mid]["raw"] if mid in mb else None}
                for mid in sorted(set(ma) | set(mb)) if (ma.get(mid) or {}).get("raw") != (mb.get(mid) or {}).get("raw")]
        if rows or ea[ident]["type"] != eb[ident]["type"]:
            changed.append({"identifier": ident, "type": eb[ident]["type"], "members": rows})
    return {"only_in_first": sorted(set(ea) - set(eb)), "only_in_second": sorted(set(eb) - set(ea)), "changed": changed,
            "same_elements": len(set(ea) & set(eb)) - len(changed)}
