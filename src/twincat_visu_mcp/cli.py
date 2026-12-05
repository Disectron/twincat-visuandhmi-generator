"""Human-only commands. Anything that changes what the server believes lives here, not in an MCP tool.

  serve                      run the MCP server on stdio (default)
  paths                      show data dir and allowed roots
  schema-ingest <folder>...  read Beckhoff's HMI packages into the control schema (run once per TE2000 update)
  schema-status              what is ingested
  check <path>...            lint pages from the command line
  lessons / lesson-promote <id> / lesson-reject <id>

Version history
  0.1  2026-10-18  serve, lessons, corpus and registry commands.
  0.2  2026-12-05  schema-ingest / schema-status / check added; corpus-* and registry-* removed with the
                   modules they belonged to.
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
    sub.add_parser("schema-status", help="show the ingested packages")
    ck = sub.add_parser("check", help="lint pages")
    ck.add_argument("paths", nargs="+")
    ck.add_argument("--all", action="store_true", help="also show INFO findings")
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
            idx = schema.ingest([Path(f) for f in args.folders])
        except ValueError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            return 1
        s = schema.SchemaDB(idx).summary()
        print(f"[2/2] written to {schema.index_path()}")
        for p in s["packages"]:
            print(f"      {p['name']}: {p['controls']} controls, version {', '.join(p['versions'])}")
        print(f"DONE: {s['controls']} controls, {s['attributes']} attributes, {s['value_types']} value types"
              + (f"; {len(idx['skipped'])} unreadable file(s) skipped" if idx["skipped"] else ""))
    elif cmd == "schema-status":
        from .te2000.schema import SchemaDB
        db = SchemaDB.load()
        _p(db.summary() if db else "Nothing ingested yet. Run: twincat-visu-mcp schema-ingest <folder>")
    elif cmd == "check":
        from .te2000.lint import collect_files, lint_file
        from .te2000.schema import SchemaDB
        db = SchemaDB.load()
        files = collect_files([Path(p).expanduser().resolve() for p in args.paths])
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
    elif cmd == "lessons":
        for x in ls.list_lessons(None, args.status):
            print(f"{x['id']:5} {x['status']:9} {x['evidence']:8} {x['title']}")
    elif cmd in ("lesson-promote", "lesson-reject"):
        x = ls.set_status(args.id, "promote" if cmd == "lesson-promote" else "reject")
        print(f"{x['id']} -> {x['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
