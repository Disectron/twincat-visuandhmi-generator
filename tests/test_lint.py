"""lint.py: one test (or more) per rule, positive and negative."""
import pytest

from conftest import BTN, CONTENT, RECT, SYS, TXT, golden_files, page_src
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.lint import Finding, _legacy_marker, collect_files, lint_file, lint_page, malformed_binding

HOST = f"{SYS}.TcHmiHtmlHost"
UCH = f"{SYS}.TcHmiUserControlHost"


def ctl(type_=BTN, id_="b1", attrs="", inner=""):
    return f'<div id="{id_}" data-tchmi-type="{type_}"{(" " + attrs) if attrs else ""}>{inner}</div>'


def script(target, payload):
    return f'<script data-tchmi-target-attribute="{target}" type="application/json">{payload}</script>'


def run(db, body="", suffix=".content", ids=None, **kw):
    src = kw.pop("src", None) or page_src(body, **{k: kw.pop(k) for k in ("root_type", "root_id", "root_attrs") if k in kw})
    return lint_page(pg.parse_text(src, "Page" + suffix), suffix, db, {} if ids is None else ids, **kw)


def rules(findings, level=None):
    return sorted(f.rule for f in findings if level is None or f.level == level)


# ------------------------------------------------------------ clean pages

def test_clean_page_has_no_findings(db):
    body = ctl(attrs='data-tchmi-left="10" data-tchmi-top="5" data-tchmi-text="Go" data-tchmi-word-wrap="True" data-tchmi-text-font-weight="Bold"',
               inner=script("data-tchmi-text-color", '{"color": "#FFFFFF"}'))
    assert run(db, body) == []


@pytest.mark.parametrize("attrs", [
    'data-tchmi-left="10"', 'data-tchmi-left="10" data-tchmi-left-unit="%"', 'data-tchmi-left-unit="px"',
    'data-tchmi-width="12.5"', 'data-tchmi-is-enabled="False"', 'data-tchmi-is-enabled="true"',
    'data-tchmi-visibility="Hidden"', 'data-tchmi-opacity="0.5"', 'data-tchmi-tooltip=""', 'data-tchmi-text=""',
    'data-tchmi-text="100% done"', 'data-tchmi-text="%s%PLC1.MAIN.s%/s%"', 'data-tchmi-left="%ctrl%Other::Width%/ctrl%"',
    'data-tchmi-state-Images="anything"', 'title="html attribute"', 'data-custom="x"',
])
def test_valid_attributes_produce_nothing(db, attrs):
    assert run(db, ctl(attrs=attrs)) == []


@pytest.mark.parametrize("target,payload", [
    ("data-tchmi-background-color", '{"color": "rgba(0, 0, 0, 1)"}'),
    ("data-tchmi-background-color", '{"angle": 90, "stopPoints": [{"color": "red", "stop": "0%"}, {"color": "blue", "stop": "100%"}]}'),
    ("data-tchmi-background-color", 'null'),
    ("data-tchmi-border-radius", '{"topLeft": 8, "topLeftUnit": "px"}'),
    ("data-tchmi-box-shadow", '[{"color": {"color": "black"}, "offsetX": 0, "offsetY": 4, "blur": 8, "inset": false}]'),
    ("data-tchmi-class-names", '["a", "b"]'),
    ("data-tchmi-class-names", ''),
    ("data-tchmi-trigger", '[{"event": "b1.onPressed", "actions": [{"objectType": "WriteToSymbol", "symbolExpression": "%s%PLC1.MAIN.b%/s%", "value": 1}]}]'),
    ("data-tchmi-text", '"text may also be given as JSON"'),
])
def test_valid_script_blocks_produce_nothing(db, target, payload):
    assert run(db, ctl(inner=script(target, payload))) == []


# ---------------------------------------------------------------- STRUCT

@pytest.mark.parametrize("src", ["", "<p>no control</p>", "<div>plain</div>"])
def test_struct_no_control(db, src):
    f = run(db, src=src or " ")
    assert rules(f) == ["STRUCT"] and f[0].level == "ERROR"


def test_struct_unclosed_control(db):
    f = run(db, src=f'<div id="Page" data-tchmi-type="{CONTENT}"><div id="b" data-tchmi-type="{BTN}">')
    assert rules(f, "ERROR").count("STRUCT") == 2


# ------------------------------------------------------------------ ROOT

@pytest.mark.parametrize("suffix,root_type,ok", [
    (".content", CONTENT, True), (".content", f"{SYS}.TcHmiView", False), (".view", f"{SYS}.TcHmiView", True),
    (".view", CONTENT, False), (".usercontrol", f"{SYS}.TcHmiUserControl", True), (".usercontrol", CONTENT, False),
    (".partial", CONTENT, True), (".partial", BTN, True),
])
def test_root_type_must_fit_extension(db, suffix, root_type, ok):
    f = run(db, "", suffix=suffix, root_type=root_type)
    assert ("ROOT" not in rules(f)) is ok


# ------------------------------------------------------------- ID / DUPID

def test_missing_id(db):
    f = run(db, f'<div data-tchmi-type="{BTN}"></div>')
    assert rules(f, "ERROR") == ["ID"]


def test_duplicate_id_in_one_file(db):
    f = run(db, ctl(id_="x") + ctl(id_="x"))
    assert rules(f, "ERROR") == ["DUPID"] and "Page.content" in f[0].message


def test_duplicate_id_across_files(db):
    ids = {}
    assert run(db, ctl(id_="x"), ids=ids) == []
    f = run(db, ctl(id_="x"), ids=ids, root_id="Other")
    assert rules(f, "ERROR") == ["DUPID"]


def test_ids_are_recorded(db):
    ids = {}
    run(db, ctl(id_="x") + ctl(id_="y"), ids=ids)
    assert set(ids) == {"Page", "x", "y"}


# ---------------------------------------------------------------- PREFIX

def test_prefix_is_info_only_and_exempts_root_and_listed_ids(db):
    f = run(db, ctl(id_="alm_ok") + ctl(id_="other") + ctl(id_="MainRegion"), prefix="alm", unprefixed=("MainRegion",))
    assert [(x.rule, x.level, x.control) for x in f] == [("PREFIX", "INFO", "other")]


def test_no_prefix_check_without_prefix(db):
    assert run(db, ctl(id_="whatever")) == []


# --------------------------------------------------------------- FOREIGN

@pytest.mark.parametrize("attr", ['style="left: 5px"', 'class="x"', 'data-tchmi-id="b1"'])
def test_foreign_attributes_warn(db, attr):
    f = run(db, ctl(attrs=attr))
    assert "FOREIGN" in rules(f, "WARN")


def test_style_inside_html_host_content_is_fine(db):
    assert run(db, ctl(HOST, "h", inner='<p style="margin: 0">x</p>')) == []


# ------------------------------------------------------------------ BIND

@pytest.mark.parametrize("value,bad", [
    ("%s%a%/s%", False), ("%s%PLC1.MAIN.x|BindingMode=TwoWay%/s%", False), ("%f%%s%a%/s% + 1%/f%", False),
    ("%ctrl%X::Text%/ctrl% and %l%KEY%/l%", False), ("50%", False), ("100% done, 50% left", False), ("", False), ("plain", False),
    ("%s%a", True), ("a%/s%", True), ("%s%a%/ctrl%", True), ("%pp%x%/s%", True), ("%s%a%/s% %i%b", True),
])
def test_malformed_binding(value, bad):
    assert malformed_binding(value) is bad


def test_bind_rule(db):
    f = run(db, ctl(attrs='data-tchmi-text="%s%PLC1.MAIN.x"'))
    assert rules(f, "ERROR") == ["BIND"]


# ------------------------------------------------------------------ JSON

def test_invalid_json(db):
    f = run(db, ctl(inner=script("data-tchmi-text-color", "{color: red}")))
    assert rules(f, "ERROR") == ["JSON"]


def test_empty_script_block_is_not_an_error(db):
    assert run(db, ctl(inner=script("data-tchmi-text-color", "  \n "))) == []


def test_script_with_empty_target(db):
    f = run(db, ctl(inner=script("", "[]")))
    assert "JSON" in rules(f, "ERROR")


# ------------------------------------------------------------------ TYPE

def test_unknown_type_warns_and_skips_attribute_checks(db):
    f = run(db, ctl("TcHmi.Controls.Custom.Gauge", attrs='data-tchmi-anything="1"'))
    assert [(x.rule, x.level) for x in f] == [("TYPE", "WARN")]


# ------------------------------------------------------------------ ATTR

@pytest.mark.parametrize("type_,attr", [(BTN, 'data-tchmi-fill-color="x"'), (RECT, 'data-tchmi-text="x"'), (TXT, 'data-tchmi-backgroud-color="x"'),
                                        (BTN, 'data-tchmi-base-only="x"'), (BTN, 'data-tchmi-target-content="p"')])
def test_unknown_attribute_is_an_error(db, type_, attr):
    f = run(db, ctl(type_, attrs=attr))
    assert rules(f, "ERROR") == ["ATTR"]


def test_unknown_attribute_suggests_close_match(db):
    f = run(db, ctl(TXT, attrs='data-tchmi-backgroud-color="x"'))
    assert "data-tchmi-background-color" in f[0].message


def test_unknown_script_target_is_an_error(db):
    f = run(db, ctl(RECT, inner=script("data-tchmi-text-color", '{"color": "red"}')))
    assert rules(f, "ERROR") == ["ATTR"]


def test_incomplete_base_chain_downgrades_to_warn(db):
    f = run(db, ctl("TcHmi.Controls.Other.Orphan", attrs='data-tchmi-own="a" data-tchmi-left="5"'))
    assert [(x.rule, x.level) for x in f] == [("ATTR", "WARN")] and "base control is missing" in f[0].message


def test_user_control_host_parameters_are_not_checked(db):
    body = ctl(UCH, "u", attrs='data-tchmi-target-user-control="UserControls/Valve.usercontrol" data-tchmi-my-parameter="5"',
               inner=script("data-tchmi-my-object-parameter", '{"a": 1}'))
    assert run(db, body) == []


def test_designer_engineering_attributes_are_ignored(db):
    assert run(db, "", root_attrs=' data-tchmi-width="800" data-tchmi-height="480" data-tchmi-creator-viewport-width="1024" data-tchmi-creator-viewport-height="768"') == []


# ---------------------------------------------------------------- LEGACY

@pytest.mark.parametrize("stype,marker", [("TcHmiButton", "data-tchmi-button"), ("TcHmiHtmlHost", "data-tchmi-html-host"),
                                          ("TcHmiUserControl", "data-tchmi-user-control"), ("TcHmiView", "data-tchmi-view"),
                                          ("Orphan", "data-tchmi-orphan")])
def test_legacy_marker_name(stype, marker):
    assert _legacy_marker(stype) == marker


def test_legacy_marker_is_info(db):
    f = run(db, ctl(attrs="data-tchmi-button"))
    assert [(x.rule, x.level) for x in f] == [("LEGACY", "INFO")]


def test_legacy_marker_with_a_value_is_an_error(db):
    assert rules(run(db, ctl(attrs='data-tchmi-button="x"')), "ERROR") == ["ATTR"]


# ----------------------------------------------------------- VALUE / EMPTY

@pytest.mark.parametrize("attr", [
    'data-tchmi-text-font-weight="600"', 'data-tchmi-text-font-weight="bold"', 'data-tchmi-left="abc"', 'data-tchmi-left="12px"',
    'data-tchmi-left-unit="em"', 'data-tchmi-word-wrap="yes"', 'data-tchmi-word-wrap="&quot;True&quot;"', 'data-tchmi-visibility="Shown"',
    'data-tchmi-opacity="half"', 'data-tchmi-button-style="Glossy"',
])
def test_value_errors(db, attr):
    f = run(db, ctl(attrs=attr))
    assert rules(f, "ERROR") == ["VALUE"]


def test_control_specific_enum_from_control_schema(db):
    assert run(db, ctl(attrs='data-tchmi-button-style="Raised"')) == []


@pytest.mark.parametrize("attr", ['data-tchmi-left=""', 'data-tchmi-word-wrap=""', 'data-tchmi-visibility=""'])
def test_empty_value_is_a_warning_not_an_error(db, attr):
    f = run(db, ctl(attrs=attr))
    assert [(x.rule, x.level) for x in f] == [("EMPTY", "WARN")]


# ---------------------------------------------------------------- NOBIND

def test_binding_on_non_bindable_attribute(db):
    f = run(db, ctl(attrs='data-tchmi-zindex="%s%PLC1.MAIN.n%/s%"'))
    assert [(x.rule, x.level) for x in f] == [("NOBIND", "WARN")]


# ----------------------------------------------------------------- SHAPE

@pytest.mark.parametrize("target,payload", [
    ("data-tchmi-text-color", '"red"'), ("data-tchmi-text-color", '{"color": 5}'), ("data-tchmi-box-shadow", '{"color": {"color": "black"}}'),
    ("data-tchmi-box-shadow", '[{"blur": -2}]'), ("data-tchmi-class-names", '[1, 2]'), ("data-tchmi-border-radius", '{"topLeftUnit": "em"}'),
    ("data-tchmi-background-color", '{"angle": "x", "stopPoints": []}'),
])
def test_shape_warnings(db, target, payload):
    f = run(db, ctl(inner=script(target, payload)))
    assert [(x.rule, x.level) for x in f] == [("SHAPE", "WARN")]


# ------------------------------------------------------- TRIGGER / EVENT

@pytest.mark.parametrize("payload", ['{"event": "b1.onPressed"}', '["x"]', '[{"actions": []}]', '[{"event": "b1.onPressed", "actions": {}}]',
                                     '[{"event": "b1.onPressed", "actions": ["x"]}]', '[{"event": "b1.onPressed", "actions": [{"noType": 1}]}]'])
def test_trigger_structure(db, payload):
    f = run(db, ctl(inner=script("data-tchmi-trigger", payload)))
    assert "TRIGGER" in rules(f, "WARN")


@pytest.mark.parametrize("event,warn", [
    ("b1.onPressed", False), ("b1.onStateChanged", False), ("b1.onNope", True), ("b1.onBaseOnly", True),
    ("%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onPressed", False), ("%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onNope", True),
    ("other.onNope", False), ("%s%PLC1.MAIN.bFlag%/s%", False), ("%ctx%owner::RenderedWidth%/ctx%", False),
])
def test_event_must_exist_on_the_control(db, event, warn):
    f = run(db, ctl(inner=script("data-tchmi-trigger", '[{"event": "%s", "actions": []}]' % event)))
    assert ("EVENT" in rules(f)) is warn


# ------------------------------------------------------------------ SIZE

@pytest.mark.parametrize("root_attrs,expect", [
    (' data-tchmi-width="800" data-tchmi-height="480"', []),
    (' data-tchmi-width="640" data-tchmi-height="480"', [("SIZE", "WARN")]),
    (' data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="480"', []),
    ('', [("SIZE", "INFO")]),
])
def test_size_check(db, root_attrs, expect):
    f = run(db, "", root_attrs=root_attrs, expected_size=(800, 480))
    assert [(x.rule, x.level) for x in f] == expect


def test_size_check_only_applies_to_content(db):
    assert run(db, "", suffix=".view", root_type=f"{SYS}.TcHmiView", root_attrs=' data-tchmi-width="1" data-tchmi-height="1"', expected_size=(800, 480)) == []


# -------------------------------------------------------------- NOSCHEMA

def test_without_schema_only_structural_rules_run():
    f = run(None, ctl(attrs='data-tchmi-nonsense="1" style="x"') + f'<div data-tchmi-type="{BTN}"></div>')
    assert rules(f) == ["FOREIGN", "ID", "NOSCHEMA"]


# ----------------------------------------------------------------- misc

def test_finding_text_and_dict():
    f = Finding("ERROR", "ATTR", "A.content", 3, "b1", "msg")
    assert f.text() == "ERROR A.content:3: [ATTR] b1: msg" and f.dict()["rule"] == "ATTR"


def test_findings_carry_file_line_and_control(db):
    f = run(db, "\n\n" + ctl(attrs='data-tchmi-left="abc"'))[0]
    assert (f.file, f.line, f.control) == ("Page.content", 4, "b1")


def test_lint_file_and_collect_files(db, tmp_path):
    proj = tmp_path / "proj"
    (proj / "Pages").mkdir(parents=True)
    (proj / "Server").mkdir()
    (proj / "bin").mkdir()
    (proj / "Pages" / "A.content").write_text(page_src(ctl(attrs='data-tchmi-left="abc"')), encoding="utf-8")
    (proj / "Desktop.view").write_text(page_src("", root_type=f"{SYS}.TcHmiView", root_id="Desktop"), encoding="utf-8")
    (proj / "Server" / "Hidden.content").write_text("x", encoding="utf-8")
    (proj / "bin" / "Built.content").write_text("x", encoding="utf-8")
    (proj / "notes.txt").write_text("x", encoding="utf-8")
    files = collect_files([proj])
    assert [f.name for f in files] == ["Desktop.view", "A.content"]
    assert collect_files([proj / "Pages" / "A.content"]) == [proj / "Pages" / "A.content"]
    assert rules(lint_file(proj / "Pages" / "A.content", db, {}), "ERROR") == ["VALUE"]


@pytest.mark.parametrize("path", golden_files(), ids=lambda p: p.name)
def test_beckhoff_samples_pass_structural_rules(path):
    f = lint_file(path, None, {})
    assert [x for x in f if x.level == "ERROR"] == []
