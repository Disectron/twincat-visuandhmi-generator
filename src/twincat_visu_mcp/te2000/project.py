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
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from .lint import SKIP_DIRS
from .page import EXT, parse_file

PROJECT_EXT = (".hmiproj", ".tchmiproj")
FRAMEWORK_PROJECT_EXT = (".hmiextproj",)
REGION = "TcHmi.Controls.System.TcHmiRegion"


def iter_files(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*")) if f.is_file() and f.suffix.lower() in EXT
            and not (set(f.relative_to(root).parts[:-1]) & SKIP_DIRS)]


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
    return {m.group(1).replace("\\", "/").lower() for m in re.finditer(r'<Content\s+Include="([^"]+)"', hmiproj_text)}


def scan_project(root: Path) -> dict[str, Any]:
    files = iter_files(root)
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
    pf = find_project_files(root)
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
            notes.append(f"{len(missing)} page file(s) exist on disk but are not listed in {pf[0].name}: {missing[:8]}"
                         " - add them in the Solution Explorer (Add > Existing Item) or they will not be part of the HMI.")
        if len(pf) > 1:
            notes.append(f"{len(pf)} project files found; version read from {pf[0].relative_to(root).as_posix()}")
    else:
        notes.append("No .hmiproj found under this folder.")
    fixed = [r for r in regions if r["width"] and r["height"] and r["width_unit"] == "px" and r["height_unit"] == "px"]
    if not regions:
        notes.append("No TcHmiRegion found; page size cannot be derived from the project.")
    elif not fixed:
        notes.append("Regions are sized by anchors or %, not fixed pixels; ask the user for the target resolution.")
    return {"root": str(root), "project_files": [x.relative_to(root).as_posix() for x in pf], "version": version,
            "files": len(files), "pages": pages, "regions": regions, "duplicate_ids": duplicates,
            "notes": notes, "all_ids": sorted(ids)}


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
    nl = "\r\n" if "\r\n" in text else "\n"
    todo = [(e[0].replace("/", "\\"), e[1].replace("/", "\\") if e[1] else None, dict(e[2]) if len(e) > 2 and e[2] else {})
            for e in entries if e[0].replace("\\", "/").lower() not in listed]
    seen: set[str] = set()
    todo = [e for e in todo if not (e[0].lower() in seen or seen.add(e[0].lower()))]
    if not todo:
        return text, []
    blocks = list(_CONTENT_BLOCK.finditer(text))
    if blocks:
        last = blocks[-1]
        indent, pos = last.group(1), last.end()
        lead = nl
    else:
        m = re.search(r"([ \t]*)</ItemGroup>", text)
        if not m:
            raise ValueError("the project file has no <Content> entry and no <ItemGroup>; add the files in the Solution Explorer instead")
        indent, pos, lead = m.group(1) + "  ", m.start(), ""
    step = "  "
    out = []
    for inc, dep, extra in todo:
        lines = [f'{indent}<Content Include="{inc}">', f"{indent}{step}<SubType>Content</SubType>"]
        lines += [f"{indent}{step}<{tag}>{val}</{tag}>" for tag, val in extra.items()]
        if dep:
            lines.append(f"{indent}{step}<DependentUpon>{dep}</DependentUpon>")
        lines.append(f"{indent}</Content>")
        out.append(nl.join(lines))
    block = nl.join(out)
    new = text[:pos] + lead + block + (nl if not blocks else "") + text[pos:]
    return new, [a for a, _, _ in todo]
