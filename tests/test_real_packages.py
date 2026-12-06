"""Checks against Beckhoff's real packages. TWINCAT_VISU_PACKAGES must point at the folder that holds
Beckhoff.TwinCAT.HMI.Framework.* and Beckhoff.TwinCAT.HMI.Controls.*: run-tests.ps1 and the GitHub workflow
fetch Framework 14.3.500 and Controls 14.4.64 from nuget.org with tools/fetch-test-packages.ps1. Without it
every test here FAILS (no test may be skipped); before 2026-12-06 they were skipped, also on GitHub.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  Fails instead of skipping when the packages are not given."""
import os
from pathlib import Path

import pytest

from conftest import golden_files
from twincat_visu_mcp.te2000 import build, schema
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.lint import lint_file

PKG = os.environ.get("TWINCAT_VISU_PACKAGES", "")


@pytest.fixture(scope="module", autouse=True)
def _packages_are_given():
    """Module scope, so it runs before the module fixture `real`, which would otherwise fail first with a
    less helpful message."""
    if not PKG or not Path(PKG).is_dir():
        pytest.fail(f"TWINCAT_VISU_PACKAGES is {'not set' if not PKG else repr(PKG) + ', not a folder'}. Run the tests with "
                    "run-tests.cmd (it fetches the packages), or: powershell -File tools\\fetch-test-packages.ps1 -Destination "
                    ".test-packages, then set TWINCAT_VISU_PACKAGES to that folder", pytrace=False)


BTN = "TcHmi.Controls.Beckhoff.TcHmiButton"


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    old = os.environ.get("TWINCAT_VISU_DATA")
    os.environ["TWINCAT_VISU_DATA"] = str(tmp_path_factory.mktemp("data"))
    try:
        yield schema.SchemaDB(schema.ingest([Path(PKG)]))
    finally:
        if old is None:
            os.environ.pop("TWINCAT_VISU_DATA", None)
        else:
            os.environ["TWINCAT_VISU_DATA"] = old


def test_package_is_large_enough_to_be_real(real):
    s = real.summary()
    assert s["controls"] >= 60 and s["attributes"] >= 1000 and s["value_types"] >= 60


@pytest.mark.parametrize("control", ["TcHmiButton", "TcHmiTextblock", "TcHmiRectangle", "TcHmiEventGrid", "TcHmiRecipeSelect", "TcHmiNumericInput",
                                     "TcHmiCombobox", "TcHmiDatagrid", "TcHmiTrendLineChart", "TcHmiContainer", "TcHmiRegion", "TcHmiHtmlHost", "TcHmiGrid"])
def test_expected_controls_exist(real, control):
    full = real.resolve_control(control)
    assert real.chain_complete(full) and "data-tchmi-left" in real.attributes(full)


def test_region_is_a_system_control(real):
    assert real.resolve_control("TcHmiRegion") == "TcHmi.Controls.System.TcHmiRegion"


@pytest.mark.parametrize("attr", ["data-tchmi-text", "data-tchmi-text-color", "data-tchmi-text-font-size", "data-tchmi-text-font-weight",
                                  "data-tchmi-background-color", "data-tchmi-border-radius", "data-tchmi-box-shadow", "data-tchmi-class-names",
                                  "data-tchmi-opacity", "data-tchmi-trigger", "data-tchmi-left-unit"])
def test_button_attributes(real, attr):
    assert attr in real.attributes(BTN)


def test_shapes_use_fill_and_stroke(real):
    a = real.attributes(real.resolve_control("TcHmiRectangle"))
    assert "data-tchmi-fill-color" in a and "data-tchmi-stroke-color" in a and "data-tchmi-text" not in a


def test_numeric_input_uses_value_font_attributes(real):
    a = real.attributes(real.resolve_control("TcHmiNumericInput"))
    assert "data-tchmi-value-font-size" in a and "data-tchmi-text-font-size" not in a


@pytest.mark.parametrize("type_name", ["SolidColor", "Color", "LinearGradientColor", "Padding", "BorderRadius", "BoxShadowList", "TriggerList", "MeasurementUnit", "FontWeight"])
def test_value_types_exist(real, type_name):
    assert real.type_schema(schema.FRAMEWORK_PREFIX + type_name)[1]


def test_colour_accepts_hex_rgba_and_gradient(real):
    ref = schema.FRAMEWORK_PREFIX + "Color"
    s = real.type_schema(ref)[0]
    assert real.validate({"color": "#102030"}, s) == [] and real.validate({"color": "rgba(1, 2, 3, 1)"}, s) == []
    assert real.validate({"angle": 90, "stopPoints": [{"color": "red", "stop": "0%"}, {"color": "blue", "stop": "100%"}]}, s) == []
    assert real.validate("red", s)


def test_trigger_action_types_come_from_the_package(real):
    assert {"Condition", "WriteToSymbol", "Function"} <= real.trigger_action_types()


@pytest.mark.parametrize("path", golden_files(), ids=lambda p: p.name)
def test_beckhoff_sample_pages_have_no_errors_against_the_real_schema(real, path):
    errors = [f.text() for f in lint_file(path, real, {}) if f.level == "ERROR"]
    assert errors == []


def test_build_a_styled_page_with_the_real_schema(real):
    spec = {"file_name": "Check.content", "root": {"props": {"width": 1280, "height": 720}}, "controls": [
        {"type": "TcHmiContainer", "id": "chk_card", "props": {
            "left": 24, "top": 24, "width": 420, "height": 220,
            "background-color": {"angle": 180, "stopPoints": [{"color": "rgba(50, 55, 62, 1)", "stop": "0%"}, {"color": "rgba(40, 44, 50, 1)", "stop": "100%"}]},
            "border-radius": {"topLeft": 12, "topLeftUnit": "px", "topRight": 12, "topRightUnit": "px", "bottomLeft": 12, "bottomLeftUnit": "px", "bottomRight": 12, "bottomRightUnit": "px"},
            "box-shadow": [{"color": {"color": "rgba(0, 0, 0, 0.45)"}, "offsetX": 0, "offsetXUnit": "px", "offsetY": 6, "offsetYUnit": "px", "blur": 18, "blurUnit": "px", "spread": 0, "spreadUnit": "px", "inset": False}]},
         "children": [{"type": "TcHmiButton", "id": "chk_btn", "props": {"left": 16, "top": 150, "width": 140, "height": 44, "text": "%s%PLC1.MAIN.sCaption%/s%"}}]}]}
    res = build.build(spec, real)
    assert res["errors"] == [] and len(res["bindings"]) == 1
    assert [c.id for c in pg.parse_text(res["text"]).controls()] == ["Check", "chk_card", "chk_btn"]


def test_build_rejects_what_the_real_schema_does_not_know(real):
    with pytest.raises(build.SpecError):
        build.build({"file_name": "X.content", "controls": [{"type": "TcHmiRectangle", "id": "r", "props": {"text": "no text on shapes"}}]}, real)


# ------------------------------------------------- 0.3: examples, patterns, engine, design, 3D control (real packages)

from twincat_visu_mcp.te2000 import design, engine  # noqa: E402
from twincat_visu_mcp.te2000 import patterns as pattern_store  # noqa: E402
from twincat_visu_mcp.te2000.examples import BUILTIN, Library, builtin_root  # noqa: E402

# Built-in pages whose controls are all in Beckhoff's Controls and Framework packages.
REBUILDABLE = ["event-grid-page", "event-grid-with-details", "recipe-select-page", "recipe-buttons-page", "settings-page",
               "datagrid-filter-sort", "region-with-slides", "user-control-cylinder", "user-control-info-card"]
SCENE3D = Path(__file__).parent.parent / "controls"


@pytest.fixture(scope="module")
def lib():
    return Library({BUILTIN: builtin_root()})


def test_no_built_in_example_page_rebuilds_to_something_else(real, lib):
    """Page -> spec -> page must give the same page or say why it cannot: never a silently different page."""
    from twincat_visu_mcp.te2000.spec import rebuild_check
    status = {}
    for f in lib.files(BUILTIN):
        status.setdefault(rebuild_check(lib.page(f), real)["rebuild"]["status"], []).append(f.name)
    assert "differs" not in status, status.get("differs")
    assert len(status.get("identical", [])) >= 30


@pytest.mark.parametrize("name", REBUILDABLE)
def test_page_patterns_from_beckhoff_rebuild_identically(real, lib, name):
    r = pattern_store.resolve(name, lib, real)
    assert r["rebuild"] == {"status": "identical", "differences": []}
    assert [x for x in r["losses"] if x["blocking"]] == []


@pytest.mark.parametrize("name", REBUILDABLE)
def test_page_patterns_build_again_under_a_new_name_and_prefix(real, lib, name):
    ext = pattern_store.find(name)["file"].rsplit(".", 1)[1]
    r = pattern_store.resolve(name, lib, real, id_prefix="zz", file_name=f"Copy.{ext}")
    res = build.build(r["spec"], real)
    assert res["errors"] == [] and res["text"].startswith('<div id="Copy" ')


@pytest.mark.parametrize("name", ["datagrid-paging", "symbol-lamp", "house-card", "house-kpi-tile"])
def test_control_and_snippet_patterns_build_inside_a_page(real, lib, name):
    r = pattern_store.resolve(name, lib, real, id_prefix="zz")
    res = build.build({"file_name": "Host.content", "root": {"props": {"width": 1280, "height": 720}}, "controls": r["spec"]["controls"]}, real)
    assert res["errors"] == []


def test_the_valve_bundle_plans_cleanly_and_applies(real, lib, tmp_path):
    project = tmp_path / "Hmi"
    project.mkdir()
    (project / "Hmi.hmiproj").write_text('<Project>\n  <ItemGroup>\n    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>', encoding="utf-8")
    (project / "packages.config").write_text('<packages><package id="Beckhoff.TwinCAT.HMI.Framework" version="14.7.23" /></packages>', encoding="utf-8")
    pl = engine.plan(pattern_store.resolve("house-dosing-valve", lib, real)["bundle"], project, real)
    assert pl["ok"] and pl["problems"] == [] and [f.text() for f in pl["findings"] if f.level != "INFO"] == []
    assert [o.path for o in pl["outputs"]] == ["UserControls/DosingValve.usercontrol", "UserControls/DosingValve.usercontrol.json", "Pages/Valves.content"]
    symbols = sorted({b["expression"] for b in pl["bindings"] if b["marker"] == "s"})
    assert symbols == ["PLC1.GVL_HMI.bValve1BulkOpen", "PLC1.GVL_HMI.bValve1FineOpen", "PLC1.GVL_HMI.bValve2BulkOpen", "PLC1.GVL_HMI.bValve2FineOpen"]
    res = engine.apply(pl, register=True)
    assert len(res["written"]) == 3 and len(res["registered"]) == 3
    for f in ("UserControls/DosingValve.usercontrol", "Pages/Valves.content"):
        assert [x for x in lint_file(project / f, real, {}) if x.level == "ERROR"] == []
    assert engine.plan(pattern_store.resolve("house-dosing-valve", lib, real)["bundle"], project, real)["registration"]["missing"] == []


@pytest.mark.parametrize("name", ["house-card", "house-kpi-tile"])
def test_house_snippets_pass_the_balanced_design_check_on_the_house_page_colour(real, lib, name):
    spec = {"file_name": "T.content", "root": {"props": {"width": 800, "height": 480, "background-color": {"color": "rgba(28, 30, 34, 1)"}}},
            "controls": pattern_store.resolve(name, lib, real)["spec"]["controls"]}
    r = design.check_page(pg.parse_text(build.build(spec, real)["text"], "T.content"), design.load_profile("balanced"))
    assert r["findings"] == [] and r["coverage"]["contrast_checked"] >= 1


def test_the_valve_bundle_passes_the_balanced_design_check(real, lib, tmp_path):
    pl = engine.plan(pattern_store.resolve("house-dosing-valve", lib, real)["bundle"], tmp_path, real)
    for o in pl["outputs"]:
        if o.kind != "user-control-parameters":
            assert design.check_page(pg.parse_text(o.text, o.path), design.load_profile("balanced"))["findings"] == [], o.path


def test_the_3d_control_can_be_ingested_and_used_in_a_page(tmp_path_factory):
    old = os.environ.get("TWINCAT_VISU_DATA")
    os.environ["TWINCAT_VISU_DATA"] = str(tmp_path_factory.mktemp("data3d"))
    try:
        db = schema.SchemaDB(schema.ingest([Path(PKG), SCENE3D]))
    finally:
        if old is None:
            os.environ.pop("TWINCAT_VISU_DATA", None)
        else:
            os.environ["TWINCAT_VISU_DATA"] = old
    full = db.resolve_control("Scene3d")
    assert full == "TcHmi.Controls.Transflo.Scene3d" and db.chain_complete(full)
    own = [k for k, v in db.attributes(full).items() if v["definedIn"] == full]
    assert own == ["data-tchmi-scene", "data-tchmi-values", "data-tchmi-max-fps", "data-tchmi-interactive"]
    assert {".onSceneLoaded", ".onSceneError", ".onPartPressed"} <= set(db.events(full))
    scene = {"parts": [{"name": "tank", "shape": "cylinder", "size": [100, 300]}],
             "motions": [{"part": "tank", "property": "scale.y", "channel": "fLevel", "in": [0, 100], "out": [0.01, 1]}]}
    spec = {"file_name": "Tank3d.content", "controls": [{"type": "Scene3d", "id": "t3d_View", "props": {
        "left": 0, "top": 0, "width": 800, "height": 600, "scene": scene, "values": "%s%PLC1.GVL_HMI.stTank%/s%", "max-fps": 15, "interactive": True,
        "trigger": [{"event": "t3d_View.onPartPressed", "actions": []}]}}]}
    res = build.build(spec, db)
    assert res["findings"] == [] and 'data-tchmi-max-fps="15"' in res["text"]
    with pytest.raises(build.SpecError, match="does not fit"):
        build.build({"file_name": "Bad.content", "controls": [{"type": "Scene3d", "id": "x", "props": {"scene": {"parts": "none"}}}]}, db)
