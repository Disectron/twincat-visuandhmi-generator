"""Engine proof on a COPY of a real HMI project: everything up to the one step only the Designer can do.

    python tools/engine_proof.py --project <folder of the HMI project or its solution> [--into <work folder>]
                                 [--bundle examples/engine-proof.bundle.json] [--packages <Packages folder>]
                                 [--hmi-project <path of the .hmiproj, relative to the solution folder>]

Steps, a line each:
  1. find the solution folder (the .sln) and the HMI project (.hmiproj) the given folder means: the one the
     .sln lists (a solution folder may hold old copies of the project, which the .sln does not list), else the
     only one in the folder, else --hmi-project
  2. copy the solution folder into the work folder (build output is left out: .vs, bin, obj, _Boot,
     _CompileInfo). The original is only read, so this runs while TcXaeShell has the original open (TcUnit).
  3. ingest the control schema from the project's own packages (the Beckhoff.TwinCAT.HMI.* folders inside the
     copy, or --packages) into a temporary data folder: the proof uses exactly the package versions the
     project uses, not whatever the server's data folder holds
  4. plan the bundle against the copy, as  python -m twincat_visu_mcp apply  does; nothing is written when the
     plan is not clean
  5. write it with --register (project file entries, tchmiconfig.json languages, dependency files and theme)
  6. lint every page written (no ERROR allowed) and run the design check (balanced) on them
  7. print the Designer checklist and the solution file to open

Exit code 0 when steps 1-6 pass. The copy stays where it is (it is yours to open and delete); the temporary
data folder with the schema and the engine's backup folder is removed.

Version history
  1.0  2026-12-06  First version (local CI run, run-local-ci.ps1 step 6).
  1.1  2026-12-06  The HMI project is the one the .sln lists: TcHmiProject6 holds two backup copies of its
                   project (TcHmiProject6_backup_2026-12-05, tools/hmi-library/backup_before_register), and 1.0
                   stopped with "holds 3 projects". --hmi-project picks one by hand.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEAVE_OUT = {".vs", "bin", "obj", "_Boot", "_CompileInfo", ".git"}
CHECKLIST = """\
Open {sln} in TcXaeShell (a second TcXaeShell window is fine), then:
  1. The project opens without a reload or error prompt; the new files are in the Solution Explorer.
  2. Pages/Valves.content opens; title and button show the house colours (the theme reached the controls).
  3. Build the project: CodeBehindValves.ts compiles (Error List empty for it).
  4. Live-View: the title reads "Dosing valves"; switch the language to de and it reads "Dosierventile".
  5. Press Reset; the browser console (F12) shows "vlv_Reset pressed".
Report what happened at each point (a screenshot of any error message is enough)."""


def say(line: str) -> None:
    print(line, flush=True)


def find_solution(given: Path) -> tuple[Path, Path | None]:
    """(folder to copy, its .sln or None). The folder holding a .sln is copied; without one in the folder or
    its parent, the given folder alone."""
    for folder in (given, given.parent):
        slns = sorted(folder.glob("*.sln"))
        if slns:
            return folder, slns[0]
    return given, None


SLN_PROJECT = re.compile(r'^Project\("\{[^}]*\}"\)\s*=\s*"[^"]*"\s*,\s*"([^"]+)"', re.M)


def sln_projects(sln: Path, extensions: tuple[str, ...]) -> list[str]:
    """Paths (relative to the solution folder, with /) of the projects with these extensions that the .sln lists."""
    text = sln.read_text(encoding="utf-8-sig", errors="replace")
    return [m.replace("\\", "/") for m in SLN_PROJECT.findall(text) if m.lower().endswith(extensions)]


def copy_tree(src: Path, dest: Path) -> int:
    """Copy src into dest without build output. Prints a line every 500 files. Returns the number of files."""
    n = 0
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in LEAVE_OUT]
        rel = Path(dirpath).relative_to(src)
        (dest / rel).mkdir(parents=True, exist_ok=True)
        for f in filenames:
            shutil.copy2(Path(dirpath) / f, dest / rel / f)
            n += 1
            if n % 500 == 0:
                say(f"      {n} files ...")
    return n


def package_folders(root: Path) -> list[Path]:
    """Folders under root that hold Beckhoff.TwinCAT.HMI.* packages (the parents of those package folders)."""
    out: list[Path] = []
    for p in sorted(root.rglob("Beckhoff.TwinCAT.HMI.*")):
        if p.is_dir() and p.parent not in out and any(p.rglob("Description.json")):
            out.append(p.parent)
    return out


def run(project: Path, into: Path, bundle_file: Path, packages: Path | None, hmi_project: str | None = None) -> int:
    problems: list[str] = []
    say(f"[1/7] finding the solution and the HMI project for {project} ...")
    if not project.is_dir():
        say(f"FAILED: {project} is not a folder")
        return 1
    folder, sln = find_solution(project)
    say(f"      solution folder {folder}" + (f" ({sln.name})" if sln else " (no .sln found: only this folder is copied)"))

    target = into / f"{folder.name}-proof-{time.strftime('%Y%m%d-%H%M%S')}"
    say(f"[2/7] copying it to {target} (build output left out) ...")
    try:
        n = copy_tree(folder, target)
    except OSError as e:
        # a file OneDrive cannot download now, or a path longer than Windows allows (260 characters without
        # long-path support): say which, instead of a traceback
        say(f"FAILED: could not copy {getattr(e, 'filename', '') or ''}: {e}. Use --into with a shorter folder (e.g. D:\\p), "
            "or make the project's files available offline in OneDrive")
        return 1
    say(f"      {n} files copied")

    # imports after the copy: the server code reads TWINCAT_VISU_DATA when it is used, so it is set first
    data = Path(tempfile.mkdtemp(prefix="twincat-visu-proof-data-"))
    os.environ["TWINCAT_VISU_DATA"] = str(data)
    sys.path.insert(0, str(ROOT / "src"))
    from twincat_visu_mcp.common.registry import load_house, prefix_for
    from twincat_visu_mcp.te2000 import design, engine, schema
    from twincat_visu_mcp.te2000.lint import lint_file
    from twincat_visu_mcp.te2000.project import PROJECT_EXT, choose_project_file, find_project_files
    try:
        listed = sln_projects(target / sln.name, PROJECT_EXT) if sln else []
        if hmi_project:
            hmi, note = target / hmi_project.replace("\\", "/"), "given with --hmi-project"
            if not hmi.is_file():
                say(f"FAILED: --hmi-project {hmi_project}: no such file in the solution folder")
                return 1
        elif len(listed) == 1:
            hmi, note = target / listed[0], f"the HMI project {sln.name} lists"
        elif len(listed) > 1:
            say(f"FAILED: {sln.name} lists {len(listed)} HMI projects ({', '.join(listed)}); name one with --hmi-project")
            return 1
        else:
            try:
                hmi, note = choose_project_file(target, find_project_files(target))
            except ValueError as e:
                say(f"FAILED: {e}")
                return 1
        if hmi is None:
            say(f"FAILED: no HMI project file (.hmiproj) under {target}")
            return 1
        say(f"      HMI project {hmi.relative_to(target)}" + (f" ({note})" if note else ""))

        sources = [packages] if packages else package_folders(target)
        say(f"[3/7] control schema from {', '.join(map(str, sources)) or '(no package folder found)'} ...")
        if not sources:
            say("FAILED: no Beckhoff.TwinCAT.HMI.* package folder in the project; give it with --packages <folder>")
            return 1
        idx = schema.ingest(sources)
        db = schema.SchemaDB(idx)
        for p in idx["packages"]:
            say(f"      {p['name']}: {p['controls']} controls")
        if idx.get("skipped_versions"):
            say(f"      older versions not read: {', '.join(idx['skipped_versions'])}")

        say(f"[4/7] planning {bundle_file.name} against the copy ...")
        bundle = json.loads(bundle_file.read_text(encoding="utf-8-sig"))
        house = load_house("te2000")
        pl = engine.plan(bundle, hmi.parent, db, lambda fn: prefix_for(fn, house), None, tuple(house.get("unprefixed_ids", [])))
        for o in pl["outputs"]:
            say(f"      {o.action:9} {o.path} ({o.kind})")
        for c in pl["registration"].get("config", []):
            say(f"      config    {c['path']}: " + "; ".join(c["changes"]))
        for x in pl["problems"]:
            say(f"      PROBLEM {x}")
        for f in pl["findings"]:
            if f.level != "INFO":
                say("      " + f.text())
        if not pl["ok"]:
            say("FAILED: the plan is not clean; nothing was written into the copy")
            return 1

        say("[5/7] writing into the copy, with registration ...")
        res = engine.apply(pl, overwrite=False, register=True, progress=lambda line: say("      " + line))
        say(f"      {len(res['written'])} written, {len(res.get('registered', []))} registered in the project file")
        if res.get("not_in_project_file"):
            problems.append(f"not in the project file after --register: {', '.join(res['not_in_project_file'])}")

        say("[6/7] lint and design check of the pages written ...")
        profile = design.load_profile("balanced")
        pages = [hmi.parent / o.path for o in pl["outputs"] if o.path.lower().endswith((".content", ".view", ".usercontrol"))]
        for page in pages:
            errors = [f.text() for f in lint_file(page, db, {}) if f.level == "ERROR"]
            warns = [f.text() for f in design.check_file(page, profile)["findings"] if f.level == "WARN"]
            say(f"      {page.relative_to(target)}: {len(errors)} lint error(s), {len(warns)} design warning(s)")
            for line in errors + warns:
                say("        " + line)
            problems += errors
        if not pages:
            problems.append("the bundle wrote no page")
    finally:
        shutil.rmtree(data, ignore_errors=True)

    say("[7/7] the Designer step (only TcXaeShell can do it):")
    for line in CHECKLIST.format(sln=sln and (target / sln.name) or hmi).splitlines():
        say("      " + line)
    if problems:
        say("ENGINE PROOF: FAIL")
        for p in problems:
            say(f"  - {p}")
        return 1
    say(f"ENGINE PROOF: PASS up to the Designer step. The copy is {target}")
    return 0


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="engine_proof", description="Engine proof on a copy of a real HMI project.")
    ap.add_argument("--project", required=True, help="folder of the HMI project or of its solution")
    ap.add_argument("--into", default=str(ROOT / "_proof"), help="where the copy goes (default: _proof in this repository)")
    ap.add_argument("--bundle", default=str(ROOT / "examples" / "engine-proof.bundle.json"))
    ap.add_argument("--packages", default=None, help="Packages folder, when the project has none inside it")
    ap.add_argument("--hmi-project", default=None, help="the .hmiproj to use, relative to the solution folder")
    a = ap.parse_args(argv)
    into = Path(a.into).expanduser().resolve()
    into.mkdir(parents=True, exist_ok=True)
    return run(Path(a.project).expanduser().resolve(), into, Path(a.bundle).resolve(),
               Path(a.packages).expanduser().resolve() if a.packages else None, a.hmi_project)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
