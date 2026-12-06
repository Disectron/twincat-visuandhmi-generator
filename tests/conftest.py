"""Shared fixtures, and the rule that no test may be skipped.

The unit tests never depend on Beckhoff's real packages: `mini_packages` writes a small synthetic package
tree (same file layout and JSON keys as the real one) and `db` ingests it. Tests that use the real packages
are in test_real_packages.py; they need TWINCAT_VISU_PACKAGES (run-tests.ps1 and the GitHub workflow fetch the
packages with tools/fetch-test-packages.ps1) and FAIL without it.

No test may be skipped (Ryan, 2026-12-06): a skipped test reads as "fine" in a summary although it proved
nothing. pytest_runtest_makereport below turns every skip into a failure that names the reason.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  A skipped test is reported as failed.
"""
import json
from pathlib import Path

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.skipped and not hasattr(report, "wasxfail"):
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) and len(report.longrepr) == 3 else str(report.longrepr)
        report.outcome = "failed"
        report.longrepr = f"this test was skipped ({reason}), and no test may be skipped: make it run, or delete it"

FW = "tchmi:framework#/definitions/"
GEN = "tchmi:general#/definitions/"

TYPES = {
    "Id": {"type": "string"},
    "ControlType": {"type": "string"},
    "SolidColor": {"title": "SolidColor", "type": "object", "properties": {"color": {"type": "string", "minLength": 1}},
                   "additionalProperties": False, "required": ["color"]},
    "StopPoint": {"type": "object", "properties": {"color": {"type": "string"}, "stop": {"type": "string"}}},
    "LinearGradientColor": {"type": "object", "properties": {"angle": {"type": "number"},
                            "stopPoints": {"type": "array", "items": {"$ref": "#/definitions/StopPoint"}, "minItems": 2}}},
    "Color": {"anyOf": [{"$ref": "#/definitions/SolidColor"}, {"$ref": "#/definitions/LinearGradientColor"}, {"type": "null"}]},
    "MeasurementValue": {"type": "number"},
    "MeasurementUnit": {"type": "string", "enum": ["px", "%"], "default": "px"},
    "FontWeight": {"type": "string", "enum": ["Normal", "Bold", "Auto"]},
    "Visibility": {"type": "string", "enum": ["Visible", "Hidden", "Collapsed"]},
    "ContentPath": {"type": "string", "minLength": 1},
    "ClassNameList": {"type": "array", "items": {"type": "string"}},
    "BorderRadius": {"type": "object", "required": ["topLeft", "topRight", "bottomLeft", "bottomRight"],
                     "properties": {k: {"type": "number"} for k in ("topLeft", "topRight", "bottomLeft", "bottomRight")}
                     | {k + "Unit": {"$ref": "tchmi:framework#/definitions/MeasurementUnit"} for k in ("topLeft", "topRight", "bottomLeft", "bottomRight")}},
    "BoxShadowList": {"type": "array", "items": {"type": "object", "properties": {
        "color": {"$ref": "#/definitions/SolidColor"}, "offsetX": {"type": "number"}, "offsetY": {"type": "number"},
        "blur": {"type": "number", "minimum": 0}, "inset": {"type": "boolean"}}}},
    "Trigger": {"definitions": {"action": {"type": "object", "properties": {"objectType": {"type": "string"}}}}},
    "TriggerList": {"type": "array", "items": {"type": "object", "properties": {
        "event": {"type": "string"}, "actions": {"type": "array", "items": {"$ref": "#/definitions/Trigger/definitions/action"}}}}},
}


def attr(name, type_, **kw):
    a = {"name": name, "propertyName": kw.pop("prop", name.replace("data-tchmi-", "").title().replace("-", "")),
         "propertyGetterName": "get", "displayName": name.replace("data-tchmi-", "").replace("-", " ").title(),
         "visible": True, "type": type_, "category": "Common", "description": "", "readOnly": False, "bindable": True,
         "heritable": True, "defaultValueInternal": None}
    a.update(kw)
    return a


def desc(name, namespace, base, attributes=(), events=(), functions=(), visible=True, version="14.0.0.0"):
    return {"$schema": "../../Schema/ControlDescription.Schema.json", "apiVersion": 1, "name": name, "namespace": namespace,
            "displayName": name, "version": {"full": version}, "visible": visible, "base": base, "description": f"{name} (synthetic)",
            "attributes": list(attributes),
            "events": [{"name": e, "heritable": h, "description": ""} for e, h in events],
            "functions": [{"name": f, "heritable": True, "description": "", "params": []} for f in functions]}


def dims():
    out = []
    for d in ("left", "top", "width", "height", "right", "bottom"):
        out.append(attr(f"data-tchmi-{d}", FW + "MeasurementValue"))
        out.append(attr(f"data-tchmi-{d}-unit", FW + "MeasurementUnit", refTo=d.title(), defaultValueInternal="px"))
    return out


SYS = "TcHmi.Controls.System"
BK = "TcHmi.Controls.Beckhoff"

FRAMEWORK = [
    desc("TcHmiControl", SYS, None, visible=False, attributes=[
        attr("id", FW + "Id", readOnly=True), attr("data-tchmi-type", FW + "ControlType", readOnly=True), *dims(),
        attr("data-tchmi-background-color", FW + "Color"), attr("data-tchmi-border-radius", FW + "BorderRadius"),
        attr("data-tchmi-box-shadow", FW + "BoxShadowList"), attr("data-tchmi-class-names", FW + "ClassNameList"),
        attr("data-tchmi-visibility", FW + "Visibility", defaultValueInternal="Visible"),
        attr("data-tchmi-is-enabled", GEN + "Boolean", defaultValueInternal=True),
        attr("data-tchmi-opacity", GEN + "Number", defaultValueInternal=1),
        attr("data-tchmi-tooltip", GEN + "String"), attr("data-tchmi-trigger", FW + "TriggerList", visible=False),
        attr("data-tchmi-zindex", GEN + "UDINT", bindable=False),
        attr("data-tchmi-base-only", GEN + "String", heritable=False)],
        events=[(".onPressed", True), (".onAttached", True), (".onBaseOnly", False)]),
    desc("TcHmiContainerControl", SYS, f"{SYS}.TcHmiControl", visible=False),
    desc("TcHmiPartial", SYS, f"{SYS}.TcHmiContainerControl", visible=False),
    desc("TcHmiContent", SYS, f"{SYS}.TcHmiPartial", visible=False),
    desc("TcHmiView", SYS, f"{SYS}.TcHmiPartial", visible=False),
    desc("TcHmiUserControl", SYS, f"{SYS}.TcHmiPartial", visible=False),
    desc("TcHmiContainer", SYS, f"{SYS}.TcHmiContainerControl"),
    desc("TcHmiHtmlHost", SYS, f"{SYS}.TcHmiControl", functions=["setInnerHtml"]),
    desc("TcHmiRegion", SYS, f"{SYS}.TcHmiControl", attributes=[attr("data-tchmi-target-content", FW + "ContentPath")],
         events=[(".onTargetContentReplaced", True)]),
    desc("TcHmiUserControlHost", SYS, f"{SYS}.TcHmiControl", visible=False,
         attributes=[attr("data-tchmi-target-user-control", FW + "ContentPath", readOnly=True)]),
]

TEXT_ATTRS = [attr("data-tchmi-text", GEN + "String"), attr("data-tchmi-text-color", FW + "SolidColor"),
              attr("data-tchmi-text-font-size", FW + "MeasurementValue"),
              attr("data-tchmi-text-font-size-unit", FW + "MeasurementUnit", refTo="TextFontSize", defaultValueInternal="px"),
              attr("data-tchmi-text-font-weight", FW + "FontWeight"), attr("data-tchmi-word-wrap", GEN + "Boolean")]

CONTROLS = [
    desc("TcHmiButton", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[
        *TEXT_ATTRS, attr("data-tchmi-state-Images", GEN + "Any"),
        attr("data-tchmi-button-style", FW + "TcHmi.Controls.Beckhoff.TcHmiButton.Style")],
        events=[(".onStateChanged", True)]),
    desc("TcHmiTextblock", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=TEXT_ATTRS),
    desc("TcHmiRectangle", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[
        attr("data-tchmi-fill-color", FW + "Color"), attr("data-tchmi-stroke-color", FW + "SolidColor"),
        attr("data-tchmi-stroke-thickness", GEN + "Number")]),
    desc("Orphan", "TcHmi.Controls.Other", "TcHmi.Controls.Missing.Base", version="14.1.0.0", attributes=[attr("data-tchmi-own", GEN + "String")]),
]


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def write_packages(root: Path) -> Path:
    """Create the synthetic package tree and return its folder."""
    fw = root / "Beckhoff.TwinCAT.HMI.Framework.14.0.0" / "runtimes" / "native1.12-tchmi"
    ct = root / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi"
    _write(fw / "Schema" / "Types.Schema.json", {"$schema": "http://json-schema.org/draft-04/schema#", "definitions": TYPES})
    _write(fw / "Description.json", {"$schema": "Schema/FrameworkDescription.Schema.json", "version": {"full": "14.0.0.0"}, "events": []})
    for d in FRAMEWORK:
        _write(fw / "Controls" / "System" / d["name"] / "Description.json", d)
    for d in CONTROLS:
        _write(ct / d["name"] / "Description.json", d)
    _write(ct / "TcHmiButton" / "Schema" / "Types.Schema.json", {"definitions": {
        "TcHmi.Controls.Beckhoff.TcHmiButton.Style": {"type": "string", "enum": ["Flat", "Raised"]}}})
    (ct / "TcHmiButton" / "Broken").mkdir(parents=True)
    (ct / "TcHmiButton" / "Broken" / "Description.json").write_text("{ this is not json", encoding="utf-8")
    return root


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated data dir and one allowed project root."""
    data, roots = tmp_path / "data", tmp_path / "work"
    roots.mkdir()
    monkeypatch.setenv("TWINCAT_VISU_DATA", str(data))
    monkeypatch.setenv("TWINCAT_VISU_ROOTS", str(roots))
    return {"data": data, "roots": roots, "tmp": tmp_path}


@pytest.fixture
def mini_packages(tmp_path) -> Path:
    return write_packages(tmp_path / "pkgs")


@pytest.fixture
def db(env, mini_packages):
    from twincat_visu_mcp.te2000 import schema
    return schema.SchemaDB(schema.ingest([mini_packages]))


GOLDEN = Path(__file__).parent / "golden" / "beckhoff_te2000_client_samples"


def golden_files():
    return sorted(p for p in GOLDEN.iterdir() if p.suffix in (".content", ".view", ".usercontrol"))


BTN = f"{BK}.TcHmiButton"
TXT = f"{BK}.TcHmiTextblock"
RECT = f"{BK}.TcHmiRectangle"
CONTENT = f"{SYS}.TcHmiContent"


def page_src(body: str = "", root_type: str = CONTENT, root_id: str = "Page", root_attrs: str = ' data-tchmi-width="800" data-tchmi-height="480"') -> str:
    return f'<div id="{root_id}" data-tchmi-type="{root_type}"{root_attrs}>\n{body}\n</div>'
