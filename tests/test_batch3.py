"""Adversarial review 2026-12-06, batch 3: design-check precision, the output budget, what the tools say about
themselves, pattern saving, TF1800 probe checks, and fixtures with the shapes Beckhoff's packages really have.

The design rules were measured on 2,533 Designer-written pages before and after (reviews/2026-12-06-adversarial/
README.md). The tests use the synthetic schema of conftest.py.

Version history
  1.0  2026-12-06  First version.
"""
import json

import pytest

from conftest import BK, BTN, FW, GEN, RECT, SYS, TXT, _write, attr, desc, page_src
from test_tf1800 import element, member, visu
from twincat_visu_mcp import server
from twincat_visu_mcp.te2000 import build as builder
from twincat_visu_mcp.te2000 import design as d
from twincat_visu_mcp.te2000 import engine, schema
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000 import patterns as pt
from twincat_visu_mcp.te2000.schema import SchemaDB
from twincat_visu_mcp.tf1800 import members as M
from twincat_visu_mcp.tf1800 import tcvis

CONTAINER = f"{SYS}.TcHmiContainer"
GRID = f"{SYS}.TcHmiGrid"


def ctl(cid, ctype=BTN, attrs="", inner=""):
    return f'<div id="{cid}" data-tchmi-type="{ctype}" {attrs}>\n{inner}\n</div>'


def box(x, y, w, h):
    return f'data-tchmi-left="{x}" data-tchmi-top="{y}" data-tchmi-width="{w}" data-tchmi-height="{h}"'


def color(target, c):
    return f'<script data-tchmi-target-attribute="data-tchmi-{target}" type="application/json">\n{json.dumps({"color": c})}\n</script>'


def check(body, profile="balanced", root_inner="", root_attrs=' data-tchmi-width="800" data-tchmi-height="480"'):
    return d.check_page(pg.parse_text(page_src(root_inner + body, root_attrs=root_attrs), "Page.content"), d.load_profile(profile))


def rules(result, rule):
    return [(f.control, f.message) for f in result["findings"] if f.rule == rule]


# ---------------------------------------------------------------------------------------- design: OVERLAP

def pair(first="", second=""):
    return ctl("a", attrs=box(0, 0, 100, 50) + first) + ctl("b", attrs=box(10, 0, 100, 50) + second)


@pytest.mark.parametrize("first,second,reported", [
    (' data-tchmi-visibility="Visible"', ' data-tchmi-visibility="Visible"', True),      # 1.1 skipped every control that had the attribute
    (' data-tchmi-visibility="%s%PLC1.v%/s%"', "", True),                              # bound: shown in some state
    (' data-tchmi-visibility="Collapsed"', "", False),
    ("", ' data-tchmi-visibility="Hidden"', False),
    ("", "", True),
])
def test_overlap_skips_only_controls_hidden_by_a_fixed_value(first, second, reported):
    assert bool(rules(check(pair(first, second)), "OVERLAP")) is reported


# ------------------------------------------------------------------------------------------ design: TOUCH

def test_touch_gives_one_line_per_type_and_size():
    body = "".join(ctl(f"c{i}", attrs=box(0, i * 60, 100, 26)) for i in range(8)) + ctl("d", attrs=box(300, 0, 80, 30)) + ctl("ok", attrs=box(300, 100, 80, 60))
    r = check(body)
    assert rules(r, "TOUCH") == [("c0", "8 TcHmiButton are 100 x 26 px; the minimum target is 40 px (c0, c1, c2, c3, c4, c5 and 2 more)"),
                                 ("d", "TcHmiButton is 80 x 30 px; the minimum target is 40 px")]
    assert {k: r["coverage"][k] for k in ("operable", "touch_checked", "touch_too_small", "not_operable_now")} == {
        "operable": 10, "touch_checked": 10, "touch_too_small": 9, "not_operable_now": 0}


def test_touch_names_both_controls_of_a_pair():
    assert rules(check(ctl("a", attrs=box(0, 0, 100, 26)) + ctl("b", attrs=box(0, 60, 100, 26))), "TOUCH") == [
        ("a", "2 TcHmiButton are 100 x 26 px; the minimum target is 40 px (a, b)")]


def test_touch_leaves_out_controls_nobody_can_press():
    body = (ctl("h", attrs=box(0, 0, 100, 26) + ' data-tchmi-visibility="Collapsed"')
            + ctl("dis", attrs=box(0, 60, 100, 26) + ' data-tchmi-is-enabled="False"')
            + ctl("bound", attrs=box(0, 120, 100, 26) + ' data-tchmi-is-enabled="%s%x%/s%" data-tchmi-visibility="%s%y%/s%"')
            + ctl("grp", CONTAINER, box(0, 200, 300, 100) + ' data-tchmi-visibility="Hidden"', ctl("inside", attrs=box(0, 0, 100, 26)))
            + ctl("grp2", CONTAINER, box(0, 320, 300, 100) + ' data-tchmi-is-enabled="false"', ctl("inside2", attrs=box(0, 0, 100, 26))))
    r = check(body)
    assert rules(r, "TOUCH") == [("bound", "TcHmiButton is 100 x 26 px; the minimum target is 40 px")]
    assert {k: r["coverage"][k] for k in ("operable", "touch_checked", "touch_too_small", "not_operable_now")} == {
        "operable": 1, "touch_checked": 1, "touch_too_small": 1, "not_operable_now": 4}


# --------------------------------------------------------------------------------------- design: CONTRAST

DARK_PAGE = color("background-color", "rgba(20, 20, 20, 1)")
TEXT_BOX = box(120, 120, 100, 30)


def light_text(geometry=TEXT_BOX):
    return ctl("t", TXT, geometry, color("text-color", "rgba(240, 240, 240, 1)"))


def card(ctype=RECT, target="fill-color", col="#FFFFFF", geometry=box(100, 100, 300, 200), extra=""):
    return ctl("card", ctype, geometry + extra, color(target, col) if col else "")


def contrast(body):
    r = check(body, "strict", root_inner=DARK_PAGE)
    return [m[:26] for _, m in rules(r, "CONTRAST")], r["coverage"]["contrast_checked"], r["coverage"]["contrast_unknown_background"]


LOW = (["text contrast is 1.14:1; t"], 1, 0)        # light text on the white card
FINE = ([], 1, 0)                                   # light text on the dark page
UNKNOWN = ([], 0, 1)


@pytest.mark.parametrize("body,result", [
    (light_text(), FINE),
    (card() + light_text(), LOW),                                                    # 1.1: FINE, measured against the dark page
    (card(CONTAINER, "background-color") + light_text(), LOW),
    (ctl("grp", CONTAINER, box(50, 50, 500, 400), card(geometry=box(10, 10, 400, 300))) + light_text(), LOW),      # card inside another container
    (ctl("card", RECT, box(100, 100, 300, 200), color("background-color", "#000000") + color("fill-color", "#FFFFFF")) + light_text(), LOW),   # the fill lies over the background
    (light_text() + card(), FINE),                                                   # the card is painted after the text: not under it
    (card() + light_text(box(50, 120, 100, 30)), FINE),                              # only half on the card: containment is the rule
    (card(extra=' data-tchmi-visibility="Collapsed"') + light_text(), FINE),
    (card(col=None) + light_text(), FINE),                                           # a shape without a fill is see-through
    (card() + light_text(""), FINE),                                                 # no box for the text: only the ancestors are known
    (card(extra=' data-tchmi-zindex="5"') + light_text(), UNKNOWN),                  # z-index: not the document order
    (ctl("card", RECT, box(100, 100, 300, 200) + ' data-tchmi-fill-color="%s%PLC1.c%/s%"') + light_text(), UNKNOWN),
    (ctl("card", BTN, box(100, 100, 300, 200)) + light_text(), UNKNOWN),             # a themed control under the text
])
def test_contrast_uses_what_lies_under_the_text(body, result):
    assert contrast(body) == result


def test_contrast_blends_a_half_transparent_card_with_the_page():
    found, checked, unknown = contrast(card(col="rgba(255, 255, 255, 0.5)") + light_text())
    assert found == ["text contrast is 3.05:1; t"] and (checked, unknown) == (1, 0)


def test_absolute_boxes():
    page = pg.parse_text(page_src(ctl("outer", CONTAINER, box(100, 100, 400, 200), ctl("inner", attrs=box(10, 20, 30, 40)))
                                  + ctl("pct", attrs='data-tchmi-left="10" data-tchmi-left-unit="%" data-tchmi-top="0" data-tchmi-width="50" data-tchmi-height="20"'),
                                  root_attrs=""), "P.content")
    boxes = d.absolute_boxes(page, d.layout(page))
    assert {c.id: boxes[id(c)] for c in page.controls()} == {"Page": None, "outer": (100.0, 100.0, 400.0, 200.0),
                                                              "inner": (110.0, 120.0, 30.0, 40.0), "pct": None}
    page = pg.parse_text(page_src(ctl("grid", GRID, box(0, 0, 400, 200), ctl("cell", attrs=box(0, 0, 10, 10)))), "P.content")
    boxes = d.absolute_boxes(page, d.layout(page))
    assert {c.id: boxes[id(c)] for c in page.controls()} == {"Page": (0.0, 0.0, 800.0, 480.0), "grid": (0.0, 0.0, 400.0, 200.0), "cell": None}


def test_see_through_controls_are_the_ones_whose_style_says_so():
    """fill: transparent in Style.css of TcHmiRectangle, TcHmiEllipse and TcHmiPolygon (Controls 14.4.64)."""
    assert {"TcHmiRectangle", "TcHmiEllipse", "TcHmiPolygon", "TcHmiContainer", "TcHmiTextblock"} <= d.SEE_THROUGH
    assert "TcHmiButton" not in d.SEE_THROUGH and "TcHmiImage" not in d.SEE_THROUGH


# ------------------------------------------------------------------------------------ server: output budget

def test_small_results_pass_unchanged():
    assert server._fit_json({"a": 1}, 100) == '{\n  "a": 1\n}'
    assert server._fit_markdown("abc", 100) == "abc"


def test_json_over_the_budget_is_shortened_at_its_largest_list_and_says_so():
    data = {"count": 500, "small": [1, 2], "rows": [{"n": i, "text": "y" * 50} for i in range(500)]}
    text = server._fit_json(data, 5000)
    out = json.loads(text)                                         # still valid JSON: no value is cut in the middle
    assert len(text) <= 5000 and out["count"] == 500 and out["small"] == [1, 2]
    assert out["rows"] == data["rows"][:len(out["rows"])] and 10 < len(out["rows"]) < 500
    assert out["truncated"]["lists"] == {"rows": {"shown": len(out["rows"]), "total": 500}}
    assert out["truncated"]["budget_characters"] == 5000 and "Narrow the call" in out["truncated"]["hint"]
    assert len(data["rows"]) == 500                                # the caller's data is not changed


def test_json_budget_reaches_lists_inside_lists():
    data = {"files": [{"name": "A", "elements": [{"id": i, "pad": "x" * 40} for i in range(300)]}]}
    out = json.loads(server._fit_json(data, 4000))
    assert list(out["truncated"]["lists"]) == ["files[0].elements"] and out["truncated"]["lists"]["files[0].elements"]["total"] == 300
    assert out["files"][0]["name"] == "A" and 0 < len(out["files"][0]["elements"]) < 300


def test_json_budget_shortens_several_lists_when_one_is_not_enough():
    data = {"a": ["x" * 30] * 100, "b": ["y" * 30] * 100, "c": ["z" * 30] * 100}
    text = server._fit_json(data, 3000)
    out = json.loads(text)
    assert len(text) <= 3000 and len(out["truncated"]["lists"]) >= 2
    assert all(v["total"] == 100 and v["shown"] == len(out[k]) for k, v in out["truncated"]["lists"].items())


def test_json_that_is_not_an_object_is_wrapped():
    out = json.loads(server._fit_json([{"n": i, "t": "y" * 50} for i in range(500)], 3000))
    assert out["truncated"]["lists"]["result"]["total"] == 500 and len(out["result"]) == out["truncated"]["lists"]["result"]["shown"]


def test_json_without_a_list_to_shorten_says_that_it_does_not_fit():
    out = json.loads(server._fit_json({"a": "x" * 100000}, 1000))
    assert set(out) == {"truncated"} and out["truncated"]["size_characters"] > 100000 and "does not fit" in out["truncated"]["hint"]


def test_markdown_over_the_budget_is_cut_at_a_line_and_says_how_much_is_missing():
    md = "\n".join(f"- line {i}" for i in range(2000))
    out = server._fit_markdown(md, 3000)
    lines = out.split("\n")
    assert len(out) < 3200 and lines[0] == "- line 0" and lines[-3].startswith("- line ") and lines[-2] == ""
    kept = len(lines) - 2
    assert lines[-1].startswith(f"**Output cut at 3,000 characters: {2000 - kept} more line(s) not shown.** Narrow the call")


def test_markdown_cut_inside_a_code_block_closes_the_block():
    out = server._fit_markdown("```json\n" + "line\n" * 5000 + "```", 2000)
    assert out.count("```") == 2 and "**Output cut at 2,000 characters" in out


def test_tool_results_go_through_the_budget(monkeypatch):
    monkeypatch.setattr(server, "OUTPUT_BUDGET", 300)
    assert "**Output cut at 300 characters" in server._out({}, "markdown", "x\n" * 500)
    assert "truncated" in json.loads(server._out({"rows": list(range(500))}, "json", ""))


@pytest.mark.parametrize("offset,limit,part,more", [
    (0, 4, [0, 1, 2, 3], "6 more not shown: call again with offset=4"), (3, 4, [3, 4, 5, 6], "3 more not shown: call again with offset=7"),
    (8, 4, [8, 9], None), (0, 10, list(range(10)), None), (50, 4, [], None),
])
def test_page(offset, limit, part, more):
    assert server._page(list(range(10)), offset, limit) == (part, more)


def test_without_removes_a_key_at_every_depth_and_copies():
    node = {"a": {"propertiesMeta": [1], "b": [{"propertiesMeta": 2, "c": 3}]}, "propertiesMeta": 4, "d": "propertiesMeta"}
    assert server._without(node, "propertiesMeta") == {"a": {"b": [{"c": 3}]}, "d": "propertiesMeta"}
    assert "propertiesMeta" in node and "propertiesMeta" in node["a"]


def test_a_result_that_is_built_from_is_refused_whole_not_shortened(monkeypatch):
    """A spec with half its controls builds a different page: 168 of the 2,467 public pages give a spec above the budget."""
    assert server._out({"spec": "x" * 100}, "json", "", whole="Ask for less.") == '{\n  "spec": "' + "x" * 100 + '"\n}'
    monkeypatch.setattr(server, "OUTPUT_BUDGET", 50)
    for fmt, size in (("json", 116), ("markdown", 80)):
        with pytest.raises(ValueError) as e:
            server._out({"spec": "x" * 100}, fmt, "y" * 80, whole="Ask for less.")
        assert str(e.value) == (f"The result is {size} characters, above the output budget of 50. It is not shortened: "
                                "a shortened spec would build a different page. Ask for less.")


SMALL_PAGE = {"file_name": "Ovw.content", "root": {"props": {"width": 800, "height": 480}}, "controls": [
    {"type": "TcHmiButton", "id": "Other", "props": {"left": 0, "top": 200, "width": 100, "height": 50}}]}


def test_build_page_leaves_a_long_page_text_out_but_still_says_what_it_wrote(db, hmi, monkeypatch):
    whole = json.loads(server.te2000_build_page(server.BuildIn(project_root=str(hmi), spec=SMALL_PAGE, response_format="json")))
    assert whole["text"].startswith('<div id="Ovw"') and whole["text_left_out"] is None
    monkeypatch.setattr(server, "ECHO_LIMIT", 50)
    preview = json.loads(server.te2000_build_page(server.BuildIn(project_root=str(hmi), spec=SMALL_PAGE, response_format="json")))
    assert preview["text"] is None and preview["text_left_out"] == f"{len(whole['text'])} characters; build with write=true and read the file"
    md = server.te2000_build_page(server.BuildIn(project_root=str(hmi), spec=SMALL_PAGE, write=True))
    assert md.startswith("**Written:** `") and "Ovw.content`" in md.splitlines()[0]
    assert f"Page text left out of this answer ({len(whole['text'])} characters: read " in md and "```html" not in md
    assert (hmi / "Ovw.content").read_text(encoding="utf-8") == whole["text"]


def test_apply_bundle_leaves_long_file_texts_out(db, hmi, monkeypatch):
    bundle = {"name": "d", "files": [{"dir": "Pages", "spec": SMALL_PAGE}]}
    shown = json.loads(server.te2000_apply_bundle(server.ApplyIn(project_root=str(hmi), bundle=bundle, include_text=True, response_format="json")))
    assert "text" in shown["outputs"][0] and "text_left_out" not in shown
    monkeypatch.setattr(server, "ECHO_LIMIT", 50)
    cut = json.loads(server.te2000_apply_bundle(server.ApplyIn(project_root=str(hmi), bundle=bundle, include_text=True, response_format="json")))
    n = len(shown["outputs"][0]["text"])
    assert "text" not in cut["outputs"][0] and cut["text_left_out"] == f"{n} characters in 1 file(s): above 50; read the files after writing"
    md = server.te2000_apply_bundle(server.ApplyIn(project_root=str(hmi), bundle=bundle, include_text=True))
    assert md.splitlines()[-1] == f"File texts left out of this answer ({n} characters in 1 file(s): above 50; read the files after writing)."
    plain = json.loads(server.te2000_apply_bundle(server.ApplyIn(project_root=str(hmi), bundle=bundle, response_format="json")))
    assert "text_left_out" not in plain


# ------------------------------------------------------------------------------- builder: unprefixed ids

DESKTOP = {"file_name": "Desktop.view", "root": {"props": {"width": 800, "height": 480}}, "controls": [
    {"type": "TcHmiRegion", "id": "MainRegion", "props": {"left": 0, "top": 0, "width": 100, "height": 100}},
    {"type": "TcHmiButton", "id": "Other", "props": {"left": 0, "top": 200, "width": 100, "height": 50}}]}
HMIPROJ = '<Project>\n  <ItemGroup>\n    <Content Include="Old.content">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>\n'


@pytest.fixture
def hmi(env):
    root = env["roots"] / "Hmi"
    (root / "Properties").mkdir(parents=True)
    (root / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    (root / "Properties" / "tchmiconfig.json").write_text(json.dumps({"languages": {}}, indent=2), encoding="utf-8")
    return root


def test_builder_does_not_ask_for_a_prefix_on_ids_the_house_exempts(db):
    """The linter accepted MainRegion without a prefix, the builder noted it (review E-F7)."""
    assert [(f.rule, f.control) for f in builder.build(DESKTOP, db, prefix="dsk")["findings"]] == [("PREFIX", "MainRegion"), ("PREFIX", "Other")]
    assert [(f.rule, f.control) for f in builder.build(DESKTOP, db, prefix="dsk", unprefixed=("MainRegion",))["findings"]] == [("PREFIX", "Other")]


def test_engine_passes_the_exempt_ids_on(db, hmi):
    pl = engine.plan({"name": "u", "files": [{"dir": "", "spec": DESKTOP}]}, hmi, db, lambda fn: "dsk", None, ("MainRegion",))
    assert [(f.level, f.rule, f.control) for f in pl["findings"]] == [("INFO", "PREFIX", "Other")]


# ------------------------------------------------------------------------- engine: configuration write fails

def test_a_failing_configuration_write_rolls_everything_back(db, hmi, monkeypatch):
    """tchmiconfig.json is open in TcXaeShell: the language file already written must go again."""
    before = {p.relative_to(hmi).as_posix(): p.read_bytes() for p in hmi.rglob("*") if p.is_file()}
    pl = engine.plan({"name": "loc", "files": [], "localization": {"de": {"OPEN": "Offen"}}}, hmi, db)
    assert pl["ok"] and pl["registration"]["config"][0]["changes"] == ["languages: de -> Localization/de.localization"]
    real = engine._write_bytes

    def locked(path, data):
        if path.name == "tchmiconfig.json":
            raise PermissionError("being used by another process")
        real(path, data)
    monkeypatch.setattr(engine, "_write_bytes", locked)
    with pytest.raises(ValueError, match="Nothing kept"):
        engine.apply(pl, register=True)
    assert {p.relative_to(hmi).as_posix(): p.read_bytes() for p in hmi.rglob("*") if p.is_file()} == before


# ----------------------------------------------------------------------------------------------- patterns

SNIPPET = {"controls": [{"type": "TcHmiButton", "id": "go", "props": {"left": 0, "top": 0, "width": 100, "height": 50}}]}


def test_a_verified_user_pattern_is_not_replaced(env):
    pt.save("go-button", "Go button", "when a go button is needed", "snippet", spec=SNIPPET)
    pt.save("go-button", "Go button 2", "when a go button is needed", "snippet", spec=SNIPPET)       # not verified yet: replaced
    assert pt.find("go-button")["title"] == "Go button 2"
    pt.set_verified("go-button")
    with pytest.raises(ValueError, match="marked as verified in the Designer; it is not replaced.*pattern-unverify go-button"):
        pt.save("go-button", "By the agent", "when a go button is needed", "snippet", spec=SNIPPET)
    kept = pt.find("go-button")
    assert kept["title"] == "Go button 2" and kept["designer_verified"] is True
    pt.set_verified("go-button", False)
    assert pt.save("go-button", "Go button 3", "when a go button is needed", "snippet", spec=SNIPPET)["designer_verified"] is False


def save_pattern(**kw):
    return server.te2000_pattern_save(server.PatSaveIn(title="A bundle", use_when="when this bundle is needed", **kw))


def test_pattern_save_checks_every_section_of_a_bundle(db):
    """Review D-F10: only the files of a bundle were built; an invalid theme, code-behind and control were saved."""
    bad = {"name": "b", "files": [], "localization": {"en": {"A B": "x"}}, "code_behind": [{"file_name": "x.txt", "handlers": []}],
           "theme": {"name": "1x", "classes": {}}, "controls": [{"name": "gauge"}]}
    with pytest.raises(Exception) as e:
        save_pattern(name="bad-bundle", kind="bundle", bundle=bad)
    text = str(e.value)
    assert text.startswith("Not saved - the bundle does not build:")
    for fragment in ("localization.en: key 'A B'", "code_behind[0]: file_name must look like", "theme.name must be", "control 'gauge': name must start"):
        assert fragment in text
    assert [p["name"] for p in pt.user()] == []


def test_pattern_save_refuses_a_bundle_with_nothing_in_it(db):
    with pytest.raises(Exception, match="the bundle has nothing in it"):
        save_pattern(name="empty-bundle", kind="bundle", bundle={"name": "b", "files": []})


def test_pattern_save_takes_a_bundle_that_holds_only_sections(db):
    assert "Saved pattern **loc-bundle**" in save_pattern(name="loc-bundle", kind="bundle", bundle={"name": "b", "files": [], "localization": {"en": {"A": "x"}}})
    assert pt.find("loc-bundle")["bundle"]["localization"] == {"en": {"A": "x"}}


def test_pattern_save_reports_a_verified_pattern_as_a_tool_error(db):
    controls = SNIPPET["controls"]
    save_pattern(name="go-button", kind="snippet", controls=controls)
    pt.set_verified("go-button")
    with pytest.raises(Exception, match="it is not replaced"):
        save_pattern(name="go-button", kind="snippet", controls=controls)


# -------------------------------------------------------------------------------------- TF1800: probe checks

RECTANGLE = M.probe_sheets()["sheets"]["rectangle"]


def probe(sheet=RECTANGLE, swap=None, move=None, element_type=None):
    """A parsed probe element with every sheet value typed in; position and size sit in the members their paths
    hash to. swap=(i, j) exchanges two typed values; move=(i, id) puts value i into another member."""
    raws = [sorted(M.stored_forms(p["value"]))[0] for p in sheet["properties"]]
    if swap:
        raws[swap[0]], raws[swap[1]] = raws[swap[1]], raws[swap[0]]
    ids = [M.member_id(M.EXPECTED_PATHS[p["property"]]) if p["property"] in M.EXPECTED_PATHS else 9000 + i for i, p in enumerate(sheet["properties"])]
    if move:
        ids[move[0]] = move[1]
    return tcvis.parse_text(visu([element("GenElemInst_1", element_type or sheet["element_type"], "Probe",
                                          [member(i, r) for i, r in zip(ids, raws)])]))["elements"][0]


def refusals(el, sheet=RECTANGLE):
    return M.probe_refusals(M.match_probe(el, sheet["properties"]), el["type"], sheet)


def test_a_complete_probe_passes_and_can_be_stored_twice(env):
    el = probe()
    assert refusals(el) == []
    stored = M.learn(M.match_probe(el, RECTANGLE["properties"]), el["type"], "Probe.TcVIS (rectangle)")
    assert len(stored) == 25 and refusals(el) == []                 # the same file again agrees with what is stored


def test_every_sheet_names_the_four_position_properties():
    for name, sheet in M.probe_sheets()["sheets"].items():
        assert set(M.EXPECTED_PATHS) <= {p["property"] for p in sheet["properties"]}, name


def test_expected_paths_hash_to_the_ids_seen_in_real_files():
    assert {p: M.member_id(path) for p, path in M.EXPECTED_PATHS.items()} == {
        "Position > X": 1649127785, "Position > Y": 357335551, "Position > Width": 2422045748, "Position > Height": 2134141914}


def test_swapped_width_and_height_are_refused(env):
    assert refusals(probe(swap=(2, 3))) == [
        "'Position > Width' was found in member 2134141914, which is m_StaticPosition.iHeight; m_StaticPosition.iWidth is member 2422045748 "
        "(two values swapped, or typed into the wrong field)",
        "'Position > Height' was found in member 2422045748, which is m_StaticPosition.iWidth; m_StaticPosition.iHeight is member 2134141914 "
        "(two values swapped, or typed into the wrong field)"]


def test_a_position_value_in_an_unknown_member_is_refused(env):
    [reason] = refusals(probe(move=(0, 4242)))
    assert reason == ("'Position > X' was found in member 4242; m_StaticPosition.iX is member 1649127785 "
                      "(two values swapped, or typed into the wrong field)")


def test_an_element_of_another_type_is_refused(env):
    assert refusals(probe(element_type="VisuFbElemButton")) == ["the element is a VisuFbElemButton, the sheet is for VisuFbElemSimple"]


def test_one_matching_value_does_not_make_a_probe(env):
    """The file of review Y-F3: a real element that happens to hold 144 in its width."""
    el = tcvis.parse_text(visu([element("GenElemInst_1", "VisuFbElemSimple", "Rectangle",
                                        [member(M.member_id("m_StaticPosition.iWidth"), "144")])]))["elements"][0]
    reasons = refusals(el)
    assert reasons[0] == "position and size must all be found; not found: Position > X, Position > Y, Position > Width"
    assert reasons[1] == "only 1 of 25 typed values were found; at least half are needed"
    assert "'Position > Height' was found in member 2422045748, which is m_StaticPosition.iWidth" in reasons[2] and len(reasons) == 3


def test_a_role_already_stored_on_another_member_is_refused(env):
    el = probe()
    M.learn(M.match_probe(el, RECTANGLE["properties"]), el["type"], "first.TcVIS")
    assert refusals(probe(move=(5, 7777))) == ["'Texts > Text' is already stored on member 9005 (first.TcVIS); this file has it on 7777"]


def test_a_member_already_stored_under_another_role_is_refused(env):
    el = probe()
    M.learn(M.match_probe(el, RECTANGLE["properties"]), el["type"], "first.TcVIS")
    reasons = refusals(probe(swap=(5, 6)))                         # text and tooltip exchanged
    assert "member 9006 is already stored as 'Texts > Tooltip' (first.TcVIS); it cannot also be 'Texts > Text'" in reasons
    assert "'Texts > Text' is already stored on member 9005 (first.TcVIS); this file has it on 9006" in reasons


def test_entries_of_another_element_type_do_not_stand_in_the_way(env):
    el = probe()
    M.learn(M.match_probe(el, RECTANGLE["properties"]), "VisuFbElemButton", "button.TcVIS")
    assert refusals(probe(move=(5, 7777))) == []


def test_learn_does_not_lift_a_dictionary_path_for_a_role_it_does_not_stand_for(env):
    """m_StaticPosition.iX is a DICTIONARY entry of the packaged map. 1.0 copied its path for any role found in
    that member, which made the entry PROBE with a path: writable."""
    mid = M.member_id("m_StaticPosition.iX")
    assert M.MemberMap.load().get(mid)["evidence"] == "DICTIONARY"
    el = tcvis.parse_text(visu([element("GenElemInst_1", "VisuFbElemSimple", "R", [member(mid, "7")])]))["elements"][0]
    [stored] = M.learn(M.match_probe(el, [{"property": "Appearance > Line width", "value": 7}]), "VisuFbElemSimple", "x")
    assert "path" not in stored and not M.MemberMap.load().writable(mid, "VisuFbElemSimple")
    [stored] = M.learn(M.match_probe(el, [{"property": "Position > X", "value": 7}]), "VisuFbElemSimple", "y")
    assert stored["path"] == "m_StaticPosition.iX" and M.MemberMap.load().writable(mid, "VisuFbElemSimple")


@pytest.mark.parametrize("content,kept", [
    ([1, 2], []), ({"entries": "x"}, []), ({"other": 1}, []), ("text", []),
    ({"entries": [{"id": None, "evidence": "PROBE"}, {"id": 5, "evidence": "NOPE"}, {"id": True, "evidence": "PROBE"}, "x", {"id": 5},
                  {"id": 6, "evidence": "PROBE", "role": "r"}]}, [{"id": 6, "evidence": "PROBE", "role": "r"}]),
])
def test_a_hand_edited_user_map_does_not_stop_the_tools(env, content, kept):
    """Review Y-F4: "id": null gave a TypeError, a top-level list an AttributeError, and every TF1800 tool stopped."""
    env["data"].mkdir(parents=True, exist_ok=True)
    M.user_map_path().write_text(json.dumps(content), encoding="utf-8")
    assert M.user_entries() == kept
    assert len(M.MemberMap.load().entries) > 100                    # the packaged map still loads


def test_the_header_no_longer_claims_that_every_name_hashes():
    assert "It is NOT every name" in M.__doc__ and "every top\n  level name there hashes" not in M.__doc__


# ---------------------------------------------------------------------- fixtures with real shapes (review D)

@pytest.fixture
def real_shapes(env, mini_packages):
    """The mini schema plus the shapes that only Beckhoff's real packages had until now: a value type that is an
    allOf of a framework class reference and a sub-type (TcHmiButton.StateSymbol), an alias that is only a $ref,
    and a framework Description.json that lists its own events."""
    fw = mini_packages / "Beckhoff.TwinCAT.HMI.Framework.14.0.0" / "runtimes" / "native1.12-tchmi"
    types = json.loads((fw / "Schema" / "Types.Schema.json").read_text(encoding="utf-8"))
    types["definitions"]["Symbol"] = {"title": "Symbol", "type": "object", "frameworkInstanceOf": "TcHmi.Symbol"}
    _write(fw / "Schema" / "Types.Schema.json", types)
    _write(fw / "Description.json", {"$schema": "Schema/FrameworkDescription.Schema.json", "version": {"full": "14.0.0.0"},
                                     "events": [{"name": "onInitialized"}, {"name": "onLocaleChanged"}, {"name": "onThemeDataChanged"}]})
    ct = mini_packages / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi" / "TcHmiSwitch"
    _write(ct / "Description.json", desc("TcHmiSwitch", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[
        attr("data-tchmi-state-symbol", FW + "TcHmi.Controls.Beckhoff.TcHmiSwitch.StateSymbol")]))
    _write(ct / "Schema" / "Types.Schema.json", {"definitions": {
        "TcHmi.Controls.Beckhoff.TcHmiSwitch.StateSymbol": {"title": "StateSymbol", "allOf": [
            {"$ref": "tchmi:framework#/definitions/Symbol"}, {"frameworkSymbolSubType": {"$ref": "tchmi:general#/definitions/Boolean"}}]},
        "TcHmiSwitchStateSymbol": {"$ref": "tchmi:framework#/definitions/TcHmi.Controls.Beckhoff.TcHmiSwitch.StateSymbol"}}})
    return SchemaDB(schema.ingest([mini_packages]))


SYMBOL = FW + "TcHmi.Controls.Beckhoff.TcHmiSwitch.StateSymbol"


def test_symbol_type_behaves_as_it_does_with_the_real_packages(real_shapes):
    """Values and results are the ones the real TcHmiButton.StateSymbol gives (Controls 14.4.64)."""
    assert real_shapes.kinds(SYMBOL) == {"any"} and not real_shapes.is_complex(SYMBOL)
    assert real_shapes.check_literal("%s%PLC1.MAIN.b%/s%", SYMBOL) == []
    assert real_shapes.check_literal("PLC1.MAIN.b", SYMBOL) == ["$: expected object, got string"]
    assert real_shapes.check_literal("5", SYMBOL) == ["$: expected object, got number"]
    s = real_shapes.type_schema(SYMBOL)[0]
    assert real_shapes.validate({"x": 1}, s) == [] and real_shapes.validate(None, s) == [] and real_shapes.validate(True, s) == ["$: expected object, got boolean"]
    alias = real_shapes.type_schema(FW + "TcHmiSwitchStateSymbol")[0]
    assert real_shapes.validate(5, alias) == ["$: expected object, got number"]


def test_builder_writes_a_symbol_binding_as_attribute_text(real_shapes):
    spec = {"file_name": "S.content", "root": {"props": {"width": 100, "height": 100}}, "controls": [
        {"type": "TcHmiSwitch", "id": "sw", "props": {"state-symbol": "%s%PLC1.MAIN.bRun%/s%"}}]}
    res = builder.build(spec, real_shapes)
    assert 'data-tchmi-state-symbol="%s%PLC1.MAIN.bRun%/s%"' in res["text"] and [b["expression"] for b in res["bindings"]] == ["PLC1.MAIN.bRun"]
    spec["controls"][0]["props"]["state-symbol"] = "PLC1.MAIN.bRun"
    with pytest.raises(builder.SpecError) as e:
        builder.build(spec, real_shapes)
    assert "does not fit" in e.value.problems[0] and "expected object, got string" in e.value.problems[0]


def test_code_behind_events_come_from_the_ingested_framework(real_shapes, hmi):
    def code(event):
        return {"name": "c", "files": [], "code_behind": [{"file_name": "A.js", "handlers": [{"event": event, "body": ""}]}]}
    assert real_shapes.framework_events() == {"onInitialized", "onLocaleChanged", "onThemeDataChanged"}
    assert engine.plan(code("onThemeDataChanged"), hmi, real_shapes)["ok"]
    assert not engine.plan(code("onServerReady"), hmi, real_shapes)["ok"]          # in the built-in list, not in this framework
