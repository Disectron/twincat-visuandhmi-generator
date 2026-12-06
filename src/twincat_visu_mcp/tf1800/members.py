"""Member map for TF1800 visualisations: which numeric member id in a .TcVIS file is which property.

How the ids are made (found on 2026-12-05 in the public .TcVIS files)
  A member id is the CRC-32 (zlib / IEEE 802.3) of the UTF-8 bytes of the property's path inside the visual
  element's function block, parts joined with '.':
      crc32("m_StaticPosition.iX")      = 1649127785    the element's X position
      crc32("m_StaticPosition.iWidth")  = 2422045748    its width
  Evidence: 818 of the 1,604 .TcVIS files hold type-node trees ("TypeNodeName" + "TypeNodeIdLong"). 2,976 top
  level names there hash to the member id they sit under, and nested nodes hash as "parent.child"
  ("m_References.iCount" -> 87295452). It is NOT every name, as 1.0 of this text said: 2,687 top-level nodes
  and 314 children of matching parents do not hash under this rule (for example ColorAreas in the meter
  element, m_StaticPosition.pPoints). decode_type_nodes() keeps only the names that do hash, no id has two
  paths and no path two ids, so the DECODED entries are sound; but probes and the dictionary can never name
  the properties that follow another rule (review 2026-12-06, C-F13).

  So naming an id means finding its path. CRC-32 is not reversible: a path is found by hashing candidates.
  With many candidates some hits are chance collisions (expected chance hits = candidates x ids / 2^32), so
  every name carries the evidence it rests on.

Evidence levels, strongest first
  DESIGNER    a file written with this entry loaded in TcXaeShell
  PROBE       read from a probe file: a visualisation saved in TcXaeShell with known values typed into its
              properties (see probe_sheets.json); the member holding the typed value is that property
  DIFF        from two saves in TcXaeShell with one property changed
  DECODED     the corpus's own type-node trees name it (exact, no guessing)
  DICTIONARY  CRC-32 of a guessed path matches, and the guess passes the plausibility rules below
  INFERRED    no path; a role inferred from the values seen in the corpus (e.g. only HCENTER / LEFT / RIGHT)

  Writing a member is allowed from DECODED upwards. DICTIONARY and INFERRED only label output.

Files
  data/member_map.json                 packaged; built from the public corpus with build_map()
  <data dir>/tf1800.member_map.user.json   entries learned on this PC (PROBE, DIFF, DESIGNER)

Version history
  1.0  2026-12-05  First version: CRC-32 path ids, map with evidence levels, type-node decoding, dictionary
                   search with plausibility rules, role inference, probe-file learning.
  1.1  2026-12-06  Adversarial review 2026-12-06, batch 3 (Y-F3): probe results are checked before they are
                   stored (probe_refusals). 1.0 stored whatever single value matched: a sheet typed into the
                   wrong element, or two swapped fields, made "Position > Height" a PROBE entry on the id of
                   m_StaticPosition.iWidth, and PROBE is a level that allows writing. learn() also no longer
                   lifts a DICTIONARY path to PROBE unless the path is the one the sheet property stands for.
                   The header's claim about type nodes is corrected (C-F13).
"""

from __future__ import annotations

import json
import re
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Any, Iterable, Optional

from ..common.fsio import atomic_write_json, read_json
from ..config import data_dir

EVIDENCE = ("DESIGNER", "PROBE", "DIFF", "DECODED", "DICTIONARY", "INFERRED")
WRITABLE = ("DESIGNER", "PROBE", "DIFF", "DECODED")
RANK = {e: i for i, e in enumerate(EVIDENCE)}


def member_id(path: str) -> int:
    """The member id of a property path, e.g. member_id('m_StaticPosition.iX') == 1649127785."""
    return zlib.crc32(path.encode("utf-8")) & 0xFFFFFFFF


# ------------------------------------------------------------------------------------------- value kinds

def value_kind(member: dict[str, Any]) -> str:
    """number | unsigned | bool | string | node | style_colour | object | other  (from tcvis.py's member reading)."""
    return member.get("kind", "other")


# Hungarian prefixes of CODESYS / TwinCAT names and the value kinds they allow in a .TcVIS file.
# An enumeration (prefix e) is stored as the member's name ("HCENTER"); a DWORD colour (dw) as an unsigned.
_PREFIX_KINDS = [
    (re.compile(r"^(m_)?(x|b)[A-Z]"), {"bool"}),
    (re.compile(r"^(m_)?dw[A-Z]"), {"unsigned", "number", "style_colour"}),
    (re.compile(r"^(m_)?(i|n|ui|udi|l|si|di|w|by)[A-Z]"), {"number", "unsigned"}),
    (re.compile(r"^(m_)?(r|f|lr)[A-Z]"), {"number"}),
    (re.compile(r"^(m_)?(s|ws)[A-Z]"), {"string"}),
    (re.compile(r"^(m_)?e[A-Z]"), {"string", "number"}),
    (re.compile(r"^(m_)?(p|st|a)[A-Z]"), {"string", "node", "object", "number", "unsigned"}),
]


def prefix_kinds(leaf: str) -> Optional[set[str]]:
    """Value kinds the Hungarian prefix of a name allows, or None when the name has no known prefix."""
    for rx, kinds in _PREFIX_KINDS:
        if rx.match(leaf):
            return kinds
    return None


# Value sets that identify a role without a name. Checked against all values seen for an id.
ROLE_RULES: list[tuple[str, set[str]]] = [
    ("text horizontal alignment", {"HCENTER", "LEFT", "RIGHT"}),
    ("text vertical alignment", {"VCENTER", "TOP", "BOTTOM"}),
    ("text format (none / ellipsis / line break)", {"NONE", "ELLIPSIS", "LINEBREAK"}),
    ("line style", {"PS_SOLID", "PS_HOLLOW", "PS_DASH", "PS_DOT", "PS_DASHDOT", "PS_DASHDOTDOT"}),
    ("fill attributes", {"BS_SOLID", "BS_HOLLOW"}),
    ("scaling type", {"ANISOTROPIC", "ISOTROPIC", "FIXED", "SCROLLABLE"}),
    ("frame type", {"NO_FRAME", "NO_FRAME_WITH_OFFSET", "FRAME"}),
    ("input type (toggle / tap)", {"TOGGLE", "TAP"}),
    ("3D border style", {"FROM_STYLE", "NONE", "DEEPENED", "RAISED"}),
]
_SHAPE = re.compile(r"^VISU_(ST|PT)_[A-Z]+$")
_STYLE_IMAGE = re.compile(r"^Element-[A-Za-z0-9]+-")
_FONTS = {"arial", "tahoma", "verdana", "segoe ui", "courier new", "times new roman", "calibri", "consolas", "ms sans serif", "microsoft sans serif"}


def infer_role(values: Counter, kinds: Counter) -> Optional[str]:
    """A role from the values seen for one id, or None. Only value sets that leave no doubt count."""
    seen = {str(v) for v in values if str(v) != ""}
    if not seen:
        return None
    if set(kinds) == {"string"}:
        for role, allowed in ROLE_RULES:
            if seen <= allowed and len(seen) >= 1 and len(allowed & seen) >= 1 and not (seen <= {"NONE"}):
                return role
        if all(_SHAPE.match(v) for v in seen):
            return "shape (rectangle / round rectangle / circle / line ...)"
        if all(_STYLE_IMAGE.match(v) for v in seen):
            return "style image of a library element (lamp, switch, meter ...)"
        if all(v.lower() in _FONTS for v in seen):
            return "font name"
    plain = set(kinds) - {"style_colour"}       # a colour member may also name a colour of the style
    if plain and plain <= {"unsigned", "number"}:
        nums = [int(v) for v in seen if re.fullmatch(r"-?\d+", v)]
        seen = {v for v in seen if re.fullmatch(r"-?\d+", v)} if "style_colour" in kinds else seen
        if nums and len(nums) == len(seen) and plain == {"unsigned"} and sum(n >= 0x01000000 for n in nums) >= 0.8 * len(nums) and len(seen) >= 3:
            return "a colour (ARGB); which colour needs a probe file"
    return None


# ------------------------------------------------------------------------------------------- corpus facts

def profile(visualisations: Iterable[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Per member id over parsed visualisations (tcvis.parse_*): uses, value kinds, declared value types,
    up to 12 distinct sample values, and the element types it occurs in."""
    uses: Counter = Counter()
    kinds: dict[int, Counter] = defaultdict(Counter)
    vtypes: dict[int, Counter] = defaultdict(Counter)
    values: dict[int, Counter] = defaultdict(Counter)
    types: dict[int, Counter] = defaultdict(Counter)
    for v in visualisations:
        for e in v["elements"]:
            for m in e["members"]:
                i = m["id"]
                uses[i] += 1
                kinds[i][value_kind(m)] += 1
                vtypes[i][m.get("type", "")] += 1
                types[i][e["type"]] += 1
                key = str(m.get("value", ""))[:60]
                if key in values[i] or len(values[i]) < 40:
                    values[i][key] += 1
    return {i: {"uses": uses[i], "kinds": dict(kinds[i]), "value_types": {k: c for k, c in vtypes[i].items() if k},
                "samples": [s for s, _ in values[i].most_common(12)], "element_types": dict(types[i].most_common(12)),
                "_values": values[i], "_kinds": kinds[i]} for i in uses}


def decode_type_nodes(xml_root: Any) -> dict[int, str]:
    """Paths named by the type-node trees of one visualisation (xml.etree root). Every TypeNodeIdLong is the
    CRC-32 of its dotted path; this returns {id: path} for each node whose path hashes to its id, so a
    wrong reading of the tree can never produce a name."""
    out: dict[int, str] = {}

    def node_name_and_id(o: Any) -> tuple[Optional[str], Optional[int]]:
        name = idl = None
        for v in o.findall("v"):
            if v.get("n") == "TypeNodeName":
                name = (v.text or "").strip().strip('"')
            elif v.get("n") == "TypeNodeIdLong":
                t = (v.text or "").strip().rstrip("L")
                idl = int(t) if t.isdigit() else None
        return name, idl

    def walk(o: Any, prefix: str) -> None:
        name, idl = node_name_and_id(o)
        path = prefix
        if name:
            path = f"{prefix}.{name}" if prefix else name
            if idl is not None and member_id(path) == idl:
                out[idl] = path
        for lst in o.findall("l"):
            if lst.get("n") == "TypeNodeChildren":
                for child in lst.findall("o"):
                    walk(child, path if name else prefix)

    for o in xml_root.iter("o"):
        if o.get("n") == "Value" and any(v.get("n") == "TypeNodeName" for v in o.findall("v")):
            walk(o, "")
    return out


def plausible(path: str, kinds: set[str], known_parents: set[str]) -> bool:
    """Plausibility rules for a dictionary hit: the leaf's Hungarian prefix must allow every value kind seen,
    and a dotted path's parent must itself be a known name (decoded, or a curated structure name)."""
    parts = path.split(".")
    allowed = prefix_kinds(parts[-1])
    if allowed is None or not kinds <= allowed:
        return False
    return len(parts) == 1 or ".".join(parts[:-1]) in known_parents


def dictionary_search(ids: set[int], leaves: Iterable[str], parents: Iterable[str] = ()) -> dict[int, str]:
    """CRC-32 of every leaf and of every 'parent.leaf' against the ids. Returns raw hits; filter them with
    plausible() before trusting any."""
    leaf_list = sorted(set(leaves))
    hits: dict[int, str] = {}
    for leaf in leaf_list:
        h = member_id(leaf)
        if h in ids:
            hits.setdefault(h, leaf)
    for parent in sorted(set(parents)):
        pre = zlib.crc32((parent + ".").encode("utf-8"))
        for leaf in leaf_list:
            h = zlib.crc32(leaf.encode("utf-8"), pre) & 0xFFFFFFFF
            if h in ids:
                hits.setdefault(h, parent + "." + leaf)
    return hits


def chance_hits(candidates: int, targets: int) -> float:
    """Expected number of hits by pure chance when `candidates` paths are hashed against `targets` ids."""
    return candidates * targets / 2 ** 32


# ------------------------------------------------------------------------------------------------ the map

def packaged_map() -> dict[str, Any]:
    text = resources.files("twincat_visu_mcp.tf1800").joinpath("data").joinpath("member_map.json").read_text(encoding="utf-8")
    return json.loads(text)


def user_map_path() -> Path:
    return data_dir() / "tf1800.member_map.user.json"


def _entry_key(e: dict[str, Any]) -> tuple[int, str]:
    return int(e["id"]), e.get("element_type") or "*"


class MemberMap:
    """Packaged entries plus the ones learned on this PC. For one id the strongest evidence wins; an entry for a
    specific element type wins over a general one ('*')."""

    def __init__(self, entries: Iterable[dict[str, Any]]):
        self.entries: dict[tuple[int, str], dict[str, Any]] = {}
        for e in entries:
            k = _entry_key(e)
            old = self.entries.get(k)
            if old is None or RANK[e["evidence"]] < RANK[old["evidence"]]:
                self.entries[k] = e

    @classmethod
    def load(cls) -> "MemberMap":
        base = packaged_map().get("entries", [])
        user = user_entries()        # only well-formed entries: "id": null or a top-level list stopped every TF1800 tool (Y-F4)
        return cls(list(base) + [e for e in user if isinstance(e, dict) and e.get("evidence") in EVIDENCE and "id" in e])

    def get(self, mid: int, element_type: str = "") -> Optional[dict[str, Any]]:
        return self.entries.get((mid, element_type)) or self.entries.get((mid, "*"))

    def label(self, mid: int, element_type: str = "") -> Optional[str]:
        e = self.get(mid, element_type)
        if e is None:
            return None
        return e.get("path") or e.get("role")

    def writable(self, mid: int, element_type: str = "") -> bool:
        e = self.get(mid, element_type)
        return bool(e and e["evidence"] in WRITABLE and e.get("path"))

    def counts(self) -> dict[str, int]:
        c = Counter(e["evidence"] for e in self.entries.values())
        return {k: c.get(k, 0) for k in EVIDENCE}


def label_members(element: dict[str, Any], mmap: MemberMap) -> list[dict[str, Any]]:
    """The members of one parsed element with their name or role and evidence, unknown ones included."""
    out = []
    for m in element["members"]:
        e = mmap.get(m["id"], element["type"])
        out.append({"id": m["id"], "value": m.get("raw", ""), "name": e.get("path") if e else None, "role": e.get("role") if e else None,
                    "evidence": e["evidence"] if e else None})
    return out


def build_map(visualisations: list[dict[str, Any]], xml_roots: Iterable[Any], leaves: Iterable[str] = (), parents: Iterable[str] = ()) -> dict[str, Any]:
    """Build map entries from a corpus: DECODED from type nodes, DICTIONARY from plausible guesses, INFERRED
    roles for the rest. Returns {"entries", "stats"}."""
    prof = profile(visualisations)
    ids = set(prof)
    decoded: dict[int, str] = {}
    for root in xml_roots:
        decoded.update(decode_type_nodes(root))
    entries: list[dict[str, Any]] = []

    def facts(i: int) -> dict[str, Any]:
        p = prof.get(i, {})
        return {"uses": p.get("uses", 0), "kinds": p.get("kinds", {}), "samples": p.get("samples", [])[:6], "element_types": list(p.get("element_types", {}))[:8]}

    for i, path in decoded.items():
        if i in ids or "." not in path:
            entries.append({"id": i, "path": path, "evidence": "DECODED", **facts(i)})
    known_parents = {p for p in decoded.values()} | {p.rsplit(".", 1)[0] for p in decoded.values() if "." in p} | set(parents)
    raw = dictionary_search(ids - set(decoded), leaves, known_parents)
    tried = len(set(leaves)) * (1 + len(known_parents))
    accepted = {i: p for i, p in raw.items() if plausible(p, set(prof[i]["kinds"]), known_parents)}
    for i, path in accepted.items():
        entries.append({"id": i, "path": path, "evidence": "DICTIONARY", **facts(i)})
    named = set(decoded) | set(accepted)
    inferred = 0
    for i in ids - named:
        role = infer_role(prof[i]["_values"], prof[i]["_kinds"])
        if role:
            entries.append({"id": i, "role": role, "evidence": "INFERRED", **facts(i)})
            inferred += 1
    total_uses = sum(p["uses"] for p in prof.values())
    covered = sum(prof[e["id"]]["uses"] for e in entries if e["id"] in prof)
    stats = {"member_ids": len(ids), "uses": total_uses, "decoded": len(decoded), "dictionary_hits": len(raw),
             "dictionary_accepted": len(accepted), "dictionary_candidates": tried, "chance_hits_expected": round(chance_hits(tried, len(ids)), 2),
             "inferred": inferred, "uses_covered": round(covered / total_uses, 4) if total_uses else 0.0}
    entries.sort(key=lambda e: (-e.get("uses", 0), e["id"]))
    return {"entries": entries, "stats": stats}


# ----------------------------------------------------------------------------------------- probe learning

def probe_sheets() -> dict[str, Any]:
    text = resources.files("twincat_visu_mcp.tf1800").joinpath("data").joinpath("probe_sheets.json").read_text(encoding="utf-8")
    return json.loads(text)


def argb(r: int, g: int, b: int, a: int = 255) -> int:
    """The unsigned value a colour is stored as in a .TcVIS file (0xAARRGGBB)."""
    return (a << 24) | (r << 16) | (g << 8) | b


def stored_forms(value: Any) -> set[str]:
    """Raw texts a typed probe value can appear as in the file."""
    if isinstance(value, dict) and {"r", "g", "b"} <= set(value):
        n = argb(value["r"], value["g"], value["b"], value.get("a", 255))
        return {f"{n}U", str(n)}
    if isinstance(value, bool):
        return {"true" if value else "false"}
    if isinstance(value, int):
        return {str(value), f"{value}U", f"{value}L"}
    return {f'"{value}"'}


def match_probe(element: dict[str, Any], sheet: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For each probe property: the member ids of this element holding the typed value.
    status: found (exactly one), ambiguous (several: the typed value was not unique), missing (none: not typed,
    or stored differently)."""
    by_raw: dict[str, list[int]] = defaultdict(list)
    for m in element["members"]:
        by_raw[str(m.get("raw", ""))].append(m["id"])
    out = []
    for p in sheet:
        hits = sorted({i for form in stored_forms(p["value"]) for i in by_raw.get(form, [])})
        out.append({"property": p["property"], "value": p["value"], "ids": hits,
                    "status": "found" if len(hits) == 1 else "ambiguous" if hits else "missing"})
    return out


# Sheet properties whose path in the element's function block is known: the member a probe finds for one of
# them must be the member that path hashes to.
EXPECTED_PATHS = {"Position > X": "m_StaticPosition.iX", "Position > Y": "m_StaticPosition.iY",
                  "Position > Width": "m_StaticPosition.iWidth", "Position > Height": "m_StaticPosition.iHeight"}


def user_entries() -> list[dict[str, Any]]:
    """Well-formed entries of the user map: an integer id and a known evidence level. A file that is not a
    JSON object with a list "entries" counts as empty; a hand-edited entry without id or evidence is left out."""
    doc = read_json(user_map_path(), {"entries": []})
    items = doc.get("entries", []) if isinstance(doc, dict) else []
    return [e for e in items if isinstance(e, dict) and isinstance(e.get("id"), int) and not isinstance(e.get("id"), bool)
            and e.get("evidence") in RANK] if isinstance(items, list) else []


def probe_refusals(results: list[dict[str, Any]], element_type: str, sheet: dict[str, Any]) -> list[str]:
    """Reasons NOT to store these probe results; an empty list means they may be stored.

    A probe file proves something only when it plainly is the file the sheet describes:
      - the element is of the sheet's element type,
      - position and size were all found (they are typed first and are unique numbers), and at least half
        of the sheet matched,
      - a property with a known path was found in the member that path hashes to,
      - no found member already carries another role, and no found role sits on another member (user map)."""
    reasons: list[str] = []
    want = str(sheet.get("element_type", ""))
    if want.lower() != element_type.lower():
        reasons.append(f"the element is a {element_type}, the sheet is for {want}")
    found = {r["property"]: r["ids"][0] for r in results if r["status"] == "found"}
    position = [p["property"] for p in sheet.get("properties", []) if p["property"] in EXPECTED_PATHS]
    lacking = [p for p in position if p not in found]
    if lacking:
        reasons.append(f"position and size must all be found; not found: {', '.join(lacking)}")
    if len(found) * 2 < len(results):
        reasons.append(f"only {len(found)} of {len(results)} typed values were found; at least half are needed")
    for prop, mid in found.items():
        path = EXPECTED_PATHS.get(prop)
        if path and member_id(path) != mid:
            is_path = next((p for p in EXPECTED_PATHS.values() if member_id(p) == mid), None)
            reasons.append(f"'{prop}' was found in member {mid}" + (f", which is {is_path}" if is_path else "")
                           + f"; {path} is member {member_id(path)} (two values swapped, or typed into the wrong field)")
    for e in user_entries():
        same_type = (e.get("element_type") or "*") == element_type
        for prop, mid in found.items():
            if same_type and e["id"] == mid and e.get("role") not in (None, prop):
                reasons.append(f"member {mid} is already stored as '{e['role']}' ({e.get('source', 'no source')}); it cannot also be '{prop}'")
            if same_type and e["id"] != mid and e.get("role") == prop:
                reasons.append(f"'{prop}' is already stored on member {e['id']} ({e.get('source', 'no source')}); this file has it on {mid}")
    return reasons


def learn(results: list[dict[str, Any]], element_type: str, source: str, evidence: str = "PROBE") -> list[dict[str, Any]]:
    """Store the 'found' results as entries in the user map (human-only: called from the command line, after
    probe_refusals() found nothing). Returns the stored entries. A role learned for an id without a known
    path is stored as its role.
    A path is taken over only from an entry that names it by the files' own type nodes (DECODED or better),
    or when it is the path the property stands for (EXPECTED_PATHS): a DICTIONARY guess must not become a
    PROBE entry, which allows writing, on the strength of a value that merely matched."""
    if evidence not in ("PROBE", "DIFF", "DESIGNER"):
        raise ValueError("evidence must be PROBE, DIFF or DESIGNER")
    entries = user_entries()
    known = MemberMap.load()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stored = []
    for r in results:
        if r["status"] != "found":
            continue
        mid = r["ids"][0]
        old = known.get(mid)
        e = {"id": mid, "element_type": element_type, "role": r["property"], "evidence": evidence, "source": source, "learned": stamp}
        if old and old.get("path") and (old["evidence"] in WRITABLE or old["path"] == EXPECTED_PATHS.get(r["property"])):
            e["path"] = old["path"]
        entries = [x for x in entries if _entry_key(x) != (mid, element_type)]
        entries.append(e)
        stored.append(e)
    atomic_write_json(user_map_path(), {"entries": entries})
    return stored
