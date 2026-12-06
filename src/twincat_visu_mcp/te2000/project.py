"""Project-wide scan: pages, ids, regions and the content they show, project file and package versions.

Version history
  2.0  2026-12-05  Rebuilt on page.py. Reads the TE2000 version and package list from the .hmiproj
                   (new 14.x numbering = TE2000 1.14), and no longer assumes a single 'MainRegion'.
                   Reports page files that are on disk but not listed in the .hmiproj.
  2.1  2026-12-05  Reads the package list from packages.config. 2.0 only looked for <PackageReference> in the
                   .hmiproj, which no TE2000 1.14 project uses, so the package list came back empty
                   (found on the first scan of a real project, TcHmiProject6).
  2.2  2026-12-05  add_content_entries(): text of a project file with new <Content Include> entries added,
                   in the form the Designer writes them (used by the engine when registration is asked for).
  2.3  2026-12-05  add_content_entries() takes an optional third item per entry: more child elements in the
                   order given (<IncludeAs>JavascriptModule</IncludeAs> for code-behind modules, as in
                   Beckhoff's 1.14 samples). find_framework_projects(): .hmiextproj files of framework
                   (package) projects, where framework controls are listed.
  2.4  2026-12-06  Review findings A-F1, B-F3, X-N3, A-F5, A-F4, B-F2:
                   - Include / DependentUpon values are written the way the Designer writes them: MSBuild
                     escaping (%28 for '(' ...) and then XML escaping (&amp;); registered_files() decodes both,
                     so "Pages %28old%29" and "Recipe &amp; Batch" are recognised and not listed twice.
                   - Entries inside XML comments are neither counted as listed nor used as the place to insert.
                   - The new text is parsed as XML before it is returned; a result that does not parse is
                     refused (when the text parsed before).
                   - choose_project_file(): the one rule for which project a folder means.
  2.5  2026-12-06  scan_project() follows choose_project_file() as the engine does: a folder with several projects
                   and none directly in it is refused, and the pages of the other projects (backup copies of the
                   project inside the solution folder) are not scanned. The end-to-end test on the Windows PC
                   scanned TcHmiProject6's solution folder: three projects merged, 27 false duplicate ids.
                   The "not listed" note says when it shows only the first 8 names.
  2.6  2026-12-06  choose_project_file(param=...): the refusal names the parameter of the tool that was called.
                   te2000_scan_project's parameter is 'root', and its refusal asked for 'project_root' (second
                   end-to-end test, note 8).
  2.8  2026-12-06  choose_project_file(): a folder with several project files below it means the one a .sln in the
                   folder lists, when it lists exactly one of them (sln_projects(), moved here from
                   tools/engine_proof.py). TcHmiProject6's solution folder holds two backup copies of the project
                   (TcHmiProject6_backup_2026-12-05, tools/hmi-library/backup_before_register): the context command,
                   te2000_scan_project and the engine refused it with "holds 3 projects".
  2.7  2026-12-06  Engine stability S4: scan_project() reads the project's code-behind files (.ts, or .js without a
                   .ts of the same name) and checks every control they name - EventProvider.register('id.onEvent')
                   and Controls.get('id') - against the ids of the project's pages ("code_behind", and a note per
                   control that is on no page). The second end-to-end test left a handler for vlv_Reset after a
                   restore had taken the button off the page, and nothing said so.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from .lint import SKIP_DIRS
from .page import EXT, parse_file

PROJECT_EXT = (".hmiproj", ".tchmiproj")
SLN_PROJECT = re.compile(r'^Project\("\{[^}]*\}"\)\s*=\s*"[^"]*"\s*,\s*"([^"]+)"', re.M)


def sln_projects(sln: Path, extensions: tuple[str, ...] = PROJECT_EXT) -> list[str]:
    """Paths (relative to the solution folder, with /) of the projects with these extensions that the .sln lists.
    Raises OSError when the file cannot be read."""
    text = sln.read_text(encoding="utf-8-sig", errors="replace")
    return [m.replace("\\", "/") for m in SLN_PROJECT.findall(text) if m.lower().endswith(extensions)]
FRAMEWORK_PROJECT_EXT = (".hmiextproj",)
REGION = "TcHmi.Controls.System.TcHmiRegion"


def iter_files(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*")) if f.is_file() and f.suffix.lower() in EXT
            and not (set(f.relative_to(root).parts[:-1]) & SKIP_DIRS)]


# the controls a code-behind file names: a handler 'id.onEvent' and TcHmi.Controls.get('id')
CODE_REF = re.compile(r"""EventProvider\.register\(\s*(['"`])(?P<name>[^'"`\n]+)\1|Controls\.get\(\s*(['"`])(?P<id>[^'"`\n]+)\3""")
HANDLER_NAME = re.compile(r"^(?P<id>[A-Za-z_][\w-]*)\.(?P<event>on[A-Za-z0-9_]+)$")
CODE_FILE_LIMIT = 2_000_000          # bytes; a larger .js is a library, not code-behind


def code_behind_refs(base: Path, leave_out: list[Path]) -> list[dict[str, Any]]:
    """Every control a code-behind file of the project names: [{file (relative to `base`), line, control, use}],
    `use` being the event of a handler or 'Controls.get'. Files: .ts, and .js where no .ts of the same name
    exists (the compiled copy); not in SKIP_DIRS, not under the folders in `leave_out` (other projects), not
    *.d.ts, not above CODE_FILE_LIMIT. A name built at run time (a template string, a %ctx% expression) is not
    a control id and is skipped."""
    files = [f for f in sorted(base.rglob("*")) if f.is_file() and f.suffix.lower() in (".ts", ".js")
             and not f.name.lower().endswith(".d.ts") and not (set(f.relative_to(base).parts[:-1]) & SKIP_DIRS)
             and not any(o in f.resolve().parents for o in leave_out) and f.stat().st_size <= CODE_FILE_LIMIT]
    ts = {f.with_suffix("").as_posix().lower() for f in files if f.suffix.lower() == ".ts"}
    out: list[dict[str, Any]] = []
    for f in files:
        if f.suffix.lower() == ".js" and f.with_suffix("").as_posix().lower() in ts:
            continue
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        for m in CODE_REF.finditer(text):
            ref = {"file": f.relative_to(base).as_posix(), "line": text.count("\n", 0, m.start()) + 1}
            if m.group("name") is not None:
                h = HANDLER_NAME.match(m.group("name"))
                if h:
                    out.append({**ref, "control": h.group("id"), "use": h.group("event")})
            elif re.match(r"^[A-Za-z_][\w-]*$", m.group("id")):
                out.append({**ref, "control": m.group("id"), "use": "Controls.get"})
    return out


def find_project_files(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*")) if f.is_file() and f.suffix.lower() in PROJECT_EXT
            and not (set(f.relative_to(root).parts[:-1]) & SKIP_DIRS)]


def find_framework_projects(root: Path) -> list[Path]:
    """.hmiextproj files: TwinCAT HMI framework (package) projects, which hold framework controls."""
    return [f for f in sorted(root.rglob("*")) if f.is_file() and f.suffix.lower() in FRAMEWORK_PROJECT_EXT
            and not (set(f.relative_to(root).parts[:-1]) & SKIP_DIRS)]


def _num(v: Optional[str]) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def read_packages_config(text: str) -> dict[str, str]:
    """Package id -> version from a NuGet packages.config (the file TE2000 1.12+ projects keep next to the .hmiproj)."""
    out: dict[str, str] = {}
    for m in re.finditer(r"<package\b([^>]*)>", text):
        pid = re.search(r'\bid="([^"]+)"', m.group(1))
        ver = re.search(r'\bversion="([^"]*)"', m.group(1))
        if pid:
            out[pid.group(1)] = ver.group(1).strip() if ver else ""
    return out


def te2000_version(text: str, packages_config: str = "") -> dict[str, Any]:
    """Version facts from a .hmiproj and, when given, the packages.config beside it.
    'te2000' is '1.14', '1.12', ... or 'unknown'. 'packages' maps package id -> version."""
    out: dict[str, Any] = {"te2000": "unknown", "markers": {}, "packages": {}}
    for tag in ("HmiRecent", "HmiInitial", "TcHmiCreatorVersion"):
        m = re.search(rf"<{tag}>([^<]*)</{tag}>", text)
        if m:
            out["markers"][tag] = m.group(1).strip()
    for m in re.finditer(r'<PackageReference\s+Include="([^"]+)"(?:\s+Version="([^"]*)")?', text):
        out["packages"][m.group(1)] = (m.group(2) or "").strip()
    out["packages"].update(read_packages_config(packages_config))
    for name, v in out["packages"].items():
        m = re.match(r"(\d+)\.", v)
        if name.lower() in ("beckhoff.twincat.hmi.framework", "beckhoff.twincat.hmi.controls") and m and int(m.group(1)) >= 10:
            out["te2000"] = f"1.{m.group(1)}"
            return out
    for key in ("HmiRecent", "HmiInitial"):
        v = out["markers"].get(key, "")
        m = re.match(r"1\.(\d+)\.", v) or re.match(r"(1[0-9])\.\d+", v)   # 1.12.760.59 or 14.3.765.1
        if m:
            out["te2000"] = f"1.{m.group(1)}"
            return out
    return out


def registered_files(hmiproj_text: str) -> set[str]:
    """Paths the project file lists as <Content Include="...">, lower-case with forward slashes.

    A page that exists on disk but is not listed here does not appear in the TE2000 project until it is
    added (Solution Explorer > Add > Existing Item)."""
    text = _blank_comments(hmiproj_text)
    return {item_unescape(m.group(1)).replace("\\", "/").lower() for m in re.finditer(r'<Content\s+Include="([^"]+)"', text)}


# MSBuild escapes these characters in item specs as %XX (Microsoft.Build.Shared.EscapingUtilities); the Designer
# writes e.g. "Numpad %28plusminus%29.keyboard.json" (16 of 194 public project files contain such entries).
_MSBUILD_SPECIAL = "%*?@$();'"


def item_escape(path: str) -> str:
    """A path as it is written into Include="...": MSBuild-escaped, then XML-escaped."""
    out = "".join(f"%{ord(ch):02X}" if ch in _MSBUILD_SPECIAL else ch for ch in path)
    return out.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def item_unescape(value: str) -> str:
    """The path an Include="..." value means: XML-unescaped, then percent-decoded."""
    import html
    v = html.unescape(value)
    return re.sub(r"%([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), v)


def _blank_comments(text: str) -> str:
    """The text with every <!-- ... --> replaced by spaces of the same length (offsets stay valid)."""
    return re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\r\n]", " ", m.group(0)), text, flags=re.S)


def _parses(text: str) -> bool:
    try:
        ET.fromstring(text.lstrip("\ufeff").encode("utf-8"))
        return True
    except ET.ParseError:
        return False


def choose_project_file(root: Path, candidates: list[Path], param: str = "project_root") -> tuple[Optional[Path], Optional[str]]:
    """Which project file a folder means. Returns (project file or None, note or None). `param` is the name of
    the tool parameter the folder came in, for the refusal.

      a project file directly in `root`       -> that one (deeper ones are ignored, with a note)
      none in root, exactly one below it      -> that one; the note names its folder (the HMI project folder)
      none in root, several below it, and a .sln in root lists exactly one of them
                                              -> that one (the others are backup copies or other solutions)
      none in root, several below it          -> ValueError listing them: the caller must name one project
      none at all                             -> (None, None)
    Two project files in the same folder are refused as well: nothing says which is meant."""
    root = root.resolve()
    direct = [p for p in candidates if p.parent.resolve() == root]
    if len(direct) > 1:
        raise ValueError(f"'{root}' holds {len(direct)} project files ({', '.join(p.name for p in direct)}); "
                         "keep one, or name the project another way")
    if direct:
        deeper = len(candidates) - 1
        return direct[0], (f"{deeper} more project file(s) below this folder are ignored" if deeper else None)
    if len(candidates) == 1:
        return candidates[0], f"project folder: {candidates[0].parent.relative_to(root).as_posix()} (the folder given holds no project file itself)"
    if len(candidates) > 1:
        by_path = {p.resolve(): p for p in candidates}
        for sln in sorted(root.glob("*.sln")):
            try:
                listed = [by_path[(root / rel).resolve()] for rel in sln_projects(sln) if (root / rel).resolve() in by_path]
            except OSError:
                continue
            if len(listed) == 1:
                others = [p.relative_to(root).as_posix() for p in candidates if p is not listed[0]]
                return listed[0], (f"project folder: {listed[0].parent.relative_to(root).as_posix()} (the HMI project {sln.name} lists; "
                                   f"{len(others)} more project file(s) below the folder are not in it: {', '.join(others[:4])}"
                                   + (" ..." if len(others) > 4 else "") + ")")
        raise ValueError(f"'{root}' holds {len(candidates)} projects: " + ", ".join(p.relative_to(root).as_posix() for p in candidates[:8])
                         + (" ..." if len(candidates) > 8 else "") + f". Give the folder of ONE project as {param}.")
    return None, None


def scan_project(root: Path, param: str = "root") -> dict[str, Any]:
    """Pages, regions, ids, project file and package versions of ONE project: the one choose_project_file()
    picks for `root`. Pages under the folder of another project file (a backup copy of the project, a second
    project in the solution) are left out. Raises ValueError when `root` holds several projects and none
    directly in it, with the same message as the engine (naming `param`, the tool's parameter)."""
    all_pf = find_project_files(root)
    chosen, choice_note = choose_project_file(root, all_pf, param)
    base = chosen.parent.resolve() if chosen else root.resolve()
    others = [p.parent.resolve() for p in all_pf if chosen is None or p.resolve() != chosen.resolve()]
    files = [f for f in iter_files(base) if not any(o != base and o in f.resolve().parents for o in others)]
    ids: dict[str, list[str]] = defaultdict(list)
    pages: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []
    notes: list[str] = []
    for f in files:
        p = parse_file(f)
        rel = f.relative_to(root).as_posix()
        r = p.root
        pages.append({"file": rel, "root_type": r.type if r else None,
                      "width": _num(r.attrs.get("data-tchmi-width")) if r else None,
                      "width_unit": (r.attrs.get("data-tchmi-width-unit") or "px") if r else None,
                      "height": _num(r.attrs.get("data-tchmi-height")) if r else None,
                      "height_unit": (r.attrs.get("data-tchmi-height-unit") or "px") if r else None,
                      "controls": sum(1 for _ in p.controls()), "parse_problems": len(p.problems)})
        for c in p.controls():
            if c.id:
                ids[c.id].append(rel)
            if c.type == REGION:
                a = c.attrs
                regions.append({"id": c.id, "file": rel, "target_content": a.get("data-tchmi-target-content"),
                                "width": _num(a.get("data-tchmi-width")), "width_unit": a.get("data-tchmi-width-unit") or "px",
                                "height": _num(a.get("data-tchmi-height")), "height_unit": a.get("data-tchmi-height-unit") or "px",
                                "anchors": {k: a[f"data-tchmi-{k}"] for k in ("left", "top", "right", "bottom") if f"data-tchmi-{k}" in a}})
    duplicates = {k: v for k, v in ids.items() if len(v) > 1}
    pf = [chosen] if chosen else []
    if choice_note:
        notes.append(choice_note)
    version: dict[str, Any] = {"te2000": "unknown", "markers": {}, "packages": {}}
    if pf:
        proj_text = pf[0].read_text(encoding="utf-8-sig", errors="replace")
        pk = pf[0].parent / "packages.config"
        version = te2000_version(proj_text, pk.read_text(encoding="utf-8-sig", errors="replace") if pk.is_file() else "")
        if not version["packages"]:
            notes.append("No package list found (no packages.config beside the project file); "
                         "cannot compare the project's package versions with the ingested schema.")
        listed = registered_files(proj_text)
        base = pf[0].parent
        for pg_ in pages:
            try:
                rel_to_proj = (root / pg_["file"]).relative_to(base).as_posix().lower()
            except ValueError:
                rel_to_proj = None
            pg_["in_project_file"] = rel_to_proj in listed if rel_to_proj else False
        missing = [x["file"] for x in pages if not x["in_project_file"]]
        if missing:
            shown = f"{missing[:8]} (the first 8)" if len(missing) > 8 else f"{missing}"
            notes.append(f"{len(missing)} page file(s) exist on disk but are not listed in {pf[0].name}: {shown}"
                         " - add them in the Solution Explorer (Add > Existing Item) or they will not be part of the HMI.")
    else:
        notes.append("No .hmiproj found under this folder.")
    code = code_behind_refs(base, [o for o in others if o != base])
    for ref in code:
        ref["file"] = (base / ref["file"]).resolve().relative_to(root.resolve()).as_posix()
        ref["found"] = ref["control"] in ids
    for ref in [r for r in code if not r["found"]]:
        what = f"a handler for {ref['control']}.{ref['use']}" if ref["use"] != "Controls.get" else f"Controls.get('{ref['control']}')"
        notes.append(f"{ref['file']}:{ref['line']}: {what}, but no page of the project has a control '{ref['control']}'")
    fixed = [r for r in regions if r["width"] and r["height"] and r["width_unit"] == "px" and r["height_unit"] == "px"]
    if not regions:
        notes.append("No TcHmiRegion found; page size cannot be derived from the project.")
    elif not fixed:
        notes.append("Regions are sized by anchors or %, not fixed pixels; ask the user for the target resolution.")
    return {"root": str(root), "project_files": [x.relative_to(root).as_posix() for x in pf], "version": version,
            "files": len(files), "pages": pages, "regions": regions, "duplicate_ids": duplicates,
            "code_behind": code, "notes": notes, "all_ids": sorted(ids)}


def collect_ids(root: Path, exclude: Optional[Path] = None) -> set[str]:
    """All control ids in the project, optionally ignoring one file (the one being rebuilt)."""
    out: set[str] = set()
    for f in iter_files(root):
        if exclude and f.resolve() == exclude.resolve():
            continue
        out.update(c.id for c in parse_file(f).controls() if c.id)
    return out


# ------------------------------------------------------------------------------ project file entries

_CONTENT_BLOCK = re.compile(r"([ \t]*)<Content\s+Include=\"[^\"]+\"\s*(?:/>|>.*?</Content>)", re.S)


def add_content_entries(text: str, entries: list[tuple]) -> tuple[str, list[str]]:
    """Add <Content Include="..."> entries to the text of a .hmiproj. Returns (new text, added paths).

    entries  (path relative to the project file, path this file depends on or None[, {child tag: text}]).
             Forward or back slashes; they are written with back slashes, as the Designer does. The optional
             third item adds child elements after <SubType>, e.g. {"IncludeAs": "JavascriptModule"}.
    The form is the one found in Designer-written project files:
        <Content Include="Pages\\Alarms.content">
          <SubType>Content</SubType>
        </Content>
        <Content Include="UserControls\\Valve.usercontrol.json">
          <SubType>Content</SubType>
          <DependentUpon>UserControls\\Valve.usercontrol</DependentUpon>
        </Content>
    New entries go after the last existing <Content> entry and copy its indentation and line ending.
    Entries already listed (compared without case) are left alone. Raises ValueError when the text has no
    <Content> entry and no </ItemGroup> to anchor on: the file is then not changed by guesswork."""
    listed = registered_files(text)
    parsed_before = _parses(text)
    nl = "\r\n" if "\r\n" in text else "\n"
    todo = [(e[0].replace("/", "\\"), e[1].replace("/", "\\") if e[1] else None, dict(e[2]) if len(e) > 2 and e[2] else {})
            for e in entries if e[0].replace("\\", "/").lower() not in listed]
    seen: set[str] = set()
    todo = [e for e in todo if not (e[0].lower() in seen or seen.add(e[0].lower()))]
    if not todo:
        return text, []
    visible = _blank_comments(text)             # same offsets; entries inside comments are not real entries
    blocks = list(_CONTENT_BLOCK.finditer(visible))
    if blocks:
        last = blocks[-1]
        indent, pos = last.group(1), last.end()
        lead = nl
    else:
        m = re.search(r"([ \t]*)</ItemGroup>", visible)
        if not m:
            raise ValueError("the project file has no <Content> entry and no <ItemGroup>; add the files in the Solution Explorer instead")
        indent, pos, lead = m.group(1) + "  ", m.start(), ""
    step = "  "
    out = []
    for inc, dep, extra in todo:
        lines = [f'{indent}<Content Include="{item_escape(inc)}">', f"{indent}{step}<SubType>Content</SubType>"]
        lines += [f"{indent}{step}<{tag}>{item_escape(str(val))}</{tag}>" for tag, val in extra.items()]
        if dep:
            lines.append(f"{indent}{step}<DependentUpon>{item_escape(dep)}</DependentUpon>")
        lines.append(f"{indent}</Content>")
        out.append(nl.join(lines))
    block = nl.join(out)
    new = text[:pos] + lead + block + (nl if not blocks else "") + text[pos:]
    if parsed_before and not _parses(new):
        raise ValueError("the project file would no longer be well-formed XML after adding the entries; nothing was changed. "
                         "Add the files in the Solution Explorer instead and report this")
    return new, [a for a, _, _ in todo]
