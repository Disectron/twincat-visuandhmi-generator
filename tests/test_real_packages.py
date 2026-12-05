"""Checks against Beckhoff's real packages. Skipped unless TWINCAT_VISU_PACKAGES points at the folder that
holds Beckhoff.TwinCAT.HMI.Framework.* and Beckhoff.TwinCAT.HMI.Controls.* (set it in run-tests.ps1)."""
import os
from pathlib import Path

import pytest

from conftest import golden_files
from twincat_visu_mcp.te2000 import build, schema
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.lint import lint_file

PKG = os.environ.get("TWINCAT_VISU_PACKAGES", "")
pytestmark = pytest.mark.skipif(not PKG or not Path(PKG).is_dir(), reason="TWINCAT_VISU_PACKAGES not set")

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
