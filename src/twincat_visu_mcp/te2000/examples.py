"""Example library: search real, Designer-written pages and turn a hit into a spec.

Sources
  beckhoff-te2000-client-samples   built in. Pages copied unchanged from Beckhoff's TE2000_Client_Samples
                                   repository (Zero-Clause BSD: free to copy and change).
  <folder name>                    every folder listed in TWINCAT_VISU_EXAMPLES (os.pathsep separated):
                                   your own projects, or a corpus downloaded with tools/corpus.

Pages are read from disk when asked for; nothing is copied into the server's data dir. For each hit the
nearest licence file between the page and its source folder is reported. No licence file means: look, do
not copy.

  Library().status()                                   what is available
  Library().find(control=, attribute=, text=)          controls matching all given filters
  Library().get(source, file, control_id=, ...)        markup + spec of a page or of one control in it

Version history
  1.0  2026-12-05  First version (replaces the corpus index of 0.1).
"""

from __future__ import annotations

import os
import re
from importlib import resources
from pathlib import Path
from typing import Any, Optional

from .lint import SKIP_DIRS
from .page import Control, Page, emit, parse_file
from .schema import SchemaDB
from .spec import control_to_spec, prefix_ids, rebuild_check
from .usercontrol import to_spec_parameters

ENV_EXAMPLES = "TWINCAT_VISU_EXAMPLES"
BUILTIN = "beckhoff-te2000-client-samples"
PAGE_EXT = (".content", ".view", ".usercontrol")
MAX_FILE_BYTES = 2_000_000
MAX_FILES_PER_SOURCE = 20_000
LICENCE_NAMES = ("license", "license.txt", "license.md", "licence", "licence.txt", "licence.md", "copying", "unlicense")
LICENCE_MARKS = (  # first match wins
    ("zero-clause bsd", "0BSD"), ("bsd zero clause", "0BSD"), ("permission to use, copy, modify, and/or distribute", "0BSD / ISC style"),
    ("mit license", "MIT"), ("permission is hereby granted, free of charge", "MIT"), ("apache license", "Apache-2.0"),
    ("gnu lesser general public", "LGPL"), ("gnu affero general public", "AGPL"), ("gnu general public", "GPL"),
    ("mozilla public license", "MPL-2.0"), ("this is free and unencumbered software released into the public domain", "Unlicense"),
    ("redistribution and use in source and binary forms", "BSD"), ("creative commons", "Creative Commons"),
)
COPY_OK = {"0BSD", "0BSD / ISC style", "MIT", "Unlicense", "BSD", "Apache-2.0"}


def builtin_root() -> Path:
    return Path(str(resources.files("twincat_visu_mcp.te2000").joinpath("data").joinpath("examples").joinpath(BUILTIN)))


def source_roots() -> dict[str, Path]:
    """Source name -> folder. The built-in source first, then TWINCAT_VISU_EXAMPLES folders that exist."""
    out: dict[str, Path] = {}
    b = builtin_root()
    if b.is_dir():
        out[BUILTIN] = b
    for raw in os.environ.get(ENV_EXAMPLES, "").split(os.pathsep):
        if not raw.strip():
            continue
        p = Path(raw.strip()).expanduser()
        if not p.is_dir():
            continue
        name, n = p.name or "examples", 2
        while name in out:
            name, n = f"{p.name}-{n}", n + 1
        out[name] = p.resolve()
    return out


def missing_folders() -> list[str]:
    """Folders named in TWINCAT_VISU_EXAMPLES that do not exist (reported by status)."""
    return [raw.strip() for raw in os.environ.get(ENV_EXAMPLES, "").split(os.pathsep)
            if raw.strip() and not Path(raw.strip()).expanduser().is_dir()]


def classify_licence(text: str) -> str:
    low = " ".join(text.lower().split())
    for mark, name in LICENCE_MARKS:
        if mark in low:
            return name
    return "unrecognised licence text"


def _page_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for cur, dirs, files in os.walk(root):
        # dot-folders are never part of a project's pages (.git, .vs, and the download's own .work folder)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for f in sorted(files):
            if f.lower().endswith(PAGE_EXT):
                out.append(Path(cur) / f)
                if len(out) >= MAX_FILES_PER_SOURCE:
                    return out
    return out


def _excerpt(v: str, needle: str = "", width: int = 160) -> str:
    v = " ".join(v.split())
    if len(v) <= width:
        return v
    i = v.lower().find(needle.lower()) if needle else -1
    start = max(0, i - width // 3) if i > 0 else 0
    return ("..." if start else "") + v[start:start + width] + "..."


class Library:
    """Read-only view of the example sources. Parsed pages are cached per (path, mtime, size)."""

    def __init__(self, roots: Optional[dict[str, Path]] = None):
        self.roots = roots if roots is not None else source_roots()
        self._files: dict[str, list[Path]] = {}
        self._pages: dict[Path, tuple[tuple[int, int], Page]] = {}
        self._licence: dict[Path, dict[str, Any]] = {}

    # -- access
    def files(self, source: str) -> list[Path]:
        if source not in self.roots:
            raise ValueError(f"Example source '{source}' is not known. Available: {', '.join(self.roots) or 'none'}.")
        if source not in self._files:
            self._files[source] = _page_files(self.roots[source])
        return self._files[source]

    def page(self, f: Path) -> Optional[Page]:
        try:
            st = f.stat()
        except OSError:
            return None
        if st.st_size > MAX_FILE_BYTES:
            return None
        key = (st.st_mtime_ns, st.st_size)
        hit = self._pages.get(f)
        if hit is None or hit[0] != key:
            self._pages[f] = (key, parse_file(f))
        return self._pages[f][1]

    def resolve(self, source: str, file: str) -> Path:
        """Path of `file` inside the source; refuses anything that leaves the source folder."""
        root = self.roots.get(source)
        if root is None:
            raise ValueError(f"Example source '{source}' is not known. Available: {', '.join(self.roots) or 'none'}.")
        p = (root / file).resolve()
        if root.resolve() not in p.parents:
            raise ValueError(f"'{file}' is outside the example source '{source}'.")
        if not p.is_file():
            near = [x.relative_to(root).as_posix() for x in self.files(source) if x.name.lower() == Path(file).name.lower()][:5]
            raise ValueError(f"'{file}' was not found in '{source}'." + (f" Did you mean: {', '.join(near)}?" if near else ""))
        return p

    def licence(self, source: str, f: Path) -> dict[str, Any]:
        """Nearest licence file from the page's folder up to the source folder."""
        root = self.roots[source].resolve()
        cur = f.resolve().parent
        chain = []
        while True:
            chain.append(cur)
            if cur == root or root not in cur.parents:
                break
            cur = cur.parent
        if chain[0] in self._licence:      # cached per page folder: a nearer licence must not be skipped
            return self._licence[chain[0]]
        found: dict[str, Any] = {"name": None, "file": None, "copy_allowed": False,
                                 "note": "no licence file found: use it as a reference, do not copy it"}
        for d in chain:
            try:
                names = {x.name.lower(): x for x in d.iterdir() if x.is_file()}
            except OSError:
                continue
            lf = next((names[n] for n in LICENCE_NAMES if n in names), None)
            if lf is not None:
                name = classify_licence(lf.read_text(encoding="utf-8-sig", errors="replace")[:4000])
                found = {"name": name, "file": lf.relative_to(root).as_posix(), "copy_allowed": name in COPY_OK,
                         "note": ("copying and changing is allowed" + ("; keep the licence notice with what you copy" if name != "0BSD" and name != "Unlicense" else "")
                                  if name in COPY_OK else "read the licence before copying anything")}
                break
        self._licence[chain[0]] = found
        return found

    # -- queries
    def status(self, db: Optional[SchemaDB] = None) -> dict[str, Any]:
        sources = []
        for name, root in self.roots.items():
            files = self.files(name)
            types: dict[str, int] = {}
            unknown: set[str] = set()
            controls = 0
            for f in files:
                p = self.page(f)
                for c in (p.controls() if p else []):
                    controls += 1
                    types[c.stype] = types.get(c.stype, 0) + 1
                    if db is not None and not db.has_control(c.type):
                        unknown.add(c.type)
            sources.append({"source": name, "folder": str(root), "built_in": name == BUILTIN, "pages": len(files), "controls": controls,
                            "control_types": dict(sorted(types.items(), key=lambda kv: -kv[1])),
                            "types_not_in_schema": sorted(unknown)})
        return {"sources": sources, "missing_folders": missing_folders(), "env": ENV_EXAMPLES}

    def find(self, control: str = "", attribute: str = "", text: str = "", source: str = "", limit: int = 20,
             db: Optional[SchemaDB] = None) -> dict[str, Any]:
        """Controls that match every given filter.
        control    type name, short or full, case-insensitive ('TcHmiEventGrid'); a part of the name is enough
                   when no type matches exactly
        attribute  attribute the control sets, with or without 'data-tchmi-' ('box-shadow')
        text       text that occurs in an attribute value, a JSON block or the free HTML of the control"""
        if not (control or attribute or text):
            raise ValueError("Give at least one of: control, attribute, text.")
        names = [source] if source else list(self.roots)
        if source and source not in self.roots:
            raise ValueError(f"Example source '{source}' is not known. Available: {', '.join(self.roots) or 'none'}.")
        want_attr = attribute.strip().lower()
        if want_attr and not want_attr.startswith("data-tchmi-"):
            want_attr = "data-tchmi-" + want_attr
        want_text = text.lower()
        want_type = control.strip().lower()

        def scan(exact: bool) -> list[dict[str, Any]]:
            hits: list[dict[str, Any]] = []
            for name in names:
                root = self.roots[name]
                for f in self.files(name):
                    p = self.page(f)
                    if p is None:
                        continue
                    for c in p.controls():
                        if want_type:
                            st, ft = c.stype.lower(), c.type.lower()
                            if not ((want_type in (st, ft)) if exact else (want_type in ft)):
                                continue
                        why: list[str] = []
                        if want_attr:
                            if want_attr in c.attrs:
                                why.append(f'{want_attr}="{_excerpt(c.attrs[want_attr])}"')
                            else:
                                s = c.script(want_attr)
                                if s is None:
                                    continue
                                why.append(f"{want_attr} = {_excerpt(s.raw)}")
                        if want_text:
                            m = next((f'{k}="{_excerpt(v, text)}"' for k, v in c.attrs.items() if want_text in v.lower()), None)
                            if m is None:
                                m = next((f"{s.target} = {_excerpt(s.raw, text)}" for s in c.scripts if want_text in s.raw.lower()), None)
                            if m is None:
                                m = next((f"html: {_excerpt(r.text, text)}" for r in c.raws if want_text in r.text.lower()), None)
                            if m is None:
                                continue
                            why.append(m)
                        hits.append({"source": name, "file": f.relative_to(root).as_posix(), "control_id": c.id, "type": c.type,
                                     "line": c.line, "children": sum(1 for _ in c.walk()) - 1, "match": why,
                                     "in_schema": (db.has_control(c.type) if db is not None else None), "_path": f})
            return hits

        hits = scan(True)
        fuzzy = False
        if not hits and want_type:
            hits, fuzzy = scan(False), True
        by_source: dict[str, int] = {}
        for h in hits:
            by_source[h["source"]] = by_source.get(h["source"], 0) + 1
        shown = hits[:limit]
        for h in shown:
            h["licence"] = self.licence(h["source"], h.pop("_path"))
        for h in hits[limit:]:
            h.pop("_path", None)
        return {"total": len(hits), "shown": len(shown), "by_source": by_source, "type_matched_by_part_of_name": fuzzy, "hits": shown}

    def get(self, source: str, file: str, db: Optional[SchemaDB], control_id: str = "", id_prefix: str = "",
            file_name: str = "") -> dict[str, Any]:
        """Markup and spec of a page, or of one control (with everything inside it) when control_id is given.
        id_prefix renames every id in the spec ('<prefix>_<id>') and rewrites the references to them.
        file_name names the page the spec is for (whole page only); the root id follows it."""
        f = self.resolve(source, file)
        p = self.page(f)
        if p is None or p.root is None:
            raise ValueError(f"'{file}' holds no TE2000 control or is too large to read.")
        out: dict[str, Any] = {"source": source, "file": f.relative_to(self.roots[source].resolve()).as_posix(),
                               "licence": self.licence(source, f)}
        if control_id:
            c = next((x for x in p.controls() if x.id == control_id), None)
            if c is None:
                ids = [x.id for x in p.controls() if x.id][:40]
                raise ValueError(f"No control with id '{control_id}' in {file}. Ids there: {', '.join(ids)}")
            losses: list[dict[str, Any]] = []
            cs = control_to_spec(c, db, losses)
            spec: dict[str, Any] = {"controls": [cs]}
            out.update({"control_id": control_id, "markup": emit(Page(file, [_detached(c)])), "losses": losses, "rebuild": None,
                        "depends_on": outside_references([cs])})
        else:
            if db is not None:
                r = rebuild_check(p, db, file_name or None)
            else:
                from .spec import page_to_spec
                r = {**page_to_spec(p, None, file_name or None), "rebuild": None}
            spec = r["spec"]
            if file_name and spec["root"].get("id") and not id_prefix:
                spec["root"]["id"] = Path(file_name).stem
            out.update({"control_id": None, "markup": emit(p), "losses": r["losses"], "rebuild": r["rebuild"], "depends_on": []})
            if f.suffix.lower() == ".usercontrol":
                # a user control is two files: its parameters come from the X.usercontrol.json beside it
                params, notes = to_spec_parameters(f.with_name(f.name + ".json"))
                if params:
                    spec["parameters"] = params
                out["losses"] = out["losses"] + [{"control": "-", "what": n, "blocking": False} for n in notes]
        out["renamed"], out["check_by_hand"] = {}, []
        if id_prefix:
            carrier = {"root": spec.get("root") or {}, "controls": spec.get("controls") or []}
            pr = prefix_ids(carrier, id_prefix, root_id=Path(file_name).stem if file_name and not control_id else None)
            spec = {**spec, "controls": pr["spec"]["controls"], **({"root": pr["spec"]["root"]} if "root" in spec else {})}
            out["renamed"], out["check_by_hand"] = pr["renamed"], pr["check"]
            bad = "prefix_ids() renames it"
            out["losses"] = [x for x in out["losses"] if bad not in x["what"]]
        out["spec"] = spec
        return out


def _detached(c: Control) -> Control:
    """Shallow copy of a control without its parent, so that it can be emitted as a page of its own."""
    return Control(dict(c.attrs), c.line, list(c.items), None)


_ID_REF = re.compile(r"%ctrl%\s*([A-Za-z_][\w.\-]*)")


def outside_references(spec_controls: list[dict[str, Any]]) -> list[str]:
    """Ids that the given controls bind to (%ctrl%Id::...) but that are not among them: when a single
    control is lifted out of a page, these are the controls it still depends on."""
    own: set[str] = set()
    refs: set[str] = set()

    def strings(v: Any):
        if isinstance(v, str):
            yield v
        elif isinstance(v, dict):
            for x in v.values():
                yield from strings(x)
        elif isinstance(v, list):
            for x in v:
                yield from strings(x)

    def walk(cs: list[dict[str, Any]]) -> None:
        for c in cs:
            if c.get("id"):
                own.add(c["id"])
            for s in strings(c.get("props") or {}):
                refs.update(_ID_REF.findall(s))
            walk(c.get("children") or [])
    walk(spec_controls)
    return sorted(refs - own)
