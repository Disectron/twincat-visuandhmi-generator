"""Pattern library: named, reusable pieces of HMI.

A pattern is either a pointer to a real page in an example source (see examples.py) or a spec / bundle kept
inline. Three origins:

  beckhoff   a page or control from Beckhoff's own samples, written by the TE2000 Designer
  house      authored for this server from Designer-written building blocks; checked against the control
             schema, NOT yet loaded in a Designer unless "designer_verified" says so
  user       saved by the user (or by the model on the user's behalf) with te2000_pattern_save; kept in
             <data dir>/te2000.patterns.user.json and unverified until a human marks it
             (twincat-visu-mcp pattern-verify <name>)

Pattern entry
  {"name", "title", "origin", "kind": "page" | "control" | "snippet" | "bundle", "designer_verified",
   "use_when", "adapt": [...], "needs": [...],
   and one of:  "source" + "file" (+ "control_id")   |   "spec"   |   "bundle"}

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  Adversarial review 2026-12-06, batch 3 (D-F10): save() does not replace a user pattern a
                   human has marked as verified.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..common.fsio import atomic_write_json, read_json
from ..common.registry import packaged_text
from ..config import data_dir
from .examples import Library
from .schema import SchemaDB
from .spec import prefix_ids

NAME = re.compile(r"^[a-z0-9][a-z0-9\-]{1,62}$")
KINDS = ("page", "control", "snippet", "bundle")


def user_path() -> Path:
    return data_dir() / "te2000.patterns.user.json"


def builtin() -> list[dict[str, Any]]:
    return json.loads(packaged_text("te2000", "patterns.json"))["patterns"]


def user() -> list[dict[str, Any]]:
    d = read_json(user_path(), {"patterns": []})
    return [p for p in d.get("patterns", []) if isinstance(p, dict)]


def all_patterns() -> list[dict[str, Any]]:
    names = {p["name"] for p in builtin()}
    return builtin() + [p for p in user() if p.get("name") not in names]


def find(name: str) -> dict[str, Any]:
    for p in all_patterns():
        if p["name"] == name:
            return p
    near = [p["name"] for p in all_patterns() if name.lower() in p["name"]][:8]
    raise ValueError(f"Pattern '{name}' is not known." + (f" Similar: {', '.join(near)}" if near else " Use te2000_pattern_list."))


def summary(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p.get(k) for k in ("name", "title", "origin", "kind", "designer_verified", "use_when", "needs")}


def resolve(name: str, lib: Library, db: Optional[SchemaDB], id_prefix: str = "", file_name: str = "") -> dict[str, Any]:
    """The pattern with its spec or bundle ready to adapt.
    id_prefix  rename every control id ('<prefix>_<id>'); for a bundle each file is renamed alike
    file_name  name of the page to build from a 'page' pattern"""
    p = find(name)
    out: dict[str, Any] = {"pattern": {k: v for k, v in p.items() if k not in ("spec", "bundle")}, "losses": [], "rebuild": None,
                           "renamed": {}, "check_by_hand": [], "licence": None, "spec": None, "bundle": None}
    if "source" in p:
        g = lib.get(p["source"], p["file"], db, p.get("control_id") or "", id_prefix, file_name if not p.get("control_id") else "")
        out.update({k: g[k] for k in ("spec", "losses", "rebuild", "renamed", "check_by_hand", "licence")})
        out["depends_on"] = g.get("depends_on", [])
        return out
    if "bundle" in p:
        b = json.loads(json.dumps(p["bundle"]))
        if id_prefix:
            for f in b.get("files", []):
                r = prefix_ids(f["spec"], id_prefix)
                f["spec"] = r["spec"]
                out["renamed"].update(r["renamed"])
                out["check_by_hand"] += r["check"]
        out["bundle"] = b
        return out
    spec = json.loads(json.dumps(p["spec"]))
    if id_prefix:
        r = prefix_ids({"root": spec.get("root") or {}, "controls": spec.get("controls") or []}, id_prefix)
        spec = {**spec, "controls": r["spec"]["controls"]}
        out["renamed"], out["check_by_hand"] = r["renamed"], r["check"]
    if file_name and p.get("kind") == "page":
        spec["file_name"] = file_name
    out["spec"] = spec
    return out


def save(name: str, title: str, use_when: str, kind: str, spec: Optional[dict[str, Any]] = None,
         bundle: Optional[dict[str, Any]] = None, reference: Optional[dict[str, str]] = None,
         adapt: Optional[list[str]] = None, needs: Optional[list[str]] = None) -> dict[str, Any]:
    """Store a user pattern. Exactly one of spec / bundle / reference ({"source", "file", "control_id"}).
    The caller validates the content against the schema before saving. Never marks it verified."""
    if not NAME.match(name or ""):
        raise ValueError("name must be 2-63 lower-case letters, digits or '-', e.g. 'valve-card'")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if sum(x is not None for x in (spec, bundle, reference)) != 1:
        raise ValueError("give exactly one of: spec, bundle, reference")
    if any(p["name"] == name for p in builtin()):
        raise ValueError(f"'{name}' is a built-in pattern; choose another name")
    if any(p.get("name") == name and p.get("designer_verified") for p in user()):
        # review D-F10: saving again replaced a pattern a human had loaded in the Designer and marked verified,
        # and the copy that replaced it was unverified - the checked content was gone without a trace
        raise ValueError(f"'{name}' is a user pattern a human has marked as verified in the Designer; it is not replaced. "
                         f"Save under another name, or a human takes the mark away first: twincat-visu-mcp pattern-unverify {name}")
    entry: dict[str, Any] = {"name": name, "title": title, "origin": "user", "kind": kind, "designer_verified": False,
                             "use_when": use_when, "adapt": adapt or [], "needs": needs or [],
                             "saved": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
    if spec is not None:
        entry["spec"] = spec
    elif bundle is not None:
        entry["bundle"] = bundle
    else:
        entry.update({k: reference[k] for k in ("source", "file") if reference.get(k)})
        if reference.get("control_id"):
            entry["control_id"] = reference["control_id"]
        if "source" not in entry or "file" not in entry:
            raise ValueError("reference needs 'source' and 'file'")
    rest = [p for p in user() if p.get("name") != name]
    atomic_write_json(user_path(), {"patterns": rest + [entry]})
    return entry


def set_verified(name: str, verified: bool = True) -> dict[str, Any]:
    """Human-only (command line): mark a user pattern as loaded and checked in the Designer."""
    items = user()
    for p in items:
        if p.get("name") == name:
            p["designer_verified"] = bool(verified)
            atomic_write_json(user_path(), {"patterns": items})
            return p
    raise ValueError(f"'{name}' is not a user pattern (built-in patterns cannot be changed here)")
