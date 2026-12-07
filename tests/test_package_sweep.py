"""Package sweep: every corner of the Beckhoff packages in TWINCAT_VISU_PACKAGES, checked against our tools.

test_real_packages.py checks chosen examples (the button has a text colour, a styled card builds). This module
goes through EVERYTHING the given packages define and asks one question each time: does our server accept
Beckhoff's own data, and does it build clean pages from it? Nothing is hand-picked, so a new package version
is swept completely the moment it is pointed at:

  ingest     every control Description.json and every value type of the packages is in our index, with all
             its attributes, events and functions
  types      every type the packages use resolves: attributes, event arguments, control function parameters
             and results, the arguments and results of function descriptions (*.function.json), and every
             $ref inside every value type
  defaults   every default Beckhoff ships (defaultValueInternal and defaultValue) fits its own type, and its
             attribute text (what the builder writes) reads back as a fitting value
  build      every visible control builds into a page with all of Beckhoff's defaults set, once with each kind
             of default: no ERROR, no WARN, every value accepted is in the page, the page rebuilds identically
             (page -> spec -> page) and passes through the design check without a crash
  bindings   every bindable attribute of every visible control takes a binding expression; a non-bindable one
             is refused
  events     every event of every visible control is accepted in a trigger without an EVENT warning, and in a
             code-behind handler without a CODE finding, as is every event of the framework itself
  functions  every function of every visible control is accepted in a ControlApiFunction action by the
             engine's reference check (no REF warning)
  themes     every value in Beckhoff's own .theme files names a property the control has and fits its type
  examples   every built-in example page lints without ERROR, never rebuilds into a different page, and
             passes through the design check without a crash; every Function action in them that calls a
             function these packages describe passes it a number of parameters the function takes
  patterns   every packaged pattern builds (page, control, snippet) or plans cleanly (bundle)
  bundles    every example bundle in examples/ plans cleanly into a minimal project
  house      the house theme fits the properties of these packages

Each test collects ALL offenders before it fails, and its message names control, attribute and reason (the
first LIMIT lines; the report file has every line). Each test also proves it looked: it counts what it checked
and fails when that count is zero, and the event and function checks prove with one wrong name that they can
fail at all.

Our own control (controls/, Scene3d) is ingested with the packages, so it is swept with them.

TWINCAT_VISU_SWEEP_REPORT=<file.json>  writes what every check looked at and every offender to that file (the
                                       local CI run sets it; a .md with the same content is written beside it).

Runs against whatever TWINCAT_VISU_PACKAGES holds: on GitHub the pinned Framework 14.3.500 and Controls 14.4.64,
in run-local-ci.ps1 also the Packages folder of your own HMI project. Like test_real_packages.py it FAILS when
the packages are not given (no test may be skipped).

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  First run against Ryan's project packages (Controls 14.9.10, Framework 14.7.23, BaseTemplate,
                   Functions, ResponsiveNavigation ...): two controls share the short name TcHmiBreadcrumb, so the
                   page with every visible control had one id twice and the code-behind check reported 2,128
                   events of controls "not in the bundle"; ids are now made from the full name. Types that only
                   function descriptions use and the server's general type table does not hold (BigInt, Locale,
                   ProjectLocale, TimeZone in Functions 14.7.3) are notes: nothing in the server reads function
                   descriptions yet. The value-type note names the packages, not two equal folder names.
  1.2  2026-12-06  Engine stability S5: the engine checks Function actions against the function descriptions, so
                   the notes say so; new check of the Function actions in the built-in examples (a function the
                   packages describe must take the number of parameters Beckhoff's own pages pass; functions they
                   do not describe are a note, as the pinned packages hold no Functions package). The engine's
                   namespace rule makes a name in a namespace the packages describe an offender (Ryan's packages:
                   all 25 such calls of the examples described).
  1.3  2026-12-07  The minimal project has the tsconfig.tpl.json of a TE2000 1.14 project (engine 1.10 warns
                   about a TypeScript code-behind file in a project without one: nothing would compile it).
"""
import json
import os
from pathlib import Path

import pytest

from twincat_visu_mcp.common.registry import load_house
from twincat_visu_mcp.te2000 import build, design, engine, formats, schema
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000 import patterns as pattern_store
from twincat_visu_mcp.te2000.examples import BUILTIN, Library, builtin_root
from twincat_visu_mcp.te2000.lint import lint_file, lint_page
from twincat_visu_mcp.te2000.spec import rebuild_check

PKG = os.environ.get("TWINCAT_VISU_PACKAGES", "")
REPORT = os.environ.get("TWINCAT_VISU_SWEEP_REPORT", "")
REPO = Path(__file__).resolve().parent.parent
SCENE3D = REPO / "controls"
EXAMPLE_BUNDLES = sorted((REPO / "examples").glob("*.bundle.json"))
LIMIT = 40                       # offender lines in a failure message; the report file holds all of them
GEOMETRY = {"left": 10, "top": 10, "width": 200, "height": 100}
GEOMETRY_ATTRS = {"data-tchmi-" + k for k in GEOMETRY} | {"data-tchmi-" + k + "-unit" for k in GEOMETRY}
TRIGGER = "data-tchmi-trigger"
EXTERNAL = ("tchmi:server#", "tchmi:project#")     # types the HMI server defines at run time: not in any package

_results: dict[str, dict] = {}


@pytest.fixture(scope="module", autouse=True)
def _packages_are_given():
    if not PKG or not Path(PKG).is_dir():
        pytest.fail(f"TWINCAT_VISU_PACKAGES is {'not set' if not PKG else repr(PKG) + ', not a folder'}. Run the tests with "
                    "run-tests.cmd or run-local-ci.cmd (they fetch the packages), or: python tools/fetch_test_packages.py "
                    ".test-packages, then set TWINCAT_VISU_PACKAGES to that folder", pytrace=False)
    yield
    if REPORT:
        _write_report(Path(REPORT))


def _write_report(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"packages": PKG, "checks": _results}
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"# Package sweep\n\nPackages: `{PKG}`\n"]
    for name, r in _results.items():
        lines.append(f"## {name}: {'OK' if not r['offenders'] else str(len(r['offenders'])) + ' offender(s)'}\n")
        lines += [f"- checked: {k} = {v}" for k, v in r["checked"].items()]
        lines += [f"- note: {n}" for n in r.get("notes", [])]
        lines += [f"- **{o}**" for o in r["offenders"]]
        lines.append("")
    path.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")


def _verdict(name: str, checked: dict[str, int], offenders: list[str], notes: list[str] = (), may_be_none: tuple[str, ...] = ()) -> None:
    """Record the result of one check, then fail with every offender when there is one, and when the check
    looked at nothing (a sweep that checks nothing must not pass). `may_be_none`: counts that may be zero
    because not every package set has such a thing (function descriptions)."""
    _results[name] = {"checked": dict(checked), "offenders": list(offenders), "notes": list(notes)}
    empty = [k for k, v in checked.items() if v <= 0 and k not in may_be_none]
    assert not empty, f"{name}: nothing was checked for {', '.join(empty)} ({checked}); the sweep did not run"
    if offenders:
        shown = "\n".join(offenders[:LIMIT])
        more = f"\n... and {len(offenders) - LIMIT} more (TWINCAT_VISU_SWEEP_REPORT has all)" if len(offenders) > LIMIT else ""
        pytest.fail(f"{name}: {len(offenders)} offender(s) in {checked}\n{shown}{more}", pytrace=False)


# ------------------------------------------------------------------------------------------------ fixtures

class Sweep:
    """The ingested packages plus Beckhoff's raw files of exactly the package versions the ingest chose."""

    def __init__(self, db: schema.SchemaDB, folders: list[Path]):
        self.db = db
        skipped = set(db.index.get("skipped_versions", []))
        self.descriptions: list[tuple[Path, dict]] = []          # raw ControlDescription files
        self.type_files: list[tuple[Path, dict]] = []            # raw Types.Schema.json files
        self.theme_files: list[Path] = []
        self.function_files: list[tuple[Path, dict]] = []       # raw *.function.json (FunctionDescription)
        self.unreadable: list[str] = []                         # files of the packages that are not JSON
        for folder in folders:
            for p in sorted(folder.rglob("Description.json")):
                d = self._read(p, skipped)
                if schema._is_control_description(d):
                    self.descriptions.append((p, d))
            self.type_files += [(p, d) for p in sorted(folder.rglob("Types.Schema.json")) if (d := self._read(p, skipped)) is not None]
            self.theme_files += [p for p in sorted(folder.rglob("*.theme")) if schema._package_name(p) not in skipped]
            self.function_files += [(p, d) for p in sorted(folder.rglob("*.function.json")) if (d := self._read(p, skipped)) is not None]
        self.visible = sorted(f for f, c in db.controls.items() if c["visible"])
        self._raw: dict[tuple[str, str], dict[str, dict]] = {}

    def _read(self, p: Path, skipped: set[str]):
        """The JSON of a package file, or None for a file of a version the ingest did not choose and for a file
        that is not JSON (listed in `unreadable`; the ingest check reports it)."""
        if schema._package_name(p) in skipped:
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            self.unreadable.append(f"{p}: {e}")
            return None

    def raw_attribute(self, full: str, name: str) -> dict:
        """Beckhoff's own entry for attribute `name` of control `full`, in the version the index holds."""
        if not self._raw:
            for _, d in self.descriptions:
                key = (f"{d.get('namespace', '')}.{d['name']}".strip("."), (d.get("version") or {}).get("full", ""))
                self._raw[key] = {str(a.get("name", "")).lower(): a for a in d.get("attributes", [])}
        return self._raw[(full, self.db.controls[full]["version"])][name]


@pytest.fixture(scope="module")
def sweep(tmp_path_factory):
    old = os.environ.get("TWINCAT_VISU_DATA")
    os.environ["TWINCAT_VISU_DATA"] = str(tmp_path_factory.mktemp("sweep-data"))
    folders = [Path(PKG).resolve(), SCENE3D]
    try:
        yield Sweep(schema.SchemaDB(schema.ingest(folders)), folders)
    finally:
        if old is None:
            os.environ.pop("TWINCAT_VISU_DATA", None)
        else:
            os.environ["TWINCAT_VISU_DATA"] = old


def _short(full: str) -> str:
    return full.rsplit(".", 1)[-1]


def _cid(full: str) -> str:
    """A control id for the control type, from its FULL name: two packages may have a control of the same short
    name (TcHmiBreadcrumb in ResponsiveNavigation and in BaseTemplate).
    'TcHmi.Controls.Beckhoff.TcHmiButton' -> 'swp_TcHmi_Controls_Beckhoff_TcHmiButton'."""
    return "swp_" + full.replace(".", "_")


def _project(root: Path, db: schema.SchemaDB) -> Path:
    """A minimal TE2000 project: project file, packages.config with the ingested framework version,
    Properties/tchmiconfig.json, the TypeScript template tsconfig.tpl.json and a desktop view."""
    root.mkdir(parents=True, exist_ok=True)
    fw = next((v for p in db.index.get("packages", []) if p["name"].lower().startswith("beckhoff.twincat.hmi.framework")
               for v in p.get("versions", [])[-1:]), "")
    (root / "Hmi.hmiproj").write_text('<Project>\n  <ItemGroup>\n    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n'
                                      '    </Content>\n  </ItemGroup>\n</Project>\n', encoding="utf-8")
    (root / "packages.config").write_text(f'<packages><package id="Beckhoff.TwinCAT.HMI.Framework" version="{fw}" /></packages>\n',
                                          encoding="utf-8")
    (root / "Properties").mkdir(exist_ok=True)
    (root / "Properties" / "tchmiconfig.json").write_text(json.dumps({"startupView": "Desktop.view", "themes": {}, "languages": {},
                                                       "dependencyFiles": []}, indent=2), encoding="utf-8")
    (root / "tsconfig.tpl.json").write_text(json.dumps({"compileOnSave": True, "compilerOptions": {"module": "ES2022", "target": "ES2022"},
                                                        "exclude": ["$(Output).Path/"],
                                                        "include": ["$(Beckhoff.TwinCAT.HMI.Framework).InstallPath/TcHmi.d.ts"]}, indent=2),
                                            encoding="utf-8")
    (root / "Desktop.view").write_text('<div id="Desktop" data-tchmi-type="TcHmi.Controls.System.TcHmiView" data-tchmi-width="1920" '
                                       'data-tchmi-height="1080" data-tchmi-width-unit="px" data-tchmi-height-unit="px">\n</div>\n',
                                       encoding="utf-8")
    return root


# ------------------------------------------------------------------------------------------------ ingest

def test_every_control_and_member_of_the_packages_is_in_the_index(sweep):
    db, n = sweep.db, {"controls": 0, "attributes": 0, "events": 0, "functions": 0}
    offenders = [f"not readable, so not in the index: {x}" for x in sweep.unreadable]
    for p, d in sweep.descriptions:
        full = f"{d.get('namespace', '')}.{d['name']}".strip(".")
        if full not in db.controls:
            offenders.append(f"{full} ({p.parent.name}/Description.json) is not in the index")
            continue
        if db.controls[full]["version"] != (d.get("version") or {}).get("full", ""):
            continue                       # an older copy of the same control: the index keeps the newest
        n["controls"] += 1
        c = db.controls[full]
        for kind, raw_names, ours in (
                ("attribute", [a["name"].lower() for a in d.get("attributes", []) if a.get("name")], set(c["attributes"])),
                ("event", [e.get("name", "") for e in d.get("events", [])], {e["name"] for e in c["events"]}),
                ("function", [f.get("name", "") for f in d.get("functions", [])], {f["name"] for f in c["functions"]})):
            n[kind + "s"] += len(raw_names)
            offenders += [f"{_short(full)}: {kind} {x} is missing from the index" for x in raw_names if x not in ours]
            offenders += [f"{_short(full)}: {kind} {x} is in the index but not in the package" for x in sorted(ours - set(raw_names))]
    _verdict("ingest: controls, attributes, events, functions", n, offenders)


def _plain(node):
    """A type reduced to what it accepts, for comparing two definitions: without description, title and
    default (they change nothing a value is checked against), enum members as a set (MeasurementUnitOrFactor
    lists px, %, factor in the framework and factor, px, % in TcHmiGrid)."""
    if isinstance(node, dict):
        return {k: (sorted(map(json.dumps, v)) if k == "enum" and isinstance(v, list) else _plain(v))
                for k, v in node.items() if k not in ("description", "title", "default")}
    if isinstance(node, list):
        return [_plain(v) for v in node]
    return node


def _meaning(db: schema.SchemaDB, node):
    """What a definition means: an alias ({"$ref": ...} and nothing else) is followed to the type it names."""
    for _ in range(8):
        if not (isinstance(node, dict) and set(node) - {"description", "title"} == {"$ref"}):
            break
        target, known = db.resolve_ref(node["$ref"])
        if not known:
            break
        node = target
    return json.dumps(_plain(node), sort_keys=True)


def test_every_value_type_of_the_packages_is_in_the_index(sweep):
    """The index is one flat namespace, as the framework's own type registry is. A name defined twice with
    different meanings is a problem only when something uses that name: Beckhoff keeps old short aliases
    (ChartYAxisDefinitionList in TcHmiLineChart AND TcHmiTrendLineChart, each pointing at its own control's
    type) that no attribute refers to; those are listed as notes."""
    db, offenders, notes, seen, n = sweep.db, [], [], {}, {"type files": 0, "value types": 0}
    used = {a["type"].split("#/definitions/", 1)[-1].split("/", 1)[0] for c in db.controls.values() for a in c["attributes"].values()}
    used |= {ref.split("#/definitions/", 1)[-1].split("/", 1)[0] for t in db.types.values() for _, ref in _refs(t)}
    for p, d in sweep.type_files:
        n["type files"] += 1
        for k, v in (d.get("definitions") or {}).items():
            n["value types"] += 1
            if k not in db.types:
                offenders.append(f"{k} ({p}) is not in the index")
            elif k in seen and _meaning(db, seen[k][1]) != _meaning(db, v):
                text = (f"{k} means something else in {schema._package_name(seen[k][0])} ({seen[k][0].parent.parent.name}) and in "
                        f"{schema._package_name(p)} ({p.parent.parent.name}); the index holds the first")
                (offenders if k in used else notes).append(text + ("" if k in used else " (nothing refers to this name)"))
            seen.setdefault(k, (p, v))
    _verdict("ingest: value types", n, offenders, notes)


# ------------------------------------------------------------------------------------------------ types

def _ref_problem(db: schema.SchemaDB, ref: str) -> str:
    """'' when the reference resolves, or is to a type the HMI server defines at run time."""
    if ref.startswith(EXTERNAL):
        return ""
    s, known = db.resolve_ref(ref)
    return "" if known else f"$ref {ref} does not resolve"


def _used_types(sweep: Sweep):
    """(kind, where, type reference) of every type the packages use."""
    for p, d in sweep.descriptions:
        ctl = d["name"]
        for a in d.get("attributes", []):
            yield "attributes", f"{ctl}.{a.get('name')}", a.get("type", "")
        for e in d.get("events", []):
            for i, arg in enumerate(e.get("arguments") or []):
                yield "event arguments", f"{ctl}{e.get('name')} argument {i + 1}", arg.get("type", "")
        for f in d.get("functions", []):
            if f.get("type"):
                yield "function parameters and results", f"{ctl}.{f.get('name')}() result", f["type"]
            for arg in f.get("params") or []:
                yield "function parameters and results", f"{ctl}.{f.get('name')}({arg.get('name')})", arg.get("type", "")
    for p, d in sweep.function_files:
        fn = d.get("function") or {}
        name = f"{fn.get('namespace', '')}.{fn.get('name', p.stem)}".strip(".")
        if isinstance(fn.get("returnValue"), dict) and fn["returnValue"].get("type"):
            yield "function descriptions", f"{name} result", fn["returnValue"]["type"]
        for arg in fn.get("arguments") or []:
            yield "function descriptions", f"{name}({arg.get('name')})", arg.get("type", "")


def test_every_type_the_packages_use_resolves(sweep):
    """Function descriptions (*.function.json, the functions a Function action calls) are checked for their types
    too, but a type they use that does not resolve is a note: nothing in the server reads function descriptions
    yet (a Function action's name and parameters are not checked against them). Functions 14.7.3 uses general
    types the server's table does not hold (BigInt, Locale, ProjectLocale, TimeZone); the HMI server defines them,
    no package ships them, so they are not guessed here. An attribute, event or control function with such a
    type is an offender: the builder would take any value for it."""
    db, offenders, external = sweep.db, [], set()
    unread: dict[str, list[str]] = {}               # type of a function description that does not resolve -> where
    n = {"attributes": 0, "event arguments": 0, "function parameters and results": 0, "function descriptions": 0}
    for kind, where, ref in _used_types(sweep):
        n[kind] += 1
        if not ref:
            offenders.append(f"{where}: has no type")
            continue
        if ref.startswith(EXTERNAL):
            external.add(ref)
        problem = _ref_problem(db, ref)
        if problem and kind == "function descriptions":
            unread.setdefault(ref, []).append(where)
        elif problem:
            offenders.append(f"{where}: type {problem}")
    notes = [f"{len(external)} type(s) the HMI server defines at run time accept any value: {', '.join(sorted(external))}"] if external else []
    if sweep.function_files:
        notes.append(f"{len(sweep.function_files)} function description(s): types checked; Function actions are checked against "
                     "them by name and number of parameters, not by type")
    notes += [f"function descriptions use {ref}, which the server's type table does not hold ({len(w)}x: {', '.join(w[:4])}"
              f"{' ...' if len(w) > 4 else ''}); parameter types of Function actions are not checked" for ref, w in sorted(unread.items())]
    _verdict("types: every type the packages use resolves", n, offenders, notes,
             may_be_none=("event arguments", "function parameters and results", "function descriptions"))


def _refs(node, path="$"):
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            yield path, node["$ref"]
        for k, v in node.items():
            yield from _refs(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _refs(v, f"{path}[{i}]")


def test_every_ref_inside_every_value_type_resolves(sweep):
    db, offenders, n = sweep.db, [], {"value types": 0, "references": 0}
    for name, t in sorted(db.types.items()):
        n["value types"] += 1
        for path, ref in _refs(t):
            n["references"] += 1
            problem = _ref_problem(db, ref)
            if problem:
                offenders.append(f"{name} at {path}: {problem}")
    _verdict("types: every $ref inside every value type resolves", n, offenders)


def test_every_value_type_can_be_used(sweep):
    """kinds() and is_complex() answer for every type, and every value a type itself names as allowed (enum
    members, its default) fits it and reads back from its attribute text. A type's own "default" keyword that
    its own enum does not list is Beckhoff's slip (TcHmiTachometer.GaugeAlignment: default "Inside", enum
    Start/Center/End); the keyword has no effect on what the framework takes, so it is a note."""
    db, offenders, notes, n = sweep.db, [], [], {"value types": 0, "named values": 0}
    for name in sorted(db.types):
        ref = schema.FRAMEWORK_PREFIX + name
        n["value types"] += 1
        try:
            kinds = db.kinds(ref)
            db.is_complex(ref)
        except Exception as e:                      # noqa: BLE001 - a crash on Beckhoff's own type is the finding
            offenders.append(f"{name}: kinds/is_complex raised {type(e).__name__}: {e}")
            continue
        if not kinds:
            offenders.append(f"{name}: kinds() is empty")
        t = db.types[name]
        named = [(v, "enum") for v in t.get("enum", [])] if isinstance(t.get("enum"), list) else []
        if "default" in t:
            named.append((t["default"], "default"))
        for v, kind in named:
            n["named values"] += 1
            errs = db.validate(v, t)
            if errs and kind == "default":
                notes.append(f"{name}: Beckhoff's own default {json.dumps(v)} does not fit the type: {errs[0]}")
            elif errs:
                offenders.append(f"{name}: its own value {json.dumps(v)} does not fit: {errs[0]}")
            elif not isinstance(v, (dict, list)) and v is not None and db.check_literal(schema.to_literal(v), ref):
                offenders.append(f"{name}: its own value {json.dumps(v)} written as {schema.to_literal(v)!r} does not read back: "
                                 f"{db.check_literal(schema.to_literal(v), ref)[0]}")
    _verdict("types: every value type can be used", n, offenders, notes)


# ------------------------------------------------------------------------------------------------ defaults

DEFAULT_KEYS = ("defaultValueInternal", "defaultValue")


def _check_value(db: schema.SchemaDB, type_ref: str, value) -> list[str]:
    s, known = db.type_schema(type_ref)
    if type_ref.endswith("/TriggerList"):
        return db.check_trigger_list(value)
    return db.validate(value, s) if known and s else []


def test_every_beckhoff_default_fits_its_type(sweep):
    """An empty text Beckhoff ships for a type that does not take one (TcHmiImage src = "", Path with
    minLength 1) is a note: it means "no value", and the builder leaves it out (build.py 2.4); the build
    test below proves that."""
    db, offenders, notes, n = sweep.db, [], [], {"defaults": 0, "attribute texts": 0}
    for p, d in sweep.descriptions:
        ctl = d["name"]
        for a in d.get("attributes", []):
            for key in DEFAULT_KEYS:
                v = a.get(key)
                if key not in a or v is None:
                    continue
                n["defaults"] += 1
                errs = _check_value(db, a.get("type", ""), v)
                if errs and v == "":
                    notes.append(f"{ctl}.{a['name']} {key}=\"\": {errs[0]}; the builder leaves an empty text out")
                    continue
                if errs:
                    offenders.append(f"{ctl}.{a['name']} {key}={json.dumps(v)[:60]}: {errs[0]}")
                    continue
                if not isinstance(v, (dict, list)):
                    n["attribute texts"] += 1
                    errs = db.check_literal(schema.to_literal(v), a.get("type", ""))
                    if errs:
                        offenders.append(f"{ctl}.{a['name']} {key}={json.dumps(v)[:60]} written as {schema.to_literal(v)!r} "
                                         f"does not read back: {errs[0]}")
    _verdict("defaults: every Beckhoff default fits its type", n, offenders, notes)


# ------------------------------------------------------------------------------------------------ build

def _defaults_spec(sweep: Sweep, full: str, key: str) -> tuple[dict, int]:
    """Spec of a page with the control and every writable attribute set to Beckhoff's default of kind `key`.
    An inherited attribute takes the default from the description of the control that defines it."""
    props: dict = dict(GEOMETRY)
    for name, a in sorted(sweep.db.attributes(full).items()):
        v = sweep.raw_attribute(a["definedIn"], name).get(key)
        if name in GEOMETRY_ATTRS or a["readOnly"] or v is None:
            continue
        props[name] = v
    spec = {"file_name": "Sweep.content", "root": {"props": {"width": 1280, "height": 720}},
            "controls": [{"type": full, "id": _cid(full), "props": props}]}
    return spec, len(props) - len(GEOMETRY)


def _build_and_lint(db: schema.SchemaDB, spec: dict, label: str, offenders: list[str]):
    """Build the spec; every refusal, ERROR and WARN is an offender. Returns the build result or None."""
    try:
        res = build.build(spec, db)
    except build.SpecError as e:
        offenders += [f"{label}: build refused: {x}" for x in e.problems]
        return None
    for f in res["findings"]:
        if f.level in ("ERROR", "WARN"):
            offenders.append(f"{label}: {f.level} {f.rule} {f.message}")
    return res


def _written(res: dict, cid: str) -> dict:
    """Attribute -> text or JSON value, as the control `cid` stands in the built page."""
    c = next(x for x in pg.parse_text(res["text"], "Sweep.content").controls() if x.id == cid)
    return {**c.attrs, **{s.target: s.value for s in c.scripts}}


def test_every_visible_control_builds_with_beckhoff_defaults(sweep):
    """Twice per control: with every defaultValueInternal (what the framework assumes) and with every
    defaultValue (what the Designer offers). Read-only attributes are not written (the Designer cannot).
    Each page must hold every value the builder accepted (an empty text it left out says so in an INFO
    EMPTY finding), rebuild identically and survive the design check."""
    db, offenders, n = sweep.db, [], {"controls": 0, "attributes set": 0, "pages rebuilt identically": 0}
    profile = design.load_profile("balanced")
    for full in sweep.visible:
        n["controls"] += 1
        for key in DEFAULT_KEYS:
            spec, count = _defaults_spec(sweep, full, key)
            label = f"{_short(full)} ({key})"
            res = _build_and_lint(db, spec, label, offenders)
            if res is None:
                continue
            n["attributes set"] += count
            written = _written(res, _cid(full))
            left_out = {f.message.split("=", 1)[0] for f in res["findings"] if f.rule == "EMPTY" and f.level == "INFO"}
            offenders += [f"{label}: {k} was accepted but is not in the page" for k in spec["controls"][0]["props"]
                          if k.startswith("data-tchmi-") and k not in written and k not in left_out]
            page = pg.parse_text(res["text"], "Sweep.content")
            rebuilt = rebuild_check(page, db)["rebuild"]
            if rebuilt["status"] == "identical":
                n["pages rebuilt identically"] += 1
            else:
                offenders.append(f"{label}: page -> spec -> page is '{rebuilt['status']}': {'; '.join(rebuilt['differences'][:3])}")
            try:
                design.check_page(page, profile)
            except Exception as e:                  # noqa: BLE001 - a crash is the finding
                offenders.append(f"{label}: design check raised {type(e).__name__}: {e}")
    _verdict("build: every visible control with Beckhoff's defaults", n, offenders)


BINDING = "%s%PLC1.MAIN.stSweep.value%/s%"


def test_every_bindable_attribute_takes_a_binding(sweep):
    db, offenders, n = sweep.db, [], {"controls": 0, "bindable attributes": 0}
    for full in sweep.visible:
        n["controls"] += 1
        props = {name: BINDING for name, a in sorted(db.attributes(full).items()) if a["bindable"]}
        n["bindable attributes"] += len(props)
        res = _build_and_lint(db, {"file_name": "Sweep.content", "root": {"props": {"width": 1280, "height": 720}},
                                   "controls": [{"type": full, "id": _cid(full), "props": props}]}, _short(full), offenders)
        if res is not None:
            written = _written(res, _cid(full))
            offenders += [f"{_short(full)}: {k} is not written as the binding" for k in props if written.get(k) != BINDING]
    # the check can fail: a non-bindable attribute refuses a binding
    fixed = next(((f, name) for f in sweep.visible for name, a in sorted(db.attributes(f).items()) if not a["bindable"]), None)
    if fixed:
        with pytest.raises(build.SpecError, match="is not bindable"):
            build.build({"file_name": "Sweep.content", "controls": [{"type": fixed[0], "id": "probe", "props": {fixed[1]: BINDING}}]}, db)
    _verdict("bindings: every bindable attribute of every visible control", n, offenders)


def test_every_event_can_trigger(sweep):
    db, offenders, n = sweep.db, [], {"controls": 0, "events": 0}
    for full in sweep.visible:
        events = db.events(full)
        if not events:
            continue
        n["controls"] += 1
        n["events"] += len(events)
        cid = _cid(full)
        trig = [{"event": f"{cid}.{e.lstrip('.')}", "actions": []} for e in events]
        spec = {"file_name": "Sweep.content", "root": {"props": {"width": 1280, "height": 720}},
                "controls": [{"type": full, "id": cid, "props": {**GEOMETRY, "trigger": trig}}]}
        _build_and_lint(db, spec, _short(full), offenders)
    # the check can fail: an event the control does not have gives an EVENT warning
    probe: list[str] = []
    full = sweep.visible[0]
    _build_and_lint(db, {"file_name": "Sweep.content", "controls": [{"type": full, "id": "probe", "props": {
        **GEOMETRY, "trigger": [{"event": "probe.onNoSuchEvent", "actions": []}]}}]}, "probe", probe)
    assert any("EVENT" in x for x in probe), f"an unknown event gave no EVENT warning: {probe}"
    _verdict("events: every event of every visible control in a trigger", n, offenders)


def test_every_event_is_accepted_in_code_behind(sweep, tmp_path):
    """One code-behind module with a handler for every event of every visible control and for every event of
    the framework itself (onInitialized ...), on a page that holds every visible control."""
    db, n = sweep.db, {"controls": 0, "control events": 0, "framework events": 0}
    handlers = []
    for full in sweep.visible:
        events = db.events(full)
        n["controls"] += 1
        n["control events"] += len(events)
        handlers += [{"event": f"{_cid(full)}.{e.lstrip('.')}", "body": "return;"} for e in events]
    for e in sorted(db.framework_events()):
        n["framework events"] += 1
        handlers.append({"event": e, "body": "return;"})
    probe = f"{_cid(sweep.visible[0])}.onNoSuchEvent"
    bundle = {"name": "sweep-events", "files": [{"dir": "Pages", "spec": {
        "file_name": "SweepEvents.content", "root": {"props": {"width": 1280, "height": 720}},
        "controls": [{"type": f, "id": _cid(f), "props": dict(GEOMETRY)} for f in sweep.visible]}}],
        "code_behind": [{"file_name": "CodeBehindSweep.ts", "handlers": handlers + [{"event": probe, "body": "return;"}]}]}
    pl = engine.plan(bundle, _project(tmp_path / "Hmi", db), db)
    code = [f for f in pl["findings"] if f.rule == "CODE"]
    assert any(f.control == probe for f in code), f"an unknown event gave no CODE finding: {[f.text() for f in code]}"
    offenders = [f"{f.level} CODE {f.control}: {f.message}" for f in code if f.control != probe]
    offenders += [f"plan problem: {x}" for x in pl["problems"]]
    offenders += [f"{f.level} {f.rule} {f.message}" for f in pl["findings"] if f.level == "ERROR" and f.rule != "CODE"]
    _verdict("events: every event in a code-behind handler", n, offenders)


def test_every_control_function_is_accepted_by_the_reference_check(sweep, tmp_path):
    db, n = sweep.db, {"controls": 0, "functions": 0}
    with_fn = [f for f in sweep.visible if db.functions(f)]
    actions = []
    for full in with_fn:
        n["controls"] += 1
        for fn in db.functions(full):
            n["functions"] += 1
            actions.append({"objectType": "ControlApiFunction", "active": True, "control": _cid(full), "fn": fn["name"], "fnParams": []})
    probe = {"objectType": "ControlApiFunction", "active": True, "control": _cid(with_fn[0]) if with_fn else "", "fn": "noSuchFunction", "fnParams": []}
    controls = [{"type": f, "id": _cid(f), "props": dict(GEOMETRY)} for f in with_fn]
    controls.append({"type": "TcHmiButton", "id": "swp_Caller", "props": {**GEOMETRY, "trigger": [
        {"event": "swp_Caller.onPressed", "actions": actions + [probe]}]}})
    bundle = {"name": "sweep-functions", "files": [{"dir": "Pages", "spec": {
        "file_name": "SweepFunctions.content", "root": {"props": {"width": 1280, "height": 720}}, "controls": controls}}]}
    pl = engine.plan(bundle, _project(tmp_path / "Hmi", db), db)
    refs = [f.message for f in pl["findings"] if f.rule == "REF"]
    assert any("noSuchFunction" in m for m in refs), f"an unknown function gave no REF warning: {refs}"
    offenders = [m for m in refs if "noSuchFunction" not in m]
    offenders += [f"plan problem: {p}" for p in pl["problems"]]
    offenders += [f"{f.level} {f.rule} {f.message}" for f in pl["findings"] if f.level == "ERROR"]
    _verdict("functions: every function of every visible control in a ControlApiFunction action", n, offenders)


# ------------------------------------------------------------------------------------------------ themes

def test_every_value_in_beckhoffs_theme_files_fits(sweep):
    db, offenders, n = sweep.db, [], {"theme files": 0, "values": 0}
    for p in sweep.theme_files:
        n["theme files"] += 1
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        for full, entry in (d.get("controlTypeValues") or {}).items():
            if full not in db.controls:
                offenders.append(f"{p.parent.parent.parent.name}/{p.parent.name}/{p.name}: control {full} is not in the index")
                continue
            by_prop = {a.get("propertyName"): (name, a) for name, a in db.attributes(full).items()}
            for prop, v in ((entry or {}).get("attributes") or {}).items():
                n["values"] += 1
                if prop not in by_prop:
                    offenders.append(f"{_short(full)} {p.parent.name}/{p.name}: property {prop} is not an attribute of the control")
                    continue
                errs = _check_value(db, by_prop[prop][1]["type"], v) if v is not None else []
                if errs:
                    offenders.append(f"{_short(full)} {p.parent.name}/{p.name}: {prop}={json.dumps(v)[:60]}: {errs[0]}")
    _verdict("themes: every value in Beckhoff's .theme files", n, offenders)


def test_the_house_theme_fits_these_packages(sweep):
    theme, problems = formats.check_theme(formats.house_theme(load_house()), sweep.db)
    n = {"classes": len((theme or {}).get("classes", {})), "values": sum(len(v) for v in (theme or {}).get("classes", {}).values())}
    _verdict("house: the house theme against these packages", n, problems, (theme or {}).get("notes", []))


# ------------------------------------------------------------------------------------------------ examples, patterns, bundles

def test_every_built_in_example_page(sweep):
    db, offenders, n = sweep.db, [], {"pages": 0, "controls": 0}
    lib = Library({BUILTIN: builtin_root()})
    profile = design.load_profile("balanced")
    for f in lib.files(BUILTIN):
        n["pages"] += 1
        page = lib.page(f)
        n["controls"] += sum(1 for _ in page.controls())
        offenders += [f"{f.name}: {x.text()}" for x in lint_page(page, f.suffix.lower(), db, {}) if x.level == "ERROR"]
        status = rebuild_check(page, db)["rebuild"]["status"]
        if status == "differs":
            offenders.append(f"{f.name}: rebuilds into a different page")
        try:
            design.check_page(page, profile)
        except Exception as e:                      # noqa: BLE001 - a crash on a real page is the finding
            offenders.append(f"{f.name}: design check raised {type(e).__name__}: {e}")
    _verdict("examples: every built-in example page", n, offenders)


def _function_actions(value):
    """Every Function action ({"objectType": "Function", "fn": ...}) inside a JSON value."""
    if isinstance(value, dict):
        if value.get("objectType") == "Function" and isinstance(value.get("fn"), str):
            yield value
        for v in value.values():
            yield from _function_actions(v)
    elif isinstance(value, list):
        for v in value:
            yield from _function_actions(v)


def test_every_function_action_of_the_built_in_examples(sweep):
    """Every Function action in a trigger of the built-in examples through the engine's own rule (engine._check_function_call):
    a warning there is a warning the user would get on a page made from Beckhoff's examples, so it is an offender.
    A function these packages do not describe is a note (a sample project's own function, or a package that is not
    among the given ones - Beckhoff.TwinCAT.HMI.Functions is a package of its own)."""
    functions = sweep.db.function_descriptions()
    lib = Library({BUILTIN: builtin_root()})
    n = {"function actions": 0, "described": 0}
    offenders, unknown = [], {}
    for f in lib.files(BUILTIN):
        for c in lib.page(f).controls():
            for s in c.scripts:
                for action in _function_actions(s.value) if s.valid and s.target == "data-tchmi-trigger" else []:
                    n["function actions"] += 1
                    desc = schema.find_function(functions, action["fn"])
                    n["described"] += desc is not None
                    told = []
                    engine._check_function_call(action, desc, lambda what, text: told.append(f"{f.name} {c.label}: {text}"), functions)
                    offenders += told
                    if desc is None and not told:
                        unknown.setdefault(action["fn"], []).append(f.name)
    notes = [f"{len(unknown)} function name(s) these packages do not describe, in namespaces they do not describe either (the "
             "engine leaves them alone): " + ", ".join(f"{k} ({len(v)}x)" for k, v in sorted(unknown.items())[:12])
             + (" ..." if len(unknown) > 12 else "")] if unknown else []
    _verdict("functions: every Function action of the built-in examples", n, offenders, notes, may_be_none=("described",))


def test_every_packaged_pattern_builds_or_plans(sweep, tmp_path):
    db, offenders, n = sweep.db, [], {"patterns": 0}
    lib = Library({BUILTIN: builtin_root()})
    host = {"file_name": "Host.content", "root": {"props": {"width": 1280, "height": 720}}}
    for p in pattern_store.builtin():
        n["patterns"] += 1
        name, kind = p["name"], p.get("kind")
        try:
            if kind == "bundle":
                pl = engine.plan(pattern_store.resolve(name, lib, db, id_prefix="zz")["bundle"], _project(tmp_path / name, db), db)
                offenders += [f"{name}: plan problem: {x}" for x in pl["problems"]]
                offenders += [f"{name}: {f.level} {f.rule} {f.message}" for f in pl["findings"] if f.level in ("ERROR", "WARN")]
                continue
            if kind == "page":
                ext = p["file"].rsplit(".", 1)[1]
                r = pattern_store.resolve(name, lib, db, id_prefix="zz", file_name=f"Copy.{ext}")
                spec = r["spec"]
            else:
                r = pattern_store.resolve(name, lib, db, id_prefix="zz")
                spec = {**host, "controls": r["spec"]["controls"]}
            offenders += [f"{name}: blocking loss: {x}" for x in r.get("losses", []) if x.get("blocking")]
            _build_and_lint(db, spec, name, offenders)
        except (ValueError, KeyError) as e:
            offenders.append(f"{name}: {type(e).__name__}: {e}")
    _verdict("patterns: every packaged pattern", n, offenders)


@pytest.mark.parametrize("bundle_file", EXAMPLE_BUNDLES, ids=lambda p: p.name)
def test_every_example_bundle_plans_cleanly(sweep, tmp_path, bundle_file):
    db = sweep.db
    pl = engine.plan(json.loads(bundle_file.read_text(encoding="utf-8")), _project(tmp_path / "Hmi", db), db)
    offenders = [f"plan problem: {x}" for x in pl["problems"]]
    offenders += [f"{f.level} {f.rule} {f.message}" for f in pl["findings"] if f.level in ("ERROR", "WARN")]
    _verdict(f"bundles: {bundle_file.name}", {"outputs": len(pl["outputs"])}, offenders)
