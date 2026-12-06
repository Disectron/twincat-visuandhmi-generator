"""Adversarial review 2026-12-06, batch 2: what the builder, the linter and the engine now refuse or report.

Every rule here was measured on 2,533 Designer-written pages before it was made an error; the numbers are in
reviews/2026-12-06-adversarial/README.md. The tests use the synthetic schema of conftest.py.

Version history
  1.0  2026-12-06  First version.
"""
import json

import pytest

from conftest import BK, BTN, FW, GEN, SYS, _write, attr, desc, page_src, write_packages
from twincat_visu_mcp.common.fsio import read_json
from twincat_visu_mcp.te2000 import build as builder
from twincat_visu_mcp.te2000 import engine, schema
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000 import spec as sp
from twincat_visu_mcp.te2000 import usercontrol as uc
from twincat_visu_mcp.te2000.lint import lint_page
from twincat_visu_mcp.te2000.schema import MARKERS, SchemaDB, binding_note, is_binding

UCH = f"{SYS}.TcHmiUserControlHost"
HMIPROJ = ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="12.0">\n  <ItemGroup>\n'
           '    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>\n')


@pytest.fixture
def hmi(env):
    root = env["roots"] / "Hmi"
    (root / "Pages").mkdir(parents=True)
    (root / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    (root / "Desktop.view").write_text(page_src(f'<div id="dsk_Title" data-tchmi-type="{BTN}"></div>', root_type=f"{SYS}.TcHmiView", root_id="Desktop"),
                                       encoding="utf-8")
    return root


def page(*controls, name="P.content"):
    return {"dir": "Pages", "spec": {"file_name": name, "root": {"props": {"width": 400, "height": 300}}, "controls": list(controls)}}


def button(cid="b1", **props):
    p = {"left": 1, "top": 1, "width": 100, "height": 40}
    p.update(props)
    return {"type": "TcHmiButton", "id": cid, "props": p}


def one(control, name="B.content"):
    return {"file_name": name, "root": {"props": {"width": 100, "height": 100}}, "controls": [control]}


def problems(db, spec, **kw):
    with pytest.raises(builder.SpecError) as e:
        builder.build(spec, db, **kw)
    return e.value.problems


def found(pl, rule):
    return [(f.level, f.control, f.message) for f in pl["findings"] if f.rule == rule]


# ------------------------------------------------------------------------------- schema: what a binding is

@pytest.mark.parametrize("value,whole", [
    ("%s%PLC1.x%/s%", True), (" %s%x%/s% ", True), ("%f%%s%A%/s% + 1%/f%", True), ("%tp%a%/tp%", True), ("%s%a\nb%/s%", True),
    ("%f%%/f%", True),                       # the Designer writes this empty function expression itself
    ("Hidden %s%x%/s%", False), ("%S%x%/S%", False), ("%s%a%/i%", False), ("%zz%a%/zz%", False), ("", False), (5, False), (None, False),
])
def test_is_binding_only_when_the_whole_value_is_one_known_expression(value, whole):
    assert is_binding(value) is whole


def test_markers_are_the_ones_of_beckhoffs_pattern():
    assert MARKERS == ("s", "i", "l", "pp", "tp", "f", "ctrl", "ctx", "tr", "t")


@pytest.mark.parametrize("value,fragment", [
    ("%s%x%/s%", None), ("plain", None), (5, None), ("50% and 60%", None),
    ("a %s%x%/s%", "only part of the value"), ("%zz%a%/zz%", "'%zz%' is not an expression marker TE2000 knows"),
])
def test_binding_note(value, fragment):
    note = binding_note(value)
    assert note is None if fragment is None else fragment in note


def test_a_partial_expression_is_checked_as_a_literal(db):
    number = db.type_schema(FW + "MeasurementValue")[0]
    assert db.validate("prefix %i%X%/i% suffix", number) == ["$: expected number, got string"]
    assert db.validate("%S%x%/S%", number) == ["$: expected number, got string"]
    assert db.validate("%s%x%/s%", number) == []
    assert db.check_literal("Hidden %s%x%/s%", FW + "Visibility") and db.check_literal("Level %s%x%/s%", GEN + "String") == []


# ------------------------------------------------------------------------------------ schema: integer types

@pytest.mark.parametrize("type_name,literal,fragment", [
    ("UDINT", "3", None), ("UDINT", "4294967295", None), ("UDINT", "-3", "below the minimum 0"), ("UDINT", "4294967296", "above the maximum 4294967295"),
    ("UDINT", "2.5", "expected integer, got number"), ("UDINT", "x", "expected integer, got string"),
    ("SINT", "127", None), ("SINT", "-128", None), ("SINT", "128", "above the maximum 127"), ("SINT", "-129", "below the minimum -128"),
    ("Integer", "-99999999999999999999", None), ("Integer", "1.5", "expected integer"),
    ("UINT32", "7", None), ("UINT32", "-1", "below the minimum 0"),
    ("BigInt64", "9223372036854775807", None), ("BigInt64", "9223372036854775808", "above the maximum"),
    ("LWORD", "18446744073709551615", None), ("LWORD", "18446744073709551616", "above the maximum"),
    ("REAL", "2.5", None), ("REAL", "x", "expected number"),
])
def test_integer_types_are_integers_with_their_range(db, type_name, literal, fragment):
    errs = db.check_literal(literal, GEN + type_name)
    assert errs == [] if fragment is None else fragment in errs[0]


def test_integer_types_still_count_as_numbers_for_the_builder(db):
    assert db.kinds(GEN + "UDINT") == {"number"} and db.kinds(GEN + "Integer") == {"number"} and not db.is_complex(GEN + "UDINT")


def test_every_integer_name_resolves(db):
    for name in schema._INTEGER:
        s, known = db.type_schema(GEN + name)
        assert known and s["type"] == "integer", name


# ------------------------------------------------------------------------- schema: object without known key

def test_object_that_shares_no_key_with_its_type_is_an_error(db):
    solid = db.type_schema(FW + "SolidColor")[0]
    assert db.validate({"colour": "red"}, solid) == ["$: has none of the keys of this type (it has: colour; the type knows: color)"]
    assert "has none of the keys" in db.validate({"colour": "red"}, db.type_schema(FW + "Color")[0])[0]
    assert db.validate({"color": "red", "x": 1}, solid) == [] and db.validate({}, solid) == []


def test_strict_mode_reports_keys_its_own_way(db):
    errs = db.validate({"colour": "red"}, db.type_schema(FW + "SolidColor")[0], strict=True)
    assert errs == ["$: missing required key 'color'", "$: unknown key 'colour' (allowed: color)"]


@pytest.mark.parametrize("schema_,reported", [
    ({"type": "object", "properties": {"a": {}}}, True),
    ({"type": "object", "properties": {"a": {}}, "additionalProperties": False}, True),
    ({"type": "object", "properties": {"a": {}}, "additionalProperties": True}, False),
    ({"type": "object", "properties": {"a": {}}, "additionalProperties": {"type": "number"}}, False),
    ({"type": "object", "properties": {"a": {}}, "patternProperties": {"^z": {}}}, False),
    ({"allOf": [{"type": "object", "properties": {"a": {}}}, {"type": "object", "properties": {"z": {}}}]}, False),
    ({"type": "object"}, False),
])
def test_key_rule_spares_open_types_and_parts_of_an_allof(db, schema_, reported):
    assert bool(db.validate({"z": 1}, schema_)) is reported


# ---------------------------------------------------------------------------------------- schema: triggers

def trig(db, *actions):
    return db.check_trigger_list([{"event": "b.onPressed", "actions": list(actions)}])


@pytest.mark.parametrize("action", [
    {"objectType": "WriteToSymbol", "symbolExpression": "%s%a%/s%", "value": 0},
    {"objectType": "WriteToSymbol", "symbolExpression": "%s%a%/s%", "value": None},
    {"objectType": "Function", "fn": "F", "fnParams": []},
    {"objectType": "ControlApiFunction", "control": "p", "fn": "open"},
    {"objectType": "Condition", "parts": [{"if": ["x"], "then": []}, {"else": []}]},
    {"objectType": "Condition", "expressions": [], "true": [], "false": []},
    {"objectType": "Comment"},
])
def test_trigger_actions_accepted(db, action):
    assert trig(db, action) == []


@pytest.mark.parametrize("action,fragments", [
    ({"objectType": "WriteToSymbol", "symbol": "%s%a%/s%"}, ["WriteToSymbol has no 'symbolExpression'", "WriteToSymbol has no 'value'", "(keys given: symbol)"]),
    ({"objectType": "WriteToSymbol"}, ["(keys given: none)"]),
    ({"objectType": "WriteToSymbol", "symbolExpression": 5, "value": 1}, ["WriteToSymbol 'symbolExpression' must be the symbol to write"]),
    ({"objectType": "Function", "fn": "F"}, ["Function has no 'fnParams'"]),
    ({"objectType": "Function", "fn": "F", "fnParams": {}}, ["Function 'fnParams' must be a list of parameters"]),
    ({"objectType": "ControlApiFunction", "fn": "open"}, ["ControlApiFunction has no 'control'"]),
    ({"objectType": "ControlApiFunction", "control": "p"}, ["ControlApiFunction has no 'fn'"]),
    ({"objectType": "Condition"}, ["Condition has no 'parts'"]),
    ({"objectType": "Condition", "parts": {}}, ["Condition 'parts' must be a list"]),
    ({"objectType": "Condition", "parts": [{"if": {"x": 1}}]}, ["parts[0]: 'if' must be a list of expressions"]),
    ({"objectType": "Condition", "parts": ["bad"]}, ["parts[0]: a part must be an object"]),
])
def test_trigger_actions_refused(db, action, fragments):
    text = " | ".join(trig(db, action))
    assert all(f in text for f in fragments), text


def test_trigger_branches_are_checked_too(db):
    bad = {"objectType": "WriteToSymbol"}
    assert any(".true[0]: WriteToSymbol has no" in e for e in trig(db, {"objectType": "Condition", "expressions": [], "true": [bad]}))
    assert any(".false[0]: WriteToSymbol has no" in e for e in trig(db, {"objectType": "Condition", "expressions": [], "false": [bad]}))
    assert any(".then[0]: WriteToSymbol has no" in e for e in trig(db, {"objectType": "Condition", "parts": [{"if": [], "then": [bad]}]}))
    assert any(".success[0]: WriteToSymbol has no" in e for e in trig(db, {"objectType": "Function", "fn": "F", "fnParams": [], "success": [bad]}))


# ------------------------------------------------------------------------------------------ schema: ingest

@pytest.fixture
def two_versions(tmp_path):
    """The mini packages plus an older Controls version that has its own value types, and a framework that
    lists its own events."""
    root = write_packages(tmp_path / "p2")
    _write(root / "Beckhoff.TwinCAT.HMI.Framework.14.0.0" / "runtimes" / "native1.12-tchmi" / "Description.json",
           {"$schema": "Schema/FrameworkDescription.Schema.json", "version": {"full": "14.0.0.0"},
            "events": [{"name": "onInitialized"}, {"name": ".onCustomBoot"}, {"nope": 1}, "x", {"name": ""}]})
    older = root / "Beckhoff.TwinCAT.HMI.Controls.13.0.0" / "runtimes" / "x" / "TcHmiButton"
    _write(older / "Description.json", desc("TcHmiButton", BK, f"{SYS}.TcHmiControl", version="13.0.0.0", attributes=[attr("data-tchmi-old", GEN + "String")]))
    _write(older / "Schema" / "Types.Schema.json", {"definitions": {"TcHmi.Controls.Beckhoff.TcHmiButton.Style": {"type": "string", "enum": ["Old"]},
                                                                      "OnlyOld": {"type": "string"}}})
    return root


@pytest.fixture
def own_package(tmp_path):
    root = tmp_path / "own"
    _write(root / "Transflo.Controls.1.0.0" / "Gauge" / "Description.json", desc("Gauge", "TcHmi.Controls.Transflo", f"{SYS}.TcHmiControl", version="1.0.0.0"))
    return root


def test_ingest_reads_one_version_of_a_package_whole(env, two_versions):
    idx = schema.ingest([two_versions])
    assert idx["skipped_versions"] == ["Beckhoff.TwinCAT.HMI.Controls.13.0.0"]
    assert sorted(p["name"] for p in idx["packages"]) == ["Beckhoff.TwinCAT.HMI.Controls.14.1.0", "Beckhoff.TwinCAT.HMI.Framework.14.0.0"]
    # value types come from the same version as the controls: 0.4.0 took them from whichever folder sorted first
    assert idx["types"]["TcHmi.Controls.Beckhoff.TcHmiButton.Style"]["enum"] == ["Flat", "Raised"] and "OnlyOld" not in idx["types"]
    assert len(idx["controls"]) == 14 and idx["controls"][BTN]["version"] == "14.1.0.0" and idx["note"] is None


def test_ingest_stores_the_frameworks_own_events(env, two_versions):
    idx = schema.ingest([two_versions])
    assert idx["framework_events"] == ["onCustomBoot", "onInitialized"]
    assert SchemaDB(idx).framework_events() == {"onCustomBoot", "onInitialized"}


def test_framework_events_empty_for_an_index_without_them(db):
    assert db.framework_events() == set()                                   # the mini framework lists none
    assert SchemaDB({"controls": {}, "types": {}}).framework_events() == set()        # index written by schema.py 1.1


def test_ingest_add_keeps_what_is_there(env, two_versions, own_package):
    schema.ingest([two_versions])
    idx = schema.ingest([own_package], add=True)
    assert len(idx["controls"]) == 15 and "TcHmi.Controls.Transflo.Gauge" in idx["controls"] and BTN in idx["controls"]
    assert sorted(p["name"] for p in idx["packages"]) == ["Beckhoff.TwinCAT.HMI.Controls.14.1.0", "Beckhoff.TwinCAT.HMI.Framework.14.0.0",
                                                          "Transflo.Controls.1.0.0"]
    assert idx["framework_events"] == ["onCustomBoot", "onInitialized"] and idx["note"] is None
    assert SchemaDB.load().summary()["controls"] == 15


def test_ingest_add_replaces_the_same_package(env, mini_packages):
    schema.ingest([mini_packages])
    idx = schema.ingest([mini_packages], add=True)
    assert len(idx["controls"]) == 14 and len(idx["packages"]) == 2


def test_ingest_add_without_an_index_is_a_plain_ingest(env, own_package):
    idx = schema.ingest([own_package], add=True)
    assert len(idx["controls"]) == 1 and idx["note"] is None


def test_ingest_without_add_says_what_it_dropped(env, mini_packages, own_package):
    schema.ingest([mini_packages])
    idx = schema.ingest([own_package])
    assert len(idx["controls"]) == 1 and idx["framework_events"] == []
    assert idx["note"].startswith("the index was REPLACED and no longer holds: Beckhoff.TwinCAT.HMI.Controls, Beckhoff.TwinCAT.HMI.Framework.")
    assert "schema-ingest --add" in idx["note"]


def test_ingest_replaces_a_damaged_index_but_add_refuses_it(env, own_package):
    env["data"].mkdir(parents=True, exist_ok=True)
    schema.index_path().write_text("{ broken", encoding="utf-8")
    with pytest.raises(ValueError, match="te2000.schema.json is not valid JSON"):
        schema.ingest([own_package], add=True)
    assert schema.index_path().read_text(encoding="utf-8") == "{ broken"
    idx = schema.ingest([own_package])
    assert idx["note"] == "the index that was there (te2000.schema.json) could not be read and was replaced"
    assert SchemaDB.load().summary()["controls"] == 1


def test_ingest_understands_the_nuget_cache_layout(env, tmp_path):
    for version in ("14.9.11", "14.4.64"):
        _write(tmp_path / "nuget" / "beckhoff.twincat.hmi.controls" / version / "runtimes" / "n" / "TcHmiLamp" / "Description.json",
               desc("TcHmiLamp", BK, None, version=version + ".0"))
    idx = schema.ingest([tmp_path / "nuget"])
    assert [p["name"] for p in idx["packages"]] == ["beckhoff.twincat.hmi.controls.14.9.11"]
    assert idx["skipped_versions"] == ["beckhoff.twincat.hmi.controls.14.4.64"] and idx["controls"][BK + ".TcHmiLamp"]["version"] == "14.9.11.0"


@pytest.mark.parametrize("name,base,version", [("Beckhoff.TwinCAT.HMI.Controls.14.4.64", "Beckhoff.TwinCAT.HMI.Controls", "14.4.64"),
                                               ("Other", "Other", ""), ("A.B.1", "A.B", "1")])
def test_package_base_and_version(name, base, version):
    assert schema._package_base(name) == base and schema._package_version(name) == version


def test_require_names_the_tool_and_the_index(env):
    with pytest.raises(ValueError) as e:
        SchemaDB.require()
    assert "te2000_schema_ingest" in str(e.value) and str(schema.index_path()) in str(e.value) and "plugin/launch.py schema-ingest" in str(e.value)


# -------------------------------------------------------------------------------------------- common: JSON

def test_read_json_accepts_a_byte_order_mark_and_names_a_broken_file(tmp_path):
    f = tmp_path / "j.json"
    f.write_bytes(b"\xef\xbb\xbf" + b'{"a": 1}')
    assert read_json(f, None) == {"a": 1} and read_json(tmp_path / "missing.json", {"d": 1}) == {"d": 1}
    f.write_text("{ nope", encoding="utf-8")
    with pytest.raises(ValueError) as e:
        read_json(f, None)
    assert str(f) in str(e.value) and "is not valid JSON" in str(e.value) and str(e.value).endswith("Correct or delete the file")


# ------------------------------------------------------------------------------------------------ builder

@pytest.mark.parametrize("props,fragment", [
    ({"visibility": "Hidden %s%PLC1.v%/s%"}, "does not fit Visibility"),          # 0.4.0 let any value through that held an expression
    ({"left": "%S%PLC1.w%/S%"}, "does not fit MeasurementValue: expected number, got string"),
    ({"text-color": {"colour": "#f00"}}, "has none of the keys of this type (it has: colour; the type knows: color)"),
    ({"zindex": -3}, "does not fit UDINT: -3 is below the minimum 0"),
    ({"zindex": 2.5}, "does not fit UDINT: expected integer, got number"),
    ({"trigger": [{"event": "b1.onPressed", "actions": [{"objectType": "WriteToSymbol", "symbol": "%s%a%/s%"}]}]}, "WriteToSymbol has no 'symbolExpression'"),
])
def test_builder_refuses(db, props, fragment):
    assert any(fragment in p for p in problems(db, one(button(**props))))


def test_builder_warns_about_a_partial_expression_in_text(db):
    r = builder.build(one(button(text="Level: %s%PLC1.x%/s% mm")), db)
    [f] = [f for f in r["findings"] if f.rule == "BIND"]
    assert f.level == "WARN" and "only part of the value" in f.message and "shown as written" in f.message


def test_builder_keeps_whole_expressions_and_expressions_inside_trigger_json(db):
    r = builder.build(one(button(text="%s%PLC1.x%/s%", visibility="%s%PLC1.v%/s%", trigger=[{"event": "b1.onPressed", "actions": [
        {"objectType": "WriteToSymbol", "symbolExpression": "%s%PLC1.a%/s%", "value": "pre %s%PLC1.b%/s%"}]}])), db)
    assert not [f for f in r["findings"] if f.level != "INFO"]
    assert sorted(b["expression"] for b in r["bindings"]) == ["PLC1.a", "PLC1.b", "PLC1.v", "PLC1.x"]


@pytest.mark.parametrize("name", ["A.content\n", "A.content\r\n"])
def test_file_name_is_matched_to_its_end(db, name):
    with pytest.raises(builder.SpecError, match="file_name must look like"):
        builder.build({"file_name": name, "root": {"props": {}}, "controls": []}, db)


def test_control_id_is_matched_to_its_end(db):
    assert any("is missing or invalid" in p for p in problems(db, one({"type": "TcHmiButton", "id": "b1\n", "props": {}})))


def host(**props):
    return one({"type": "TcHmiUserControlHost", "id": "h1", "props": {"target-user-control": "UC/V.usercontrol", **props}}, "H.content")


DECLARED = {"uc/v.usercontrol": {"data-tchmi-title", "data-tchmi-opacity", "data-tchmi-_reload"}}


def test_declared_parameter_wins_over_a_host_property_of_the_same_name(db):
    """'opacity' is a property of the host itself AND a declared parameter here: 0.4.0 wrote it as the host's
    opacity and refused the text; now it is the parameter."""
    text = builder.build(host(opacity="full", Title="x"), db, user_controls=DECLARED)["text"]
    assert 'data-tchmi-opacity="full"' in text and 'data-tchmi-title="x"' in text


def test_full_attribute_name_still_reaches_the_hosts_own_property(db):
    assert 'data-tchmi-opacity="0.5"' in builder.build(host(**{"data-tchmi-opacity": 0.5}), db, user_controls=DECLARED)["text"]
    assert any("does not fit Number" in p for p in problems(db, host(**{"data-tchmi-opacity": "full"}), user_controls=DECLARED))


def test_host_property_is_checked_when_the_user_control_is_not_known(db):
    assert any("data-tchmi-opacity='full' does not fit Number" in p for p in problems(db, host(opacity="full")))


def test_parameter_name_with_a_leading_underscore_is_accepted(db):
    """Designer-written pages of a public project set data-tchmi-_reload."""
    assert 'data-tchmi-_reload="1"' in builder.build(host(_reload=1), db, user_controls=DECLARED)["text"]


@pytest.mark.parametrize("key", ['flow></div><div id="X" onmouseover="alert(1)" data-x', "Bad Key!", "a=b", 'x" y="1'])
def test_parameter_key_that_is_not_a_name_is_refused(db, key):
    """Such a key was written into the tag unescaped and could close it."""
    assert any("is not a parameter name" in p for p in problems(db, host(**{key: "1"}), user_controls=DECLARED))


def test_undeclared_parameter_is_still_refused(db):
    assert any("'Nope' is not a parameter of UC/V.usercontrol" in p for p in problems(db, host(Nope=1), user_controls=DECLARED))


@pytest.mark.parametrize("fragment,problem", [
    ("<p>note</p>", None), ("<p>ok<br></p>", None), ("<img src=x><br/>", None), ("</br>", None), ("", None), ("plain", None),
    ("<!-- fine --><i>x</i>", None),
    ("<p>note</p></div><div>", "has a closing </div> without an opening tag; it would close the host control"),
    ("<p><b>x</p></b>", "closes </p> where </b> is open"),
    ("<div><p>open", "leaves <p> open"),
    ("<!-- never closed", "has an unclosed comment"),
])
def test_fragment_problem(fragment, problem):
    assert builder._fragment_problem(fragment) == problem


def test_html_host_refuses_a_fragment_that_would_close_it(db):
    def html_host(html):
        return one({"type": "TcHmiHtmlHost", "id": "hh", "props": {}, "html": html}, "H.content")
    assert problems(db, html_host("<p>a</p></div>")) == ["hh: 'html' has a closing </div> without an opening tag; it would close the host control"]
    assert "<p>a</p>" in builder.build(html_host("<p>a</p>"), db)["text"]


# --------------------------------------------------------------------------------------------- page: emit

def test_json_block_cannot_end_its_script_element_or_open_a_comment(db):
    lines = ["// <!-- see <script> docs </SCRIPT> a < b"]
    r = builder.build(one(button(trigger=[{"event": "b1.onPressed", "actions": [{"objectType": "JavaScript", "sourceLines": lines}]}])), db)
    [written] = [ln for ln in r["text"].splitlines() if "docs" in ln]
    assert written.strip() == '"// \\u003c!-- see \\u003cscript> docs \\u003c/SCRIPT> a < b"'
    assert "<!--" not in r["text"] and r["text"].lower().count("</script") == 1
    parsed = pg.parse_text(r["text"], "B.content")
    [block] = [s for c in parsed.controls() for s in c.scripts]
    assert block.valid and block.value[0]["actions"][0]["sourceLines"] == lines          # the JSON value is unchanged
    assert pg.emit(parsed) == r["text"]


# ------------------------------------------------------------------------------------------------- linter

def lint(db, attrs):
    p = pg.parse_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" {attrs}></div>'), "T.content")
    return [(f.level, f.rule, f.message) for f in lint_page(p, ".content", db, {}) if f.rule in ("BIND", "VALUE", "NOBIND")]


def test_lint_partial_expression_in_text_is_a_warning(db):
    [(level, rule, message)] = lint(db, 'data-tchmi-text="Level %s%PLC1.x%/s% mm"')
    assert (level, rule) == ("WARN", "BIND") and "only part of the value" in message and "shown as written" in message


def test_lint_unknown_marker_is_a_warning_where_text_is_allowed(db):
    [(level, rule, message)] = lint(db, 'data-tchmi-text="%zz%a%/zz%"')
    assert (level, rule) == ("WARN", "BIND") and "'%zz%' is not an expression marker TE2000 knows" in message


def test_lint_partial_expression_where_the_type_does_not_take_text_is_an_error(db):
    [(level, rule, message)] = lint(db, 'data-tchmi-visibility="Hidden %s%PLC1.v%/s%"')
    assert (level, rule) == ("ERROR", "VALUE") and "does not fit Visibility" in message and "only part of the value" in message
    [(level, rule, message)] = lint(db, 'data-tchmi-left="%S%w%/S%"')
    assert (level, rule) == ("ERROR", "VALUE") and "expected number, got string" in message and "'%S%' is not an expression marker" in message


def test_lint_whole_expression_and_integer_range(db):
    assert lint(db, 'data-tchmi-text="%s%PLC1.x%/s%"') == []
    assert lint(db, 'data-tchmi-zindex="%s%n%/s%"') == [("WARN", "NOBIND", "data-tchmi-zindex is not bindable but holds a binding expression")]
    assert lint(db, 'data-tchmi-zindex="-3"') == [("ERROR", "VALUE", 'data-tchmi-zindex="-3" does not fit UDINT: -3 is below the minimum 0')]


# ------------------------------------------------------------------------------------- spec: id prefixing

def test_prefix_ids_renames_the_control_of_a_control_api_function():
    spec = {"file_name": "X.content", "controls": [{"type": "TcHmiHtmlHost", "id": "Pop1"}, {"type": "TcHmiButton", "id": "Btn", "props": {"trigger": [
        {"event": "Btn.onPressed", "actions": [{"objectType": "ControlApiFunction", "control": "Pop1", "fn": "open"},
                                               {"objectType": "ControlApiFunction", "control": "Elsewhere", "fn": "open"},
                                               {"objectType": "WriteToSymbol", "control": "Pop1", "symbolExpression": "%ctrl%Pop1::Text%/ctrl%", "value": 1}]}]}}]}
    res = sp.prefix_ids(spec, "al")
    actions = res["spec"]["controls"][1]["props"]["trigger"][0]["actions"]
    assert res["renamed"] == {"Pop1": "al_Pop1", "Btn": "al_Btn"}
    assert actions[0]["control"] == "al_Pop1"                   # 0.4.0 left this pointing at an id that no longer exists
    assert actions[1]["control"] == "Elsewhere"                 # not an id of this page
    assert actions[2]["control"] == "Pop1" and actions[2]["symbolExpression"] == "%ctrl%al_Pop1::Text%/ctrl%"      # only ControlApiFunction has a control id there
    assert spec["controls"][1]["props"]["trigger"][0]["actions"][0]["control"] == "Pop1"                           # the input is not changed


# ------------------------------------------------------------------------------------------- user control

def test_parameter_flags_are_carried_both_ways(db, tmp_path):
    params, problems_ = uc.normalise([{"name": "Cfg", "type": "String", "allow_symbol_expressions": True, "visible": False},
                                      {"name": "Plain", "type": "String"}], db)
    assert problems_ == []
    assert [(p["name"], p["allowSymbolExpressionsInObject"], p["visible"]) for p in params] == [("data-tchmi-cfg", True, False), ("data-tchmi-plain", False, True)]
    f = tmp_path / "V.usercontrol.json"
    f.write_text(json.dumps({"parameters": params, "virtualRights": []}), encoding="utf-8")
    back, notes = uc.to_spec_parameters(f)
    assert notes == [] and back[0] == {"name": "Cfg", "type": GEN + "String", "allow_symbol_expressions": True, "visible": False}
    assert back[1] == {"name": "Plain", "type": GEN + "String"}
    assert uc.normalise(back, db)[0] == params


@pytest.mark.parametrize("rights,fragment", [([{"name": "operate"}], "virtualRights (1 entry:"), ([{"name": "a"}, {"name": "b"}], "virtualRights (2 entries:")])
def test_virtual_rights_that_are_not_carried_are_named(db, tmp_path, rights, fragment):
    params, _ = uc.normalise([{"name": "Title", "type": "String"}], db)
    f = tmp_path / "V.usercontrol.json"
    f.write_text(json.dumps({"parameters": params, "virtualRights": rights}), encoding="utf-8")
    [note] = uc.to_spec_parameters(f)[1]
    assert fragment in note and "add them in the Designer" in note


def test_parameter_name_is_matched_to_its_end(db):
    assert "must start with a letter" in uc.normalise([{"name": "Title\n", "type": "String"}], db)[1][0]


# ------------------------------------------------------------------------------------- engine: references

def api(control, fn):
    return {"objectType": "ControlApiFunction", "control": control, "fn": fn}


def test_references_to_controls_that_exist_nowhere_are_warnings(db, hmi):
    b1 = button("b1", text="%ctrl%Ghost::Text%/ctrl%", trigger=[
        {"event": "Nobody.onPressed", "actions": [api("NoSuchPopup", "open"), api("host1", "explode"), api("host1", "setInnerHtml")]},
        {"event": "b1.onPressed", "actions": [api("NoSuchPopup", "open")]}])
    host1 = {"type": "TcHmiHtmlHost", "id": "host1", "props": {"left": 0, "top": 60, "width": 10, "height": 10}, "html": "<p>x</p>"}
    pl = engine.plan({"name": "r", "files": [page(b1, host1)]}, hmi, db)
    assert pl["ok"] and pl["problems"] == []                                 # warnings: Beckhoff's own samples refer across files
    assert found(pl, "REF") == [
        ("WARN", "b1", "a ControlApiFunction action refers to control 'NoSuchPopup', which is neither in this bundle nor in the project"),
        ("WARN", "b1", "TcHmiHtmlHost 'host1' has no function 'explode' (it has: setInnerHtml)"),
        ("WARN", "b1", "%ctrl% refers to control 'Ghost', which is neither in this bundle nor in the project"),
        ("WARN", "b1", "the event 'Nobody.onPressed' refers to control 'Nobody', which is neither in this bundle nor in the project")]


def test_references_into_the_bundle_and_the_project_are_fine(db, hmi):
    pl = engine.plan({"name": "r", "files": [page(button("b1", text="x"), name="A.content"),
                                             page(button("b2", text="%ctrl%dsk_Title::Text%/ctrl%", tooltip="%ctrl%b1::Text|BindingMode=OneWay%/ctrl%",
                                                         trigger=[{"event": "dsk_Title.onPressed", "actions": []}, {"event": "b1.onPressed", "actions": []}]),
                                                  name="B.content")]}, hmi, db)
    assert pl["ok"] and found(pl, "REF") == []


def test_control_given_as_an_expression_is_checked_as_an_expression(db, hmi):
    pl = engine.plan({"name": "r", "files": [page(button("b1", trigger=[{"event": "b1.onPressed", "actions": [api("%ctrl%dsk_Title%/ctrl%", "f"),
                                                                                                           api("%ctrl%Gone%/ctrl%", "f")]}]))]}, hmi, db)
    assert found(pl, "REF") == [("WARN", "b1", "%ctrl% refers to control 'Gone', which is neither in this bundle nor in the project")]


@pytest.fixture
def image_db(env, mini_packages):
    """The mini schema plus a control with an attribute of a path type."""
    _write(mini_packages / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi" / "TcHmiImage" / "Description.json",
           desc("TcHmiImage", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[attr("data-tchmi-src", FW + "Path")]))
    return SchemaDB(schema.ingest([mini_packages]))


def image(cid, src):
    return {"type": "TcHmiImage", "id": cid, "props": {"left": 0, "top": 0, "width": 10, "height": 10, "src": src}}


def test_file_named_by_a_path_attribute_must_exist(image_db, hmi):
    (hmi / "Images").mkdir()
    (hmi / "Images" / "logo.svg").write_text("<svg/>", encoding="utf-8")
    pl = engine.plan({"name": "r", "files": [page(image("i1", "Images/nope.svg"), image("i2", "Images/logo.svg"), image("i3", "./Images\\logo.svg"),
                                                  image("i4", "https://example.org/a.png"), image("i5", "%s%PLC1.sImage%/s%"),
                                                  image("i6", "data:image/png;base64,AAAA"), image("i7", "//cdn/a.png"))]}, hmi, image_db)
    assert pl["ok"]
    assert found(pl, "REF") == [("WARN", "i1", 'data-tchmi-src="Images/nope.svg": no such file in the project (looked for Images/nope.svg)')]


# -------------------------------------------------------------- engine: pages that host a replaced control

def valve(*params):
    return {"dir": "UserControls", "spec": {"file_name": "Valve.usercontrol", "parameters": [{"name": n, "type": "String"} for n in params],
            "root": {"props": {"width": 200, "height": 80}}, "controls": []}}


@pytest.fixture
def hosting(hmi):
    """A project whose page Old.content hosts UserControls/Valve.usercontrol and sets three parameters."""
    (hmi / "UserControls").mkdir()
    (hmi / "UserControls" / "Valve.usercontrol").write_text(page_src("", root_type=f"{SYS}.TcHmiUserControl", root_id="Valve"), encoding="utf-8")
    (hmi / "UserControls" / "Valve.usercontrol.json").write_text(json.dumps({"parameters": []}), encoding="utf-8")
    (hmi / "Pages" / "Old.content").write_text(page_src(
        f'<div id="old_V1" data-tchmi-type="{UCH}" data-tchmi-target-user-control="UserControls/Valve.usercontrol" data-tchmi-title="A" '
        'data-tchmi-flow="3" data-tchmi-left="5">\n'
        '<script data-tchmi-target-attribute="data-tchmi-limits" type="application/json">\n{"a": 1}\n</script>\n</div>\n'
        f'<div id="old_V2" data-tchmi-type="{UCH}" data-tchmi-target-user-control="UserControls/Valve.usercontrol" data-tchmi-title="B"></div>\n'
        f'<div id="old_Other" data-tchmi-type="{UCH}" data-tchmi-target-user-control="UserControls/Pump.usercontrol" data-tchmi-speed="1"></div>\n'
        f'<div id="old_Btn" data-tchmi-type="{BTN}"></div>', root_id="Old"), encoding="utf-8")
    return hmi


def host_warnings(pl):
    return [(c, m) for level, c, m in found(pl, "PARAM") if level == "WARN"]


def test_replacing_a_user_control_checks_the_pages_that_host_it(db, hosting):
    pl = engine.plan({"name": "v", "files": [valve("Title")]}, hosting, db)
    assert pl["ok"]
    assert host_warnings(pl) == [("old_V1", "sets data-tchmi-flow, data-tchmi-limits, which the new Valve.usercontrol of this bundle does not declare "
                                            "(it declares: data-tchmi-title); update this page as well")]
    [f] = [f for f in pl["findings"] if f.rule == "PARAM" and f.level == "WARN"]
    assert f.file == "Pages/Old.content"


def test_hosts_are_fine_when_every_parameter_is_still_declared(db, hosting):
    assert host_warnings(engine.plan({"name": "v", "files": [valve("Title", "Flow", "Limits")]}, hosting, db)) == []


def test_user_control_without_parameters_reports_every_host(db, hosting):
    w = host_warnings(engine.plan({"name": "v", "files": [valve()]}, hosting, db))
    assert [c for c, _ in w] == ["old_V1", "old_V2"] and all("(it declares: none)" in m for _, m in w)


def test_page_replaced_by_the_same_bundle_is_not_checked_as_it_is_on_disk(db, hosting):
    old = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"props": {"width": 800, "height": 480}}, "controls": []}}
    assert host_warnings(engine.plan({"name": "v", "files": [valve("Title"), old]}, hosting, db)) == []


def test_new_user_control_has_no_hosts_to_check(db, hmi):
    assert host_warnings(engine.plan({"name": "v", "files": [valve("Title")]}, hmi, db)) == []


# ------------------------------------------------------------------------------------ engine: code-behind

def code(event, body=""):
    return {"name": "c", "files": [], "code_behind": [{"file_name": "A.js", "handlers": [{"event": event, "body": body}]}]}


@pytest.mark.parametrize("event", ["onInitialized", "onThemeDataChanged", "onServerReady", "onWebsocketClosed", "onUserInGroupChanged"])
def test_real_framework_events_are_accepted(db, hmi, event):
    pl = engine.plan(code(event), hmi, db)
    assert pl["ok"] and found(pl, "CODE") == []


@pytest.mark.parametrize("event", ["onConnectionLost", "onConnectionRestored", "onThemeChanged"])
def test_event_names_that_0_4_0_had_made_up_are_refused(db, hmi, event):
    pl = engine.plan(code(event), hmi, db)
    [(level, control, message)] = found(pl, "CODE")
    assert not pl["ok"] and (level, control) == ("ERROR", event) and "onThemeDataChanged" in message and event + "," not in message


def test_ingested_framework_event_list_wins_over_the_built_in_one(db, hmi):
    own = SchemaDB({**db.index, "framework_events": ["onInitialized", "onCustomBoot"]})
    assert engine.plan(code("onCustomBoot"), hmi, own)["ok"]
    assert not engine.plan(code("onCustomBoot"), hmi, db)["ok"]
    pl = engine.plan(code("onThemeDataChanged"), hmi, own)
    assert not pl["ok"] and "a framework event (onCustomBoot, onInitialized)" in found(pl, "CODE")[0][2]


@pytest.mark.parametrize("event,body", [("onInitialized", "f("), ("dsk_Title.onPressed", "v.replace(/\"/g, '')")])
def test_unbalanced_handler_body_is_a_warning_not_a_refusal(db, hmi, event, body):
    """The bracket check does not know regex literals: the second body is correct JavaScript."""
    pl = engine.plan(code(event, body), hmi, db)
    assert pl["ok"] and pl["problems"] == []
    assert found(pl, "CODE") == [("WARN", event, "brackets or quotes in the body do not seem to balance (a coarse check that does not know "
                                                 "regex literals); look at the body before building")]


# ------------------------------------------------------------------------------------ engine: localisation

def test_keys_of_a_controls_own_package_need_no_text_in_the_project(db, hmi):
    (hmi / "Localization").mkdir()
    (hmi / "Properties").mkdir()
    (hmi / "Localization" / "en.localization").write_text(json.dumps({"locale": "en", "localizedText": {"OPEN": "Open"}}), encoding="utf-8")
    (hmi / "Properties" / "tchmiconfig.json").write_text(json.dumps({"languages": {"en": "Localization/en.localization"}}), encoding="utf-8")
    pl = engine.plan({"name": "l", "files": [page(button("b1", text="%l%Control::TcHmi.Controls.Beckhoff.TcHmiButton::X%/l%", tooltip="%l%MISSING%/l%"),
                                                  button("b3", text="%l%OPEN%/l%"))]}, hmi, db)
    assert found(pl, "LOC") == [("WARN", "MISSING", "%l%MISSING%/l% has no text in en: the page shows the key itself")]
