"""build.py: spec -> page, validated against the schema."""
import pytest

from conftest import BTN, CONTENT, SYS, TXT
from twincat_visu_mcp.te2000 import build as b
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.build import SpecError


def spec(*controls, file_name="Alarms.content", root=None):
    s = {"file_name": file_name, "controls": list(controls)}
    if root is not None:
        s["root"] = root
    return s


def btn(id_="alm_btn", **props):
    return {"type": "TcHmiButton", "id": id_, "props": props}


def built(db, *controls, **kw):
    build_kw = {k: kw.pop(k) for k in ("known_ids", "expected_size", "prefix") if k in kw}
    return b.build(spec(*controls, **kw), db, **build_kw)


def child(res, id_):
    return next(c for c in pg.parse_text(res["text"]).controls() if c.id == id_)


def problems(db, *controls, **kw):
    with pytest.raises(SpecError) as e:
        built(db, *controls, **kw)
    return e.value.problems


# ------------------------------------------------------------- happy path

def test_minimal_page(db):
    res = built(db)
    assert res["text"] == f'<div id="Alarms" data-tchmi-type="{CONTENT}">\n</div>'
    assert res["errors"] == [] and res["bindings"] == []


@pytest.mark.parametrize("file_name,root_type", [("A.content", "TcHmiContent"), ("Desktop.view", "TcHmiView"), ("Valve.usercontrol", "TcHmiUserControl")])
def test_root_type_follows_extension(db, file_name, root_type):
    res = built(db, file_name=file_name)
    assert pg.parse_text(res["text"]).root.type == f"{SYS}.{root_type}"


def test_root_id_defaults_to_file_stem_and_can_be_set(db):
    assert pg.parse_text(built(db)["text"]).root.id == "Alarms"
    assert pg.parse_text(built(db, root={"id": "MyRoot"})["text"]).root.id == "MyRoot"


def test_root_props(db):
    r = pg.parse_text(built(db, root={"props": {"width": 1720, "height": 1008, "background-color": {"color": "rgba(28, 30, 34, 1)"}}})["text"]).root
    assert r.attrs["data-tchmi-width"] == "1720" and r.attrs["data-tchmi-height"] == "1008"
    assert r.script("data-tchmi-background-color").value == {"color": "rgba(28, 30, 34, 1)"}


def test_attribute_order_is_id_type_then_props_in_given_order(db):
    c = child(built(db, btn(top=5, left=10, text="Go")), "alm_btn")
    assert list(c.attrs) == ["id", "data-tchmi-type", "data-tchmi-top", "data-tchmi-left", "data-tchmi-text"]
    assert c.type == BTN


@pytest.mark.parametrize("key", ["text", "Text", "data-tchmi-text"])
def test_property_key_spellings(db, key):
    assert child(built(db, btn(**{key: "Go"})), "alm_btn").attrs["data-tchmi-text"] == "Go"


@pytest.mark.parametrize("key,value,attr,text", [
    ("word-wrap", True, "data-tchmi-word-wrap", "True"), ("word-wrap", False, "data-tchmi-word-wrap", "False"),
    ("left", 10, "data-tchmi-left", "10"), ("left", 10.0, "data-tchmi-left", "10"), ("left", 10.5, "data-tchmi-left", "10.5"),
    ("left-unit", "%", "data-tchmi-left-unit", "%"), ("TextFontWeight", "Bold", "data-tchmi-text-font-weight", "Bold"),
    ("opacity", 0.5, "data-tchmi-opacity", "0.5"), ("text", "", "data-tchmi-text", ""), ("zindex", 3, "data-tchmi-zindex", "3"),
])
def test_scalars_become_attribute_text(db, key, value, attr, text):
    assert child(built(db, btn(**{key: value})), "alm_btn").attrs[attr] == text


@pytest.mark.parametrize("key,value", [
    ("background-color", {"color": "#202020"}),
    ("background-color", {"angle": 180, "stopPoints": [{"color": "red", "stop": "0%"}, {"color": "blue", "stop": "100%"}]}),
    ("border-radius", {"topLeft": 8, "topLeftUnit": "px"}),
    ("box-shadow", [{"color": {"color": "rgba(0, 0, 0, 0.4)"}, "offsetX": 0, "offsetY": 6, "blur": 18, "inset": False}]),
    ("class-names", ["card", "elevated"]),
    ("trigger", [{"event": "alm_btn.onPressed", "actions": [{"objectType": "WriteToSymbol", "symbolExpression": "%s%PLC1.MAIN.bAck%/s%", "value": True}]}]),
])
def test_objects_and_lists_become_script_blocks(db, key, value):
    c = child(built(db, btn(**{key: value})), "alm_btn")
    assert c.script("data-tchmi-" + key).value == value and "data-tchmi-" + key not in c.attrs


@pytest.mark.parametrize("expr", ["%s%PLC1.MAIN.sTitle%/s%", "%s%PLC1.MAIN.x|BindingMode=TwoWay%/s%", "%l%ALARMS_TITLE%/l%", "%f%%s%PLC1.MAIN.n%/s% + 1%/f%"])
def test_binding_expression_is_written_as_attribute(db, expr):
    res = built(db, btn(text=expr))
    assert child(res, "alm_btn").attrs["data-tchmi-text"] == expr
    assert res["bindings"][0]["control"] == "alm_btn" and res["bindings"][0]["attribute"] == "data-tchmi-text"


def test_binding_allowed_on_complex_attribute(db):
    c = child(built(db, btn(**{"background-color": "%s%PLC1.MAIN.stColor%/s%"})), "alm_btn")
    assert c.attrs["data-tchmi-background-color"] == "%s%PLC1.MAIN.stColor%/s%"


def test_none_leaves_the_default(db):
    assert "data-tchmi-text" not in child(built(db, btn(text=None, left=1)), "alm_btn").attrs


def test_an_empty_text_a_type_does_not_take_is_left_out_with_a_note(db):
    """Beckhoff ships "" as default for types that reject it (TcHmiImage src: Path, minLength 1); the package
    sweep found the build refusing Beckhoff's own default (build.py 2.4)."""
    region = {"type": "TcHmiRegion", "id": "alm_region", "props": {"left": 1, "target-content": ""}}
    res = built(db, region, btn(left=""))
    assert "data-tchmi-target-content" not in child(res, "alm_region").attrs and "data-tchmi-left" not in child(res, "alm_btn").attrs
    notes = [(f.level, f.rule, f.control, f.message) for f in res["findings"] if f.rule == "EMPTY"]
    assert notes == [("INFO", "EMPTY", "alm_region", 'data-tchmi-target-content="" left out: an empty text does not fit '
                      "ContentPath, so the control uses its default"),
                     ("INFO", "EMPTY", "alm_btn", 'data-tchmi-left="" left out: an empty text does not fit '
                      "MeasurementValue, so the control uses its default")]
    assert res["errors"] == [] and [c.id for c in pg.parse_text(res["text"]).controls()] == ["Alarms", "alm_region", "alm_btn"]


def test_an_empty_text_a_type_takes_is_written(db):
    assert child(built(db, btn(text="")), "alm_btn").attrs["data-tchmi-text"] == ""


def test_children_of_a_container_and_html_host(db):
    card = {"type": "TcHmiContainer", "id": "alm_card", "props": {"left": 16},
            "children": [btn("alm_a"), {"type": "TcHmiTextblock", "id": "alm_t", "props": {"text": "x"}}]}
    host = {"type": "TcHmiHtmlHost", "id": "alm_note", "html": '<p style="margin: 0">Note &amp; more</p>'}
    p = pg.parse_text(built(db, card, host)["text"])
    assert [c.id for c in p.controls()] == ["Alarms", "alm_card", "alm_a", "alm_t", "alm_note"]
    assert child(built(db, card, host), "alm_note").raws[0].text == '<p style="margin: 0">Note &amp; more</p>'
    assert next(c for c in p.controls() if c.id == "alm_t").type == TXT


def test_result_parses_and_lints_clean(db):
    res = built(db, btn(left=10, top=10, width=120, height=40, text='Say "hi" & <go>', **{"word-wrap": True}))
    assert res["errors"] == [] and [f for f in res["findings"] if f.level != "INFO"] == []
    assert child(res, "alm_btn").attrs["data-tchmi-text"] == 'Say "hi" & <go>'


def test_expected_size_and_prefix_are_reported_not_fatal(db):
    res = built(db, btn("other"), root={"props": {"width": 640, "height": 480}}, expected_size=(800, 480), prefix="alm")
    assert res["errors"] == [] and sorted(f.rule for f in res["findings"]) == ["PREFIX", "SIZE"]


def test_build_never_writes(db, tmp_path, monkeypatch):
    # tmp_path already holds the fixtures' own folders (data, work, pkgs), so watch a fresh folder instead.
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    before = sorted(p.name for p in tmp_path.rglob("*"))
    monkeypatch.chdir(cwd)
    built(db, btn())
    assert list(cwd.iterdir()) == []
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


# -------------------------------------------------------------- rejections

@pytest.mark.parametrize("file_name", ["", "Alarms", "Alarms.html", "a b.content", "../x.content", "x.CONTENT", None, 5])
def test_bad_file_name(db, file_name):
    with pytest.raises(SpecError, match="file_name"):
        b.build({"file_name": file_name}, db)


@pytest.mark.parametrize("props,fragment", [
    ({"txt": "x"}, "'txt' is not a property of TcHmiButton"),
    ({"fill-color": {"color": "red"}}, "'fill-color' is not a property of TcHmiButton"),
    ({"text-font-weight": "600"}, "does not fit FontWeight"),
    ({"left": "abc"}, "does not fit MeasurementValue"),
    ({"left": "12px"}, "does not fit MeasurementValue"),
    ({"left": {"value": 1}}, "does not fit MeasurementValue"),
    ({"word-wrap": "yes"}, "does not fit Boolean"),
    ({"visibility": "Shown"}, "does not fit Visibility"),
    ({"background-color": "red"}, "does not fit Color"),
    ({"box-shadow": {"blur": 1}}, "does not fit BoxShadowList"),
    ({"box-shadow": [{"blur": -1}]}, "below the minimum"),
    ({"text": "%s%PLC1.MAIN.x"}, "malformed binding"),
    ({"zindex": "%s%PLC1.MAIN.n%/s%"}, "is not bindable"),
    ({"text": "a", "Text": "b"}, "given twice"),
    ({"id": "x"}, "own id/type fields"),
    ({"type": "x"}, "own id/type fields"),
    ({"trigger": {"event": "x"}}, "must be a list"),
    ({"trigger": [{"actions": []}]}, "no event"),
])
def test_bad_properties(db, props, fragment):
    assert any(fragment in p for p in problems(db, btn(**props)))


def test_unknown_property_lists_closest_names(db):
    assert "data-tchmi-text" in problems(db, btn(txt="x"))[0]


@pytest.mark.parametrize("id_", ["", "1abc", "has space", "a.b", None, 5])
def test_bad_ids(db, id_):
    assert any("missing or invalid" in p for p in problems(db, {"type": "TcHmiButton", "id": id_}))


def test_duplicate_id_in_spec(db):
    assert any("used twice in this spec" in p for p in problems(db, btn("a"), btn("a")))


def test_id_clashing_with_root(db):
    assert any("used twice in this spec" in p for p in problems(db, btn("Alarms")))


def test_id_already_in_project(db):
    assert any("already exists in another file" in p for p in problems(db, btn("taken"), known_ids={"taken"}))


@pytest.mark.parametrize("type_,fragment", [("TcHmiNope", "not in the ingested schema"), ("", "not in the ingested schema")])
def test_unknown_control_type(db, type_, fragment):
    assert any(fragment in p for p in problems(db, {"type": type_, "id": "x"}))


def test_children_only_on_containers(db):
    assert any("is not a container" in p for p in problems(db, {"type": "TcHmiButton", "id": "x", "children": [btn("y")]}))


def test_html_only_on_html_host(db):
    assert any("only allowed on TcHmiHtmlHost" in p for p in problems(db, {"type": "TcHmiButton", "id": "x", "html": "<p>a</p>"}))


def test_html_must_not_smuggle_controls(db):
    bad = {"type": "TcHmiHtmlHost", "id": "x", "html": f'<div id="y" data-tchmi-type="{BTN}"></div>'}
    assert any("must not contain TE2000 controls" in p for p in problems(db, bad))


def test_unknown_spec_key(db):
    assert any("unknown spec key" in p for p in problems(db, {"type": "TcHmiButton", "id": "x", "style": "red"}))


def test_props_must_be_an_object(db):
    assert any("props must be an object" in p for p in problems(db, {"type": "TcHmiButton", "id": "x", "props": ["text"]}))


def test_all_problems_are_reported_together(db):
    p = problems(db, btn("a", txt="x", left="abc", visibility="Shown"), {"type": "TcHmiNope", "id": "b"}, btn("a"))
    assert len(p) == 5


def test_spec_error_message_lists_problems(db):
    with pytest.raises(SpecError) as e:
        built(db, btn(txt="x"))
    assert str(e.value).startswith("Spec rejected:\n- ")


def test_problem_in_nested_child_is_found(db):
    card = {"type": "TcHmiContainer", "id": "c", "children": [{"type": "TcHmiContainer", "id": "d", "children": [btn("e", txt="x")]}]}
    assert any(p.startswith("e: 'txt'") for p in problems(db, card))
