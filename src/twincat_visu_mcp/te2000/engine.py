"""The engine: one bundle in, every TwinCAT 3 HMI file it needs out.

A bundle describes a piece of HMI as data. The engine checks the whole bundle together and then writes all
files in one step, or none. It creates TwinCAT 3 HMI files only (TE2000 now; TF1800 .TcVIS is a later
emitter). It writes nothing on the PLC side.

  plan(bundle, project_root, db)      -> what would be written, every problem and finding. Writes nothing.
  apply(plan, overwrite, register)    -> writes all outputs (all or nothing, .bak copies of replaced files)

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
(modules). Both JSON files are rewritten with two-space indentation, as TE2000 writes them; a .bak copy is kept.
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
  Designer yet: registration is off unless asked for, and a .bak copy is kept. Close the project in
  TcXaeShell before registering, or reload it when asked.

Version history
  1.0  2026-12-05  First version. A .TcGVL emitter written during development was removed again before
                   release: the engine's scope is HMI files only.
  1.1  2026-12-05  Four more TE2000 formats (formats.py): localisation, code-behind, theme, framework-control
                   skeleton, with the project-file and configuration entries they need. %l%KEY%/l% in the
                   bundle's pages is checked against the language files (LOC), code-behind events against the
                   schema and the control ids of the bundle and project (CODE). A merged language file is
                   action "update": keys are only added, so it needs no overwrite.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from . import formats as fm
from . import usercontrol as uc
from .build import SpecError, build
from .lint import SKIP_DIRS, Finding
from .page import parse_file, parse_text
from .project import (add_content_entries, find_framework_projects, find_project_files, iter_files, read_packages_config,
                      registered_files)
from .schema import SchemaDB

BUNDLE_KEYS = {"name", "files", "localization", "code_behind", "theme", "controls"}
CONFIG = "Properties/tchmiconfig.json"
FILE_KEYS = {"dir", "spec"}
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
FRAMEWORK_PACKAGE = "beckhoff.twincat.hmi.framework"
TARGET_ATTRS = ("data-tchmi-target-content", "data-tchmi-target-user-control")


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
    pf = find_project_files(root)
    pk = (pf[0].parent if pf else root) / "packages.config"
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
         check_path: Optional[Callable[[Path], Path]] = None) -> dict[str, Any]:
    """Check the whole bundle and work out every output file. Writes nothing.

    prefix_for   file name -> house id prefix (optional PREFIX notes)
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

    problems: list[str] = []
    findings: list[Finding] = []
    outputs: list[Output] = []
    bindings: list[dict[str, Any]] = []
    target_paths = {allowed(root / e["rel"]).resolve() for e in entries}
    id_types = _project_ids(root, target_paths)
    known_ids = set(id_types)
    user_controls = uc.project_user_controls(root, SKIP_DIRS)
    fw = _framework_version(root)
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
                        uc.schema_ref_for(e["dir"], fw) if e["ext"] == ".usercontrol" else None)
        except SpecError as err:
            problems += [f"{e['rel']}: {p}" for p in err.problems]
            continue
        known_ids |= set(res["ids"])
        id_types.update({c.id: c.type for c in parse_text(res["text"], fname).controls() if c.id})
        findings += res["findings"]
        bindings += [{"file": fname, **b} for b in res["bindings"]]
        built_pages.append((e, res))
    for e, res in sorted(built_pages, key=lambda x: x[0]["index"]):
        outputs += EMITTERS[e["ext"]](e, res)

    # TARGET: content / user control a control points at must exist in the bundle or the project
    on_disk = {f.relative_to(root).as_posix().lower() for f in iter_files(root)}
    in_bundle = {o.path.lower() for o in outputs}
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

    for o in outputs:
        o.action = _existing(root, o.path, o.text, o.newline)

    pf = find_project_files(root)
    config_edits: list[dict[str, Any]] = []
    framework_reg: dict[str, Any] = {"project_file": None, "missing": [], "note": None}
    if loc or code or theme or any(e["ext"] for e in entries):
        _plan_formats(bundle_name=name, root=root, pf=pf, fw=fw, db=db, loc=loc, code=code, theme=theme,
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
        if len(pf) > 1:
            registration["note"] = f"{len(pf)} project files found; {registration['project_file']} is used"
    else:
        registration["note"] = "no .hmiproj found under the project folder; nothing can be registered"
    registration["config"] = [{k: v for k, v in c.items() if k not in ("text", "newline", "bom")} for c in config_edits]
    if controls:
        registration["framework"] = framework_reg
    errors = [f for f in findings if f.level == "ERROR"]
    return {"name": name, "root": str(root), "ok": not problems and not errors, "problems": problems,
            "findings": findings, "bindings": bindings, "outputs": outputs, "registration": registration,
            "framework_version": fw, "config_edits": config_edits}


def _plan_formats(*, bundle_name: str, root: Path, pf: list[Path], fw: Optional[str], db: SchemaDB, loc: dict[str, dict[str, str]],
                  code: list[dict[str, Any]], theme: Optional[dict[str, Any]], built_pages: list, id_types: dict[str, str],
                  outputs: list[Output], findings: list[Finding], problems: list[str], config_edits: list[dict[str, Any]],
                  allowed: Callable[[Path], Path]) -> None:
    """Localisation, code-behind and theme outputs, the LOC and CODE checks, and the tchmiconfig.json edits."""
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
                       fm.localization_text(locale, texts, fm.schema_ref(depth_dir, fw, "LocalizationDescription.Schema.json")))
            o.action = "create"
            outputs.append(o)
        existing_texts.setdefault(locale, {}).update({k: v for k, v in texts.items() if k not in existing_texts.get(locale, {})})
        if cfg is not None and fm.add_language(cfg, locale, rel_base):
            changes.append(f"languages: {locale} -> {rel_base}")
    used: dict[str, set[str]] = {}
    for e, res in built_pages:
        for k in fm.used_keys(res["text"]):
            used.setdefault(k, set()).add(e["spec"]["file_name"])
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
    for c in code:
        rel_base = _rel(c["dir"], c["file_name"])
        allowed(base / rel_base)
        for h in c["handlers"]:
            cid, ev = fm.split_event(h["event"])
            if cid is None:
                if ev not in fm.FRAMEWORK_EVENTS:
                    findings.append(Finding("ERROR", "CODE", c["file_name"], 0, h["event"],
                                            "an event is 'ControlId.onEvent' or a framework event (" + ", ".join(sorted(fm.FRAMEWORK_EVENTS)) + ")"))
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

    # ---- theme
    if theme:
        folder = f"Themes/{theme['name']}"
        theme_rel, css_rel = f"{folder}/{theme['name']}.theme", f"{folder}/{theme['name']}Style.css"
        allowed(base / theme_rel)
        for rel_base, kind, text in ((theme_rel, "theme", fm.theme_text(theme, fm.schema_ref(folder, fw, "ThemeDescription.Schema.json"))),
                                     (css_rel, "theme-css", fm.theme_css_text(theme, bundle_name))):
            o = Output(to_root(rel_base), kind, text)
            o.action = _existing(root, o.path, o.text, o.newline)
            outputs.append(o)
        if cfg is not None and fm.add_theme(cfg, theme["name"], theme_rel, css_rel, theme["activate"]):
            changes.append(f"themes: {theme['name']}" + (" (active theme)" if theme["activate"] else ""))
        # data-tchmi-class-names is a ClassNameList, written as a JSON block: a quoted class name in the page text is a use
        page_text = "\n".join(res["text"] for _, res in built_pages)
        for cls in sorted(c for c in theme["classes"] if f'"{c}"' not in page_text) if built_pages else []:
            findings.append(Finding("INFO", "THEME", theme_rel.rsplit("/", 1)[-1], 0, cls, "no control of this bundle uses this class"))

    if config is None and (loc or code or theme):
        findings.append(Finding("WARN", "CONFIG", CONFIG, 0, "", f"{CONFIG} not found or not readable: languages, dependencyFiles and themes "
                                "must be added by hand (TwinCAT HMI Engineering: project properties)"))
    elif changes:
        config_edits.append({"path": to_root(CONFIG), "changes": changes, "text": fm.dumps(cfg), "newline": cfg_nl, "bom": cfg_bom})


def _plan_controls(bundle_name: str, root: Path, controls: list[dict[str, Any]], outputs: list[Output], problems: list[str],
                   config_edits: list[dict[str, Any]], framework_reg: dict[str, Any], allowed: Callable[[Path], Path]) -> None:
    """Framework-control files, their .hmiextproj entries and the Manifest.json "modules" edit."""
    fps = find_framework_projects(root)
    if not fps:
        problems.append("controls: no TwinCAT HMI framework project (.hmiextproj) under the project folder. Framework controls live in a "
                        "framework project (TcXaeShell: Add New Project > TwinCAT HMI Framework Project), not in the HMI project")
        return
    base = fps[0].parent.resolve()
    framework_reg["project_file"] = fps[0].relative_to(root).as_posix()
    if len(fps) > 1:
        framework_reg["note"] = f"{len(fps)} framework projects found; {framework_reg['project_file']} is used"
    listed = registered_files(fps[0].read_text(encoding="utf-8-sig", errors="replace"))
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

def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".engine.tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def apply(pl: dict[str, Any], overwrite: bool = False, register: bool = False,
          progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    """Write every output of a plan. All or nothing: when a write fails, files already replaced are put
    back from their .bak copies and files already created are removed.

    overwrite  required when the plan replaces existing files (a .bak copy of each is kept)
    register   also add the missing <Content> entries to the .hmiproj (a .bak copy is kept)
    progress   called with one line per step
    Raises ValueError when the plan is not clean or overwrite is needed but not given."""
    say = progress or (lambda _line: None)
    if not pl["ok"]:
        errs = pl["problems"] + [f.text() for f in pl["findings"] if f.level == "ERROR"]
        raise ValueError("Nothing written - the bundle has errors:\n- " + "\n- ".join(errs))
    root = Path(pl["root"])
    todo = [o for o in pl["outputs"] if o.action != "unchanged"]
    edits = pl.get("config_edits", []) if register else []
    replacing = [o.path for o in todo if o.action == "replace"]
    if replacing and not overwrite:
        raise ValueError(f"Nothing written - these files exist and would be replaced: {', '.join(replacing)}. "
                         f"Apply again with overwrite (a .bak copy of each is kept).")
    written: list[str] = []
    backups: list[str] = []
    done: list[tuple[Path, Optional[Path]]] = []      # (target, backup or None when the file is new)
    fw_reg = pl["registration"].get("framework")
    total = len(todo) + (1 if register else 0) + len(edits) + (1 if register and fw_reg else 0)
    try:
        for i, o in enumerate(todo, 1):
            target = root / o.path
            backup = None
            if target.is_file():
                backup = target.with_name(target.name + ".bak")
                _write_bytes(backup, target.read_bytes())
            data = o.payload()
            _write_bytes(target, data)
            done.append((target, backup))
            written.append(o.path)
            if backup:
                backups.append(backup.relative_to(root).as_posix() if root in backup.parents else str(backup))
            say(f"[{i}/{total}] {o.action:7} {o.path} ({len(data)} bytes)")
    except Exception as exc:
        for target, backup in reversed(done):
            try:
                if backup is not None:
                    os.replace(backup, target)
                else:
                    target.unlink()
            except OSError:
                pass
        raise ValueError(f"Nothing kept - writing failed and the files written so far were rolled back: {exc}") from exc
    registered: list[str] = []
    reg = pl["registration"]
    step = len(todo)
    for c in edits:
        step += 1
        target = root / c["path"]
        raw = target.read_bytes()
        _write_bytes(target.with_name(target.name + ".bak"), raw)
        _write_bytes(target, (b"\xef\xbb\xbf" if c["bom"] else b"") + c["text"].replace("\n", c["newline"]).encode("utf-8"))
        backups.append(c["path"] + ".bak")
        say(f"[{step}/{total}] config  {c['path']}: " + "; ".join(c["changes"]))
    if register and fw_reg:
        step += 1
        if fw_reg["project_file"] and fw_reg["missing"]:
            pf = root / fw_reg["project_file"]
            raw = pf.read_bytes()
            new, added = add_content_entries(raw.decode("utf-8-sig"), [(m["path"], None) for m in fw_reg["missing"]])
            if added:
                _write_bytes(pf.with_name(pf.name + ".bak"), raw)
                _write_bytes(pf, (b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b"") + new.encode("utf-8"))
                backups.append(fw_reg["project_file"] + ".bak")
                registered += added
            say(f"[{step}/{total}] register: {len(added)} entr{'y' if len(added) == 1 else 'ies'} added to {fw_reg['project_file']}")
        else:
            say(f"[{step}/{total}] register: nothing to add to the framework project")
    if register:
        if not reg["project_file"]:
            say(f"[{total}/{total}] register: skipped, {reg['note']}")
        elif not reg["missing"]:
            say(f"[{total}/{total}] register: nothing to add, every file is already listed in {reg['project_file']}")
        else:
            pf = root / reg["project_file"]
            raw = pf.read_bytes()
            bom = raw.startswith(b"\xef\xbb\xbf")
            text = raw.decode("utf-8-sig")
            new, added = add_content_entries(text, [(m["path"], m["depends_on"], m.get("extra")) for m in reg["missing"]])
            registered += added
            if added:
                _write_bytes(pf.with_name(pf.name + ".bak"), raw)
                _write_bytes(pf, (b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
                backups.append(reg["project_file"] + ".bak")
            say(f"[{total}/{total}] register: {len(added)} entr{'y' if len(added) == 1 else 'ies'} added to {reg['project_file']}")
    missing_all = reg["missing"] + (fw_reg["missing"] if fw_reg else [])
    not_listed = [m["path"] for m in missing_all if m["path"].replace("/", "\\") not in registered]
    return {"written": written, "unchanged": [o.path for o in pl["outputs"] if o.action == "unchanged"], "backups": backups,
            "registered": registered, "not_in_project_file": not_listed,
            "config_changed": [c["path"] for c in edits], "config_not_changed": [c["path"] for c in pl.get("config_edits", []) if not register]}


def public_plan(pl: dict[str, Any], with_text: bool = True) -> dict[str, Any]:
    """The plan as plain data (for JSON output)."""
    return {**{k: pl[k] for k in ("name", "root", "ok", "problems", "bindings", "registration", "framework_version")},
            "findings": [f.dict() for f in pl["findings"]],
            "outputs": [o.public(with_text) for o in pl["outputs"]]}
