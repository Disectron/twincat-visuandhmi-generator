"""page.py: tolerant parsing, Designer-format writing, lossless round trip."""
import json

import pytest

from conftest import BTN, CONTENT, SYS, golden_files, page_src
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.page import Control, Page, Raw, Script

HOST = f"{SYS}.TcHmiHtmlHost"
CONT = f"{SYS}.TcHmiContainer"

BUTTON = f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-left="10" data-tchmi-text="Go"></div>'
SCRIPT = ('<script data-tchmi-target-attribute="data-tchmi-text-color" type="application/json">\n'
          '{\n  "color": "rgba(1, 2, 3, 1)"\n}\n</script>')


def P(body="", **kw):
    return pg.parse_text(page_src(body, **kw), "t.content")


# --------------------------------------------------------------- parse

def test_root_and_child():
    p = P(BUTTON)
    assert p.root.type == CONTENT and p.root.id == "Page"
    assert [c.id for c in p.controls()] == ["Page", "b1"]
    assert p.root.children[0].parent is p.root and p.root.parent is None
    assert p.problems == []


def test_attribute_order_and_values_are_kept():
    c = P(BUTTON).root.children[0]
    assert list(c.attrs) == ["id", "data-tchmi-type", "data-tchmi-left", "data-tchmi-text"]
    assert c.attrs["data-tchmi-left"] == "10" and c.stype == "TcHmiButton"


def test_label_falls_back_to_type_and_line():
    c = P(f'<div data-tchmi-type="{BTN}"></div>').root.children[0]
    assert c.id is None and c.label == "<TcHmiButton@L2>"


def test_empty_id_counts_as_missing():
    assert P(f'<div id="" data-tchmi-type="{BTN}"></div>').root.children[0].id is None


def test_script_block_is_parsed_as_json():
    c = P(f'<div id="b1" data-tchmi-type="{BTN}">{SCRIPT}</div>').root.children[0]
    s = c.script("data-tchmi-text-color")
    assert s.valid and not s.empty and s.value == {"color": "rgba(1, 2, 3, 1)"} and s.line == 2
    assert c.script("data-tchmi-nope") is None


def test_script_with_invalid_json_keeps_raw_text():
    c = P(f'<div id="b1" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-x" type="application/json">{{bad</script></div>').root.children[0]
    s = c.scripts[0]
    assert not s.valid and not s.empty and s.raw == "{bad"


def test_empty_script_block_is_flagged_empty():
    c = P(f'<div id="b1" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-class-names" type="application/json">\n</script></div>').root.children[0]
    assert c.scripts[0].empty and not c.scripts[0].valid


@pytest.mark.parametrize("payload", ['[]', '{}', '[1, 2.5, "x", null, true]', '{"a": {"b": [{"c": 1}]}}', '"text"', '12', 'null'])
def test_script_values(payload):
    c = P(f'<div id="b1" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-x" type="application/json">{payload}</script></div>').root.children[0]
    assert c.scripts[0].valid and c.scripts[0].value == json.loads(payload)


def test_script_content_with_markup_characters_is_not_parsed_as_html():
    payload = '{"html": "<div data-tchmi-type=\\"X\\">a & b</div>"}'
    p = P(f'<div id="b1" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-x" type="application/json">{payload}</script></div>')
    assert [c.id for c in p.controls()] == ["Page", "b1"]
    assert p.root.children[0].scripts[0].value["html"] == '<div data-tchmi-type="X">a & b</div>'


def test_nested_controls_and_walk_order():
    body = f'<div id="c1" data-tchmi-type="{CONT}">{BUTTON}<div id="c2" data-tchmi-type="{CONT}"><div id="b2" data-tchmi-type="{BTN}"></div></div></div><div id="b3" data-tchmi-type="{BTN}"></div>'
    p = P(body)
    assert [c.id for c in p.controls()] == ["Page", "c1", "b1", "c2", "b2", "b3"]
    c2 = next(c for c in p.controls() if c.id == "c2")
    assert c2.parent.id == "c1" and [k.id for k in c2.children] == ["b2"]


@pytest.mark.parametrize("html_", [
    '<p style="margin: 0">Hi <b>there</b><br>x &amp; y</p>',
    '<span>one</span>',
    '<table><tr><td>1</td><td>2</td></tr></table>',
    '<img src="a.png">',
    '<input type="text" value="q">',
    '<svg viewBox="0 0 1 1"><path d="M0 0L1 1"/></svg>',
    '<div class="plain">a plain div <div>nested plain</div></div>',
])
def test_free_html_is_kept_verbatim(html_):
    c = P(f'<div id="h" data-tchmi-type="{HOST}">{html_}</div>').root.children[0]
    assert [r.text for r in c.raws] == [html_] and c.children == []


def test_plain_div_inside_control_is_not_a_control():
    p = P(f'<div id="h" data-tchmi-type="{HOST}"><div class="x"><div>y</div></div></div>')
    assert [c.id for c in p.controls()] == ["Page", "h"]


def test_text_directly_inside_control_is_kept_with_entities():
    c = P(f'<div id="h" data-tchmi-type="{HOST}">Hello &amp; bye &#169;</div>').root.children[0]
    assert [r.text for r in c.raws] == ["Hello &amp; bye &#169;"]


def test_whitespace_between_controls_is_not_a_node():
    p = P(f"\n   {BUTTON}\n\n   ")
    assert p.root.raws == [] and len(p.root.children) == 1


def test_comments_are_kept_and_counted():
    p = P(f"<!-- note -->{BUTTON}")
    assert p.comments == 1 and p.root.raws[0].comment and p.root.raws[0].text == "<!-- note -->"


def test_non_json_script_inside_control_is_raw():
    c = P(f'<div id="h" data-tchmi-type="{HOST}"><script>if (a < b) alert("</div>")</script></div>').root.children[0]
    assert c.scripts == [] and c.raws[0].text.startswith("<script>") and c.raws[0].text.endswith("</script>")


def test_bom_is_ignored():
    assert pg.parse_text("﻿" + page_src(BUTTON)).root.id == "Page"


def test_tag_and_attribute_names_are_case_insensitive():
    p = pg.parse_text(f'<DIV ID="x" DATA-TCHMI-TYPE="{CONTENT}" Data-TcHmi-State-Images="a"></DIV>')
    assert p.root.id == "x" and p.root.attrs["data-tchmi-state-images"] == "a"


def test_attribute_entities_are_decoded():
    c = P(f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-text="a &quot;q&quot; &amp; &lt;b&gt;"></div>').root.children[0]
    assert c.attrs["data-tchmi-text"] == 'a "q" & <b>'


def test_attribute_without_value():
    assert P(f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-button></div>').root.children[0].attrs["data-tchmi-button"] == ""


@pytest.mark.parametrize("src,fragment", [
    (f'<div id="a" data-tchmi-type="{CONTENT}"><div id="b" data-tchmi-type="{BTN}">', "never closed"),
    (f'<div id="a" data-tchmi-type="{CONTENT}"></div></div>', "without an open control"),
    (f'<div id="a" data-tchmi-type="{HOST}"><p>open', "unclosed HTML element"),
    (f'<div id="a" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="x" type="application/json">[1', "unclosed <script>"),
])
def test_structural_problems_are_reported_not_raised(src, fragment):
    p = pg.parse_text(src)
    assert any(fragment in x for x in p.problems) and p.root is not None


@pytest.mark.parametrize("src", ["", "   \n", "<p>just html</p>", "plain text", "<div>no type</div>", "<<<>>>", "<div data-tchmi-type"])
def test_garbage_never_raises_and_has_no_root(src):
    p = pg.parse_text(src)
    assert p.root is None and list(p.controls()) == []


def test_parse_file(tmp_path):
    f = tmp_path / "x.content"
    f.write_text("﻿" + page_src(BUTTON), encoding="utf-8")
    assert pg.parse_file(f).root.children[0].id == "b1"


def test_line_numbers():
    p = pg.parse_text(f'<div id="a" data-tchmi-type="{CONTENT}">\n\n<div id="b" data-tchmi-type="{BTN}">\n{SCRIPT}\n</div>\n</div>')
    b = p.root.children[0]
    assert p.root.line == 1 and b.line == 3 and b.scripts[0].line == 4


# ---------------------------------------------------------------- emit

def test_emit_exact_designer_format():
    root = Control({"id": "P", "data-tchmi-type": CONTENT, "data-tchmi-width": "800"})
    root.items.append(Script.of("data-tchmi-background-color", {"color": "red"}))
    root.items.append(Control({"id": "b", "data-tchmi-type": BTN, "data-tchmi-text": 'a "q" & <b>'}))
    assert pg.emit(Page("p", [root])) == (
        f'<div id="P" data-tchmi-type="{CONTENT}" data-tchmi-width="800">\n'
        '<script data-tchmi-target-attribute="data-tchmi-background-color" type="application/json">\n'
        '{\n  "color": "red"\n}\n'
        '</script>\n'
        f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-text="a &quot;q&quot; &amp; &lt;b&gt;">\n'
        '</div>\n'
        '</div>')


def test_emit_keeps_raw_html_and_invalid_json_verbatim():
    src = (f'<div id="h" data-tchmi-type="{HOST}"><p>keep  <b>me</b></p>'
           '<script data-tchmi-target-attribute="data-tchmi-x" type="application/json">{bad json</script></div>')
    out = pg.emit(pg.parse_text(src))
    assert "<p>keep  <b>me</b></p>" in out and "{bad json" in out


def test_emit_writes_floats_and_unicode_like_the_designer():
    c = Control({"id": "a", "data-tchmi-type": BTN})
    c.items.append(Script.of("data-tchmi-x", {"w": 288.0, "n": 3, "t": "Größe °C", "e": [], "o": {}}))
    out = pg.emit(Page("p", [c]))
    assert '"w": 288.0' in out and '"n": 3' in out and "Größe °C" in out and '"e": []' in out and '"o": {}' in out


def test_script_of():
    s = Script.of("data-tchmi-class-names", ["a"])
    assert s.valid and s.value == ["a"] and s.target == "data-tchmi-class-names" and s.attrs["type"] == "application/json"


def test_emit_multiple_roots_and_top_level_raw():
    p = pg.parse_text(f'<!-- top --><div id="a" data-tchmi-type="{BTN}"></div><div id="b" data-tchmi-type="{BTN}"></div>')
    out = pg.emit(p)
    assert out.startswith("<!-- top -->") and out.count("</div>") == 2 and not out.endswith("\n")


# ---------------------------------------------------------- round trip

SOURCES = [
    page_src(BUTTON),
    page_src(f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-text="a &quot;q&quot; &amp; &lt;b&gt; \'s\'">{SCRIPT}</div>'),
    page_src(f'<div id="c1" data-tchmi-type="{CONT}">{BUTTON}<div id="h" data-tchmi-type="{HOST}"><p>x<br>y &amp; z</p></div></div>'),
    page_src(f'<div id="h" data-tchmi-type="{HOST}">loose text<span>a</span>more</div>'),
    page_src(f'<!-- c --><div id="b1" data-tchmi-type="{BTN}" data-tchmi-button></div>'),
    page_src(f'<div id="b1" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-x" type="application/json">{{bad</script></div>'),
    page_src(f'<div id="b1" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-x" type="application/json"></script></div>'),
    page_src(f'<div id="b1" data-tchmi-type="{BTN}" data-tchmi-text="%s%PLC1.MAIN.x|BindingMode=TwoWay%/s%"></div>'),
    page_src("", root_type=f"{SYS}.TcHmiView", root_attrs=' data-tchmi-width="100" data-tchmi-width-unit="%"'),
    f'<div id="a" data-tchmi-type="{CONTENT}"><div id="b" data-tchmi-type="{BTN}">',
]


@pytest.mark.parametrize("src", SOURCES)
def test_round_trip_is_lossless(src):
    p1 = pg.parse_text(src)
    p2 = pg.parse_text(pg.emit(p1))
    assert pg.semantic(p1) == pg.semantic(p2)


@pytest.mark.parametrize("src", SOURCES)
def test_emit_is_stable(src):
    once = pg.emit(pg.parse_text(src))
    assert pg.emit(pg.parse_text(once)) == once


def test_semantic_ignores_formatting_but_not_content():
    a = pg.parse_text(page_src(BUTTON))
    b = pg.parse_text(page_src("\n\n      " + BUTTON + "\n"))
    c = pg.parse_text(page_src(BUTTON.replace("Go", "Stop")))
    assert pg.semantic(a) == pg.semantic(b) and pg.semantic(a) != pg.semantic(c)


def test_semantic_is_order_sensitive():
    x = f'<div id="x" data-tchmi-type="{BTN}"></div>'
    y = f'<div id="y" data-tchmi-type="{BTN}"></div>'
    assert pg.semantic(pg.parse_text(page_src(x + y))) != pg.semantic(pg.parse_text(page_src(y + x)))


# ------------------------------------------------- Beckhoff sample pages

@pytest.mark.parametrize("path", golden_files(), ids=lambda p: p.name)
def test_beckhoff_sample_round_trip(path):
    p1 = pg.parse_file(path)
    assert p1.root is not None and p1.problems == []
    out = pg.emit(p1)
    assert pg.semantic(pg.parse_text(out)) == pg.semantic(p1)
    assert pg.emit(pg.parse_text(out)) == out


def test_beckhoff_samples_are_present():
    assert len(golden_files()) >= 10
