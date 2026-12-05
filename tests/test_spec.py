"""spec.py: page -> spec, rebuild check, id renaming."""
import pytest

from conftest import BTN, CONTENT, SYS, TXT, golden_files, page_src
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.build import build
from twincat_visu_mcp.te2000.spec import canonical, control_to_spec, page_to_spec, prefix_ids, rebuild_check, spec_ids

COLOR = '<script data-tchmi-target-attribute="data-tchmi-text-color" type="application/json">\n{"color": "#fff"}\n</script>'


def to_spec(body, db, name="Page.content", **kw):
    return page_to_spec(pg.parse_text(page_src(body, **kw), name), db)


def blocking(result):
    return [x["what"] for x in result["losses"] if x["blocking"]]


# ---------------------------------------------------------------------------------------------- page_to_spec

def test_plain_page(db):
    r = to_spec(f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-left="10" data-tchmi-text="Go">\n{COLOR}\n</div>', db)
    assert r["losses"] == []
    assert r["spec"] == {"file_name": "Page.content", "root": {"id": "Page", "props": {"data-tchmi-width": "800", "data-tchmi-height": "480"}},
                         "controls": [{"type": "TcHmiButton", "id": "b1", "props": {"data-tchmi-left": "10", "data-tchmi-text": "Go",
                                                                                    "data-tchmi-text-color": {"color": "#fff"}}}]}


def test_values_are_kept_as_text(db):
    r = to_spec(f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-word-wrap="True" data-tchmi-left="10.50" data-tchmi-text="%s%PLC1.MAIN.s%/s%"></div>', db)
    assert r["spec"]["controls"][0]["props"] == {"data-tchmi-word-wrap": "True", "data-tchmi-left": "10.50", "data-tchmi-text": "%s%PLC1.MAIN.s%/s%"}


def test_children_and_html(db):
    body = (f'<div id="c1" data-tchmi-type="{SYS}.TcHmiContainer">\n<div id="t1" data-tchmi-type="{TXT}"></div>\n'
            f'<div id="h1" data-tchmi-type="{SYS}.TcHmiHtmlHost">\n<p>Hello <b>you</b></p>\n</div>\n</div>')
    r = to_spec(body, db)
    c = r["spec"]["controls"][0]
    assert c["type"] == "TcHmiContainer" and [k["id"] for k in c["children"]] == ["t1", "h1"]
    assert c["children"][1]["html"] == "<p>Hello <b>you</b></p>" and "props" not in c["children"][0]
    assert r["losses"] == []


def test_file_name_can_be_given(db):
    r = page_to_spec(pg.parse_text(page_src(""), "Old.content"), db, "New.content")
    assert r["spec"]["file_name"] == "New.content" and r["spec"]["root"]["id"] == "Page"


def test_without_schema_nothing_is_judged_unknown():
    r = page_to_spec(pg.parse_text(page_src('<div id="x" data-tchmi-type="Some.Custom.Thing" data-tchmi-whatever="1"></div>'), "Page.content"), None)
    assert r["losses"] == [] and r["spec"]["controls"][0] == {"type": "Some.Custom.Thing", "id": "x", "props": {"data-tchmi-whatever": "1"}}


@pytest.mark.parametrize("body,message,is_blocking", [
    ('<div id="x" data-tchmi-type="No.Such.Control"></div>', "not in the ingested schema", True),
    (f'<div data-tchmi-type="{BTN}"></div>', "has no id", True),
    (f'<div id="a.b" data-tchmi-type="{BTN}"></div>', "characters the builder does not accept", True),
    (f'<div id="1st" data-tchmi-type="{BTN}"></div>', "characters the builder does not accept", True),
    (f'<div id="b" data-tchmi-type="{BTN}" style="color: red"></div>', "is not a TE2000 attribute", True),
    (f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-nope="1"></div>', "is not an attribute of TcHmiButton", True),
    (f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-button=""></div>', "is not an attribute of TcHmiButton", False),
    (f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-left=""></div>', "is empty", False),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<script data-tchmi-target-attribute="data-tchmi-text-color" type="application/json">\n\n</script>\n</div>',
     "empty script block", False),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<script data-tchmi-target-attribute="data-tchmi-text-color" type="application/json">\n{{broken\n</script>\n</div>',
     "not valid JSON", True),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<script data-tchmi-target-attribute="data-tchmi-nope" type="application/json">\n{{}}\n</script>\n</div>',
     "is not an attribute of TcHmiButton", True),
    (f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-text-color="x">\n{COLOR}\n</div>', "as attribute and as script block", True),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<script data-tchmi-target-attribute="data-tchmi-text" type="application/json">\n"hello"\n</script>\n</div>',
     "holds a plain value", False),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<span>stray</span>\n</div>', "free HTML", True),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<!-- note -->\n</div>', "free HTML / comment", False),
    (f'<div id="b" data-tchmi-type="{BTN}">\n<div id="k" data-tchmi-type="{TXT}"></div>\n</div>', "is not a container", True),
])
def test_losses(db, body, message, is_blocking):
    r = to_spec(body, db)
    hit = [x for x in r["losses"] if message in x["what"]]
    assert hit, r["losses"]
    assert hit[0]["blocking"] is is_blocking


def test_designer_attributes_on_the_root_are_a_harmless_loss(db):
    r = to_spec("", db, root_attrs=' data-tchmi-width="800" data-tchmi-creator-viewport-width="1920"')
    assert blocking(r) == [] and r["losses"][0]["attribute"] == "data-tchmi-creator-viewport-width"
    assert "data-tchmi-creator-viewport-width" not in r["spec"]["root"]["props"]


def test_user_control_host_keeps_unknown_parameters(db):
    body = (f'<div id="h" data-tchmi-type="{SYS}.TcHmiUserControlHost" data-tchmi-target-user-control="UC/V.usercontrol" data-tchmi-title="V1">\n'
            '<script data-tchmi-target-attribute="data-tchmi-colour" type="application/json">\n{"color": "#fff"}\n</script>\n</div>')
    r = to_spec(body, db)
    assert r["losses"] == []
    assert r["spec"]["controls"][0]["props"] == {"data-tchmi-target-user-control": "UC/V.usercontrol", "data-tchmi-title": "V1",
                                                 "data-tchmi-colour": {"color": "#fff"}}


@pytest.mark.parametrize("name,message", [("Page.partial", "not '.partial'"), ("My Page.content", "file name 'My Page.content'"),
                                          ("Page.v2.content", "file name 'Page.v2.content'")])
def test_file_names_the_builder_does_not_take(db, name, message):
    r = page_to_spec(pg.parse_text(page_src(""), name), db)
    assert any(message in w for w in blocking(r))


def test_wrong_root_type_and_extra_roots(db):
    r = page_to_spec(pg.parse_text(page_src("", root_type=f"{SYS}.TcHmiView") + f'\n<div id="second" data-tchmi-type="{BTN}"></div>', "Page.content"), db)
    assert any("root is" in w for w in blocking(r)) and any("beside the root control" in w for w in blocking(r))


def test_empty_file(db):
    r = page_to_spec(pg.parse_text("", "Page.content"), db)
    assert any("no control found" in w for w in blocking(r)) and r["spec"]["controls"] == []


def test_control_to_spec_of_one_control(db):
    p = pg.parse_text(page_src(f'<div id="c1" data-tchmi-type="{SYS}.TcHmiContainer">\n<div id="t1" data-tchmi-type="{TXT}" data-tchmi-text="x"></div>\n</div>'))
    losses = []
    c = control_to_spec(p.root.children[0], db, losses)
    assert c == {"type": "TcHmiContainer", "id": "c1", "children": [{"type": "TcHmiTextblock", "id": "t1", "props": {"data-tchmi-text": "x"}}]}
    assert losses == []


# ------------------------------------------------------------------------------------------- rebuild_check

def test_rebuild_identical(db):
    body = (f'<div id="c1" data-tchmi-type="{SYS}.TcHmiContainer" data-tchmi-left="5">\n<div id="b1" data-tchmi-type="{BTN}" data-tchmi-text="Go">\n{COLOR}\n</div>\n'
            f'<div id="h1" data-tchmi-type="{SYS}.TcHmiHtmlHost">\n<p>x</p>\n</div>\n</div>')
    r = rebuild_check(pg.parse_text(page_src(body), "Page.content"), db)
    assert r["rebuild"] == {"status": "identical", "differences": []}


def test_rebuild_ignores_harmless_losses_and_script_position(db):
    body = (f'<div id="c1" data-tchmi-type="{SYS}.TcHmiContainer">\n<div id="b1" data-tchmi-type="{BTN}" data-tchmi-button="" data-tchmi-left=""></div>\n'
            '<script data-tchmi-target-attribute="data-tchmi-background-color" type="application/json">\n{"color": "#000"}\n</script>\n'
            '<script data-tchmi-target-attribute="data-tchmi-box-shadow" type="application/json">\n\n</script>\n</div>')
    r = rebuild_check(pg.parse_text(page_src(body, root_attrs=' data-tchmi-creator-x="1"'), "Page.content"), db)
    assert r["rebuild"]["status"] == "identical", r["rebuild"]
    assert len(r["losses"]) == 4 and not blocking(r)


def test_rebuild_blocked(db):
    r = rebuild_check(pg.parse_text(page_src('<div id="x" data-tchmi-type="No.Such.Control"></div>'), "Page.content"), db)
    assert r["rebuild"]["status"] == "blocked" and "not in the ingested schema" in r["rebuild"]["differences"][0]


def test_rebuild_rejected(db):
    r = rebuild_check(pg.parse_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-left="wide"></div>'), "Page.content"), db)
    assert r["rebuild"]["status"] == "rejected" and "does not fit" in r["rebuild"]["differences"][0]


def test_rebuild_differs_when_a_plain_value_sat_in_a_script_block(db):
    body = f'<div id="b" data-tchmi-type="{BTN}">\n<script data-tchmi-target-attribute="data-tchmi-text" type="application/json">\n"hello"\n</script>\n</div>'
    r = rebuild_check(pg.parse_text(page_src(body), "Page.content"), db)
    assert r["rebuild"]["status"] == "differs"
    assert any("data-tchmi-text" in d for d in r["rebuild"]["differences"])


@pytest.mark.parametrize("path", golden_files(), ids=lambda p: p.name[:40])
def test_rebuild_of_beckhoff_pages_never_differs(db, path):
    """With the small synthetic schema most Beckhoff pages are 'blocked' (controls it does not know); none may
    come out as 'differs'. The real packages are used in test_real_packages.py."""
    r = rebuild_check(pg.parse_file(path), db)
    assert r["rebuild"]["status"] in ("identical", "blocked", "rejected"), r["rebuild"]


def test_canonical_ignores_where_scripts_stand(db):
    a = pg.parse_text(page_src(f'{COLOR}\n<div id="k" data-tchmi-type="{TXT}"></div>', root_type=BTN))
    b = pg.parse_text(page_src(f'<div id="k" data-tchmi-type="{TXT}"></div>\n{COLOR}', root_type=BTN))
    assert canonical(a) == canonical(b) and pg.semantic(a) != pg.semantic(b)


def test_canonical_keeps_child_order_and_ignores_on_request(db):
    a = pg.parse_text(page_src(f'<div id="k1" data-tchmi-type="{TXT}" data-tchmi-x="1"></div>\n<div id="k2" data-tchmi-type="{TXT}"></div>'))
    b = pg.parse_text(page_src(f'<div id="k2" data-tchmi-type="{TXT}"></div>\n<div id="k1" data-tchmi-type="{TXT}"></div>'))
    assert canonical(a) != canonical(b)
    assert "data-tchmi-x" not in canonical(a, {("k1", "data-tchmi-x")})[0]["children"][0]["attrs"]


# ---------------------------------------------------------------------------------------------- prefix_ids

SPEC = {"file_name": "Old.content", "root": {"id": "Old", "props": {"data-tchmi-width": "800"}}, "controls": [
    {"type": "TcHmiButton", "id": "Start", "props": {
        "data-tchmi-text": "%ctrl%Info::Text%/ctrl%",
        "data-tchmi-trigger": [{"event": "Start.onPressed", "actions": [
            {"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%Info::Text|BindingMode=OneWay%/ctrl%", "value": {"value": "Start"}},
            {"objectType": "JavaScript", "sourceLines": ["TcHmi.Controls.get('Info').setText('x');"]}]}]}},
    {"type": "TcHmiContainer", "id": "Box", "children": [{"type": "TcHmiTextblock", "id": "Info", "props": {"data-tchmi-text": "Info"}}]},
    {"type": "TcHmiHtmlHost", "id": "Note", "html": "<p>See Info</p>"}]}


def test_prefix_renames_every_id_below_the_root():
    r = prefix_ids(SPEC, "alm")
    assert spec_ids(r["spec"]) == ["alm_Start", "alm_Box", "alm_Info", "alm_Note"]
    assert r["renamed"] == {"Start": "alm_Start", "Box": "alm_Box", "Info": "alm_Info", "Note": "alm_Note"}
    assert r["spec"]["root"]["id"] == "Old"


def test_prefix_rewrites_control_bindings_and_events():
    s = prefix_ids(SPEC, "alm")["spec"]["controls"][0]["props"]
    assert s["data-tchmi-text"] == "%ctrl%alm_Info::Text%/ctrl%"
    trig = s["data-tchmi-trigger"][0]
    assert trig["event"] == "alm_Start.onPressed"
    assert trig["actions"][0]["symbolExpression"] == "%ctrl%alm_Info::Text|BindingMode=OneWay%/ctrl%"


def test_prefix_leaves_plain_text_alone_and_lists_it_for_a_look():
    r = prefix_ids(SPEC, "alm")
    s = r["spec"]
    assert s["controls"][0]["props"]["data-tchmi-trigger"][0]["actions"][0]["value"] == {"value": "Start"}
    assert s["controls"][1]["children"][0]["props"]["data-tchmi-text"] == "Info"
    assert s["controls"][0]["props"]["data-tchmi-trigger"][0]["actions"][1]["sourceLines"] == ["TcHmi.Controls.get('Info').setText('x');"]
    where = {(c["control"], c["where"]) for c in r["check"]}
    assert ("Start", "data-tchmi-trigger") in where and ("Info", "data-tchmi-text") in where and ("Note", "html") in where


def test_prefix_does_not_change_the_input():
    import copy
    before = copy.deepcopy(SPEC)
    prefix_ids(SPEC, "alm")
    assert SPEC == before


def test_prefix_keep_and_already_prefixed():
    spec = {"controls": [{"type": "TcHmiButton", "id": "MainRegion"}, {"type": "TcHmiButton", "id": "alm_Done"}, {"type": "TcHmiButton", "id": "New"}]}
    r = prefix_ids(spec, "alm", keep=("MainRegion",))
    assert spec_ids(r["spec"]) == ["MainRegion", "alm_Done", "alm_New"] and r["renamed"] == {"New": "alm_New"}


def test_prefix_cleans_ids_the_builder_does_not_accept():
    spec = {"controls": [{"type": "TcHmiButton", "id": "a.b", "props": {"data-tchmi-text": "%ctrl%c/d::Text%/ctrl%"}}, {"type": "TcHmiTextblock", "id": "c/d"}]}
    r = prefix_ids(spec, "p")
    assert spec_ids(r["spec"]) == ["p_a_b", "p_c_d"]
    assert r["spec"]["controls"][0]["props"]["data-tchmi-text"] == "%ctrl%p_c_d::Text%/ctrl%"


def test_prefix_longer_id_wins_over_its_own_start():
    spec = {"controls": [{"type": "TcHmiButton", "id": "Btn", "props": {"data-tchmi-text": "%ctrl%Btn2::Text%/ctrl% %ctrl%Btn::Text%/ctrl%"}},
                         {"type": "TcHmiButton", "id": "Btn2"}]}
    s = prefix_ids(spec, "x")["spec"]
    assert s["controls"][0]["props"]["data-tchmi-text"] == "%ctrl%x_Btn2::Text%/ctrl% %ctrl%x_Btn::Text%/ctrl%"


def test_prefix_can_rename_the_root():
    r = prefix_ids(SPEC, "alm", root_id="Alarms")
    assert r["spec"]["root"]["id"] == "Alarms" and r["renamed"]["Old"] == "Alarms"


def test_prefix_event_of_another_control_and_context_event():
    spec = {"controls": [{"type": "TcHmiButton", "id": "A", "props": {"data-tchmi-trigger": [
        {"event": "B.onPressed", "actions": []}, {"event": "%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onPressed", "actions": []},
        {"event": "%s%PLC1.MAIN.A%/s%", "actions": []}]}}, {"type": "TcHmiButton", "id": "B"}]}
    r = prefix_ids(spec, "p")
    events = [t["event"] for t in r["spec"]["controls"][0]["props"]["data-tchmi-trigger"]]
    assert events == ["p_B.onPressed", "%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onPressed", "%s%PLC1.MAIN.A%/s%"]
    assert [c["text"] for c in r["check"]] == ["%s%PLC1.MAIN.A%/s%"]


@pytest.mark.parametrize("prefix", ["", "1a", "a_b", "a-b", "a b", None])
def test_prefix_must_be_letters_and_digits(prefix):
    with pytest.raises(ValueError):
        prefix_ids(SPEC, prefix)


def test_prefix_with_nothing_to_rename():
    r = prefix_ids({"controls": []}, "p")
    assert r == {"spec": {"controls": []}, "renamed": {}, "check": []}


def test_a_prefixed_real_page_builds_again(db):
    body = (f'<div id="Go" data-tchmi-type="{BTN}" data-tchmi-text="%ctrl%Info::Text%/ctrl%"></div>\n'
            f'<div id="Info" data-tchmi-type="{TXT}" data-tchmi-text="hello"></div>')
    spec = to_spec(body, db)["spec"]
    renamed = prefix_ids(spec, "pg", root_id="Copy")["spec"]
    renamed["file_name"] = "Copy.content"
    res = build(renamed, db, known_ids={"Go", "Info", "Page"})
    assert res["errors"] == [] and 'data-tchmi-text="%ctrl%pg_Info::Text%/ctrl%"' in res["text"]
    assert f'<div id="Copy" data-tchmi-type="{CONTENT}"' in res["text"]
