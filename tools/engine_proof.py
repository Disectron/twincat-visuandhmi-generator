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
  7. R1: te2000_project_context on the copy, scored - it must find what the bundle wrote, as an agent reading
     the context before its next build would need it (see R1_CHECKS)
  8. S2: every $schema of the JSON files written resolves to a file on disk; the record for the Designer check
     (.twincat-visu-proof.json in the copy: the files written with their SHA-256, the checks above)
  9. print the Designer checklist, the solution file to open, and the command that scores the Designer step
     (tools/designer_check.py)

Exit code 0 when steps 1-8 pass. The copy stays where it is (it is yours to open and delete); the temporary
data folder with the schema and the engine's backup folder is removed.

Version history
  1.0  2026-12-06  First version (local CI run, run-local-ci.ps1 step 6).
  1.1  2026-12-06  The HMI project is the one the .sln lists: TcHmiProject6 holds two backup copies of its
                   project (TcHmiProject6_backup_2026-12-05, tools/hmi-library/backup_before_register), and 1.0
                   stopped with "holds 3 projects". --hmi-project picks one by hand.
  1.2  2026-12-06  Release gate of 0.6.1 (R1 and the Designer check verified and scored): step 7 scores
                   te2000_project_context on the copy of the real project (9 checks, among them that the
                   solution folder with its backup copies now means the project the .sln lists); step 8 checks
                   that the schema references of the files written resolve (S2) and writes the record
                   tools/designer_check.py scores the Designer step against. sln_projects() lives in
                   te2000/project.py.
  1.3  2026-12-06  Designer check M3: the theme check of step 7 asks that the bundle's classes are in the project's
                   active theme and that the active theme did not change (1.2 asked that the bundle's theme was the
                   active one, which scored the cause of the failure as a pass).
                   Copy: a file in .engineering_servers that another program holds open is left out and named
                   (Ryan's run with TcXaeShell open: TcHmiSrv.lock, "Permission denied", and 1.2 stopped with the
                   OneDrive hint). A file held open anywhere else stops the copy with what to close.
  1.4  2026-12-07  Designer check A4: step 8 checks that every TypeScript code-behind file written is in "files" of
                   tsconfig.tpl.json and tsconfig.json (engine 1.10 puts it there; TcXaeShell compiled nothing while
                   neither listed it), and the record holds both tsconfig files, so designer_check shows what the
                   build did to them. M5: the proof page has EN and DE buttons (SetLocaleEx); the checklist says to
                   press them instead of switching the language somewhere (Live-View has no switch). M6 asks for
                   the Network tab too: CodeBehindValves.js with status 200 (the first scorings passed M6 while no
                   JavaScript existed).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEAVE_OUT = {".vs", "bin", "obj", "_Boot", "_CompileInfo", ".git"}
SERVER_STATE = ".engineering_servers"     # the HMI engineering server's working folder: TcXaeShell's running server
                                          # holds some of its files open (TcHmiSrv.lock)
CHECKLIST = """\
Open {sln} in TcXaeShell (a second TcXaeShell window is fine), then:
  1. The project opens without a reload or error prompt; the new files are in the Solution Explorer.
  2. Pages/Valves.content opens; title and button show the house colours, every text is readable and not cut off
     (the classes went into the project's active theme, so the controls keep that theme's look).
  3. Build the project: CodeBehindValves.ts compiles (Error List empty for it).
  4. Live-View: the title reads "Dosing valves"; press DE and it reads "Dosierventile", EN and it is English again.
  5. Press Reset; the browser console (F12) shows "vlv_Reset pressed", and the Network tab (filter CodeBehind,
     reload) shows CodeBehindValves.js loaded with status 200.
Report what happened at each point (a screenshot of any error message is enough)."""
RECORD = ".twincat-visu-proof.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def schema_refs(folder: Path, rels: list[str]) -> list[dict]:
    """The $schema of every JSON file written (theme, localization, user-control parameters), and whether it
    resolves to a file on disk from the file's folder - what the Designer's editor needs to offer completion (S2)."""
    out = []
    for rel in rels:
        f = folder / rel
        try:
            ref = json.loads(f.read_text(encoding="utf-8-sig")).get("$schema")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(ref, str) and ref:
            out.append({"file": rel, "ref": ref, "ok": (f.parent / ref).resolve().is_file()})
    return out


def compile_inputs(folder: Path, code_behind: list[str]) -> list[dict]:
    """Every TypeScript code-behind file written is in "files" of tsconfig.tpl.json and tsconfig.json: the build
    compiles only those (Designer check A4: TcXaeShell wrote no JavaScript while neither listed the file).
    tsconfig.json missing is fine - the build makes it from the template; the template missing is not."""
    out = []
    for cb in (c for c in code_behind if c.lower().endswith(".ts")):
        for name in ("tsconfig.tpl.json", "tsconfig.json"):
            f = folder / name
            if not f.is_file():
                if name == "tsconfig.tpl.json":
                    out.append({"file": cb, "tsconfig": name, "ok": False, "detail": "not there: the project has no TypeScript build"})
                continue
            try:
                files = json.loads(f.read_text(encoding="utf-8-sig")).get("files") or []
            except (OSError, ValueError, AttributeError):
                out.append({"file": cb, "tsconfig": name, "ok": False, "detail": "not readable"})
                continue
            listed = any(isinstance(x, str) and x.replace("\\", "/").lower() == cb.lower() for x in files)
            out.append({"file": cb, "tsconfig": name, "ok": listed, "detail": "in its files" if listed else "not in its files"})
    return out


def r1_checks(target: Path, hmi: Path, pl: dict, db, house, sln: Path | None = None,
              theme_classes: list[str] | None = None, active_before: str | None = None) -> tuple[list[dict], str]:
    """Roadmap R1 on the real project: what te2000_project_context says about the copy after the bundle was
    written. Each check: {"check", "ok" (True, False, or None = this bundle wrote nothing of that kind), "detail"}.
    Returns the checks and the context text (for its length)."""
    from twincat_visu_mcp.server import OUTPUT_BUDGET
    from twincat_visu_mcp.te2000 import context, formats as fm
    from twincat_visu_mcp.te2000.project import PROJECT_EXT
    base = hmi.parent.resolve()
    out: list[dict] = []

    def check(name, ok, detail=""):
        out.append({"check": name, "ok": ok, "detail": detail})

    ctx = context.project_context(base, db, house)
    md = context.markdown(ctx)
    check("reads the project folder", ctx["project_folder"] == str(base), ctx["project_folder"])
    same = "the solution folder means the same project (the .sln, not its backup copies)"
    listed = sln_projects(sln, PROJECT_EXT) if sln else []
    if len(listed) != 1:
        check(same, None, f"{sln.name if sln else 'no .sln'} lists {len(listed)} HMI projects: the solution folder names none")
    else:
        try:
            from_sln = context.project_context(target, db, house, sections=["project"])["project_folder"]
            check(same, from_sln == str(base), from_sln)
        except ValueError as e:
            check(same, False, str(e))
    by_kind: dict[str, list[str]] = {}
    for o in pl["outputs"]:
        by_kind.setdefault(o.kind, []).append(o.path)
    pages = {p["file"]: p for p in ctx["pages"]}
    written = by_kind.get("page", []) + by_kind.get("user-control", [])
    bad = [f"{w} (project file {pages[w]['in_project_file']}, tchmiconfig {pages[w]['in_config']})" if w in pages else f"{w} (not found)"
           for w in written if not (w in pages and pages[w]["in_project_file"] and pages[w]["in_config"])]
    check("every page written is listed in the project file and in the tchmiconfig page lists (S1)",
          (not bad) if written else None, "; ".join(bad) or f"{len(written)} page(s)")
    ucs = {u["file"]: u for u in ctx["user_controls"]}
    bad = []
    for w in by_kind.get("user-control", []):
        try:
            want = sorted(x.get("propertyName") or x.get("name") for x in json.loads((base / f"{w}.json").read_text(encoding="utf-8-sig"))["parameters"])
        except (OSError, ValueError, KeyError, TypeError):
            want = None
        got = sorted(x["name"] for x in ucs[w]["parameters"]) if w in ucs else None
        if w not in ucs or not ucs[w]["parameter_file"] or got != want:
            bad.append(f"{w}: context {got}, parameter file {want}")
    check("every user control written is found with the parameters of its parameter file",
          (not bad) if by_kind.get("user-control") else None, "; ".join(bad) or f"{len(by_kind.get('user-control', []))} user control(s)")
    keys = set()
    for w in written:
        keys |= set(fm.used_keys((base / w).read_text(encoding="utf-8-sig")))
    lacking = {x["locale"]: sorted(keys & set(x["missing"])) for x in ctx["languages"]["locales"]}
    lacking = {k: v for k, v in lacking.items() if v}
    check("no language lacks a key the pages written use", (not lacking and bool(ctx["languages"]["locales"])) if keys else None,
          "; ".join(f"{k}: {', '.join(v)}" for k, v in lacking.items()) or f"{len(keys)} key(s) in {len(ctx['languages']['locales'])} language(s)")
    label = "the bundle's theme classes are in the project's active theme, and the active theme did not change"
    if theme_classes:
        act = ctx["themes"]["active"] or "Base"            # no activeTheme: the framework's Base
        have = next((set(x["classes"]) for x in ctx["themes"]["themes"] if x["name"] == act), set())
        missing = [c for c in theme_classes if c not in have]
        check(label, not missing and act == active_before,
              f"active {act} (before: {active_before})" + (f"; not in it: {', '.join(missing)}" if missing else f"; {len(theme_classes)} class(es) in it"))
    else:
        check(label, None, "no theme in the bundle")
    cb = set(by_kind.get("code-behind", []))
    refs = [r for r in ctx["code"]["code_behind"] if r["file"] in cb]
    lost = [f"{r['file']}:{r['line']} {r['control']}" for r in refs if not r["found"]]
    check("every control the code-behind written names is on a page", (not lost and bool(refs)) if cb else None,
          "; ".join(lost) or f"{len(refs)} reference(s)")
    pk = ctx["project"]["packages_folder"]
    fw = next((v for k, v in ctx["project"]["packages"].items() if k.lower() == "beckhoff.twincat.hmi.framework"), None)
    holds = bool(fw) and (base / pk / fm.framework_folder(fw)).is_dir()
    check("the Packages folder the context names holds the project's Framework package", holds, f"{pk} (Framework {fw})")
    check("the context text fits the output budget", len(md) <= OUTPUT_BUDGET, f"{len(md):,} of {OUTPUT_BUDGET:,} characters")
    return out, md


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


def sln_projects(sln: Path, extensions: tuple[str, ...]) -> list[str]:
    """Paths (relative to the solution folder, with /) of the projects with these extensions that the .sln lists
    (te2000/project.py holds the rule)."""
    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from twincat_visu_mcp.te2000.project import sln_projects as listed
    return listed(sln, extensions)


def copy_tree(src: Path, dest: Path, held: list[str] | None = None) -> int:
    """Copy src into dest without build output. Prints a line every 500 files. Returns the number of files.
    A file in .engineering_servers that another program holds open (the engineering server TcXaeShell runs for
    the project: TcHmiSrv.lock) is left out and its path added to held; anywhere else the error is raised."""
    n = 0
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in LEAVE_OUT]
        rel = Path(dirpath).relative_to(src)
        (dest / rel).mkdir(parents=True, exist_ok=True)
        for f in filenames:
            try:
                shutil.copy2(Path(dirpath) / f, dest / rel / f)
            except PermissionError:
                if held is None or SERVER_STATE not in rel.parts:
                    raise
                held.append((rel / f).as_posix())
                continue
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
    say(f"[1/9] finding the solution and the HMI project for {project} ...")
    if not project.is_dir():
        say(f"FAILED: {project} is not a folder")
        return 1
    folder, sln = find_solution(project)
    say(f"      solution folder {folder}" + (f" ({sln.name})" if sln else " (no .sln found: only this folder is copied)"))

    target = into / f"{folder.name}-proof-{time.strftime('%Y%m%d-%H%M%S')}"
    say(f"[2/9] copying it to {target} (build output left out) ...")
    held: list[str] = []
    try:
        n = copy_tree(folder, target, held)
    except PermissionError as e:
        # a file another program holds open (in .engineering_servers that is left out, above; here it is not)
        say(f"FAILED: could not copy {getattr(e, 'filename', '') or ''}: {e}. Another program holds it open: close it there "
            "(TcXaeShell: close the solution), then run the proof again")
        return 1
    except OSError as e:
        # a file OneDrive cannot download now, or a path longer than Windows allows (260 characters without
        # long-path support): say which, instead of a traceback
        say(f"FAILED: could not copy {getattr(e, 'filename', '') or ''}: {e}. Use --into with a shorter folder (e.g. D:\\p), "
            "or make the project's files available offline in OneDrive")
        return 1
    if held:
        say(f"      left out {len(held)} file(s) the running HMI engineering server holds open (TcXaeShell has the project "
            f"open; the copy gets its own server when it is opened): {', '.join(held)}")
    say(f"      {n} files copied")

    # imports after the copy: the server code reads TWINCAT_VISU_DATA when it is used, so it is set first
    data = Path(tempfile.mkdtemp(prefix="twincat-visu-proof-data-"))
    os.environ["TWINCAT_VISU_DATA"] = str(data)
    sys.path.insert(0, str(ROOT / "src"))
    from twincat_visu_mcp.common.registry import load_house, prefix_for
    from twincat_visu_mcp.te2000 import design, engine, schema
    from twincat_visu_mcp.te2000 import formats as fm
    from twincat_visu_mcp.te2000.lint import lint_file
    from twincat_visu_mcp.te2000.project import PROJECT_EXT, choose_project_file, find_project_files, registered_files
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
        say(f"[3/9] control schema from {', '.join(map(str, sources)) or '(no package folder found)'} ...")
        if not sources:
            say("FAILED: no Beckhoff.TwinCAT.HMI.* package folder in the project; give it with --packages <folder>")
            return 1
        idx = schema.ingest(sources)
        db = schema.SchemaDB(idx)
        for p in idx["packages"]:
            say(f"      {p['name']}: {p['controls']} controls")
        if idx.get("skipped_versions"):
            say(f"      older versions not read: {', '.join(idx['skipped_versions'])}")

        say(f"[4/9] planning {bundle_file.name} against the copy ...")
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

        try:                                           # the theme the project shows before the bundle is written
            active_before = fm.active_theme(json.loads((hmi.parent / "Properties" / "tchmiconfig.json").read_text(encoding="utf-8-sig")))
        except (OSError, ValueError):
            active_before = None
        say("[5/9] writing into the copy, with registration ...")
        res = engine.apply(pl, overwrite=False, register=True, progress=lambda line: say("      " + line))
        say(f"      {len(res['written'])} written, {len(res.get('registered', []))} registered in the project file")
        if res.get("not_in_project_file"):
            problems.append(f"not in the project file after --register: {', '.join(res['not_in_project_file'])}")

        say("[6/9] lint and design check of the pages written ...")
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

        say("[7/9] R1: te2000_project_context on the copy, scored ...")
        checks, _md = r1_checks(target, hmi, pl, db, house, sln and target / sln.name,
                                sorted((bundle.get("theme") or {}).get("classes", {})), active_before)
        for c in checks:
            mark = "n/a " if c["ok"] is None else ("ok  " if c["ok"] else "FAIL")
            say(f"      {mark} {c['check']}: {c['detail']}")
        counted = [c for c in checks if c["ok"] is not None]
        passed = sum(1 for c in counted if c["ok"])
        say(f"      R1 SCORE: {passed}/{len(counted)}" + (" (n/a: not in this bundle)" if len(counted) < len(checks) else ""))
        problems += [f"R1: {c['check']}: {c['detail']}" for c in counted if not c["ok"]]

        say("[8/9] S2: schema references of the files written; compile inputs of the code-behind; the record ...")
        rels = [o.path for o in pl["outputs"]]
        refs = schema_refs(hmi.parent, [r for r in rels if r.lower().endswith((".theme", ".localization", ".json"))])
        for r in refs:
            say(f"      {'ok  ' if r['ok'] else 'FAIL'} {r['file']}: {r['ref']}")
        problems += [f"S2: the $schema of {r['file']} does not resolve: {r['ref']}" for r in refs if not r["ok"]]
        compiled = compile_inputs(hmi.parent, [o.path for o in pl["outputs"] if o.kind == "code-behind"])
        for c in compiled:
            say(f"      {'ok  ' if c['ok'] else 'FAIL'} {c['file']} for the TypeScript build: {c['tsconfig']}: {c['detail']}")
        problems += [f"compile: {c['file']}: {c['tsconfig']}: {c['detail']}" for c in compiled if not c["ok"]]
        tsconfigs = [hmi.parent / n for n in ("tsconfig.tpl.json", "tsconfig.json")]
        record = {"tool": "engine_proof 1.4", "created": time.time(), "created_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                  "solution": sln.name if sln else None, "hmi_project": hmi.relative_to(target).as_posix(),
                  "written": {(hmi.parent / r).relative_to(target).as_posix(): sha256(hmi.parent / r) for r in rels if (hmi.parent / r).is_file()},
                  "config": {p.relative_to(target).as_posix(): sha256(p)
                             for p in (hmi.parent / "Properties" / "tchmiconfig.json", hmi, *tsconfigs) if p.is_file()},
                  "pages": [o.path for o in pl["outputs"] if o.kind in ("page", "user-control")],
                  "code_behind": [o.path for o in pl["outputs"] if o.kind == "code-behind"],
                  "theme": next((Path(o.path).stem for o in pl["outputs"] if o.kind == "theme"), None),
                  "listed": sorted(r for r in rels if r.lower() in registered_files(hmi.read_text(encoding="utf-8-sig"))),
                  "r1": checks, "schemas": refs, "compile": compiled}
        (target / RECORD).write_text(json.dumps(record, indent=1), encoding="utf-8")
        say(f"      record: {target / RECORD} ({len(record['written'])} files with their SHA-256)")
    finally:
        shutil.rmtree(data, ignore_errors=True)

    say("[9/9] the Designer step (only TcXaeShell can do it):")
    for line in CHECKLIST.format(sln=sln and (target / sln.name) or hmi).splitlines():
        say("      " + line)
    say("      Then score it (it asks the points above one by one and checks the files TcXaeShell changed):")
    say(f'        python tools\\designer_check.py "{target}"')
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
