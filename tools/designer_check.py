"""Score the Designer step of the engine proof: what only TcXaeShell can show, checked and counted.

    python tools/designer_check.py [<the proof copy>] [--answers <file.json>] [--report-to <folder>]

Run it after opening the copy that tools/engine_proof.py wrote (it prints this command at its last step) in
TcXaeShell, building it and trying Live-View. Without a folder it takes the newest proof copy in _proof of this
repository (the default of tools/engine_proof.py --into). Steps, a line each:
  1. read the record the engine proof left in the copy (.twincat-visu-proof.json: the files written with their
     SHA-256, the R1 and S2 checks)
  2. what TcXaeShell did to the files the engine wrote: unchanged, changed (which JSON keys / how many lines) or
     gone. A change is not a failure by itself: it shows what the Designer rewrites, which the engine should
     then write the same way
  3. the files: every file written still there (A1); tchmiconfig.json still lists the pages, the theme and the
     code-behind module after TcXaeShell (A2, S1); the project file still lists the files (A3); the build
     wrote JavaScript for each code-behind file, newer than the record (A4); every $schema still resolves (A5, S2)
  4. the points only a person can see (M1-M7), asked one by one: y or n, a note after it ("n title is black")
  5. the score: every point counts one; PASS only when every point passes. designer-check.md and .json go into
     the copy (and into --report-to, e.g. the local-ci folder)

--answers takes the answers from a JSON file ({"M1": "y", "M2": "n the files are missing", ...}) instead of
asking: for a second scoring of the same run, and for the tests. A point without an answer counts as failed.
A note may follow the y or n after a space, a colon, a dash or a comma ("n, title is black").

Version history
  1.0  2026-12-06  First version: the release gate of 0.6.1 asks for the Designer check verified, tested and
                   scored, not reported in prose.
  1.1  2026-12-06  The folder is optional: the newest proof copy in _proof (a paste block once carried a
                   placeholder for it, which was run literally). A comma after y or n is not part of the note. M3
                   asks for readable, uncut texts as well as the house colours (the first scoring failed M3 on
                   both: the theme the proof activated had replaced Beckhoff's look of the controls).
  1.2  2026-12-07  A4 looks in the whole copy, as it said it did (1.0 and 1.1 looked only inside the HMI project
                   folder; the first scoring failed A4 while the Reset handler ran in Live-View, M6). Without the
                   .js it names the .js files the build did write, or that it wrote none.
  1.3  2026-12-07  A4 without JavaScript says whether the tsconfig.json the build made lists the file (the second
                   scoring: it listed none, and nothing compiled it). M5 asks to press the page's DE and EN buttons
                   (engine proof 1.4; Live-View has no language switch of its own). M6 asks for the Network tab
                   too: the first two scorings passed M6 while no JavaScript of the handler existed anywhere.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

RECORD = ".twincat-visu-proof.json"
PROOF_DIR = Path(__file__).resolve().parent.parent / "_proof"     # tools/engine_proof.py --into, by default
QUESTIONS = [
    ("M1", "TcXaeShell opened the solution without a reload or error prompt"),
    ("M2", "the files the engine wrote are in the Solution Explorer (UserControls, Pages, Themes, the code-behind)"),
    ("M3", "the page written opens in the Designer: the title and button show the house colours, and every text "
           "is readable and not cut off (the controls keep the look of the project's active theme)"),
    ("M4", "Build: the Error List is empty for the code-behind file"),
    ("M5", "Live-View shows the page's texts in English; pressing DE shows them in German (title 'Dosierventile'), "
           "pressing EN in English again"),
    ("M6", "pressing Reset writes 'vlv_Reset pressed' in the browser console (F12), and the Network tab (filter "
           "CodeBehind, reload) shows CodeBehindValves.js loaded with status 200"),
    ("M7", "in the theme file written (the active theme's .theme, e.g. Themes/Base-Dark/Base-Dark.theme) the editor "
           "offers completion inside a class (attribute names): it found the theme schema (S2)"),
]


def say(line: str) -> None:
    print(line, flush=True)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_change(after: Path) -> str:
    """What a changed JSON file holds now, by top-level key (the record keeps no old text: only its SHA-256)."""
    try:
        now = json.loads(after.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return f"no longer readable JSON ({e})"
    return "keys now: " + ", ".join(sorted(now)[:12]) if isinstance(now, dict) else type(now).__name__


def config_still_lists(copy: Path, record: dict) -> tuple[bool, str]:
    """A2: tchmiconfig.json still has every page written in its page list, the theme and the code-behind module."""
    hmi = copy / record["hmi_project"]
    try:
        cfg = json.loads((hmi.parent / "Properties" / "tchmiconfig.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return False, f"tchmiconfig.json not readable: {e}"
    lists = {"content": ".content", "views": ".view", "userControls": ".usercontrol"}
    listed = {str(e.get("url", "")).lower() for key in lists for e in cfg.get(key, []) or [] if isinstance(e, dict)}
    missing = [p for p in record["pages"] if p.lower() not in listed]
    if record.get("theme") and record["theme"] not in (cfg.get("themes") or {}):
        missing.append(f"theme {record['theme']}")
    deps = {str(d.get("name", "")).lower() for d in cfg.get("dependencyFiles", []) or [] if isinstance(d, dict)}
    missing += [f"dependency {Path(c).with_suffix('.js').name}" for c in record.get("code_behind", [])
                if Path(c).with_suffix(".js").as_posix().lower() not in deps and Path(c).with_suffix(".js").name.lower() not in deps]
    return not missing, ("missing: " + ", ".join(missing)) if missing else f"{len(record['pages'])} page(s), theme and code-behind listed"


def project_still_lists(copy: Path, record: dict) -> tuple[bool, str]:
    """A3: the .hmiproj still has an entry for every file written that it listed after the engine proof."""
    hmi = copy / record["hmi_project"]
    if str(Path(__file__).resolve().parent.parent / "src") not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    from twincat_visu_mcp.te2000.project import registered_files
    try:
        listed = registered_files(hmi.read_text(encoding="utf-8-sig"))
    except OSError as e:
        return False, f"{hmi.name} not readable: {e}"
    missing = [f for f in record.get("listed", []) if f.lower() not in listed]
    return not missing, ("not listed any more: " + ", ".join(missing)) if missing else f"{len(record.get('listed', []))} file(s) listed"


def build_output(copy: Path, record: dict) -> tuple[bool, str]:
    """A4: a .js for every code-behind file, written after the engine proof, anywhere in the copy: the place the
    build puts it is part of what this shows (1.0 looked only inside the HMI project folder, though this said
    anywhere; the solution folder also holds .engineering_servers). Without one, the .js files the build did write
    are named, or that it wrote none."""
    if not record.get("code_behind"):
        return True, "no code-behind in the bundle"
    newer = sorted(p.relative_to(copy).as_posix() for p in copy.rglob("*.js") if p.stat().st_mtime > record["created"])
    found, missing = [], []
    for cb in record["code_behind"]:
        name = Path(cb).with_suffix(".js").name.lower()
        js = [r for r in newer if r.rsplit("/", 1)[-1].lower() == name]
        (found if js else missing).append(f"{cb} -> {', '.join(js)}" if js else cb)
    if not missing:
        return True, "; ".join(found)
    seen = (f"; .js files newer than the engine proof: {', '.join(newer[:10])}" + (f" (+{len(newer) - 10} more)" if len(newer) > 10 else "")
            if newer else "; no .js file in the copy is newer than the engine proof (was the copy built?)")
    return False, "no JavaScript built for: " + ", ".join(missing) + seen + listed_in_tsconfig(copy, record, missing)


def listed_in_tsconfig(copy: Path, record: dict, missing: list[str]) -> str:
    """Whether the tsconfig.json the build made lists the TypeScript files without JavaScript: the build compiles
    only those (the first A4 failure: it listed none)."""
    f = (copy / record["hmi_project"]).parent / "tsconfig.json"
    ts = [m for m in missing if m.lower().endswith(".ts")]
    if not ts:
        return ""
    try:
        files = {str(x).replace("\\", "/").lower() for x in json.loads(f.read_text(encoding="utf-8-sig")).get("files") or []}
    except (OSError, ValueError, AttributeError):
        return "; tsconfig.json not readable"
    out = [m for m in ts if m.lower() not in files]
    return ("; tsconfig.json does not list " + ", ".join(out) + " in its files (the build compiles only those)") if out \
        else "; tsconfig.json lists it in its files"


def schemas_resolve(copy: Path, record: dict) -> tuple[bool, str]:
    """A5: the $schema references the engine proof checked still resolve (TcXaeShell may rewrite them)."""
    hmi = (copy / record["hmi_project"]).parent
    bad = []
    for r in record.get("schemas", []):
        f = hmi / r["file"]
        try:
            ref = json.loads(f.read_text(encoding="utf-8-sig")).get("$schema")
        except (OSError, ValueError, AttributeError):
            bad.append(f"{r['file']}: not readable")
            continue
        if not (isinstance(ref, str) and (f.parent / ref).resolve().is_file()):
            bad.append(f"{r['file']}: {ref}")
    return not bad, ("do not resolve: " + "; ".join(bad)) if bad else f"{len(record.get('schemas', []))} reference(s) resolve"


def ask(qid: str, text: str, answers: dict | None) -> tuple[bool, str]:
    """y / n with an optional note. From --answers when given (a missing answer fails), else asked."""
    if answers is not None:
        raw = str(answers.get(qid, "")).strip()
    else:
        raw = ""
        while raw[:1].lower() not in ("y", "n"):
            raw = input(f"      {qid} {text}? [y/n, then a note] ").strip()
    return raw[:1].lower() == "y", raw[1:].strip(" :-,") or ("" if raw else "no answer")


def run(copy: Path, answers: dict | None, report_to: Path | None) -> int:
    say(f"[1/5] reading the record of the engine proof in {copy} ...")
    try:
        record = json.loads((copy / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        say(f"FAILED: no readable {RECORD} in {copy} ({e}): give the folder tools/engine_proof.py printed at its last step")
        return 1
    say(f"      engine proof of {record['created_text']}, {len(record['written'])} files written, HMI project {record['hmi_project']}")

    say("[2/5] what TcXaeShell did to the files the engine wrote ...")
    changes = []
    for rel, digest in {**record["written"], **record["config"]}.items():
        f = copy / rel
        if not f.is_file():
            state = "GONE"
        elif sha256(f) == digest:
            state = "unchanged"
        else:
            state = "changed: " + (json_change(f) if f.suffix.lower() in (".json", ".theme", ".localization") else
                                   f"{len(f.read_text(encoding='utf-8-sig', errors='replace').splitlines())} lines now")
        changes.append({"file": rel, "state": state})
        say(f"      {state.split(':')[0]:9} {rel}" + (f" ({state.split(': ', 1)[1]})" if ": " in state else ""))

    say("[3/5] the files after TcXaeShell ...")
    points = []
    gone = [c["file"] for c in changes if c["state"] == "GONE"]
    points.append(("A1", "every file the engine wrote is still there", not gone, ("gone: " + ", ".join(gone)) if gone else "all there"))
    points.append(("A2", "tchmiconfig.json still lists the pages, the theme and the code-behind module (S1)", *config_still_lists(copy, record)))
    points.append(("A3", "the project file still lists the files written", *project_still_lists(copy, record)))
    points.append(("A4", "the build wrote JavaScript for every code-behind file", *build_output(copy, record)))
    points.append(("A5", "every $schema of the JSON files written still resolves (S2)", *schemas_resolve(copy, record)))
    for pid, text, ok, detail in points:
        say(f"      {'ok  ' if ok else 'FAIL'} {pid} {text}: {detail}")

    say("[4/5] what only you can see (y or n, then a note):")
    for qid, text in QUESTIONS:
        ok, note = ask(qid, text, answers)
        points.append((qid, text, ok, note))
        if answers is not None:
            say(f"      {'ok  ' if ok else 'FAIL'} {qid} {text}" + (f": {note}" if note else ""))

    passed = sum(1 for p in points if p[2])
    verdict = "PASS" if passed == len(points) else "FAIL"
    say(f"[5/5] DESIGNER CHECK: {verdict}, score {passed}/{len(points)}")
    for pid, text, ok, detail in points:
        if not ok:
            say(f"      FAIL {pid} {text}: {detail}")
    result = {"tool": "designer_check 1.3", "checked": time.strftime("%Y-%m-%d %H:%M:%S"), "copy": str(copy),
              "engine_proof": record["created_text"], "verdict": verdict, "score": f"{passed}/{len(points)}",
              "points": [{"id": p[0], "point": p[1], "ok": p[2], "detail": p[3]} for p in points],
              "changes": changes, "r1": record.get("r1", [])}
    md = [f"# Designer check: {verdict}, score {passed}/{len(points)}", "",
          f"Copy `{copy}`, engine proof of {record['created_text']}, checked {result['checked']}.", "",
          "| point | | result | detail |", "|---|---|---|---|"]
    md += [f"| {p[0]} | {p[1]} | {'ok' if p[2] else 'FAIL'} | {p[3]} |" for p in points]
    md += ["", "## What TcXaeShell did to the files the engine wrote", ""] + [f"- {c['state']}: `{c['file']}`" for c in changes]
    r1 = [c for c in record.get("r1", []) if c["ok"] is not None]
    if r1:
        md += ["", f"## R1 checks of the engine proof: {sum(1 for c in r1 if c['ok'])}/{len(r1)}", ""]
        md += [f"- {'ok' if c['ok'] else 'FAIL'}: {c['check']} ({c['detail']})" for c in r1]
    for folder in [copy] + ([report_to] if report_to else []):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "designer-check.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        (folder / "designer-check.md").write_text("\n".join(md) + "\n", encoding="utf-8")
        say(f"      report: {folder / 'designer-check.md'}")
    return 0 if verdict == "PASS" else 1


def newest_copy(into: Path) -> Path | None:
    """The newest folder in into that holds the record of an engine proof (by the record's time, then the name)."""
    best = None
    for f in sorted(into.glob("*-proof-*")) if into.is_dir() else []:
        try:
            created = json.loads((f / RECORD).read_text(encoding="utf-8")).get("created", 0)
        except (OSError, ValueError, AttributeError):
            continue
        if best is None or created >= best[0]:
            best = (created, f)
    return best and best[1]


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="designer_check", description="Score the Designer step of the engine proof.")
    ap.add_argument("copy", nargs="?", default=None,
                    help="the proof copy tools/engine_proof.py wrote (its last step prints it); default: the newest in _proof")
    ap.add_argument("--answers", default=None, help="a JSON file with the answers (M1 ... M7) instead of asking")
    ap.add_argument("--report-to", default=None, help="a second folder for designer-check.md / .json (e.g. local-ci)")
    a = ap.parse_args(argv)
    answers = None
    if a.answers:
        try:
            answers = json.loads(Path(a.answers).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            say(f"FAILED: --answers {a.answers}: {e}")
            return 1
    if a.copy:
        copy = Path(a.copy).expanduser().resolve()
    else:
        copy = newest_copy(PROOF_DIR)
        if copy is None:
            say(f"FAILED: no proof copy in {PROOF_DIR}: run tools/engine_proof.py first, or give the copy's folder")
            return 1
        say(f"      the newest proof copy: {copy}")
    return run(copy, answers, Path(a.report_to).expanduser().resolve() if a.report_to else None)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
