"""schema.py: ingest, inheritance, name resolution, type resolution, validation."""
import json

import pytest

from conftest import BK, BTN, CONTENT, FW, GEN, RECT, SYS, TXT
from twincat_visu_mcp.te2000 import schema
from twincat_visu_mcp.te2000.schema import SchemaDB, literal_candidates, to_literal


# ---------------------------------------------------------------- ingest

def test_ingest_counts_and_packages(env, mini_packages):
    idx = schema.ingest([mini_packages])
    assert len(idx["controls"]) == 14
    names = {p["name"]: p for p in idx["packages"]}
    assert names["Beckhoff.TwinCAT.HMI.Framework.14.0.0"]["controls"] == 10
    assert names["Beckhoff.TwinCAT.HMI.Controls.14.1.0"]["controls"] == 4
    assert names["Beckhoff.TwinCAT.HMI.Controls.14.1.0"]["versions"] == ["14.1.0.0"]


def test_ingest_skips_broken_json_and_reports_it(env, mini_packages):
    idx = schema.ingest([mini_packages])
    assert len(idx["skipped"]) == 1 and "Broken" in idx["skipped"][0]


def test_ingest_writes_index_into_data_dir(env, mini_packages):
    schema.ingest([mini_packages])
    assert schema.index_path().exists()
    assert schema.index_path().parent == env["data"]
    assert SchemaDB.load().summary()["controls"] == 14


def test_ingest_merges_control_specific_types(db):
    assert "TcHmi.Controls.Beckhoff.TcHmiButton.Style" in db.types


def test_ingest_ignores_non_control_description(db):
    assert not any(c.endswith(".undefined") or c == "" for c in db.controls)


def test_ingest_rejects_missing_folder(env, tmp_path):
    with pytest.raises(ValueError, match="not a folder"):
        schema.ingest([tmp_path / "nope"])


def test_ingest_rejects_folder_without_controls(env, tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="No control Description.json"):
        schema.ingest([tmp_path / "empty"])


def test_ingest_keeps_newest_version_of_duplicate_control(env, mini_packages):
    from conftest import _write, attr, desc
    older = mini_packages / "Beckhoff.TwinCAT.HMI.Controls.13.0.0" / "runtimes" / "x" / "TcHmiButton" / "Description.json"
    _write(older, desc("TcHmiButton", BK, f"{SYS}.TcHmiControl", version="13.0.0.0", attributes=[attr("data-tchmi-old", GEN + "String")]))
    d = SchemaDB(schema.ingest([mini_packages]))
    assert d.controls[BTN]["version"] == "14.1.0.0" and "data-tchmi-old" not in d.attributes(BTN)


def test_load_returns_none_without_index(env):
    assert SchemaDB.load() is None


def test_require_explains_how_to_ingest(env):
    with pytest.raises(ValueError, match="schema-ingest"):
        SchemaDB.require()


# ------------------------------------------------------------ controls

@pytest.mark.parametrize("name,full", [("TcHmiButton", BTN), ("tchmibutton", BTN), (BTN, BTN), ("TcHmiContent", CONTENT),
                                       ("TcHmi.Controls.Beckhoff.TcHmiRectangle", RECT)])
def test_resolve_control(db, name, full):
    assert db.resolve_control(name) == full


@pytest.mark.parametrize("name", ["TcHmiNope", "TcHmi.Controls.Beckhoff.TcHmiContent", ""])
def test_resolve_control_unknown(db, name):
    with pytest.raises(ValueError, match="not in the ingested schema"):
        db.resolve_control(name)


def test_resolve_control_ambiguous(env, mini_packages):
    from conftest import _write, desc
    _write(mini_packages / "Other" / "TcHmiButton" / "Description.json", desc("TcHmiButton", "TcHmi.Controls.Other", f"{SYS}.TcHmiControl"))
    d = SchemaDB(schema.ingest([mini_packages]))
    with pytest.raises(ValueError, match="ambiguous"):
        d.resolve_control("TcHmiButton")
    assert d.resolve_control("TcHmi.Controls.Other.TcHmiButton") == "TcHmi.Controls.Other.TcHmiButton"


def test_base_chain(db):
    assert db.base_chain(CONTENT) == [CONTENT, f"{SYS}.TcHmiPartial", f"{SYS}.TcHmiContainerControl", f"{SYS}.TcHmiControl"]
    assert db.base_chain("Unknown.Type") == []


def test_chain_complete(db):
    assert db.chain_complete(BTN) is True
    assert db.chain_complete("TcHmi.Controls.Other.Orphan") is False
    assert db.chain_complete("Unknown.Type") is False


@pytest.mark.parametrize("attr_name", ["data-tchmi-left", "data-tchmi-left-unit", "data-tchmi-background-color", "data-tchmi-box-shadow",
                                       "data-tchmi-class-names", "data-tchmi-trigger", "data-tchmi-text", "data-tchmi-word-wrap"])
def test_button_has_inherited_and_own_attributes(db, attr_name):
    assert attr_name in db.attributes(BTN)


def test_attributes_record_where_they_are_defined(db):
    a = db.attributes(BTN)
    assert a["data-tchmi-left"]["definedIn"] == f"{SYS}.TcHmiControl"
    assert a["data-tchmi-text"]["definedIn"] == BTN


def test_non_heritable_attribute_stays_on_its_control(db):
    assert "data-tchmi-base-only" in db.attributes(f"{SYS}.TcHmiControl")
    assert "data-tchmi-base-only" not in db.attributes(BTN)


def test_attribute_names_are_lower_case_but_declared_name_is_kept(db):
    a = db.attributes(BTN)
    assert "data-tchmi-state-images" in a and "data-tchmi-state-Images" not in a
    assert a["data-tchmi-state-images"]["declaredName"] == "data-tchmi-state-Images"


@pytest.mark.parametrize("control,missing", [(RECT, "data-tchmi-text"), (TXT, "data-tchmi-fill-color"), (BTN, "data-tchmi-target-content")])
def test_controls_do_not_get_each_others_attributes(db, control, missing):
    assert missing not in db.attributes(control)


def test_events_inherit_except_non_heritable(db):
    ev = db.events(BTN)
    assert ".onPressed" in ev and ".onStateChanged" in ev and ".onBaseOnly" not in ev
    assert ".onBaseOnly" in db.events(f"{SYS}.TcHmiControl")


def test_functions(db):
    assert [f["name"] for f in db.functions(f"{SYS}.TcHmiHtmlHost")] == ["setInnerHtml"]


@pytest.mark.parametrize("key", ["text", "Text", "data-tchmi-text", "DATA-TCHMI-TEXT"])
def test_attr_by_any_name_text(db, key):
    assert db.attr_by_any_name(BTN, key) == "data-tchmi-text"


@pytest.mark.parametrize("key,expect", [("text-font-size", "data-tchmi-text-font-size"), ("textFontSize", "data-tchmi-text-font-size"),
                                        ("TextFontSize", "data-tchmi-text-font-size"), ("background-color", "data-tchmi-background-color"),
                                        ("BackgroundColor", "data-tchmi-background-color"), ("state-Images", "data-tchmi-state-images"),
                                        ("Text Font Weight", "data-tchmi-text-font-weight")])
def test_attr_by_any_name_variants(db, key, expect):
    assert db.attr_by_any_name(BTN, key) == expect


@pytest.mark.parametrize("key", ["txt", "colour", "fill-color", ""])
def test_attr_by_any_name_unknown(db, key):
    assert db.attr_by_any_name(BTN, key) is None


# --------------------------------------------------------------- types

@pytest.mark.parametrize("ref,known", [(GEN + "Boolean", True), (GEN + "Number", True), (GEN + "String", True), (GEN + "UDINT", True),
                                       (GEN + "Any", True), (GEN + "Mystery", False), (FW + "SolidColor", True), (FW + "Nope", False),
                                       ("#/definitions/SolidColor", True), ("#/definitions/Trigger/definitions/action", True),
                                       ("tchmi:server#/definitions/x", False), ("garbage", False)])
def test_resolve_ref(db, ref, known):
    assert db.resolve_ref(ref)[1] is known


@pytest.mark.parametrize("ref,kinds", [(GEN + "Boolean", {"boolean"}), (GEN + "Number", {"number"}), (GEN + "String", {"string"}),
                                       (FW + "MeasurementValue", {"number"}), (FW + "MeasurementUnit", {"string"}),
                                       (FW + "SolidColor", {"object"}), (FW + "Color", {"object", "null"}),
                                       (FW + "BoxShadowList", {"array"}), (FW + "ClassNameList", {"array"}), (GEN + "Any", {"any"}),
                                       (FW + "Nope", {"any"})])
def test_kinds(db, ref, kinds):
    assert db.kinds(ref) == kinds


@pytest.mark.parametrize("ref,complex_", [(FW + "Color", True), (FW + "BoxShadowList", True), (FW + "BorderRadius", True),
                                          (FW + "MeasurementValue", False), (GEN + "Boolean", False), (GEN + "Any", False), (FW + "FontWeight", False)])
def test_is_complex(db, ref, complex_):
    assert db.is_complex(ref) is complex_


# ----------------------------------------------------------- validation

def V(db, value, type_name, strict=False):
    return db.validate(value, db.type_schema(FW + type_name)[0], strict=strict)


@pytest.mark.parametrize("value", [{"color": "rgba(0, 0, 0, 1)"}, {"color": "#FF0000"}, {"color": "red"},
                                   {"angle": 90, "stopPoints": [{"color": "red", "stop": "0%"}, {"color": "blue", "stop": "100%"}]}, None])
def test_color_accepts(db, value):
    assert V(db, value, "Color") == []


@pytest.mark.parametrize("value", ["red", 5, ["red"], {"color": 5}, {"angle": "x", "stopPoints": []}])
def test_color_rejects(db, value):
    assert V(db, value, "Color")


@pytest.mark.parametrize("value,ok", [("px", True), ("%", True), ("em", False), ("PX", False), (5, False)])
def test_enum(db, value, ok):
    assert (V(db, value, "MeasurementUnit") == []) is ok


@pytest.mark.parametrize("value,ok", [(5, True), (5.5, True), (-3, True), ("5", False), (True, False), (None, False)])
def test_number_top_level(db, value, ok):
    assert (V(db, value, "MeasurementValue") == []) is ok


def test_boolean_is_not_a_number(db):
    assert db.validate(True, {"type": "number"}) and db.validate(1, {"type": "boolean"})


def test_integer_accepts_whole_floats(db):
    assert db.validate(3.0, {"type": "integer"}) == [] and db.validate(3.5, {"type": "integer"})


@pytest.mark.parametrize("value", [[{"color": {"color": "black"}, "offsetX": 0, "offsetY": 4, "blur": 8, "inset": False}], [],
                                   [{"color": None, "offsetX": None}]])
def test_box_shadow_accepts(db, value):
    assert V(db, value, "BoxShadowList") == []


@pytest.mark.parametrize("value,fragment", [([{"color": "black"}], "expected object"), ({"color": {}}, "expected array"),
                                            ([{"blur": -1}], "below the minimum"), ([{"inset": "no"}], "expected boolean")])
def test_box_shadow_rejects(db, value, fragment):
    errs = V(db, value, "BoxShadowList")
    assert errs and fragment in " ".join(errs)


def test_lenient_mode_follows_the_designer(db):
    """The Designer writes null members, omits required members and adds unknown keys: accepted by default."""
    partial = {"topLeft": 8, "topLeftUnit": "px", "bottomLeft": None}
    assert V(db, partial, "BorderRadius") == []
    assert V(db, {"color": "red", "extra": 1}, "SolidColor") == []


def test_strict_mode_enforces_required_null_and_extra_keys(db):
    assert any("missing required key" in e for e in V(db, {"topLeft": 8}, "BorderRadius", strict=True))
    assert any("unknown key 'extra'" in e for e in V(db, {"color": "red", "extra": 1}, "SolidColor", strict=True))
    assert V(db, {"topLeft": None, "topRight": 1, "bottomLeft": 1, "bottomRight": 1}, "BorderRadius", strict=True)


@pytest.mark.parametrize("expr", ["%s%PLC1.MAIN.x%/s%", "%ctrl%Other::Text%/ctrl%", "%l%KEY%/l%", "%f%%s%A%/s% + 1%/f%", " %i%X%/i% ", "%f%%/f%"])
def test_binding_expressions_are_accepted_anywhere(db, expr):
    assert V(db, expr, "MeasurementValue") == [] and V(db, expr, "Color") == []
    assert V(db, [{"color": expr, "blur": expr}], "BoxShadowList") == []


def test_min_items_and_min_length(db):
    assert any("at least 2" in e for e in V(db, {"angle": 0, "stopPoints": [{"color": "a", "stop": "0%"}]}, "LinearGradientColor"))
    assert any("shorter than 1" in e for e in V(db, "", "ContentPath"))


def test_pattern_and_bad_pattern_do_not_crash(db):
    assert db.validate("abc", {"type": "string", "pattern": "^a"}) == []
    assert db.validate("xbc", {"type": "string", "pattern": "^a"})
    assert db.validate("abc", {"type": "string", "pattern": "(["}) == []


def test_unknown_ref_accepts_anything(db):
    assert db.validate({"x": 1}, {"$ref": "tchmi:server#/definitions/Whatever"}) == []


def test_nested_local_ref(db):
    assert V(db, [{"event": "x.onPressed", "actions": [{"objectType": "Function"}]}], "TriggerList") == []
    assert V(db, [{"event": "x.onPressed", "actions": ["bad"]}], "TriggerList")


def test_validation_depth_limit_terminates(db):
    db.types["Loop"] = {"$ref": "#/definitions/Loop"}
    assert db.validate(1, db.types["Loop"]) == []


# ------------------------------------------------------------- literals

@pytest.mark.parametrize("literal,expect", [("True", True), ("false", False), ("12", 12), ("-3", -3), ("1.5", 1.5), ("1e3", 1000.0),
                                            ("null", None), ("", None), ('{"a": 1}', {"a": 1}), ("[1, 2]", [1, 2])])
def test_literal_candidates_include_typed_reading(literal, expect):
    c = literal_candidates(literal)
    assert c[0] == literal and any(x == expect and type(x) is type(expect) for x in c)


@pytest.mark.parametrize("literal", ["abc", "1px", "{broken", "12abc", "--1"])
def test_literal_candidates_plain_text_only(literal):
    assert literal_candidates(literal) == [literal]


@pytest.mark.parametrize("value,text", [(True, "True"), (False, "False"), (5, "5"), (5.0, "5"), (2.5, "2.5"), ("x", "x"), (0, "0")])
def test_to_literal(value, text):
    assert to_literal(value) == text


@pytest.mark.parametrize("literal,type_ref,ok", [
    ("True", GEN + "Boolean", True), ("true", GEN + "Boolean", True), ("False", GEN + "Boolean", True), ("yes", GEN + "Boolean", False),
    ('"True"', GEN + "Boolean", False), ("1", GEN + "Boolean", False),
    ("12", FW + "MeasurementValue", True), ("12.5", FW + "MeasurementValue", True), ("12px", FW + "MeasurementValue", False),
    ('"12"', FW + "MeasurementValue", False), ("", FW + "MeasurementValue", False),
    ("px", FW + "MeasurementUnit", True), ("%", FW + "MeasurementUnit", True), ("em", FW + "MeasurementUnit", False),
    ("Bold", FW + "FontWeight", True), ("600", FW + "FontWeight", False), ("bold", FW + "FontWeight", False),
    ("anything", GEN + "String", True), ("12", GEN + "String", True), ("x", GEN + "Any", True), ("x", FW + "Unknown", True),
    ('{"color": "red"}', FW + "SolidColor", True), ("red", FW + "SolidColor", False),
    ("%s%PLC1.MAIN.b%/s%", GEN + "Boolean", True), ("%s%PLC1.MAIN.r%/s%", FW + "MeasurementValue", True),
])
def test_check_literal(db, literal, type_ref, ok):
    assert (db.check_literal(literal, type_ref) == []) is ok


# ------------------------------------------------- project comparison

@pytest.mark.parametrize("a,b,same", [("14.9.10", "14.9.10.0", True), ("14.9.10", "14.9.11", False), ("14.0.0.0", "14", True),
                                      ("14.1", "14.1.0.0", True), ("14.1.0.1", "14.1", False), ("", "0.0", True)])
def test_same_version(a, b, same):
    assert schema._same_version(a, b) is same and schema._same_version(b, a) is same


def test_compare_with_project(db):
    rows = {r["package"]: r for r in db.compare_with_project({"beckhoff.twincat.hmi.framework": "14.0.0",
                                                               "Beckhoff.TwinCAT.HMI.Controls": "14.2.0", "Some.Other": "1.0"})}
    assert set(rows) == {"Beckhoff.TwinCAT.HMI.Framework", "Beckhoff.TwinCAT.HMI.Controls"}
    assert rows["Beckhoff.TwinCAT.HMI.Framework"] == {"package": "Beckhoff.TwinCAT.HMI.Framework", "ingested": "14.0.0.0", "project": "14.0.0", "match": True}
    assert rows["Beckhoff.TwinCAT.HMI.Controls"]["match"] is False and rows["Beckhoff.TwinCAT.HMI.Controls"]["project"] == "14.2.0"


def test_compare_with_project_when_the_project_does_not_list_the_package(db):
    assert all(r["project"] is None and r["match"] is False for r in db.compare_with_project({}))


# -------------------------------------------------------------- summary

def test_summary(db):
    s = db.summary()
    assert s["controls"] == 14 and s["attributes"] > 40 and s["value_types"] >= len(json.loads(json.dumps(db.types)))


@pytest.mark.parametrize("query,kind", [("shadow", "attribute"), ("rectangle", "control"), ("SolidColor", "type"), ("font-weight", "attribute")])
def test_search_finds(db, query, kind):
    assert any(h["kind"] == kind for h in db.search(query))


def test_search_limit_and_miss(db):
    assert len(db.search("data-tchmi", limit=5)) == 5
    assert db.search("zzzzqq") == []


def test_a_literal_error_says_what_is_wrong_with_the_value_not_that_its_type_differs(db):
    """check_literal tries every reading of the text; of equally short error lists it takes the reading that has
    the schema's type (schema.py 1.3). "600" for FontWeight said "expected string, got number" (end-to-end test)."""
    fw = schema.FRAMEWORK_PREFIX + "FontWeight"
    [err] = db.check_literal("600", fw)
    assert "is not one of" in err and "expected" not in err
    assert db.check_literal("-3", schema.GENERAL_PREFIX + "UDINT") == ["$: -3 is below the minimum 0"]
    assert db.check_literal("2.5", schema.GENERAL_PREFIX + "UDINT") == ["$: expected integer, got number"]
