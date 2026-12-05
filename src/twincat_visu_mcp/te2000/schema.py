"""Control schema, built from Beckhoff's own package files (the source of truth).

Every TE2000 control ships a ``Description.json`` (attributes with their exact ``data-tchmi-*`` names,
value types, defaults, events, functions) and the packages ship ``Schema/Types.Schema.json`` files with
the JSON Schema of every value type (SolidColor, Padding, BoxShadowList, TriggerList, ...).

``ingest()`` reads those files from package folders on the user's PC and writes one compact index into the
server's data dir. Nothing from Beckhoff's packages is bundled with this server.

``SchemaDB`` answers: which attributes does a control have (including inherited ones), what type is each,
and is this literal / JSON value valid for that type.

Version history
  1.0  2026-12-05  First version: ingest, inheritance, type resolution, binding-aware validation.
  1.1  2026-12-05  compare_with_project(): ingested package versions against a project's packages.config.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from ..common.fsio import atomic_write_json, read_json
from ..config import data_dir

INDEX_VERSION = 1
FRAMEWORK_PREFIX = "tchmi:framework#/definitions/"
GENERAL_PREFIX = "tchmi:general#/definitions/"

# %x%expression%/x% - symbol / control / localisation / function / internal / partial-parameter ... expressions
BINDING = re.compile(r"%([a-zA-Z]+)%.*?%/\1%", re.S)

# tchmi:general types are built into the framework and not shipped as a schema file.
_NUMERIC = ("Number", "SINT", "INT", "DINT", "LINT", "USINT", "UINT", "UDINT", "ULINT", "BYTE", "WORD", "DWORD",
            "LWORD", "REAL", "LREAL", "Integer")
_STRINGY = ("String", "WSTRING", "DateTime", "TimeSpan", "Date", "Time", "TOD", "DT", "LTIME", "TIME", "DATE",
            "DATE_AND_TIME", "TIME_OF_DAY")
GENERAL_TYPES: dict[str, dict[str, Any]] = {
    "Boolean": {"type": "boolean"}, "BOOL": {"type": "boolean"},
    **{n: {"type": "number"} for n in _NUMERIC},
    **{n: {"type": "string"} for n in _STRINGY},
    "Object": {"type": "object"}, "Array": {"type": "array"}, "Null": {"type": "null"}, "Any": {},
}


def index_path() -> Path:
    return data_dir() / "te2000.schema.json"


# --------------------------------------------------------------------------------------------- ingest

def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _is_control_description(d: Any) -> bool:
    return isinstance(d, dict) and "attributes" in d and "name" in d and (
        "ControlDescription" in str(d.get("$schema", "")) or "base" in d)


def ingest(folders: Iterable[Path]) -> dict[str, Any]:
    """Read every control Description.json and Types.Schema.json under the given folders.

    Returns the index (also written to the data dir). Raises ValueError if nothing usable is found.
    """
    controls: dict[str, dict[str, Any]] = {}
    types: dict[str, Any] = {}
    packages: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    for folder in folders:
        folder = Path(folder).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError(f"'{folder}' is not a folder.")
        for p in sorted(folder.rglob("Description.json")):
            try:
                d = _load(p)
            except (OSError, ValueError) as e:
                skipped.append(f"{p}: {e}")
                continue
            if not _is_control_description(d):
                continue
            full = f"{d.get('namespace', '')}.{d['name']}".strip(".")
            ver = (d.get("version") or {}).get("full", "")
            pkg = _package_name(p)
            packages.setdefault(pkg, {"name": pkg, "controls": 0, "versions": set()})
            packages[pkg]["controls"] += 1
            packages[pkg]["versions"].add(ver)
            prev = controls.get(full)
            if prev and _vkey(prev["version"]) > _vkey(ver):
                continue  # keep the newest when the same control appears twice
            controls[full] = {
                "name": d["name"], "namespace": d.get("namespace", ""), "base": d.get("base"),
                "visible": bool(d.get("visible", True)), "version": ver, "package": pkg,
                "description": d.get("description", ""),
                # HTML attribute names are case-insensitive and parsers lower-case them; a few of Beckhoff's
                # definitions contain capitals (data-tchmi-state-Images), so the index key is lower-case.
                "attributes": {a["name"].lower(): {**_slim_attr(a), "declaredName": a["name"]}
                               for a in d.get("attributes", []) if a.get("name")},
                "events": [{"name": e.get("name", ""), "heritable": e.get("heritable", True),
                            "description": e.get("description", "")} for e in d.get("events", [])],
                "functions": [{"name": f.get("name", ""), "heritable": f.get("heritable", True),
                               "description": f.get("description", ""),
                               "params": [{"name": a.get("name"), "type": a.get("type")} for a in f.get("params", f.get("arguments", [])) or []]}
                              for f in d.get("functions", [])],
            }
        for p in sorted(folder.rglob("Types.Schema.json")):
            try:
                d = _load(p)
            except (OSError, ValueError) as e:
                skipped.append(f"{p}: {e}")
                continue
            for k, v in (d.get("definitions") or {}).items():
                types.setdefault(k, v)
    if not controls:
        raise ValueError("No control Description.json files found. Point this at the folder that holds the "
                         "Beckhoff.TwinCAT.HMI.Framework and Beckhoff.TwinCAT.HMI.Controls package folders.")
    for v in packages.values():
        v["versions"] = sorted(v["versions"])
    index = {"index_version": INDEX_VERSION, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "packages": sorted(packages.values(), key=lambda x: x["name"]), "controls": controls, "types": types,
             "skipped": skipped}
    atomic_write_json(index_path(), index)
    return index


def _package_name(p: Path) -> str:
    for part in p.parts:
        if part.lower().startswith("beckhoff.twincat.hmi."):
            return part
    # fall back to the folder two levels above the control folder
    return p.parent.parent.name


def _vkey(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def _same_version(a: str, b: str) -> bool:
    """14.9.10 equals 14.9.10.0: compare number by number, ignoring trailing zeros."""
    def norm(v: str) -> tuple[int, ...]:
        k = list(_vkey(v))
        while k and k[-1] == 0:
            k.pop()
        return tuple(k)
    return norm(a) == norm(b)


def _slim_attr(a: dict[str, Any]) -> dict[str, Any]:
    out = {"type": a.get("type", ""), "propertyName": a.get("propertyName", ""), "displayName": a.get("displayName", ""),
           "category": a.get("category", ""), "readOnly": bool(a.get("readOnly", False)),
           "bindable": bool(a.get("bindable", True)), "heritable": bool(a.get("heritable", True)),
           "visible": bool(a.get("visible", True)), "description": a.get("description", "")}
    if "defaultValueInternal" in a:
        out["default"] = a["defaultValueInternal"]
    if a.get("refTo"):
        out["refTo"] = a["refTo"]
    if a.get("allowSymbolExpressionsInObject"):
        out["allowSymbolExpressionsInObject"] = True
    return out


# ------------------------------------------------------------------------------------------- database

class SchemaDB:
    """Read-side view of the ingested index."""

    def __init__(self, index: dict[str, Any]):
        self.index = index
        self.controls: dict[str, dict[str, Any]] = index.get("controls", {})
        self.types: dict[str, Any] = index.get("types", {})
        self._eff: dict[str, dict[str, dict[str, Any]]] = {}
        self._short: dict[str, list[str]] = {}
        for full in self.controls:
            self._short.setdefault(full.rsplit(".", 1)[-1].lower(), []).append(full)

    # -- loading
    @classmethod
    def load(cls) -> Optional["SchemaDB"]:
        idx = read_json(index_path(), None)
        return cls(idx) if idx and idx.get("controls") else None

    @classmethod
    def require(cls) -> "SchemaDB":
        db = cls.load()
        if db is None:
            raise ValueError("No control schema ingested yet. Run once on this PC:  twincat-visu-mcp schema-ingest "
                             "<folder with the Beckhoff.TwinCAT.HMI.* packages>")
        return db

    # -- controls
    def resolve_control(self, name: str) -> str:
        """Accept a full type name or a short one ('TcHmiButton'). Raises ValueError if unknown or ambiguous."""
        if name in self.controls:
            return name
        hits = self._short.get(name.rsplit(".", 1)[-1].lower(), [])
        if "." in name:
            hits = [h for h in hits if h.lower() == name.lower()]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise ValueError(f"Control type '{name}' is not in the ingested schema.")
        raise ValueError(f"Control type '{name}' is ambiguous: {', '.join(sorted(hits))}. Use the full name.")

    def has_control(self, full: str) -> bool:
        return full in self.controls

    def base_chain(self, full: str) -> list[str]:
        chain, seen, cur = [], set(), full
        while cur and cur in self.controls and cur not in seen:
            chain.append(cur)
            seen.add(cur)
            cur = self.controls[cur].get("base")
        return chain

    def chain_complete(self, full: str) -> bool:
        """False if a base control in the chain is missing from the schema (attributes then incomplete)."""
        chain = self.base_chain(full)
        return bool(chain) and self.controls[chain[-1]].get("base") in (None, "")

    def attributes(self, full: str) -> dict[str, dict[str, Any]]:
        """Own + inherited attributes; the most-derived definition wins. Each entry gains 'definedIn'."""
        if full not in self._eff:
            eff: dict[str, dict[str, Any]] = {}
            for i, c in enumerate(reversed(self.base_chain(full))):
                is_self = c == full
                for n, a in self.controls[c]["attributes"].items():
                    if is_self or a.get("heritable", True):
                        eff[n] = {**a, "definedIn": c}
            self._eff[full] = eff
        return self._eff[full]

    def events(self, full: str) -> list[str]:
        out: list[str] = []
        for c in reversed(self.base_chain(full)):
            for e in self.controls[c]["events"]:
                if (c == full or e.get("heritable", True)) and e["name"] not in out:
                    out.append(e["name"])
        return out

    def functions(self, full: str) -> list[dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for c in reversed(self.base_chain(full)):
            for f in self.controls[c]["functions"]:
                if c == full or f.get("heritable", True):
                    out[f["name"]] = f
        return list(out.values())

    def attr_by_any_name(self, full: str, key: str) -> Optional[str]:
        """Map 'text', 'Text', 'data-tchmi-text' or a propertyName to the attribute name."""
        attrs = self.attributes(full)
        if key.lower() in attrs:
            return key.lower()
        k = key.lower()
        cand = "data-tchmi-" + re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", key).replace("_", "-").lower()
        if cand in attrs:
            return cand
        if "data-tchmi-" + k in attrs:
            return "data-tchmi-" + k
        for n, a in attrs.items():
            if a.get("propertyName", "").lower() == k or a.get("displayName", "").replace(" ", "").lower() == k.replace(" ", ""):
                return n
        return None

    # -- types
    def resolve_ref(self, ref: str) -> tuple[Optional[dict[str, Any]], bool]:
        """Return (schema, known). Unknown or external references resolve to ({} , False) = accept anything."""
        if ref.startswith(GENERAL_PREFIX):
            name = ref[len(GENERAL_PREFIX):]
            return (GENERAL_TYPES[name], True) if name in GENERAL_TYPES else ({}, False)
        path = None
        if ref.startswith(FRAMEWORK_PREFIX):
            path = ref[len("tchmi:framework#/"):]
        elif ref.startswith("#/"):
            path = ref[2:]
        if path is None:
            return {}, False  # tchmi:server#..., tchmi:project#... and friends
        parts = path.split("/")
        if parts[0] != "definitions" or len(parts) < 2:
            return {}, False
        node: Any = self.types.get(parts[1])
        for key in parts[2:]:
            node = node.get(key) if isinstance(node, dict) else None
        return (node, True) if isinstance(node, dict) else ({}, False)

    def type_schema(self, type_ref: str) -> tuple[dict[str, Any], bool]:
        s, known = self.resolve_ref(type_ref)
        return (s or {}), known

    def validate(self, value: Any, schema: dict[str, Any], path: str = "$", depth: int = 0, strict: bool = False) -> list[str]:
        """Minimal JSON-Schema validation (the subset Beckhoff's type schemas use). Binding expressions
        (%s%...%/s% etc.) are accepted wherever a value is expected.

        Default mode is LENIENT, calibrated on Designer-written 1.14 files: the Designer itself writes null
        for unset members, omits "required" members and adds keys the schema does not list. Those three
        checks therefore only run with strict=True; type and enum mismatches are always reported."""
        if depth > 40 or not isinstance(schema, dict) or not schema:
            return []
        if isinstance(value, str) and BINDING.search(value):
            return []
        if value is None and not strict and depth > 0:
            return []
        errs: list[str] = []
        if "$ref" in schema:
            sub, known = self.resolve_ref(schema["$ref"])
            if known:
                errs += self.validate(value, sub, path, depth + 1, strict)
        for key in ("anyOf", "oneOf"):
            if key in schema and isinstance(schema[key], list) and schema[key]:
                branches = [self.validate(value, s, path, depth + 1, strict) or self._no_overlap(value, s, path, strict)
                            for s in schema[key]]
                if not any(len(b) == 0 for b in branches):
                    best = min(branches, key=len)
                    errs.append(f"{path}: matches none of the {len(branches)} allowed shapes (closest: {best[0]})")
        for s in schema.get("allOf", []) if isinstance(schema.get("allOf"), list) else []:
            errs += self.validate(value, s, path, depth + 1, strict)
        t = schema.get("type")
        if t is not None:
            allowed = t if isinstance(t, list) else [t]
            if not any(_is_type(value, a) for a in allowed):
                return errs + [f"{path}: expected {' or '.join(map(str, allowed))}, got {_type_name(value)}"]
        if "enum" in schema and isinstance(schema["enum"], list) and value not in schema["enum"]:
            shown = ", ".join(json.dumps(x) for x in schema["enum"][:12])
            errs.append(f"{path}: {json.dumps(value)} is not one of [{shown}{', ...' if len(schema['enum']) > 12 else ''}]")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if isinstance(schema.get("minimum"), (int, float)) and value < schema["minimum"]:
                errs.append(f"{path}: {value} is below the minimum {schema['minimum']}")
            if isinstance(schema.get("maximum"), (int, float)) and value > schema["maximum"]:
                errs.append(f"{path}: {value} is above the maximum {schema['maximum']}")
        if isinstance(value, str):
            if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
                errs.append(f"{path}: text is shorter than {schema['minLength']} character(s)")
            if isinstance(schema.get("pattern"), str):
                try:
                    if not re.search(schema["pattern"], value):
                        errs.append(f"{path}: {json.dumps(value)} does not match pattern {schema['pattern']}")
                except re.error:
                    pass
        if isinstance(value, dict):
            props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
            for req in (schema.get("required", []) if strict and isinstance(schema.get("required"), list) else []):
                if req not in value:
                    errs.append(f"{path}: missing required key '{req}'")
            for k, v in value.items():
                if k in props:
                    errs += self.validate(v, props[k], f"{path}.{k}", depth + 1, strict)
                elif strict and schema.get("additionalProperties") is False and props:
                    errs.append(f"{path}: unknown key '{k}' (allowed: {', '.join(sorted(props))})")
        if isinstance(value, list):
            if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
                errs.append(f"{path}: needs at least {schema['minItems']} item(s)")
            if isinstance(schema.get("items"), dict):
                for i, v in enumerate(value[:200]):
                    errs += self.validate(v, schema["items"], f"{path}[{i}]", depth + 1, strict)
        return errs

    def _no_overlap(self, value: Any, branch: dict[str, Any], path: str, strict: bool) -> list[str]:
        """Lenient mode only: an object matches an anyOf branch only if it shares at least one key with that
        branch's properties. Without this, any object would match any object-shaped branch (nothing is
        'required' in lenient mode) and e.g. a gradient with a wrong member would pass as a solid colour."""
        if strict or not isinstance(value, dict) or not value:
            return []
        seen = 0
        while "$ref" in branch and seen < 8:
            branch, known = self.resolve_ref(branch["$ref"])
            seen += 1
            if not known:
                return []
        props = branch.get("properties") if isinstance(branch, dict) else None
        if isinstance(props, dict) and props and not (set(value) & set(props)):
            return [f"{path}: has none of the keys of this shape ({', '.join(sorted(props)[:6])})"]
        return []

    def check_literal(self, literal: str, type_ref: str) -> list[str]:
        """Is this HTML attribute string a valid literal for the type? Tries every reading of the string
        (text, number, True/False, JSON) and accepts if one fits."""
        schema, known = self.type_schema(type_ref)
        if not known or not schema or BINDING.search(literal):
            return []
        results: list[list[str]] = []
        for cand in literal_candidates(literal):
            e = self.validate(cand, schema)
            if not e:
                return []
            results.append(e)
        return min(results, key=len) if results else []

    def kinds(self, type_ref: str, depth: int = 0, _schema: Optional[dict[str, Any]] = None) -> set[str]:
        """JSON kinds a type can take: boolean, number, string, object, array, null, any."""
        schema = _schema if _schema is not None else self.type_schema(type_ref)[0]
        if not schema or depth > 12:
            return {"any"}
        out: set[str] = set()
        if "$ref" in schema:
            sub, known = self.resolve_ref(schema["$ref"])
            out |= self.kinds("", depth + 1, sub) if known else {"any"}
        for key in ("anyOf", "oneOf"):
            for s in schema.get(key, []) if isinstance(schema.get(key), list) else []:
                out |= self.kinds("", depth + 1, s)
        t = schema.get("type")
        if t:
            for a in (t if isinstance(t, list) else [t]):
                out.add("number" if a == "integer" else a)
        if not out and "enum" in schema:
            out |= {_type_name(x) for x in schema["enum"]}
        if not out and ("properties" in schema):
            out.add("object")
        return out or {"any"}

    def trigger_action_types(self) -> set[str]:
        """objectType values Beckhoff's Trigger schema lists for actions (Condition, WriteToSymbol, Function, ...)."""
        out: set[str] = set()
        action = ((self.types.get("Trigger") or {}).get("definitions") or {}).get("action") or {}
        for branch in action.get("anyOf", []) if isinstance(action.get("anyOf"), list) else []:
            enum = (((branch.get("properties") or {}).get("objectType") or {}).get("enum")) if isinstance(branch, dict) else None
            out.update(x for x in (enum or []) if isinstance(x, str))
        return out

    def check_trigger_list(self, value: Any) -> list[str]:
        """Shallow check of a data-tchmi-trigger value.

        Beckhoff's TriggerList schema does not describe what the Designer writes (for example "if" is a list of
        expressions in real files but a single object in the schema), so it is not used for deep validation.
        Checked instead: a list of {event: text, actions: list of objects with a known objectType}."""
        if not isinstance(value, list):
            return ["$: a trigger block must be a list"]
        known = self.trigger_action_types()
        errs: list[str] = []

        def actions(lst: Any, path: str) -> None:
            if not isinstance(lst, list):
                errs.append(f"{path}: actions must be a list")
                return
            for i, a in enumerate(lst):
                if not isinstance(a, dict):
                    errs.append(f"{path}[{i}]: an action must be an object")
                    continue
                ot = a.get("objectType")
                if not isinstance(ot, str):
                    errs.append(f"{path}[{i}]: action has no objectType")
                elif known and ot not in known:
                    errs.append(f"{path}[{i}]: unknown action objectType '{ot}' (known: {', '.join(sorted(known))})")
                for part in a.get("parts", []) if isinstance(a.get("parts"), list) else []:
                    if isinstance(part, dict):
                        for key in ("then", "else"):
                            if key in part:
                                actions(part[key], f"{path}[{i}].{key}")
                for key in ("success", "error"):
                    if isinstance(a.get(key), list):
                        actions(a[key], f"{path}[{i}].{key}")

        for i, t in enumerate(value):
            if not isinstance(t, dict):
                errs.append(f"$[{i}]: a trigger must be an object")
                continue
            if not isinstance(t.get("event"), str) or not t.get("event"):
                errs.append(f"$[{i}]: trigger has no event")
            actions(t.get("actions", []), f"$[{i}].actions")
        return errs

    def is_complex(self, type_ref: str) -> bool:
        """True when the Designer stores the value in a <script type=application/json> block."""
        k = self.kinds(type_ref)
        return bool(k & {"object", "array"}) and not (k & {"any"})

    def compare_with_project(self, project_packages: dict[str, str]) -> list[dict[str, Any]]:
        """Compare the ingested package versions with the versions a project uses (from its packages.config).
        Returns one row per ingested package: {package, ingested, project, match}. 'project' is None when the
        project does not list that package."""
        rows: list[dict[str, Any]] = []
        wanted = {k.lower(): v for k, v in project_packages.items()}
        for p in self.index.get("packages", []):
            base = re.sub(r"\.\d+(\.\d+)*$", "", p["name"])
            proj = wanted.get(base.lower())
            ing = p.get("versions", [])
            match = proj is not None and any(_same_version(proj, v) for v in ing)
            rows.append({"package": base, "ingested": ", ".join(ing), "project": proj, "match": match})
        return rows

    # -- summaries for tools
    def summary(self) -> dict[str, Any]:
        return {"generated": self.index.get("generated"), "packages": self.index.get("packages", []),
                "controls": len(self.controls), "value_types": len(self.types),
                "attributes": sum(len(c["attributes"]) for c in self.controls.values())}

    def search(self, query: str, limit: int = 40) -> list[dict[str, Any]]:
        q = query.lower().strip()
        hits: list[dict[str, Any]] = []
        for full, c in sorted(self.controls.items()):
            if q in full.lower() or q in c.get("description", "").lower():
                hits.append({"kind": "control", "control": full, "description": c.get("description", "")[:160]})
        for full, c in sorted(self.controls.items()):
            for n, a in c["attributes"].items():
                if q in n.lower() or q in a.get("displayName", "").lower():
                    hits.append({"kind": "attribute", "control": full, "attribute": n, "type": a["type"]})
        for t in sorted(self.types):
            if q in t.lower():
                hits.append({"kind": "type", "type": FRAMEWORK_PREFIX + t})
        return hits[:limit]


# ---------------------------------------------------------------------------------------------- helpers

def literal_candidates(literal: str) -> list[Any]:
    """All plausible typed readings of an HTML attribute string."""
    out: list[Any] = [literal]
    s = literal.strip()
    if s.lower() in ("true", "false"):
        out.append(s.lower() == "true")
    if re.fullmatch(r"[-+]?\d+", s):
        out.append(int(s))
    elif re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", s):
        out.append(float(s))
    if s in ("null", ""):
        out.append(None)
    if s[:1] in "[{":
        try:
            out.append(json.loads(s))
        except ValueError:
            pass
    return out


def to_literal(value: Any) -> str:
    """Python scalar -> the attribute text the Designer writes (booleans are 'True'/'False')."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _is_type(v: Any, t: str) -> bool:
    if t == "boolean":
        return isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "integer":
        return (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, float) and v.is_integer())
    if t == "string":
        return isinstance(v, str)
    if t == "object":
        return isinstance(v, dict)
    if t == "array":
        return isinstance(v, list)
    if t == "null":
        return v is None
    return True


def _type_name(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    return "array" if isinstance(v, list) else "object"
