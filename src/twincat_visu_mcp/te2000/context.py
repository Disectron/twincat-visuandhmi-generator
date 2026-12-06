"""Project context: everything an agent needs to know about an existing TE2000 project before it builds for it.

One read of the project folder, one result. Without it an agent had to call scan, lint and the binding manifest,
read the project file, tchmiconfig.json, the language and theme files by hand, and still did not learn which
user controls exist with which parameters, how the pages are reached, or which PLC symbols the HMI already
uses (review 2026-12-06, decision D4 / roadmap R1).

What is in the result (sections; each can be asked for alone)
  project        project file, TE2000 and package versions, whether the ingested schema matches them, startup
                 view, login page, scale mode, framework (package) projects; the page size new .content pages
                 are shown at (from the regions with a fixed size); the Packages folder new files' schema
                 references point to (formats.packages_location: solution level in TcHmiProject6)
  pages          every .view / .content / .usercontrol / .partial: root size, number of controls, control types,
                 the id prefix it uses and the one the house expects, whether the project file lists it and
                 whether tchmiconfig.json lists it in content / userControls / views (the Designer lists every
                 page there)
  navigation     the regions, and for every content page which region shows it and which controls open it
                 (attributes and trigger values that name the file); content pages nothing opens
  user_controls  every user control with its parameters (name, type, default) and where it is hosted
  languages      locales with their language files and number of texts; keys the pages use that a locale lacks
  themes         the active theme, every theme with the classes its .theme file defines, classes the pages use
                 that no theme defines
  code           dependency files (code-behind modules, scripts, style sheets), the project's own functions with
                 the parameters a Function action passes (from their *.function.json; ctx left out, as the
                 framework puts it in), how many functions the ingested packages describe, internal symbols, and
                 the controls code-behind files name (handlers, Controls.get) with whether a page has them
  symbols        every server symbol (%s%) the pages bind to, with the number of uses and the files; grouped by
                 their first two parts (PLC1.MAIN, PLC1.GVL_HMI ...)
  ids            number of ids, prefixes in use, ids used twice, ids without a prefix

Read only. The project folder is chosen by the same rule as the engine (project.choose_project_file), so the
context an agent reads is the context of the project it will write into; pages under the folder of another
project file (a backup copy of the project) are left out, as te2000_scan_project does. Paths are relative to
the project folder: the form relative_dir and the bundle's "dir" take.

Version history
  1.0  2026-12-06  First version (roadmap R1), with what engine stability S1-S5 taught: the tchmiconfig page
                   lists, the Packages folder on disk, the project's functions, code-behind references.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Optional

from ..common.registry import prefix_for
from . import formats as fm
from . import manifest
from . import usercontrol as uc
from .lint import SKIP_DIRS
from .page import parse_text
from .project import (REGION, _num, choose_project_file, code_behind_refs, find_framework_projects, find_project_files,
                      iter_files, registered_files, te2000_version)
from .schema import SchemaDB, call_parameters, project_functions

SECTIONS = ("project", "pages", "navigation", "user_controls", "languages", "themes", "code", "symbols", "ids")
HOST = "TcHmi.Controls.System.TcHmiUserControlHost"
CONFIG = "Properties/tchmiconfig.json"
CONTENT_PATH = re.compile(r"^[^%<>\"|?*\n]{1,300}\.content$", re.I)
FRAMEWORK = "beckhoff.twincat.hmi.framework"
KIND = {".view": "view", ".content": "content", ".usercontrol": "user control", ".partial": "partial"}


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def _norm(path: str) -> str:
    """'./Pages\\Alarms.content' -> 'pages/alarms.content' (for comparing paths)."""
    p = path.strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/").lower()


def _id_prefix(cid: str) -> Optional[str]:
    """'vlv_Reset' -> 'vlv'. None without one, and for the Designer's own ids ('TcHmiButton_3': the control type,
    not a prefix someone chose)."""
    head, sep, rest = cid.partition("_")
    return head if sep and head and rest and not head.startswith("TcHmi") else None


def _size(c) -> dict[str, Any]:
    a = c.attrs
    return {"width": _num(a.get("data-tchmi-width")), "width_unit": a.get("data-tchmi-width-unit") or "px",
            "height": _num(a.get("data-tchmi-height")), "height_unit": a.get("data-tchmi-height-unit") or "px"}


def _class_names(c) -> list[str]:
    s = c.script("data-tchmi-class-names")
    if s is not None and s.valid and isinstance(s.value, list):
        return [x for x in s.value if isinstance(x, str)]
    text = c.attrs.get("data-tchmi-class-names")
    return [x for x in re.split(r"[\s,]+", text) if x] if text and "%" not in text else []


def _type_short(t: Any) -> str:
    return str(t or "").rsplit("/", 1)[-1]


def project_context(root: Path, db: Optional[SchemaDB] = None, house: Optional[dict[str, Any]] = None,
                    sections: Optional[list[str]] = None, symbol_filter: str = "", include_ids: bool = False,
                    param: str = "project_root") -> dict[str, Any]:
    """The context of the HMI project in (or, when there is exactly one, below) `root`.
    Raises ValueError when `root` is not a folder, holds several projects (naming `param`, the tool's parameter)
    or a section is unknown."""
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"'{root}' is not a folder.")
    root = root.resolve()
    want = set(sections or SECTIONS)
    unknown = want - set(SECTIONS)
    if unknown:
        raise ValueError(f"unknown section(s) {sorted(unknown)}; sections are: {', '.join(SECTIONS)}")
    house = house or {}
    notes: list[str] = []

    all_pf = find_project_files(root)
    pf, pf_note = choose_project_file(root, all_pf, param)
    base = pf.parent.resolve() if pf else root
    others = [q.parent.resolve() for q in all_pf if pf is None or q.resolve() != pf.resolve()]
    others = [o for o in others if o != base]
    if pf_note:
        notes.append(pf_note)
    if pf is None:
        notes.append("No .hmiproj found: this folder is not a TE2000 project (or the project file is missing). "
                     "Everything below is read from the page files alone.")
    proj_text = pf.read_text(encoding="utf-8-sig", errors="replace") if pf else ""
    listed = registered_files(proj_text) if pf else set()
    pk = base / "packages.config"
    version = te2000_version(proj_text, pk.read_text(encoding="utf-8-sig", errors="replace") if pk.is_file() else "") if pf else \
        {"te2000": "unknown", "markers": {}, "packages": {}}
    config = _json(base / CONFIG)
    config = config if isinstance(config, dict) else None
    if pf and config is None:
        notes.append(f"{CONFIG} is missing or not readable: languages, themes and code files are not known.")
    # the page lists of tchmiconfig.json (S1): extension -> listed paths, or no entry when the list is not there
    config_lists: dict[str, set[str]] = {}
    for ext, (key, _flags) in fm.PAGE_LISTS.items():
        entries = config.get(key) if config else None
        if isinstance(entries, list):
            config_lists[ext] = {_norm(e["url"] if isinstance(e, dict) else e) for e in entries
                                 if isinstance(e, str) or (isinstance(e, dict) and isinstance(e.get("url"), str))}

    # ---- one pass over the page files
    pages: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []
    ids: dict[str, list[str]] = defaultdict(list)
    hosts: list[dict[str, Any]] = []
    opened: dict[str, list[dict[str, str]]] = defaultdict(list)        # content path (normalised) -> who opens it
    spelled: dict[str, str] = {}                                         # content path (normalised) -> as first written
    classes_used: Counter = Counter()
    keys_used: dict[str, set[str]] = defaultdict(set)
    symbols: dict[str, dict[str, Any]] = {}
    for f in iter_files(base):
        if any(o in f.resolve().parents for o in others):
            continue                                  # a page of another project (a backup copy beside this one)
        rel = f.relative_to(base).as_posix()
        try:
            text = f.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError as e:
            notes.append(f"{rel}: could not be read ({e})")
            continue
        page = parse_text(text, rel)
        r = page.root
        controls = list(page.controls())
        types = Counter(c.stype for c in controls if c is not r)
        own_ids = [c.id for c in controls if c.id and c is not r]
        prefixes = Counter(p for p in (_id_prefix(i) for i in own_ids) if p)
        pages.append({"file": rel, "kind": KIND.get(f.suffix.lower(), f.suffix.lower()), "root_id": r.id if r else None,
                      "root_type": r.stype if r else None, **(_size(r) if r else {}), "controls": len(controls),
                      "types": dict(types.most_common(8)), "id_prefix": prefixes.most_common(1)[0][0] if prefixes else None,
                      "house_prefix": prefix_for(f.name, house), "in_project_file": rel.lower() in listed if pf else None,
                      "in_config": (rel.lower() in config_lists[f.suffix.lower()]) if f.suffix.lower() in config_lists else None,
                      "parse_problems": len(page.problems)})
        for c in controls:
            if c.id:
                ids[c.id].append(rel)
            classes_used.update(_class_names(c))
            if c.type == REGION:
                regions.append({"id": c.id, "file": rel, "target_content": c.attrs.get("data-tchmi-target-content"), **_size(c)})
            if c.type == HOST:
                target = c.attrs.get("data-tchmi-target-user-control") or ""
                sets = sorted(k for k in c.attrs if k.startswith("data-tchmi-") and k not in ("data-tchmi-target-user-control", "data-tchmi-type")
                              and not (db and db.has_control(HOST) and k in db.attributes(HOST)))
                sets += sorted(s.target for s in c.scripts if s.target and not (db and db.has_control(HOST) and s.target in db.attributes(HOST)))
                hosts.append({"file": rel, "control": c.label, "target": target, "sets": sets})
            # files a control opens: a content path as a whole attribute value or as a string inside a JSON block
            values = [v for k, v in c.attrs.items() if k != "data-tchmi-target-content" or c.type != REGION]
            for s in c.scripts:
                if s.valid:
                    values += list(_strings(s.value))
            for v in values:
                if CONTENT_PATH.match(v.strip()):
                    entry = {"file": rel, "control": c.label}
                    if entry not in opened[_norm(v)]:
                        opened[_norm(v)].append(entry)
                    spelled.setdefault(_norm(v), v.strip())
        for k in fm.used_keys(text):
            if not k.startswith("Control::"):
                keys_used[k].add(rel)
        for b in manifest.extract(page):
            if b["marker"] != "s":
                continue
            expr = b["expression"].split("|", 1)[0].strip()
            if not expr or "%" in expr:
                continue
            s = symbols.setdefault(expr, {"expression": expr, "uses": 0, "files": []})
            s["uses"] += 1
            if rel not in s["files"]:
                s["files"].append(rel)

    out: dict[str, Any] = {"root": str(root), "project_folder": str(base), "sections": [s for s in SECTIONS if s in want]}

    # ---- project
    # the size new .content pages are shown at: from the regions of the views that show content (the page's
    # main regions), else of the views, else every region. Only when all of them have a fixed pixel size: a
    # small fixed region beside anchored main regions (a 250 x 250 numpad) is not the size of a page.
    def fixed(g):
        return bool(g["width"] and g["height"] and g["width_unit"] == "px" and g["height_unit"] == "px")
    in_views = [g for g in regions if g["file"].lower().endswith(".view")]
    candidates = [g for g in in_views if g["target_content"]] or in_views or regions
    page_size = None
    if candidates and all(fixed(g) for g in candidates):
        g = max(candidates, key=lambda x: x["width"] * x["height"])
        sizes = {(x["width"], x["height"]) for x in candidates}
        page_size = {"width": g["width"], "height": g["height"], "from": f"region {g['id']} in {g['file']}"
                     + (f" (the largest of {len(candidates)} regions, sizes {', '.join(f'{w:g} x {h:g}' for w, h in sorted(sizes))})"
                        if len(sizes) > 1 else "")}
    elif candidates:
        loose = [f"{g['id']} ({g['file']})" for g in candidates if not fixed(g)]
        pinned = [f"{g['id']} {g['width']:g} x {g['height']:g} px ({g['file']})" for g in candidates if fixed(g)]
        notes.append(f"The region(s) content pages are shown in are sized by anchors or %, not in pixels ({', '.join(loose[:4])}"
                     + (" ..." if len(loose) > 4 else "") + "): ask for the target resolution before sizing a content page"
                     + (f"; fixed size: {', '.join(pinned[:4])}" if pinned else "") + ".")
    if "project" in want:
        packages = version.get("packages", {})
        fw = next((v for k, v in packages.items() if k.lower() == FRAMEWORK), None)
        out["project"] = {
            "project_file": pf.relative_to(root).as_posix() if pf else None,
            "te2000": version.get("te2000"), "packages": packages,
            "schema": (db.compare_with_project(packages) if db and packages else None),
            "startup_view": config.get("startupView") if config else None,
            "login_page": config.get("loginPage") if config else None,
            "scale_mode": config.get("scaleMode") if config else None,
            "framework_projects": [p.relative_to(root).as_posix() for p in find_framework_projects(root)],
            "content_page_size": page_size,
            "packages_folder": fm.packages_location(base, fw or None),
        }
        if db is None:
            notes.append("No control schema ingested: the package versions are not compared (te2000_schema_ingest).")
        for row in out["project"]["schema"] or []:
            if row["project"] is not None and not row["match"]:
                notes.append(f"The ingested {row['package']} is {row['ingested']}, the project uses {row['project']}: "
                             "ingest this project's Packages folder before building for it.")

    # ---- pages
    if "pages" in want:
        out["pages"] = pages
        missing = [p["file"] for p in pages if p["in_project_file"] is False]
        if missing:
            notes.append(f"{len(missing)} page file(s) are on disk but not in the project file: {', '.join(missing[:6])}"
                         + (" ..." if len(missing) > 6 else ""))
        unlisted = [p["file"] for p in pages if p["in_config"] is False]
        if unlisted:
            notes.append(f"{len(unlisted)} page(s) are not in the page lists of {CONFIG} (content / userControls / views), where "
                         f"the Designer lists every page: {', '.join(unlisted[:6])}" + (" ..." if len(unlisted) > 6 else "")
                         + ". te2000_apply_bundle with register_in_project lists the pages it writes.")
        # only for a project that follows the house prefixes somewhere: in anyone else's project every page
        # would be "wrong"
        follows = any(p["house_prefix"] and p["id_prefix"] == p["house_prefix"] for p in pages)
        wrong = [p["file"] for p in pages if p["house_prefix"] and p["id_prefix"] and p["house_prefix"] != p["id_prefix"]]
        if wrong and follows:
            notes.append(f"Pages whose ids use another prefix than the house expects: {', '.join(wrong[:6])}")

    # ---- navigation
    if "navigation" in want:
        contents = [p["file"] for p in pages if p["kind"] == "content"]
        shown: dict[str, list[str]] = defaultdict(list)
        for g in regions:
            if g["target_content"]:
                shown[_norm(g["target_content"])].append(f"{g['id']} ({g['file']})")
                spelled.setdefault(_norm(g["target_content"]), g["target_content"].strip())
        out["navigation"] = {
            "regions": regions,
            "contents": [{"file": c, "shown_at_start_by": shown.get(c.lower(), []), "opened_by": opened.get(c.lower(), [])}
                         for c in contents],
            "not_reached": [c for c in contents if not shown.get(c.lower()) and not opened.get(c.lower())],
            "missing_targets": sorted({spelled.get(t, t) for t in list(shown) + list(opened) if t not in {c.lower() for c in contents}}),
        }

    # ---- user controls
    if "user_controls" in want:
        items = []
        for p in pages:
            if p["kind"] != "user control":
                continue
            params = uc.read_parameters(base / (p["file"] + ".json"))
            mine = [h for h in hosts if h["target"] and (_norm(h["target"]) == p["file"].lower() or p["file"].lower().endswith("/" + _norm(h["target"])))]
            items.append({"file": p["file"], "size": {k: p.get(k) for k in ("width", "height")},
                          "parameter_file": params is not None,
                          "parameters": [{"name": q.get("propertyName"), "attribute": a, "type": _type_short(q.get("type")),
                                          "default": q.get("defaultValueInternal", q.get("defaultValue")),
                                          "bindable": q.get("bindable", True) is not False}
                                         for a, q in sorted((params or {}).items())],
                          "hosted_by": [{"file": h["file"], "control": h["control"], "sets": h["sets"]} for h in mine]})
        out["user_controls"] = items
        known = {i["file"].lower() for i in items}
        orphan_hosts = [h for h in hosts if h["target"] and not any(_norm(h["target"]) == k or k.endswith("/" + _norm(h["target"])) for k in known)]
        if orphan_hosts:
            notes.append(f"{len(orphan_hosts)} user-control host(s) point at a file that is not in the project: "
                         + ", ".join(f"{h['control']} in {h['file']} -> {h['target']}" for h in orphan_hosts[:4]))

    # ---- languages
    if "languages" in want:
        langs = (config or {}).get("languages") if config else None
        locales = []
        for loc, path in (langs.items() if isinstance(langs, dict) else []):
            doc = fm.read_localization(base / str(path)) if isinstance(path, str) else None
            texts = doc["localizedText"] if doc else {}
            locales.append({"locale": loc, "file": path, "texts": len(texts), "readable": doc is not None,
                            "missing": sorted(k for k in keys_used if k not in texts)[:30],
                            "missing_count": sum(1 for k in keys_used if k not in texts)})
        out["languages"] = {"locales": locales, "fallback": (config or {}).get("languageFallback") if config else None,
                            "keys_used": len(keys_used)}
        if keys_used and not locales:
            notes.append(f"The pages use {len(keys_used)} localisation key(s) but the project has no language file.")

    # ---- themes
    if "themes" in want:
        themes = []
        defined: set[str] = set()
        for name, t in ((config or {}).get("themes") or {}).items() if config and isinstance(config.get("themes"), dict) else []:
            classes: list[str] = []
            files = []
            for res in (t.get("resources") or []) if isinstance(t, dict) else []:
                if not isinstance(res, dict) or not isinstance(res.get("name"), str):
                    continue
                files.append(res["name"])
                if res.get("type") == "ThemedValues":
                    doc = _json(base / res["name"])
                    if isinstance(doc, dict) and isinstance(doc.get("controlClassValues"), dict):
                        classes += sorted(doc["controlClassValues"])
            defined |= set(classes)
            themes.append({"name": name, "files": files, "classes": classes})
        out["themes"] = {"active": (config or {}).get("activeTheme") if config else None, "themes": themes,
                         "classes_used": dict(classes_used.most_common(40)),
                         "classes_used_not_in_a_theme": sorted(c for c in classes_used if c not in defined)[:40]}

    # ---- code
    if "code" in want:
        deps = (config or {}).get("dependencyFiles") if config else None
        funcs = (config or {}).get("userFunctions") if config else None
        internal = ((config or {}).get("symbols") or {}).get("internal") if config and isinstance(config.get("symbols"), dict) else None
        own = project_functions(base, SKIP_DIRS)
        refs = code_behind_refs(base, others)
        for ref in refs:
            ref["found"] = ref["control"] in ids
        out["code"] = {
            "dependency_files": [{"name": d.get("name"), "type": d.get("type")} for d in deps or [] if isinstance(d, dict)],
            "user_functions": [Path(str(x.get("url"))).stem for x in funcs or [] if isinstance(x, dict) and x.get("url")],
            "functions": [{"name": k, "parameters": call_parameters(v), "file": v.get("file")} for k, v in sorted(own.items())],
            "package_functions": len(db.function_descriptions()) if db else None,
            "internal_symbols": [{"name": k, "type": _type_short(v.get("type")) if isinstance(v, dict) else ""}
                                 for k, v in sorted(internal.items())] if isinstance(internal, dict) else [],
            "code_behind": refs,
        }
        for ref in [r for r in refs if not r["found"]]:
            what = f"a handler for {ref['control']}.{ref['use']}" if ref["use"] != "Controls.get" else f"Controls.get('{ref['control']}')"
            notes.append(f"{ref['file']}:{ref['line']}: {what}, but no page of the project has a control '{ref['control']}'")

    # ---- symbols
    if "symbols" in want:
        rows = sorted(symbols.values(), key=lambda s: s["expression"].lower())
        if symbol_filter:
            rows = [s for s in rows if symbol_filter.lower() in s["expression"].lower()]
        groups = Counter(".".join(s["expression"].split(".")[:2]) for s in rows)
        out["symbols"] = {"distinct": len(rows), "groups": dict(groups.most_common(20)), "filter": symbol_filter or None, "list": rows}

    # ---- ids
    if "ids" in want:
        unprefixed = set(house.get("unprefixed_ids", []))
        roots = {p["root_id"] for p in pages if p["root_id"]}
        out["ids"] = {"total": len(ids),
                      "prefixes": dict(Counter(p for p in (_id_prefix(i) for i in ids) if p).most_common(30)),
                      "duplicates": {k: v for k, v in sorted(ids.items()) if len(v) > 1},
                      "without_prefix": sorted(i for i in ids if not _id_prefix(i) and i not in unprefixed and i not in roots)[:60],
                      "house_unprefixed": sorted(unprefixed)}
        if include_ids:
            out["ids"]["all"] = sorted(ids)
        if out["ids"]["duplicates"]:
            notes.append(f"{len(out['ids']['duplicates'])} id(s) are used in more than one place; a new control must not take them either.")

    out["notes"] = notes
    return out


LINES = 150          # most lines one list gets in the text form (a public project has 1,130 pages)


def _more(items: list[Any], what: str) -> list[str]:
    return [f"- ... {len(items) - LINES} more {what}: ask for this section alone with response_format=json"] if len(items) > LINES else []


def markdown(ctx: dict[str, Any]) -> str:
    """The context as a compact text an agent reads before it builds. Each list stops at LINES lines and says how
    many more there are."""
    md: list[str] = []
    p = ctx.get("project")
    if p is not None:
        pk = p["packages"]
        versions = ", ".join(f"{k.rsplit('.', 1)[-1]} {v}" for k, v in sorted(pk.items()) if k.lower().startswith("beckhoff.twincat.hmi."))
        md.append(f"## Project `{p['project_file'] or 'no project file'}` - TE2000 {p['te2000']}" + (f" ({versions})" if versions else ""))
        md.append(f"Folder: `{ctx['project_folder']}`")
        if p["schema"]:
            md.append("Ingested schema: " + "; ".join(f"{r['package'].rsplit('.', 1)[-1]} {r['ingested']} "
                                                      + ("matches" if r["match"] else f"DIFFERS from the project's {r['project']}" if r["project"] else "(not used here)")
                                                      for r in p["schema"]))
        bits = [f"startup view {p['startup_view']}" if p["startup_view"] else "", f"scale mode {p['scale_mode']}" if p["scale_mode"] else "",
                f"login page {p['login_page']}" if p["login_page"] else ""]
        if any(bits):
            md.append("; ".join(b for b in bits if b))
        if p["content_page_size"]:
            s = p["content_page_size"]
            md.append(f"**New .content pages: {s['width']:g} x {s['height']:g} px** ({s['from']})")
        if p["framework_projects"]:
            md.append(f"Framework projects: {', '.join(p['framework_projects'])}")
        md.append(f"Schema references of new files point to `{p['packages_folder']}` (relative to the project folder)")
    if "pages" in ctx:
        md += ["", f"### Pages ({len(ctx['pages'])})"]
        for x in ctx["pages"][:LINES]:
            size = f"{x['width']:g}{x['width_unit']} x {x['height']:g}{x['height_unit']}" if x.get("width") and x.get("height") else "size not fixed"
            pre = x["id_prefix"] or "-"
            if x["house_prefix"] and x["house_prefix"] != x["id_prefix"]:
                pre += f" (house: {x['house_prefix']})"
            listed = ("" if x["in_project_file"] in (True, None) else ", NOT in the project file") \
                + ("" if x["in_config"] in (True, None) else ", not in the tchmiconfig page list")
            md.append(f"- `{x['file']}` {x['kind']}, {size}, {x['controls']} controls, prefix {pre}{listed}")
        md += _more(ctx["pages"], "pages")
    nav = ctx.get("navigation")
    if nav is not None:
        md += ["", "### Navigation"]
        md += [f"- region `{g['id']}` in {g['file']}: " + (f"{g['width']:g}{g['width_unit']} x {g['height']:g}{g['height_unit']}" if g["width"] and g["height"] else "sized by anchors")
               + (f", shows {g['target_content']} at start" if g["target_content"] else "") for g in nav["regions"][:LINES]]
        md += _more(nav["regions"], "regions")
        reached = [c for c in nav["contents"] if c["opened_by"]]
        for c in reached[:LINES]:
            if c["opened_by"]:
                md.append(f"- `{c['file']}` opened by " + ", ".join(f"{o['control']} ({o['file']})" for o in c["opened_by"][:5])
                          + (f" and {len(c['opened_by']) - 5} more" if len(c["opened_by"]) > 5 else ""))
        md += _more(reached, "pages that controls open")
        if nav["not_reached"]:
            md.append(f"- not opened by anything: {', '.join(nav['not_reached'][:10])}")
        if nav["missing_targets"]:
            md.append(f"- opened but not in the project: {', '.join(nav['missing_targets'][:10])}")
    if "user_controls" in ctx:
        md += ["", f"### User controls ({len(ctx['user_controls'])})"]
        for u in ctx["user_controls"][:LINES]:
            params = ", ".join(f"{q['name']}: {q['type']}" + (f" = {json.dumps(q['default'])}" if q["default"] not in (None, "") else "")
                               for q in u["parameters"]) or ("no parameters" if u["parameter_file"] else "NO parameter file")
            md.append(f"- `{u['file']}` ({params}); hosted {len(u['hosted_by'])} time(s)"
                      + (f": {', '.join(h['file'] for h in u['hosted_by'][:4])}" if u["hosted_by"] else ""))
        md += _more(ctx["user_controls"], "user controls")
    lang = ctx.get("languages")
    if lang is not None:
        md += ["", "### Languages"]
        md += [f"- {x['locale']}: `{x['file']}`, {x['texts']} texts" + ("" if x["readable"] else " (NOT readable)")
               + (f"; lacks {x['missing_count']} key(s) the pages use: {', '.join(x['missing'][:8])}" if x["missing_count"] else "")
               for x in lang["locales"]] or ["- no language file"]
        md.append(f"- {lang['keys_used']} localisation key(s) used in the pages")
    th = ctx.get("themes")
    if th is not None:
        md += ["", f"### Themes (active: {th['active'] or 'none'})"]
        md += [f"- {t['name']}: " + (f"classes {', '.join(t['classes'][:12])}" if t["classes"] else "no classes") for t in th["themes"]]
        if th["classes_used_not_in_a_theme"]:
            md.append(f"- classes used in the pages that no theme defines (CSS only, or missing): {', '.join(th['classes_used_not_in_a_theme'][:12])}")
    code = ctx.get("code")
    if code is not None:
        md += ["", "### Code"]
        md.append("- dependency files: " + (", ".join(f"{d['name']} ({d['type']})" for d in code["dependency_files"][:12]) or "none"))
        md.append("- user functions: " + (", ".join(code["user_functions"][:20]) or "none"))
        md += [f"- function `{f['name']}`({', '.join(f['parameters'])})" for f in code["functions"][:30]]
        if len(code["functions"]) > 30:
            md.append(f"- ... {len(code['functions']) - 30} more functions: response_format=json")
        if code["package_functions"] is not None:
            md.append(f"- the ingested packages describe {code['package_functions']} function(s): te2000_schema_search finds them with their parameters")
        handlers = [r for r in code["code_behind"] if r["use"] != "Controls.get"]
        if code["code_behind"]:
            md.append(f"- code-behind names {len({r['control'] for r in code['code_behind']})} control(s): {len(handlers)} handler(s), "
                      f"{len(code['code_behind']) - len(handlers)} Controls.get; {sum(1 for r in code['code_behind'] if not r['found'])} on no page")
        md.append("- internal symbols (%i%): " + (", ".join(f"{s['name']}: {s['type']}" for s in code["internal_symbols"][:20]) or "none"))
    sy = ctx.get("symbols")
    if sy is not None:
        md += ["", f"### PLC / server symbols bound ({sy['distinct']} distinct" + (f", filter '{sy['filter']}'" if sy["filter"] else "") + ")"]
        if sy["groups"]:
            md.append("- groups: " + ", ".join(f"{k} ({v})" for k, v in sy["groups"].items()))
        md += [f"- `{s['expression']}` x{s['uses']} ({', '.join(s['files'][:3])}{' ...' if len(s['files']) > 3 else ''})" for s in sy["list"][:LINES]]
        if len(sy["list"]) > LINES:
            md.append(f"- ... {len(sy['list']) - LINES} more: narrow with symbol_filter, or response_format=json")
    i = ctx.get("ids")
    if i is not None:
        md += ["", f"### Ids ({i['total']})"]
        md.append("- prefixes: " + (", ".join(f"{k} ({v})" for k, v in i["prefixes"].items()) or "none"))
        if i["duplicates"]:
            md.append("- used more than once: " + ", ".join(f"{k} ({', '.join(v[:3])})" for k, v in list(i["duplicates"].items())[:12]))
        if i["without_prefix"]:
            md.append(f"- without a prefix: {', '.join(i['without_prefix'][:20])}")
    if ctx["notes"]:
        md += ["", "### Notes"] + [f"- {n}" for n in ctx["notes"]]
    return "\n".join(md)
