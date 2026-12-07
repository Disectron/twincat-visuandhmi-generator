"""MCP server: TwinCAT visualisation tooling (TE2000: build and check; TF1800: read only). stdio transport.

Never print to stdout - it carries the protocol. Diagnostics go to stderr.

Tools prefixed te2000_ (HMI, TE2000 1.14):
  schema_ingest   read Beckhoff's packages into the control schema (once per PC, again after a TE2000 update)
  schema_status   which Beckhoff packages are ingested
  schema_get      attributes / events / functions of one control (source: Beckhoff's Description.json)
  schema_search   find controls, attributes or value types by keyword
  type_get        JSON shape of a value type (BoxShadowList, Color, Padding, TriggerList, ...)
  scan_project    pages, ids, regions, TE2000 version of a project
  lint_files      schema-driven check of existing pages
  build_page      spec -> page, validated against the schema; preview by default
  apply_bundle    the engine: one bundle -> every HMI file it needs (.content, .view, .usercontrol,
                  .usercontrol.json, project-file entries), checked together, written all or nothing
  binding_manifest  every binding expression in the given pages
  examples_status / find_examples / example_get   search real Designer-written pages, get one as a spec
  pattern_list / pattern_get / pattern_save       named reusable pieces (Beckhoff, house, user)
  design_check    house design rules (touch size, font size, contrast, ...) with three profiles
  house_theme     the house palette as a theme section for a bundle
  lessons_list / lessons_add_pending   mistake log (never changes a rule by itself)
Tools prefixed tf1800_ (PLC HMI, .TcVIS files, read-only):
  scan_files / find_elements / diff_files   read, search, compare; members named from the member map
  member_map / probe_sheet / probe_check    which member id is which property, and how to prove it

Version history
  0.1  2026-10-18  First version: L1-L11 linter, four-control generator, corpus manifest.
  0.2  2026-12-05  Schema-first rebuild for TE2000 1.14: control knowledge comes from Beckhoff's packages.
                   Works with MCP Python SDK 1.x and 2.x (2.x renamed FastMCP to MCPServer).
                   Removed: te2000_generate_page, te2000_registry_list, te2000_corpus_scan, te2000_corpus_query
                   (the corpus index returns in a later version as example search).
  0.3  2026-12-05  Engine (te2000_apply_bundle), example search, pattern library, design check.
                   te2000_build_page writes the .usercontrol.json beside a user control.
                   First TF1800 tools: read, search and diff .TcVIS files (no writing).
  0.4  2026-12-05  TF1800 member map: member id = CRC-32 of the property path. Scan and diff name the members
                   they know; tf1800_member_map, tf1800_probe_sheet, tf1800_probe_check added.
       2026-12-05  te2000_apply_bundle takes localization, code_behind, theme and controls (formats.py);
                   te2000_house_theme returns the house palette as a theme section.
       2026-12-06  No folder restriction unless TWINCAT_VISU_ROOTS is set (config.py 1.1).
  0.5  2026-12-06  Adversarial review 2026-12-06, batch 1: te2000_build_page writes only inside the project folder,
                   asks for overwrite before replacing a parameter file too, and copies replaced files (bytes) to
                   the run's backup folder instead of X.bak; te2000_apply_bundle reports the project folder it
                   chose and the backup folder; OSError inside a tool is reported as a tool error.
                   Batch 2: te2000_schema_ingest (a plugin-only install had no way to follow "ingest first");
                   te2000_lint_files says in its headline when no schema was there to check against; any other
                   exception inside a tool is reported with its type instead of a bare "Error executing tool".
                   Batch 3 (D-F8, D-F14, E-F4, E-F7, E-F11): every tool result is held to an output budget
                   (OUTPUT_BUDGET characters) and says what it left out; lint and manifest take offset / limit;
                   tf1800_scan_files reads 10 files by default (was 40); the four tools that replace files or
                   the schema carry destructiveHint; te2000_type_get no longer cuts a schema at 12,000
                   characters without saying so; te2000_apply_bundle lists its INFO lines; the design check
                   and the linter say when no page file was found; te2000_pattern_save checks every section
                   of a bundle and does not replace a pattern a human has verified.
  0.5.2  2026-12-06  End-to-end test on the Windows PC (119 calls): every answer is sent once (SDKs from 1.10 on
                   also sent the text as structured content {"result": "..."}, which a client shows as JSON in
                   JSON and which doubled each answer); te2000_scan_project takes one project per call, like
                   the engine (a solution folder with backup copies gave 27 false duplicate ids); an empty
                   lesson list says so; "already exists" / "already exist".
  0.5.3  2026-12-06  Second end-to-end test (134 calls, 0 failed), its notes: te2000_schema_search gives the total
                   and how to see the rest; the binding manifest shows "uses" in markdown too; te2000_house_theme
                   refuses an invalid theme name instead of returning it with a problem line;
                   te2000_pattern_save says when it replaced an earlier pattern; a path that does not exist is
                   named in this server's words (lint, design check, binding manifest); tf1800_member_map says
                   when nothing matches; te2000_scan_project's refusal names its own parameter 'root';
                   te2000_pattern_get says what id_prefix does not rename in a bundle; the design check's
                   coverage counts texts whose colour comes from the theme or a binding.
  0.5.4  2026-12-06  Engine stability S1-S3: te2000_apply_bundle with register_in_project lists every page in
                   tchmiconfig.json content / userControls / views as the Designer does; schema references reach
                   the Packages folder that is really there (solution level); a file held open by another
                   program is named, with what to do (te2000_build_page too).
  0.5.5  2026-12-06  Engine stability S5: te2000_apply_bundle (plan and apply) checks a trigger's Function actions
                   against the function descriptions of the ingested packages and the project (number of
                   parameters, letter case of the name); te2000_schema_ingest reads the function descriptions and
                   adds a package that holds only functions (add); schema status and ingest show each package's
                   function count.
  0.6.0  2026-12-06  Roadmap R1: te2000_project_context - one call gives an agent what it needs before it builds for
                   an existing project (pages, navigation, user controls with parameters, languages, themes, code,
                   bound symbols, ids), each section on its own if asked. te2000_schema_search finds the functions
                   of the packages, with the parameters a Function action passes.
  0.6.1  2026-12-06  A folder with several project files below it means the one its .sln lists (project.py 2.8):
                   te2000_scan_project, te2000_project_context and te2000_apply_bundle accept TcHmiProject6's
                   solution folder despite its two backup copies of the project.
                   Designer check M3: a bundle's theme goes into the project's active theme by default (formats.py
                   1.6); te2000_house_theme takes into ("active" / "own"), activate only with "own".
                   Designer check A4: te2000_apply_bundle with register_in_project=true also lists a TypeScript
                   code-behind file in "files" of tsconfig.tpl.json and tsconfig.json (engine 1.10); without that,
                   TcXaeShell's build compiled nothing.
"""

from __future__ import annotations

import functools
import inspect
import json
import re
from pathlib import Path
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
from .common.backups import BackupRun
from .common.fsio import atomic_write_text
from .common.registry import load_house, packaged_text, prefix_for
from .common.fsio import atomic_write_json
from .config import AccessError, data_dir, resolve_in_roots
from .te2000 import build as builder
from .te2000 import context as context_mod
from .te2000 import design, engine, manifest
from .te2000 import formats as fm
from .te2000 import patterns as pattern_store
from .te2000 import schema as schema_mod
from .te2000 import usercontrol as uc
from .te2000.examples import Library
from .te2000.lint import SKIP_DIRS, collect_files, lint_file
from .te2000.page import parse_file
from .te2000.project import collect_ids, find_project_files, registered_files, scan_project
from .te2000.schema import FRAMEWORK_PREFIX, SchemaDB
from .tf1800 import members as tf_members
from .tf1800 import tcvis

mcp = FastMCP("twincat_visu_mcp")
# Every tool returns text (markdown or JSON). SDKs from 1.10 on infer structured output from "-> str" and send the
# text a second time as {"result": "<the same text>"}: a client then shows JSON inside JSON, and every answer is
# twice as long (end-to-end test, 2026-12-06). Switched off where the SDK has the switch (1.2-1.9 never send it).
_TOOL_OPTIONS = {"structured_output": False} if "structured_output" in inspect.signature(mcp.tool).parameters else {}

Fmt = Literal["markdown", "json"]


def _ann(title: str, read_only: bool = True, idempotent: bool = True, destructive: bool = False) -> ToolAnnotations:
    """destructive=True for a tool that can replace what is there (project files, a saved pattern, the schema)."""
    return ToolAnnotations(title=title, readOnlyHint=read_only, destructiveHint=destructive, idempotentHint=idempotent, openWorldHint=False)


def _wrap(fn):
    @functools.wraps(fn)
    def inner(*a, **k):
        try:
            return fn(*a, **k)
        except (AccessError, builder.SpecError, engine.BundleError, tcvis.TcVisError, ValueError, OSError) as e:
            raise ToolError(str(e)) from None
        except ToolError:
            raise
        except Exception as e:      # a defect in this server: say what it was instead of a bare "Error executing tool"
            raise ToolError(f"Internal error in {fn.__name__} ({type(e).__name__}: {e}). Nothing more was done; "
                            "report this with the arguments of the call.") from None
    return inner


# Largest tool result in characters. Claude Code refuses or cuts results above about 25,000 tokens; before
# this limit tf1800_scan_files with default arguments returned 343,000 characters and its JSON 1.5 million
# (review D-F8). A result above the budget is shortened and SAYS what it left out.
OUTPUT_BUDGET = 60_000
NARROW = "Narrow the call: fewer paths, a filter, a higher min_level, or offset / limit where the tool has them."


def _dump(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


def _lists(node: Any, path: str = "", depth: int = 0):
    """(path, owner, key) of every list with more than one item, at most five levels down. owner[key] is the list."""
    if isinstance(node, dict):
        items = list(node.items())
    elif isinstance(node, list):
        items = list(enumerate(node))
    else:
        return
    for k, v in items:
        here = f"{path}[{k}]" if isinstance(node, list) else (f"{path}.{k}" if path else str(k))
        if isinstance(v, list) and len(v) > 1:
            yield here, node, k
        if depth < 4 and isinstance(v, (dict, list)):
            yield from _lists(v, here, depth + 1)


def _fit_json(data: Any, budget: int) -> str:
    """JSON text of `data` within the budget. Too long: the largest list is shortened, again and again (never
    cut in the middle of a value), and "truncated" names each shortened list with how many of its items are
    shown."""
    text = _dump(data)
    if len(text) <= budget:
        return text
    import copy
    data = copy.deepcopy(data) if isinstance(data, dict) else {"result": copy.deepcopy(data)}
    cut: dict[str, dict[str, int]] = {}
    for _ in range(40):
        sized = [(len(json.dumps(owner[key], ensure_ascii=False)), path, owner, key) for path, owner, key in _lists(data)
                 if not path.startswith("truncated")]
        if not sized:
            break
        size, path, owner, key = max(sized, key=lambda t: t[0])
        total = cut.get(path, {}).get("total", len(owner[key]))
        n = len(owner[key])
        # room this list may take = the budget less everything else; its items are taken as equally long, and
        # the loop comes back when the first ones were longer than the rest
        as_written = len(_dump(owner[key])) * 1.1            # deeper indentation inside the whole text
        room = budget - (len(text) - as_written) - 600       # 600: the "truncated" note itself
        keep = int(n * room / as_written * 0.95) if room > 0 else n // 2
        keep = max(1, min(keep, n - 1))
        owner[key] = owner[key][:keep]
        cut[path] = {"shown": keep, "total": total}
        data["truncated"] = {"lists": cut, "budget_characters": budget, "hint": NARROW}
        text = _dump(data)
        if len(text) <= budget:
            return text
    return _dump({"truncated": {"lists": cut, "budget_characters": budget, "size_characters": len(text),
                                "hint": "The result does not fit even with its lists shortened. " + NARROW}})


def _fit_markdown(md: str, budget: int) -> str:
    if len(md) <= budget:
        return md
    kept = md[:budget]
    if "\n" in kept:
        kept = kept[:kept.rfind("\n")]
    more = md.count("\n") - kept.count("\n")
    if kept.count("```") % 2:
        kept += "\n```"                       # do not leave a code block open
    return kept + f"\n\n**Output cut at {budget:,} characters: {more} more line(s) not shown.** {NARROW}"


ECHO_LIMIT = 30_000      # a writer leaves the text of what it wrote out of its answer above this many characters


def _out(data: Any, fmt: Fmt, md: str, whole: str = "") -> str:
    """The tool result, held to OUTPUT_BUDGET.

    whole  non-empty for a result that is something to BUILD FROM (a spec, a bundle): shortened, it would build
           a different page, so above the budget the call is refused and this text says how to ask for less.
           (168 of the 2,467 public pages give a spec above the budget.)"""
    if whole:
        size = len(_dump(data)) if fmt == "json" else len(md)
        if size > OUTPUT_BUDGET:
            raise ValueError(f"The result is {size:,} characters, above the output budget of {OUTPUT_BUDGET:,}. It is not shortened: "
                             f"a shortened spec would build a different page. {whole}")
    return _fit_json(data, OUTPUT_BUDGET) if fmt == "json" else _fit_markdown(md, OUTPUT_BUDGET)


def _page(items: list[Any], offset: int, limit: int) -> tuple[list[Any], Optional[str]]:
    """(items[offset:offset+limit], a line that says how to get the rest or None)."""
    part = items[offset:offset + limit]
    rest = len(items) - offset - len(part)
    return part, (f"{rest} more not shown: call again with offset={offset + len(part)}" if rest > 0 else None)


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    response_format: Fmt = Field("markdown", description="'markdown' (readable) or 'json' (structured).")


# ------------------------------------------------------------------------------------------------ schema

class NoArgs(_In):
    pass


def _package_line(p: dict) -> str:
    """'- Beckhoff.TwinCAT.HMI.Functions.14.7.3: 0 controls, 2 functions, version 14.7.3.0' (functions only when it has some)."""
    functions = f", {p['functions']} functions" if p.get("functions") else ""
    return f"- {p['name']}: {p['controls']} controls{functions}, version {', '.join(p['versions'])}"


@mcp.tool(name="te2000_schema_status", annotations=_ann("Schema status"), **_TOOL_OPTIONS)
@_wrap
def te2000_schema_status(params: NoArgs) -> str:
    """Show which Beckhoff HMI packages (name, version, control count) have been ingested as the control schema. If nothing is ingested, says how to do it. Read-only."""
    db = SchemaDB.require()
    s = db.summary()
    md = [f"**{s['controls']} controls, {s['attributes']} attributes, {s['value_types']} value types** (ingested {s['generated']})"]
    md += [_package_line(p) for p in s["packages"]]
    return _out(s, params.response_format, "\n".join(md))


class IngestIn(_In):
    folders: list[str] = Field(..., min_length=1, max_length=20, description="Folder(s) that hold the Beckhoff.TwinCAT.HMI.* package folders, e.g. the 'Packages' folder of the HMI project, or the folder of an own framework control.")
    add: bool = Field(False, description="True = keep what is already ingested and replace only the packages found now (to add an own control or one more package). False = the schema is replaced by what these folders hold.")


@mcp.tool(name="te2000_schema_ingest", annotations=_ann("Ingest control schema", read_only=False, destructive=True), **_TOOL_OPTIONS)
@_wrap
def te2000_schema_ingest(params: IngestIn) -> str:
    """Read Beckhoff's HMI packages (every control's Description.json, the Types.Schema.json files and the function descriptions *.function.json) into the control schema that all build and check tools use. A package that holds only functions (Beckhoff.TwinCAT.HMI.Functions) is added with add=true. Needed once per PC and again after a TE2000 package update. One version per package is read: when a folder holds two versions the newest is used as a whole and the other is listed as skipped. Only reads the package folders; writes one index file into the server's data folder."""
    idx = schema_mod.ingest([resolve_in_roots(f) for f in params.folders], add=params.add)
    s = SchemaDB(idx).summary()
    data = {**s, "index": str(schema_mod.index_path()), "skipped_versions": idx.get("skipped_versions", []),
            "unreadable_files": len(idx.get("skipped", [])), "framework_events": idx.get("framework_events", []), "note": idx.get("note")}
    md = [f"**Schema ingested: {s['controls']} controls, {s['attributes']} attributes, {s['value_types']} value types** -> `{schema_mod.index_path()}`"]
    md += [_package_line(p) for p in s["packages"]]
    if idx.get("skipped_versions"):
        md.append(f"Older versions found and not read: {', '.join(idx['skipped_versions'])}")
    if not idx.get("framework_events"):
        md.append("note: no framework event list in these folders (no framework package, or one that lists no events); "
                  "code-behind events are checked against a built-in list")
    if idx.get("note"):
        md.append(f"**note:** {idx['note']}")
    if idx.get("skipped"):
        md.append(f"{len(idx['skipped'])} unreadable file(s) skipped")
    return _out(data, params.response_format, "\n".join(md))


class SchemaGetIn(_In):
    control: str = Field(..., min_length=2, max_length=200, description="Control type, short or full: 'TcHmiButton' or 'TcHmi.Controls.Beckhoff.TcHmiButton'.")
    name_filter: str = Field("", max_length=60, description="Only attributes whose name contains this text, e.g. 'color' or 'font'.")
    include_inherited: bool = Field(True, description="Include attributes inherited from base controls (position, size, colours, border, shadow...).")


@mcp.tool(name="te2000_schema_get", annotations=_ann("Control definition"), **_TOOL_OPTIONS)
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


@mcp.tool(name="te2000_schema_search", annotations=_ann("Search controls, attributes and functions"), **_TOOL_OPTIONS)
@_wrap
def te2000_schema_search(params: SearchIn) -> str:
    """Find controls, attributes, value types and functions in the ingested Beckhoff packages by keyword. Use it to discover which control or attribute does a job (e.g. 'shadow', 'gradient', 'event', 'recipe'), or which function a trigger's Function action can call and the parameters it passes (e.g. 'locale', 'binding'). Read-only."""
    # all hits are counted, the first `limit` are listed: "5 hit(s)" for 28 found said nothing about the other
    # 23 (second end-to-end test, note 2)
    every = SchemaDB.require().search(params.query, 100_000)
    hits = every[:params.limit]
    more = (f"{len(every) - len(hits)} more not shown: call again with a higher limit (up to 200) or a narrower query"
            if len(every) > len(hits) else None)
    md = [f"**{len(every)} hit(s)** for '{params.query}'" + (f", the first {len(hits)} listed" if more else "")]
    for h in hits:
        if h["kind"] == "control":
            md.append(f"- control `{h['control']}` - {h['description']}")
        elif h["kind"] == "attribute":
            md.append(f"- attribute `{h['attribute']}` on {h['control'].rsplit('.', 1)[-1]} ({h['type'].rsplit('/', 1)[-1]})")
        elif h["kind"] == "function":
            md.append(f"- function `{h['function']}`({', '.join(h['parameters'])})" + (f" - {h['description']}" if h["description"] else ""))
        else:
            md.append(f"- type `{h['type']}`")
    if more:
        md.append(f"**{more}.**")
    return _out({"total": len(every), "more": more, "hits": hits}, params.response_format, "\n".join(md))


class TypeIn(_In):
    type: str = Field(..., min_length=2, max_length=200, description="Value type: 'BoxShadowList', 'Color', 'Padding' or the full 'tchmi:framework#/definitions/...' reference.")


@mcp.tool(name="te2000_type_get", annotations=_ann("Value type shape"), **_TOOL_OPTIONS)
@_wrap
def te2000_type_get(params: TypeIn) -> str:
    """Return the JSON Schema of a TE2000 value type (what a colour, gradient, padding, border radius, box shadow or trigger list must look like), as shipped by Beckhoff. Note: the Designer itself writes null for unset members and may omit members the schema marks required. Read-only."""
    db = SchemaDB.require()
    ref = params.type if ":" in params.type or params.type.startswith("#") else FRAMEWORK_PREFIX + params.type
    schema, known = db.type_schema(ref)
    if not known:
        near = [t for t in db.types if params.type.lower() in t.lower()][:15]
        raise ValueError(f"Type '{params.type}' is not in the ingested schema." + (f" Similar: {', '.join(near)}" if near else ""))
    # "propertiesMeta" (display names and order for the Designer's editors) says nothing about what a value
    # must look like. Before, the text was cut at 12,000 characters without a word and Trigger lost its action
    # list (review E-F4).
    shape = _without(schema, "propertiesMeta")
    data = {"type": ref, "kinds": sorted(db.kinds(ref)), "schema": shape, "left_out": ["propertiesMeta"] if shape != schema else []}
    md = f"## {ref}\nJSON kinds: {', '.join(data['kinds'])}\n" + ("(propertiesMeta left out: display data for the Designer's editors)\n" if shape != schema else "")
    return _out(data, params.response_format, md + f"\n```json\n{json.dumps(shape, indent=2)}\n```")


def _without(node: Any, key: str) -> Any:
    """Copy of a JSON value without every member called `key`."""
    if isinstance(node, dict):
        return {k: _without(v, key) for k, v in node.items() if k != key}
    if isinstance(node, list):
        return [_without(v, key) for v in node]
    return node


# ----------------------------------------------------------------------------------------------- project

class ScanIn(_In):
    root: str = Field(..., description="TE2000 project folder.")
    include_ids: bool = Field(False, description="Also return the full list of control ids (can be long).")


@mcp.tool(name="te2000_scan_project", annotations=_ann("Scan TE2000 project"), **_TOOL_OPTIONS)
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


class ContextIn(_In):
    project_root: str = Field(..., description="The HMI project folder (the one with the .hmiproj), or a folder with exactly one HMI project below it (the solution folder).")
    sections: Optional[list[Literal["project", "pages", "navigation", "user_controls", "languages", "themes", "code", "symbols", "ids"]]] = Field(
        None, min_length=1, description="Only these sections (default: all). 'symbols' and 'ids' are the long ones in a big project.")
    symbol_filter: str = Field("", max_length=200, description="Only the bound server symbols whose expression contains this text (e.g. 'GVL_HMI').")
    include_ids: bool = Field(False, description="Also list every control id of the project (can be long).")


@mcp.tool(name="te2000_project_context", annotations=_ann("Project context"), **_TOOL_OPTIONS)
@_wrap
def te2000_project_context(params: ContextIn) -> str:
    """Everything to know about an existing TE2000 project before building for it, in one call: project file, TE2000 and package versions and whether the ingested schema matches, the size new .content pages are shown at, every page (size, controls, id prefix, whether the project file and tchmiconfig.json list it), navigation (regions, which page each control opens, pages nothing opens), user controls with their parameters and hosts, languages and the keys a language lacks, themes and their classes, code (dependency files, the project's own functions with their parameters, code-behind handlers), the server symbols the pages bind to, and ids (prefixes, ids used twice). Use it instead of te2000_scan_project, the binding manifest and reading project files by hand. Paths are relative to the project folder. Read-only."""
    root = resolve_in_roots(params.project_root)
    ctx = context_mod.project_context(root, SchemaDB.load(), load_house("te2000"), params.sections, params.symbol_filter,
                                      params.include_ids, param="project_root")
    return _out(ctx, params.response_format, context_mod.markdown(ctx))


class LintIn(_In):
    paths: list[str] = Field(..., min_length=1, max_length=200,
                             description="Files or folders. Folders are searched for .view/.content/.usercontrol/.partial; Server/ is skipped.")
    expected_width: Optional[int] = Field(None, ge=1, le=20000, description="Pixel width of the region .content pages are shown in (optional size check).")
    expected_height: Optional[int] = Field(None, ge=1, le=20000, description="Pixel height of that region.")
    min_level: Literal["ERROR", "WARN", "INFO"] = Field("WARN", description="Lowest severity to list.")
    offset: int = Field(0, ge=0, description="Skip this many findings (to read on after a first call).")
    limit: int = Field(200, ge=1, le=2000, description="Most findings to list in one call.")


@mcp.tool(name="te2000_lint_files", annotations=_ann("Check TE2000 pages"), **_TOOL_OPTIONS)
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
    at_level = [f for f in findings if order[f.level] <= order[params.min_level]]
    shown, more = _page(at_level, params.offset, params.limit)
    data = {"files": len(files), "ids": len(ids), "schema": db.summary() if db else None, "counts": counts,
            "findings_at_level": len(at_level), "offset": params.offset, "more": more, "findings": [f.dict() for f in shown]}
    md = [f"**{len(files)} file(s), {len(ids)} ids: {counts['ERROR']} error(s), {counts['WARN']} warning(s), {counts['INFO']} info**"]
    if db is None:
        data["not_checked"] = "no control schema ingested: attributes, values and types were NOT checked"
        md.insert(0, "**NO CONTROL SCHEMA: only the page structure was checked, not attributes, values or types.** "
                     "Call te2000_schema_ingest with the project's Packages folder, then lint again.")
    if not files:
        md.append("No page files (.content, .view, .usercontrol, .partial) found under the given paths.")
    md += [f"- `{f.level}` {f.file}:{f.line} [{f.rule}] {f.control}: {f.message}" for f in shown] or ["Nothing at this level."]
    if more:
        md.append(f"**{more}.**")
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


class ParamSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., description="Property name, e.g. 'FlowRate'. The attribute name (data-tchmi-flowrate) is derived from it; inside the user control it is used as %pp%FlowRate%/pp%.")
    type: str = Field(..., description="'BOOL', 'REAL', 'String', 'Color', ... or a full reference such as 'tchmi:server#/definitions/PLC1.ST_Valve'.")
    default: Any = Field(None, description="Default value (optional).")
    description: str = Field("", max_length=400)
    category: str = Field("", max_length=80)
    bindable: bool = True
    read_only: bool = False
    display_name: Optional[str] = None


class PageSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: str = Field(..., description="e.g. Alarms.content, Desktop.view, Valve.usercontrol")
    root: RootSpec = Field(default_factory=RootSpec)
    controls: list[ControlSpec] = Field(default_factory=list, max_length=2000)
    parameters: list[ParamSpec] = Field(default_factory=list, max_length=200, description="Only for a .usercontrol: its parameters. They become the X.usercontrol.json file beside it.")
    description: str = Field("", max_length=400, description="Only for a .usercontrol: description stored in its parameter file.")


def _spec_dict(spec: PageSpec) -> dict[str, Any]:
    """Plain spec for the builder. Parameter fields that were not given are left out; empty lists too."""
    d = spec.model_dump(exclude_none=True, exclude={"parameters"})
    if spec.parameters:
        d["parameters"] = [p.model_dump(exclude_unset=True) for p in spec.parameters]
    if not d.get("description"):
        d.pop("description", None)
    return d


class BuildIn(_In):
    project_root: str = Field(..., description="TE2000 project folder.")
    relative_dir: str = Field("", description="Sub-folder of the project to write into, where the project keeps its pages (see te2000_scan_project).")
    spec: PageSpec
    expected_width: Optional[int] = Field(None, ge=1, le=20000, description="Pixel width of the region this .content is shown in (optional size check).")
    expected_height: Optional[int] = Field(None, ge=1, le=20000)
    write: bool = Field(False, description="False = preview only (default). True = write the file.")
    overwrite: bool = Field(False, description="Allow replacing an existing file (the page and, for a user control, its parameter file). The old file is first copied to this run's backup folder in the data folder.")


@mcp.tool(name="te2000_build_page", annotations=_ann("Build TE2000 page", read_only=False, destructive=True), **_TOOL_OPTIONS)
@_wrap
def te2000_build_page(params: BuildIn) -> str:
    """Build ONE .content / .view / .usercontrol from a spec. Every control and property is checked against Beckhoff's control schema (unknown property, wrong value type, non-container with children are rejected, all problems listed at once), then the file is written in the Designer's format. A .usercontrol also gets its X.usercontrol.json parameter file. Preview by default (write=false); never replaces a file without overwrite=true, and then first copies it to a backup folder in the data folder. Writes only inside project_root. Returns the markup and the binding manifest. For several files at once, PLC symbols or project-file entries use te2000_apply_bundle."""
    root = resolve_in_roots(params.project_root)
    if not root.is_dir():
        raise ValueError(f"'{root}' is not a folder.")
    db = SchemaDB.require()
    house = load_house("te2000")
    spec = _spec_dict(params.spec)
    rel_dir = params.relative_dir.replace("\\", "/")
    if rel_dir.startswith("/") or re.match(r"^[A-Za-z]:", rel_dir) or ".." in rel_dir.split("/"):
        raise ValueError(f"relative_dir '{params.relative_dir}' must be a folder inside the project (no '..', no absolute path).")
    target = resolve_in_roots(root / params.relative_dir / spec["file_name"])
    if root.resolve() not in target.resolve().parents:
        raise ValueError(f"'{target}' is outside the project folder '{root}'; this tool writes only inside the project.")
    size = (params.expected_width, params.expected_height) if params.expected_width and params.expected_height else None
    fw = engine._framework_version(root)
    res = builder.build(spec, db, collect_ids(root, exclude=target), size, prefix_for(spec["file_name"], house),
                        uc.project_user_controls(root, SKIP_DIRS),
                        uc.schema_ref_for(params.relative_dir, fw, fm.packages_location(root, fw)),
                        tuple(house.get("unprefixed_ids", [])))
    errs = [f.dict() for f in res["errors"]]
    written = None
    backup_folder = None
    companion = target.with_name(target.name + ".json") if res["companion"] is not None else None
    if params.write:
        if errs:
            raise ValueError("Not written - the built page has errors: " + "; ".join(f"[{e['rule']}] {e['control']}: {e['message']}" for e in errs))
        existing = [p.name for p in (target, companion) if p is not None and p.exists()]
        if existing and not params.overwrite:
            raise ValueError(f"{', '.join(existing)} already {'exists' if len(existing) == 1 else 'exist'}. Re-run with overwrite=true "
                             "(the old file is first copied to the backup folder).")
        run = BackupRun(root, label=f"build_page {spec['file_name']}")
        current = target
        try:
            for path, text in ((target, res["text"]), (companion, res["companion"])):
                if path is None:
                    continue
                current = path
                existed = path.is_file()
                run.save(path)
                atomic_write_text(path, text)
                if not existed:
                    run.created_file(path)
        except Exception as exc:
            left = run.rollback()
            run.close()
            hint = (f" {current.name} is held open by another program (TcXaeShell with the project open, an editor or a virus scanner): "
                    "close it there and build again." if engine._held_open(exc) else "")
            raise ValueError(f"Nothing kept - writing {current.name} failed and the files were put back: {exc}.{hint}"
                             + (f" ({'; '.join(left)})" if left else "")) from exc
        backup_folder = run.close()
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
    # the page text is an echo of what was built; above ECHO_LIMIT it is left out so that the answer still says
    # what was written (a result above the budget would lose that line)
    echo = len(res["text"]) <= ECHO_LIMIT
    data = {"written": written, "file": spec["file_name"], "errors": errs, "notes": notes, "bindings": res["bindings"],
            "next_step": next_step, "text": res["text"] if echo else None, "backup_folder": backup_folder,
            "text_left_out": None if echo else f"{len(res['text']):,} characters" + (f": read {written}" if written else "; build with write=true and read the file"),
            "parameter_file": {"name": companion.name, "written": bool(written), "text": res["companion"]} if companion is not None else None}
    md = [f"**Written:** `{written}`" if written else "**Preview only** (write=false)", f"{len(errs)} error(s), {len(notes)} note(s)"]
    if backup_folder:
        md.append(f"The replaced file(s) were copied to `{backup_folder}` first.")
    if next_step:
        md.append(f"**Next step:** {next_step}")
    md += [f"- ERROR [{e['rule']}] {e['control']}: {e['message']}" for e in errs]
    md += [f"- {n['level']} [{n['rule']}] {n['control']}: {n['message']}" for n in notes]
    if res["bindings"]:
        md += ["", "Bindings in this page:"] + [f"- `{b['control']}`.{b['attribute']} <- {b['kind']} `{b['expression']}`" for b in res["bindings"]]
    md += ["", "```html", res["text"], "```"] if echo else ["", f"Page text left out of this answer ({data['text_left_out']})."]
    if companion is not None:
        md += ["", f"Parameter file `{companion.name}` ({'written' if written else 'preview'}): add it to the project as well.",
               "```json", res["companion"], "```"]
    return _out(data, params.response_format, "\n".join(md))


class ManIn(_In):
    paths: list[str] = Field(..., min_length=1, max_length=200, description="Files or folders.")
    offset: int = Field(0, ge=0, description="Skip this many bindings (to read on after a first call).")
    limit: int = Field(200, ge=1, le=2000, description="Most bindings to list in one call.")


@mcp.tool(name="te2000_binding_manifest", annotations=_ann("Binding manifest"), **_TOOL_OPTIONS)
@_wrap
def te2000_binding_manifest(params: ManIn) -> str:
    """List every binding expression in the given pages (attributes and JSON blocks such as triggers): control, attribute, kind (server symbol, control property, localisation, function, ...) and expression. Read-only."""
    rows = []
    for f in collect_files([resolve_in_roots(p) for p in params.paths]):
        for r in manifest.extract(parse_file(f)):
            rows.append({"file": f.name, **r})
    shown, more = _page(rows, params.offset, params.limit)
    md = [f"**{len(rows)} binding(s)**"] + [f"- {r['file']}:{r['line']} `{r['control']}`.{r['attribute']} [{r['kind']}] `{r['expression']}`"
                                            + (f" ({r['uses']}x)" if r.get("uses", 1) > 1 else "") for r in shown]
    if more:
        md.append(f"**{more}.**")
    return _out({"count": len(rows), "offset": params.offset, "more": more, "bindings": shown}, params.response_format, "\n".join(md))


# ------------------------------------------------------------------------------------------------ engine

class BundleFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dir: str = Field("", description="Folder inside the HMI project, e.g. 'Pages' or 'UserControls'. Empty = the project folder.")
    spec: PageSpec


class Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., description="Short name of the bundle: letters, digits, _ and -.")
    files: list[BundleFile] = Field(default_factory=list, max_length=100)
    localization: Optional[dict[str, dict[str, str]]] = Field(None, description='Texts per language: {"en": {"KEY": "text"}, "de": {...}}. Written to Localization/<locale>.localization; keys are only added to an existing file, never changed. Pages use them as %l%KEY%/l%.')
    code_behind: Optional[list[dict[str, Any]]] = Field(None, description='Code-behind ES modules: [{"file_name": "CodeBehindValves.ts" (or .js), "dir": "", "description": "", "handlers": [{"event": "btn_Reset.onPressed" or "onInitialized", "body": "TypeScript/JavaScript statements"}]}]. Events are checked against the schema and the ids of the bundle and project; the bodies are NOT compiled.')
    theme: Optional[dict[str, Any]] = Field(None, description='A theme: {"name": "Transflo-Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#1b1b1f"}}}, "css": "", "activate": false}. Keys are PROPERTY names, values are checked against the property types. Controls use a class through class-names. te2000_house_theme returns the house palette in this form.')
    controls: Optional[list[dict[str, Any]]] = Field(None, description='Framework-control skeletons (needs a framework project, .hmiextproj): [{"name": "DosingGauge", "namespace": "TcHmi.Controls.Transflo", "base": "TcHmiControl", "attributes": [{"name": "Value", "type": "REAL", "default": 0}], "events": ["onValueChanged"], "functions": ["resetView"]}]. Not yet built in TcXaeShell.')


class ApplyIn(_In):
    project_root: str = Field(..., description="TE2000 project folder.")
    bundle: Bundle
    write: bool = Field(False, description="False = plan only (default): shows every file and finding, writes nothing. True = write all files.")
    overwrite: bool = Field(False, description="Allow replacing existing files. Each replaced file is first copied to this run's backup folder in the data folder (the result names it).")
    register_in_project: bool = Field(False, description="Also add the missing <Content> entries to the .hmiproj / .hmiextproj and the entries in Properties/tchmiconfig.json (languages, dependencyFiles, themes), tsconfig.tpl.json / tsconfig.json (files: a TypeScript code-behind, which the build compiles only when listed there) and Manifest.json (modules); the old files go to the run's backup folder. Not yet tried on a Designer: ask the user before setting it, and have the project closed or reloaded.")
    include_text: bool = Field(False, description="Include the full text of every output file in the result.")


def _bundle_dict(b: Bundle) -> dict[str, Any]:
    d: dict[str, Any] = {"name": b.name, "files": [{"dir": f.dir, "spec": _spec_dict(f.spec)} for f in b.files]}
    for k in ("localization", "code_behind", "theme", "controls"):
        if getattr(b, k) is not None:
            d[k] = getattr(b, k)
    return d


@mcp.tool(name="te2000_apply_bundle", annotations=_ann("Apply a bundle (engine)", read_only=False, destructive=True), **_TOOL_OPTIONS)
@_wrap
def te2000_apply_bundle(params: ApplyIn) -> str:
    """The engine: turn ONE bundle into every TwinCAT 3 HMI file it needs, in one step. A bundle holds any mix of .content / .view / .usercontrol specs, plus optional localization (.localization files), code_behind (.ts/.js ES modules), theme (.theme + style sheet) and controls (framework-control skeletons). All of it is checked together (ids across files, user-control parameters, targets of regions and hosts, %l% keys against the language files, code-behind events against the schema, theme properties against their types); then all files are written or none: pages, X.usercontrol.json parameter files, the extra formats and, only with register_in_project=true, the project-file and tchmiconfig.json / Manifest.json entries. project_root is the folder of ONE HMI project (a folder holding exactly one project below it is accepted and named in the result; several are refused); nothing is written outside that project. Replaced files are first copied to a backup folder in the data folder. With write=true the bundle itself is also kept as <data folder>/bundles/<name>.bundle.json (replacing an earlier one of that name). Plan only by default (write=false). The result lists every binding, i.e. the PLC symbols the pages expect. Use this instead of several te2000_build_page calls whenever more than one file belongs together."""
    root = resolve_in_roots(params.project_root)
    if not root.is_dir():
        raise ValueError(f"'{root}' is not a folder.")
    db = SchemaDB.require()
    house = load_house("te2000")
    bundle = _bundle_dict(params.bundle)
    pl = engine.plan(bundle, root, db, lambda fn: prefix_for(fn, house), resolve_in_roots, tuple(house.get("unprefixed_ids", [])))
    result = None
    if params.write:
        result = engine.apply(pl, params.overwrite, params.register_in_project)
        saved = data_dir() / "bundles" / f"{pl['name']}.bundle.json"
        atomic_write_json(saved, bundle)
        result["bundle_saved_as"] = str(saved)
    texts = sum(len(o.text) for o in pl["outputs"] if o.data is None)
    echo = params.include_text and texts <= ECHO_LIMIT
    data = {**engine.public_plan(pl, echo), "applied": result}
    if params.include_text and not echo:
        data["text_left_out"] = f"{texts:,} characters in {len(pl['outputs'])} file(s): above {ECHO_LIMIT:,}; read the files after writing"
    counts = {lv: sum(f.level == lv for f in pl["findings"]) for lv in ("ERROR", "WARN", "INFO")}
    md = [f"**Bundle '{pl['name']}': {'applied' if result else 'plan only (write=false)'}** - {len(pl['outputs'])} file(s), "
          f"{len(pl['problems'])} problem(s), {counts['ERROR']} error(s), {counts['WARN']} warning(s), {counts['INFO']} info"]
    if pl["project_dir"] != pl["root"]:
        md.append(f"Project folder used: `{pl['project_dir']}` (every 'dir' is relative to it)")
    md += [f"- {o.action:9} `{o.path}` ({o.kind}, {len(o.payload())} bytes)" for o in pl["outputs"]]
    md += [f"- PROBLEM {x}" for x in pl["problems"]]
    md += [f"- {f.level} {f.file}:{f.line} [{f.rule}] {f.control}: {f.message}" for f in pl["findings"] if f.level != "INFO"]
    # INFO lines were counted in the headline and never shown (review E-F7): shown now, after the others
    info = [f for f in pl["findings"] if f.level == "INFO"]
    md += [f"- INFO {f.file}:{f.line} [{f.rule}] {f.control}: {f.message}" for f in info[:40]]
    if len(info) > 40:
        md.append(f"- ... {len(info) - 40} more INFO line(s) (all of them with response_format=json)")
    reg = pl["registration"]
    if result:
        md.append(f"Written: {len(result['written'])}, unchanged: {len(result['unchanged'])}, replaced files backed up: "
                  + (f"{len(result['backups'])} in `{result['backup_folder']}`" if result["backup_folder"] else "none"))
        if result["registered"]:
            md.append(f"Added to {reg['project_file']}: {', '.join(result['registered'])}. Reload the project in TcXaeShell.")
        if result["not_in_project_file"]:
            md.append(f"**Next step:** not yet in the project file: {', '.join(result['not_in_project_file'])}. Add them in the Solution Explorer "
                      f"(Add > Existing Item), or apply again with register_in_project=true.")
        if result.get("config_changed"):
            md.append(f"Configuration changed: {', '.join(result['config_changed'])}")
    elif reg["missing"]:
        md.append(f"Not yet in {reg['project_file']}: {', '.join(m['path'] for m in reg['missing'])}")
    if not (result and params.register_in_project):
        for c in reg.get("config", []):
            md.append(f"Needs register_in_project (or by hand) in `{c['path']}`: " + "; ".join(c["changes"]))
    fw_reg = reg.get("framework")
    if fw_reg and fw_reg["missing"] and not (result and params.register_in_project):
        md.append(f"Not yet in {fw_reg['project_file']}: {len(fw_reg['missing'])} control file(s)")
    for note in (reg["note"], (fw_reg or {}).get("note")):
        if note:
            md.append(f"note: {note}")
    symbols = sorted({b["expression"].split("|")[0].strip() for b in pl["bindings"] if b["marker"] == "s"})
    if symbols:
        md.append(f"PLC / server symbols the bundle binds to ({len(symbols)}): " + ", ".join(f"`{x}`" for x in symbols[:60]))
    if echo:
        for o in pl["outputs"]:
            if o.data is None:
                md += ["", f"`{o.path}`", "```", o.text, "```"]
    elif params.include_text:
        md.append(f"File texts left out of this answer ({data['text_left_out']}).")
    return _out(data, params.response_format, "\n".join(md))


class HouseThemeIn(_In):
    name: str = Field("Transflo-Dark", description="Theme name: letters, digits and '-' (it names the style sheet, and the theme when into is 'own').")
    into: Literal["active", "own"] = Field("active", description="'active' (default): the classes go into the project's active theme (Base-Dark ...), so Beckhoff's controls keep their themed look. 'own': a theme of its own.")
    activate: bool = Field(False, description="Only with into 'own': make that theme the active one. Beckhoff's controls then lose their themed look unless the theme styles them; the plan warns.")


@mcp.tool(name="te2000_house_theme", annotations=_ann("House palette as a theme section"), **_TOOL_OPTIONS)
@_wrap
def te2000_house_theme(params: HouseThemeIn) -> str:
    """The house palette as a 'theme' section for te2000_apply_bundle: classes tf-page, tf-card, tf-title, tf-text, tf-muted, tf-button and tf-accent with BackgroundColor / TextColor / font size / corner radius values. A page uses them through a control's class-names, e.g. "class-names": ["tf-card"]. By default (into "active") the bundle puts the classes into the project's active theme (its .theme file, merged; activeTheme untouched), so Beckhoff's controls keep that theme's look; into "own" makes a theme of its own, and activate with it makes that theme active (the plan warns: the controls lose the active theme's look). House convention, not Beckhoff's; checked against the schema when the bundle is planned. An invalid theme name is refused. Read-only."""
    if not fm.THEME_NAME.match(params.name):
        # returned with a "problems:" line before, which a client that only looks for errors went on with
        # (second end-to-end test, note 4); a section with that name would be refused by the engine anyway
        raise ValueError(f"theme name '{params.name}' is not valid: 1-41 letters, digits or '-', starting with a letter (e.g. 'Transflo-Dark')")
    theme = fm.house_theme(load_house("te2000"), params.name)
    theme["into"], theme["activate"] = params.into, params.activate
    checked, problems = fm.check_theme(theme, SchemaDB.load())
    notes = checked["notes"] if checked else []
    data = {"theme": theme, "problems": problems, "notes": notes}
    md = [f"**Theme section '{params.name}'** ({len(theme['classes'])} classes)" + (" - problems: " + "; ".join(problems) if problems else "")]
    md += [f"- note: {n}" for n in notes]
    md += ["```json", json.dumps(theme, indent=2), "```"]
    return _out(data, params.response_format, "\n".join(md))


# ---------------------------------------------------------------------------------------------- examples

_LIB: Optional[Library] = None


def _lib() -> Library:
    global _LIB
    if _LIB is None:
        _LIB = Library()
    return _LIB


class ExStatusIn(_In):
    refresh: bool = Field(False, description="Read the example folders again after files were added to them. A changed folder LIST (TWINCAT_VISU_EXAMPLES, or the plugin option 'Example repositories folder') needs a restart of the server.")


@mcp.tool(name="te2000_examples_status", annotations=_ann("Example sources"), **_TOOL_OPTIONS)
@_wrap
def te2000_examples_status(params: ExStatusIn) -> str:
    """List the example sources: the built-in Beckhoff sample pages (Designer-written, free to copy) and every folder named in TWINCAT_VISU_EXAMPLES (own projects, a downloaded corpus). Shows pages, controls and control types per source, and which control types are not in the ingested schema. Read-only."""
    global _LIB
    if params.refresh:
        _LIB = None
    s = _lib().status(SchemaDB.load())
    md = []
    for x in s["sources"]:
        top = ", ".join(f"{k} {v}" for k, v in list(x["control_types"].items())[:12])
        md.append(f"- **{x['source']}**{' (built in)' if x['built_in'] else ''}: {x['pages']} pages, {x['controls']} controls. Most used: {top}"
                  + (f". Not in the schema: {len(x['types_not_in_schema'])} type(s)" if x["types_not_in_schema"] else ""))
    md += [f"- folder in {s['env']} does not exist: {m}" for m in s["missing_folders"]]
    md.append(f"Add folders with the {s['env']} environment variable of the MCP server.")
    return _out(s, params.response_format, "\n".join(md))


class FindIn(_In):
    control: str = Field("", max_length=120, description="Control type, short or full: 'TcHmiEventGrid'. Part of a name works when nothing matches exactly.")
    attribute: str = Field("", max_length=120, description="Attribute the control sets, with or without 'data-tchmi-': 'box-shadow', 'trigger'.")
    text: str = Field("", max_length=120, description="Text inside a value, JSON block or free HTML: 'WriteToSymbol', '%pp%', 'stopPoints'.")
    source: str = Field("", max_length=120, description="Search one source only (see te2000_examples_status).")
    limit: int = Field(20, ge=1, le=100)


@mcp.tool(name="te2000_find_examples", annotations=_ann("Find examples in real pages"), **_TOOL_OPTIONS)
@_wrap
def te2000_find_examples(params: FindIn) -> str:
    """Find how something is done in real, Designer-written pages: controls of a type, controls that set an attribute, or any text in values and JSON blocks (trigger actions, gradients, bindings). All given filters must match the same control. Each hit names source, file, control id and the licence of its source. Follow up with te2000_example_get to get a hit as a spec. Read-only."""
    r = _lib().find(params.control, params.attribute, params.text, params.source, params.limit, SchemaDB.load())
    md = [f"**{r['total']} hit(s)**, showing {r['shown']}" + (" (type matched by part of its name)" if r["type_matched_by_part_of_name"] else "")
          + "; per source: " + (", ".join(f"{k} {v}" for k, v in r["by_source"].items()) or "none")]
    for h in r["hits"]:
        lic = h["licence"]
        md.append(f"- `{h['source']}` `{h['file']}` id `{h['control_id']}` ({h['type'].rsplit('.', 1)[-1]}, {h['children']} inside)"
                  f" - licence: {lic['name'] or 'none found'}{'' if lic['copy_allowed'] else ' (reference only)'}")
        md += [f"    {m}" for m in h["match"]]
    return _out(r, params.response_format, "\n".join(md))


class ExGetIn(_In):
    source: str = Field(..., max_length=120, description="Example source, from te2000_find_examples.")
    file: str = Field(..., max_length=400, description="File path inside the source, from te2000_find_examples.")
    control_id: str = Field("", max_length=200, description="Return only this control and everything inside it. Empty = the whole page.")
    id_prefix: str = Field("", max_length=20, description="Rename every control id to '<prefix>_<id>' and rewrite the references to them, so the copy cannot clash with the original.")
    file_name: str = Field("", max_length=120, description="Whole page only: file name of the page you will build from it, e.g. 'Alarms.content'.")
    include_markup: bool = Field(False, description="Also return the original markup.")


@mcp.tool(name="te2000_example_get", annotations=_ann("Get an example as a spec"), **_TOOL_OPTIONS)
@_wrap
def te2000_example_get(params: ExGetIn) -> str:
    """Return a real page, or one control of it, as a spec for te2000_build_page / te2000_apply_bundle. Reports everything the spec could not carry ('losses'), whether building the spec again reproduces the original ('rebuild'), ids the lifted control still depends on, and the licence of the source. A source without a licence file is a reference: study it, do not copy it. Read-only."""
    db = SchemaDB.require()
    g = _lib().get(params.source, params.file, db, params.control_id, params.id_prefix, params.file_name)
    if not params.include_markup:
        g.pop("markup", None)
    lic = g["licence"]
    blocking = [x for x in g["losses"] if x["blocking"]]
    md = [f"**{g['source']} / {g['file']}**" + (f" control `{g['control_id']}`" if g["control_id"] else ""),
          f"Licence: {lic['name'] or 'none found'} - {lic['note']}"]
    if g["rebuild"]:
        md.append(f"Rebuild check: {g['rebuild']['status']}" + ("" if g["rebuild"]["status"] == "identical" else " - " + "; ".join(g["rebuild"]["differences"][:6])))
    md += [f"- cannot be carried over: {x['control']}: {x['what']}" for x in blocking[:30]]
    if len(g["losses"]) > len(blocking):
        md.append(f"- {len(g['losses']) - len(blocking)} harmless omission(s) (Designer-only attributes, empty values)")
    if g.get("depends_on"):
        md.append(f"- depends on controls outside it: {', '.join(g['depends_on'])}")
    if g["renamed"]:
        md.append(f"- {len(g['renamed'])} id(s) renamed with prefix '{params.id_prefix}'")
    md += [f"- check by hand, still mentions an old id: {x['control']} {x['where']}: {x['text']}" for x in g["check_by_hand"][:20]]
    md += ["", "```json", json.dumps(g["spec"], indent=1, ensure_ascii=False), "```"]
    if params.include_markup:
        md += ["", "```html", g["markup"], "```"]
    return _out(g, params.response_format, "\n".join(md),
                whole="Ask for one control and everything inside it (control_id), and leave include_markup off.")


# ---------------------------------------------------------------------------------------------- patterns

class PatListIn(_In):
    origin: Optional[Literal["beckhoff", "house", "user"]] = None


@mcp.tool(name="te2000_pattern_list", annotations=_ann("List patterns"), **_TOOL_OPTIONS)
@_wrap
def te2000_pattern_list(params: PatListIn) -> str:
    """List the named patterns: pages and controls from Beckhoff's samples (Designer-written), house patterns (schema-checked, not yet loaded in a Designer unless marked), and patterns the user saved. Read-only."""
    ps = [pattern_store.summary(p) for p in pattern_store.all_patterns() if not params.origin or p["origin"] == params.origin]
    md = [f"- **{p['name']}** ({p['origin']}, {p['kind']}{'' if p['designer_verified'] else ', NOT yet loaded in a Designer'}): {p['title']} - {p['use_when']}"
          for p in ps]
    return _out(ps, params.response_format, "\n".join(md) or "No patterns.")


class PatGetIn(_In):
    name: str = Field(..., max_length=64)
    id_prefix: str = Field("", max_length=20, description="Rename every control id to '<prefix>_<id>' (references are rewritten). In a bundle the root ids, file names and the bundle name stay as they are: change them before applying the bundle next to the original.")
    file_name: str = Field("", max_length=120, description="For a page pattern: file name of the page you will build, e.g. 'Alarms.content'.")


@mcp.tool(name="te2000_pattern_get", annotations=_ann("Get a pattern"), **_TOOL_OPTIONS)
@_wrap
def te2000_pattern_get(params: PatGetIn) -> str:
    """Return a pattern ready to adapt: a spec (page, control or snippet of controls) for te2000_build_page, or a bundle for te2000_apply_bundle, with what to change ('adapt'), what it needs on the server / PLC side ('needs') and, for patterns taken from a real page, losses and the rebuild check. Read-only."""
    r = pattern_store.resolve(params.name, _lib(), SchemaDB.require(), params.id_prefix, params.file_name)
    p = r["pattern"]
    md = [f"## {p['name']} - {p['title']}", f"Origin: {p['origin']}; kind: {p['kind']}; loaded in a Designer: {'yes' if p['designer_verified'] else 'NO - treat as unproven'}",
          p["use_when"]]
    md += [f"- adapt: {a}" for a in p.get("adapt", [])] + [f"- needs: {n}" for n in p.get("needs", [])]
    if r["rebuild"]:
        md.append(f"- rebuild check: {r['rebuild']['status']}")
    md += [f"- cannot be carried over: {x['control']}: {x['what']}" for x in r["losses"] if x["blocking"]][:20]
    md += [f"- check by hand: {x['control']} {x['where']}: {x['text']}" for x in r["check_by_hand"][:20]]
    if r["bundle"] is not None and params.id_prefix:
        # the second end-to-end test read "id_prefix" as "a copy that can sit next to the original"; it is not
        # one: the files would land on the same paths (the engine refuses that without overwrite)
        r["note"] = (f"id_prefix renamed {len(r['renamed'])} control id(s) and their references. Root ids, file names "
                     f"({', '.join(f['spec']['file_name'] for f in r['bundle'].get('files', []))}) and the bundle name are unchanged: "
                     "rename them in the bundle before applying it next to the original, or it replaces the same files.")
        md.append(f"- note: {r['note']}")
    body = r["bundle"] if r["bundle"] is not None else r["spec"]
    md += ["", f"{'Bundle for te2000_apply_bundle' if r['bundle'] is not None else 'Spec for te2000_build_page'}:", "```json",
           json.dumps(body, indent=1, ensure_ascii=False), "```"]
    return _out(r, params.response_format, "\n".join(md), whole="This pattern is too large to hand over in one piece; take its parts with te2000_example_get.")


class PatSaveIn(_In):
    name: str = Field(..., max_length=63, description="Lower-case letters, digits and '-', e.g. 'valve-card'.")
    title: str = Field(..., min_length=4, max_length=120)
    use_when: str = Field(..., min_length=8, max_length=600)
    kind: Literal["page", "snippet", "bundle"] = Field(..., description="'page' = a whole page spec, 'snippet' = controls without a page, 'bundle' = several files.")
    spec: Optional[PageSpec] = Field(None, description="For kind 'page'.")
    controls: Optional[list[ControlSpec]] = Field(None, description="For kind 'snippet'.")
    bundle: Optional[Bundle] = Field(None, description="For kind 'bundle'.")
    adapt: list[str] = Field(default_factory=list, max_length=12, description="What to change when reusing it.")
    needs: list[str] = Field(default_factory=list, max_length=12, description="What it needs on the server / PLC side.")


@mcp.tool(name="te2000_pattern_save", annotations=_ann("Save a pattern", read_only=False, destructive=True), **_TOOL_OPTIONS)
@_wrap
def te2000_pattern_save(params: PatSaveIn) -> str:
    """Save a page, a group of controls or a bundle as a named user pattern for reuse. It is checked against the control schema first and refused when it does not build. It is stored as NOT loaded in a Designer; only a human marks it verified ('twincat-visu-mcp pattern-verify <name>'). A bundle is checked in all its sections (files, localization, code_behind, theme, controls). Saving again under the same name replaces the pattern, except one a human has marked verified: that is refused."""
    db = SchemaDB.require()
    given = {"page": params.spec, "snippet": params.controls, "bundle": params.bundle}[params.kind]
    if given is None:
        raise ValueError({"page": "kind 'page' needs 'spec'", "snippet": "kind 'snippet' needs 'controls'", "bundle": "kind 'bundle' needs 'bundle'"}[params.kind])
    spec = bundle = None
    if params.kind == "page":
        spec = _spec_dict(params.spec)
        builder.build(spec, db)
    elif params.kind == "snippet":
        spec = {"controls": [c.model_dump(exclude_none=True) for c in params.controls]}
        builder.build({"file_name": "Snippet.content", "controls": spec["controls"]}, db)
    else:
        bundle = _bundle_dict(params.bundle)
        problems: list[str] = []
        known: set[str] = set()
        ucs = {engine._rel(f["dir"], f["spec"]["file_name"]).lower(): {p["name"] for p in uc.normalise(f["spec"].get("parameters"), db)[0]}
               for f in bundle["files"] if f["spec"]["file_name"].endswith(".usercontrol")}
        for f in bundle["files"]:
            try:
                known |= set(builder.build(f["spec"], db, known, user_controls=ucs)["ids"])
            except builder.SpecError as e:
                problems += [f"{f['spec']['file_name']}: {x}" for x in e.problems]
        # the other sections of a bundle were saved unchecked (review D-F10): the same checks the engine runs
        problems += fm.check_localization(bundle.get("localization"))[1]
        problems += fm.check_code_behind(bundle.get("code_behind"))[1]
        problems += fm.check_theme(bundle.get("theme"), db)[1]
        for c in bundle.get("controls") or []:
            problems += fm.check_control(c, db)[1]
        if not bundle["files"] and not any(bundle.get(k) for k in ("localization", "code_behind", "theme", "controls")):
            problems.append("the bundle has nothing in it: no files and no localization, code_behind, theme or controls")
        if problems:
            raise ValueError("Not saved - the bundle does not build:\n- " + "\n- ".join(problems))
    old = next((p for p in pattern_store.user() if p.get("name") == params.name), None)
    e = pattern_store.save(params.name, params.title, params.use_when, params.kind, spec=spec, bundle=bundle, adapt=params.adapt, needs=params.needs)
    # saving under an existing name replaced it with the same answer as a new save (second end-to-end test, note 5)
    replaced = {"title": old.get("title"), "kind": old.get("kind"), "saved": old.get("saved")} if old else None
    return _out({**pattern_store.summary(e), "replaced": replaced}, params.response_format,
                f"Saved pattern **{e['name']}** (user, not yet loaded in a Designer)"
                + (f", replacing the earlier user pattern of that name ({replaced['kind']}, '{replaced['title']}', saved {replaced['saved']})" if replaced else "")
                + f". After it has been checked in the Designer, a human marks it: `twincat-visu-mcp pattern-verify {e['name']}`")


# ------------------------------------------------------------------------------------------------ design

class DesignIn(_In):
    paths: list[str] = Field(..., min_length=1, max_length=200, description="Files or folders.")
    profile: Literal["strict", "balanced", "showcase"] = Field("balanced", description="strict = plain operator screens; balanced = modern but disciplined; showcase = demo screens, only hard readability limits.")
    page_width: Optional[int] = Field(None, ge=1, le=20000, description="Pixel width of the area the pages are shown in. Lets sizes in % and by anchors be checked.")
    page_height: Optional[int] = Field(None, ge=1, le=20000)
    panel_diagonal_inch: Optional[float] = Field(None, gt=1, le=100, description="Diagonal of the panel. With panel_width_px / panel_height_px the touch minimum is also applied in millimetres.")
    panel_width_px: Optional[int] = Field(None, ge=1, le=20000)
    panel_height_px: Optional[int] = Field(None, ge=1, le=20000)
    min_level: Literal["WARN", "INFO"] = Field("WARN")


@mcp.tool(name="te2000_design_check", annotations=_ann("Design check"), **_TOOL_OPTIONS)
@_wrap
def te2000_design_check(params: DesignIn) -> str:
    """Check pages against house design rules: touch target size, font size, text contrast (WCAG ratio), controls reaching beyond their parent, overlapping operable controls, alarm colours used as decoration, gradients / shadows, number of colours and font sizes. Three profiles. These are house rules, not a standards certificate; 'coverage' says how much could be checked (sizes in %, theme colours and bound values cannot). Read-only."""
    prof = design.load_profile(params.profile)
    size = (params.page_width, params.page_height) if params.page_width and params.page_height else None
    ppm = None
    if params.panel_diagonal_inch and params.panel_width_px and params.panel_height_px:
        ppm = design.panel_px_per_mm(params.panel_width_px, params.panel_height_px, params.panel_diagonal_inch)
    files = collect_files([resolve_in_roots(p) for p in params.paths])
    findings, cov = [], {}
    for f in files:
        r = design.check_file(f, prof, size, ppm)
        findings += r["findings"]
        for k, v in r["coverage"].items():
            cov[k] = cov.get(k, 0) + v
    counts = {lv: sum(x.level == lv for x in findings) for lv in ("WARN", "INFO")}
    shown = [x for x in findings if params.min_level == "INFO" or x.level == "WARN"]
    data = {"profile": params.profile, "thresholds": prof, "files": len(files), "px_per_mm": ppm, "counts": counts, "coverage": cov,
            "findings": [x.dict() for x in shown]}
    md = [f"**Design check, profile '{params.profile}'" + (f" ({len(prof['_overrides'])} setting(s) overridden in te2000.design.user.json: "
                                                              f"{', '.join(prof['_overrides'])})" if prof.get("_overrides") else "")
          + f": {len(files)} file(s), {counts['WARN']} warning(s), {counts['INFO']} info**",
          f"Coverage: touch size checked on {cov.get('touch_checked', 0)} of {cov.get('operable', 0)} operable controls "
          f"({cov.get('touch_too_small', 0)} below the minimum; {cov.get('not_operable_now', 0)} more are hidden or disabled by a fixed value); "
          f"contrast on {cov.get('contrast_checked', 0)} texts ({cov.get('contrast_unknown_background', 0)} more have a theme-defined background, "
          f"{cov.get('contrast_unknown_text', 0)} more take their text colour from the theme or a binding); "
          f"{cov.get('font_checked', 0)} font sizes; bounds on {cov.get('bounds_checked', 0)} controls."
          + ("" if size else " Give page_width / page_height to check sizes set in % or by anchors.")]
    if not files:
        data["not_checked"] = "no page files found under the given paths"
        md.insert(0, "**NO PAGE FILES (.content, .view, .usercontrol, .partial) under the given paths: nothing was checked.**")
    md += [f"- `{x.level}` {x.file}:{x.line} [{x.rule}] {x.control}: {x.message}" for x in shown] or ["Nothing at this level."]
    return _out(data, params.response_format, "\n".join(md))


# ------------------------------------------------------------------------------------------------ tf1800

class VisScanIn(_In):
    paths: list[str] = Field(..., min_length=1, max_length=100, description="Files or folders; folders are searched for .TcVIS.")
    include_members: bool = Field(False, description="Also return every element's raw (member id, value) pairs. Several times longer; use it for one file.")
    max_files: int = Field(10, ge=1, le=400, description="Most files to read in one call. One visualisation is about 30,000 characters of JSON and a result is held to 60,000, so ask for few files or use tf1800_find_elements.")


@mcp.tool(name="tf1800_scan_files", annotations=_ann("Read TF1800 visualisations"), **_TOOL_OPTIONS)
@_wrap
def tf1800_scan_files(params: VisScanIn) -> str:
    """Read TF1800 PLC HMI visualisations (.TcVIS): per file the element types and, per element, its type, name, texts, PLC variable expressions, colours, and every member the member map knows (by property path, or by inferred role), each with its evidence level. Read-only; this server does not write .TcVIS files."""
    files = tcvis.collect([resolve_in_roots(p) for p in params.paths])
    mmap = tf_members.MemberMap.load()
    out, bad = [], []
    for f in files[:params.max_files]:
        try:
            v = tcvis.parse_file(f)
            s = tcvis.summary(v, params.include_members)
            for el, raw in zip(s["elements"], v["elements"]):
                el["known"] = [m for m in tf_members.label_members(raw, mmap) if m["evidence"]]
                el["unknown_members"] = len(raw["members"]) - len(el["known"])
            out.append(s)
        except tcvis.TcVisError as e:
            bad.append(str(e))
    data = {"files_found": len(files), "files_read": len(out), "unreadable": bad, "visualisations": out}
    md = [f"**{len(out)} of {len(files)} visualisation(s) read**" + (f", {len(bad)} unreadable" if bad else "")]
    for v in out:
        md.append(f"- **{v['name']}** ({Path(v['file']).name}): {v['element_count']} element(s), background {v['background_color']}: "
                  + ", ".join(f"{k} {n}" for k, n in list(v["element_types"].items())[:10]))
        for e in v["elements"][:25]:
            bits = ([f"variables {', '.join(e['expressions'][:4])}"] if e["expressions"] else []) + ([f"texts {', '.join(repr(t) for t in e['texts'][:4])}"] if e["texts"] else [])
            md.append(f"    {e['identifier']} {e['type']}" + (": " + "; ".join(bits) if bits else ""))
            known = [f"{m['name'] or m['role']}={m['value']} [{m['evidence']}]" for m in e["known"][:12]]
            if known:
                md.append(f"        known: {', '.join(known)}; {e['unknown_members']} member(s) not known yet")
        if len(v["elements"]) > 25:
            md.append(f"    ... {len(v['elements']) - 25} more element(s): read this file alone with response_format=json, or use tf1800_find_elements")
    if len(files) > len(out) + len(bad):
        md.append(f"**{len(files) - len(out) - len(bad)} more file(s) not read (max_files={params.max_files}).**")
    return _out(data, params.response_format, "\n".join(md))


class VisFindIn(_In):
    paths: list[str] = Field(default_factory=list, max_length=100, description="Files or folders. Empty = the folders of TWINCAT_VISU_EXAMPLES.")
    element_type: str = Field("", max_length=80, description="Part of the element type or name: 'Button', 'Lamp', 'Textfield'.")
    text: str = Field("", max_length=120, description="Text or variable name the element holds.")
    limit: int = Field(30, ge=1, le=200)


@mcp.tool(name="tf1800_find_elements", annotations=_ann("Find TF1800 elements"), **_TOOL_OPTIONS)
@_wrap
def tf1800_find_elements(params: VisFindIn) -> str:
    """Find elements in TF1800 visualisations (.TcVIS) by element type and / or by a text or PLC variable they hold, in the given folders or in the example folders. Read-only."""
    from .te2000.examples import source_roots
    roots = [resolve_in_roots(p) for p in params.paths] if params.paths else [p for n, p in source_roots().items() if n != "beckhoff-te2000-client-samples"]
    if not roots:
        raise ValueError("No folders to search: give paths, or set the example folders (TWINCAT_VISU_EXAMPLES, in the plugin the option "
                         "'Example repositories folder') to folders that hold .TcVIS files and restart the server.")
    r = tcvis.find(tcvis.collect(roots), params.element_type, params.text, params.limit)
    md = [f"**{r['total']} element(s)** in {r['files']} file(s)" + (f" ({r['unreadable']} unreadable)" if r["unreadable"] else "")]
    md += [f"- {Path(h['file']).name} `{h['identifier']}` {h['type']}: variables {h['expressions'] or '-'}, texts {h['texts'] or '-'}" for h in r["hits"]]
    return _out(r, params.response_format, "\n".join(md))


class VisDiffIn(_In):
    first: str = Field(..., description=".TcVIS file before the change.")
    second: str = Field(..., description=".TcVIS file after the change.")


@mcp.tool(name="tf1800_diff_files", annotations=_ann("Diff two TF1800 visualisations"), **_TOOL_OPTIONS)
@_wrap
def tf1800_diff_files(params: VisDiffIn) -> str:
    """Compare two .TcVIS files element by element and list the numeric member ids whose value differs. Purpose: find out which id is which property - save a visualisation, change ONE property of ONE element in TcXaeShell (for example X from 100 to 110), save under another name, and diff the two. Read-only."""
    a, b = tcvis.parse_file(resolve_in_roots(params.first)), tcvis.parse_file(resolve_in_roots(params.second))
    d = tcvis.diff(a, b)
    mmap = tf_members.MemberMap.load()
    for c in d["changed"]:
        for m in c["members"]:
            e = mmap.get(m["member_id"], c["type"])
            m["name"], m["role"], m["evidence"] = (e.get("path"), e.get("role"), e["evidence"]) if e else (None, None, None)
    md = [f"**{len(d['changed'])} element(s) changed**, {d['same_elements']} the same, {len(d['only_in_first'])} only in the first, {len(d['only_in_second'])} only in the second"]
    for c in d["changed"]:
        md.append(f"- `{c['identifier']}` {c['type']}")
        md += [f"    member {m['member_id']}" + (f" ({m['name'] or m['role']}, {m['evidence']})" if m["evidence"] else " (not known yet)")
               + f": {m['before']} -> {m['after']}" for m in c["members"][:40]]
    return _out(d, params.response_format, "\n".join(md))


class MapIn(_In):
    member_id: Optional[int] = Field(None, ge=0, le=4294967295, description="Look up one member id.")
    path: str = Field("", max_length=200, description="Property path, e.g. 'm_StaticPosition.iX': gives its member id (CRC-32) and what is known about it.")
    element_type: str = Field("", max_length=80, description="Only entries seen in this element type, e.g. 'VisuFbElemSimple'.")
    evidence: Optional[Literal["DESIGNER", "PROBE", "DIFF", "DECODED", "DICTIONARY", "INFERRED"]] = None
    limit: int = Field(40, ge=1, le=500)


@mcp.tool(name="tf1800_member_map", annotations=_ann("TF1800 member map"), **_TOOL_OPTIONS)
@_wrap
def tf1800_member_map(params: MapIn) -> str:
    """What is known about the members of TF1800 visual elements. A member id is the CRC-32 of the property's path in the element's function block (crc32('m_StaticPosition.iX') = 1649127785). Each entry has an evidence level: DESIGNER > PROBE > DIFF > DECODED (named by the files' own type nodes) > DICTIONARY (guessed path whose hash matches) > INFERRED (role from values, no path). Only DECODED and stronger may ever be written. Read-only."""
    mmap = tf_members.MemberMap.load()
    stats = tf_members.packaged_map().get("stats", {})
    if params.path:
        mid = tf_members.member_id(params.path)
        e = mmap.get(mid, params.element_type)
        data = {"path": params.path, "member_id": mid, "entry": e}
        return _out(data, params.response_format, f"`{params.path}` -> member id **{mid}**; " + (f"known: {e.get('path') or e.get('role')} [{e['evidence']}]" if e else "not seen in the corpus or the map"))
    rows = [e for e in mmap.entries.values()
            if (params.member_id is None or e["id"] == params.member_id)
            and (not params.evidence or e["evidence"] == params.evidence)
            and (not params.element_type or params.element_type.lower() in " ".join(e.get("element_types", [])).lower() or e.get("element_type", "").lower() == params.element_type.lower())]
    rows.sort(key=lambda e: (tf_members.RANK[e["evidence"]], -e.get("uses", 0)))
    data = {"counts": mmap.counts(), "corpus": stats, "entries": rows[:params.limit], "total": len(rows)}
    md = [f"**Member map:** " + ", ".join(f"{k} {v}" for k, v in mmap.counts().items()),
          f"Corpus: {stats.get('member_ids', '?')} member ids, {round(100 * stats.get('uses_covered', 0), 1)} % of their uses named or given a role."]
    md += [f"- {e['id']} [{e['evidence']}] {e.get('path') or e.get('role')}" + (f" (in {e['element_type']})" if e.get("element_type") else "")
           + (f" - {e.get('uses', 0)} uses, e.g. {', '.join(map(str, e.get('samples', [])[:3]))}" if e.get("uses") else "") for e in rows[:params.limit]]
    if not rows:
        # an unknown member id gave only the counts, as if the call had not been understood (second end-to-end
        # test, note 7)
        asked = [f"member id {params.member_id}" if params.member_id is not None else "",
                 f"element type '{params.element_type}'" if params.element_type else "", f"evidence {params.evidence}" if params.evidence else ""]
        data["note"] = "No entry matches " + (", ".join(a for a in asked if a) or "these filters") + ": not seen in the corpus or the map."
        md.append(data["note"])
    elif len(rows) > params.limit:
        md.append(f"**{len(rows) - params.limit} more not shown: call again with a higher limit (up to 500) or a filter.**")
    return _out(data, params.response_format, "\n".join(md))


class SheetIn(_In):
    sheet: str = Field("", max_length=40, description="Sheet name (rectangle, button, textfield, lamp, image). Empty = list the sheets.")


@mcp.tool(name="tf1800_probe_sheet", annotations=_ann("TF1800 probe sheet"), **_TOOL_OPTIONS)
@_wrap
def tf1800_probe_sheet(params: SheetIn) -> str:
    """The probe sheet for one element kind: the values Ryan types into its properties in TcXaeShell. Every value is unique, so the saved .TcVIS shows which member id holds which property. This is how member ids become PROBE evidence, the level needed before anything is written. Read-only."""
    sheets = tf_members.probe_sheets()
    if not params.sheet:
        data = {"note": sheets["note"], "sheets": {k: {"toolbox": v["toolbox"], "element_type": v["element_type"], "properties": len(v["properties"])} for k, v in sheets["sheets"].items()}}
        return _out(data, params.response_format, sheets["note"] + "\n" + "\n".join(f"- **{k}**: {v['toolbox']} ({v['element_type']}), {len(v['properties'])} properties" for k, v in sheets["sheets"].items()))
    sh = sheets["sheets"].get(params.sheet.lower())
    if sh is None:
        raise ValueError(f"No probe sheet '{params.sheet}'. Sheets: {', '.join(sheets['sheets'])}")
    def show(v):
        return f"RGB {v['r']}, {v['g']}, {v['b']}" if isinstance(v, dict) else repr(v)
    md = [f"## Probe sheet '{params.sheet}': {sh['toolbox']}", sheets["note"], ""] + [f"- {p['property']}: {show(p['value'])}" for p in sh["properties"]]
    return _out({"sheet": params.sheet, **sh}, params.response_format, "\n".join(md))


class ProbeIn(_In):
    file: str = Field(..., description="The saved probe .TcVIS.")
    sheet: str = Field(..., max_length=40, description="Sheet the values were typed from.")
    identifier: str = Field("", max_length=60, description="Element to read (e.g. GenElemInst_1). Empty = the only element of the sheet's type.")


@mcp.tool(name="tf1800_probe_check", annotations=_ann("Check a TF1800 probe file"), **_TOOL_OPTIONS)
@_wrap
def tf1800_probe_check(params: ProbeIn) -> str:
    """Read a probe .TcVIS saved in TcXaeShell and report, per property of the sheet, which member id holds the typed value (found / ambiguous / missing), and what the map knew before. Read-only: storing the result is a human step (python -m twincat_visu_mcp tf1800-probe <file> --sheet <name> --save)."""
    sh = tf_members.probe_sheets()["sheets"].get(params.sheet.lower())
    if sh is None:
        raise ValueError(f"No probe sheet '{params.sheet}'.")
    v = tcvis.parse_file(resolve_in_roots(params.file))
    el = _probe_element(v, sh["element_type"], params.identifier)
    res = tf_members.match_probe(el, sh["properties"])
    mmap = tf_members.MemberMap.load()
    for r in res:
        before = mmap.get(r["ids"][0], el["type"]) if r["status"] == "found" else None
        r["map_before"] = {"label": before.get("path") or before.get("role"), "evidence": before["evidence"]} if before else None
    counts = {k: sum(r["status"] == k for r in res) for k in ("found", "ambiguous", "missing")}
    refusals = tf_members.probe_refusals(res, el["type"], sh)
    md = [f"**Probe {Path(params.file).name}, element {el['identifier']} ({el['type']}): {counts['found']} found, {counts['ambiguous']} ambiguous, {counts['missing']} missing**"]
    md += [f"- {r['property']}: {r['status']}" + (f" -> member {r['ids'][0]}" + (f" (map had: {r['map_before']['label']} [{r['map_before']['evidence']}])" if r["map_before"] else " (new)") if r["status"] == "found" else f" {r['ids']}" if r["ids"] else "") for r in res]
    md += [f"- CHECK FAILED: {x}" for x in refusals]
    md.append("**This file does not prove the sheet's properties: `--save` will refuse it.** Correct the probe visualisation in TcXaeShell and save it again."
              if refusals else "Store the found ones: `python -m twincat_visu_mcp tf1800-probe <file> --sheet " + params.sheet + " --save`")
    return _out({"element": el["identifier"], "element_type": el["type"], "counts": counts, "save_refused_because": refusals, "results": res},
                params.response_format, "\n".join(md))


def _probe_element(v: dict[str, Any], element_type: str, identifier: str) -> dict[str, Any]:
    """The element a probe reads: by identifier, else the only element of the expected type."""
    if identifier:
        el = next((e for e in v["elements"] if e["identifier"] == identifier), None)
        if el is None:
            raise ValueError(f"No element '{identifier}'. Elements: {', '.join(e['identifier'] for e in v['elements'])}")
        return el
    cands = [e for e in v["elements"] if e["type"].lower() == element_type.lower()]
    if len(cands) != 1:
        raise ValueError(f"{len(cands)} element(s) of type {element_type} in the file; give identifier. Elements: "
                         + ", ".join(f"{e['identifier']} ({e['type']})" for e in v["elements"]))
    return cands[0]


# ----------------------------------------------------------------------------------------------- lessons

class LList(_In):
    status: Optional[Literal["pending", "promoted", "suspected", "rejected"]] = None


@mcp.tool(name="te2000_lessons_list", annotations=_ann("List lessons"), **_TOOL_OPTIONS)
@_wrap
def te2000_lessons_list(params: LList) -> str:
    """List TE2000 lessons (mistakes and what works). 'promoted' lessons hold; 'rejected' ones were disproved by Beckhoff's packages or Designer-written files and are kept for the record. Read-only."""
    ls = lessons_store.list_lessons("te2000", params.status)
    md = [f"- **{x['id']}** [{x['status']}/{x['evidence']}] {x['title']}"
          + (f"\n  note: {x['note_2026_12_05']}" if x.get("note_2026_12_05") else f"\n  wrong: {x['wrong']}\n  right: {x['right']}") for x in ls]
    if not md:
        md = [f"No lessons{' with status ' + params.status if params.status else ''}."]
    return _out(ls, params.response_format, "\n".join(md))


class LAdd(_In):
    title: str = Field(..., min_length=8, max_length=200)
    wrong: str = Field(..., min_length=1, max_length=1000, description="What was done (the mistake).")
    right: str = Field(..., min_length=1, max_length=1000, description="What works.")
    evidence: Literal["VERIFIED", "INFERRED"] = Field(..., description="VERIFIED only if a page loaded in the Designer or a real Designer error shows it.")
    source: str = Field(..., min_length=3, max_length=300, description="The file / error text it came from.")


@mcp.tool(name="te2000_lessons_add_pending", annotations=_ann("Log a pending lesson", read_only=False, idempotent=False), **_TOOL_OPTIONS)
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


@mcp.resource("visu://te2000/design-profiles")
def res_design() -> str:
    """Thresholds of the three design profiles (with the user's overrides)."""
    return json.dumps({n: design.load_profile(n) for n in design.PROFILES}, indent=2)


@mcp.resource("visu://te2000/lessons")
def res_lessons() -> str:
    """Lessons that hold."""
    return json.dumps(lessons_store.list_lessons("te2000", "promoted"), indent=2)


def run() -> None:
    mcp.run(transport="stdio")
