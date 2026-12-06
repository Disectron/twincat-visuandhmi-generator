"""Spec -> page builder.

The model never writes TE2000 markup by hand. It writes a spec (controls + properties); this module checks
every control and property against the ingested schema and then writes the file in the Designer's format.

Spec
  {
    "file_name": "Alarms.content",
    "root":  { "id": "Alarms", "props": {"width": 1720, "height": 1008} },      # type implied by the extension
    "controls": [
      { "type": "TcHmiTextblock", "id": "alm_title",
        "props": { "left": 24, "top": 16, "width": 300, "height": 28, "text": "Active alarms",
                   "text-font-size": 20, "text-font-weight": "Bold",
                   "text-color": {"color": "rgba(240, 240, 240, 1)"} } },
      { "type": "TcHmiContainer", "id": "alm_card", "props": {...}, "children": [ ...controls... ] },
      { "type": "TcHmiHtmlHost", "id": "alm_note", "props": {...}, "html": "<p>free HTML</p>" }
    ]
  }

Property keys may be the attribute name ("data-tchmi-text"), its short form ("text"), or the property name
("Text"). Scalars become attribute text (booleans as True/False); objects and arrays become JSON script
blocks; a string holding a binding expression (%s%PLC1.MAIN.x%/s%) is written as attribute text.

A .usercontrol spec may also carry "parameters" (see usercontrol.py); the builder then returns the text of
the X.usercontrol.json file that belongs beside it. On a TcHmiUserControlHost, properties the host itself does
not define are the parameters of the hosted user control: they are written as given, and checked against the
user control's parameter list when the caller supplies it (`user_controls`).

Every problem is collected and reported together; nothing is written unless the spec is clean.

Version history
  2.0  2026-12-05  Replaces generate.py (four hard-coded control types) with a schema-driven builder for
                   every control in the ingested packages.
  2.1  2026-12-05  User controls: "parameters" -> X.usercontrol.json text, %pp% expressions checked against
                   them (PARAM), parameters on TcHmiUserControlHost passed through and checked (found in the
                   corpus: 337 of 338 user controls have the parameter file, the 2.0 builder wrote none).
  2.2  2026-12-06  Adversarial review 2026-12-06, batch 2:
                   - a binding is taken as one only when it is the whole value (schema.is_binding, C-F1);
                   - on a user-control host a key that names a declared parameter goes to the parameter even
                     when it also resolves to a host property (C-F2), and a parameter key must look like an
                     attribute name (B-F9: a key holding markup was written into the tag);
                   - 'html' of a TcHmiHtmlHost must be balanced markup: it can no longer close its host (C-F7);
                   - file names and ids are matched to their end (a trailing newline passed, B-F10).
  2.3  2026-12-06  Batch 3 (E-F7): build() takes the ids that need no page prefix (house.json "unprefixed_ids").
  2.4  2026-12-06  An empty text for a property whose type does not take one is left out with an INFO EMPTY
                   finding (the control uses its default), as spec.py and the linter already treat it. Before,
                   the build was refused, also for Beckhoff's own default (TcHmiImage src = "", type Path with
                   minLength 1), found by the package sweep (tests/test_package_sweep.py).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from . import usercontrol as uc
from .lint import PARAM_HOSTS, ROOT_FOR_EXT, Finding, lint_page, malformed_binding
from .page import Control, Page, Raw, Script, emit, parse_text
from .schema import SchemaDB, is_binding, to_literal

FILE_NAME = re.compile(r"^[A-Za-z0-9_\-]+\.(content|view|usercontrol)\Z")
ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*\Z")
# a leading underscore occurs in real projects (data-tchmi-_reload); measured on 2,533 Designer-written pages
PARAM_ATTR = re.compile(r"^data-tchmi-[a-z0-9_][a-z0-9_\-]*\Z")
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
HTML_HOSTS = {"TcHmi.Controls.System.TcHmiHtmlHost"}
CONTROL_TAG = re.compile(r"<[A-Za-z][^<>]*\bdata-tchmi-type\s*=")   # a real control tag, not escaped sample text
TARGET_UC = "data-tchmi-target-user-control"
SPEC_KEYS = {"file_name", "root", "controls", "parameters", "description"}


class SpecError(ValueError):
    """Raised with every problem found in the spec, one per line."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Spec rejected:\n- " + "\n- ".join(problems))


def _host_param(key: str) -> str:
    k = key.strip().lower()
    return k if k.startswith("data-tchmi-") else "data-tchmi-" + k


def _hosted(db: SchemaDB, full: str, props: dict[str, Any], user_controls: Optional[dict[str, set[str]]]) -> tuple[Optional[str], Optional[set[str]]]:
    """(target path, declared parameter names or None when unknown) for a TcHmiUserControlHost."""
    target = next((v for k, v in props.items() if db.attr_by_any_name(full, k) == TARGET_UC and isinstance(v, str)), None)
    if target is None or user_controls is None:
        return target, None
    t = target.replace("\\", "/").lower().lstrip("./")
    hit = next((v for k, v in user_controls.items() if k == t or k.endswith("/" + t)), None)
    return target, hit


def _props(db: SchemaDB, full: str, cid: str, props: dict[str, Any], problems: list[str],
           attrs_out: dict[str, str], scripts_out: list[Script],
           user_controls: Optional[dict[str, set[str]]] = None, notes: Optional[list[tuple[str, str]]] = None) -> None:
    """`notes` collects (control id, text) of what was accepted but changed: an empty text left out."""
    attrs = db.attributes(full)
    stype = full.rsplit(".", 1)[-1]
    is_host = full in PARAM_HOSTS
    target, declared = _hosted(db, full, props, user_controls) if is_host else (None, None)
    for key, value in props.items():
        name = db.attr_by_any_name(full, key)
        if is_host and declared is not None and _host_param(key) in declared and key.lower() not in attrs:
            name = None       # a declared parameter wins over a host property that merely resolves from the same key
        if name is None and is_host:
            # A parameter of the hosted user control: the host's own definition cannot know it.
            pname = _host_param(key)
            if not PARAM_ATTR.match(pname):
                problems.append(f"{cid}: '{key[:60]}' is not a parameter name (letters, digits, '-' and '_' only)")
            elif pname in attrs_out or any(s.target == pname for s in scripts_out):
                problems.append(f"{cid}: parameter {pname} is given twice")
            elif declared is not None and pname not in declared:
                problems.append(f"{cid}: '{key}' is not a parameter of {target} (declared: {', '.join(sorted(declared)) or 'none'})")
            elif isinstance(value, str) and malformed_binding(value):
                problems.append(f"{cid}: {pname} has a malformed binding expression: {value[:80]}")
            elif isinstance(value, (dict, list)):
                scripts_out.append(Script.of(pname, value))
            elif value is not None:
                attrs_out[pname] = to_literal(value)
            continue
        if name is None:
            import difflib
            near = difflib.get_close_matches("data-tchmi-" + key.lower().replace("data-tchmi-", ""), list(attrs), n=3, cutoff=0.6)
            problems.append(f"{cid}: '{key}' is not a property of {stype}" + (f" (closest: {', '.join(near)})" if near else ""))
            continue
        if name in ("id", "data-tchmi-type"):
            problems.append(f"{cid}: set '{key}' with the control's own id/type fields, not in props")
            continue
        d = attrs[name]
        if name in attrs_out or any(s.target == name for s in scripts_out):
            problems.append(f"{cid}: property {name} is given twice")
            continue
        if value is None:
            continue  # unset: leave the control's default
        tname = d["type"].rsplit("/", 1)[-1]
        if isinstance(value, str) and malformed_binding(value):
            problems.append(f"{cid}: {name} has a malformed binding expression: {value[:80]}")
            continue
        if is_binding(value):
            if not d["bindable"]:
                problems.append(f"{cid}: {name} is not bindable")
            else:
                attrs_out[name] = value
            continue
        if isinstance(value, (dict, list)):
            schema, known = db.type_schema(d["type"])
            if name == "data-tchmi-trigger":
                errs = db.check_trigger_list(value)   # Beckhoff's TriggerList schema does not match Designer output
            else:
                errs = db.validate(value, schema) if known else []
            if errs:
                problems.append(f"{cid}: {name} does not fit {tname}: {errs[0]}")
            elif known and not (db.kinds(d["type"]) & {"object", "array", "any"}):
                problems.append(f"{cid}: {name} is a {tname} and takes a plain value, not an object/array")
            else:
                scripts_out.append(Script.of(name, value))
            continue
        literal = to_literal(value)
        errs = db.check_literal(literal, d["type"])
        if errs and literal == "":
            # An empty text means "no value" to the framework: Beckhoff ships it as default for types that reject
            # it (TcHmiImage src: Path, minLength 1). Left out, the control's default holds, which is what the
            # linter (EMPTY) and spec.py say an empty attribute does.
            if notes is not None:
                notes.append((cid, f"{name}=\"\" left out: an empty text does not fit {tname}, so the control uses its default"))
            continue
        if errs:
            problems.append(f"{cid}: {name}={literal!r} does not fit {tname}: {errs[0].replace('$: ', '')}")
        else:
            attrs_out[name] = literal


def _fragment_problem(fragment: str) -> Optional[str]:
    """None when the HTML fragment is balanced; otherwise what is wrong. A fragment with an end tag too many
    would close its host control and put the rest of it into the parent (review C-F7)."""
    from html.parser import HTMLParser

    class Depth(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.stack: list[str] = []
            self.problem: Optional[str] = None

        def handle_starttag(self, tag, attrs):
            if tag not in VOID_TAGS:
                self.stack.append(tag)

        def handle_endtag(self, tag):
            if tag in VOID_TAGS or self.problem:
                return
            if not self.stack:
                self.problem = f"has a closing </{tag}> without an opening tag; it would close the host control"
            elif self.stack[-1] != tag:
                self.problem = f"closes </{tag}> where </{self.stack[-1]}> is open"
            else:
                self.stack.pop()

    d = Depth()
    d.feed(fragment)
    d.close()
    if d.problem:
        return d.problem
    if d.stack:
        return f"leaves <{d.stack[-1]}> open"
    if "<!--" in fragment and "-->" not in fragment.split("<!--", 1)[1]:
        return "has an unclosed comment"
    return None


def _control(db: SchemaDB, spec: dict[str, Any], problems: list[str], seen: dict[str, str], known_ids: set[str],
             parent: Optional[Control], forced_type: Optional[str] = None,
             user_controls: Optional[dict[str, set[str]]] = None, notes: Optional[list[tuple[str, str]]] = None) -> Optional[Control]:
    cid = spec.get("id")
    if not isinstance(cid, str) or not ID.match(cid or ""):
        problems.append(f"control id {cid!r} is missing or invalid (letters, digits, _ and -, not starting with a digit)")
        cid = str(cid)
    elif cid in seen:
        problems.append(f"{cid}: id is used twice in this spec")
    elif cid in known_ids:
        problems.append(f"{cid}: id already exists in another file of the project")
    seen[cid] = "spec"
    try:
        full = db.resolve_control(forced_type or spec.get("type") or "")
    except ValueError as e:
        problems.append(f"{cid}: {e} Ingest the package that provides it, or check the name.")
        return None
    unknown = set(spec) - {"type", "id", "props", "children", "html"}
    if unknown:
        problems.append(f"{cid}: unknown spec key(s) {sorted(unknown)} (allowed: type, id, props, children, html)")
    c = Control({"id": cid, "data-tchmi-type": full}, parent=parent)
    scripts: list[Script] = []
    props = spec.get("props") or {}
    if not isinstance(props, dict):
        problems.append(f"{cid}: props must be an object")
        props = {}
    _props(db, full, cid, props, problems, c.attrs, scripts, user_controls, notes)
    c.items.extend(scripts)
    if spec.get("html") is not None:
        if full not in HTML_HOSTS:
            problems.append(f"{cid}: 'html' is only allowed on TcHmiHtmlHost")
        elif CONTROL_TAG.search(str(spec["html"])):
            problems.append(f"{cid}: 'html' must not contain TE2000 controls; use children on a container instead")
        elif _fragment_problem(str(spec["html"])):
            problems.append(f"{cid}: 'html' {_fragment_problem(str(spec['html']))}")
        else:
            c.items.append(Raw(str(spec["html"]).strip()))
    kids = spec.get("children") or []
    if kids and "TcHmi.Controls.System.TcHmiContainerControl" not in db.base_chain(full):
        problems.append(f"{cid}: {full.rsplit('.', 1)[-1]} is not a container and cannot have children")
    for k in kids:
        child = _control(db, k, problems, seen, known_ids, c, user_controls=user_controls, notes=notes) if isinstance(k, dict) else None
        if child is not None:
            c.items.append(child)
    return c


def build(spec: dict[str, Any], db: SchemaDB, known_ids: Optional[set[str]] = None,
          expected_size: Optional[tuple[int, int]] = None, prefix: Optional[str] = None,
          user_controls: Optional[dict[str, set[str]]] = None, companion_schema: Optional[str] = None,
          unprefixed: tuple[str, ...] = ()) -> dict[str, Any]:
    """Validate the spec and return {"text", "findings", "errors", "bindings", "ids", "companion", "parameters"}.

    user_controls     '<path of X.usercontrol, lower case>' -> its parameter attribute names. When given,
                      parameters set on a TcHmiUserControlHost are checked against the hosted user control.
    companion_schema  value for "$schema" in the X.usercontrol.json (see usercontrol.schema_ref_for).
    unprefixed        ids that need no page prefix (house.json "unprefixed_ids": MainRegion ...); without it the
                      builder noted PREFIX for ids the linter accepts (review E-F7).
    "companion" is the X.usercontrol.json text for a .usercontrol spec, otherwise None.
    Raises SpecError. Never writes."""
    problems: list[str] = []
    name = spec.get("file_name")
    if not isinstance(name, str) or not FILE_NAME.match(name):
        raise SpecError(["file_name must look like Alarms.content, Desktop.view or Valve.usercontrol"])
    unknown = set(spec) - SPEC_KEYS
    if unknown:
        problems.append(f"unknown spec key(s) {sorted(unknown)} (allowed: {sorted(SPEC_KEYS)})")
    ext = "." + name.rsplit(".", 1)[1]
    parameters: list[dict[str, Any]] = []
    if ext == ".usercontrol":
        parameters, pp = uc.normalise(spec.get("parameters"), db)
        problems += pp
    elif spec.get("parameters"):
        problems.append("'parameters' is only allowed in a .usercontrol spec")
    root_spec = dict(spec.get("root") or {})
    root_spec.setdefault("id", Path(name).stem)
    root_spec["children"] = list(spec.get("controls") or []) + list(root_spec.get("children") or [])
    seen: dict[str, str] = {}
    notes: list[tuple[str, str]] = []
    root = _control(db, root_spec, problems, seen, known_ids or set(), None, forced_type=ROOT_FOR_EXT[ext],
                    user_controls=user_controls, notes=notes)
    if problems or root is None:
        raise SpecError(problems or ["root control could not be built"])
    text = emit(Page(name, [root]))
    page = parse_text(text, name)
    findings: list[Finding] = lint_page(page, ext, db, {}, prefix, expected_size, unprefixed)
    by_id = {c.id: c for c in page.controls() if c.id}
    for cid, note in notes:
        c = by_id.get(cid)
        findings.append(Finding("INFO", "EMPTY", name, c.line if c else 1, c.label if c else cid, note))
    used = uc.used_parameters(text)
    if ext == ".usercontrol":
        declared = {p["propertyName"] for p in parameters}
        for pn in sorted(used - declared):
            findings.append(Finding("WARN", "PARAM", name, 1, "-", f"%pp%{pn}%/pp% is used but '{pn}' is not in this user "
                                    f"control's parameters ({', '.join(sorted(declared)) or 'none declared'})"))
        for pn in sorted(declared - used):
            findings.append(Finding("INFO", "PARAM", name, 1, "-", f"parameter '{pn}' is declared but no %pp%{pn}%/pp% expression uses it"))
    elif used:
        findings.append(Finding("WARN", "PARAM", name, 1, "-", f"%pp% expressions ({', '.join(sorted(used))}) only work inside a .usercontrol"))
    errors = [f for f in findings if f.level == "ERROR"]
    from .manifest import extract
    companion = uc.companion_text(parameters, companion_schema, str(spec.get("description") or "")) if ext == ".usercontrol" else None
    return {"text": text, "findings": findings, "errors": errors, "bindings": extract(page),
            "ids": sorted(c.id for c in page.controls() if c.id), "companion": companion, "parameters": parameters}
