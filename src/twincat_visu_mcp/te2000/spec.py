"""Page -> spec: the reverse of build.py.

A real page (a Beckhoff sample, a page of the user's own project) is turned into the spec the builder takes,
so that an existing design can be copied and adapted instead of being re-invented:

    page_to_spec(page, db)   -> {"spec": {...}, "losses": [...]}
    control_to_spec(c, db)   -> spec of one control and everything inside it
    prefix_ids(spec, "alm")  -> the same spec with every control id renamed, references included

Nothing is silently dropped. Every part of the page a spec cannot carry is reported in "losses":
  blocking = True    build would reject the spec, or the result would differ (unknown control type,
                     control without id, broken JSON block, free HTML outside a TcHmiHtmlHost, ...)
  blocking = False   information only (empty script block, attribute written by the Designer for its own use)

Spec property keys are the full attribute names (data-tchmi-...), values are the attribute text exactly as
found in the file; JSON script blocks become objects / arrays.

Version history
  1.0  2026-12-05  First version.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Optional

from .lint import DESIGNER_ATTRS, PARAM_HOSTS, ROOT_FOR_EXT
from .page import Control, Page, Raw
from .schema import SchemaDB

HTML_HOSTS = {"TcHmi.Controls.System.TcHmiHtmlHost"}
CONTAINER_BASE = "TcHmi.Controls.System.TcHmiContainerControl"
ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*$")
FILE_NAME = re.compile(r"^[A-Za-z0-9_\-]+\.(content|view|usercontrol)$")


def _loss(losses: list[dict[str, Any]], control: str, what: str, blocking: bool, attribute: Optional[str] = None) -> None:
    """`attribute` names the attribute / script target that was left out, so rebuild_check() can ignore it."""
    row: dict[str, Any] = {"control": control, "what": what, "blocking": blocking}
    if attribute:
        row["attribute"] = attribute
    losses.append(row)


def _short_type(c: Control, db: Optional[SchemaDB]) -> str:
    """Short type name when it is unambiguous in the schema, else the full name."""
    if db is None or not db.has_control(c.type):
        return c.type
    try:
        return c.stype if db.resolve_control(c.stype) == c.type else c.type
    except ValueError:
        return c.type


def control_to_spec(c: Control, db: Optional[SchemaDB], losses: list[dict[str, Any]], is_root: bool = False) -> dict[str, Any]:
    label = c.label
    known = db is not None and db.has_control(c.type)
    attrs = db.attributes(c.type) if known else {}
    is_host = c.type in PARAM_HOSTS
    if db is not None and not known:
        _loss(losses, label, f"control type {c.type} is not in the ingested schema; the builder rejects it until its package is ingested", True)
    if not c.id:
        _loss(losses, label, "control has no id; a spec needs one", True)
    elif not ID.match(c.id):
        _loss(losses, label, f"id '{c.id}' has characters the builder does not accept; prefix_ids() renames it", True)
    props: dict[str, Any] = {}
    for k, v in c.attrs.items():
        if k in ("id", "data-tchmi-type"):
            continue
        if not k.startswith("data-tchmi-"):
            _loss(losses, label, f"attribute {k}=\"{v[:40]}\" is not a TE2000 attribute; dropped", True)
        elif DESIGNER_ATTRS.match(k):
            _loss(losses, label, f"{k} is written by the Designer for its own use; dropped", False, k)
        elif known and k not in attrs and not is_host:
            _loss(losses, label, f"{k} is not an attribute of {c.stype} in the ingested schema; dropped", v != "", k)
        elif known and v == "" and k in attrs and db.check_literal(v, attrs[k]["type"]):
            _loss(losses, label, f"{k} is empty; dropped (the control uses its default)", False, k)
        else:
            props[k] = v
    for s in c.scripts:
        if not s.target:
            _loss(losses, label, "script block without a target attribute; dropped", True)
        elif s.empty:
            _loss(losses, label, f"empty script block for {s.target}; dropped (the control uses its default)", False, s.target)
        elif not s.valid:
            _loss(losses, label, f"script block for {s.target} is not valid JSON; dropped", True)
        elif s.target in props:
            _loss(losses, label, f"{s.target} is given as attribute and as script block; the script block wins", True)
            props[s.target] = s.value
        elif known and s.target not in attrs and not is_host:
            _loss(losses, label, f"{s.target} is not an attribute of {c.stype} in the ingested schema; dropped", True)
        elif not isinstance(s.value, (dict, list)):
            _loss(losses, label, f"script block for {s.target} holds a plain value; the builder writes it as attribute text", s.value is None)
            if s.value is not None:
                props[s.target] = s.value
        else:
            props[s.target] = s.value
    out: dict[str, Any] = {"id": c.id or ""}
    if not is_root:
        out = {"type": _short_type(c, db), "id": c.id or ""}
    if props:
        out["props"] = props
    raws = [r for r in c.raws if r.text.strip()]
    if raws:
        if c.type in HTML_HOSTS:
            out["html"] = "\n".join(r.text for r in raws)
        else:
            _loss(losses, label, f"{len(raws)} piece(s) of free HTML / comment inside a {c.stype}; dropped", any(not r.comment for r in raws))
    kids = c.children
    if kids:
        if known and CONTAINER_BASE not in db.base_chain(c.type):
            _loss(losses, label, f"{c.stype} holds child controls but is not a container; the builder rejects that", True)
        out["children"] = [control_to_spec(k, db, losses) for k in kids]
    return out


def page_to_spec(page: Page, db: Optional[SchemaDB], file_name: Optional[str] = None) -> dict[str, Any]:
    """Spec of a whole page file. `file_name` defaults to the page's own name."""
    losses: list[dict[str, Any]] = []
    name = file_name or Path(page.path).name
    ext = Path(name).suffix.lower()
    for prob in page.problems:
        _loss(losses, "-", f"parse problem: {prob}", True)
    root = page.root
    if root is None:
        _loss(losses, "-", "no control found in the file", True)
        return {"spec": {"file_name": name, "root": {}, "controls": []}, "losses": losses}
    extra = [r for r in page.roots if r is not root and (isinstance(r, Control) or r.text.strip())]
    if extra:
        _loss(losses, "-", f"{len(extra)} item(s) beside the root control; dropped", any(isinstance(r, Control) or not r.comment for r in extra))
    want = ROOT_FOR_EXT.get(ext)
    if ext not in (".content", ".view", ".usercontrol"):
        _loss(losses, "-", f"the builder writes .content, .view and .usercontrol files, not '{ext}'", True)
    elif not FILE_NAME.match(name):
        _loss(losses, "-", f"file name '{name}' has characters the builder does not accept; give a new file_name", True)
    elif want and root.type != want:
        _loss(losses, root.label, f"root is {root.type}; a {ext} file is built with {want}", True)
    r = control_to_spec(root, db, losses, is_root=True)
    spec: dict[str, Any] = {"file_name": name, "root": {"id": r["id"], "props": r.get("props", {})}, "controls": r.get("children", [])}
    if "html" in r:
        _loss(losses, root.label, "free HTML directly in the root; dropped", True)
    return {"spec": spec, "losses": losses}


# ------------------------------------------------------------------------------------------ id renaming

def _walk(controls: list[dict[str, Any]]):
    for c in controls:
        yield c
        yield from _walk(c.get("children") or [])


def spec_ids(spec: dict[str, Any]) -> list[str]:
    """Ids of every control below the root, in document order."""
    return [c["id"] for c in _walk(spec.get("controls") or []) if c.get("id")]


def _rewrite(text: str, mapping: dict[str, str], pattern: re.Pattern) -> str:
    return pattern.sub(lambda m: m.group(1) + mapping[m.group(2)] + m.group(3), text)


def prefix_ids(spec: dict[str, Any], prefix: str, keep: tuple[str, ...] = (), root_id: Optional[str] = None) -> dict[str, Any]:
    """Return {"spec", "renamed", "check"}: a copy of the spec in which every control id below the root is
    '<prefix>_<old id>' (ids in `keep`, and ids that already start with the prefix, stay; characters the
    builder does not accept in an id, such as '.' or '/', become '_'), and every reference
    to a renamed id is rewritten:
        %ctrl%Old::Property%/ctrl%         control bindings, in attribute text and inside JSON blocks
        "Old.onPressed"                    trigger events
    Strings that still mention an old id as a whole word afterwards (JavaScript, free HTML) are listed in
    "check" for a human look; they are not changed.
    `root_id` renames the root control as well (used when the page is copied under a new file name)."""
    if not re.match(r"^[A-Za-z][A-Za-z0-9]*$", prefix or ""):
        raise ValueError("prefix must start with a letter and hold only letters and digits")
    out = copy.deepcopy(spec)
    mapping: dict[str, str] = {}
    for c in _walk(out.get("controls") or []):
        old = c.get("id")
        if old and old not in keep and not (old.startswith(prefix + "_") and ID.match(old)):
            clean = re.sub(r"[^A-Za-z0-9_\-]", "_", old)
            mapping[old] = clean if clean.startswith(prefix + "_") else f"{prefix}_{clean}"
    old_root = (out.get("root") or {}).get("id")
    if root_id and old_root and root_id != old_root:
        mapping[old_root] = root_id
    if not mapping:
        return {"spec": out, "renamed": {}, "check": []}
    alt = "|".join(sorted((re.escape(k) for k in mapping), key=len, reverse=True))
    ctrl = re.compile(rf"(%ctrl%\s*)({alt})(\s*(?:::|\||%/ctrl%))")
    event = re.compile(rf"^()({alt})(\.on[A-Za-z0-9]+)$")
    word = re.compile(rf"(?<![A-Za-z0-9_\-])({alt})(?![A-Za-z0-9_\-])")
    check: list[dict[str, str]] = []

    def fix(v: Any, owner: str, where: str, is_event: bool = False) -> Any:
        if isinstance(v, str):
            new = _rewrite(v, mapping, ctrl)
            if is_event:
                new = _rewrite(new, mapping, event)
            if word.search(new):   # renamed ids no longer match: they are preceded by '<prefix>_'
                check.append({"control": owner, "where": where, "text": new[:160]})
            return new
        if isinstance(v, list):
            return [fix(x, owner, where) for x in v]
        if isinstance(v, dict):
            out_d = {k: fix(x, owner, where, is_event=(k == "event")) for k, x in v.items()}
            # {"objectType": "ControlApiFunction", "control": "Old", "fn": "open"}: the Designer writes the
            # control as a plain id (review C-F6 / E-F3: it stayed behind and the button opened nothing)
            if v.get("objectType") == "ControlApiFunction" and isinstance(v.get("control"), str) and v["control"] in mapping:
                out_d["control"] = mapping[v["control"]]
                check[:] = [c for c in check if not (c["control"] == owner and c["text"] == v["control"])]
            return out_d
        return v

    def control(c: dict[str, Any]) -> None:
        owner = c.get("id") or "?"
        if c.get("props"):
            c["props"] = {k: fix(v, owner, k) for k, v in c["props"].items()}
        if isinstance(c.get("html"), str) and word.search(c["html"]):
            check.append({"control": owner, "where": "html", "text": c["html"][:160]})
        if c.get("id") in mapping:
            c["id"] = mapping[c["id"]]

    root = out.get("root") or {}
    if root.get("props"):
        root["props"] = {k: fix(v, root.get("id") or "root", k) for k, v in root["props"].items()}
    if root.get("id") in mapping:
        root["id"] = mapping[root["id"]]
    for c in _walk(out.get("controls") or []):
        control(c)
    return {"spec": out, "renamed": mapping, "check": check}


# -------------------------------------------------------------------------------------- rebuild check

def canonical(page: Page, ignore: Optional[set[tuple[str, str]]] = None) -> list[Any]:
    """What a page means to the framework, for comparing an original with its rebuild: per control the
    attributes, the JSON blocks by target, the free HTML and the child controls in order. The position of
    script blocks between child controls carries no meaning and is not kept. `ignore` holds
    (control label, attribute) pairs that were left out on purpose."""
    ignore = ignore or set()

    def ctrl(c: Control) -> dict[str, Any]:
        label = c.label
        return {"attrs": {k: v for k, v in c.attrs.items() if (label, k) not in ignore},
                "scripts": {s.target: (s.value if s.valid else " ".join(s.raw.split())) for s in c.scripts
                            if (label, s.target) not in ignore},
                "html": [" ".join(r.text.split()) for r in c.raws if r.text.strip()],
                "children": [ctrl(k) for k in c.children]}
    return [ctrl(r) for r in page.roots if isinstance(r, Control)]


def _differences(a: Any, b: Any, where: str, out: list[str], limit: int = 20) -> None:
    if len(out) >= limit or a == b:
        return
    if isinstance(a, dict) and isinstance(b, dict) and "attrs" in a and "attrs" in b:
        cid = a["attrs"].get("id") or where
        for part in ("attrs", "scripts"):
            for k in sorted(set(a[part]) | set(b[part])):
                if a[part].get(k) != b[part].get(k) and len(out) < limit:
                    out.append(f"{cid}: {k} is {str(a[part].get(k, '<absent>'))[:60]!r} in the original, "
                               f"{str(b[part].get(k, '<absent>'))[:60]!r} in the rebuild")
        if a["html"] != b["html"]:
            out.append(f"{cid}: free HTML differs")
        if len(a["children"]) != len(b["children"]):
            out.append(f"{cid}: {len(a['children'])} child control(s) in the original, {len(b['children'])} in the rebuild")
        for x, y in zip(a["children"], b["children"]):
            _differences(x, y, cid, out, limit)
    else:
        out.append(f"{where}: structure differs")


def rebuild_check(page: Page, db: SchemaDB, file_name: Optional[str] = None) -> dict[str, Any]:
    """page_to_spec() plus proof: the spec is built again and compared with the original.
    Adds "rebuild": {"status", "differences"} where status is
      identical   the rebuilt page means the same as the original (apart from the non-blocking losses)
      differs     it builds, but not to the same page; "differences" lists where
      rejected    the builder refuses the spec; "differences" holds its messages
      blocked     the spec has blocking losses, no build was tried"""
    from .build import SpecError, build
    from .page import parse_text
    r = page_to_spec(page, db, file_name)
    if any(x["blocking"] for x in r["losses"]):
        r["rebuild"] = {"status": "blocked", "differences": [x["what"] for x in r["losses"] if x["blocking"]][:20]}
        return r
    try:
        res = build(r["spec"], db)
    except SpecError as e:
        r["rebuild"] = {"status": "rejected", "differences": e.problems[:20]}
        return r
    ignore = {(x["control"], x["attribute"]) for x in r["losses"] if x.get("attribute")}
    diffs: list[str] = []
    a, b = canonical(page, ignore), canonical(parse_text(res["text"]))
    if len(a) != len(b):
        diffs.append("number of root controls differs")
    for x, y in zip(a, b):
        _differences(x, y, "root", diffs)
    r["rebuild"] = {"status": "identical" if not diffs else "differs", "differences": diffs}
    return r
