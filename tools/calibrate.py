#!/usr/bin/env python3
"""Development measurement (not a unit test): run the page model and linter over real corpus pages.

Usage: python tools/calibrate.py <corpus_dir> <repo_list.json> [roundtrip|lint]
"""
import json, sys, time
from collections import Counter
from pathlib import Path
from twincat_visu_mcp.te2000 import page as pg

corpus = Path(sys.argv[1]); repos = json.loads(Path(sys.argv[2]).read_text()); mode = sys.argv[3] if len(sys.argv) > 3 else "roundtrip"
files = []
for r in repos:
    d = corpus / r.replace("/", "__")
    files += [f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in pg.EXT]
print(f"{len(repos)} repos, {len(files)} page files")

if mode == "roundtrip":
    sem_ok = byte_ok = byte_ok_ws = 0; fails = []; problems = Counter(); t0 = time.time(); diffs = Counter()
    for f in files:
        src = f.read_text(encoding="utf-8-sig", errors="replace")
        p1 = pg.parse_text(src, str(f)); out = pg.emit(p1); p2 = pg.parse_text(out, str(f))
        if p1.problems: problems[f.parts[len(corpus.parts)]] += 1
        if pg.semantic(p1) == pg.semantic(p2): sem_ok += 1
        else: fails.append(str(f))
        norm = src.replace("\r\n", "\n")
        if out == norm.rstrip("\n"): byte_ok += 1
        elif [l.strip() for l in out.split("\n") if l.strip()] == [l.strip() for l in norm.split("\n") if l.strip()]: byte_ok_ws += 1
        else:
            a = [l.strip() for l in out.split("\n") if l.strip()]; b = [l.strip() for l in norm.split("\n") if l.strip()]
            for x, y in zip(a, b):
                if x != y: diffs[(x[:90], y[:90])] += 1; break
    print(f"semantic round trip: {sem_ok}/{len(files)}   byte-identical: {byte_ok}   identical ignoring indentation: {byte_ok_ws}   ({time.time()-t0:.1f}s)")
    print("files with parse problems per repo:", problems.most_common(8))
    print("semantic failures:", fails[:8])
    for (a, b), n in diffs.most_common(12): print(f"  x{n}\n    ours:  {a}\n    theirs:{b}")

if mode == "lint":
    from twincat_visu_mcp.te2000.schema import SchemaDB
    from twincat_visu_mcp.te2000.lint import lint_page
    db = SchemaDB.require(); print(db.summary())
    rules = Counter(); msgs = Counter(); per_repo = Counter(); clean = 0; types_unknown = Counter(); attr_unknown = Counter()
    only = sys.argv[4] if len(sys.argv) > 4 else None
    for f in files:
        repo = f.parts[len(corpus.parts)]
        if only and only not in repo: continue
        fs = lint_page(pg.parse_file(f), f.suffix.lower(), db, {})
        fs = [x for x in fs if x.rule not in ("DUPID",)]
        if not [x for x in fs if x.level == "ERROR"]: clean += 1
        for x in fs:
            rules[(x.level, x.rule)] += 1; per_repo[(repo, x.rule)] += 1
            if x.rule == "TYPE": types_unknown[x.message.split(" is not")[0]] += 1
            elif x.rule == "ATTR": attr_unknown[x.message.split(" (did")[0][:110]] += 1
            else: msgs[(x.rule, x.message[:150])] += 1
    print("files without ERROR:", clean, "of", len(files)); print(sorted(rules.items(), key=lambda kv: -kv[1]))
    print("UNKNOWN TYPES:", types_unknown.most_common(25))
    print("UNKNOWN ATTRS:"); [print("  ", n, m) for m, n in attr_unknown.most_common(30)]
    print("OTHER:"); [print("  ", n, r, m) for (r, m), n in msgs.most_common(40)]
