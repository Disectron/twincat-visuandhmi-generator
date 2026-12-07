"""More TE2000 file formats for the engine: localisation, code-behind, themes, framework-control skeletons.

Each format is taken from Beckhoff's own 1.14 projects (TE2000_Client_Samples, Zero-Clause BSD):

  .localization   {"$schema": ".../LocalizationDescription.Schema.json", "locale": "en", "localizedText": {key: text}}
                  listed in Properties/tchmiconfig.json under "languages": {"en": "Localization/en.localization"}
  code-behind     an ES module, TypeScript (X.ts, compiled by the project build to X.js) or JavaScript (X.js)
                  .hmiproj:      <Content Include="X.ts"><SubType>Content</SubType><IncludeAs>JavascriptModule</IncludeAs></Content>
                  tchmiconfig:   "dependencyFiles": [{"name": "X.js", "description": "", "type": "EsModule"}]
                  tsconfig.tpl.json and tsconfig.json: "files": ["X.ts"] (the TypeScript build compiles only
                  the files listed there; the template's "include" holds the framework's TcHmi.d.ts alone)
                  Older projects load classic scripts (type "JavaScript", 329 of 354 entries in the public 1.14
                  projects); new files follow Beckhoff's 1.14 samples, which use ES modules.
  .theme          {"$schema": ".../ThemeDescription.Schema.json", "controlClassValues": {class: {"attributes":
                  {PropertyName: value}, "themedResources": {}}}} plus a theme style sheet; listed in tchmiconfig
                  under "themes": {name: {"resources": [...], "replacesThemeForControls": [], ...}}. A control
                  takes the values of a class through its class-names attribute. Keys are PROPERTY names
                  ("BackgroundColor"), not attribute names.
  framework control   Description.json, Template.html, Style.css, <Name>.js, Schema/Types.Schema.json,
                  Icons/16x16.png in a folder of a TwinCAT HMI framework (package) project, plus a "Control" entry
                  in its Manifest.json "modules". The script is a plain JavaScript ES module using the global
                  TcHmi object, as in Beckhoff's sample ModuleImportsJs: no TypeScript build needed.

What is checked, and what is not
  localisation    keys, texts, conflicts with existing texts, every %l%KEY%/l% of the bundle's pages
  code-behind     the events it registers (control id and event name against the schema). The code inside a
                  handler is NOT checked: there is no TypeScript compiler here. Brackets must balance.
  theme           every property name exists on some ingested control, and its value fits that property's type
  control         base control, attribute value types and names against the schema. Not yet built in TcXaeShell:
                  the skeleton follows Beckhoff's sample and Scene3d, which has not been built either.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  read_localization() accepts only objects that have "localizedText" (review A-F3 / B-F8).
  1.2  2026-12-06  Adversarial review 2026-12-06, batch 2:
                   - FRAMEWORK_EVENTS is the list of Beckhoff's Framework 14.3.500 Description.json. 1.0 held
                     three names I had made up (onConnectionLost, onConnectionRestored, onThemeChanged) and
                     lacked the real ones; the engine now prefers the list ingested with the schema (D-F2).
                   - Text that goes into a comment is made safe first: a description with a line break or
                     "*/" became running code (B-F5, D-F3).
                   - A control attribute or function whose name collides with a member of the base class or
                     with a generated getter / setter is refused; the attribute-name rule is no longer called
                     Beckhoff's rule: 13.8 % of their attributes do not follow it (C-F8, D-F3, D-F15).
                   - Names are matched to their end (B-F10); an unbalanced handler body is reported by the
                     engine as a warning, not refused: the bracket check does not know regex literals (D-F15).
                   - A framework name is imported only when the body uses it as a name of its own, not as a
                     member (TcHmi.Symbol.x) (E-F10).
  1.3  2026-12-06  Adversarial review 2026-12-06, batch 3 (C-F11, D-F11): a theme value is checked against
                   EVERY type the property has among the ingested controls. 1.2 took the control that sorts
                   first: in the real schema 45 property names have different types on different controls, so
                   "Value": 5 was refused (TcHmiDateTimeInput sorts first) and a gradient for
                   ProgressForegroundColor was accepted although two of three gauges take a solid colour only.
                   Now: fits none -> problem; fits some -> accepted, with a note naming the controls it does
                   not fit (the engine reports it as a THEME warning).
  1.4  2026-12-06  theme_css_text() no longer names the bundle: a theme is shared by every bundle that carries it,
                   and a header naming the bundle made the same theme a different file per bundle (end-to-end
                   test: the house theme from a second bundle needed overwrite for a one-byte change).
  1.5  2026-12-06  Engine stability S1, S2 (the Designer questions, answered from the public projects):
                   - add_page(): a page goes into tchmiconfig.json "content" / "userControls" / "views" the way
                     the Designer lists it. In 86 of the 94 projects with pages every page is listed; the 14.x
                     entries are {url, preload, keepAlive, loadSync, preloadBindings} for content (350 of 350),
                     {url} for user controls (184 of 184) and {url, preload, keepAlive, preloadBindings} for views
                     (81 of 81), all flags false by default, kept in url order (36 of 40 lists sorted).
                   - packages_location(): schema references reach the Packages folder that is really there.
                     TE2000 restores packages at solution level (TcHmiProject6: <solution>/Packages beside the
                     project folder), so the old "<project>/Packages" did not exist on Ryan's PC; Beckhoff's own
                     theme files go up one folder more than they are deep in 301 of 350. Without a Packages
                     folder on disk the solution level is assumed.
  1.6  2026-12-06  Theme "into" (Designer check of 0.6.1, M3): a theme's classes go into the project's active theme
                   by default - merge_theme_classes() into the .theme file that theme already lists (or a new
                   Themes/<active>/<active>.theme), add_theme_resource() for the files; active_theme(),
                   theme_resource(), read_theme(). "into": "own" keeps a theme of its own, and only that can be
                   activated. Why: the engine proof made a theme with seven classes active in TcHmiProject6, and
                   every Beckhoff control lost its Base-Dark look (light grids, user lists and breadcrumbs in a dark
                   page, labels cut off); back on Base-Dark everything read correctly. In the public projects 201 of
                   204 keep Base or Base-Dark active; every one of their 376 theme entries holds exactly one
                   <Theme>.theme in Themes/<Theme>/, and 13 list two to five style sheets.
  1.7  2026-12-07  add_ts_file(): a TypeScript code-behind file goes into "files" of tsconfig.tpl.json and
                   tsconfig.json. Why: Designer check A4 of 0.6.1 - TcXaeShell built TcHmiProject6 (the .ts went to
                   bin as content, tsconfig.json was regenerated at the build) and wrote no JavaScript: the
                   regenerated tsconfig.json had no "files", only the framework's TcHmi.d.ts under "include". In
                   the public projects 51 of 55 TypeScript files in a project file are listed in "files" of both
                   (all 24 of the ES2022 projects; the other 4 are in one project); "files" is the last key, the
                   paths relative to the project folder with forward slashes.
"""

from __future__ import annotations

import json
import os
import re
import struct
import zlib
from pathlib import Path
from typing import Any, Optional

from .schema import FRAMEWORK_PREFIX, GENERAL_PREFIX, GENERAL_TYPES, SchemaDB

SCHEMA_DIR = "runtimes/native1.12-tchmi/Schema/"
LOCALE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?\Z")
# Unicode keys occur in real projects (LÍQUIDOS, TAMAÑO); "Control::..." keys belong to a package (review C-F12)
KEY = re.compile(r"^[^\s%|]{1,120}\Z")
LOC_EXPR = re.compile(r"%l%\s*([^%|]+?)\s*(?:\|[^%]*)?%/l%")
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")
PROPERTY = re.compile(r"^[A-Z][A-Za-z0-9]*\Z")
NAMESPACE = re.compile(r"^TcHmi\.Controls\.[A-Z][A-Za-z0-9]*\Z")
THEME_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9\-]{0,40}\Z")
CLASS_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,60}\Z")
CODE_FILE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]*\.(ts|js)\Z")
# Events of the framework itself, from Beckhoff.TwinCAT.HMI.Framework 14.3.500 runtimes/native1.12-tchmi/Description.json.
# Used only when the ingested schema holds no list of its own (SchemaDB.framework_events()).
FRAMEWORK_EVENTS = {"onInitialized", "onLocaleChanged", "onThemeDataChanged", "onUserChanged", "onUserDataChanged",
                    "onUserInGroupChanged", "onConfigChanged", "onSystemKeyboardOpened", "onSystemKeyboardClosed",
                    "onWebsocketOpened", "onWebsocketClosed", "onServerReady", "onServerNotReady"}
# Members every generated control class has or inherits; an attribute or function must not take their names.
LIFECYCLE = {"constructor", "destroy", "__previnit", "__init", "__attach", "__detach"}


def comment_text(text: str) -> str:
    """Text made safe for a // or /* */ comment: one line (CR, LF, U+2028 and U+2029 end a // comment in
    JavaScript), and no "*/" that would end a block comment."""
    return " ".join(str(text).replace("\u2028", " ").replace("\u2029", " ").split()).replace("*/", "* /")
FRAMEWORK_API = ("Controls", "EventProvider", "Symbol", "Log", "Errors", "Server", "Functions", "Locale", "Theme", "ValueConverter", "Environment", "Engineering")


def framework_folder(framework_version: str) -> str:
    """Folder name of the Framework package: the Designer drops trailing '.0' parts beyond three (14.7.23.0 ->
    Beckhoff.TwinCAT.HMI.Framework.14.7.23)."""
    parts = framework_version.split(".")
    while len(parts) > 3 and parts[-1] == "0":
        parts.pop()
    return "Beckhoff.TwinCAT.HMI.Framework." + ".".join(parts)


def packages_location(start: Path, framework_version: Optional[str]) -> str:
    """Where the NuGet 'Packages' folder is, relative to `start` (the folder the file paths are relative to),
    with '/': the 'Packages' folder in `start` or up to three folders above it that holds the Framework package
    of this version, else the nearest one that holds any Beckhoff.TwinCAT.HMI.* package. When there is none on
    disk: 'Packages' if `start` holds a .sln (it is the solution folder), else '../Packages' (the solution level,
    where TE2000 restores packages)."""
    start = Path(start).resolve()
    found: list[Path] = []
    for folder in [start, *start.parents][:4]:
        for name in ("Packages", "packages"):
            cand = folder / name
            if cand.is_dir() and cand.resolve() not in [f.resolve() for f in found]:
                found.append(cand)
    want = framework_folder(framework_version) if framework_version else None
    pick = next((c for c in found if want and (c / want).is_dir()), None)
    if pick is None:
        pick = next((c for c in found if any(x.is_dir() and x.name.startswith("Beckhoff.TwinCAT.HMI.") for x in c.iterdir())), None)
    if pick is None:
        return "Packages" if any(start.glob("*.sln")) else "../Packages"
    return Path(os.path.relpath(pick, start)).as_posix()


def schema_ref(relative_dir: str, framework_version: Optional[str], schema_file: str, packages: str = "Packages") -> Optional[str]:
    """'./<up>/<packages>/Beckhoff.TwinCAT.HMI.Framework.<v>/runtimes/native1.12-tchmi/Schema/<file>' for a file
    stored `relative_dir` below the folder `packages` is relative to; None when the Framework version is unknown.
    `packages` comes from packages_location() ('../Packages' when the packages sit at solution level).

    The reference is only used by the editor for completion and checking; it has no effect at runtime."""
    if not framework_version:
        return None
    depth = len([x for x in relative_dir.replace("\\", "/").split("/") if x not in ("", ".")])
    return "./" + "../" * depth + packages.strip("/") + f"/{framework_folder(framework_version)}/" + SCHEMA_DIR + schema_file


def dumps(obj: Any) -> str:
    """JSON the way TE2000 writes its own project files: two-space indent, no trailing newline."""
    return json.dumps(obj, indent=2, ensure_ascii=False)


# ------------------------------------------------------------------------------------------- localisation

def check_localization(section: Any) -> tuple[dict[str, dict[str, str]], list[str]]:
    """{"en": {"KEY": "text"}, ...} -> (clean section, problems)."""
    problems: list[str] = []
    out: dict[str, dict[str, str]] = {}
    if section is None:
        return out, problems
    if not isinstance(section, dict) or not section:
        return out, ["localization must be an object: {\"en\": {\"KEY\": \"text\"}, ...}"]
    for locale, texts in section.items():
        if not isinstance(locale, str) or not LOCALE.match(locale):
            problems.append(f"localization: '{locale}' is not a locale like 'en', 'de' or 'en-US'")
            continue
        if not isinstance(texts, dict) or not texts:
            problems.append(f"localization.{locale} must be a non-empty object of key -> text")
            continue
        clean: dict[str, str] = {}
        for k, v in texts.items():
            if not isinstance(k, str) or not KEY.match(k):
                problems.append(f"localization.{locale}: key {k!r} may hold no space, '%' or '|' (1-120 characters)")
            elif not isinstance(v, str):
                problems.append(f"localization.{locale}.{k}: the text must be a string")
            else:
                clean[k] = v
        out[locale] = clean
    return out, problems


def localization_text(locale: str, texts: dict[str, str], schema: Optional[str]) -> str:
    doc: dict[str, Any] = {}
    if schema:
        doc["$schema"] = schema
    doc["locale"] = locale
    doc["localizedText"] = dict(texts)
    return dumps(doc)


def read_localization(path: Path) -> Optional[dict[str, Any]]:
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    # "localizedText" must be there: any other JSON object is not a language file (review finding A-F3 / B-F8:
    # a settings file reached through a wrong "languages" path was merged into)
    return d if isinstance(d, dict) and isinstance(d.get("localizedText"), dict) else None


def merge_localization(existing: dict[str, Any], texts: dict[str, str]) -> tuple[dict[str, Any], list[str], list[str]]:
    """Add keys to an existing language file. Returns (new document, added keys, conflicts). A key that exists with
    another text is a conflict and is left as it is: changing a text Ryan wrote is not the engine's business."""
    doc = json.loads(json.dumps(existing))
    have = doc.setdefault("localizedText", {})
    added, conflicts = [], []
    for k, v in texts.items():
        if k not in have:
            have[k] = v
            added.append(k)
        elif have[k] != v:
            conflicts.append(f"{k}: the file says {have[k]!r}, the bundle {v!r}")
    return doc, added, conflicts


def used_keys(text: str) -> set[str]:
    return {m.strip() for m in LOC_EXPR.findall(text)}


# -------------------------------------------------------------------------------------------- code-behind

def check_code_behind(items: Any) -> tuple[list[dict[str, Any]], list[str]]:
    problems: list[str] = []
    out: list[dict[str, Any]] = []
    if items is None:
        return out, problems
    if not isinstance(items, list):
        return out, ["code_behind must be a list"]
    names: set[str] = set()
    for i, c in enumerate(items):
        where = f"code_behind[{i}]"
        if not isinstance(c, dict):
            problems.append(f"{where} must be an object")
            continue
        unknown = set(c) - {"file_name", "dir", "description", "handlers"}
        if unknown:
            problems.append(f"{where}: unknown key(s) {sorted(unknown)} (allowed: dir, file_name, description, handlers)")
        fn = c.get("file_name")
        if not isinstance(fn, str) or not CODE_FILE.match(fn):
            problems.append(f"{where}: file_name must look like CodeBehindValves.ts or CodeBehindValves.js")
            continue
        if fn.rsplit(".", 1)[0].lower() in names:
            problems.append(f"{where}: {fn} is given twice")
            continue
        names.add(fn.rsplit(".", 1)[0].lower())
        handlers = c.get("handlers")
        if not isinstance(handlers, list) or not handlers:
            problems.append(f"{where}: handlers must be a non-empty list of {{event, body}}")
            continue
        clean = []
        for j, h in enumerate(handlers):
            if not isinstance(h, dict) or not isinstance(h.get("event"), str) or not isinstance(h.get("body", ""), str):
                problems.append(f"{where}.handlers[{j}] must be {{\"event\": \"Id.onPressed\" or \"onInitialized\", \"body\": \"code\"}}")
                continue
            body = h.get("body", "")
            if "</script" in body.lower():
                problems.append(f"{where}.handlers[{j}]: the body must not contain '</script'")
                continue
            clean.append({"event": h["event"].strip(), "body": body, "once": bool(h.get("once", h["event"].strip() == "onInitialized")),
                          "unbalanced": not balanced(body)})
        out.append({"file_name": fn, "dir": str(c.get("dir") or ""), "description": str(c.get("description") or ""), "handlers": clean})
    return out, problems


def balanced(code: str) -> bool:
    """Brackets balance outside strings and comments. A coarse check: it catches a cut-off body, nothing more."""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    i, n = 0, len(code)
    while i < n:
        ch = code[i]
        if code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            if j < 0:
                return False
            i = j + 2
            continue
        if ch in "'\"`":
            j = i + 1
            while j < n and code[j] != ch:
                j += 2 if code[j] == "\\" else 1
            if j >= n:
                return False
            i = j + 1
            continue
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack.pop() != pairs[ch]:
                return False
        i += 1
    return not stack


def split_event(event: str, framework_events: Optional[set[str]] = None) -> tuple[Optional[str], str]:
    """'vlv_One.onAttached' -> ('vlv_One', '.onAttached'); 'onInitialized' -> (None, 'onInitialized')."""
    if event in (framework_events or FRAMEWORK_EVENTS):
        return None, event
    m = re.match(r"^([A-Za-z_][\w\-]*)(\.on[A-Za-z0-9]+)\Z", event)
    return (m.group(1), m.group(2)) if m else (None, event)


def code_behind_text(item: dict[str, Any], bundle: str) -> str:
    """The module text: one EventProvider.register call per handler, in the order given. A handler marked "once"
    (default for onInitialized) destroys its own registration on the first call. Nothing else is unregistered:
    Beckhoff's samples keep destroy functions and call them in an onDetached handler; write that into the bodies
    when a page is detached and attached again."""
    ts = item["file_name"].endswith(".ts")
    used = sorted({"EventProvider"} | {w for w in FRAMEWORK_API for h in item["handlers"] if re.search(rf"(?<![\w.$]){w}\.", h["body"])})
    bundle = comment_text(bundle)
    lines = [f"// {item['file_name']}: code-behind generated by the twincat-visu-mcp engine from bundle '{bundle}'.",
             "// It is loaded as an ES module (\"dependencyFiles\" in Properties/tchmiconfig.json, type EsModule).",
             "// \"Beckhoff.TwinCAT.HMI.Framework/*\" is mapped to the package folder at runtime (import map) and in tsconfig.json (paths).",
             "// The handler bodies were written by hand or by Claude and have NOT been compiled or checked by the engine."]
    if item["description"]:
        lines.append("// " + comment_text(item["description"]))
    lines += ["//", "// Version history", "//   1.0  generated", "",
              f"import {{ {', '.join(used)} }} from 'Beckhoff.TwinCAT.HMI.Framework/index.esm.js';", ""]
    for h in item["handlers"]:
        name = h["event"]
        # Beckhoff's samples leave the parameters untyped; a structural type keeps TypeScript's strict mode content
        # without relying on the name of the framework's event type.
        args = "(e, data)" if not ts else "(e: { destroy: () => void }, data?: unknown)"
        body = "\n".join("    " + ln if ln.strip() else "" for ln in h["body"].strip("\n").splitlines())
        lines.append(f"// {comment_text(name)}")
        lines.append(f"EventProvider.register({json.dumps(name)}, {args} => {{")
        if h["once"]:
            lines.append("    e.destroy();   // run once")
        if body:
            lines.append(body)
        lines.append("});")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


# ------------------------------------------------------------------------------------------------- theme

def find_property(db: SchemaDB, prop: str) -> Optional[tuple[str, dict[str, Any]]]:
    """(control, attribute definition) of the first ingested control that has this property name."""
    for full in sorted(db.controls):
        for name, a in db.attributes(full).items():
            if a.get("propertyName") == prop:
                return full, a
    return None


def property_types(db: SchemaDB, prop: str) -> dict[str, list[str]]:
    """Type reference -> short names of the ingested controls whose property `prop` has that type."""
    out: dict[str, list[str]] = {}
    for full in sorted(db.controls):
        for a in db.attributes(full).values():
            if a.get("propertyName") == prop:
                out.setdefault(a["type"], []).append(full.rsplit(".", 1)[-1])
    return out


def check_theme(section: Any, db: Optional[SchemaDB]) -> tuple[Optional[dict[str, Any]], list[str]]:
    """{"name": "Transflo-Dark", "classes": {"tf-card": {"BackgroundColor": {...}}}, "css": "..."}
    The checked theme also carries "notes": values that fit the property on some controls and not on others."""
    if section is None:
        return None, []
    problems: list[str] = []
    if not isinstance(section, dict):
        return None, ["theme must be an object with name and classes"]
    unknown = set(section) - {"name", "classes", "css", "activate", "into"}
    if unknown:
        problems.append(f"theme: unknown key(s) {sorted(unknown)} (allowed: activate, classes, css, into, name)")
    # where the classes go: into the theme the project shows (default), or into a theme of its own ("activate"
    # alone still means a theme of its own, as before)
    into = section.get("into", "own" if section.get("activate") else "active")
    if into not in ("active", "own"):
        problems.append("theme.into must be 'active' (the classes go into the project's active theme: the default) or 'own' "
                        "(a theme of its own, which Beckhoff's controls do not take their look from)")
    elif into == "active" and section.get("activate"):
        problems.append("theme.activate needs into 'own': with into 'active' the classes go into the theme that is active already")
    name = section.get("name")
    if not isinstance(name, str) or not THEME_NAME.match(name):
        problems.append("theme.name must be 1-41 letters, digits or '-', starting with a letter (e.g. 'Transflo-Dark')")
    classes = section.get("classes")
    if not isinstance(classes, dict) or not classes:
        problems.append("theme.classes must be a non-empty object: class name -> {PropertyName: value}")
        classes = {}
    clean: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    for cls, props in classes.items():
        if not isinstance(cls, str) or not CLASS_NAME.match(cls):
            problems.append(f"theme: class name {cls!r} must start with a letter and hold letters, digits, '_' or '-'")
            continue
        if not isinstance(props, dict) or not props:
            problems.append(f"theme.classes.{cls} must be a non-empty object of PropertyName -> value")
            continue
        for prop, value in props.items():
            if not isinstance(prop, str) or not PROPERTY.match(prop):
                problems.append(f"theme.classes.{cls}: '{prop}' must be a property name like BackgroundColor (not data-tchmi-...)")
                continue
            if db is not None:
                types = property_types(db, prop)
                if not types:
                    problems.append(f"theme.classes.{cls}: no ingested control has a property '{prop}'")
                    continue
                misfits: list[tuple[str, list[str], str]] = []        # (type, controls, first error)
                for ref, controls in types.items():
                    schema, known = db.type_schema(ref)
                    errs = db.validate(value, schema) if known and schema else []
                    if errs:
                        misfits.append((ref.rsplit("/", 1)[-1], controls, errs[0]))
                if len(misfits) == len(types):
                    problems.append(f"theme.classes.{cls}.{prop}: value does not fit {' or '.join(m[0] for m in misfits)}: {misfits[0][2]}")
                    continue
                for tname, controls, err in misfits:
                    notes.append(f"theme.classes.{cls}.{prop}: the value does not fit {tname}, the type this property has on "
                                 f"{', '.join(controls[:6])}{' ...' if len(controls) > 6 else ''} ({err}); do not give the class to those controls")
        clean[cls] = dict(props)
    css = section.get("css", "")
    if not isinstance(css, str):
        problems.append("theme.css must be a string")
        css = ""
    if problems:
        return None, problems
    return {"name": name, "classes": clean, "css": css, "activate": bool(section.get("activate", False)), "into": into, "notes": notes}, []


def active_theme(config: Optional[dict[str, Any]]) -> str:
    """The theme the project shows: tchmiconfig.json "activeTheme", Base when it names none (the framework's)."""
    name = config.get("activeTheme") if isinstance(config, dict) else None
    return name if isinstance(name, str) and name else "Base"


def theme_resource(config: Optional[dict[str, Any]], theme_name: str, rtype: str) -> Optional[str]:
    """The first resource of this type ("ThemedValues", "Stylesheet") that the theme lists in tchmiconfig.json."""
    themes = config.get("themes") if isinstance(config, dict) else None
    entry = themes.get(theme_name) if isinstance(themes, dict) else None
    res = entry.get("resources") if isinstance(entry, dict) else None
    for r in res if isinstance(res, list) else []:
        if isinstance(r, dict) and r.get("type") == rtype and isinstance(r.get("name"), str):
            return r["name"].replace("\\", "/")
    return None


def read_theme(path: Path) -> Optional[dict[str, Any]]:
    """A .theme file as a JSON object; None when it is missing or holds something else."""
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def merge_theme_classes(existing: dict[str, Any], classes: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[str], list[str]]:
    """Add classes to a theme file's controlClassValues. Returns (new document, added classes, conflicts). A class
    that is there with other attributes is a conflict and is left as it is, as merge_localization() keeps texts."""
    doc = json.loads(json.dumps(existing))
    values = doc.get("controlClassValues")
    if not isinstance(values, dict):
        values = doc["controlClassValues"] = {}
    added: list[str] = []
    conflicts: list[str] = []
    for cls, props in classes.items():
        have = values.get(cls)
        if have is None:
            values[cls] = {"attributes": props, "themedResources": {}}
            added.append(cls)
        elif not isinstance(have, dict) or have.get("attributes") != props:
            conflicts.append(cls)
    return doc, added, conflicts


def theme_text(theme: dict[str, Any], schema: Optional[str]) -> str:
    doc: dict[str, Any] = {}
    if schema:
        doc["$schema"] = schema
    doc["controlClassValues"] = {cls: {"attributes": props, "themedResources": {}} for cls, props in theme["classes"].items()}
    return dumps(doc)


def theme_css_text(theme: dict[str, Any]) -> str:
    """The <Name>Style.css of a theme. Its text depends on the theme only (name and css), not on the bundle that
    carries it. The name is checked by check_theme (letters, digits, '-'), so it cannot end the comment."""
    head = (f"/* Theme {theme['name']}: style sheet generated by the twincat-visu-mcp engine.\n"
            f"   Control values per class are in {theme['name']}.theme; this file is for CSS the attributes cannot express.\n"
            "   Version history\n     1.0  generated */\n")
    return head + ("\n" + theme["css"].strip() + "\n" if theme["css"].strip() else "")


def house_theme(house: dict[str, Any], name: str = "Transflo-Dark") -> dict[str, Any]:
    """A theme section built from the house palette (house.json): classes a page can give its controls through
    class-names. Our own convention, not Beckhoff's."""
    p = house["palette"]
    col = lambda k: {"color": p[k]}
    radius = {"topLeft": 8, "topLeftUnit": "px", "topRight": 8, "topRightUnit": "px", "bottomLeft": 8, "bottomLeftUnit": "px", "bottomRight": 8, "bottomRightUnit": "px"}
    shadow = [{"color": {"color": "rgba(0, 0, 0, 0.35)"}, "offsetX": 0, "offsetXUnit": "px", "offsetY": 2, "offsetYUnit": "px", "blur": 8, "blurUnit": "px",
               "spread": 0, "spreadUnit": "px", "inset": False}]
    return {"name": name, "activate": False, "into": "active", "css": "", "classes": {
        "tf-page": {"BackgroundColor": col("page")},
        "tf-card": {"BackgroundColor": col("card"), "BorderRadius": radius, "BoxShadow": shadow},
        "tf-title": {"TextColor": col("title"), "TextFontSize": 20, "TextFontWeight": "Bold"},
        "tf-text": {"TextColor": col("text"), "TextFontSize": 16},
        "tf-muted": {"TextColor": col("muted"), "TextFontSize": 14},
        "tf-button": {"BackgroundColor": col("btn"), "TextColor": col("text"), "TextFontSize": 16, "BorderRadius": radius},
        "tf-accent": {"BackgroundColor": col("accent"), "TextColor": col("white"), "TextFontSize": 16, "BorderRadius": radius},
    }}


# ---------------------------------------------------------------------------------------- framework control

ATTR_KEYS = {"name", "type", "default", "description", "category", "bindable"}
CONTROL_KEYS = {"dir", "name", "namespace", "base", "description", "display_name", "width", "height", "attributes", "events", "functions"}


def property_attribute(prop: str) -> str:
    """'MaxFps' -> 'data-tchmi-max-fps'. This is OUR rule for new controls: a dash before each capital that
    follows a lower-case letter or digit. Most of Beckhoff's attributes look like this, but 192 of 1,387 do not
    ('ShowXAxis' is 'data-tchmi-show-x-axis' there), so a base control's names are never derived with it."""
    return "data-tchmi-" + re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", prop).lower()


def check_control(spec: Any, db: Optional[SchemaDB]) -> tuple[Optional[dict[str, Any]], list[str]]:
    if not isinstance(spec, dict):
        return None, ["a control spec must be an object"]
    problems: list[str] = []
    unknown = set(spec) - CONTROL_KEYS
    if unknown:
        problems.append(f"control: unknown key(s) {sorted(unknown)} (allowed: {sorted(CONTROL_KEYS)})")
    name, ns = spec.get("name"), spec.get("namespace", "TcHmi.Controls.Transflo")
    label = f"control {name!r}"
    if not isinstance(name, str) or not re.match(r"^[A-Z][A-Za-z0-9]{1,60}\Z", name):
        problems.append(f"{label}: name must start with a capital letter and hold letters and digits")
    if not isinstance(ns, str) or not NAMESPACE.match(ns):
        problems.append(f"{label}: namespace must look like TcHmi.Controls.Transflo")
    base = spec.get("base") or "TcHmi.Controls.System.TcHmiControl"
    if not isinstance(base, str):
        problems.append(f"{label}: base must be a control type name")
        base = "TcHmi.Controls.System.TcHmiControl"
    base_full = base
    base_attrs: dict[str, Any] = {}
    if db is not None:
        try:
            base_full = db.resolve_control(base)
            base_attrs = db.attributes(base_full)
        except ValueError as e:
            problems.append(f"{label}: base {e}")
    attrs_out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for key in ("attributes", "events", "functions"):
        if spec.get(key) is not None and not isinstance(spec[key], list):
            problems.append(f"{label}: {key} must be a list")
            spec = {**spec, key: []}
    base_props = {str(a.get("propertyName", "")).lower() for a in base_attrs.values() if a.get("propertyName")}
    for i, a in enumerate(spec.get("attributes") or []):
        where = f"{label}.attributes[{i}]"
        if not isinstance(a, dict) or not isinstance(a.get("name"), str) or not PROPERTY.match(a["name"]):
            problems.append(f"{where}: name must be a property name like Value or MaxFps")
            continue
        if set(a) - ATTR_KEYS:
            problems.append(f"{where}: unknown key(s) {sorted(set(a) - ATTR_KEYS)}")
        attr = property_attribute(a["name"])
        if attr in seen or attr in base_attrs:
            problems.append(f"{where}: {attr} is {'given twice' if attr in seen else 'already an attribute of the base control'}")
            continue
        if a["name"].lower() in base_props or a["name"].lower() == "id":
            problems.append(f"{where}: '{a['name']}' is already a property of the base control (its get{a['name']} / set{a['name']} "
                            "would be overridden); choose another name")
            continue
        seen.add(attr)
        ref = _type_ref(str(a.get("type") or ""), db)
        if ref is None:
            problems.append(f"{where}: type {a.get('type')!r} is not a general type (BOOL, REAL, String, Number, Object ...) or a framework type of the ingested schema")
            continue
        if db is not None and a.get("default") is not None:
            schema, known = db.type_schema(ref)
            errs = db.validate(a["default"], schema, strict=True) if known and schema else []
            if errs:
                problems.append(f"{where}: default does not fit {ref.rsplit('/', 1)[-1]}: {errs[0]}")
                continue
        attrs_out.append({"property": a["name"], "attribute": attr, "type": ref, "default": a.get("default"),
                          "description": str(a.get("description") or ""), "category": str(a.get("category") or "Common"), "bindable": a.get("bindable", True) is not False})
    events: list[dict[str, str]] = []
    for i, e in enumerate(spec.get("events") or []):
        ename = e.get("name") if isinstance(e, dict) else e
        if not isinstance(ename, str) or not re.match(r"^\.?on[A-Z][A-Za-z0-9]*\Z", ename):
            problems.append(f"{label}.events[{i}]: an event name looks like onValueChanged")
            continue
        events.append({"name": "." + ename.lstrip("."), "description": str(e.get("description", "")) if isinstance(e, dict) else ""})
    functions: list[dict[str, str]] = []
    for i, f in enumerate(spec.get("functions") or []):
        fname = f.get("name") if isinstance(f, dict) else f
        if not isinstance(fname, str) or not re.match(r"^[a-z][A-Za-z0-9]*\Z", fname):
            problems.append(f"{label}.functions[{i}]: a function name looks like resetCamera (no parameters in this version)")
            continue
        generated = {m + a["property"] for a in attrs_out for m in ("get", "set", "__process")}
        inherited = {m + str(a.get("propertyName", "")) for a in base_attrs.values() for m in ("get", "set")}
        if fname in LIFECYCLE or fname in generated or fname in inherited or any(f["name"] == fname for f in functions):
            problems.append(f"{label}.functions[{i}]: '{fname}' is already a member of the control class "
                            "(a lifecycle method, a getter / setter, or given twice); choose another name")
            continue
        functions.append({"name": fname, "description": str(f.get("description", "")) if isinstance(f, dict) else ""})
    for k in ("width", "height"):
        if spec.get(k) is not None and (not isinstance(spec[k], int) or not 1 <= spec[k] <= 4000):
            problems.append(f"{label}: {k} must be a whole number of pixels, 1 to 4000")
    if problems:
        return None, problems
    return {"name": name, "namespace": ns, "base": base_full, "description": str(spec.get("description") or ""),
            "display_name": str(spec.get("display_name") or name), "width": spec.get("width") or 150, "height": spec.get("height") or 100,
            "attributes": attrs_out, "events": events, "functions": functions, "dir": str(spec.get("dir") or name)}, []


def _type_ref(t: str, db: Optional[SchemaDB]) -> Optional[str]:
    t = t.strip()
    if t.startswith("tchmi:"):
        return t
    for k in GENERAL_TYPES:
        if k.lower() == t.lower():
            return GENERAL_PREFIX + k
    if db is not None:
        for k in db.types:
            if k.lower() == t.lower():
                return FRAMEWORK_PREFIX + k
    return None


def _css(c: dict[str, Any]) -> str:
    return "TcHmi_Controls_" + c["namespace"].split(".")[-1] + "_" + c["name"]


def control_files(c: dict[str, Any], bundle: str) -> dict[str, str | bytes]:
    """Relative path inside the control folder -> content."""
    css = _css(c)
    desc = {"$schema": "../.hmiframework/Schema/ControlDescription.Schema.json", "apiVersion": 1, "name": c["name"], "namespace": c["namespace"],
            "displayName": c["display_name"], "version": {"full": "1.0.0.0", "major": 1, "minor": 0, "revision": 0, "build": 0},
            "visible": True, "themeable": "Standard", "base": c["base"], "description": c["description"],
            "properties": {"containerControl": False, "geometry": {"width": c["width"], "height": c["height"]}},
            "icons": [{"name": "Icons/16x16.png", "width": 16, "height": 16}], "template": "Template.html",
            "dependencyFiles": [{"name": f"{c['name']}.js", "type": "EsModule", "description": "Contains all the main logic."},
                                {"name": "Style.css", "type": "Stylesheet", "description": "Theme independent style"}],
            "themes": {},
            "attributes": [{"name": a["attribute"], "propertyName": a["property"], "propertySetterName": "set" + a["property"],
                            "propertyGetterName": "get" + a["property"], "displayName": a["property"], "visible": True, "themeable": "Standard",
                            "displayPriority": 10 + 10 * i, "type": a["type"], "category": a["category"], "description": a["description"],
                            "readOnly": False, "bindable": a["bindable"], "heritable": True, "defaultValue": None, "defaultValueInternal": a["default"]}
                           for i, a in enumerate(c["attributes"])],
            "attributeCategories": [],
            "functions": [{"name": f["name"], "displayName": f["name"], "description": f["description"], "type": None, "category": "Common",
                           "heritable": True, "params": [], "visible": True} for f in c["functions"]],
            "events": [{"name": e["name"], "displayName": e["name"], "visible": True, "displayPriority": 10, "category": "Control",
                        "description": e["description"], "heritable": True, "arguments": []} for e in c["events"]],
            "dataTypes": [{"schema": "Schema/Types.Schema.json"}]}
    types = {"$schema": "http://json-schema.org/draft-04/schema", "definitions": {f"{c['namespace']}.{c['name']}": {
        "type": "object", "frameworkInstanceOf": c["base"], "frameworkControlType": c["name"], "frameworkControlNamespace": c["namespace"]}}}
    template = f'<div class="{css}-Template tchmi-box">\n</div>\n'
    style = (f"/* {c['name']}: theme independent style. Generated by the twincat-visu-mcp engine from bundle '{comment_text(bundle)}'.\n"
             "   Version history\n     1.0  generated */\n\n"
             f".{css} {{\n    overflow: hidden;\n}}\n\n.{css}-Template {{\n    width: 100%;\n    height: 100%;\n}}\n")
    return {"Description.json": dumps(desc) + "\n", "Schema/Types.Schema.json": dumps(types) + "\n", "Template.html": template,
            "Style.css": style, f"{c['name']}.js": control_script(c, bundle), "Icons/16x16.png": icon_png()}


def _converter(type_ref: str) -> str:
    t = type_ref.rsplit("/", 1)[-1]
    if t in ("Boolean", "BOOL"):
        return "TcHmi.ValueConverter.toBoolean(valueNew, {d})"
    if t in GENERAL_TYPES and GENERAL_TYPES[t].get("type") == "number":
        return "TcHmi.ValueConverter.toNumber(valueNew, {d})"
    if t in GENERAL_TYPES and GENERAL_TYPES[t].get("type") == "string":
        return "TcHmi.ValueConverter.toString(valueNew, {d})"
    return "(valueNew === null || valueNew === undefined ? {d} : valueNew)"


def control_script(c: dict[str, Any], bundle: str) -> str:
    css = _css(c)
    bundle = comment_text(bundle)
    L = [f"// {c['name']}.js - TwinCAT HMI framework control {c['namespace']}.{c['name']}.",
         f"// Generated by the twincat-visu-mcp engine from bundle '{bundle}'. Plain JavaScript ES module with the global",
         "// TcHmi object, after Beckhoff's sample ModuleImportsJs (TE2000_Client_Samples/ExampleControls).",
         "// Status: NOT built or loaded in TwinCAT HMI Engineering by the engine. Fill in __process* with what the control draws.",
         "//", "// Version history", "//   1.0  generated", "",
         f"export class {c['name']} extends {c['base']} {{", "",
         "    /**", "     * Constructor of the control",
         "     * @param {JQuery} element Element from HTML (internal, do not use)",
         "     * @param {JQuery} pcElement precompiled Element (internal, do not use)",
         "     * @param {TcHmi.Controls.ControlAttributeList} attrs Attributes defined in HTML in a special format (internal, do not use)", "     */",
         "    constructor(element, pcElement, attrs) {", "        super(element, pcElement, attrs);"]
    L += [f"        /** Value of the attribute {a['attribute']}; undefined until the framework has called the setter. */\n        this.__{a['property'][0].lower() + a['property'][1:]} = undefined;" for a in c["attributes"]]
    L += ["    }", "",
          "    /** Raised after the control was added to the control cache and the constructors of all base classes were called. */",
          "    __previnit() {", f"        this.__elementTemplateRoot = this.__element.find('.{css}-Template');",
          "        if (this.__elementTemplateRoot.length === 0) {", "            throw new Error('Invalid Template.html');", "        }",
          "        super.__previnit();", "    }", "",
          "    /** Is called during control initialization after the attribute setters have been called. */",
          "    __init() {", "        super.__init();", "    }", "",
          "    /** Is called by the system after the control instance is inserted into the active DOM. */",
          "    __attach() {", "        super.__attach();", "    }", "",
          "    /** Is called by the system when the control instance is no longer part of the active DOM. */",
          "    __detach() {", "        super.__detach();", "    }", "",
          "    /** Destroy the current control instance. Will be called automatically if the framework destroys the control instance! */",
          "    destroy() {", "        if (this.__keepAlive) {", "            return;", "        }", "        super.destroy();", "    }"]
    for a in c["attributes"]:
        field = "__" + a["property"][0].lower() + a["property"][1:]
        default = json.dumps(a["default"])
        L += ["", f"    /**", f"     * Setter function for '{a['attribute']}' attribute.", "     * @param {any} valueNew the new value or null", "     */",
              f"    set{a['property']}(valueNew) {{", f"        const converted = {_converter(a['type']).format(d=default)};",
              f"        if (converted === this.{field}) {{", "            return;", "        }", f"        this.{field} = converted;",
              f"        TcHmi.EventProvider.raise(this.__id + '.onPropertyChanged', {{ propertyName: '{a['property']}' }});",
              f"        this.__process{a['property']}();", "    }", "",
              f"    /** Getter function for '{a['attribute']}' attribute. */", f"    get{a['property']}() {{", f"        return this.{field};", "    }", "",
              f"    /** Processor function for '{a['attribute']}' attribute: update what the control shows. */",
              f"    __process{a['property']}() {{", "    }"]
    for f in c["functions"]:
        L += ["", f"    /** Function of the control. {comment_text(f['description'])} */", f"    {f['name']}() {{", "    }"]
    L += ["}", "", "/*", " * Register Control class object for control", " */",
          f"TcHmi.Controls.registerEx('{c['name']}', '{c['namespace']}', {c['name']});", ""]
    return "\n".join(L)


def icon_png() -> bytes:
    """A 16 x 16 icon (a square in the house accent colour), so the control shows in the toolbox."""
    w = 16
    rows = []
    for y in range(w):
        row = b"\x00"
        for x in range(w):
            inside = 2 <= x <= 13 and 2 <= y <= 13
            row += bytes((60, 130, 200, 255)) if inside else bytes((0, 0, 0, 0))
        rows.append(row)

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, w, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


# ----------------------------------------------------------------------------------------- config edits

def add_language(config: dict[str, Any], locale: str, rel_path: str) -> bool:
    langs = config.setdefault("languages", {})
    if locale in langs:
        return False
    langs[locale] = rel_path
    return True


def add_dependency(config: dict[str, Any], js_name: str) -> bool:
    deps = config.setdefault("dependencyFiles", [])
    if any(isinstance(d, dict) and d.get("name", "").lower() == js_name.lower() for d in deps):
        return False
    deps.append({"name": js_name, "description": "", "type": "EsModule"})
    return True


def add_ts_file(tsconfig: dict[str, Any], rel: str) -> bool:
    """tsconfig.tpl.json / tsconfig.json: rel (relative to the project folder, forward slashes) appended to
    "files", which is made as the last key when the file has none. False when it is listed already (letter case and
    slashes aside), or "files" is not a list (left alone)."""
    files = tsconfig.setdefault("files", [])
    if not isinstance(files, list) or any(isinstance(f, str) and f.replace("\\", "/").lower() == rel.lower() for f in files):
        return False
    files.append(rel)
    return True


def add_theme_resource(config: dict[str, Any], theme_name: str, rel: str, rtype: str) -> bool:
    """List a file as a resource of a theme in tchmiconfig.json (the entry is made when the project has none for
    it). False when it is listed already, or "themes" / the entry is not an object (left alone)."""
    themes = config.setdefault("themes", {})
    if not isinstance(themes, dict):
        return False
    entry = themes.setdefault(theme_name, {"resources": [], "replacesThemeForControls": [], "replacesThemeForPackageComponents": []})
    res = entry.setdefault("resources", []) if isinstance(entry, dict) else None
    if not isinstance(res, list) or any(isinstance(r, dict) and str(r.get("name", "")).replace("\\", "/").lower() == rel.lower() for r in res):
        return False
    res.append({"name": rel, "description": "", "type": rtype})
    return True


def add_theme(config: dict[str, Any], name: str, theme_rel: str, css_rel: str, activate: bool) -> bool:
    themes = config.setdefault("themes", {})
    changed = False
    if name not in themes:
        themes[name] = {"resources": [{"name": theme_rel, "description": "", "type": "ThemedValues"},
                                      {"name": css_rel, "description": "", "type": "Stylesheet"}],
                        "replacesThemeForControls": [], "replacesThemeForPackageComponents": []}
        changed = True
    if activate and config.get("activeTheme") != name:
        config["activeTheme"] = name
        changed = True
    return changed


# tchmiconfig.json list and default flags per page type, as the Designer writes them in 14.x projects
PAGE_LISTS: dict[str, tuple[str, dict[str, bool]]] = {
    ".content": ("content", {"preload": False, "keepAlive": False, "loadSync": False, "preloadBindings": False}),
    ".usercontrol": ("userControls", {}),
    ".view": ("views", {"preload": False, "keepAlive": False, "preloadBindings": False}),
}


def add_page(config: dict[str, Any], rel_path: str) -> bool:
    """List a page (path relative to the project folder) in tchmiconfig.json "content" / "userControls" / "views"
    as the Designer does. A list kept in url order (case ignored) stays in order; any other list gets the entry
    at its end. Returns False when the page is already listed, the file type has no list, or the list is not a
    list (left alone)."""
    rel_path = rel_path.replace("\\", "/")
    kind = PAGE_LISTS.get(Path(rel_path).suffix.lower())
    if kind is None:
        return False
    key, flags = kind
    entries = config.setdefault(key, [])
    if not isinstance(entries, list):
        return False
    urls = [str(e.get("url", "")).replace("\\", "/").lower() for e in entries if isinstance(e, dict)]
    if rel_path.lower() in urls:
        return False
    entry = {"url": rel_path, **flags}
    if urls == sorted(urls) and len(urls) == len(entries):
        at = next((i for i, u in enumerate(urls) if u > rel_path.lower()), len(entries))
        entries.insert(at, entry)
    else:
        entries.append(entry)
    return True


def add_manifest_control(manifest: dict[str, Any], folder: str) -> bool:
    mods = manifest.setdefault("modules", [])
    base = "./" + folder.replace("\\", "/").strip("./")
    if any(isinstance(m, dict) and m.get("type") == "Control" and m.get("basePath", "").rstrip("/").lower() == base.lower() for m in mods):
        return False
    mods.append({"type": "Control", "basePath": base, "descriptionFile": "Description.json", "toolboxCategory": ""})
    return True
