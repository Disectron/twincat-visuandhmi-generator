"""Human-only commands. Anything that changes what the server believes lives here, not in an MCP tool.

  serve                      run the MCP server on stdio (default)
  paths                      show data dir and allowed roots
  schema-ingest <folder>...  read Beckhoff's HMI packages into the control schema (run once per TE2000 update;
                             --add keeps what is already ingested)
  backups / restore <run>    list the backup runs; put the files of one run back into its project
  schema-status              what is ingested
  context <folder>           what the server knows about a project (te2000_project_context; --section, --json)
  check <path>...            lint pages from the command line
  design <path>...           design check from the command line (--profile strict|balanced|showcase)
  apply <bundle.json>        the engine: write every file of a bundle into a project (--project <folder>;
                             plan only unless --write; --overwrite; --register adds the project-file entries and
                             the entries in tchmiconfig.json / Manifest.json)
  examples                   list the example sources
  examples-fetch <folder>    download the HMI files of the listed public repositories for the example search
  patterns / pattern-verify <name> / pattern-unverify <name>
  tf1800-map                 what the TF1800 member map knows
  tf1800-probe <file> --sheet <name> [--identifier X] [--save]   read a probe file; --save stores the found ids
  lessons / lesson-promote <id> / lesson-reject <id>

Version history
  0.1  2026-10-18  serve, lessons, corpus and registry commands.
  0.2  2026-12-05  schema-ingest / schema-status / check added; corpus-* and registry-* removed with the
                   modules they belonged to.
  0.3  2026-12-05  apply (engine), design, examples, examples-fetch, patterns, pattern-verify added.
  0.4  2026-12-05  tf1800-map, tf1800-probe added.
  0.5  2026-12-06  backups, restore; schema-ingest --add (adversarial review 2026-12-06).
                   Batch 3: tf1800-probe shows what the map had and --save refuses a file that does not prove
                   the sheet; design says when no page file was found (exit code 1); apply passes the ids
                   that need no prefix.
  0.5.3  2026-12-06  restore names the later runs that wrote the same files again (the restore goes back past them);
                   check and design refuse a path that does not exist with FAILED and exit code 1.
  0.5.5  2026-12-06  schema-ingest shows each package's function count.
  0.6.0  2026-12-06  context <folder>: the project context of te2000_project_context (roadmap R1).
  0.6.1  2026-12-06  context: the refusal ends "as the folder argument" (it read "as the folder").
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .common import lessons as ls
from .config import allowed_roots, data_dir


def _p(x) -> None:
    print(json.dumps(x, indent=2, ensure_ascii=False) if not isinstance(x, str) else x)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="twincat-visu-mcp", description="TwinCAT visualisation MCP server + admin CLI")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="run the MCP server on stdio (default)")
    sub.add_parser("paths", help="show data dir and allowed roots")
    si = sub.add_parser("schema-ingest", help="read Beckhoff HMI packages (Description.json, Types.Schema.json) into the control schema")
    si.add_argument("folders", nargs="+", help="folder(s) holding the Beckhoff.TwinCAT.HMI.* packages")
    si.add_argument("--add", action="store_true", help="keep what is already ingested; replace only the packages found now")
    sub.add_parser("schema-status", help="show the ingested packages")
    cx = sub.add_parser("context", help="what the server knows about a TE2000 project (te2000_project_context)")
    cx.add_argument("folder", help="the HMI project folder, or a folder with exactly one HMI project below it")
    cx.add_argument("--section", action="append", default=None,
                    help="only this section (repeatable): project, pages, navigation, user_controls, languages, themes, code, symbols, ids")
    cx.add_argument("--json", action="store_true", help="the whole result as JSON instead of text")
    ck = sub.add_parser("check", help="lint pages")
    ck.add_argument("paths", nargs="+")
    ck.add_argument("--all", action="store_true", help="also show INFO findings")
    dg = sub.add_parser("design", help="design check")
    dg.add_argument("paths", nargs="+")
    dg.add_argument("--profile", default="balanced", choices=["strict", "balanced", "showcase"])
    dg.add_argument("--all", action="store_true", help="also show INFO findings")
    apl = sub.add_parser("apply", help="engine: write every file of a bundle into a TE2000 project")
    apl.add_argument("bundle", help="bundle JSON file")
    apl.add_argument("--project", required=True, help="TE2000 project folder")
    apl.add_argument("--write", action="store_true", help="write the files (default: plan only)")
    apl.add_argument("--overwrite", action="store_true", help="allow replacing existing files (each is first copied to the run's backup folder)")
    apl.add_argument("--register", action="store_true", help="add the missing <Content> entries to the project file and the entries in tchmiconfig.json / Manifest.json")
    bk = sub.add_parser("backups", help="list the backup runs (files the server replaced, one folder per run)")
    bk.add_argument("--project", default=None, help="only runs of the project folder with this name")
    rs = sub.add_parser("restore", help="put the files of one backup run back into its project")
    rs.add_argument("run", help="run folder, as printed by 'backups'")
    rs.add_argument("--remove-created", action="store_true", help="also delete the files that run created")
    sub.add_parser("examples", help="list the example sources")
    ef = sub.add_parser("examples-fetch", help="download HMI files of the listed public repositories (needs git)")
    ef.add_argument("folder", help="destination folder; add it to TWINCAT_VISU_EXAMPLES afterwards")
    ef.add_argument("--category", default="all", choices=["all", "te2000", "tf1800"])
    ef.add_argument("--version", default="", help="TE2000 version, e.g. 1.14")
    ef.add_argument("--limit", type=int, default=0, help="fetch only the first N repositories (0 = all)")
    sub.add_parser("patterns", help="list patterns")
    for n in ("pattern-verify", "pattern-unverify"):
        s_ = sub.add_parser(n, help="mark a user pattern as loaded / not loaded in the Designer")
        s_.add_argument("name")
    sub.add_parser("tf1800-map", help="what the TF1800 member map knows")
    tp = sub.add_parser("tf1800-probe", help="read a probe .TcVIS saved in TcXaeShell")
    tp.add_argument("file")
    tp.add_argument("--sheet", required=True)
    tp.add_argument("--identifier", default="")
    tp.add_argument("--save", action="store_true", help="store the found member ids in the map on this PC (evidence PROBE)")
    a = sub.add_parser("lessons", help="list lessons")
    a.add_argument("--status")
    for n in ("lesson-promote", "lesson-reject"):
        s = sub.add_parser(n)
        s.add_argument("id")
    args = ap.parse_args(argv)
    cmd = args.cmd or "serve"

    if cmd == "serve":
        from .server import run
        run()
    elif cmd == "paths":
        _p({"data": str(data_dir()), "roots": [str(x) for x in allowed_roots()]})
    elif cmd == "schema-ingest":
        from .te2000 import schema
        print(f"[1/2] reading packages from {len(args.folders)} folder(s) ...", flush=True)
        try:
            idx = schema.ingest([Path(f) for f in args.folders], add=args.add)
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        s = schema.SchemaDB(idx).summary()
        print(f"[2/2] written to {schema.index_path()}")
        for p in s["packages"]:
            functions = f", {p['functions']} functions" if p.get("functions") else ""
            print(f"      {p['name']}: {p['controls']} controls{functions}, version {', '.join(p['versions'])}")
        print(f"DONE: {s['controls']} controls, {s['attributes']} attributes, {s['value_types']} value types"
              + (f"; {len(idx['skipped'])} unreadable file(s) skipped" if idx["skipped"] else ""))
        if idx.get("skipped_versions"):
            print(f"      older versions found and not read: {', '.join(idx['skipped_versions'])}")
        if idx.get("note"):
            print(f"      NOTE: {idx['note']}")
    elif cmd == "schema-status":
        from .te2000.schema import SchemaDB
        db = SchemaDB.load()
        _p(db.summary() if db else "Nothing ingested yet. Run: twincat-visu-mcp schema-ingest <folder>")
    elif cmd == "context":
        from .common.registry import load_house
        from .te2000 import context
        from .te2000.schema import SchemaDB
        print(f"[1/2] reading the project in {args.folder} ...", file=sys.stderr, flush=True)
        try:
            ctx = context.project_context(Path(args.folder).expanduser(), SchemaDB.load(), load_house("te2000"), args.section, param="the folder argument")
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        print(f"[2/2] {len(ctx.get('pages', []))} page file(s) read" if "pages" in ctx else "[2/2] done", file=sys.stderr, flush=True)
        _p(ctx if args.json else context.markdown(ctx))
    elif cmd == "check":
        from .te2000.lint import collect_files, lint_file
        from .te2000.schema import SchemaDB
        db = SchemaDB.load()
        try:
            files = collect_files([Path(p).expanduser().resolve() for p in args.paths])
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        ids: dict[str, str] = {}
        n_err = 0
        for i, f in enumerate(files, 1):
            fs = [x for x in lint_file(f, db, ids) if args.all or x.level != "INFO"]
            n_err += sum(x.level == "ERROR" for x in fs)
            print(f"[{i}/{len(files)}] {f.name}: {'ok' if not fs else str(len(fs)) + ' finding(s)'}", flush=True)
            for x in fs:
                print("    " + x.text())
        print(f"DONE: {len(files)} file(s), {n_err} error(s)" + ("" if db else " (no schema ingested: structural checks only)"))
        return 1 if n_err else 0
    elif cmd == "design":
        from .te2000 import design
        from .te2000.lint import collect_files
        prof = design.load_profile(args.profile)
        try:
            files = collect_files([Path(p).expanduser().resolve() for p in args.paths])
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        if not files:
            print("NO PAGE FILES (.content, .view, .usercontrol, .partial) under the given paths: nothing was checked.")
            return 1
        n_warn = 0
        for i, f in enumerate(files, 1):
            fs = [x for x in design.check_file(f, prof)["findings"] if args.all or x.level != "INFO"]
            n_warn += sum(x.level == "WARN" for x in fs)
            print(f"[{i}/{len(files)}] {f.name}: {'ok' if not fs else str(len(fs)) + ' finding(s)'}", flush=True)
            for x in fs:
                print("    " + x.text())
        print(f"DONE: {len(files)} file(s), {n_warn} warning(s), profile {args.profile}")
    elif cmd == "apply":
        from .common.registry import load_house, prefix_for
        from .te2000 import engine
        from .te2000.schema import SchemaDB
        print("[1/4] reading the bundle and the control schema ...", flush=True)
        try:
            bundle = json.loads(Path(args.bundle).read_text(encoding="utf-8-sig"))
            db = SchemaDB.require()
            house = load_house("te2000")
            root = Path(args.project).expanduser().resolve()
            if not root.is_dir():
                raise ValueError(f"'{root}' is not a folder")
            print(f"[2/4] planning against {root} ...", flush=True)
            pl = engine.plan(bundle, root, db, lambda fn: prefix_for(fn, house), None, tuple(house.get("unprefixed_ids", [])))
        except (ValueError, OSError) as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        if pl["registration"].get("note"):
            print(f"      note: {pl['registration']['note']}")
        for o in pl["outputs"]:
            print(f"      {o.action:9} {o.path} ({o.kind})")
        for x in pl["problems"]:
            print(f"      PROBLEM {x}")
        for f in pl["findings"]:
            if f.level != "INFO":
                print("      " + f.text())
        missing = [m["path"] for m in pl["registration"]["missing"]]
        if not pl["ok"]:
            print("[3/4] not clean: nothing is written. Fix the bundle and run again.")
            return 1
        for c in pl["registration"].get("config", []):
            print(f"      config  {c['path']} (needs --register): " + "; ".join(c["changes"]))
        if not args.write:
            print(f"[3/4] plan only (no --write): nothing written. Not yet in the project file: {', '.join(missing) or 'nothing'}")
            return 0
        print("[3/4] writing ...", flush=True)
        try:
            res = engine.apply(pl, args.overwrite, args.register, progress=lambda line: print("      " + line, flush=True))
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        print(f"[4/4] DONE: {len(res['written'])} written, {len(res['unchanged'])} unchanged, "
              f"replaced files backed up: {len(res['backups'])}" + (f" in {res['backup_folder']}" if res["backup_folder"] else ""))
        if res["not_in_project_file"]:
            print(f"      Next: add to the project in the Solution Explorer (Add > Existing Item), or run again with --register: "
                  f"{', '.join(res['not_in_project_file'])}")
    elif cmd == "backups":
        from .common import backups
        runs = backups.list_runs(args.project)
        if not runs:
            print(f"No backup runs under {backups.backups_root()}")
        for r in runs:
            print(f"{r['folder']}\n    {r['label'] or '-'}: {len(r['replaced'])} replaced, {len(r['created'])} created; project {r['project_root']}")
    elif cmd == "restore":
        from .common import backups
        print(f"[1/2] reading the run {args.run} ...", flush=True)
        try:
            res = backups.restore(Path(args.run), args.remove_created)
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        print(f"[2/2] DONE: {len(res['restored'])} file(s) put back in {res['project_root']}, {len(res['removed'])} removed")
        for rel in res["restored"]:
            print(f"      restored {rel}")
        for rel, runs in res.get("written_later", {}).items():
            print(f"      note: {rel} was written again after that run, by {', '.join(runs)}; this restore went back past "
                  f"{'that run' if len(runs) == 1 else 'those runs'} too")
        if res["state_before_restore"]:
            print(f"      the state before this restore was saved in {res['state_before_restore']}")
    elif cmd == "examples":
        from .te2000.examples import ENV_EXAMPLES, Library
        st = Library().status()
        for x in st["sources"]:
            print(f"{x['source']}: {x['pages']} pages, {x['controls']} controls  ({x['folder']})")
        for m in st["missing_folders"]:
            print(f"folder in {ENV_EXAMPLES} does not exist: {m}")
    elif cmd == "examples-fetch":
        from .common import corpus
        dest = Path(args.folder).expanduser().resolve()
        try:
            n = len(corpus.repositories(args.category, args.version))
            print(f"[start] {args.limit or n} of {n} listed repositories -> {dest}", flush=True)
            res = corpus.fetch(dest, args.category, args.version, args.limit, progress=lambda line: print(line, flush=True))
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        print(f"DONE: {res['fetched']} fetched, {res['skipped']} already there, {res['failed']} failed.")
        if res.get("log") and res["failed"]:
            print(f"Git's full output for every failure is in: {res['log']}")
        print(f"Next: add this folder to the server's TWINCAT_VISU_EXAMPLES setting: {dest}")
        print("These files are for reference on this PC. Most repositories have no licence: do not copy from them or publish them again.")
    elif cmd == "patterns":
        from .te2000 import patterns
        for x in patterns.all_patterns():
            print(f"{x['name']:28} {x['origin']:9} {x['kind']:8} {'verified' if x['designer_verified'] else 'UNVERIFIED':10} {x['title']}")
    elif cmd in ("pattern-verify", "pattern-unverify"):
        from .te2000 import patterns
        try:
            x = patterns.set_verified(args.name, cmd == "pattern-verify")
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        print(f"{x['name']} -> designer_verified = {x['designer_verified']}")
    elif cmd == "tf1800-map":
        from .tf1800 import members
        m = members.MemberMap.load()
        st = members.packaged_map().get("stats", {})
        print("entries by evidence: " + ", ".join(f"{k} {v}" for k, v in m.counts().items()))
        print(f"corpus: {st.get('member_ids')} member ids, {round(100 * st.get('uses_covered', 0), 1)} % of uses named or given a role")
        print(f"learned on this PC: {members.user_map_path()}")
    elif cmd == "tf1800-probe":
        from .server import _probe_element
        from .tf1800 import members, tcvis
        sheets = members.probe_sheets()["sheets"]
        sh = sheets.get(args.sheet.lower())
        if sh is None:
            print(f"FAILED: no sheet '{args.sheet}'. Sheets: {', '.join(sheets)}", file=sys.stderr)
            return 1
        try:
            print(f"[1/3] reading {args.file} ...", flush=True)
            v = tcvis.parse_file(Path(args.file))
            el = _probe_element(v, sh["element_type"], args.identifier)
        except (ValueError, OSError) as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        print(f"[2/3] matching {len(sh['properties'])} typed values in {el['identifier']} ({el['type']}) ...", flush=True)
        res = members.match_probe(el, sh["properties"])
        mmap = members.MemberMap.load()
        for r in res:
            before = mmap.get(r["ids"][0], el["type"]) if r["status"] == "found" else None
            had = f"   (map had: {before.get('path') or before.get('role')} [{before['evidence']}])" if before else "   (new)" if r["status"] == "found" else ""
            print(f"      {r['status']:9} {r['property']}" + (f" -> {r['ids']}" if r["ids"] else "") + had)
        found = sum(r["status"] == "found" for r in res)
        refusals = members.probe_refusals(res, el["type"], sh)
        for x in refusals:
            print(f"      CHECK     {x}")
        if args.save and refusals:
            print(f"[3/3] NOT STORED: {len(refusals)} check(s) failed (see CHECK lines). This file does not prove the sheet's "
                  "properties; correct the probe visualisation in TcXaeShell, save it again and repeat.", file=sys.stderr)
            return 1
        if args.save:
            stored = members.learn(res, el["type"], f"{Path(args.file).name} ({args.sheet})")
            print(f"[3/3] DONE: {len(stored)} member id(s) stored as PROBE in {members.user_map_path()}")
        else:
            print(f"[3/3] DONE: {found} found, nothing stored (add --save to store them"
                  + (f"; --save would be refused: {len(refusals)} check(s) failed" if refusals else "") + ")")
    elif cmd == "lessons":
        for x in ls.list_lessons(None, args.status):
            print(f"{x['id']:5} {x['status']:9} {x['evidence']:8} {x['title']}")
    elif cmd in ("lesson-promote", "lesson-reject"):
        x = ls.set_status(args.id, "promote" if cmd == "lesson-promote" else "reject")
        print(f"{x['id']} -> {x['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
