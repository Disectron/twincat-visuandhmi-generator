"""design.py: colours, layout and every rule of the design check."""
import json
import math

import pytest

from conftest import BTN, RECT, SYS, TXT, page_src
from twincat_visu_mcp.te2000 import design as d
from twincat_visu_mcp.te2000 import page as pg

CONTAINER = f"{SYS}.TcHmiContainer"


@pytest.fixture(autouse=True)
def _own_data_dir(env):
    """load_profile() reads the user's overrides from the data dir: every test gets an empty one of its own."""


def script(target, value):
    return f'<script data-tchmi-target-attribute="data-tchmi-{target}" type="application/json">\n{json.dumps(value)}\n</script>'


def color(target, text):
    return script(target, {"color": text})


def ctl(cid, ctype=BTN, attrs="", inner=""):
    return f'<div id="{cid}" data-tchmi-type="{ctype}"{(" " + attrs) if attrs else ""}>\n{inner}\n</div>'


def box(left, top, width, height):
    return f'data-tchmi-left="{left}" data-tchmi-top="{top}" data-tchmi-width="{width}" data-tchmi-height="{height}"'


def check(body, profile="balanced", page_size=None, px_per_mm=None, root_attrs=' data-tchmi-width="800" data-tchmi-height="480"', root_inner=""):
    page = pg.parse_text(page_src(root_inner + body, root_attrs=root_attrs), "Page.content")
    return d.check_page(page, d.load_profile(profile), page_size, px_per_mm)


def rules(result, rule=None):
    return [(f.rule, f.level, f.control) for f in result["findings"] if rule is None or f.rule == rule]


# ------------------------------------------------------------------------------------------------ colours

@pytest.mark.parametrize("text,want", [
    ("#000000", (0, 0, 0, 1)), ("#ffffff", (255, 255, 255, 1)), ("#FFF", (255, 255, 255, 1)), ("#f00", (255, 0, 0, 1)),
    ("#ff000080", (255, 0, 0, 128 / 255)), ("#f008", (255, 0, 0, 136 / 255)), ("rgb(1, 2, 3)", (1, 2, 3, 1)),
    ("rgba(40, 44, 50, 1)", (40, 44, 50, 1)), ("rgba(0,0,0,0.25)", (0, 0, 0, 0.25)), ("RGBA(255, 255, 255, .5)", (255, 255, 255, 0.5)),
    ("rgb(100%, 0%, 50%)", (255, 0, 127.5, 1)), ("rgba(300, -5, 0, 2)", (255, 0, 0, 1)), ("rgb(10 20 30)", (10, 20, 30, 1)),
    ("rgb(10 20 30 / 0.5)", (10, 20, 30, 0.5)), ("hsl(0, 100%, 50%)", (255, 0, 0, 1)), ("hsl(120, 100%, 50%)", (0, 255, 0, 1)),
    ("hsla(240, 100%, 50%, 0.5)", (0, 0, 255, 0.5)), ("hsl(0, 0%, 50%)", (127.5, 127.5, 127.5, 1)), ("red", (255, 0, 0, 1)),
    ("White", (255, 255, 255, 1)), ("transparent", (0, 0, 0, 0)), ("  #2e7d32 ", (46, 125, 50, 1)), ("grey", (128, 128, 128, 1)),
])
def test_parse_color(text, want):
    got = d.parse_color(text)
    assert got is not None and all(abs(a - b) < 0.01 for a, b in zip(got, want)), got


@pytest.mark.parametrize("text", ["", "notacolour", "#12", "#12345", "#gggggg", "rgb()", "rgb(1,2)", "rgb(a,b,c)", "%s%PLC1.MAIN.c%/s%",
                                  "var(--x)", None, 5, {"color": "#fff"}, "rgb(1,2,3,4,5)"])
def test_parse_color_refuses(text):
    assert d.parse_color(text) is None


def test_luminance_end_points_and_known_value():
    assert d.luminance((0, 0, 0, 1)) == 0 and abs(d.luminance((255, 255, 255, 1)) - 1) < 1e-9
    assert abs(d.luminance((255, 0, 0, 1)) - 0.2126) < 1e-4 and abs(d.luminance((0, 255, 0, 1)) - 0.7152) < 1e-4


@pytest.mark.parametrize("a,b,want", [
    ("#000000", "#ffffff", 21.0), ("#ffffff", "#000000", 21.0), ("#ffffff", "#ffffff", 1.0), ("#777777", "#ffffff", 4.48),
    ("#767676", "#ffffff", 4.54), ("#ff0000", "#ffffff", 4.0), ("#0000ff", "#ffffff", 8.59), ("#e6e6e6", "#1c1e22", 13.37),
])
def test_contrast_known_pairs(a, b, want):
    assert abs(d.contrast(d.parse_color(a), d.parse_color(b)) - want) < 0.06


def test_over_blends_by_alpha():
    assert d.over((255, 255, 255, 0.5), (0, 0, 0, 1)) == (127.5, 127.5, 127.5, 1.0)
    assert d.over((10, 20, 30, 1), (200, 200, 200, 1)) == (10, 20, 30, 1.0)
    assert d.over((10, 20, 30, 0), (200, 100, 50, 1)) == (200, 100, 50, 1.0)


@pytest.mark.parametrize("text,name", [
    ("rgba(198, 40, 40, 1)", "alarm red"), ("#ff0000", "alarm red"), ("rgb(230, 30, 60)", "alarm red"), ("rgba(249, 168, 37, 1)", "warning amber"),
    ("#ffc107", "warning amber"), ("rgba(46, 125, 50, 1)", None), ("rgba(60, 130, 200, 1)", None), ("#808080", None), ("#ffffff", None),
    ("#000000", None), ("rgba(120, 60, 60, 1)", None), ("rgba(255, 0, 0, 0.2)", None), ("#400000", None), ("#ffff00", None),
])
def test_reserved_name(text, name):
    assert d.reserved_name(d.parse_color(text)) == name


# ----------------------------------------------------------------------------------------------- profiles

def test_profiles_get_stricter():
    s, b, w = (d.load_profile(n) for n in ("strict", "balanced", "showcase"))
    assert s["touch_min_px"] > b["touch_min_px"] > w["touch_min_px"]
    assert s["font_min_px"] > b["font_min_px"] > w["font_min_px"]
    assert s["contrast_min"] > b["contrast_min"] > w["contrast_min"]
    assert (b["contrast_min"], b["contrast_min_large"], s["contrast_min"], s["contrast_min_large"]) == (4.5, 3.0, 7.0, 4.5)
    assert set(s) == set(b) == set(w)


def test_unknown_profile():
    with pytest.raises(ValueError, match="Available: strict, balanced, showcase"):
        d.load_profile("fancy")


def test_user_overrides_change_only_known_keys(env):
    (env["data"]).mkdir(parents=True, exist_ok=True)
    (env["data"] / "te2000.design.user.json").write_text(json.dumps({"balanced": {"touch_min_px": 44}, "strict": "broken"}), encoding="utf-8")
    prof = d.load_profile("balanced")
    assert prof["touch_min_px"] == 44 and prof["_overrides"] == ["touch_min_px"]
    assert d.load_profile("strict") == d.PROFILES["strict"] and d.PROFILES["balanced"]["touch_min_px"] == 40


@pytest.mark.parametrize("override,fragment", [
    ({"strict": {"overlap": "warn"}}, 'strict.overlap must be "WARN", "INFO" or null'),       # lower case switched the rule off silently
    ({"strict": {"overlap": "ERROR"}}, 'strict.overlap must be "WARN", "INFO" or null'),
    ({"strict": {"touch_min_px": "48px"}}, "strict.touch_min_px must be a number"),
    ({"strict": {"font_min_px": None}}, "strict.font_min_px must be a number"),
    ({"strict": {"font_min_px": True}}, "strict.font_min_px must be a number"),
    ({"strict": {"contrast_min": -1}}, "strict.contrast_min must be a number"),
    ({"strict": {"invented": 1}}, "'invented' is not a setting of profile 'strict'"),
])
def test_user_override_with_a_wrong_value_is_refused_by_name(env, override, fragment):
    env["data"].mkdir(parents=True, exist_ok=True)
    (env["data"] / "te2000.design.user.json").write_text(json.dumps(override), encoding="utf-8")
    with pytest.raises(ValueError) as e:
        d.load_profile("strict")
    assert fragment in str(e.value) and "te2000.design.user.json" in str(e.value)


def test_user_override_may_switch_a_rule_off_or_to_info(env):
    env["data"].mkdir(parents=True, exist_ok=True)
    (env["data"] / "te2000.design.user.json").write_text(json.dumps({"strict": {"overlap": None, "shadow": "INFO"}}), encoding="utf-8")
    prof = d.load_profile("strict")
    assert prof["overlap"] is None and prof["shadow"] == "INFO" and prof["_overrides"] == ["overlap", "shadow"]


def test_override_file_with_a_byte_order_mark_is_read(env):
    env["data"].mkdir(parents=True, exist_ok=True)
    (env["data"] / "te2000.design.user.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"strict": {"touch_min_px": 50}}).encode("utf-8"))
    assert d.load_profile("strict")["touch_min_px"] == 50


def test_override_file_that_is_not_json_names_the_file(env):
    env["data"].mkdir(parents=True, exist_ok=True)
    (env["data"] / "te2000.design.user.json").write_text("{ broken", encoding="utf-8")
    with pytest.raises(ValueError, match="te2000.design.user.json is not valid JSON"):
        d.load_profile("strict")


def test_panel_px_per_mm():
    assert abs(d.panel_px_per_mm(1920, 1080, 15.6) - 5.56) < 0.01
    assert abs(d.panel_px_per_mm(800, 480, 7) - 5.247) < 0.01
    with pytest.raises(ValueError):
        d.panel_px_per_mm(800, 480, 0)


# ------------------------------------------------------------------------------------------------- layout

def geometry(body, page_size=None, root_attrs=' data-tchmi-width="800" data-tchmi-height="480"'):
    page = pg.parse_text(page_src(body, root_attrs=root_attrs), "Page.content")
    lay = d.layout(page, page_size)
    return {c.id: lay[id(c)] for c in page.controls()}


def test_layout_in_pixels():
    g = geometry(ctl("a", attrs=box(10, 20, 100, 50)))
    assert g["a"] == {"x": 10, "y": 20, "w": 100, "h": 50, "in_grid": False} and (g["Page"]["w"], g["Page"]["h"]) == (800, 480)


def test_layout_percent_and_anchors_need_the_parent_size():
    body = (ctl("pct", attrs='data-tchmi-left="10" data-tchmi-left-unit="%" data-tchmi-width="50" data-tchmi-width-unit="%" data-tchmi-top="0" data-tchmi-height="25" data-tchmi-height-unit="%"')
            + ctl("anch", attrs='data-tchmi-left="16" data-tchmi-right="16" data-tchmi-top="64" data-tchmi-bottom="16"')
            + ctl("right", attrs='data-tchmi-right="10" data-tchmi-width="100" data-tchmi-bottom="10" data-tchmi-height="40"'))
    g = geometry(body)
    assert (g["pct"]["x"], g["pct"]["w"], g["pct"]["h"]) == (80, 400, 120)
    assert (g["anch"]["x"], g["anch"]["y"], g["anch"]["w"], g["anch"]["h"]) == (16, 64, 768, 400)
    assert (g["right"]["x"], g["right"]["y"]) == (690, 430)
    g = geometry(body, root_attrs=' data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="100" data-tchmi-height-unit="%"')
    assert g["pct"]["w"] is None and g["anch"]["w"] is None and g["right"]["x"] is None and g["right"]["w"] == 100
    g = geometry(body, page_size=(1000, 500), root_attrs=' data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="100" data-tchmi-height-unit="%"')
    assert (g["Page"]["w"], g["Page"]["h"], g["pct"]["w"], g["anch"]["w"]) == (1000, 500, 500, 968)


def test_layout_nested_and_unknown_values():
    body = ctl("outer", CONTAINER, box(100, 100, 400, 200), ctl("inner", attrs='data-tchmi-left="50" data-tchmi-left-unit="%" data-tchmi-top="10" data-tchmi-width="100" data-tchmi-height="30"'))
    g = geometry(body)
    assert g["inner"]["x"] == 200 and g["inner"]["y"] == 10
    g = geometry(ctl("a", attrs='data-tchmi-left="%s%PLC1.MAIN.x%/s%" data-tchmi-width="abc" data-tchmi-height="3" data-tchmi-height-unit="em" data-tchmi-top=""'))
    assert g["a"] == {"x": None, "y": None, "w": None, "h": None, "in_grid": False}


def test_layout_grid_children_have_no_position():
    body = ctl("grid", f"{SYS}.TcHmiGrid", box(0, 0, 400, 200), ctl("cell", attrs='data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="30"'))
    g = geometry(body)
    assert g["cell"]["in_grid"] is True and g["cell"]["w"] is None and g["cell"]["h"] == 30


# -------------------------------------------------------------------------------------------------- TOUCH

@pytest.mark.parametrize("profile,size,hit", [("balanced", 40, False), ("balanced", 39, True), ("strict", 48, False), ("strict", 47, True),
                                              ("showcase", 32, False), ("showcase", 31, True)])
def test_touch_threshold_per_profile(profile, size, hit):
    r = check(ctl("b", attrs=box(0, 0, 200, size)), profile)
    assert (rules(r, "TOUCH") == [("TOUCH", "WARN", "b")]) is hit


def test_touch_looks_at_the_smaller_side_and_only_at_operable_controls():
    r = check(ctl("narrow", attrs=box(0, 0, 20, 200)) + ctl("label", TXT, box(0, 300, 20, 10)) + ctl("shape", RECT, box(100, 300, 5, 5)))
    assert rules(r, "TOUCH") == [("TOUCH", "WARN", "narrow")]
    assert r["coverage"]["operable"] == 1 and r["coverage"]["touch_checked"] == 1


def test_touch_a_shape_with_a_press_trigger_is_operable():
    own = script("trigger", [{"event": "%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onPressed", "actions": []}])
    by_id = script("trigger", [{"event": "s2.onPressed", "actions": []}])
    other = script("trigger", [{"event": "s1.onPressed", "actions": []}])
    symbol = script("trigger", [{"event": "%s%PLC1.MAIN.b%/s%", "actions": []}])
    r = check(ctl("s1", RECT, box(0, 0, 20, 20), own) + ctl("s2", RECT, box(50, 0, 20, 20), by_id) + ctl("s3", RECT, box(100, 0, 20, 20), other)
              + ctl("s4", RECT, box(150, 0, 20, 20), symbol))
    [touch] = [f for f in r["findings"] if f.rule == "TOUCH"]                 # one line per type and size (design.py 1.2)
    assert touch.control == "s1" and touch.message.endswith("(s1, s2)") and touch.message.startswith("2 TcHmiRectangle are 20 x 20 px")


def test_touch_unknown_size_is_counted_not_guessed():
    r = check(ctl("b", attrs='data-tchmi-width="50" data-tchmi-width-unit="%" data-tchmi-height="20"'),
              root_attrs=' data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="100" data-tchmi-height-unit="%"')
    assert rules(r, "TOUCH") == [] and r["coverage"]["touch_unknown_size"] == 1 and r["coverage"]["touch_checked"] == 0
    r = check(ctl("b", attrs='data-tchmi-width="50" data-tchmi-width-unit="%" data-tchmi-height="20"'), page_size=(1000, 600),
              root_attrs=' data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="100" data-tchmi-height-unit="%"')
    assert rules(r, "TOUCH") == [("TOUCH", "WARN", "b")] and "500 x 20 px" in r["findings"][0].message


def test_touch_in_millimetres_when_the_panel_is_known():
    body = ctl("b", attrs=box(0, 0, 200, 45))
    assert rules(check(body), "TOUCH") == []
    r = check(body, px_per_mm=5.56)                       # 15.6 inch full HD: 10 mm = 56 px
    assert rules(r, "TOUCH") == [("TOUCH", "WARN", "b")] and "10 mm = 56 px on this panel" in r["findings"][0].message
    assert rules(check(body, px_per_mm=3.0), "TOUCH") == []      # coarse panel: 10 mm = 30 px, the 40 px floor decides


# --------------------------------------------------------------------------------------------------- FONT

@pytest.mark.parametrize("size,unit,hit", [("12", None, False), ("11", None, True), ("11.9", None, True), ("9", "pt", False), ("8", "pt", True),
                                           ("1", "em", False), ("0.7", "em", True), ("50", "%", False), ("%s%PLC1.MAIN.n%/s%", None, False),
                                           ("abc", None, False)])
def test_font_minimum_and_units(size, unit, hit):
    attrs = f'data-tchmi-text-font-size="{size}"' + (f' data-tchmi-text-font-size-unit="{unit}"' if unit else "")
    assert (rules(check(ctl("t", TXT, attrs)), "FONT") == [("FONT", "WARN", "t")]) is hit


def test_font_checks_every_font_size_attribute():
    r = check(ctl("n", attrs='data-tchmi-value-font-size="8" data-tchmi-unit-font-size="20"'))
    assert rules(r, "FONT") == [("FONT", "WARN", "n")] and "value-font-size is 8 px" in r["findings"][0].message
    assert r["coverage"]["font_checked"] == 2


def test_font_no_finding_when_the_theme_decides():
    assert rules(check(ctl("t", TXT, 'data-tchmi-text="x"')), "FONT") == []


# ----------------------------------------------------------------------------------------------- CONTRAST

def text_on(bg, fg, attrs="", ctype=TXT, own_bg=None):
    inner = color("text-color", fg) + (color("background-color", own_bg) if own_bg else "")
    return ctl("card", CONTAINER, box(0, 0, 400, 200), (color("background-color", bg) if bg else "") + ctl("t", ctype, attrs, inner))


@pytest.mark.parametrize("bg,fg,profile,hit", [
    ("#ffffff", "#000000", "strict", False), ("#ffffff", "#777777", "balanced", True), ("#ffffff", "#767676", "balanced", False),
    ("#ffffff", "#767676", "strict", True), ("#ffffff", "#595959", "strict", False), ("#ffffff", "#949494", "showcase", False),
    ("#ffffff", "#aaaaaa", "showcase", True), ("rgba(28, 30, 34, 1)", "rgba(230, 230, 230, 1)", "strict", False),
    ("rgba(40, 44, 50, 1)", "rgba(112, 112, 112, 1)", "balanced", True),
])
def test_contrast_against_the_ancestor_background(bg, fg, profile, hit):
    r = check(text_on(bg, fg), profile)
    assert (rules(r, "CONTRAST") == [("CONTRAST", "WARN", "t")]) is hit
    assert r["coverage"]["contrast_checked"] == 1


def test_contrast_message_gives_ratio_and_minimum():
    r = check(text_on("#ffffff", "#777777"))
    assert "4.48:1" in r["findings"][0].message and "minimum is 4.5:1" in r["findings"][0].message


def test_contrast_large_text_has_a_lower_minimum():
    assert rules(check(text_on("#ffffff", "#888888", 'data-tchmi-text-font-size="24"')), "CONTRAST") == []
    assert rules(check(text_on("#ffffff", "#888888", 'data-tchmi-text-font-size="23"')), "CONTRAST") != []
    assert rules(check(text_on("#ffffff", "#888888", 'data-tchmi-text-font-size="19" data-tchmi-text-font-weight="Bold"')), "CONTRAST") == []
    assert rules(check(text_on("#ffffff", "#888888", 'data-tchmi-text-font-size="18" data-tchmi-text-font-weight="Bold"')), "CONTRAST") != []
    r = check(text_on("#ffffff", "#b0b0b0", 'data-tchmi-text-font-size="30"'))
    assert "for large text" in r["findings"][0].message


def test_contrast_uses_the_controls_own_background_first():
    assert rules(check(text_on("#ffffff", "#ffffff", own_bg="#000000")), "CONTRAST") == []
    assert rules(check(text_on("#000000", "#ffffff", own_bg="#ffffff")), "CONTRAST") == [("CONTRAST", "WARN", "t")]


def test_contrast_unknown_background_is_counted_not_guessed():
    r = check(text_on(None, "#777777"))
    assert rules(r, "CONTRAST") == [] and r["coverage"]["contrast_unknown_background"] == 1 and r["coverage"]["contrast_checked"] == 0


def test_contrast_operable_controls_paint_their_own_themed_background():
    r = check(text_on("#ffffff", "#ffffff", ctype=BTN))
    assert rules(r, "CONTRAST") == [] and r["coverage"]["contrast_unknown_background"] == 1
    assert rules(check(text_on("#ffffff", "#ffffff", ctype=BTN, own_bg="#fafafa")), "CONTRAST") == [("CONTRAST", "WARN", "t")]


def test_contrast_blends_half_transparent_layers():
    body = ctl("page_bg", CONTAINER, box(0, 0, 400, 200), color("background-color", "#000000")
               + ctl("veil", CONTAINER, box(0, 0, 400, 200), color("background-color", "rgba(255, 255, 255, 0.5)") + ctl("t", TXT, "", color("text-color", "#808080"))))
    r = check(body)
    assert rules(r, "CONTRAST") == [("CONTRAST", "WARN", "t")] and "1.01:1" in r["findings"][0].message     # grey 127.5 behind grey 128


def test_contrast_half_transparent_without_an_opaque_layer_below_is_unknown():
    body = ctl("veil", CONTAINER, box(0, 0, 400, 200), color("background-color", "rgba(255, 255, 255, 0.5)") + ctl("t", TXT, "", color("text-color", "#808080")))
    r = check(body)
    assert rules(r, "CONTRAST") == [] and r["coverage"]["contrast_unknown_background"] == 1


def test_contrast_on_a_gradient_takes_the_worst_stop():
    grad = script("background-color", {"angle": 90, "stopPoints": [{"color": "#000000", "stop": "0%"}, {"color": "#ffffff", "stop": "100%"}]})
    body = ctl("card", CONTAINER, box(0, 0, 400, 200), grad + ctl("t", TXT, "", color("text-color", "#ffffff")))
    r = check(body, "showcase")
    assert rules(r, "CONTRAST") == [("CONTRAST", "WARN", "t")] and "1.00:1" in r["findings"][0].message


def test_contrast_bound_colours_are_skipped():
    r = check(text_on("%s%PLC1.MAIN.c%/s%", "#777777"))
    assert rules(r, "CONTRAST") == [] and r["coverage"]["contrast_unknown_background"] == 1
    r = check(text_on("#ffffff", "%s%PLC1.MAIN.c%/s%"))
    assert rules(r, "CONTRAST") == [] and r["coverage"]["contrast_checked"] == 0


# ------------------------------------------------------------------------------------------ BOUNDS, OVERLAP

@pytest.mark.parametrize("geometry_attrs,beyond", [(box(700, 0, 100, 50), None), (box(701, 0, 100, 50), "1 px"), (box(0, 440, 50, 50), "10 px"),
                                                   (box(-5, 0, 50, 50), "5 px"), (box(0, -12, 50, 50), "12 px"), (box(0, 0, 800, 480), None),
                                                   (box(0, 0, 800.4, 480), None)])
def test_bounds(geometry_attrs, beyond):
    r = check(ctl("b", TXT, geometry_attrs))
    if beyond is None:
        assert rules(r, "BOUNDS") == []
    else:
        assert rules(r, "BOUNDS") == [("BOUNDS", "WARN", "b")] and f"reaches {beyond} beyond its parent Page" in r["findings"][0].message


def test_bounds_inside_a_container_and_not_in_a_grid():
    r = check(ctl("c", CONTAINER, box(0, 0, 100, 100), ctl("k", TXT, box(60, 0, 50, 20)))
              + ctl("g", f"{SYS}.TcHmiGrid", box(200, 0, 100, 100), ctl("cell", TXT, box(500, 500, 50, 20))))
    assert rules(r, "BOUNDS") == [("BOUNDS", "WARN", "k")]


def test_bounds_unknown_geometry_is_not_checked():
    r = check(ctl("b", TXT, 'data-tchmi-left="900" data-tchmi-width="50"'))
    assert rules(r, "BOUNDS") == [] and r["coverage"]["bounds_checked"] == 0


def test_overlap_of_operable_siblings():
    r = check(ctl("a", attrs=box(0, 0, 100, 50)) + ctl("b", attrs=box(90, 0, 100, 50)) + ctl("c", attrs=box(190, 0, 100, 50)))
    assert rules(r, "OVERLAP") == [("OVERLAP", "WARN", "a")] and "overlaps b by 10 x 50 px" in r["findings"][0].message


def test_overlap_ignores_shapes_hidden_controls_and_other_parents():
    stacked = ctl("shadow", RECT, box(4, 4, 100, 50)) + ctl("face", RECT, box(0, 0, 100, 50))
    alternates = ctl("a", attrs=box(0, 100, 100, 50) + ' data-tchmi-visibility="Collapsed"') + ctl("b", attrs=box(0, 100, 100, 50))
    apart = ctl("c1", CONTAINER, box(300, 0, 200, 100), ctl("x", attrs=box(0, 0, 100, 50))) + ctl("c2", CONTAINER, box(300, 0, 200, 100), ctl("y", attrs=box(0, 0, 100, 50)))
    assert rules(check(stacked + alternates + apart), "OVERLAP") == []


def test_overlap_is_only_a_note_in_the_showcase_profile():
    r = check(ctl("a", attrs=box(0, 0, 100, 50)) + ctl("b", attrs=box(50, 0, 100, 50)), "showcase")
    assert rules(r, "OVERLAP") == [("OVERLAP", "INFO", "a")]


# ------------------------------------------------------------------------------- RESERVED, DECOR, PALETTE, TYPE

RED = "rgba(198, 40, 40, 1)"


@pytest.mark.parametrize("profile,level", [("strict", "WARN"), ("balanced", "INFO"), ("showcase", None)])
def test_reserved_colour_as_fixed_decoration(profile, level):
    r = check(ctl("r", RECT, box(0, 0, 100, 100), color("fill-color", RED)), profile)
    assert rules(r, "RESERVED") == ([("RESERVED", level, "r")] if level else [])


def test_reserved_colours_set_by_a_trigger_or_binding_are_state_colours():
    trig = script("trigger", [{"event": "%s%PLC1.MAIN.bFault%/s%", "actions": [{"objectType": "WriteToSymbol", "symbolExpression": "%ctx%owner::FillColor%/ctx%",
                                                                           "value": {"value": {"color": RED}}}]}])
    body = ctl("lamp", RECT, box(0, 0, 100, 100), trig + color("fill-color", "rgba(158, 158, 158, 1)")) + ctl("bound", RECT, box(0, 200, 100, 100) + ' data-tchmi-fill-color="%s%PLC1.MAIN.c%/s%"')
    assert rules(check(body, "strict"), "RESERVED") == []


def test_reserved_border_colour_is_allowed_and_amber_is_named():
    r = check(ctl("r", RECT, box(0, 0, 100, 100), color("border-color", RED) + color("background-color", "rgba(249, 168, 37, 1)")), "strict")
    assert rules(r, "RESERVED") == [("RESERVED", "WARN", "r")] and "warning amber" in r["findings"][0].message


SHADOW1 = [{"color": {"color": "rgba(0, 0, 0, 0.35)"}, "offsetX": 0, "offsetY": 2, "blur": 8, "spread": 0, "inset": False}]
GRADIENT = {"angle": 90, "stopPoints": [{"color": "#202020", "stop": "0%"}, {"color": "#404040", "stop": "100%"}]}


@pytest.mark.parametrize("profile,shadow,want", [
    ("strict", SHADOW1, "WARN"), ("balanced", SHADOW1, None), ("showcase", SHADOW1, None),
    ("balanced", [dict(SHADOW1[0], blur=40)], "INFO"), ("balanced", SHADOW1 * 3, "INFO"), ("balanced", SHADOW1 * 2, None),
    ("showcase", SHADOW1 * 5, None), ("strict", [], None),
])
def test_decor_shadows(profile, shadow, want):
    r = check(ctl("c", CONTAINER, box(0, 0, 100, 100), script("box-shadow", shadow)), profile)
    assert rules(r, "DECOR") == ([("DECOR", want, "c")] if want else [])


@pytest.mark.parametrize("profile,want", [("strict", "WARN"), ("balanced", "INFO"), ("showcase", None)])
def test_decor_gradients(profile, want):
    r = check(ctl("c", CONTAINER, box(0, 0, 100, 100), script("background-color", GRADIENT)), profile)
    assert rules(r, "DECOR") == ([("DECOR", want, "c")] if want else [])


def test_palette_counts_distinct_strong_colours():
    strong = ["#1e88e5", "#43a047", "#8e24aa", "#00acc1", "#3949ab", "#7cb342", "#00897b"]
    body = "".join(ctl(f"r{i}", RECT, box(i * 50, 0, 40, 40), color("fill-color", c)) for i, c in enumerate(strong))
    greys = "".join(ctl(f"g{i}", RECT, box(i * 50, 100, 40, 40), color("fill-color", c)) for i, c in enumerate(["#111111", "#555555", "#999999", "#dddddd"]))
    r = check(body + greys)
    assert rules(r, "PALETTE") == [("PALETTE", "INFO", "-")] and "7 distinct strong colours" in r["findings"][0].message
    six = "".join(ctl(f"r{i}", RECT, box(i * 50, 0, 40, 40), color("fill-color", c)) for i, c in enumerate(strong[:6]))
    assert rules(check(six + greys), "PALETTE") == []
    assert rules(check(body + greys, "showcase"), "PALETTE") == []
    assert rules(check("".join(ctl(f"r{i}", RECT, box(i * 50, 0, 40, 40), color("fill-color", c)) for i, c in enumerate(strong[:5])), "strict"), "PALETTE") != []


def test_palette_counts_near_identical_colours_once():
    body = "".join(ctl(f"r{i}", RECT, box(i * 50, 0, 40, 40), color("fill-color", f"rgb(30, 136, {229 - i % 3})")) for i in range(20))
    assert rules(check(body), "PALETTE") == []


def test_type_counts_distinct_font_sizes():
    sizes = [12, 14, 16, 18, 20, 24, 32]
    body = "".join(ctl(f"t{i}", TXT, f'data-tchmi-text-font-size="{s}"') for i, s in enumerate(sizes))
    r = check(body)
    assert rules(r, "TYPE") == [("TYPE", "INFO", "-")] and "7 distinct font sizes (12, 14, 16, 18, 20, 24, 32 px)" in r["findings"][0].message
    assert rules(check("".join(ctl(f"t{i}", TXT, f'data-tchmi-text-font-size="{s}"') for i, s in enumerate(sizes[:6]))), "TYPE") == []
    assert rules(check(body, "showcase"), "TYPE") == []


# ---------------------------------------------------------------------------------------------- whole page

def test_a_clean_page_has_no_findings_in_any_profile():
    body = ctl("card", CONTAINER, box(24, 24, 400, 200), color("background-color", "rgba(40, 44, 50, 1)")
               + ctl("title", TXT, box(16, 12, 300, 28) + ' data-tchmi-text-font-size="18"', color("text-color", "rgba(240, 240, 240, 1)"))
               + ctl("go", attrs=box(16, 60, 160, 56) + ' data-tchmi-text-font-size="16"'))
    for profile in ("strict", "balanced", "showcase"):
        assert check(body, profile)["findings"] == [], profile


def test_coverage_counts_every_control():
    r = check(ctl("a", attrs=box(0, 0, 100, 50)) + ctl("t", TXT, box(0, 100, 100, 20)))
    assert r["coverage"]["controls"] == 3 and r["coverage"]["bounds_checked"] == 2


def test_empty_and_broken_pages_do_not_crash():
    assert d.check_page(pg.parse_text("", "x.content"), d.load_profile("balanced"))["findings"] == []
    two_roots = pg.parse_text(page_src(ctl("a", attrs=box(0, 0, 10, 10))) + "\n" + page_src(ctl("b", attrs=box(0, 0, 10, 10)), root_id="Second"), "x.content")
    [touch] = [f for f in d.check_page(two_roots, d.load_profile("balanced"))["findings"] if f.rule == "TOUCH"]
    assert touch.control == "a" and touch.message == "2 TcHmiButton are 10 x 10 px; the minimum target is 40 px (a, b)"


def test_check_file_reads_from_disk(tmp_path):
    f = tmp_path / "Page.content"
    f.write_text(page_src(ctl("b", attrs=box(0, 0, 100, 10))), encoding="utf-8")
    r = d.check_file(f, d.load_profile("balanced"))
    assert [(x.rule, x.file) for x in r["findings"]] == [("TOUCH", "Page.content")]


def test_math_helpers_agree():
    assert math.isclose(d.contrast((0, 0, 0, 1), (255, 255, 255, 1)), 21.0)
    h, s, v = d.hue_sat((255, 0, 0, 1))
    assert (round(h), s, v) == (0, 1.0, 1.0)
