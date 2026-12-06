"""User-control parameter files (X.usercontrol.json).

A TE2000 user control is two files: ``X.usercontrol`` (the markup) and ``X.usercontrol.json`` (its
parameters). In the public projects studied, 337 of 338 ``.usercontrol`` files have the JSON file beside
them, and the project file lists it with ``<DependentUpon>`` pointing at the ``.usercontrol``.

What the 1,149 Designer-written parameters in those files show (and what this module reproduces):
  * ``name`` is always ``data-tchmi-`` + the property name in lower case (1,149 of 1,149).
  * ``displayName`` equals the property name (1,149 of 1,149).
  * setter / getter are ``set`` / ``get`` + property name in 859; the rest are hand-edited.
  * key order of a parameter and of the file as written below (the most frequent order, 537 parameters).

Parameter spec accepted by the builder
  {"name": "FlowRate", "type": "REAL", "default": 0, "description": "...", "category": "", "bindable": true,
   "read_only": false, "display_name": "FlowRate"}
``type`` may be a short general type (BOOL, REAL, String, Number, ...), a short framework type (Color,
SolidColor, ...) or a full reference (tchmi:general#/..., tchmi:framework#/..., tchmi:server#/...,
tchmi:project#/...).

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  Review X-N1: a parameter's "allowSymbolExpressionsInObject" and "visible" are carried
                   (spec keys allow_symbol_expressions / visible) instead of being reset; a source file's
                   virtualRights are reported as not carried. PROPERTY_NAME no longer accepts a trailing newline.
  1.2  2026-12-06  schema_ref_for(packages=...): the reference reaches the Packages folder that is really there
                   (formats.packages_location); TE2000 keeps it at solution level (engine stability S2).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from .schema import FRAMEWORK_PREFIX, GENERAL_PREFIX, GENERAL_TYPES, SchemaDB

PROPERTY_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*\Z")
PARAM_KEYS = {"name", "type", "default", "description", "category", "bindable", "read_only", "display_name",
              "allow_symbol_expressions", "visible"}
SCHEMA_TAIL = "runtimes/native1.12-tchmi/Schema/UserControlConfig.Schema.json"
USER_CONTROL = "TcHmi.Controls.System.TcHmiUserControl"


def attribute_name(property_name: str) -> str:
    return "data-tchmi-" + property_name.lower()


def resolve_type(type_name: str, db: Optional[SchemaDB]) -> tuple[Optional[str], Optional[str]]:
    """Return (full type reference, problem). Short names are looked up in the general and framework types."""
    t = (type_name or "").strip()
    if not t:
        return None, "type is missing"
    if t.startswith("tchmi:"):
        return t, None
    if t in GENERAL_TYPES:
        return GENERAL_PREFIX + t, None
    for k in GENERAL_TYPES:
        if k.lower() == t.lower():
            return GENERAL_PREFIX + k, None
    if db is not None:
        if t in db.types:
            return FRAMEWORK_PREFIX + t, None
        near = [x for x in db.types if x.lower() == t.lower()]
        if near:
            return FRAMEWORK_PREFIX + near[0], None
    return None, (f"type '{t}' is not a general type or a framework type of the ingested schema; "
                  f"give the full reference (tchmi:server#/definitions/..., tchmi:project#/definitions/...) if it is defined elsewhere")


def normalise(params: Any, db: Optional[SchemaDB]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate parameter specs. Returns (parameters as the Designer writes them, problems)."""
    out: list[dict[str, Any]] = []
    problems: list[str] = []
    if params in (None, []):
        return out, problems
    if not isinstance(params, list):
        return out, ["parameters must be a list"]
    taken = set(db.attributes(USER_CONTROL)) if db is not None and db.has_control(USER_CONTROL) else set()
    seen: set[str] = set()
    for i, p in enumerate(params):
        if not isinstance(p, dict):
            problems.append(f"parameter #{i + 1} must be an object")
            continue
        unknown = set(p) - PARAM_KEYS
        if unknown:
            problems.append(f"parameter #{i + 1}: unknown key(s) {sorted(unknown)} (allowed: {sorted(PARAM_KEYS)})")
        pn = p.get("name")
        if isinstance(pn, str) and pn.lower().startswith("data-tchmi-"):
            problems.append(f"parameter '{pn}': give the property name (e.g. 'FlowRate'), the attribute name is derived from it")
            continue
        if not isinstance(pn, str) or not PROPERTY_NAME.match(pn):
            problems.append(f"parameter #{i + 1}: name {pn!r} must start with a letter and hold only letters, digits and _")
            continue
        an = attribute_name(pn)
        if an in seen:
            problems.append(f"parameter '{pn}': a parameter with the attribute name {an} already exists (names differ only in case)")
            continue
        if an in taken:
            problems.append(f"parameter '{pn}': {an} is already an attribute of TcHmiUserControl; choose another name")
            continue
        seen.add(an)
        ref, prob = resolve_type(str(p.get("type") or ""), db)
        if prob:
            problems.append(f"parameter '{pn}': {prob}")
            continue
        d: dict[str, Any] = {
            "name": an, "displayName": str(p.get("display_name") or pn),
            # the Designer's default is false; a copied user control keeps what its file says (review X-N1)
            "allowSymbolExpressionsInObject": bool(p.get("allow_symbol_expressions", False)),
            "visible": p.get("visible", True) is not False, "type": ref, "category": str(p.get("category") or ""), "description": str(p.get("description") or ""),
        }
        if "default" in p and p["default"] is not None:
            if db is not None:
                schema, known = db.type_schema(ref)
                # strict: a default has to fit the type exactly (required members, no unknown ones)
                errs = db.validate(p["default"], schema, strict=True) if known and schema else []
                if errs:
                    problems.append(f"parameter '{pn}': default does not fit {ref.rsplit('/', 1)[-1]}: {errs[0]}")
                    continue
            d["defaultValue"] = p["default"]
            d["defaultValueInternal"] = p["default"]
        d.update({"requiredOnCompile": False, "readOnly": bool(p.get("read_only", False)), "bindable": bool(p.get("bindable", True)),
                  "heritable": True, "propertyName": pn, "propertySetterName": "set" + pn, "propertyGetterName": "get" + pn, "refTo": ""})
        out.append(d)
    return out, problems


def companion_text(parameters: list[dict[str, Any]], schema_ref: Optional[str], description: str = "") -> str:
    """The X.usercontrol.json text. `parameters` come from normalise(). `schema_ref` is the relative path to
    UserControlConfig.Schema.json (see schema_ref_for); it is left out when unknown."""
    doc: dict[str, Any] = {"parameters": parameters, "virtualRights": []}
    if schema_ref:
        doc["$schema"] = schema_ref
    doc["description"] = description
    return json.dumps(doc, indent=2, ensure_ascii=False)


def schema_ref_for(relative_dir: str, framework_version: Optional[str], packages: str = "Packages") -> Optional[str]:
    """'./<up>/<packages>/Beckhoff.TwinCAT.HMI.Framework.<version>/runtimes/...' for a user control stored
    `relative_dir` below the folder `packages` is relative to (formats.packages_location gives it, '../Packages'
    at solution level). None when the project's Framework version is unknown. The Designer drops a trailing '.0'
    part of the version in the folder name (14.7.23.0 -> 14.7.23)."""
    if not framework_version:
        return None
    parts = framework_version.split(".")
    while len(parts) > 3 and parts[-1] == "0":
        parts.pop()
    depth = len([x for x in Path(relative_dir.replace("\\", "/")).parts if x not in (".", "")])
    return "./" + "../" * depth + packages.strip("/") + f"/Beckhoff.TwinCAT.HMI.Framework.{'.'.join(parts)}/" + SCHEMA_TAIL


def read_parameters(companion: Path) -> Optional[dict[str, dict[str, Any]]]:
    """attribute name -> parameter, from an existing X.usercontrol.json. None when unreadable."""
    try:
        d = json.loads(companion.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    out: dict[str, dict[str, Any]] = {}
    listed = d.get("parameters") if isinstance(d, dict) else None
    for p in listed if isinstance(listed, list) else []:
        if isinstance(p, dict) and isinstance(p.get("name"), str):
            out[p["name"].lower()] = p
    return out


def to_spec_parameters(companion: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Parameters of an existing X.usercontrol.json in the form the builder takes ("parameters" of a spec),
    plus notes on what that form cannot carry (hand-written setter / getter names, a name that does not follow
    the Designer's rule). ([], []) when there is no readable file."""
    listed = read_parameters(companion)
    if listed is None:
        return [], []
    out: list[dict[str, Any]] = []
    notes: list[str] = []
    try:
        rights = json.loads(companion.read_text(encoding="utf-8-sig")).get("virtualRights")
    except (OSError, ValueError, AttributeError):
        rights = None
    if rights:
        notes.append(f"virtualRights ({len(rights)} entr{'y' if len(rights) == 1 else 'ies'}: access rights of the user control) are "
                     "not carried; the rebuilt parameter file has none - add them in the Designer")
    for attr, p in listed.items():
        pn = p.get("propertyName")
        if not isinstance(pn, str) or not PROPERTY_NAME.match(pn) or attribute_name(pn) != attr:
            notes.append(f"parameter {attr}: its property name {pn!r} does not give this attribute name; left out")
            continue
        q: dict[str, Any] = {"name": pn, "type": str(p.get("type") or "")}
        default = p.get("defaultValueInternal", p.get("defaultValue"))
        if default is not None:
            q["default"] = default
        for key, src in (("description", "description"), ("category", "category")):
            if p.get(src):
                q[key] = str(p[src])
        if p.get("bindable") is False:
            q["bindable"] = False
        if p.get("readOnly") is True:
            q["read_only"] = True
        if p.get("allowSymbolExpressionsInObject") is True:
            q["allow_symbol_expressions"] = True
        if p.get("visible") is False:
            q["visible"] = False
        if p.get("displayName") not in (None, "", pn):
            q["display_name"] = str(p["displayName"])
        if p.get("propertySetterName") not in (None, "set" + pn) or p.get("propertyGetterName") not in (None, "get" + pn):
            notes.append(f"parameter {pn}: hand-written setter / getter names ({p.get('propertySetterName')}, {p.get('propertyGetterName')}) "
                         f"become set{pn} / get{pn}")
        out.append(q)
    return out, notes


def project_user_controls(root: Path, skip_dirs: set[str]) -> dict[str, set[str]]:
    """'<relative path of X.usercontrol, lower case, forward slashes>' -> attribute names of its parameters,
    for every user control under the project folder that has a readable parameter file."""
    out: dict[str, set[str]] = {}
    for f in sorted(root.rglob("*.usercontrol.json")):
        if set(f.relative_to(root).parts[:-1]) & skip_dirs:
            continue
        params = read_parameters(f)
        if params is not None:
            out[f.relative_to(root).as_posix()[:-len(".json")].lower()] = set(params)
    return out


PP = re.compile(r"%pp%\s*([A-Za-z_][A-Za-z0-9_]*)")


def used_parameters(text: str) -> set[str]:
    """Property names referenced by %pp%Name...%/pp% expressions in a page's text."""
    return set(PP.findall(text))
