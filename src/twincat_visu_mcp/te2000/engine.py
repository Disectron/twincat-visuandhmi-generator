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
    ]
  }
"dir" is relative to the HMI project folder.

Files the engine writes
  .content .view     page markup in the Designer's format                                   (build.py)
  .usercontrol       page markup + X.usercontrol.json, the parameter file beside it         (usercontrol.py)
and, only when asked for (register=True), the <Content> entries in the .hmiproj.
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
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from . import usercontrol as uc
from .build import SpecError, build
from .lint import SKIP_DIRS, Finding
from .page import parse_file, parse_text
from .project import add_content_entries, find_project_files, iter_files, read_packages_config, registered_files
from .schema import SchemaDB

BUNDLE_KEYS = {"name", "files"}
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
    kind: str                         # page | user-control | user-control-parameters
    text: str
    action: str = "create"            # create | replace | unchanged
    depends_on: Optional[str] = None  # the file this one belongs to in the project tree (DependentUpon)
    register: bool = True             # listed in the .hmiproj
    newline: str = "\n"

    def public(self, with_text: bool = True) -> dict[str, Any]:
        d = asdict(self)
        d.pop("newline")
        if not with_text:
            d.pop("text")
        d["bytes"] = len(self.text.encode("utf-8"))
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


def _project_ids(root: Path, skip: set[Path]) -> set[str]:
    out: set[str] = set()
    for f in iter_files(root):
        if f.resolve() not in skip:
            out.update(c.id for c in parse_file(f).controls() if c.id)
    return out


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
    files = bundle.get("files")
    if not isinstance(files, list):
        shape.append("files must be a list of {dir, spec}")
        files = []
    if isinstance(files, list) and not files:
        shape.append("the bundle has nothing to create: 'files' is empty")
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
    known_ids = _project_ids(root, target_paths)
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
    registration: dict[str, Any] = {"project_file": None, "missing": [], "note": None}
    if pf:
        registration["project_file"] = pf[0].relative_to(root).as_posix()
        listed = registered_files(pf[0].read_text(encoding="utf-8-sig", errors="replace"))
        base = pf[0].parent.resolve()
        for o in outputs:
            if not o.register:
                continue
            try:
                rel_proj = (root / o.path).resolve().relative_to(base).as_posix()
            except ValueError:
                continue
            if rel_proj.lower() not in listed:
                dep = None
                if o.depends_on:
                    dep = (root / o.depends_on).resolve().relative_to(base).as_posix()
                registration["missing"].append({"path": rel_proj, "depends_on": dep})
        if len(pf) > 1:
            registration["note"] = f"{len(pf)} project files found; {registration['project_file']} is used"
    else:
        registration["note"] = "no .hmiproj found under the project folder; nothing can be registered"
    errors = [f for f in findings if f.level == "ERROR"]
    return {"name": name, "root": str(root), "ok": not problems and not errors, "problems": problems,
            "findings": findings, "bindings": bindings, "outputs": outputs, "registration": registration,
            "framework_version": fw}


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
    replacing = [o.path for o in todo if o.action == "replace"]
    if replacing and not overwrite:
        raise ValueError(f"Nothing written - these files exist and would be replaced: {', '.join(replacing)}. "
                         f"Apply again with overwrite (a .bak copy of each is kept).")
    written: list[str] = []
    backups: list[str] = []
    done: list[tuple[Path, Optional[Path]]] = []      # (target, backup or None when the file is new)
    total = len(todo) + (1 if register else 0)
    try:
        for i, o in enumerate(todo, 1):
            target = root / o.path
            backup = None
            if target.is_file():
                backup = target.with_name(target.name + ".bak")
                _write_bytes(backup, target.read_bytes())
            data = o.text.replace("\r\n", "\n").replace("\n", o.newline).encode("utf-8")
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
            new, registered = add_content_entries(text, [(m["path"], m["depends_on"]) for m in reg["missing"]])
            if registered:
                _write_bytes(pf.with_name(pf.name + ".bak"), raw)
                _write_bytes(pf, (b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
                backups.append(reg["project_file"] + ".bak")
            say(f"[{total}/{total}] register: {len(registered)} entr{'y' if len(registered) == 1 else 'ies'} added to {reg['project_file']}")
    not_listed = [m["path"] for m in reg["missing"] if m["path"].replace("/", "\\") not in registered]
    return {"written": written, "unchanged": [o.path for o in pl["outputs"] if o.action == "unchanged"], "backups": backups,
            "registered": registered, "not_in_project_file": not_listed}


def public_plan(pl: dict[str, Any], with_text: bool = True) -> dict[str, Any]:
    """The plan as plain data (for JSON output)."""
    return {**{k: pl[k] for k in ("name", "root", "ok", "problems", "bindings", "registration", "framework_version")},
            "findings": [f.dict() for f in pl["findings"]],
            "outputs": [o.public(with_text) for o in pl["outputs"]]}
