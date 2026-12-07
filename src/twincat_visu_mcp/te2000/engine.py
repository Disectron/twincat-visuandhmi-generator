"""The engine: one bundle in, every TwinCAT 3 HMI file it needs out.

A bundle describes a piece of HMI as data. The engine checks the whole bundle together and then writes all
files in one step, or none. It creates TwinCAT 3 HMI files only (TE2000 now; TF1800 .TcVIS is a later
emitter). It writes nothing on the PLC side.

  plan(bundle, project_root, db)      -> what would be written, every problem and finding. Writes nothing.
  apply(plan, overwrite, register)    -> writes all outputs (all or nothing; replaced files are copied to the run's backup folder)

Bundle
  {
    "name": "dosing-valves",
    "files": [
      {"dir": "UserControls", "spec": { ...page spec with "file_name": "DosingValve.usercontrol", "parameters": [...] }},
      {"dir": "Pages",        "spec": { ...page spec with "file_name": "Valves.content" }}
    ],
    "localization": {"en": {"VALVE_OPEN": "Open"}, "de": {"VALVE_OPEN": "Offen"}},
    "code_behind":  [{"file_name": "CodeBehindValves.ts", "handlers": [{"event": "btn_Reset.onPressed", "body": "..."}]}],
    "theme":        {"name": "Transflo-Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#1b1b1f"}}}},
    "controls":     [{"name": "DosingGauge", "namespace": "TcHmi.Controls.Transflo", "attributes": [...]}]
  }
"dir" is relative to the HMI project folder. Every section is optional, but the bundle must create something.
"controls" needs a TwinCAT HMI framework project (.hmiextproj) under the project folder; the other sections
need the HMI project (.hmiproj). File formats and checks of the four extra sections: formats.py.

Files the engine writes
  .content .view     page markup in the Designer's format                                   (build.py)
  .usercontrol       page markup + X.usercontrol.json, the parameter file beside it         (usercontrol.py)
  .localization      Localization/<locale>.localization; keys are added to an existing file (formats.py)
  .ts / .js          code-behind ES module                                                  (formats.py)
  .theme + .css      Themes/<Name>/<Name>.theme and <Name>Style.css                         (formats.py)
  framework control  <Name>/Description.json, Template.html, Style.css, <Name>.js,
                     Schema/Types.Schema.json, Icons/16x16.png                              (formats.py)
and, only when asked for (register=True), the <Content> entries in the .hmiproj / .hmiextproj and the entries
in Properties/tchmiconfig.json (languages, dependencyFiles, themes) and in the framework project's Manifest.json
(modules). Both JSON files are rewritten with two-space indentation, as TE2000 writes them; the old file goes to the
run's backup folder.
Each entry of "files" is handled by the emitter registered for its file extension (EMITTERS). A new HMI
format is added by registering one more emitter; plan() and apply() do not change.

Checks that need the whole bundle
  ids          unique across all files of the bundle and the rest of the project
  PARAM        parameters set on a TcHmiUserControlHost exist in the hosted user control (bundle or project)
  TARGET       a region's target content / a host's user control exists in the bundle or the project
The plan also returns every binding of the bundle ("bindings"): the PLC symbols it expects to exist.

Evidence and limits
  The page and parameter-file formats are taken from Designer-written files. The .hmiproj entry form is taken
  from Designer-written project files, but changing a project file from outside has not been tried on a
  Designer yet: registration is off unless asked for, and the old project file is backed up. Close the project in
  TcXaeShell before registering, or reload it when asked.

Version history
  1.0  2026-12-05  First version. A .TcGVL emitter written during development was removed again before
                   release: the engine's scope is HMI files only.
  1.1  2026-12-05  Four more TE2000 formats (formats.py): localisation, code-behind, theme, framework-control
                   skeleton, with the project-file and configuration entries they need. %l%KEY%/l% in the
                   bundle's pages is checked against the language files (LOC), code-behind events against the
                   schema and the control ids of the bundle and project (CODE). A merged language file is
                   action "update": keys are only added, so it needs no overwrite.
  1.2  2026-12-06  Adversarial review 2026-12-06, batch 1 (findings A-F1..A-F7, B-F2..B-F4, B-F8, D-F1, D-F4, E-F2):
                   - One project per plan. A project file directly in project_root wins; exactly one below it is
                     used, everything is resolved against ITS folder and the plan names it; several below are
                     refused. Before, pages went to project_root and everything else to the first project found.
                   - Every output must lie inside that project folder (decision D3); a tchmiconfig "languages"
                     path that leaves the project or is not a .localization file is a problem.
                   - A path that two outputs would write is a problem.
                   - Backups go to one folder per run in the data folder (common/backups.py, decision D2); no
                     .bak files beside project files any more. apply() works out the project-file texts first,
                     then writes outputs, configuration and project files inside ONE rollback.
  1.3  2026-12-06  Adversarial review 2026-12-06, batch 2 (E-F1, E limit 1, A-F8, D-F2, C-F12):
                   - REF: every control id a page refers to (%ctrl%Id::..., "Id.onEvent", the "control" of a
                     ControlApiFunction and its function name) and every file an attribute of a path type
                     names must exist in the bundle or the project. WARN, not ERROR: 20 of 65 %ctrl%
                     references in Beckhoff's own samples point into another file, so the check runs against
                     the whole project and still only warns.
                   - PARAM: when a bundle replaces a user control, pages of the project that host it are
                     checked against its new parameters.
                   - Code-behind events are checked against the framework's own event list (ingested with the
                     schema); an unbalanced handler body is a warning.
                   - LOC does not ask for texts of "Control::..." keys: the control's package supplies them.
  1.4  2026-12-06  Batch 3: plan() takes the ids that need no page prefix (E-F7); a theme value that fits the
                   property on some controls and not on others is a THEME warning (C-F11, D-F11).
  1.5  2026-12-06  End-to-end test: a bundle with nothing for the HMI project (framework controls only) no
                   longer says "no .hmiproj found" (the project was not looked for, not missing); the theme style
                   sheet no longer names the bundle, so the same theme from another bundle is "unchanged"
                   instead of a replacement that needs overwrite.
  1.6  2026-12-06  Engine stability S1, S2: with register_in_project every page of the bundle is also listed in
                   tchmiconfig.json "content" / "userControls" / "views", as the Designer lists every page there
                   (formats.add_page); schema references of new .localization, .theme and .usercontrol.json files
                   reach the Packages folder that is really there (formats.packages_location: solution level on
                   Ryan's PC, where the old paths pointed into a folder that does not exist).
                   S3: a write refused because another program holds the file (TcXaeShell with the project
                   open, an editor, a virus scanner) names the file and what to do; every file is put back as
                   before.
  1.7  2026-12-06  Engine stability S5: a trigger's Function action is checked against the function descriptions
                   of the ingested packages and the project's own *.function.json: a call with fewer parameters
                   than the function requires or more than it takes is a REF warning, and so is a name that differs
                   from a known function's name in letter case alone. Only trigger actions are checked (a formatter
                   or row classes provider gets its leading parameters from the control), and a ContextReference
                   argument is not counted (the framework puts it in). A full name in a namespace whose functions
                   are known but which is not among them is a REF warning too: an invented name such as
                   TcHmi.Functions.Beckhoff.FormatNumber. Any other unknown name (a namespace nothing describes)
                   is left alone. Measured on the 761 trigger Function actions of the public projects against
                   Ryan's packages (Functions 14.7.3: 60 descriptions, BaseTemplate 14.7.4 and Controls 14.9.10:
                   one each) and each project's own descriptions: 0 of 301 calls into the packages warned; 4 of
                   399 calls into a project's own functions, each a real mismatch; the namespace rule 12, all in
                   "Neuer Ordner" (new folder) copies of user controls calling functions their project does not
                   describe. A first version of 0.5.5 left every unknown name alone on the claim that the recipe
                   functions live in another package; Ryan's run showed them in Functions 14.7.3. Parameter types
                   are not checked (schema.py 1.4).
  1.8  2026-12-06  Roadmap R1: the warning for a name a known namespace does not include points to
                   te2000_schema_search, which finds the packages' functions from 0.6.0 on.
  1.9  2026-12-06  Designer check of 0.6.1 (M3): a bundle's theme goes into the project's active theme by default -
                   its classes merged into the .theme file that theme lists (or Themes/<active>/<active>.theme), a
                   class there with other values kept and warned, the CSS (when there is any) one more style sheet of
                   that theme; activeTheme is not touched. "into": "own" writes a theme of its own as before, and
                   activating it warns. Reason: the engine proof activated Transflo-Dark in TcHmiProject6 and every
                   Beckhoff control lost its Base-Dark look; set back to Base-Dark, all of it read correctly.
  1.10 2026-12-07  Designer check of 0.6.1 (A4): a TypeScript code-behind file goes into "files" of
                   tsconfig.tpl.json and tsconfig.json (a configuration edit, like tchmiconfig.json; formats.py 1.7).
                   TcXaeShell built TcHmiProject6 and wrote no JavaScript: the .ts went to bin as content, and the
                   tsconfig.json the build made held the framework's TcHmi.d.ts alone. A project without
                   tsconfig.tpl.json is warned (no TypeScript build there); a tsconfig file that is not plain JSON
                   stops the bundle.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from ..common.backups import BackupRun, _write_bytes
from . import formats as fm
from . import usercontrol as uc
from .build import SpecError, build
from .lint import PARAM_HOSTS, SKIP_DIRS, Finding
from .page import parse_file, parse_text
from .project import (add_content_entries, choose_project_file, find_framework_projects, find_project_files, iter_files,
                      read_packages_config, registered_files)
from .schema import SchemaDB, find_function, project_functions

BUNDLE_KEYS = {"name", "files", "localization", "code_behind", "theme", "controls"}
CONFIG = "Properties/tchmiconfig.json"
FILE_KEYS = {"dir", "spec"}
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
FRAMEWORK_PACKAGE = "beckhoff.twincat.hmi.framework"
TARGET_ATTRS = ("data-tchmi-target-content", "data-tchmi-target-user-control")
CTRL_REF = re.compile(r"%ctrl%\s*([A-Za-z_][\w\-]*)\s*(?:::|\||%/ctrl%)")
EVENT_REF = re.compile(r"^([A-Za-z_][\w\-]*)\.on[A-Za-z0-9]+\Z")
PATH_TYPES = ("Path", "ContentPath", "UserControlPath")


class BundleError(ValueError):
    """Raised with every problem found in the bundle, one per line."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Bundle rejected:\n- " + "\n- ".join(problems))


@dataclass
class Output:
    path: str                         # relative to the project folder, forward slashes
    kind: str                         # page | user-control | user-control-parameters | localization | code-behind
                                      # | theme | theme-css | control-file
    text: str
    action: str = "create"            # create | replace | update (keys added to a language file) | unchanged
    depends_on: Optional[str] = None  # the file this one belongs to in the project tree (DependentUpon)
    register: bool = True             # listed in the project file
    newline: str = "\n"
    data: Optional[bytes] = None      # binary content (the control icon); text is then empty
    extra: Optional[dict[str, str]] = None   # more child elements of the <Content> entry (IncludeAs)
    framework: bool = False           # listed in the framework project (.hmiextproj), not the .hmiproj

    def payload(self) -> bytes:
        if self.data is not None:
            return self.data
        return self.text.replace("\r\n", "\n").replace("\n", self.newline).encode("utf-8")

    def public(self, with_text: bool = True) -> dict[str, Any]:
        d = asdict(self)
        for k in ("newline", "data", "extra", "framework"):
            d.pop(k)
        if self.extra:
            d["extra"] = self.extra
        if self.framework:
            d["framework"] = True
        if not with_text or self.data is not None:
            d.pop("text")
        d["bytes"] = len(self.payload())
        return d


# --------------------------------------------------------------------------------------------- emitters

EMITTERS: dict[str, Callable[..., list[Output]]] = {}


def emitter(*extensions: str):
    """Register the function that turns one bundle entry into output files, by file extension."""
    def deco(fn):
        for e in extensions:
            EMITTERS[e.lower()] = fn
        return fn
    return deco


def _rel(directory: str, name: str) -> str:
    d = directory.replace("\\", "/").strip("/")
    return f"{d}/{name}" if d and d != "." else name


@emitter(".content", ".view")
def emit_page(entry: dict[str, Any], built: dict[str, Any]) -> list[Output]:
    return [Output(_rel(entry["dir"], entry["spec"]["file_name"]), "page", built["text"])]


@emitter(".usercontrol")
def emit_user_control(entry: dict[str, Any], built: dict[str, Any]) -> list[Output]:
    path = _rel(entry["dir"], entry["spec"]["file_name"])
    return [Output(path, "user-control", built["text"]),
            Output(path + ".json", "user-control-parameters", built["companion"], depends_on=path)]


# ------------------------------------------------------------------------------------------------- plan

def _framework_version(root: Path) -> Optional[str]:
    """Framework package version of the HMI project in (or, when there is exactly one, below) `root`."""
    try:
        chosen, _ = choose_project_file(root, find_project_files(root))
    except ValueError:
        chosen = None
    pk = (chosen.parent if chosen else root) / "packages.config"
    if not pk.is_file():
        return None
    for name, ver in read_packages_config(pk.read_text(encoding="utf-8-sig", errors="replace")).items():
        if name.lower() == FRAMEWORK_PACKAGE:
            return ver or None
    return None


def _project_ids(root: Path, skip: set[Path]) -> dict[str, str]:
    """id -> data-tchmi-type of every control in the project's pages outside the bundle."""
    out: dict[str, str] = {}
    for f in iter_files(root):
        if f.resolve() not in skip:
            out.update({c.id: c.type for c in parse_file(f).controls() if c.id})
    return out


def _read_json(path: Path) -> tuple[Optional[dict[str, Any]], str, bool]:
    """(document or None, newline, BOM) of a JSON file."""
    try:
        raw = path.read_bytes()
        d = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError):
        return None, "\n", False
    return (d if isinstance(d, dict) else None), ("\r\n" if b"\r\n" in raw else "\n"), raw.startswith(b"\xef\xbb\xbf")


def _existing(root: Path, rel: str, text: str, newline: str) -> str:
    p = root / rel
    if not p.is_file():
        return "create"
    try:
        old = p.read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        return "replace"
    same = old.replace("\r\n", "\n").rstrip("\n") == text.replace("\r\n", "\n").rstrip("\n")
    return "unchanged" if same else "replace"


def plan(bundle: dict[str, Any], project_root: Path, db: SchemaDB, prefix_for: Optional[Callable[[str], Optional[str]]] = None,
         check_path: Optional[Callable[[Path], Path]] = None, unprefixed: tuple[str, ...] = ()) -> dict[str, Any]:
    """Check the whole bundle and work out every output file. Writes nothing.

    prefix_for   file name -> house id prefix (optional PREFIX notes)
    unprefixed   ids that need no page prefix (house.json "unprefixed_ids")
    check_path   called with each absolute target path; raises when the path is not allowed (the MCP server
                 passes its access check here; the command line passes nothing)
    Raises BundleError when the bundle cannot be planned at all. Problems inside single files are returned
    in "problems"; "ok" is True only when there are no problems and no ERROR findings."""
    root = project_root.resolve()
    shape: list[str] = []
    if not isinstance(bundle, dict):
        raise BundleError(["the bundle must be an object"])
    unknown = set(bundle) - BUNDLE_KEYS
    if unknown:
        shape.append(f"unknown bundle key(s) {sorted(unknown)} (allowed: {sorted(BUNDLE_KEYS)})")
    name = bundle.get("name")
    if not isinstance(name, str) or not NAME.match(name):
        shape.append("name must be 1-64 letters, digits, _ or -")
        name = "bundle"
    files = bundle.get("files", [])
    if not isinstance(files, list):
        shape.append("files must be a list of {dir, spec}")
        files = []
    extra_sections = [k for k in ("localization", "code_behind", "theme", "controls") if bundle.get(k)]
    if isinstance(files, list) and not files and not extra_sections:
        shape.append("the bundle has nothing to create: 'files' is empty and there is no localization, code_behind, theme or controls")
    loc, p = fm.check_localization(bundle.get("localization"))
    shape += p
    code, p = fm.check_code_behind(bundle.get("code_behind"))
    shape += p
    theme, p = fm.check_theme(bundle.get("theme"), db)
    shape += p
    controls: list[dict[str, Any]] = []
    raw_controls = bundle.get("controls") or []
    if not isinstance(raw_controls, list):
        shape.append("controls must be a list of control specs")
        raw_controls = []
    for c in raw_controls:
        cc, p = fm.check_control(c, db)
        shape += p
        if cc:
            if any(x["name"].lower() == cc["name"].lower() for x in controls):
                shape.append(f"control {cc['name']} is given twice")
            else:
                controls.append(cc)
    for c in code:
        d_posix = c["dir"].replace("\\", "/")
        if d_posix.startswith("/") or re.match(r"^[A-Za-z]:", d_posix) or ".." in d_posix.split("/"):
            shape.append(f"code_behind {c['file_name']}: dir '{c['dir']}' must be a folder inside the HMI project")
    for c in controls:
        if not re.match(r"^[A-Za-z0-9_\-]+$", c["dir"]):
            shape.append(f"control {c['name']}: dir must be one folder name")
    entries: list[dict[str, Any]] = []
    targets: dict[str, int] = {}
    for i, e in enumerate(files):
        if not isinstance(e, dict) or not isinstance(e.get("spec"), dict):
            shape.append(f"files[{i}] must be an object with a 'spec'")
            continue
        unknown = set(e) - FILE_KEYS
        if unknown:
            shape.append(f"files[{i}]: unknown key(s) {sorted(unknown)} (allowed: {sorted(FILE_KEYS)})")
        fname = e["spec"].get("file_name")
        ext = "." + fname.rsplit(".", 1)[-1].lower() if isinstance(fname, str) and "." in fname else ""
        if ext not in EMITTERS:
            shape.append(f"files[{i}]: file_name {fname!r} must end in one of {sorted(EMITTERS)}")
            continue
        d = str(e.get("dir") or "")
        d_posix = d.replace("\\", "/")
        # "/abs" is not absolute for pathlib on Windows (no drive), so the three cases are tested by hand
        if d_posix.startswith("/") or re.match(r"^[A-Za-z]:", d_posix) or ".." in d_posix.split("/"):
            shape.append(f"files[{i}]: dir '{d}' must be a folder inside the HMI project")
            continue
        rel = _rel(d, fname)
        if rel.lower() in targets:
            shape.append(f"files[{i}]: {rel} is also files[{targets[rel.lower()]}]")
            continue
        targets[rel.lower()] = i
        entries.append({"index": i, "dir": d, "spec": e["spec"], "ext": ext, "rel": rel})
    if shape:
        raise BundleError(shape)

    def allowed(p: Path) -> Path:
        return check_path(p) if check_path else p

    # Which HMI project this plan is for (only asked when the bundle holds something that goes into one).
    hmi_pf: Optional[Path] = None
    pf_note: Optional[str] = None
    if entries or loc or code or theme:
        try:
            hmi_pf, pf_note = choose_project_file(root, find_project_files(root))
        except ValueError as err:
            raise BundleError([str(err)]) from err
    pf = [hmi_pf] if hmi_pf else []
    base = hmi_pf.parent.resolve() if hmi_pf else root        # "dir" of every entry is relative to this folder
    prefix = "" if base == root else base.relative_to(root).as_posix() + "/"

    problems: list[str] = []
    findings: list[Finding] = []
    outputs: list[Output] = []
    bindings: list[dict[str, Any]] = []
    target_paths = {allowed(base / e["rel"]).resolve() for e in entries}
    id_types = _project_ids(base, target_paths)
    known_ids = set(id_types)
    user_controls = uc.project_user_controls(base, SKIP_DIRS)
    fw = _framework_version(base)
    packages = fm.packages_location(base, fw)          # "../Packages" when the packages sit at solution level
    # Parameters of the bundle's own user controls are needed before the pages that host them are built.
    for e in entries:
        if e["ext"] == ".usercontrol":
            params, _ = uc.normalise(e["spec"].get("parameters"), db)
            user_controls[e["rel"].lower()] = {p["name"] for p in params}
    built_pages: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for e in sorted(entries, key=lambda x: (x["ext"] != ".usercontrol", x["index"])):
        fname = e["spec"]["file_name"]
        try:
            res = build(e["spec"], db, known_ids, None, prefix_for(fname) if prefix_for else None, user_controls,
                        uc.schema_ref_for(e["dir"], fw, packages) if e["ext"] == ".usercontrol" else None, unprefixed)
        except SpecError as err:
            problems += [f"{e['rel']}: {p}" for p in err.problems]
            continue
        known_ids |= set(res["ids"])
        id_types.update({c.id: c.type for c in parse_text(res["text"], fname).controls() if c.id})
        findings += res["findings"]
        bindings += [{"file": fname, **b} for b in res["bindings"]]
        built_pages.append((e, res))
    for e, res in sorted(built_pages, key=lambda x: x[0]["index"]):
        for o in EMITTERS[e["ext"]](e, res):
            o.path = prefix + o.path                         # emitters work relative to the project folder
            if o.depends_on:
                o.depends_on = prefix + o.depends_on
            outputs.append(o)

    # TARGET: content / user control a control points at must exist in the bundle or the project
    on_disk = {f.relative_to(base).as_posix().lower() for f in iter_files(base)}
    in_bundle = {o.path[len(prefix):].lower() for o in outputs}
    for e, res in built_pages:
        for c in parse_text(res["text"], e["spec"]["file_name"]).controls():
            for a in TARGET_ATTRS:
                v = c.attrs.get(a, "")
                if not v or "%" in v:
                    continue
                t = v.replace("\\", "/").lstrip("./").lower()
                if not any(x == t or x.endswith("/" + t) for x in on_disk | in_bundle):
                    findings.append(Finding("WARN", "TARGET", e["spec"]["file_name"], c.line, c.label,
                                            f"{a}=\"{v}\" is neither in this bundle nor in the project"))

    _check_references(db, base, built_pages, id_types, on_disk | in_bundle, findings, project_functions(base, SKIP_DIRS))
    _check_existing_hosts(db, base, entries, user_controls, target_paths, findings)

    for o in outputs:
        o.action = _existing(root, o.path, o.text, o.newline)

    config_edits: list[dict[str, Any]] = []
    framework_reg: dict[str, Any] = {"project_file": None, "missing": [], "note": None}
    if loc or code or theme or any(e["ext"] for e in entries):
        _plan_formats(bundle_name=name, root=root, pf=pf, fw=fw, packages=packages, db=db, loc=loc, code=code, theme=theme,
                      built_pages=built_pages, id_types=id_types, outputs=outputs, findings=findings,
                      problems=problems, config_edits=config_edits, allowed=allowed)
    if controls:
        _plan_controls(name, root, controls, outputs, problems, config_edits, framework_reg, allowed)
    registration: dict[str, Any] = {"project_file": None, "missing": [], "note": None}
    if pf:
        registration["project_file"] = pf[0].relative_to(root).as_posix()
        listed = registered_files(pf[0].read_text(encoding="utf-8-sig", errors="replace"))
        base = pf[0].parent.resolve()
        for o in outputs:
            if not o.register or o.framework:
                continue
            try:
                rel_proj = (root / o.path).resolve().relative_to(base).as_posix()
            except ValueError:
                continue
            if rel_proj.lower() not in listed:
                dep = None
                if o.depends_on:
                    dep = (root / o.depends_on).resolve().relative_to(base).as_posix()
                m = {"path": rel_proj, "depends_on": dep}
                if o.extra:
                    m["extra"] = o.extra
                registration["missing"].append(m)
        registration["note"] = pf_note
    elif entries or loc or code or theme:
        registration["note"] = "no .hmiproj found under the project folder; nothing can be registered"

    # One path, one output; and nothing outside the project it belongs to (decision D3 of the 2026-12-06 review).
    fw_base = (root / framework_reg["project_file"]).parent.resolve() if framework_reg.get("project_file") else None
    seen_paths: dict[str, str] = {}
    for o in outputs:
        key = o.path.lower()
        if key in seen_paths:
            problems.append(f"{o.path} would be written twice in this bundle ({seen_paths[key]} and {o.kind}); "
                            "give each output its own folder or file")
        seen_paths[key] = o.kind
        home = fw_base if o.framework else base
        target = (root / o.path).resolve()
        if home is None or not (target == home or home in target.parents):
            problems.append(f"{o.path}: outside the project folder {home}; the engine writes only inside the project it was given")
    registration["config"] = [{k: v for k, v in c.items() if k not in ("text", "newline", "bom")} for c in config_edits]
    if controls:
        registration["framework"] = framework_reg
    errors = [f for f in findings if f.level == "ERROR"]
    return {"name": name, "root": str(root), "project_dir": str(base), "ok": not problems and not errors, "problems": problems,
            "findings": findings, "bindings": bindings, "outputs": outputs, "registration": registration,
            "framework_version": fw, "config_edits": config_edits}


def _strings(value: Any, key: str = ""):
    """(key, text) of every string inside a JSON value; `key` is the member name the string sits under."""
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v, key)
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, str(k))


def _dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _dicts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _dicts(v)


def _check_function_call(action: dict[str, Any], desc: Optional[dict[str, Any]], warn: Callable[[str, str], None],
                         functions: Optional[dict[str, dict[str, Any]]] = None) -> None:
    """A Function action against the description of the function it calls (None: no description of that name).
    A name without a description is reported when it differs from a known function's full or short name in letter
    case alone (function names are case-sensitive), or when it is a full name in a namespace of which functions
    are known (TcHmi.Functions.Beckhoff once the Functions package is ingested): that package or file is there and
    does not have it, so the name is wrong - an agent's invented TcHmi.Functions.Beckhoff.FormatNumber. A short
    name nothing has, and a full name in a namespace nothing describes (a package that is not ingested, a
    function registered by script alone), are left alone."""
    fn = action["fn"]
    if desc is None:
        low = fn.lower()
        near = sorted({k for k in (functions or {}) if k.lower() == low}
                      | {v["name"] for v in (functions or {}).values() if v.get("name", "").lower() == low})
        if len(near) == 1 and near[0] != fn:            # equal: a short name of several functions, not checkable
            warn("fn:" + fn, f"a Function action calls '{fn}'; the function is named '{near[0]}' (function names are case-sensitive)")
            return
        space = fn.rsplit(".", 1)[0] if "." in fn else ""
        if space and not near and any(v.get("namespace") == space for v in (functions or {}).values()):
            warn("fn:" + fn, f"a Function action calls '{fn}', which the known functions of {space} do not include (te2000_schema_search "
                             f"finds the functions there; a function of a package or file that is not ingested needs its *.function.json)")
        return
    given = len(action["fnParams"]) if isinstance(action.get("fnParams"), list) else 0
    # a ContextReference argument (ctx) is put in by the framework, not passed in fnParams: Beckhoff's recipe
    # samples call DeleteRecipe(ctx, recipeReference) with one parameter
    args = [a for a in desc["arguments"] if not str(a.get("type") or "").endswith("/ContextReference")]
    need = [a["name"] for a in args if a["required"] and not a["rest"]]
    most = None if any(a["rest"] for a in args) else len(args)
    if given < len(need):
        warn("fn-args:" + fn, f"'{fn}' needs at least {len(need)} parameter(s) ({', '.join(need)}); the Function action passes {given}")
    elif most is not None and given > most:
        warn("fn-args:" + fn, f"'{fn}' takes {most} parameter(s) ({', '.join(a['name'] for a in args) or 'none'}); "
                              f"the Function action passes {given}")


def _check_references(db: SchemaDB, base: Path, built_pages: list, id_types: dict[str, str], files: set[str],
                      findings: list[Finding], own_functions: Optional[dict[str, dict[str, Any]]] = None) -> None:
    """REF warnings: control ids and files a page refers to that exist neither in the bundle nor in the project,
    and Function actions that call a function the packages and the project do not describe, or call it with a
    number of parameters it does not take. `id_types` holds every control id of the project and the bundle;
    `files` every page / user control path (lower case, relative to the project folder); `own_functions` the
    project's own function descriptions (schema.project_functions)."""
    functions = {**db.function_descriptions(), **(own_functions or {})}
    for e, res in built_pages:
        fname = e["spec"]["file_name"]
        told: set[tuple[str, str]] = set()

        def warn(c, what: str, text: str) -> None:
            if (c.label, what) not in told:
                told.add((c.label, what))
                findings.append(Finding("WARN", "REF", fname, c.line, c.label, text))

        def need_id(c, cid: str, where: str) -> bool:
            if cid in id_types:
                return True
            warn(c, "id:" + cid, f"{where} refers to control '{cid}', which is neither in this bundle nor in the project")
            return False

        for c in parse_text(res["text"], fname).controls():
            texts = [("", v) for v in c.attrs.values()]
            for s in c.scripts:
                if s.valid:
                    texts += list(_strings(s.value))
                    for d in _dicts(s.value):
                        if d.get("objectType") == "ControlApiFunction" and isinstance(d.get("control"), str) and "%" not in d["control"]:
                            if need_id(c, d["control"], "a ControlApiFunction action") and isinstance(d.get("fn"), str):
                                try:
                                    known = {f["name"] for f in db.functions(db.resolve_control(id_types[d["control"]]))}
                                except ValueError:
                                    known = set()
                                if known and d["fn"] not in known:
                                    warn(c, "fn:" + d["fn"], f"{id_types[d['control']].rsplit('.', 1)[-1]} '{d['control']}' has no function "
                                         f"'{d['fn']}' (it has: {', '.join(sorted(known)[:10])})")
                        # only trigger actions: a Function object in another attribute (a formatter, a row classes
                        # provider) is called by the control, which passes the leading parameters itself
                        if (s.target == "data-tchmi-trigger" and d.get("objectType") == "Function" and isinstance(d.get("fn"), str)
                                and "%" not in d["fn"] and functions):
                            _check_function_call(d, find_function(functions, d["fn"]), lambda what, text: warn(c, what, text), functions)
            for key, text in texts:
                for cid in CTRL_REF.findall(text):
                    need_id(c, cid, "%ctrl%")
                m = EVENT_REF.match(text) if key == "event" else None
                if m:
                    need_id(c, m.group(1), f"the event '{text}'")
            # files named by attributes of a path type (images, layout files ...); the two target attributes
            # have their own TARGET finding
            try:
                attrs = db.attributes(db.resolve_control(c.type))
            except ValueError:
                continue
            for k, v in c.attrs.items():
                d = attrs.get(k)
                if d is None or k in TARGET_ATTRS or d["type"].rsplit("/", 1)[-1] not in PATH_TYPES:
                    continue
                if not v or "%" in v or re.match(r"^(https?:|data:|//)", v, re.I):
                    continue
                rel = v.replace("\\", "/").lstrip("./")
                if rel.lower() not in files and not (base / rel).is_file():
                    warn(c, "file:" + rel, f"{k}=\"{v}\": no such file in the project (looked for {rel})")


def _check_existing_hosts(db: SchemaDB, base: Path, entries: list[dict[str, Any]], user_controls: dict[str, set[str]],
                          bundle_targets: set[Path], findings: list[Finding]) -> None:
    """PARAM warnings for pages of the PROJECT that host a user control this bundle replaces: a parameter they
    set that the new user control no longer declares would silently stop working (review A-F8)."""
    replaced = {e["rel"].lower(): user_controls.get(e["rel"].lower(), set())
                for e in entries if e["ext"] == ".usercontrol" and (base / e["rel"]).is_file()}
    if not replaced:
        return
    shown = {e["rel"].lower(): Path(e["rel"]).name for e in entries}       # file names as the bundle writes them
    for f in iter_files(base):
        if f.resolve() in bundle_targets:
            continue
        for c in parse_file(f).controls():
            if c.type not in PARAM_HOSTS:
                continue
            target = (c.attrs.get("data-tchmi-target-user-control") or "").replace("\\", "/").lstrip("./").lower()
            hit = next((k for k in replaced if target and (k == target or k.endswith("/" + target))), None)
            if hit is None:
                continue
            own = db.attributes(c.type) if db.has_control(c.type) else {}
            set_here = [k for k in c.attrs if k.startswith("data-tchmi-") and k not in own] + \
                       [s.target for s in c.scripts if s.target and s.target not in own]
            gone = sorted(set(set_here) - replaced[hit])
            if gone:
                findings.append(Finding("WARN", "PARAM", f.relative_to(base).as_posix(), c.line, c.label,
                                        f"sets {', '.join(gone)}, which the new {shown[hit]} of this bundle does not declare "
                                        f"(it declares: {', '.join(sorted(replaced[hit])) or 'none'}); update this page as well"))


def _plan_formats(*, bundle_name: str, root: Path, pf: list[Path], fw: Optional[str], packages: str, db: SchemaDB, loc: dict[str, dict[str, str]],
                  code: list[dict[str, Any]], theme: Optional[dict[str, Any]], built_pages: list, id_types: dict[str, str],
                  outputs: list[Output], findings: list[Finding], problems: list[str], config_edits: list[dict[str, Any]],
                  allowed: Callable[[Path], Path]) -> None:
    """Localisation, code-behind and theme outputs, the LOC and CODE checks, and the tchmiconfig.json edits
    (languages, dependencyFiles, themes, and the page lists content / userControls / views)."""
    base = pf[0].parent.resolve() if pf else root
    cfg_path = base / CONFIG
    config, cfg_nl, cfg_bom = _read_json(cfg_path)
    changes: list[str] = []
    cfg = json.loads(json.dumps(config)) if config is not None else None

    def to_root(rel_base: str) -> str:
        return (base / rel_base).relative_to(root).as_posix()

    # ---- localisation
    languages: dict[str, str] = dict((config or {}).get("languages") or {})
    existing_texts: dict[str, dict[str, str]] = {}
    for locale, rel in languages.items():
        if isinstance(rel, str):
            d = fm.read_localization(base / rel)
            if d is not None:
                existing_texts[locale] = dict(d.get("localizedText") or {})
    for locale, texts in loc.items():
        rel_base = languages.get(locale) if isinstance(languages.get(locale), str) else f"Localization/{locale}.localization"
        resolved = (base / rel_base).resolve()
        if not (base in resolved.parents) or resolved.suffix.lower() != ".localization":
            problems.append(f"{CONFIG} maps language '{locale}' to '{rel_base}', which is not a .localization file inside the project; "
                            "nothing is written there. Correct the entry in the project properties")
            continue
        target = allowed(base / rel_base)
        current = fm.read_localization(target) if target.is_file() else None
        if target.is_file() and current is None:
            problems.append(f"{to_root(rel_base)}: exists but is not a language file this engine can read; nothing is merged into it")
            continue
        if current is not None:
            doc, added, conflicts = fm.merge_localization(current, texts)
            for c in conflicts:
                findings.append(Finding("WARN", "LOC", Path(rel_base).name, 0, locale, f"kept the existing text of {c}"))
            o = Output(to_root(rel_base), "localization", fm.dumps(doc))
            o.action = "update" if added else "unchanged"
            outputs.append(o)
        else:
            depth_dir = str(Path(rel_base).parent.as_posix())
            o = Output(to_root(rel_base), "localization",
                       fm.localization_text(locale, texts, fm.schema_ref(depth_dir, fw, "LocalizationDescription.Schema.json", packages)))
            o.action = "create"
            outputs.append(o)
        existing_texts.setdefault(locale, {}).update({k: v for k, v in texts.items() if k not in existing_texts.get(locale, {})})
        if cfg is not None and fm.add_language(cfg, locale, rel_base):
            changes.append(f"languages: {locale} -> {rel_base}")
    used: dict[str, set[str]] = {}
    for e, res in built_pages:
        for k in fm.used_keys(res["text"]):
            used.setdefault(k, set()).add(e["spec"]["file_name"])
    used = {k: v for k, v in used.items() if not k.startswith("Control::")}      # texts of a control's own package
    if used and existing_texts:
        for k in sorted(used):
            missing = sorted(l for l, t in existing_texts.items() if k not in t)
            if missing:
                findings.append(Finding("WARN", "LOC", ", ".join(sorted(used[k])), 0, k,
                                        f"%l%{k}%/l% has no text in {', '.join(missing)}: the page shows the key itself"))
    elif used:
        findings.append(Finding("WARN", "LOC", ", ".join(sorted({f for v in used.values() for f in v})), 0, "",
                                f"{len(used)} localisation key(s) used, but the project has no language file and the bundle no 'localization'"))

    # ---- code-behind
    fw_events = db.framework_events() or fm.FRAMEWORK_EVENTS       # the framework's own list when it was ingested
    ts_files: list[str] = []                                        # TypeScript files for the "files" of tsconfig
    for c in code:
        rel_base = _rel(c["dir"], c["file_name"])
        allowed(base / rel_base)
        for h in c["handlers"]:
            if h.get("unbalanced"):
                findings.append(Finding("WARN", "CODE", c["file_name"], 0, h["event"],
                                        "brackets or quotes in the body do not seem to balance (a coarse check that does not "
                                        "know regex literals); look at the body before building"))
            cid, ev = fm.split_event(h["event"], fw_events)
            if cid is None:
                if ev not in fw_events:
                    findings.append(Finding("ERROR", "CODE", c["file_name"], 0, h["event"],
                                            "an event is 'ControlId.onEvent' or a framework event (" + ", ".join(sorted(fw_events)) + ")"))
                continue
            if cid not in id_types:
                findings.append(Finding("WARN", "CODE", c["file_name"], 0, h["event"], f"no control with id '{cid}' in this bundle or the project"))
                continue
            try:
                full = db.resolve_control(id_types[cid])
            except ValueError:
                continue
            if ev not in db.events(full):
                findings.append(Finding("ERROR", "CODE", c["file_name"], 0, h["event"],
                                        f"{full.rsplit('.', 1)[-1]} has no event {ev}; it has {', '.join(db.events(full)[:12])} ..."))
        o = Output(to_root(rel_base), "code-behind", fm.code_behind_text(c, bundle_name), extra={"IncludeAs": "JavascriptModule"})
        o.action = _existing(root, o.path, o.text, o.newline)
        outputs.append(o)
        js = rel_base[:-3] + ".js" if rel_base.endswith(".ts") else rel_base
        if cfg is not None and fm.add_dependency(cfg, js):
            changes.append(f"dependencyFiles: {js} (EsModule)")
        if rel_base.endswith(".ts"):
            ts_files.append(Path(rel_base).as_posix())
    if ts_files:
        _plan_tsconfig(base, root, ts_files, findings, problems, config_edits)

    # ---- theme
    theme_rel = ""
    if theme and theme["into"] == "own":
        folder = f"Themes/{theme['name']}"
        theme_rel, css_rel = f"{folder}/{theme['name']}.theme", f"{folder}/{theme['name']}Style.css"
        allowed(base / theme_rel)
        for rel_base, kind, text in ((theme_rel, "theme", fm.theme_text(theme, fm.schema_ref(folder, fw, "ThemeDescription.Schema.json", packages))),
                                     (css_rel, "theme-css", fm.theme_css_text(theme))):
            o = Output(to_root(rel_base), kind, text)
            o.action = _existing(root, o.path, o.text, o.newline)
            outputs.append(o)
        if cfg is not None and fm.add_theme(cfg, theme["name"], theme_rel, css_rel, theme["activate"]):
            changes.append(f"themes: {theme['name']}" + (" (active theme)" if theme["activate"] else ""))
        if theme["activate"]:
            findings.append(Finding("WARN", "THEME", theme_rel.rsplit("/", 1)[-1], 0, theme["name"],
                                    f"'{theme['name']}' becomes the active theme: Beckhoff's controls take their look from the active "
                                    "theme, and one that styles only its own classes leaves every other control in the framework's "
                                    "light default (TcHmiProject6: light grids, user lists and breadcrumbs in dark pages, labels cut "
                                    "off). Leave out activate and into, and the classes go into the active theme instead"))
    elif theme:
        # into the theme the project shows: its own .theme file (the one it lists, else Themes/<active>/<active>.theme),
        # merged as language keys are; the CSS, when there is any, as one more style sheet of that theme
        active = fm.active_theme(config)
        theme_rel = fm.theme_resource(config, active, "ThemedValues") or f"Themes/{active}/{active}.theme"
        resolved = (base / theme_rel).resolve()
        if not (base in resolved.parents) or resolved.suffix.lower() != ".theme":
            problems.append(f"{CONFIG} lists '{theme_rel}' as the .theme file of the active theme {active}, which is not a .theme file "
                            "inside the project; nothing is written there. Correct the entry in the project properties")
        else:
            target = allowed(base / theme_rel)
            current = fm.read_theme(target) if target.is_file() else None
            if target.is_file() and current is None:
                problems.append(f"{to_root(theme_rel)}: exists but is not a theme file this engine can read; nothing is merged into it")
            elif current is not None:
                doc, added, conflicts = fm.merge_theme_classes(current, theme["classes"])
                for c in conflicts:
                    findings.append(Finding("WARN", "THEME", Path(theme_rel).name, 0, c, f"the active theme {active} has class {c} with other "
                                            "values already: they are kept (change them in the theme file, or rename the class)"))
                o = Output(to_root(theme_rel), "theme", fm.dumps(doc))
                o.newline = "\r\n" if b"\r\n" in target.read_bytes() else "\n"   # the line ends the file has (the Designer's: CRLF)
                o.action = "update" if added else "unchanged"
                outputs.append(o)
            else:
                folder = Path(theme_rel).parent.as_posix()
                o = Output(to_root(theme_rel), "theme", fm.theme_text(theme, fm.schema_ref(folder, fw, "ThemeDescription.Schema.json", packages)))
                o.action = "create"
                outputs.append(o)
            if cfg is not None and fm.add_theme_resource(cfg, active, theme_rel, "ThemedValues"):
                changes.append(f"themes: {active}: {theme_rel} (ThemedValues)")
            if theme["css"].strip():
                css_rel = f"{Path(theme_rel).parent.as_posix()}/{theme['name']}Style.css"
                allowed(base / css_rel)
                o = Output(to_root(css_rel), "theme-css", fm.theme_css_text(theme))
                o.action = _existing(root, o.path, o.text, o.newline)
                outputs.append(o)
                if cfg is not None and fm.add_theme_resource(cfg, active, css_rel, "Stylesheet"):
                    changes.append(f"themes: {active}: {css_rel} (Stylesheet)")
            others = sorted(n for n in ((config or {}).get("themes") or {}) if n != active) if isinstance((config or {}).get("themes"), dict) else []
            if others:
                findings.append(Finding("INFO", "THEME", Path(theme_rel).name, 0, theme["name"],
                                        f"the classes go into the active theme {active} only; {', '.join(others)} do not get them"))
    if theme and theme_rel:
        # data-tchmi-class-names is a ClassNameList, written as a JSON block: a quoted class name in the page text is a use
        page_text = "\n".join(res["text"] for _, res in built_pages)
        for cls in sorted(c for c in theme["classes"] if f'"{c}"' not in page_text) if built_pages else []:
            findings.append(Finding("INFO", "THEME", theme_rel.rsplit("/", 1)[-1], 0, cls, "no control of this bundle uses this class"))
        # a value that fits the property on some controls and not on others (formats.check_theme, review C-F11)
        for note in theme.get("notes", []):
            _, _, cls, rest = note.split(".", 3)          # "theme.classes.<class>.<Property>: ..."
            findings.append(Finding("WARN", "THEME", theme_rel.rsplit("/", 1)[-1], 0, cls, rest))

    # ---- pages: the Designer lists every page of the project in tchmiconfig.json (86 of the 94 public projects
    # with pages list all of them); a page only in the .hmiproj was missing there (engine stability S1)
    for e, _res in sorted(built_pages, key=lambda x: x[0]["index"]):
        if cfg is not None and fm.add_page(cfg, e["rel"]):
            changes.append(f"{fm.PAGE_LISTS[e['ext']][0]}: {e['rel']}")

    if config is None and (loc or code or theme):
        findings.append(Finding("WARN", "CONFIG", CONFIG, 0, "", f"{CONFIG} not found or not readable: languages, dependencyFiles and themes "
                                "must be added by hand (TwinCAT HMI Engineering: project properties)"))
    elif changes:
        config_edits.append({"path": to_root(CONFIG), "changes": changes, "text": fm.dumps(cfg), "newline": cfg_nl, "bom": cfg_bom})


TSCONFIGS = ("tsconfig.tpl.json", "tsconfig.json")      # the template TcXaeShell keeps, and the file the build makes of it


def _plan_tsconfig(base: Path, root: Path, ts_files: list[str], findings: list[Finding], problems: list[str],
                   config_edits: list[dict[str, Any]]) -> None:
    """The TypeScript code-behind files into "files" of tsconfig.tpl.json and tsconfig.json: the build compiles only
    what is listed there (Designer check A4 of 0.6.1: without it TcXaeShell copied the .ts to bin and wrote no
    JavaScript). tsconfig.json is made from the template at every build; it is edited too, so that the files are
    listed before that."""
    if not (base / TSCONFIGS[0]).is_file():
        findings.append(Finding("WARN", "CODE", ", ".join(Path(f).name for f in ts_files), 0, "",
                                f"the project has no {TSCONFIGS[0]}: TcXaeShell compiles no TypeScript in it, so the code-behind "
                                "gets no JavaScript and Live-View cannot load it. Add one TypeScript file through TcXaeShell "
                                "once (it makes the tsconfig files), or give the code-behind a .js name"))
    for name in TSCONFIGS:
        path = base / name
        if not path.is_file():
            continue
        doc, nl, bom = _read_json(path)
        if doc is None:
            problems.append(f"{(base / name).relative_to(root).as_posix()}: not JSON this engine can read (comments?); "
                            f"{', '.join(ts_files)} cannot be added to its \"files\", and TcXaeShell would not compile "
                            f"{'it' if len(ts_files) == 1 else 'them'}. Add {'it' if len(ts_files) == 1 else 'them'} there by hand, "
                            "or remove the comments")
            continue
        added = [f for f in ts_files if fm.add_ts_file(doc, f)]
        if added:
            config_edits.append({"path": path.relative_to(root).as_posix(), "changes": [f"files: {f}" for f in added],
                                 "text": fm.dumps(doc), "newline": nl, "bom": bom})


def _plan_controls(bundle_name: str, root: Path, controls: list[dict[str, Any]], outputs: list[Output], problems: list[str],
                   config_edits: list[dict[str, Any]], framework_reg: dict[str, Any], allowed: Callable[[Path], Path]) -> None:
    """Framework-control files, their .hmiextproj entries and the Manifest.json "modules" edit."""
    fps = find_framework_projects(root)
    if not fps:
        problems.append("controls: no TwinCAT HMI framework project (.hmiextproj) under the project folder. Framework controls live in a "
                        "framework project (TcXaeShell: Add New Project > TwinCAT HMI Framework Project), not in the HMI project")
        return
    try:
        chosen, note = choose_project_file(root, fps)
    except ValueError as err:
        problems.append(f"controls: {err}")
        return
    base = chosen.parent.resolve()
    framework_reg["project_file"] = chosen.relative_to(root).as_posix()
    framework_reg["note"] = note
    listed = registered_files(chosen.read_text(encoding="utf-8-sig", errors="replace"))
    man_path = base / "Manifest.json"
    manifest, man_nl, man_bom = _read_json(man_path)
    man = json.loads(json.dumps(manifest)) if manifest is not None else None
    changes: list[str] = []
    for c in controls:
        for rel_in, content in fm.control_files(c, bundle_name).items():
            rel_base = f"{c['dir']}/{rel_in}"
            allowed(base / rel_base)
            text, data = (content, None) if isinstance(content, str) else ("", content)
            o = Output((base / rel_base).relative_to(root).as_posix(), "control-file", text, data=data, framework=True)
            target = root / o.path
            if data is not None:
                o.action = "create" if not target.is_file() else ("unchanged" if target.read_bytes() == data else "replace")
            else:
                o.action = _existing(root, o.path, text, o.newline)
            outputs.append(o)
            if rel_base.lower() not in listed:
                framework_reg["missing"].append({"path": rel_base, "depends_on": None})
        if man is not None and fm.add_manifest_control(man, c["dir"]):
            changes.append(f"modules: Control ./{c['dir']}")
    if manifest is None:
        framework_reg["note"] = ((framework_reg["note"] + "; ") if framework_reg["note"] else "") + \
            "Manifest.json not found or not readable: add the control to its \"modules\" by hand"
    elif changes:
        config_edits.append({"path": (base / "Manifest.json").relative_to(root).as_posix(), "changes": changes,
                             "text": fm.dumps(man), "newline": man_nl, "bom": man_bom})


# ------------------------------------------------------------------------------------------------ apply

def _held_open(exc: BaseException) -> bool:
    """A write refused because another program holds the file. On Windows both 'access denied' (WinError 5) and
    'sharing violation' (32, 33) arrive as PermissionError."""
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)


def apply(pl: dict[str, Any], overwrite: bool = False, register: bool = False,
          progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    """Write every output of a plan. All or nothing: when any write fails - an output, a configuration file or
    a project file - every file already replaced is put back from this run's backup folder and every file
    already created is removed.

    overwrite  required when the plan replaces existing files
    register   also add the missing <Content> entries to the project file(s) and the entries in
               Properties/tchmiconfig.json / Manifest.json
    progress   called with one line per step
    Every file that is replaced (outputs, configuration, project files) is first copied to
    <data dir>/backups/<project>/<UTC stamp>/ (common/backups.py); the result names that folder.
    Raises ValueError when the plan is not clean, overwrite is needed but not given, a project file cannot take
    the entries, or writing failed (then nothing is kept)."""
    say = progress or (lambda _line: None)
    if not pl["ok"]:
        errs = pl["problems"] + [f.text() for f in pl["findings"] if f.level == "ERROR"]
        raise ValueError("Nothing written - the bundle has errors:\n- " + "\n- ".join(errs))
    root = Path(pl["root"])
    todo = [o for o in pl["outputs"] if o.action != "unchanged"]
    replacing = [o.path for o in todo if o.action == "replace"]
    if replacing and not overwrite:
        raise ValueError(f"Nothing written - these files exist and would be replaced: {', '.join(replacing)}. "
                         f"Apply again with overwrite (each is first copied to the backup folder of this run).")
    reg = pl["registration"]
    fw_reg = reg.get("framework")
    edits = pl.get("config_edits", []) if register else []

    # Work out the new project-file texts BEFORE anything is written: a project file that cannot take the
    # entries stops the run here, with the project untouched.
    project_writes: list[tuple[str, bytes, list[str]]] = []       # (path relative to root, new bytes, added entries)
    if register:
        for which in (fw_reg, reg):
            if not which or not which.get("project_file") or not which["missing"]:
                continue
            raw = (root / which["project_file"]).read_bytes()
            bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
            try:
                new, added = add_content_entries(raw.decode("utf-8-sig"),
                                                 [(m["path"], m.get("depends_on"), m.get("extra")) for m in which["missing"]])
            except ValueError as exc:
                raise ValueError(f"Nothing written - {which['project_file']}: {exc}") from exc
            if added:
                project_writes.append((which["project_file"], bom + new.encode("utf-8"), added))

    run = BackupRun(root, label=f"bundle {pl['name']}")
    written: list[str] = []
    registered: list[str] = []
    config_changed: list[str] = []
    total = len(todo) + len(edits) + len(project_writes)
    step = 0
    current = ""                                                 # the file being written, for the message
    try:
        for o in todo:
            step += 1
            current = o.path
            target = root / o.path
            existed = target.is_file()
            run.save(target)
            data = o.payload()
            _write_bytes(target, data)
            if not existed:
                run.created_file(target)
            written.append(o.path)
            say(f"[{step}/{total}] {o.action:7} {o.path} ({len(data)} bytes)")
        for c in edits:
            step += 1
            current = c["path"]
            target = root / c["path"]
            run.save(target)
            _write_bytes(target, (b"\xef\xbb\xbf" if c["bom"] else b"") + c["text"].replace("\n", c["newline"]).encode("utf-8"))
            config_changed.append(c["path"])
            say(f"[{step}/{total}] config  {c['path']}: " + "; ".join(c["changes"]))
        for rel, data, added in project_writes:
            step += 1
            current = rel
            run.save(root / rel)
            _write_bytes(root / rel, data)
            registered += added
            say(f"[{step}/{total}] register: {len(added)} entr{'y' if len(added) == 1 else 'ies'} added to {rel}")
    except Exception as exc:
        left = run.rollback()
        run.close()
        tail = "" if not left else " BUT the project could not be put back completely: " + "; ".join(left) + f". Copies are in {run.folder}"
        hint = (f" {current} is held open by another program (TcXaeShell with the project open, an editor or a virus scanner): "
                "close the project there, or the program that holds the file, and apply again." if _held_open(exc) else "")
        raise ValueError(f"Nothing kept - writing {current} failed at step {step} of {total} and every file was put back: {exc}.{hint}{tail}") from exc
    folder = run.close()
    if register and not project_writes:
        if not reg["project_file"] and not (fw_reg and fw_reg.get("project_file")):
            say(f"register: skipped, {reg['note']}")
        else:
            say("register: nothing to add, every file is already listed in the project file")
    if folder:
        say(f"backup of {len(run.replaced)} replaced file(s): {folder}")
    missing_all = reg["missing"] + (fw_reg["missing"] if fw_reg else [])
    not_listed = [m["path"] for m in missing_all if m["path"].replace("/", "\\") not in registered]
    return {"written": written, "unchanged": [o.path for o in pl["outputs"] if o.action == "unchanged"],
            "backups": list(run.replaced), "backup_folder": folder,
            "registered": registered, "not_in_project_file": not_listed,
            "config_changed": config_changed, "config_not_changed": [c["path"] for c in pl.get("config_edits", []) if not register]}


def public_plan(pl: dict[str, Any], with_text: bool = True) -> dict[str, Any]:
    """The plan as plain data (for JSON output)."""
    return {**{k: pl[k] for k in ("name", "root", "project_dir", "ok", "problems", "bindings", "registration", "framework_version")},
            "findings": [f.dict() for f in pl["findings"]],
            "outputs": [o.public(with_text) for o in pl["outputs"]]}
