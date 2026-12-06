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
  1.2  2026-12-06  Adversarial review 2026-12-06, batch 2:
                   - A binding counts only when it is the WHOLE value and uses a marker TE2000 knows (C-F1).
                     Before, any %x%...%/x% anywhere in a value switched every check off for it. Not applied
                     inside trigger JSON, where Beckhoff embeds expressions in larger ones.
                   - An object that shares no key with its type is an error (D-F6); integer IEC types are
                     integers with their ranges (C-F10); UINT32 and the 64-bit names added (D-F15).
                   - check_trigger_list(): required keys per action type (C-F3, E-F1). Measured on 2,533
                     Designer-written pages before it was made an error: 0 violations.
                   - ingest(): ONE version per package, controls and value types from the same folder; the
                     framework's own events are stored; add=True keeps what is already ingested (X-N2, Y-F5,
                     D-F2). Before, controls came from the newest version and types from the first folder.
  1.3  2026-12-06  check_literal(): of equally short error lists, the reading that has the schema's type wins
                   ("600" for FontWeight: "not one of [...]", was "expected string, got number").
  1.4  2026-12-06  Engine stability S5: ingest() also reads the function descriptions (*.function.json) of the
                   packages - the functions a trigger's Function action calls - into "function_descriptions";
                   find_function() finds one by full or short name, read_function_description() reads one (also a
                   project's own), project_functions() reads a project's own. A package's entry counts its
                   functions; a package that holds only functions (Beckhoff.TwinCAT.HMI.Functions) can be added to
                   an ingested schema with add=True. Parameter types are not checked: BigInt, Locale, ProjectLocale
                   and TimeZone are defined by the HMI server, and no package ships their schema, so they are not
                   guessed.
  1.5  2026-12-06  Roadmap R1: a function description keeps its description text (first 200 characters);
                   search() finds functions too (by name or description), with the parameters a Function action
                   passes (call_parameters(): a ContextReference argument left out, "?" after an optional one,
                   "..." before a rest parameter). Before, an agent had no way to learn which functions the
                   packages hold.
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
# The markers of Beckhoff's own expression pattern (Trigger / Function schema): ^%(s|i|l|pp|tp|f|ctrl|ctx|tr|t)%.+%\/\1%$
# In 2,533 Designer-written pages only s, ctrl, tr, f, pp, ctx, l and i occur.
MARKERS = ("s", "i", "l", "pp", "tp", "f", "ctrl", "ctx", "tr", "t")
# ".*", not Beckhoff's ".+": the Designer itself writes the empty function expression %f%%/f% (5 pages of one
# public project); refusing it would reject Designer-written files.
BINDING_FULL = re.compile(r"^\s*%(" + "|".join(MARKERS) + r")%.*%/\1%\s*$", re.S)


def is_binding(value: Any) -> bool:
    """True when the whole value is one expression with a known marker. Only then does TE2000 resolve it; a
    value like 'Hidden %s%x%/s%' or '%S%x%/S%' is an ordinary (and usually wrong) literal."""
    return isinstance(value, str) and bool(BINDING_FULL.match(value))


def binding_note(value: Any) -> Optional[str]:
    """None when the text holds no expression or is one whole expression; otherwise what is wrong with it."""
    if not isinstance(value, str) or is_binding(value):
        return None
    m = BINDING.search(value)
    if not m:
        return None
    if m.group(1) not in MARKERS:
        return f"'%{m.group(1)}%' is not an expression marker TE2000 knows (known: {', '.join(MARKERS)})"
    return "the expression is only part of the value; TE2000 resolves an expression only when it is the whole value"

# tchmi:general types are built into the framework and not shipped as a schema file.
_NUMERIC = ("Number", "REAL", "LREAL")
_INTEGER: dict[str, tuple[Optional[int], Optional[int]]] = {
    "SINT": (-2**7, 2**7 - 1), "INT": (-2**15, 2**15 - 1), "DINT": (-2**31, 2**31 - 1), "LINT": (-2**63, 2**63 - 1),
    "USINT": (0, 2**8 - 1), "UINT": (0, 2**16 - 1), "UDINT": (0, 2**32 - 1), "ULINT": (0, 2**64 - 1),
    "BYTE": (0, 2**8 - 1), "WORD": (0, 2**16 - 1), "DWORD": (0, 2**32 - 1), "LWORD": (0, 2**64 - 1),
    "UINT32": (0, 2**32 - 1), "BigInt64": (-2**63, 2**63 - 1), "UnsignedBigInt64": (0, 2**64 - 1), "Integer": (None, None),
}
_STRINGY = ("String", "WSTRING", "DateTime", "TimeSpan", "Date", "Time", "TOD", "DT", "LTIME", "TIME", "DATE",
            "DATE_AND_TIME", "TIME_OF_DAY")
GENERAL_TYPES: dict[str, dict[str, Any]] = {
    "Boolean": {"type": "boolean"}, "BOOL": {"type": "boolean"},
    **{n: {"type": "number"} for n in _NUMERIC},
    **{n: {"type": "integer", **({"minimum": lo} if lo is not None else {}), **({"maximum": hi} if hi is not None else {})}
       for n, (lo, hi) in _INTEGER.items()},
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


def ingest(folders: Iterable[Path], add: bool = False) -> dict[str, Any]:
    """Read every control Description.json, Types.Schema.json and function description (*.function.json) under
    the given folders.

    One version per package: when a folder holds Controls 14.4.64 and 14.9.11, the newest is read as a whole
    (controls AND value types from the same folder) and the other is listed in "skipped_versions".
    add=True keeps what is already ingested and replaces only the packages found now (use it to add an own
    control or the BaseTemplate package to an existing schema). Without it the index is replaced.

    Returns the index (also written to the data dir). Raises ValueError if nothing usable is found.
    """
    found: dict[str, dict[str, list[Path]]] = {}
    for folder in folders:
        folder = Path(folder).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError(f"'{folder}' is not a folder.")
        for kind, pattern in (("desc", "Description.json"), ("types", "Types.Schema.json"), ("fn", "*.function.json")):
            for p in sorted(folder.rglob(pattern)):
                found.setdefault(_package_name(p), {"desc": [], "types": [], "fn": []})[kind].append(p)
    # the newest version of each package, whole
    by_base: dict[str, list[str]] = {}
    for pkg in found:
        by_base.setdefault(_package_base(pkg).lower(), []).append(pkg)
    chosen = sorted(max(names, key=lambda n: (_vkey(_package_version(n)), n)) for names in by_base.values())
    skipped_versions = sorted(n for names in by_base.values() for n in names if n not in chosen)

    controls: dict[str, dict[str, Any]] = {}
    types: dict[str, Any] = {}
    packages: dict[str, dict[str, Any]] = {}
    skipped: list[str] = []
    framework_events: list[str] = []
    functions: dict[str, dict[str, Any]] = {}
    for pkg in chosen:
        for p in found[pkg]["fn"]:
            try:
                read = read_function_description(p)
            except (OSError, ValueError) as e:
                skipped.append(f"{p}: {e}")
                continue
            if read:
                functions[read[0]] = {**read[1], "package": pkg}
                entry = packages.setdefault(pkg, {"name": pkg, "controls": 0, "versions": set()})
                entry["functions"] = entry.get("functions", 0) + 1
                if read[1]["version"]:
                    entry["versions"].add(read[1]["version"])
        for p in found[pkg]["desc"]:
            try:
                d = _load(p)
            except (OSError, ValueError) as e:
                skipped.append(f"{p}: {e}")
                continue
            if isinstance(d, dict) and "FrameworkDescription" in str(d.get("$schema", "")):
                # the framework's own file: the events a code-behind module may register (onInitialized ...)
                framework_events = sorted({str(e.get("name", "")).lstrip(".") for e in d.get("events", [])
                                           if isinstance(e, dict) and e.get("name")} | set(framework_events))
                continue
            if not _is_control_description(d):
                continue
            full = f"{d.get('namespace', '')}.{d['name']}".strip(".")
            ver = (d.get("version") or {}).get("full", "")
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
        for p in found[pkg]["types"]:
            try:
                d = _load(p)
            except (OSError, ValueError) as e:
                skipped.append(f"{p}: {e}")
                continue
            for k, v in (d.get("definitions") or {}).items():
                types.setdefault(k, v)
    no_controls = ("No control Description.json files found. Point this at the folder that holds the "
                   "Beckhoff.TwinCAT.HMI.Framework and Beckhoff.TwinCAT.HMI.Controls package folders.")
    if not controls and not (add and functions):
        raise ValueError(no_controls)
    for v in packages.values():
        v["versions"] = sorted(v["versions"])
    note = None
    try:
        old = read_json(index_path(), None)
    except ValueError:
        if add:
            raise         # "add" must keep what is there, and what is there cannot be read: the message names the file
        old = None        # a damaged index must not stop the ingest that replaces it
        note = f"the index that was there ({index_path().name}) could not be read and was replaced"
    if not controls and not (isinstance(old, dict) and old.get("controls")):
        # only function descriptions found, and no ingested schema to add them to
        raise ValueError(no_controls + " A package that holds only functions (Beckhoff.TwinCAT.HMI.Functions) can be added "
                         "to an ingested schema (add), not ingested alone.")
    if add and isinstance(old, dict) and old.get("controls"):
        new_bases = {_package_base(n).lower() for n in packages}
        kept_packages = [q for q in old.get("packages", []) if _package_base(q.get("name", "")).lower() not in new_bases]
        kept_names = {q["name"] for q in kept_packages}
        controls = {**{k: v for k, v in old["controls"].items() if v.get("package") in kept_names}, **controls}
        types = {**old.get("types", {}), **types}
        functions = {**{k: v for k, v in (old.get("function_descriptions") or {}).items() if _package_base(v.get("package", "")).lower() not in new_bases},
                     **functions}
        packages = {**{q["name"]: q for q in kept_packages}, **packages}
        framework_events = framework_events or list(old.get("framework_events", []))
    elif isinstance(old, dict) and old.get("packages"):
        lost = sorted({_package_base(q.get("name", "")) for q in old["packages"]} - {_package_base(n) for n in packages})
        if lost:
            note = (f"the index was REPLACED and no longer holds: {', '.join(lost)}. "
                    "Ingest all package folders in one call, or use add (schema-ingest --add) to keep what was there")
    index = {"index_version": INDEX_VERSION, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "packages": sorted(packages.values(), key=lambda x: x["name"]), "controls": controls, "types": types,
             "framework_events": framework_events, "function_descriptions": functions,
             "skipped": skipped, "skipped_versions": skipped_versions, "note": note}
    atomic_write_json(index_path(), index)
    return index


def read_function_description(path: Path) -> Optional[tuple[str, dict[str, Any]]]:
    """(full name, {name, namespace, arguments: [{name, type, required, rest}], result, version}) of a function
    description file (*.function.json: {"version": {"full"}, "function": {"name", "namespace", "arguments",
    "returnValue"}}); None when the file holds no function. Raises OSError / ValueError when it cannot be read."""
    d = _load(path)
    fn = d.get("function") if isinstance(d, dict) else None
    if not isinstance(fn, dict) or not isinstance(fn.get("name"), str) or not fn["name"]:
        return None
    args = [{"name": str(a.get("name", "")), "type": a.get("type"), "required": bool(a.get("required", False)),
             "rest": bool(a.get("restParameter", False))} for a in fn.get("arguments") or [] if isinstance(a, dict)]
    result = fn["returnValue"].get("type") if isinstance(fn.get("returnValue"), dict) else None
    namespace = str(fn.get("namespace") or "")
    version = d["version"].get("full", "") if isinstance(d.get("version"), dict) else ""
    return f"{namespace}.{fn['name']}".strip("."), {"name": fn["name"], "namespace": namespace, "arguments": args,
                                                     "result": result, "version": str(version or ""),
                                                     "description": str(fn.get("description") or "")[:200]}


def call_parameters(desc: dict[str, Any]) -> list[str]:
    """The parameters a Function action passes to this function, in order: a ContextReference argument (ctx) is
    left out (the framework puts it in), "?" follows an optional one, "..." precedes a rest parameter.
    ['recipe', 'target?'] for TeachRecipe(ctx, recipe, target = optional)."""
    return [("..." if a.get("rest") else "") + str(a.get("name", "")) + ("" if a.get("required") or a.get("rest") else "?")
            for a in desc.get("arguments", []) if not str(a.get("type") or "").endswith("/ContextReference")]


def project_functions(base: Path, skip: Iterable[str] = ()) -> dict[str, dict[str, Any]]:
    """The functions a project defines itself (*.function.json under `base`, folders named in `skip` left out),
    by full name. A file that cannot be read is left out."""
    out: dict[str, dict[str, Any]] = {}
    skip = set(skip)
    for p in sorted(Path(base).rglob("*.function.json")):
        if set(p.relative_to(base).parts[:-1]) & skip:
            continue
        try:
            read = read_function_description(p)
        except (OSError, ValueError):
            continue
        if read:
            out[read[0]] = {**read[1], "file": p.relative_to(base).as_posix()}
    return out


def find_function(functions: dict[str, dict[str, Any]], name: str) -> Optional[dict[str, Any]]:
    """A function by full name, or by its short name when exactly one function has it (older Designers wrote
    "SetLocale" for TcHmi.Functions.Beckhoff.SetLocale)."""
    if name in functions:
        return functions[name]
    short = [v for v in functions.values() if v.get("name") == name]
    return short[0] if len(short) == 1 else None


def _package_name(p: Path) -> str:
    parts = p.parts
    for i, part in enumerate(parts):
        if part.lower().startswith("beckhoff.twincat.hmi."):
            # NuGet cache layout: <package id>/<version>/... -> keep the version with the name
            if i + 1 < len(parts) and re.fullmatch(r"\d+(\.\d+)+", parts[i + 1]) and not re.search(r"\.\d+$", part):
                return f"{part}.{parts[i + 1]}"
            return part
    # fall back to the folder two levels above the control folder
    return p.parent.parent.name


def _package_base(name: str) -> str:
    """'Beckhoff.TwinCAT.HMI.Controls.14.4.64' -> 'Beckhoff.TwinCAT.HMI.Controls'."""
    return re.sub(r"\.\d+(\.\d+)*$", "", name)


def _package_version(name: str) -> str:
    m = re.search(r"\.(\d+(?:\.\d+)*)$", name)
    return m.group(1) if m else ""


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
            raise ValueError(f"No control schema ingested yet (looked for {index_path()}). Call the tool te2000_schema_ingest "
                             "with the folder that holds the Beckhoff.TwinCAT.HMI.* packages (the 'Packages' folder of the "
                             "HMI project). From a command line: python -m twincat_visu_mcp schema-ingest <that folder>  (plugin install: "
                             "python <plugin folder>/plugin/launch.py schema-ingest <that folder>, with TWINCAT_VISU_DATA set to the plugin's data folder)")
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

    def framework_events(self) -> set[str]:
        """Events of the framework itself (onInitialized, onLocaleChanged ...), from its Description.json.
        Empty when the framework package was not ingested or the index is older than schema.py 1.2."""
        return {str(e) for e in self.index.get("framework_events", []) if e}

    def function_descriptions(self) -> dict[str, dict[str, Any]]:
        """The function descriptions of the ingested packages by full name; empty when none was ingested (also for
        an index written before schema.py 1.4: ingest again to check Function actions)."""
        return dict(self.index.get("function_descriptions") or {})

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

    def validate(self, value: Any, schema: dict[str, Any], path: str = "$", depth: int = 0, strict: bool = False,
                 _part: bool = False) -> list[str]:
        """Minimal JSON-Schema validation (the subset Beckhoff's type schemas use). Binding expressions
        (%s%...%/s% etc.) are accepted wherever a value is expected.

        Default mode is LENIENT, calibrated on Designer-written 1.14 files: the Designer itself writes null
        for unset members, omits "required" members and adds keys the schema does not list. Those three
        checks therefore only run with strict=True; type and enum mismatches are always reported.

        One key check runs in lenient mode too: an object that shares NO key with a type that lists its keys is
        an error ({"colour": "red"} for a SolidColor). Not applied to the parts of an allOf (a part may describe
        other keys than the value uses) nor to types that allow free keys. `_part` is internal."""
        if depth > 40 or not isinstance(schema, dict) or not schema:
            return []
        if is_binding(value):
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
            errs += self.validate(value, s, path, depth + 1, strict, _part=True)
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
            open_keys = isinstance(schema.get("additionalProperties"), dict) or schema.get("additionalProperties") is True \
                or bool(schema.get("patternProperties"))
            if props and value and not strict and not _part and not open_keys and not (set(value) & set(props)):
                errs.append(f"{path}: has none of the keys of this type (it has: {', '.join(sorted(map(str, value))[:6])}; "
                            f"the type knows: {', '.join(sorted(props)[:8])})")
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
        if not known or not schema or is_binding(literal):
            return []
        results: list[list[str]] = []
        for cand in literal_candidates(literal):
            e = self.validate(cand, schema)
            if not e:
                return []
            results.append(e)
        # Of equally short error lists take the one of a reading that has the type the schema wants: its error
        # says what is wrong with the value, not that the value is of another type. "-3" for a UDINT says
        # "below the minimum 0" (not "expected integer, got string"); "600" for FontWeight says it is not one of
        # the names (not "expected string, got number", end-to-end test 2026-12-06). Otherwise the most
        # specific reading (number before text): "2.5" for a UDINT says "expected integer, got number".
        return min(reversed(results), key=lambda e: (len(e), _type_mismatch(e[0]))) if results else []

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
                # Keys an action cannot work without (every one of 56,633 WriteToSymbol, 662 Function and 76
                # ControlApiFunction actions in Designer-written pages has them).
                for key, kind, what in ACTION_REQUIRED.get(ot if isinstance(ot, str) else "", ()):
                    if key not in a:
                        errs.append(f"{path}[{i}]: {ot} has no '{key}' ({what}); the action does nothing without it "
                                    f"(keys given: {', '.join(sorted(k for k in a if k != 'objectType')) or 'none'})")
                    elif kind is not None and not isinstance(a[key], kind):
                        errs.append(f"{path}[{i}]: {ot} '{key}' must be {what}")
                if ot == "Condition":
                    # 1.14 writes "parts": [{"if": [...], "then": [...]}, {"else": [...]}]; older files write
                    # "expressions" with "true" / "false" branches (518 in public projects). Both are accepted.
                    if "parts" in a:
                        if not isinstance(a["parts"], list):
                            errs.append(f"{path}[{i}]: Condition 'parts' must be a list")
                        for j, part in enumerate(a["parts"] if isinstance(a["parts"], list) else []):
                            if not isinstance(part, dict):
                                errs.append(f"{path}[{i}].parts[{j}]: a part must be an object")
                            elif "if" in part and not isinstance(part["if"], list):
                                errs.append(f"{path}[{i}].parts[{j}]: 'if' must be a list of expressions, as the Designer writes it")
                    elif "expressions" not in a:
                        errs.append(f"{path}[{i}]: Condition has no 'parts'")
                    for key in ("true", "false"):
                        if isinstance(a.get(key), list):
                            actions(a[key], f"{path}[{i}].{key}")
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
        for full, f in sorted(self.function_descriptions().items()):
            if q in full.lower() or q in str(f.get("description", "")).lower():
                hits.append({"kind": "function", "function": full, "parameters": call_parameters(f),
                             "description": f.get("description", ""), "package": f.get("package", "")})
        return hits[:limit]


# ---------------------------------------------------------------------------------------------- helpers

# objectType -> ((key, required Python type or None for "any value", description), ...)
ACTION_REQUIRED: dict[str, tuple[tuple[str, Any, str], ...]] = {
    "WriteToSymbol": (("symbolExpression", str, "the symbol to write, e.g. %s%PLC1.MAIN.bStart%/s%"), ("value", None, "the value to write")),
    "Function": (("fn", str, "the function name"), ("fnParams", list, "a list of parameters")),
    "ControlApiFunction": (("control", str, "the id of the control"), ("fn", str, "the function name")),
}


def _type_mismatch(error: str) -> bool:
    """True for "$.x: expected integer, got string": the value is of another type than the schema wants."""
    return error.split(": ", 1)[-1].startswith("expected ")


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
