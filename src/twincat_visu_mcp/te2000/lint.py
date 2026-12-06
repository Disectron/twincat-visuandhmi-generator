"""Schema-driven linter for TE2000 pages.

Rules come from Beckhoff's control definitions (see schema.py), not from hand-written lessons.
Without an ingested schema only the structural rules run and one NOSCHEMA notice is added.

Severity
  ERROR  the framework will reject or ignore this (unknown attribute on a known control, wrong value,
         broken JSON, duplicate id, malformed binding expression).
  WARN   suspicious, or cannot be checked (control type from a package that was not ingested).
  INFO   worth knowing, never a defect.

Rule ids
  STRUCT    no controls / unclosed markup            ROOT      root type does not fit the file extension
  ID        missing id                               DUPID     id used twice (file or project)
  TYPE      control type not in the schema           ATTR      attribute not defined for this control
  VALUE     literal does not fit the attribute's type (wrong enum member, text where a number belongs)
  JSON      script block is not valid JSON           SHAPE     JSON value has the wrong type/enum (WARN)
  BIND      malformed binding expression             NOBIND    binding on a non-bindable attribute
  EVENT     trigger uses an event the control lacks    TRIGGER   trigger block has the wrong outer structure

  Calibration on 641 Designer-written 1.14 pages removed two candidate rules: "read-only attribute set"
  (the Designer sets data-tchmi-target-user-control, which is flagged read-only) and "-unit without value"
  (the Designer writes units alone all the time). SHAPE is a WARN because Beckhoff's type schemas are
  stricter than the files the Designer itself writes.
  FOREIGN   non-TE2000 attribute on a control (style=, class=, data-tchmi-id)
  LEGACY    self-named marker from old Designer versions (INFO)      EMPTY   attribute with an empty value (WARN)
  SIZE      .content root size differs from the region it is shown in (only when a size is given)
  PREFIX    id lacks the page prefix (only when a prefix is given)

Version history
  2.0  2026-12-05  Rewritten on top of schema.py/page.py. The L1-L11 rule set of 1.x is retired: several of
                   those rules were wrong for TE2000 1.14 (units are optional, containers nest, class-names
                   and hex colours are valid, TcHmiRegion is a System control).
  2.1  2026-12-06  collect_files() refuses a path that does not exist, in this server's words. Before, the path
                   went on to be opened and the answer was the raw "[Errno 2] No such file or directory"
                   (second end-to-end test, note 6).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

from .page import EXT, Control, Page, parse_file
from .schema import BINDING, SchemaDB, binding_note

ROOT_FOR_EXT = {
    ".view": "TcHmi.Controls.System.TcHmiView",
    ".content": "TcHmi.Controls.System.TcHmiContent",
    ".usercontrol": "TcHmi.Controls.System.TcHmiUserControl",
    ".partial": None,
}
# Controls whose extra attributes are parameters defined elsewhere (the hosted user control).
PARAM_HOSTS = {"TcHmi.Controls.System.TcHmiUserControlHost"}
# Engineering-only attributes the Designer writes on roots; they are not control attributes.
DESIGNER_ATTRS = re.compile(r"^data-tchmi-creator-")
MARKER_TOKEN = re.compile(r"%/?[a-zA-Z]+%")
EVENT_REF = re.compile(r"^(?:%ctx%owner::Id[^%]*%/ctx%|(?P<id>[A-Za-z_][\w.-]*))(?P<ev>\.on[A-Za-z0-9]+)$")
SKIP_DIRS = {"Server", "node_modules", ".git", "bin", "obj", "Packages", "packages", ".hmipkgs"}


@dataclass
class Finding:
    level: str  # ERROR | WARN | INFO
    rule: str
    file: str
    line: int
    control: str
    message: str

    def text(self) -> str:
        return f"{self.level:5} {self.file}:{self.line}: [{self.rule}] {self.control}: {self.message}"

    def dict(self) -> dict[str, Any]:
        return asdict(self)


def malformed_binding(value: str) -> bool:
    """True when marker tokens remain after removing every well-formed %x%...%/x% expression."""
    if "%" not in value:
        return False
    rest, prev = value, None
    while prev != rest:
        prev = rest
        rest = BINDING.sub("", rest)
    return bool(MARKER_TOKEN.search(rest))


def lint_page(
    p: Page,
    suffix: str,
    db: Optional[SchemaDB],
    ids: dict[str, str],
    prefix: Optional[str] = None,
    expected_size: Optional[tuple[int, int]] = None,
    unprefixed: tuple[str, ...] = (),
) -> list[Finding]:
    name = Path(p.path).name
    out: list[Finding] = []

    def add(level: str, rule: str, c: Optional[Control], line: int, msg: str) -> None:
        out.append(Finding(level, rule, name, line, c.label if c else "-", msg))

    root = p.root
    if root is None:
        add("ERROR", "STRUCT", None, 1, "no control (data-tchmi-type) found")
        return out
    for prob in p.problems:
        add("ERROR", "STRUCT", None, 1, prob)
    if db is None:
        add("INFO", "NOSCHEMA", None, 1, "no control schema ingested; only structural rules were checked")
    want = ROOT_FOR_EXT.get(suffix)
    if want and root.type != want:
        add("ERROR", "ROOT", root, root.line, f"root of a {suffix} file must be {want}, found {root.type}")
    if expected_size and suffix == ".content":
        w, h = root.attrs.get("data-tchmi-width"), root.attrs.get("data-tchmi-height")
        units = (root.attrs.get("data-tchmi-width-unit", "px"), root.attrs.get("data-tchmi-height-unit", "px"))
        if units == ("px", "px"):
            try:
                if (int(float(w)), int(float(h))) != expected_size:
                    add("WARN", "SIZE", root, root.line, f"root is {w}x{h} px, the region it is shown in is "
                                                         f"{expected_size[0]}x{expected_size[1]} px")
            except (TypeError, ValueError):
                add("INFO", "SIZE", root, root.line, "root has no fixed pixel size; cannot compare with the region")

    for c in p.controls():
        a, line = c.attrs, c.line
        if not c.id:
            add("ERROR", "ID", c, line, f"{c.stype} has no id")
        else:
            if c.id in ids:
                add("ERROR", "DUPID", c, line, f"id '{c.id}' is already used in {ids[c.id]}")
            else:
                ids[c.id] = name
            if prefix and c is not root and c.id not in unprefixed and not c.id.startswith(prefix + "_"):
                add("INFO", "PREFIX", c, line, f"id lacks the page prefix '{prefix}_'")
        for k in a:
            if k in ("style", "class", "data-tchmi-id"):
                add("WARN", "FOREIGN", c, line, f"'{k}' on a control is not a TE2000 attribute; the framework ignores it")
        for k, v in a.items():
            if malformed_binding(v):
                add("ERROR", "BIND", c, line, f"{k} has a malformed binding expression: {v[:80]}")
        for s in c.scripts:
            if not s.valid and not s.empty:
                add("ERROR", "JSON", c, s.line, f"script block for {s.target or '?'} is not valid JSON")
            if not s.target:
                add("ERROR", "JSON", c, s.line, "script block without data-tchmi-target-attribute")
        if db is None:
            continue
        if not db.has_control(c.type):
            add("WARN", "TYPE", c, line, f"{c.type} is not in the ingested schema (package not ingested, or a typo); "
                                         f"its attributes were not checked")
            continue
        attrs = db.attributes(c.type)
        complete = db.chain_complete(c.type)
        is_host = c.type in PARAM_HOSTS
        events = set(db.events(c.type))
        for k, v in a.items():
            if k in ("id", "data-tchmi-type", "data-tchmi-id") or not k.startswith("data-tchmi-") or DESIGNER_ATTRS.match(k):
                continue  # data-tchmi-id is already reported as FOREIGN
            d = attrs.get(k)
            if d is None:
                if is_host:
                    continue  # parameter of the hosted user control
                if v == "" and k == _legacy_marker(c.stype):
                    add("INFO", "LEGACY", c, line, f"{k} is a marker written by old Designer versions; it has no effect")
                elif complete:
                    add("ERROR", "ATTR", c, line, f"{k} is not an attribute of {c.stype}; the framework ignores it{_suggest(k, attrs)}")
                else:
                    add("WARN", "ATTR", c, line, f"{k} is not defined on {c.stype}; a base control is missing from the schema")
                continue
            note = None
            if BINDING.search(v):
                note = binding_note(v)           # None: the whole value is one expression
                if note is None:
                    if not d["bindable"]:
                        add("WARN", "NOBIND", c, line, f"{k} is not bindable but holds a binding expression")
                    continue
            errs = db.check_literal(v, d["type"])
            if errs and v == "":
                add("WARN", "EMPTY", c, line, f"{k} is empty; the control uses its default")
            elif errs:
                add("ERROR", "VALUE", c, line, f"{k}=\"{v[:60]}\" does not fit {_tname(d['type'])}: {errs[0].replace('$: ', '')}"
                                                + (f" ({note})" if note else ""))
            elif note:
                add("WARN", "BIND", c, line, f"{k}=\"{v[:60]}\": {note}; the text is shown as written")
        for s in c.scripts:
            if not s.valid or not s.target:
                continue
            d = attrs.get(s.target)
            if d is None:
                if is_host:
                    continue
                add("ERROR" if complete else "WARN", "ATTR", c, s.line,
                    f"{s.target} is not an attribute of {c.stype}{_suggest(s.target, attrs)}")
                continue
            schema, known = db.type_schema(d["type"])
            if s.target == "data-tchmi-trigger":
                errs = db.check_trigger_list(s.value)
                if errs:
                    add("WARN", "TRIGGER", c, s.line, errs[0] + (f" (+{len(errs) - 1} more)" if len(errs) > 1 else ""))
            elif known:
                errs = db.validate(s.value, schema)
                if errs:
                    add("WARN", "SHAPE", c, s.line, f"{s.target} does not fit {_tname(d['type'])}: {errs[0]}"
                                                     + (f" (+{len(errs) - 1} more)" if len(errs) > 1 else ""))
            if s.target == "data-tchmi-trigger" and isinstance(s.value, list):
                for t in s.value:
                    ev = t.get("event") if isinstance(t, dict) else None
                    m = EVENT_REF.match(ev) if isinstance(ev, str) else None
                    if m and (m.group("id") in (None, c.id)) and m.group("ev") not in events:
                        add("WARN", "EVENT", c, s.line, f"{c.stype} has no event '{m.group('ev')}' "
                                                        f"(has: {', '.join(sorted(events)[:8])}...)")
    return out


def _legacy_marker(stype: str) -> str:
    """TcHmiHtmlHost -> data-tchmi-html-host (old Designer versions wrote the control's own name as an attribute)."""
    core = stype[5:] if stype.startswith("TcHmi") else stype
    return "data-tchmi-" + re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", core).lower()


def _tname(type_ref: str) -> str:
    return type_ref.rsplit("/", 1)[-1]


def _suggest(k: str, attrs: dict[str, Any]) -> str:
    import difflib
    m = difflib.get_close_matches(k, list(attrs), n=2, cutoff=0.75)
    return f" (did you mean {' or '.join(m)}?)" if m else ""


def lint_file(path: Path, db: Optional[SchemaDB], ids: dict[str, str], prefix: Optional[str] = None,
              expected_size: Optional[tuple[int, int]] = None, unprefixed: tuple[str, ...] = ()) -> list[Finding]:
    return lint_page(parse_file(path), path.suffix.lower(), db, ids, prefix, expected_size, unprefixed)


def collect_files(paths: list[Path]) -> list[Path]:
    """The page files the given files and folders mean. Raises ValueError for a path that does not exist."""
    missing = [str(q) for q in paths if not q.exists()]
    if missing:
        quoted = ", ".join(f"'{m}'" for m in missing[:5]) + (" ..." if len(missing) > 5 else "")
        raise ValueError(f"{quoted} {'does' if len(missing) == 1 else 'do'} not exist: give existing page files or folders.")
    files: list[Path] = []
    for q in paths:
        if q.is_dir():
            files += sorted(f for f in q.rglob("*") if f.is_file() and f.suffix.lower() in EXT
                            and not (set(f.relative_to(q).parts[:-1]) & SKIP_DIRS))
        else:
            files.append(q)
    return files
