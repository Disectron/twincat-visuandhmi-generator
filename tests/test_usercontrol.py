"""usercontrol.py (parameter files) and the user-control parts of build.py."""
import json

import pytest

from conftest import SYS
from twincat_visu_mcp.te2000 import usercontrol as uc
from twincat_visu_mcp.te2000.build import SpecError, build

HOST = "TcHmiUserControlHost"
GENERAL = "tchmi:general#/definitions/"
FRAMEWORK = "tchmi:framework#/definitions/"


def uc_spec(parameters=None, controls=None, **extra):
    spec = {"file_name": "Valve.usercontrol", "root": {"props": {"width": 200, "height": 100}}, "controls": controls or []}
    if parameters is not None:
        spec["parameters"] = parameters
    spec.update(extra)
    return spec


# ------------------------------------------------------------------------------------------- names, types

@pytest.mark.parametrize("prop,attr", [("Title", "data-tchmi-title"), ("BulkOpen", "data-tchmi-bulkopen"), ("x", "data-tchmi-x"),
                                       ("Flow_Rate2", "data-tchmi-flow_rate2")])
def test_attribute_name_is_the_lower_case_property_name(prop, attr):
    assert uc.attribute_name(prop) == attr


@pytest.mark.parametrize("given,want", [
    ("BOOL", GENERAL + "BOOL"), ("bool", GENERAL + "BOOL"), ("Boolean", GENERAL + "Boolean"), ("String", GENERAL + "String"),
    ("string", GENERAL + "String"), ("REAL", GENERAL + "REAL"), ("Number", GENERAL + "Number"), ("Any", GENERAL + "Any"),
    ("Color", FRAMEWORK + "Color"), ("SolidColor", FRAMEWORK + "SolidColor"), ("solidcolor", FRAMEWORK + "SolidColor"),
    ("tchmi:server#/definitions/PLC1.ST_Valve", "tchmi:server#/definitions/PLC1.ST_Valve"),
    ("tchmi:project#/definitions/MyStruct", "tchmi:project#/definitions/MyStruct"),
])
def test_resolve_type(db, given, want):
    assert uc.resolve_type(given, db) == (want, None)


@pytest.mark.parametrize("given", ["", "  ", "NoSuchType", "ST_Valve", "PLC1.ST_Valve"])
def test_resolve_type_refuses_unknown_names(db, given):
    ref, problem = uc.resolve_type(given, db)
    assert ref is None and problem


def test_resolve_type_without_schema_still_knows_general_types():
    assert uc.resolve_type("INT", None) == (GENERAL + "INT", None)
    assert uc.resolve_type("Color", None)[0] is None


# ---------------------------------------------------------------------------------------------- normalise

def test_normalise_writes_a_parameter_the_way_the_designer_does(db):
    params, problems = uc.normalise([{"name": "Title", "type": "String"}], db)
    assert problems == []
    assert params == [{
        "name": "data-tchmi-title", "displayName": "Title", "allowSymbolExpressionsInObject": False, "visible": True,
        "type": GENERAL + "String", "category": "", "description": "", "requiredOnCompile": False, "readOnly": False,
        "bindable": True, "heritable": True, "propertyName": "Title", "propertySetterName": "setTitle",
        "propertyGetterName": "getTitle", "refTo": ""}]
    assert list(params[0]) == ["name", "displayName", "allowSymbolExpressionsInObject", "visible", "type", "category", "description",
                               "requiredOnCompile", "readOnly", "bindable", "heritable", "propertyName", "propertySetterName",
                               "propertyGetterName", "refTo"]


def test_normalise_puts_the_default_after_the_description(db):
    params, problems = uc.normalise([{"name": "Title", "type": "String", "default": "Valve"}], db)
    assert problems == []
    keys = list(params[0])
    assert keys[keys.index("description") + 1:keys.index("description") + 3] == ["defaultValue", "defaultValueInternal"]
    assert params[0]["defaultValue"] == params[0]["defaultValueInternal"] == "Valve"


def test_normalise_takes_optional_fields(db):
    params, _ = uc.normalise([{"name": "Level", "type": "REAL", "description": "fill level", "category": "Process", "bindable": False,
                               "read_only": True, "display_name": "Fill level"}], db)
    p = params[0]
    assert (p["description"], p["category"], p["bindable"], p["readOnly"], p["displayName"]) == ("fill level", "Process", False, True, "Fill level")


@pytest.mark.parametrize("params", [None, []])
def test_normalise_of_nothing(db, params):
    assert uc.normalise(params, db) == ([], [])


@pytest.mark.parametrize("params,message", [
    ("x", "must be a list"),
    ([5], "must be an object"),
    ([{"name": "A", "type": "BOOL", "colour": 1}], "unknown key"),
    ([{"type": "BOOL"}], "must start with a letter"),
    ([{"name": "1st", "type": "BOOL"}], "must start with a letter"),
    ([{"name": "has space", "type": "BOOL"}], "must start with a letter"),
    ([{"name": "has-dash", "type": "BOOL"}], "must start with a letter"),
    ([{"name": "data-tchmi-title", "type": "BOOL"}], "give the property name"),
    ([{"name": "A", "type": "BOOL"}, {"name": "a", "type": "BOOL"}], "already exists"),
    ([{"name": "Width", "type": "Number"}], "already an attribute of TcHmiUserControl"),
    ([{"name": "Opacity", "type": "Number"}], "already an attribute of TcHmiUserControl"),
    ([{"name": "A"}], "type is missing"),
    ([{"name": "A", "type": "Nope"}], "not a general type"),
    ([{"name": "A", "type": "BOOL", "default": "yes"}], "default does not fit"),
    ([{"name": "A", "type": "SolidColor", "default": {"colour": "red"}}], "default does not fit"),
])
def test_normalise_reports_problems(db, params, message):
    out, problems = uc.normalise(params, db)
    assert any(message in p for p in problems), problems


def test_normalise_reports_every_problem_and_keeps_the_good_ones(db):
    out, problems = uc.normalise([{"name": "Good", "type": "BOOL"}, {"name": "1bad", "type": "BOOL"}, {"name": "B", "type": "Nope"}], db)
    assert [p["propertyName"] for p in out] == ["Good"]
    assert len(problems) == 2


def test_normalise_accepts_a_fitting_default(db):
    out, problems = uc.normalise([{"name": "A", "type": "BOOL", "default": True}, {"name": "C", "type": "SolidColor", "default": {"color": "#fff"}}], db)
    assert problems == [] and out[0]["defaultValue"] is True and out[1]["defaultValue"] == {"color": "#fff"}


def test_a_null_default_is_no_default(db):
    out, _ = uc.normalise([{"name": "A", "type": "BOOL", "default": None}], db)
    assert "defaultValue" not in out[0]


# ----------------------------------------------------------------------------------------- companion text

def test_companion_text_layout(db):
    params, _ = uc.normalise([{"name": "Title", "type": "String"}], db)
    text = uc.companion_text(params, "./../Packages/X/Schema.json", "a valve")
    doc = json.loads(text)
    assert list(doc) == ["parameters", "virtualRights", "$schema", "description"]
    assert doc["virtualRights"] == [] and doc["description"] == "a valve" and doc["$schema"] == "./../Packages/X/Schema.json"
    assert text.startswith('{\n  "parameters": [\n    {\n      "name": "data-tchmi-title",')


def test_companion_text_without_schema_reference():
    doc = json.loads(uc.companion_text([], None))
    assert list(doc) == ["parameters", "virtualRights", "description"] and doc["parameters"] == []


@pytest.mark.parametrize("directory,version,want", [
    ("UserControls", "14.7.23", "./../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23/" + uc.SCHEMA_TAIL),
    ("UserControls", "14.7.23.0", "./../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23/" + uc.SCHEMA_TAIL),
    ("UserControls\\Valves", "14.3.500", "./../../Packages/Beckhoff.TwinCAT.HMI.Framework.14.3.500/" + uc.SCHEMA_TAIL),
    ("UserControls/Valves/Small", "14.3.500", "./../../../Packages/Beckhoff.TwinCAT.HMI.Framework.14.3.500/" + uc.SCHEMA_TAIL),
    ("", "14.3.500", "./Packages/Beckhoff.TwinCAT.HMI.Framework.14.3.500/" + uc.SCHEMA_TAIL),
    (".", "14.3.500", "./Packages/Beckhoff.TwinCAT.HMI.Framework.14.3.500/" + uc.SCHEMA_TAIL),
    ("UserControls", "14.7.23.5", "./../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23.5/" + uc.SCHEMA_TAIL),
])
def test_schema_ref_for(directory, version, want):
    assert uc.schema_ref_for(directory, version) == want


@pytest.mark.parametrize("version", [None, ""])
def test_schema_ref_is_unknown_without_a_framework_version(version):
    assert uc.schema_ref_for("UserControls", version) is None


# ------------------------------------------------------------------------------------- reading from disk

def test_read_parameters_and_project_user_controls(tmp_path, db):
    params, _ = uc.normalise([{"name": "Title", "type": "String"}, {"name": "Open", "type": "BOOL"}], db)
    d = tmp_path / "UserControls"
    d.mkdir()
    (d / "Valve.usercontrol.json").write_text(uc.companion_text(params, None), encoding="utf-8")
    (d / "Broken.usercontrol.json").write_text("{ not json", encoding="utf-8")
    (tmp_path / "Packages" / "P").mkdir(parents=True)
    (tmp_path / "Packages" / "P" / "Hidden.usercontrol.json").write_text('{"parameters": []}', encoding="utf-8")
    assert set(uc.read_parameters(d / "Valve.usercontrol.json")) == {"data-tchmi-title", "data-tchmi-open"}
    assert uc.read_parameters(d / "Broken.usercontrol.json") is None
    assert uc.read_parameters(d / "Missing.usercontrol.json") is None
    assert uc.project_user_controls(tmp_path, {"Packages"}) == {"usercontrols/valve.usercontrol": {"data-tchmi-title", "data-tchmi-open"}}


def test_read_parameters_with_bom_and_odd_content(tmp_path):
    f = tmp_path / "A.usercontrol.json"
    f.write_text('﻿{"parameters": [{"name": "data-tchmi-A"}, {"nam": "x"}, 5]}', encoding="utf-8")
    assert set(uc.read_parameters(f)) == {"data-tchmi-a"}
    f.write_text("[1, 2]", encoding="utf-8")
    assert uc.read_parameters(f) == {}


@pytest.mark.parametrize("text,want", [
    ("%pp%Title%/pp%", {"Title"}), ("%pp%Recipe::Name%/pp% %pp%Recipe::Color%/pp%", {"Recipe"}), ("%pp% Spaced %/pp%", {"Spaced"}),
    ('"event": "%pp%BulkOpen|BindingMode=OneWay%/pp%"', {"BulkOpen"}), ("%s%PLC1.MAIN.x%/s%", set()), ("", set()),
    ("%pp%A%/pp%%pp%B%/pp%%pp%A%/pp%", {"A", "B"}),
])
def test_used_parameters(text, want):
    assert uc.used_parameters(text) == want


# ------------------------------------------------------------------------------------------ in the builder

def test_build_returns_the_parameter_file_for_a_user_control(db):
    spec = uc_spec([{"name": "Title", "type": "String"}],
                   [{"type": "TcHmiTextblock", "id": "v_title", "props": {"text": "%pp%Title%/pp%"}}], description="a valve")
    res = build(spec, db, companion_schema="./../S.json")
    doc = json.loads(res["companion"])
    assert doc["parameters"][0]["name"] == "data-tchmi-title" and doc["description"] == "a valve" and doc["$schema"] == "./../S.json"
    assert res["parameters"][0]["propertyName"] == "Title"
    assert [f for f in res["findings"] if f.rule == "PARAM"] == []
    assert f'data-tchmi-type="{SYS}.TcHmiUserControl"' in res["text"]


def test_a_user_control_without_parameters_still_gets_a_parameter_file(db):
    res = build(uc_spec(), db)
    assert json.loads(res["companion"])["parameters"] == []


@pytest.mark.parametrize("name", ["Page.content", "Desktop.view"])
def test_pages_have_no_parameter_file(db, name):
    res = build({"file_name": name}, db)
    assert res["companion"] is None and res["parameters"] == []


@pytest.mark.parametrize("name", ["Page.content", "Desktop.view"])
def test_parameters_are_refused_outside_a_user_control(db, name):
    with pytest.raises(SpecError) as e:
        build({"file_name": name, "parameters": [{"name": "A", "type": "BOOL"}]}, db)
    assert any("only allowed in a .usercontrol" in p for p in e.value.problems)


def test_bad_parameters_reject_the_spec(db):
    with pytest.raises(SpecError) as e:
        build(uc_spec([{"name": "1x", "type": "BOOL"}]), db)
    assert any("must start with a letter" in p for p in e.value.problems)


def test_unknown_spec_keys_are_refused(db):
    with pytest.raises(SpecError) as e:
        build({"file_name": "Page.content", "contrls": []}, db)
    assert any("unknown spec key" in p for p in e.value.problems)


def test_param_used_but_not_declared_is_a_warning(db):
    res = build(uc_spec([{"name": "Title", "type": "String"}],
                        [{"type": "TcHmiTextblock", "id": "v_t", "props": {"text": "%pp%Titel%/pp%"}}]), db)
    f = [x for x in res["findings"] if x.rule == "PARAM"]
    assert [(x.level, "Titel" in x.message) for x in f if x.level == "WARN"] == [("WARN", True)]
    assert any(x.level == "INFO" and "'Title' is declared but" in x.message for x in f)


def test_param_in_a_trigger_counts_as_used(db):
    trig = [{"event": "%pp%Open%/pp%", "actions": []}]
    res = build(uc_spec([{"name": "Open", "type": "BOOL"}], [{"type": "TcHmiRectangle", "id": "v_r", "props": {"trigger": trig}}]), db)
    assert [x for x in res["findings"] if x.rule == "PARAM"] == []


def test_param_expression_in_a_content_page_is_a_warning(db):
    res = build({"file_name": "Page.content", "controls": [{"type": "TcHmiTextblock", "id": "p_t", "props": {"text": "%pp%Title%/pp%"}}]}, db)
    assert any(x.rule == "PARAM" and x.level == "WARN" and "only work inside a .usercontrol" in x.message for x in res["findings"])


# --------------------------------------------------------------------------------- host: pass-through

def host(props):
    return {"file_name": "Page.content", "controls": [{"type": HOST, "id": "p_valve", "props": props}]}


def test_host_parameters_are_written_as_given(db):
    res = build(host({"target-user-control": "UserControls/Valve.usercontrol", "data-tchmi-title": "Valve 1", "bulkopen": "%s%PLC1.MAIN.b%/s%",
                      "Count": 3, "Enabled": True, "data-tchmi-colour": {"color": "#fff"}, "Skipped": None}), db)
    t = res["text"]
    assert 'data-tchmi-title="Valve 1"' in t and 'data-tchmi-bulkopen="%s%PLC1.MAIN.b%/s%"' in t
    assert 'data-tchmi-count="3"' in t and 'data-tchmi-enabled="True"' in t and "data-tchmi-skipped" not in t
    assert '<script data-tchmi-target-attribute="data-tchmi-colour" type="application/json">' in t
    assert res["errors"] == []


def test_unknown_property_is_still_refused_on_other_controls(db):
    with pytest.raises(SpecError):
        build({"file_name": "Page.content", "controls": [{"type": "TcHmiButton", "id": "b", "props": {"data-tchmi-title": "x"}}]}, db)


def test_host_parameters_are_checked_against_the_user_control(db):
    ucs = {"usercontrols/valve.usercontrol": {"data-tchmi-title", "data-tchmi-bulkopen"}}
    spec = host({"target-user-control": "UserControls/Valve.usercontrol", "Title": "V1", "BulkOpen": "%s%PLC1.MAIN.b%/s%"})
    assert build(spec, db, user_controls=ucs)["errors"] == []
    spec = host({"target-user-control": "UserControls/Valve.usercontrol", "Titel": "V1"})
    with pytest.raises(SpecError) as e:
        build(spec, db, user_controls=ucs)
    assert "'Titel' is not a parameter of UserControls/Valve.usercontrol" in e.value.problems[0]
    assert "data-tchmi-bulkopen, data-tchmi-title" in e.value.problems[0]


@pytest.mark.parametrize("target", ["UserControls/Valve.usercontrol", "usercontrols\\valve.usercontrol", "./UserControls/Valve.usercontrol",
                                    "Valve.usercontrol"])
def test_host_target_is_matched_without_case_and_slash_style(db, target):
    ucs = {"usercontrols/valve.usercontrol": {"data-tchmi-title"}}
    with pytest.raises(SpecError):
        build(host({"target-user-control": target, "Nope": 1}), db, user_controls=ucs)


def test_host_of_an_unknown_user_control_is_not_checked(db):
    ucs = {"usercontrols/other.usercontrol": {"data-tchmi-x"}}
    assert build(host({"target-user-control": "UserControls/Valve.usercontrol", "Anything": 1}), db, user_controls=ucs)["errors"] == []


def test_host_parameter_given_twice_and_malformed_binding(db):
    with pytest.raises(SpecError) as e:
        build(host({"Title": "a", "data-tchmi-title": "b", "Open": "%s%PLC1.MAIN.b%/x%"}), db)
    assert any("given twice" in p for p in e.value.problems) and any("malformed binding" in p for p in e.value.problems)


def test_host_own_attributes_are_still_validated(db):
    with pytest.raises(SpecError) as e:
        build(host({"width": "wide"}), db)
    assert any("does not fit" in p for p in e.value.problems)


# ------------------------------------------------------------- parameter file -> spec parameters (0.3)

def designer_param(prop, type_ref, **extra):
    d = {"name": "data-tchmi-" + prop.lower(), "displayName": prop, "visible": True, "type": type_ref, "category": "", "description": "",
         "requiredOnCompile": False, "readOnly": False, "bindable": True, "heritable": True, "propertyName": prop,
         "propertySetterName": "set" + prop, "propertyGetterName": "get" + prop, "refTo": ""}
    d.update(extra)
    return d


def write_companion(tmp_path, params):
    f = tmp_path / "V.usercontrol.json"
    f.write_text(json.dumps({"parameters": params, "virtualRights": [], "description": ""}), encoding="utf-8")
    return f


def test_to_spec_parameters_round_trip(tmp_path, db):
    params, _ = uc.normalise([{"name": "Title", "type": "String", "default": "Valve", "description": "shown on top", "category": "Text"},
                              {"name": "Open", "type": "BOOL", "bindable": False, "read_only": True, "display_name": "Is open"}], db)
    f = tmp_path / "V.usercontrol.json"
    f.write_text(uc.companion_text(params, None), encoding="utf-8")
    back, notes = uc.to_spec_parameters(f)
    assert notes == []
    assert back == [{"name": "Title", "type": GENERAL + "String", "default": "Valve", "description": "shown on top", "category": "Text"},
                    {"name": "Open", "type": GENERAL + "BOOL", "bindable": False, "read_only": True, "display_name": "Is open"}]
    assert uc.normalise(back, db) == (params, [])


def test_to_spec_parameters_notes_what_cannot_be_carried(tmp_path):
    f = write_companion(tmp_path, [designer_param("Recipe", "tchmi:project#/definitions/RecipeStruct", propertySetterName="setTheRecipe"),
                                   designer_param("Odd", GENERAL + "BOOL", name="data-tchmi-something-else"),
                                   designer_param("Level", GENERAL + "REAL", defaultValue=5)])
    params, notes = uc.to_spec_parameters(f)
    assert params == [{"name": "Recipe", "type": "tchmi:project#/definitions/RecipeStruct"}, {"name": "Level", "type": GENERAL + "REAL", "default": 5}]
    assert len(notes) == 2 and "setTheRecipe" in notes[0] and "data-tchmi-something-else" in notes[1]


def test_to_spec_parameters_prefers_the_internal_default(tmp_path):
    f = write_companion(tmp_path, [designer_param("A", GENERAL + "INT", defaultValue=1, defaultValueInternal=2)])
    assert uc.to_spec_parameters(f)[0][0]["default"] == 2


@pytest.mark.parametrize("content", [None, "{ not json", "[]", '{"parameters": "x"}'])
def test_to_spec_parameters_of_a_missing_or_odd_file(tmp_path, content):
    f = tmp_path / "V.usercontrol.json"
    if content is not None:
        f.write_text(content, encoding="utf-8")
    assert uc.to_spec_parameters(f) == ([], [])
