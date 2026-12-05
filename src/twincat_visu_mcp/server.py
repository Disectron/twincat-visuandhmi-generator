"""MCP server: TwinCAT visualisation tooling (TE2000 now; TF1800 later). stdio transport.

Never print to stdout - it carries the protocol. Diagnostics go to stderr.

Tools (all prefixed te2000_):
  schema_status   which Beckhoff packages are ingested
  schema_get      attributes / events / functions of one control (source: Beckhoff's Description.json)
  schema_search   find controls, attributes or value types by keyword
  type_get        JSON shape of a value type (BoxShadowList, Color, Padding, TriggerList, ...)
  scan_project    pages, ids, regions, TE2000 version of a project
  lint_files      schema-driven check of existing pages
  build_page      spec -> page, validated against the schema; preview by default
  binding_manifest  every binding expression in the given pages
  lessons_list / lessons_add_pending   mistake log (never changes a rule by itself)

Version history
  0.1  2026-10-18  First version: L1-L11 linter, four-control generator, corpus manifest.
  0.2  2026-12-05  Schema-first rebuild for TE2000 1.14: control knowledge comes from Beckhoff's packages.
                   Works with MCP Python SDK 1.x and 2.x (2.x renamed FastMCP to MCPServer).
                   Removed: te2000_generate_page, te2000_registry_list, te2000_corpus_scan, te2000_corpus_query
                   (the corpus index returns in a later version as example search).
"""

from __future__ import annotations

import functools
import json
from typing import Any, Literal, Optional

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

try:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.exceptions import ToolError
except ModuleNotFoundError:  # MCP Python SDK 2.x renamed FastMCP to MCPServer
    from mcp.server.mcpserver import MCPServer as FastMCP
    from mcp.server.mcpserver.exceptions import ToolError

from .common import lessons as lessons_store
from .common.fsio import atomic_write_text
from .common.registry import load_house, packaged_text, prefix_for
from .config import AccessError, resolve_in_roots
from .te2000 import build as builder
from .te2000 import manifest
from .te2000.lint import collect_files, lint_file
from .te2000.page import parse_file
from .te2000.project import collect_ids, find_project_files, registered_files, scan_project
from .te2000.schema import FRAMEWORK_PREFIX, SchemaDB

mcp = FastMCP("twincat_visu_mcp")

Fmt = Literal["markdown", "json"]


def _ann(title: str, read_only: bool = True, idempotent: bool = True) -> ToolAnnotations:
    return ToolAnnotations(title=title, readOnlyHint=read_only, destructiveHint=False, idempotentHint=idempotent, openWorldHint=False)


def _wrap(fn):
    @functools.wraps(fn)
    def inner(*a, **k):
        try:
            return fn(*a, **k)
        except (AccessError, builder.SpecError, ValueError, FileNotFoundError, NotADirectoryError) as e:
            raise ToolError(str(e)) from None
    return inner


def _out(data: Any, fmt: Fmt, md: str) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) if fmt == "json" else md


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    response_format: Fmt = Field("markdown", description="'markdown' (readable) or 'json' (structured).")


# ------------------------------------------------------------------------------------------------ schema

class NoArgs(_In):
    pass


@mcp.tool(name="te2000_schema_status", annotations=_ann("Schema status"))
@_wrap
def te2000_schema_status(params: NoArgs) -> str:
    """Show which Beckhoff HMI packages (name, version, control count) have been ingested as the control schema. If nothing is ingested, says how to do it. Read-only."""
    db = SchemaDB.require()
    s = db.summary()
    md = [f"**{s['controls']} controls, {s['attributes']} attributes, {s['value_types']} value types** (ingested {s['generated']})"]
    md += [f"- {p['name']}: {p['controls']} controls, version {', '.join(p['versions'])}" for p in s["packages"]]
    return _out(s, params.response_format, "\n".join(md))


class SchemaGetIn(_In):
    control: str = Field(..., min_length=2, max_length=200, description="Control type, short or full: 'TcHmiButton' or 'TcHmi.Controls.Beckhoff.TcHmiButton'.")
    name_filter: str = Field("", max_length=60, description="Only attributes whose name contains this text, e.g. 'color' or 'font'.")
    include_inherited: bool = Field(True, description="Include attributes inherited from base controls (position, size, colours, border, shadow...).")


@mcp.tool(name="te2000_schema_get", annotations=_ann("Control definition"))
@_wrap
def te2000_schema_get(params: SchemaGetIn) -> str:
    """Return the definition of one TE2000 control from Beckhoff's own package: every attribute (exact data-tchmi-* name, value type, default, bindable), its events and functions, and its base chain. Call this before using a control in te2000_build_page. Read-only."""
    db = SchemaDB.require()
    full = db.resolve_control(params.control)
    c = db.controls[full]
    attrs = db.attributes(full)
    rows = []
    for n, a in attrs.items():
        if not params.include_inherited and a["definedIn"] != full:
            continue
        if params.name_filter and params.name_filter.lower() not in n:
            continue
        rows.append({"attribute": n, "type": a["type"], "default": a.get("default"), "bindable": a["bindable"],
                     "read_only": a["readOnly"], "defined_in": a["definedIn"], "stored_as": "json script block" if db.is_complex(a["type"]) else "attribute text",
                     "description": a.get("description", "")})
    data = {"control": full, "version": c["version"], "package": c["package"], "description": c["description"],
            "base_chain": db.base_chain(full), "is_container": "TcHmi.Controls.System.TcHmiContainerControl" in db.base_chain(full),
            "attributes": rows, "events": db.events(full), "functions": [f["name"] for f in db.functions(full)]}
    md = [f"## {full} ({c['version']})", c["description"], f"Base chain: {' > '.join(db.base_chain(full))}",
          f"Container: {'yes' if data['is_container'] else 'no'}", "",
          "| Attribute | Type | Default | Bindable | Stored as |", "|---|---|---|---|---|"]
    md += [f"| `{r['attribute']}` | {r['type'].rsplit('/', 1)[-1]} | `{json.dumps(r['default'])[:40]}` | {'yes' if r['bindable'] else 'no'}"
           f"{' (read-only)' if r['read_only'] else ''} | {r['stored_as']} |" for r in rows]
    md += ["", "Events: " + ", ".join(data["events"]), "Functions: " + (", ".join(data["functions"]) or "none")]
    return _out(data, params.response_format, "\n".join(md))


class SearchIn(_In):
    query: str = Field(..., min_length=2, max_length=80, description="Keyword, e.g. 'shadow', 'gauge', 'recipe', 'font-weight'.")
    limit: int = Field(40, ge=1, le=200)


@mcp.tool(name="te2000_schema_search", annotations=_ann("Search controls and attributes"))
@_wrap
def te2000_schema_search(params: SearchIn) -> str:
    """Find controls, attributes and value types in the ingested Beckhoff packages by keyword. Use it to discover which control or attribute does a job (e.g. 'shadow', 'gradient', 'event', 'recipe'). Read-only."""
    hits = SchemaDB.require().search(params.query, params.limit)
    md = [f"**{len(hits)} hit(s)** for '{params.query}'"]
    for h in hits:
        if h["kind"] == "control":
            md.append(f"- control `{h['control']}` - {h['description']}")
        elif h["kind"] == "attribute":
            md.append(f"- attribute `{h['attribute']}` on {h['control'].rsplit('.', 1)[-1]} ({h['type'].rsplit('/', 1)[-1]})")
        else:
            md.append(f"- type `{h['type']}`")
    return _out(hits, params.response_format, "\n".join(md))


class TypeIn(_In):
    type: str = Field(..., min_length=2, max_length=200, description="Value type: 'BoxShadowList', 'Color', 'Padding' or the full 'tchmi:framework#/definitions/...' reference.")


@mcp.tool(name="te2000_type_get", annotations=_ann("Value type shape"))
@_wrap
def te2000_type_get(params: TypeIn) -> str:
    """Return the JSON Schema of a TE2000 value type (what a colour, gradient, padding, border radius, box shadow or trigger list must look like), as shipped by Beckhoff. Note: the Designer itself writes null for unset members and may omit members the schema marks required. Read-only."""
    db = SchemaDB.require()
    ref = params.type if ":" in params.type or params.type.startswith("#") else FRAMEWORK_PREFIX + params.type
    schema, known = db.type_schema(ref)
    if not known:
        near = [t for t in db.types if params.type.lower() in t.lower()][:15]
        raise ValueError(f"Type '{params.type}' is not in the ingested schema." + (f" Similar: {', '.join(near)}" if near else ""))
    data = {"type": ref, "kinds": sorted(db.kinds(ref)), "schema": schema}
    return _out(data, params.response_format, f"## {ref}\nJSON kinds: {', '.join(data['kinds'])}\n\n```json\n{json.dumps(schema, indent=2)[:12000]}\n```")


# ----------------------------------------------------------------------------------------------- project

class ScanIn(_In):
    root: str = Field(..., description="TE2000 project folder (inside TWINCAT_VISU_ROOTS).")
    include_ids: bool = Field(False, description="Also return the full list of control ids (can be long).")


@mcp.tool(name="te2000_scan_project", annotations=_ann("Scan TE2000 project"))
@_wrap
def te2000_scan_project(params: ScanIn) -> str:
    """Scan a TE2000 project: TE2000 version and package versions (from the .hmiproj and packages.config), whether the ingested control schema matches those package versions, every page with its size, every TcHmiRegion with size and target content, pages missing from the project file, and ids used more than once. Run this before building or checking a page. Read-only."""
    root = resolve_in_roots(params.root)
    if not root.is_dir():
        raise ValueError(f"'{root}' is not a folder.")
    r = scan_project(root)
    if not params.include_ids:
        r.pop("all_ids")
    db = SchemaDB.load()
    r["schema_vs_project"] = db.compare_with_project(r["version"]["packages"]) if db and r["version"]["packages"] else []
    for row in r["schema_vs_project"]:
        if row["project"] is not None and not row["match"]:
            r["notes"].append(f"Ingested {row['package']} is {row['ingested']} but the project uses {row['project']}: "
                              f"run schema-ingest again on this project's Packages folder.")
    md = [f"**{r['files']} page file(s)** in `{r['root']}`", f"TE2000 version: {r['version']['te2000']}; project file: {r['project_files'] or 'none'}"]
    md += [f"- schema {row['package']}: ingested {row['ingested']}, project {row['project'] or 'not listed'}"
           f" ({'match' if row['match'] else 'DIFFERENT' if row['project'] else 'not used by this project'})" for row in r["schema_vs_project"]]
    for g in r["regions"]:
        size = (f"{g['width']:g}{g['width_unit']} x {g['height']:g}{g['height_unit']}" if g["width"] and g["height"]
                else f"sized by anchors {g['anchors']}")
        md.append(f"- region `{g['id']}` in {g['file']}: {size}, shows {g['target_content'] or 'no fixed content'}")
    md += [f"- DUPLICATE id `{k}` in {v}" for k, v in r["duplicate_ids"].items()]
    md += [f"- note: {n}" for n in r["notes"]]
    return _out(r, params.response_format, "\n".join(md))


class LintIn(_In):
    paths: list[str] = Field(..., min_length=1, max_length=200,
                             description="Files or folders (inside TWINCAT_VISU_ROOTS). Folders are searched for .view/.content/.usercontrol/.partial; Server/ is skipped.")
    expected_width: Optional[int] = Field(None, ge=1, le=20000, description="Pixel width of the region .content pages are shown in (optional size check).")
    expected_height: Optional[int] = Field(None, ge=1, le=20000, description="Pixel height of that region.")
    min_level: Literal["ERROR", "WARN", "INFO"] = Field("WARN", description="Lowest severity to list.")


@mcp.tool(name="te2000_lint_files", annotations=_ann("Check TE2000 pages"))
@_wrap
def te2000_lint_files(params: LintIn) -> str:
    """Check TE2000 pages against the ingested Beckhoff control schema: unknown attributes, values that do not fit the attribute's type, broken JSON blocks, malformed bindings, duplicate ids, wrong root type. ERROR = the framework rejects or ignores it; WARN = suspicious or not checkable. Read-only."""
    db = SchemaDB.load()
    house = load_house("te2000")
    files = collect_files([resolve_in_roots(p) for p in params.paths])
    size = (params.expected_width, params.expected_height) if params.expected_width and params.expected_height else None
    ids: dict[str, str] = {}
    findings = []
    for f in files:
        findings += lint_file(f, db, ids, prefix_for(f.name, house), size, tuple(house.get("unprefixed_ids", [])))
    order = {"ERROR": 0, "WARN": 1, "INFO": 2}
    counts = {lv: sum(f.level == lv for f in findings) for lv in order}
    shown = [f for f in findings if order[f.level] <= order[params.min_level]]
    data = {"files": len(files), "ids": len(ids), "schema": db.summary() if db else None, "counts": counts,
            "findings": [f.dict() for f in shown]}
    md = [f"**{len(files)} file(s), {len(ids)} ids: {counts['ERROR']} error(s), {counts['WARN']} warning(s), {counts['INFO']} info**"]
    md += [f"- `{f.level}` {f.file}:{f.line} [{f.rule}] {f.control}: {f.message}" for f in shown[:400]] or ["Nothing at this level."]
    return _out(data, params.response_format, "\n".join(md))


# ------------------------------------------------------------------------------------------------- build

class ControlSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(..., description="Control type, short or full, e.g. 'TcHmiButton'. Must be in the ingested schema.")
    id: str = Field(..., description="Unique in the whole project.")
    props: dict[str, Any] = Field(default_factory=dict, description="Property -> value. Key: 'text', 'Text' or 'data-tchmi-text'. Scalars become attribute text, objects/arrays JSON blocks, binding expressions stay text.")
    children: list["ControlSpec"] = Field(default_factory=list, description="Child controls; only for containers (TcHmiContainer, TcHmiGrid).")
    html: Optional[str] = Field(None, description="Free HTML; only for TcHmiHtmlHost.")


class RootSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Optional[str] = Field(None, description="Root id; default is the file name without extension.")
    props: dict[str, Any] = Field(default_factory=dict, description="Root properties, e.g. width, height, background-color.")


class PageSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(..., description="e.g. Alarms.content, Desktop.view, Valve.usercontrol")
    root: RootSpec = Field(default_factory=RootSpec)
    controls: list[ControlSpec] = Field(default_factory=list, max_length=2000)


class BuildIn(_In):
    project_root: str = Field(..., description="TE2000 project folder (inside TWINCAT_VISU_ROOTS).")
    relative_dir: str = Field("", description="Sub-folder of the project to write into, where the project keeps its pages (see te2000_scan_project).")
    spec: PageSpec
    expected_width: Optional[int] = Field(None, ge=1, le=20000, description="Pixel width of the region this .content is shown in (optional size check).")
    expected_height: Optional[int] = Field(None, ge=1, le=20000)
    write: bool = Field(False, description="False = preview only (default). True = write the file.")
    overwrite: bool = Field(False, description="Allow replacing an existing file. A .bak copy is kept.")


@mcp.tool(name="te2000_build_page", annotations=_ann("Build TE2000 page", read_only=False))
@_wrap
def te2000_build_page(params: BuildIn) -> str:
    """Build a .content / .view / .usercontrol from a spec. Every control and property is checked against Beckhoff's control schema (unknown property, wrong value type, non-container with children are rejected, all problems listed at once), then the file is written in the Designer's format. Preview by default (write=false); never overwrites without overwrite=true. Returns the markup and the binding manifest."""
    root = resolve_in_roots(params.project_root)
    if not root.is_dir():
        raise ValueError(f"'{root}' is not a folder.")
    db = SchemaDB.require()
    house = load_house("te2000")
    spec = params.spec.model_dump(exclude_none=True)
    target = resolve_in_roots(root / params.relative_dir / spec["file_name"])
    size = (params.expected_width, params.expected_height) if params.expected_width and params.expected_height else None
    res = builder.build(spec, db, collect_ids(root, exclude=target), size, prefix_for(spec["file_name"], house))
    errs = [f.dict() for f in res["errors"]]
    written = None
    if params.write:
        if errs:
            raise ValueError("Not written - the built page has errors: " + "; ".join(f"[{e['rule']}] {e['control']}: {e['message']}" for e in errs))
        if target.exists():
            if not params.overwrite:
                raise ValueError(f"{target.name} already exists. Re-run with overwrite=true (a .bak copy is kept).")
            atomic_write_text(target.with_suffix(target.suffix + ".bak"), target.read_text(encoding="utf-8-sig"))
        atomic_write_text(target, res["text"])
        written = str(target)
    notes = [f.dict() for f in res["findings"] if f.level != "ERROR"]
    next_step = None
    if written:
        pf = find_project_files(root)
        listed = registered_files(pf[0].read_text(encoding="utf-8-sig", errors="replace")) if pf else set()
        try:
            rel = target.relative_to(pf[0].parent.resolve()).as_posix().lower() if pf else None
        except ValueError:
            rel = None
        if not pf or rel not in listed:
            next_step = (f"{target.name} is not listed in the project file yet. In the TE2000 Solution Explorer: right-click the "
                         f"folder > Add > Existing Item > {target.name}. Until then the page is not part of the HMI.")
    data = {"written": written, "file": spec["file_name"], "errors": errs, "notes": notes, "bindings": res["bindings"],
            "next_step": next_step, "text": res["text"]}
    md = [f"**Written:** `{written}`" if written else "**Preview only** (write=false)", f"{len(errs)} error(s), {len(notes)} note(s)"]
    if next_step:
        md.append(f"**Next step:** {next_step}")
    md += [f"- ERROR [{e['rule']}] {e['control']}: {e['message']}" for e in errs]
    md += [f"- {n['level']} [{n['rule']}] {n['control']}: {n['message']}" for n in notes]
    if res["bindings"]:
        md += ["", "Bindings in this page:"] + [f"- `{b['control']}`.{b['attribute']} <- {b['kind']} `{b['expression']}`" for b in res["bindings"]]
    md += ["", "```html", res["text"], "```"]
    return _out(data, params.response_format, "\n".join(md))


class ManIn(_In):
    paths: list[str] = Field(..., min_length=1, max_length=200, description="Files or folders inside TWINCAT_VISU_ROOTS.")


@mcp.tool(name="te2000_binding_manifest", annotations=_ann("Binding manifest"))
@_wrap
def te2000_binding_manifest(params: ManIn) -> str:
    """List every binding expression in the given pages (attributes and JSON blocks such as triggers): control, attribute, kind (server symbol, control property, localisation, function, ...) and expression. Read-only."""
    rows = []
    for f in collect_files([resolve_in_roots(p) for p in params.paths]):
        for r in manifest.extract(parse_file(f)):
            rows.append({"file": f.name, **r})
    md = [f"**{len(rows)} binding(s)**"] + [f"- {r['file']}:{r['line']} `{r['control']}`.{r['attribute']} [{r['kind']}] `{r['expression']}`" for r in rows[:500]]
    return _out({"count": len(rows), "bindings": rows}, params.response_format, "\n".join(md))


# ----------------------------------------------------------------------------------------------- lessons

class LList(_In):
    status: Optional[Literal["pending", "promoted", "suspected", "rejected"]] = None


@mcp.tool(name="te2000_lessons_list", annotations=_ann("List lessons"))
@_wrap
def te2000_lessons_list(params: LList) -> str:
    """List TE2000 lessons (mistakes and what works). 'promoted' lessons hold; 'rejected' ones were disproved by Beckhoff's packages or Designer-written files and are kept for the record. Read-only."""
    ls = lessons_store.list_lessons("te2000", params.status)
    md = [f"- **{x['id']}** [{x['status']}/{x['evidence']}] {x['title']}"
          + (f"\n  note: {x['note_2026_12_05']}" if x.get("note_2026_12_05") else f"\n  wrong: {x['wrong']}\n  right: {x['right']}") for x in ls]
    return _out(ls, params.response_format, "\n".join(md))


class LAdd(_In):
    title: str = Field(..., min_length=8, max_length=200)
    wrong: str = Field(..., min_length=1, max_length=1000, description="What was done (the mistake).")
    right: str = Field(..., min_length=1, max_length=1000, description="What works.")
    evidence: Literal["VERIFIED", "INFERRED"] = Field(..., description="VERIFIED only if a page loaded in the Designer or a real Designer error shows it.")
    source: str = Field(..., min_length=3, max_length=300, description="The file / error text it came from.")


@mcp.tool(name="te2000_lessons_add_pending", annotations=_ann("Log a pending lesson", read_only=False, idempotent=False))
@_wrap
def te2000_lessons_add_pending(params: LAdd) -> str:
    """Log a mistake as a PENDING lesson. It never changes any rule: a human promotes or rejects it with the CLI ('twincat-visu-mcp lesson-promote <id>'). Duplicate titles are rejected."""
    x = lessons_store.add_pending("te2000", params.title, params.wrong, params.right, params.evidence, params.source)
    return _out(x, params.response_format, f"Logged **{x['id']}** as pending. Promote with: `twincat-visu-mcp lesson-promote {x['id']}`")


# --------------------------------------------------------------------------------------------- resources

@mcp.resource("visu://te2000/rules")
def res_rules() -> str:
    """TE2000 authoring rules (v2, TE2000 1.14)."""
    return packaged_text("te2000", "rules.md")


@mcp.resource("visu://te2000/palette")
def res_palette() -> str:
    """House colour palette."""
    return json.dumps(load_house("te2000")["palette"], indent=2)


@mcp.resource("visu://te2000/lessons")
def res_lessons() -> str:
    """Lessons that hold."""
    return json.dumps(lessons_store.list_lessons("te2000", "promoted"), indent=2)


def run() -> None:
    mcp.run(transport="stdio")
