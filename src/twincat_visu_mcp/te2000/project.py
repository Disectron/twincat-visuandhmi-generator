"""Project-wide scan: pages, ids, regions and the content they show, project file and package versions.

Version history
  2.0  2026-12-05  Rebuilt on page.py. Reads the TE2000 version and package list from the .hmiproj
                   (new 14.x numbering = TE2000 1.14), and no longer assumes a single 'MainRegion'.
                   Reports page files that are on disk but not listed in the .hmiproj.
  2.1  2026-12-05  Reads the package list from packages.config. 2.0 only looked for <PackageReference> in the
                   .hmiproj, which no TE2000 1.14 project uses, so the package list came back empty
                   (found on the first scan of a real project, TcHmiProject6).
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from .lint import SKIP_DIRS
from .page import EXT, parse_file

PROJECT_EXT = (".hmiproj", ".tchmiproj")
REGION = "TcHmi.Controls.System.TcHmiRegion"


def iter_files(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*")) if f.is_file() and f.suffix.lower() in EXT
            and not (set(f.relative_to(root).parts[:-1]) & SKIP_DIRS)]


def find_project_files(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*")) if f.is_file() and f.suffix.lower() in PROJECT_EXT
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
