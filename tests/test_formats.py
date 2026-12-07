"""formats.py and the engine's four extra sections: localisation, code-behind, theme, framework control.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  Adversarial review 2026-12-06, batch 2 (formats.py 1.2): real framework events, comment text,
                   member collisions of a control, names matched to their end, unbalanced bodies flagged.
  1.2  2026-12-06  Batch 3 (formats.py 1.3): a theme value is checked against every type its property has.
  1.3  2026-12-06  Designer check of 0.6.1, M3 (formats.py 1.6, engine 1.9): a theme goes into the project's active
                   theme by default - merged into its .theme file, activeTheme untouched; "into": "own" is the old
                   theme of its own, and activating it warns.
  1.4  2026-12-07  Designer check A4 (formats.py 1.7, engine 1.10): a TypeScript code-behind file goes into "files"
                   of tsconfig.tpl.json and tsconfig.json; without the template a warning, an unreadable one stops
                   the bundle.
"""
import json
import struct
import zlib

import pytest

from conftest import BTN
from twincat_visu_mcp.common.registry import load_house
from twincat_visu_mcp.te2000 import engine
from twincat_visu_mcp.te2000 import formats as fm
from twincat_visu_mcp.te2000.project import add_content_entries, registered_files

HMIPROJ = ('<?xml version="1.0" encoding="utf-8"?>\r\n<Project ToolsVersion="12.0">\r\n  <ItemGroup>\r\n'
           '    <Content Include="Desktop.view">\r\n      <SubType>Content</SubType>\r\n    </Content>\r\n'
           '  </ItemGroup>\r\n</Project>\r\n')
EXTPROJ = ('<Project>\n  <ItemGroup>\n    <Content Include="Manifest.json">\n      <SubType>Content</SubType>\n    </Content>\n'
           '  </ItemGroup>\n</Project>\n')
PACKAGES = '<packages>\n  <package id="Beckhoff.TwinCAT.HMI.Framework" version="14.7.23.0" />\n</packages>'
CONFIG = {"languages": {"en": "Localization/en.localization"}, "dependencyFiles": [],
          "themes": {"Base": {"resources": [], "replacesThemeForControls": [], "replacesThemeForPackageComponents": []}},
          "activeTheme": "Base"}


@pytest.fixture
def hmi(env):
    root = env["roots"] / "Hmi"
    (root / "Properties").mkdir(parents=True)
    (root / "Localization").mkdir()
    (root / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8", newline="")
    (root / "packages.config").write_text(PACKAGES, encoding="utf-8")
    (root / "Properties" / "tchmiconfig.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(CONFIG, indent=2).replace("\n", "\r\n").encode())
    (root / "Localization" / "en.localization").write_text(json.dumps({"locale": "en", "localizedText": {"OLD": "Old", "OPEN": "Opened"}}), encoding="utf-8")
    return root


@pytest.fixture
def ext(env):
    root = env["roots"] / "Ext"
    root.mkdir(parents=True)
    (root / "Ext.hmiextproj").write_text(EXTPROJ, encoding="utf-8")
    (root / "Manifest.json").write_text(json.dumps({"modules": [{"type": "Language", "locale": "en", "files": "./Localization/en.localization"}]}, indent=2), encoding="utf-8")
    return root


def page(*controls, name="P.content"):
    return {"dir": "Pages", "spec": {"file_name": name, "root": {"props": {"width": 400, "height": 300}}, "controls": list(controls)}}


def button(cid="btn_Reset", **props):
    p = {"left": 1, "top": 1, "width": 100, "height": 40}
    p.update(props)
    return {"type": "TcHmiButton", "id": cid, "props": p}


def bundle(files=(), **sections):
    return {"name": "fmt", "files": list(files), **sections}


# ---------------------------------------------------------------------------------------- schema_ref, dumps

@pytest.mark.parametrize("directory,version,want", [
    ("Localization", "14.7.23.0", "./../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23/runtimes/native1.12-tchmi/Schema/X.json"),
    ("Themes/Dark", "14.7.23", "./../../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23/runtimes/native1.12-tchmi/Schema/X.json"),
    ("", "14.3.500", "./Packages/Beckhoff.TwinCAT.HMI.Framework.14.3.500/runtimes/native1.12-tchmi/Schema/X.json"),
    ("Themes\\Dark", "14.7.23.5", "./../../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23.5/runtimes/native1.12-tchmi/Schema/X.json"),
])
def test_schema_ref(directory, version, want):
    assert fm.schema_ref(directory, version, "X.json") == want


def test_schema_ref_none_without_version():
    assert fm.schema_ref("Localization", None, "X.json") is None


def test_dumps_two_space_indent_no_ascii_escape():
    assert fm.dumps({"a": {"b": "Ä"}}) == '{\n  "a": {\n    "b": "Ä"\n  }\n}'


# ------------------------------------------------------------------------------------------- localisation

def test_check_localization_accepts_locales_and_keys():
    loc, problems = fm.check_localization({"en": {"VALVE.OPEN": "Open"}, "de-DE": {"VALVE_OPEN": "Offen"}})
    assert problems == [] and loc == {"en": {"VALVE.OPEN": "Open"}, "de-DE": {"VALVE_OPEN": "Offen"}}


def test_check_localization_none_is_empty():
    assert fm.check_localization(None) == ({}, [])


@pytest.mark.parametrize("section,fragment", [
    ([], "must be an object"),
    ({}, "must be an object"),
    ({"english": {"A": "a"}}, "not a locale"),
    ({"EN": {"A": "a"}}, "not a locale"),
    ({"en": {}}, "non-empty object"),
    ({"en": "text"}, "non-empty object"),
    ({"en": {"A B": "a"}}, "may hold no space"),
    ({"en": {"A%B": "a"}}, "may hold no space"),
    ({"en": {"A": 5}}, "must be a string"),
])
def test_check_localization_rejects(section, fragment):
    _, problems = fm.check_localization(section)
    assert problems and fragment in problems[0]


def test_localization_text_with_and_without_schema():
    d = json.loads(fm.localization_text("de", {"A": "a"}, "./../S.json"))
    assert list(d) == ["$schema", "locale", "localizedText"] and d["locale"] == "de" and d["localizedText"] == {"A": "a"}
    assert "$schema" not in json.loads(fm.localization_text("de", {"A": "a"}, None))


def test_merge_localization_adds_and_keeps_conflicts():
    doc, added, conflicts = fm.merge_localization({"locale": "en", "localizedText": {"A": "a", "B": "b"}}, {"A": "x", "C": "c", "B": "b"})
    assert added == ["C"] and len(conflicts) == 1 and "A" in conflicts[0]
    assert doc["localizedText"] == {"A": "a", "B": "b", "C": "c"}


def test_merge_localization_does_not_change_input():
    src = {"locale": "en", "localizedText": {"A": "a"}}
    fm.merge_localization(src, {"B": "b"})
    assert src == {"locale": "en", "localizedText": {"A": "a"}}


def test_read_localization(tmp_path):
    p = tmp_path / "x.localization"
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"locale": "en", "localizedText": {"A": "a"}}).encode())
    assert fm.read_localization(p)["localizedText"] == {"A": "a"}
    p.write_text("not json")
    assert fm.read_localization(p) is None
    p.write_text('{"localizedText": []}')
    assert fm.read_localization(p) is None
    assert fm.read_localization(tmp_path / "missing") is None


def test_used_keys():
    text = 'a %l%OPEN%/l% b %l% CLOSE %/l% c %l%FMT|1|2%/l% %s%PLC1.x%/s%'
    assert fm.used_keys(text) == {"OPEN", "CLOSE", "FMT"}


# -------------------------------------------------------------------------------------------- code-behind

@pytest.mark.parametrize("code,ok", [
    ("a(b[c]{d})", True),
    ("if (x) { y(); }", True),
    ("f(')')", True),
    ('f("}")', True),
    ("f(`${a}`)", True),
    ("// )\nf()", True),
    ("/* ( */ f()", True),
    ("f(", False),
    ("f())", False),
    ("{ ]", False),
    ("'open", False),
    ("/* open", False),
])
def test_balanced(code, ok):
    assert fm.balanced(code) is ok


def test_split_event():
    assert fm.split_event("btn_Reset.onPressed") == ("btn_Reset", ".onPressed")
    assert fm.split_event("onInitialized") == (None, "onInitialized")
    assert fm.split_event("nonsense") == (None, "nonsense")


def test_check_code_behind_clean():
    items, problems = fm.check_code_behind([{"file_name": "CodeBehindA.ts", "handlers": [{"event": "onInitialized", "body": "x();"},
                                                                                       {"event": "b.onPressed", "body": ""}]}])
    assert problems == []
    assert items[0]["handlers"][0]["once"] is True and items[0]["handlers"][1]["once"] is False


@pytest.mark.parametrize("items,fragment", [
    ({}, "must be a list"),
    (["x"], "must be an object"),
    ([{"file_name": "A.cs", "handlers": [{"event": "onInitialized"}]}], "file_name must look like"),
    ([{"file_name": "A.ts", "handlers": []}], "non-empty list"),
    ([{"file_name": "A.ts", "handlers": [{"body": "x"}]}], "must be"),
    ([{"file_name": "A.ts", "handlers": [{"event": "onInitialized", "body": "'</script>'"}]}], "</script"),
    ([{"file_name": "A.ts", "handlers": [{"event": "onInitialized"}], "colour": 1}], "unknown key"),
])
def test_check_code_behind_rejects(items, fragment):
    _, problems = fm.check_code_behind(items)
    assert problems and any(fragment in p for p in problems)


def test_check_code_behind_rejects_same_module_twice():
    h = [{"event": "onInitialized", "body": ""}]
    _, problems = fm.check_code_behind([{"file_name": "A.ts", "handlers": h}, {"file_name": "a.js", "handlers": h}])
    assert any("given twice" in p for p in problems)


def test_code_behind_text_typescript():
    items, _ = fm.check_code_behind([{"file_name": "CodeBehindA.ts", "description": "valves",
                                      "handlers": [{"event": "btn.onPressed", "body": "Log.info('x');\nControls.get('a');"},
                                                   {"event": "onInitialized", "body": ""}]}])
    text = fm.code_behind_text(items[0], "b1")
    assert "import { Controls, EventProvider, Log } from 'Beckhoff.TwinCAT.HMI.Framework/index.esm.js';" in text
    assert 'EventProvider.register("btn.onPressed", (e: { destroy: () => void }, data?: unknown) => {' in text
    assert "    Log.info('x');\n    Controls.get('a');" in text
    assert "e.destroy();   // run once" in text and "NOT been compiled" in text and "// valves" in text
    assert "Version history" in text and text.endswith("\n") and fm.balanced(text)


def test_code_behind_text_javascript_has_no_types():
    items, _ = fm.check_code_behind([{"file_name": "A.js", "handlers": [{"event": "b.onPressed", "body": "x();"}]}])
    text = fm.code_behind_text(items[0], "b1")
    assert "(e, data) =>" in text and "import { EventProvider }" in text


# ------------------------------------------------------------------------------------------------- theme

def test_find_property(db):
    full, a = fm.find_property(db, "BackgroundColor")
    assert a["propertyName"] == "BackgroundColor" and a["type"].endswith("/Color") and full in db.controls
    assert fm.find_property(db, "NoSuchProperty") is None


def test_check_theme_clean(db):
    theme, problems = fm.check_theme({"name": "Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#1b1b1f"}}}}, db)
    assert problems == [] and theme == {"name": "Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#1b1b1f"}}}, "css": "", "activate": False,
                                        "into": "active", "notes": []}


def test_check_theme_none():
    assert fm.check_theme(None, None) == (None, [])


@pytest.mark.parametrize("section,fragment", [
    ([], "must be an object"),
    ({"name": "1Dark", "classes": {"a": {"BackgroundColor": {"color": "#000"}}}}, "theme.name"),
    ({"name": "Dark", "classes": {}}, "non-empty object"),
    ({"name": "Dark", "classes": {"-a": {"BackgroundColor": {"color": "#000"}}}}, "class name"),
    ({"name": "Dark", "classes": {"a": {}}}, "non-empty object"),
    ({"name": "Dark", "classes": {"a": {"data-tchmi-background-color": {"color": "#000"}}}}, "property name"),
    ({"name": "Dark", "classes": {"a": {"NoSuchProperty": 1}}}, "no ingested control"),
    ({"name": "Dark", "classes": {"a": {"BackgroundColor": {"color": "#000"}}}, "css": 5}, "theme.css"),
    ({"name": "Dark", "classes": {"a": {"BackgroundColor": {"color": "#000"}}}, "font": 5}, "unknown key"),
])
def test_check_theme_rejects(db, section, fragment):
    theme, problems = fm.check_theme(section, db)
    assert theme is None and any(fragment in p for p in problems)


@pytest.mark.parametrize("section,fragment", [
    ({"name": "Dark", "classes": {"a": {"BackgroundColor": {"color": "#000"}}}, "into": "mine"}, "theme.into must be"),
    ({"name": "Dark", "classes": {"a": {"BackgroundColor": {"color": "#000"}}}, "into": "active", "activate": True}, "theme.activate needs into 'own'"),
])
def test_check_theme_into(db, section, fragment):
    theme, problems = fm.check_theme(section, db)
    assert theme is None and any(fragment in p for p in problems)


def test_check_theme_activate_alone_means_a_theme_of_its_own(db):
    theme, _ = fm.check_theme({"name": "Dark", "classes": {"a": {"BackgroundColor": {"color": "#000"}}}, "activate": True}, db)
    assert theme["into"] == "own" and theme["activate"] is True


def test_active_theme():
    assert fm.active_theme(None) == "Base" and fm.active_theme({}) == "Base" and fm.active_theme({"activeTheme": ""}) == "Base"
    assert fm.active_theme({"activeTheme": 5}) == "Base" and fm.active_theme({"activeTheme": "Base-Dark"}) == "Base-Dark"


@pytest.mark.parametrize("config,expected", [
    (None, None), ({"themes": []}, None), ({"themes": {"Base": []}}, None), ({"themes": {"Base": {"resources": {}}}}, None),
    ({"themes": {"Base": {"resources": ["x", {"type": "ThemedValues", "name": 5}, {"type": "Stylesheet", "name": "S.css"}]}}}, None),
    ({"themes": {"Base": {"resources": [{"type": "Stylesheet", "name": "S.css"}, {"type": "ThemedValues", "name": "Themes\\Base\\Base.theme"}]}}},
     "Themes/Base/Base.theme"),
])
def test_theme_resource(config, expected):
    assert fm.theme_resource(config, "Base", "ThemedValues") == expected


def test_read_theme(tmp_path):
    assert fm.read_theme(tmp_path / "missing.theme") is None
    (tmp_path / "a.theme").write_text("[1]", encoding="utf-8")
    (tmp_path / "b.theme").write_text("{not json", encoding="utf-8")
    (tmp_path / "c.theme").write_bytes(b'\xef\xbb\xbf{"$schema": "x"}')
    assert fm.read_theme(tmp_path / "a.theme") is None and fm.read_theme(tmp_path / "b.theme") is None
    assert fm.read_theme(tmp_path / "c.theme") == {"$schema": "x"}


def test_merge_theme_classes():
    red, blue = {"TextColor": {"color": "#f00"}}, {"TextColor": {"color": "#00f"}}
    existing = {"$schema": "x", "controlClassValues": {"same": {"attributes": red, "themedResources": {}},
                                                        "other": {"attributes": blue}, "odd": 5}}
    doc, added, conflicts = fm.merge_theme_classes(existing, {"same": red, "other": red, "odd": red, "new": red})
    assert added == ["new"] and conflicts == ["other", "odd"]
    assert doc["controlClassValues"]["new"] == {"attributes": red, "themedResources": {}} and doc["controlClassValues"]["other"]["attributes"] == blue
    assert "new" not in existing["controlClassValues"]                       # the document given is not changed
    doc, added, _ = fm.merge_theme_classes({"controlClassValues": []}, {"a": red})
    assert added == ["a"] and doc["controlClassValues"] == {"a": {"attributes": red, "themedResources": {}}}
    assert fm.merge_theme_classes({}, {"a": red})[1] == ["a"]


def test_add_theme_resource():
    cfg = {}
    assert fm.add_theme_resource(cfg, "Base-Dark", "Themes/Base-Dark/Base-Dark.theme", "ThemedValues") is True
    assert cfg["themes"]["Base-Dark"] == {"resources": [{"name": "Themes/Base-Dark/Base-Dark.theme", "description": "", "type": "ThemedValues"}],
                                          "replacesThemeForControls": [], "replacesThemeForPackageComponents": []}
    cfg["themes"]["Base-Dark"]["resources"][0]["name"] = "Themes\\Base-Dark\\Base-Dark.theme"
    assert fm.add_theme_resource(cfg, "Base-Dark", "themes/base-dark/base-dark.theme", "ThemedValues") is False
    assert fm.add_theme_resource(cfg, "Base-Dark", "Themes/Base-Dark/XStyle.css", "Stylesheet") is True
    assert cfg["themes"]["Base-Dark"]["resources"][1]["type"] == "Stylesheet"
    assert fm.add_theme_resource({"themes": []}, "Base", "x.theme", "ThemedValues") is False
    assert fm.add_theme_resource({"themes": {"Base": []}}, "Base", "x.theme", "ThemedValues") is False
    assert fm.add_theme_resource({"themes": {"Base": {"resources": {}}}}, "Base", "x.theme", "ThemedValues") is False
    cfg = {"themes": {"Base": {}}}
    assert fm.add_theme_resource(cfg, "Base", "x.theme", "ThemedValues") is True and cfg["themes"]["Base"]["resources"][0]["name"] == "x.theme"


def test_check_theme_checks_value_type(db):
    _, problems = fm.check_theme({"name": "Dark", "classes": {"a": {"BackgroundColor": 5}}}, db)
    assert problems and "does not fit Color" in problems[0]


def test_theme_text_shape():
    d = json.loads(fm.theme_text({"name": "D", "classes": {"a": {"TextColor": {"color": "#fff"}}}, "css": "", "activate": False}, "./S.json"))
    assert d == {"$schema": "./S.json", "controlClassValues": {"a": {"attributes": {"TextColor": {"color": "#fff"}}, "themedResources": {}}}}


def test_theme_css_text():
    css = fm.theme_css_text({"name": "D", "classes": {}, "css": ".x { color: red; }", "activate": False})
    assert css.startswith("/* Theme D") and ".x { color: red; }" in css and "Version history" in css


def test_the_theme_style_sheet_does_not_depend_on_the_bundle():
    """A theme is shared by every bundle that carries it (engine 1.5): the house theme from a second bundle must
    be "unchanged", not a one-byte replacement that needs overwrite (end-to-end test, 2026-12-06)."""
    css = fm.theme_css_text({"name": "Transflo-Dark", "classes": {}, "css": "", "activate": False})
    assert "bundle" not in css and css.splitlines()[0] == "/* Theme Transflo-Dark: style sheet generated by the twincat-visu-mcp engine."


def test_house_theme_is_valid_against_schema_shape():
    t = fm.house_theme(load_house("te2000"))
    assert t["name"] == "Transflo-Dark" and {"tf-page", "tf-card", "tf-button", "tf-accent"} <= set(t["classes"])
    _, problems = fm.check_theme(t, None)
    assert problems == []


# ---------------------------------------------------------------------------------------- framework control

@pytest.mark.parametrize("prop,attr", [("Value", "data-tchmi-value"), ("MaxFps", "data-tchmi-max-fps"), ("Show3D", "data-tchmi-show3-d")])
def test_property_attribute(prop, attr):
    assert fm.property_attribute(prop) == attr


def gauge(**kw):
    spec = {"name": "DosingGauge", "attributes": [{"name": "Value", "type": "REAL", "default": 0}, {"name": "Label", "type": "String"}],
            "events": ["onValueChanged"], "functions": ["resetView"]}
    spec.update(kw)
    return spec


def test_check_control_clean(db):
    c, problems = fm.check_control(gauge(), db)
    assert problems == []
    assert c["namespace"] == "TcHmi.Controls.Transflo" and c["base"] == "TcHmi.Controls.System.TcHmiControl"
    assert [a["attribute"] for a in c["attributes"]] == ["data-tchmi-value", "data-tchmi-label"]
    assert c["attributes"][0]["type"] == "tchmi:general#/definitions/REAL" and c["events"] == [{"name": ".onValueChanged", "description": ""}]
    assert c["dir"] == "DosingGauge" and (c["width"], c["height"]) == (150, 100)


@pytest.mark.parametrize("kw,fragment", [
    ({"name": "dosingGauge"}, "capital letter"),
    ({"namespace": "Transflo"}, "namespace"),
    ({"base": "NoSuchControl"}, "base"),
    ({"attributes": [{"name": "value", "type": "REAL"}]}, "property name"),
    ({"attributes": [{"name": "Value", "type": "Banana"}]}, "not a general type"),
    ({"attributes": [{"name": "Value", "type": "REAL", "default": "high"}]}, "default does not fit"),
    ({"attributes": [{"name": "Value", "type": "REAL"}, {"name": "Value", "type": "REAL"}]}, "given twice"),
    ({"attributes": [{"name": "BackgroundColor", "type": "String"}]}, "already an attribute of the base"),
    ({"attributes": [{"name": "Value", "type": "REAL", "unit": "mm"}]}, "unknown key"),
    ({"events": ["valueChanged"]}, "event name"),
    ({"functions": ["Reset"]}, "function name"),
    ({"width": 0}, "width"),
    ({"colour": "red"}, "unknown key"),
])
def test_check_control_rejects(db, kw, fragment):
    c, problems = fm.check_control(gauge(**kw), db)
    assert c is None and any(fragment in p for p in problems), problems


def test_control_files_set_and_contents(db):
    c, _ = fm.check_control(gauge(), db)
    files = fm.control_files(c, "b1")
    assert set(files) == {"Description.json", "Schema/Types.Schema.json", "Template.html", "Style.css", "DosingGauge.js", "Icons/16x16.png"}
    d = json.loads(files["Description.json"])
    assert d["$schema"] == "../.hmiframework/Schema/ControlDescription.Schema.json" and d["apiVersion"] == 1
    assert d["name"] == "DosingGauge" and d["namespace"] == "TcHmi.Controls.Transflo" and d["template"] == "Template.html"
    assert d["dependencyFiles"][0] == {"name": "DosingGauge.js", "type": "EsModule", "description": "Contains all the main logic."}
    a = d["attributes"][0]
    assert (a["name"], a["propertyName"], a["propertySetterName"], a["propertyGetterName"]) == ("data-tchmi-value", "Value", "setValue", "getValue")
    assert a["defaultValueInternal"] == 0 and d["events"][0]["name"] == ".onValueChanged" and d["functions"][0]["name"] == "resetView"
    t = json.loads(files["Schema/Types.Schema.json"])
    assert t["definitions"]["TcHmi.Controls.Transflo.DosingGauge"]["frameworkInstanceOf"] == "TcHmi.Controls.System.TcHmiControl"
    assert 'class="TcHmi_Controls_Transflo_DosingGauge-Template tchmi-box"' in files["Template.html"]
    assert ".TcHmi_Controls_Transflo_DosingGauge {" in files["Style.css"]


def test_control_script(db):
    c, _ = fm.check_control(gauge(), db)
    js = fm.control_script(c, "b1")
    assert "export class DosingGauge extends TcHmi.Controls.System.TcHmiControl {" in js
    assert "TcHmi.Controls.registerEx('DosingGauge', 'TcHmi.Controls.Transflo', DosingGauge);" in js
    assert "setValue(valueNew) {" in js and "TcHmi.ValueConverter.toNumber(valueNew, 0)" in js
    assert "TcHmi.ValueConverter.toString(valueNew, null)" in js and "getLabel() {" in js
    assert "propertyName: 'Value'" in js and "resetView() {" in js and "NOT built" in js
    assert fm.balanced(js)


def test_icon_png_is_valid():
    png = fm.icon_png()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    w, h = struct.unpack(">II", png[16:24])
    assert (w, h) == (16, 16)
    length = struct.unpack(">I", png[8:12])[0]
    assert zlib.crc32(png[12:16 + length]) & 0xFFFFFFFF == struct.unpack(">I", png[16 + length:20 + length])[0]


# ------------------------------------------------------------------------------------------- config edits

def test_add_language():
    cfg = {}
    assert fm.add_language(cfg, "de", "Localization/de.localization") is True
    assert fm.add_language(cfg, "de", "X") is False and cfg == {"languages": {"de": "Localization/de.localization"}}


def test_add_dependency_once():
    cfg = {"dependencyFiles": [{"name": "A.js", "type": "JavaScript"}]}
    assert fm.add_dependency(cfg, "a.JS") is False
    assert fm.add_dependency(cfg, "B.js") is True and cfg["dependencyFiles"][1] == {"name": "B.js", "description": "", "type": "EsModule"}


def test_add_theme_and_activate():
    cfg = {"activeTheme": "Base"}
    assert fm.add_theme(cfg, "Dark", "Themes/Dark/Dark.theme", "Themes/Dark/DarkStyle.css", False) is True
    assert cfg["themes"]["Dark"]["resources"][0] == {"name": "Themes/Dark/Dark.theme", "description": "", "type": "ThemedValues"}
    assert cfg["themes"]["Dark"]["resources"][1]["type"] == "Stylesheet" and cfg["activeTheme"] == "Base"
    assert fm.add_theme(cfg, "Dark", "x", "y", False) is False
    assert fm.add_theme(cfg, "Dark", "x", "y", True) is True and cfg["activeTheme"] == "Dark"


def test_add_manifest_control_once():
    man = {"modules": [{"type": "Control", "basePath": "./Gauge/", "descriptionFile": "Description.json"}]}
    assert fm.add_manifest_control(man, "gauge") is False
    assert fm.add_manifest_control(man, "Other") is True
    assert man["modules"][1] == {"type": "Control", "basePath": "./Other", "descriptionFile": "Description.json", "toolboxCategory": ""}


# ------------------------------------------------------------------------------------ project file helper

def test_add_content_entries_extra_child_elements():
    new, added = add_content_entries(HMIPROJ, [("CodeBehindA.ts", None, {"IncludeAs": "JavascriptModule"})])
    assert added == ["CodeBehindA.ts"]
    assert ('    <Content Include="CodeBehindA.ts">\r\n      <SubType>Content</SubType>\r\n'
            '      <IncludeAs>JavascriptModule</IncludeAs>\r\n    </Content>') in new


def test_add_content_entries_two_and_three_item_entries_mix():
    new, added = add_content_entries(HMIPROJ, [("A.content", None), ("B.ts", None, None), ("C.ts", None, {})])
    assert added == ["A.content", "B.ts", "C.ts"] and "IncludeAs" not in new


# ------------------------------------------------------------------------------------- engine: localisation

def test_engine_bundle_without_pages_is_allowed(db, hmi):
    pl = engine.plan(bundle(localization={"de": {"A": "a"}}), hmi, db)
    assert pl["ok"] and [o.path for o in pl["outputs"]] == ["Localization/de.localization"]


def test_engine_empty_bundle_rejected(db, hmi):
    with pytest.raises(engine.BundleError, match="nothing to create"):
        engine.plan(bundle(), hmi, db)


def test_engine_section_problems_reject_the_bundle(db, hmi):
    with pytest.raises(engine.BundleError) as e:
        engine.plan(bundle(localization={"english": {"A": "a"}}, theme={"name": "Dark", "classes": {}}), hmi, db)
    assert any("not a locale" in p for p in e.value.problems) and any("theme.classes" in p for p in e.value.problems)


def test_engine_localization_create_and_update(db, hmi):
    pl = engine.plan(bundle(localization={"en": {"OPEN": "Open", "CLOSE": "Close"}, "de": {"OPEN": "Offen"}}), hmi, db)
    out = {o.path: o for o in pl["outputs"]}
    assert out["Localization/en.localization"].action == "update" and out["Localization/de.localization"].action == "create"
    en = json.loads(out["Localization/en.localization"].text)
    assert en["localizedText"] == {"OLD": "Old", "OPEN": "Opened", "CLOSE": "Close"}
    de = json.loads(out["Localization/de.localization"].text)
    assert de["$schema"].startswith("./../../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23/") and de["locale"] == "de"   # solution level (S2)
    assert any(f.rule == "LOC" and "Opened" in f.message for f in pl["findings"])
    assert pl["registration"]["config"] == [{"path": "Properties/tchmiconfig.json", "changes": ["languages: de -> Localization/de.localization"]}]


def test_engine_localization_unchanged_when_nothing_new(db, hmi):
    pl = engine.plan(bundle(localization={"en": {"OLD": "Old"}}), hmi, db)
    assert pl["outputs"][0].action == "unchanged" and pl["registration"]["config"] == []


def test_engine_update_needs_no_overwrite_and_keeps_bak(db, hmi):
    pl = engine.plan(bundle(localization={"en": {"NEW": "New"}}), hmi, db)
    res = engine.apply(pl)
    assert res["written"] == ["Localization/en.localization"] and "Localization/en.localization" in res["backups"]
    assert json.loads((hmi / "Localization/en.localization").read_text(encoding="utf-8"))["localizedText"]["NEW"] == "New"


def test_engine_loc_check_against_language_files(db, hmi):
    pl = engine.plan(bundle([page(button(text="%l%OPEN%/l%"), button("btn_B", text="%l%MISSING%/l%"))]), hmi, db)
    loc = [f for f in pl["findings"] if f.rule == "LOC"]
    assert len(loc) == 1 and "MISSING" in loc[0].message and "en" in loc[0].message


def test_engine_loc_check_without_any_language(db, hmi):
    (hmi / "Properties/tchmiconfig.json").write_text(json.dumps({"languages": {}}), encoding="utf-8")
    pl = engine.plan(bundle([page(button(text="%l%OPEN%/l%"))]), hmi, db)
    assert any(f.rule == "LOC" and "no language file" in f.message for f in pl["findings"])


def test_engine_loc_keys_from_bundle_count(db, hmi):
    pl = engine.plan(bundle([page(button(text="%l%NEWKEY%/l%"))], localization={"en": {"NEWKEY": "x"}}), hmi, db)
    assert not [f for f in pl["findings"] if f.rule == "LOC"]


def test_engine_unreadable_language_file_is_a_problem(db, hmi):
    (hmi / "Localization/en.localization").write_text("{broken", encoding="utf-8")
    pl = engine.plan(bundle(localization={"en": {"A": "a"}}), hmi, db)
    assert not pl["ok"] and "not a language file" in pl["problems"][0]


# -------------------------------------------------------------------------------------- engine: code-behind

def test_engine_code_behind_output_and_registration(db, hmi):
    cb = [{"file_name": "CodeBehindA.ts", "handlers": [{"event": "btn_Reset.onPressed", "body": "x();"}]}]
    pl = engine.plan(bundle([page(button())], code_behind=cb), hmi, db)
    assert pl["ok"]
    o = [o for o in pl["outputs"] if o.kind == "code-behind"][0]
    assert o.path == "CodeBehindA.ts" and o.extra == {"IncludeAs": "JavascriptModule"}
    assert {"path": "CodeBehindA.ts", "depends_on": None, "extra": {"IncludeAs": "JavascriptModule"}} in pl["registration"]["missing"]
    assert pl["registration"]["config"][0]["changes"] == ["dependencyFiles: CodeBehindA.js (EsModule)", "content: Pages/P.content"]


def test_engine_code_behind_unknown_event_is_error(db, hmi):
    cb = [{"file_name": "A.ts", "handlers": [{"event": "btn_Reset.onNope", "body": ""}]}]
    pl = engine.plan(bundle([page(button())], code_behind=cb), hmi, db)
    assert not pl["ok"] and any(f.rule == "CODE" and f.level == "ERROR" and ".onNope" in f.message for f in pl["findings"])


def test_engine_code_behind_unknown_id_is_warning(db, hmi):
    cb = [{"file_name": "A.ts", "handlers": [{"event": "nobody.onPressed", "body": ""}]}]
    pl = engine.plan(bundle(code_behind=cb), hmi, db)
    assert pl["ok"] and any(f.rule == "CODE" and f.level == "WARN" for f in pl["findings"])


def test_engine_code_behind_bad_framework_event(db, hmi):
    cb = [{"file_name": "A.ts", "handlers": [{"event": "onBoot", "body": ""}]}]
    pl = engine.plan(bundle(code_behind=cb), hmi, db)
    assert not pl["ok"]


def test_engine_code_behind_id_in_project_page(db, hmi):
    (hmi / "Desktop.view").write_text(
        '<div id="Desktop" data-tchmi-type="TcHmi.Controls.System.TcHmiView">\n'
        f'<div id="dsk_Btn" data-tchmi-type="{BTN}"></div>\n</div>', encoding="utf-8")
    cb = [{"file_name": "A.js", "handlers": [{"event": "dsk_Btn.onStateChanged", "body": ""}]}]
    pl = engine.plan(bundle(code_behind=cb), hmi, db)
    assert pl["ok"] and not [f for f in pl["findings"] if f.rule == "CODE"]
    assert pl["registration"]["config"][0]["changes"] == ["dependencyFiles: A.js (EsModule)"]


def test_add_ts_file():
    doc = {"compilerOptions": {}, "include": ["x/TcHmi.d.ts"]}
    assert fm.add_ts_file(doc, "CodeBehindA.ts") is True and list(doc) == ["compilerOptions", "include", "files"]
    assert fm.add_ts_file(doc, "Scripts/B.ts") is True and doc["files"] == ["CodeBehindA.ts", "Scripts/B.ts"]
    doc["files"].append("Scripts\\C.ts")
    assert fm.add_ts_file(doc, "scripts/c.ts") is False and fm.add_ts_file(doc, "codebehinda.ts") is False
    assert fm.add_ts_file({"files": "A.ts"}, "A.ts") is False
    doc = {"files": [5]}
    assert fm.add_ts_file(doc, "A.ts") is True and doc["files"] == [5, "A.ts"]


TSC = {"compileOnSave": True, "compilerOptions": {"module": "ES2022"}, "exclude": ["$(Output).Path/"],
       "include": ["$(Beckhoff.TwinCAT.HMI.Framework).InstallPath/TcHmi.d.ts"]}


def test_engine_code_behind_goes_into_the_tsconfig_files(db, hmi):
    """Designer check A4: TcXaeShell compiles only the files tsconfig lists; TcHmiProject6's had none."""
    (hmi / "tsconfig.tpl.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(TSC, indent=2).replace("\n", "\r\n").encode())
    (hmi / "tsconfig.json").write_text(json.dumps({**TSC, "files": ["Old.ts"]}, indent=2), encoding="utf-8")
    cb = [{"file_name": "CodeBehindA.ts", "handlers": [{"event": "btn_Reset.onPressed", "body": "x();"}]},
          {"dir": "Scripts", "file_name": "B.ts", "handlers": [{"event": "onInitialized", "body": ""}]}]
    pl = engine.plan(bundle([page(button())], code_behind=cb), hmi, db)
    assert pl["ok"] and not [f for f in pl["findings"] if f.rule == "CODE"]
    edits = {c["path"]: c for c in pl["config_edits"]}
    assert edits["tsconfig.tpl.json"]["changes"] == ["files: CodeBehindA.ts", "files: Scripts/B.ts"]
    assert edits["tsconfig.json"]["changes"] == ["files: CodeBehindA.ts", "files: Scripts/B.ts"]
    assert [c["path"] for c in pl["registration"]["config"]][:2] == ["tsconfig.tpl.json", "tsconfig.json"]
    engine.apply(pl, register=True)
    raw = (hmi / "tsconfig.tpl.json").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw                    # BOM and line ends kept
    tpl = json.loads(raw.decode("utf-8-sig"))
    assert list(tpl) == list(TSC) + ["files"] and tpl["files"] == ["CodeBehindA.ts", "Scripts/B.ts"]
    assert json.loads((hmi / "tsconfig.json").read_text(encoding="utf-8"))["files"] == ["Old.ts", "CodeBehindA.ts", "Scripts/B.ts"]
    pl = engine.plan(bundle([page(button())], code_behind=cb), hmi, db)        # listed now: no edit
    assert not [c for c in pl["config_edits"] if c["path"].startswith("tsconfig")]


def test_engine_code_behind_with_only_the_template(db, hmi):
    """tsconfig.json is made by the build: a project not built yet has the template alone."""
    (hmi / "tsconfig.tpl.json").write_text(json.dumps(TSC), encoding="utf-8")
    cb = [{"file_name": "A.ts", "handlers": [{"event": "onInitialized", "body": ""}]}]
    pl = engine.plan(bundle(code_behind=cb), hmi, db)
    assert pl["ok"] and [c["path"] for c in pl["config_edits"] if c["path"].startswith("tsconfig")] == ["tsconfig.tpl.json"]


def test_engine_code_behind_in_a_project_without_a_typescript_build(db, hmi):
    cb = [{"file_name": "A.ts", "handlers": [{"event": "onInitialized", "body": ""}]},
          {"file_name": "B.ts", "handlers": [{"event": "onInitialized", "body": ""}]}]
    pl = engine.plan(bundle(code_behind=cb), hmi, db)
    warn = [f for f in pl["findings"] if f.rule == "CODE"]
    assert pl["ok"] and len(warn) == 1 and warn[0].level == "WARN" and warn[0].file == "A.ts, B.ts"
    assert "the project has no tsconfig.tpl.json: TcXaeShell compiles no TypeScript in it" in warn[0].message
    assert not [c for c in pl["config_edits"] if c["path"].startswith("tsconfig")]
    js = [{"file_name": "A.js", "handlers": [{"event": "onInitialized", "body": ""}]}]
    assert not [f for f in engine.plan(bundle(code_behind=js), hmi, db)["findings"] if f.rule == "CODE"]   # nothing to compile


@pytest.mark.parametrize("n", [1, 2])
def test_engine_code_behind_with_a_tsconfig_it_cannot_read(db, hmi, n):
    (hmi / "tsconfig.tpl.json").write_text('{ // TcXaeShell writes none, a hand may\n "files": [] }', encoding="utf-8")
    (hmi / "tsconfig.json").write_text(json.dumps(TSC), encoding="utf-8")
    cb = [{"file_name": f"{c}.ts", "handlers": [{"event": "onInitialized", "body": ""}]} for c in "AB"[:n]]
    pl = engine.plan(bundle(code_behind=cb), hmi, db)
    assert not pl["ok"] and pl["problems"] == [
        f"tsconfig.tpl.json: not JSON this engine can read (comments?); {', '.join(c['file_name'] for c in cb)} cannot be added to its "
        f"\"files\", and TcXaeShell would not compile {'it' if n == 1 else 'them'}. Add {'it' if n == 1 else 'them'} there by hand, or "
        "remove the comments"]


def test_engine_code_behind_dir_must_stay_inside(db, hmi):
    with pytest.raises(engine.BundleError, match="inside the HMI project"):
        engine.plan(bundle(code_behind=[{"dir": "../x", "file_name": "A.ts", "handlers": [{"event": "onInitialized"}]}]), hmi, db)


# ------------------------------------------------------------------------------------------- engine: theme

def test_engine_theme_outputs_config_and_class_use(db, hmi):
    """"into": "own" with activate (activate alone means it, as before 1.9): a theme of its own, made active - and
    a warning that Beckhoff's controls lose the look of the theme that was active."""
    theme = {"name": "Dark", "activate": True, "classes": {"tf-card": {"BackgroundColor": {"color": "#111111"}},
                                                           "tf-unused": {"BackgroundColor": {"color": "#222222"}}}}
    pl = engine.plan(bundle([page(button(**{"class-names": ["tf-card"]}))], theme=theme), hmi, db)
    paths = {o.path: o.kind for o in pl["outputs"]}
    assert paths["Themes/Dark/Dark.theme"] == "theme" and paths["Themes/Dark/DarkStyle.css"] == "theme-css"
    assert pl["registration"]["config"][0]["changes"] == ["themes: Dark (active theme)", "content: Pages/P.content"]
    found = [(f.level, f.control) for f in pl["findings"] if f.rule == "THEME"]
    assert found == [("WARN", "Dark"), ("INFO", "tf-unused")]
    assert "becomes the active theme" in next(f.message for f in pl["findings"] if f.rule == "THEME" and f.level == "WARN")


def test_engine_theme_of_its_own_not_activated_does_not_warn(db, hmi):
    theme = {"name": "Dark", "into": "own", "classes": {"tf-card": {"BackgroundColor": {"color": "#111111"}}}}
    pl = engine.plan(bundle([page(button(**{"class-names": ["tf-card"]}))], theme=theme), hmi, db)
    assert pl["registration"]["config"][0]["changes"] == ["themes: Dark", "content: Pages/P.content"]
    assert [f for f in pl["findings"] if f.rule == "THEME"] == []


def test_engine_theme_goes_into_the_active_theme_by_default(db, hmi):
    """The classes go into the .theme file of the theme the project shows; activeTheme stays as it is."""
    theme = {"name": "Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#111111"}}}}
    pl = engine.plan(bundle([page(button(**{"class-names": ["tf-card"]}))], theme=theme), hmi, db)
    out = {o.path: o for o in pl["outputs"]}
    assert out["Themes/Base/Base.theme"].kind == "theme" and out["Themes/Base/Base.theme"].action == "create"
    assert not any(o.kind == "theme-css" for o in pl["outputs"])                  # no CSS: no style sheet
    doc = json.loads(out["Themes/Base/Base.theme"].text)
    assert doc["controlClassValues"] == {"tf-card": {"attributes": {"BackgroundColor": {"color": "#111111"}}, "themedResources": {}}}
    assert doc["$schema"].endswith("/ThemeDescription.Schema.json")
    cfg = pl["registration"]["config"][0]
    assert cfg["changes"] == ["themes: Base: Themes/Base/Base.theme (ThemedValues)", "content: Pages/P.content"]
    after = json.loads(pl["config_edits"][0]["text"])
    assert after["activeTheme"] == "Base" and set(after["themes"]) == {"Base"}
    assert [f for f in pl["findings"] if f.rule == "THEME"] == []
    engine.apply(pl, register=True)
    assert json.loads((hmi / "Themes/Base/Base.theme").read_text(encoding="utf-8-sig"))["controlClassValues"]["tf-card"]


def _active(hmi, active, entry=None, others=()):
    cfg = json.loads((hmi / "Properties/tchmiconfig.json").read_text(encoding="utf-8-sig"))
    cfg["activeTheme"] = active
    cfg["themes"] = {n: {"resources": [], "replacesThemeForControls": [], "replacesThemeForPackageComponents": []} for n in others}
    if entry is not None:
        cfg["themes"][active] = entry
    (hmi / "Properties/tchmiconfig.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def test_engine_theme_merges_into_the_file_the_active_theme_lists(db, hmi):
    """TcHmiProject6: Base-Dark active, its Base-Dark.theme holding only $schema. A class there with other values
    is kept and warned; the file listed is used even where it is not Themes/<name>/<name>.theme."""
    _active(hmi, "Base-Dark", {"resources": [{"name": "Themes\\Base-Dark\\Mine.theme", "description": "", "type": "ThemedValues"}],
                               "replacesThemeForControls": [], "replacesThemeForPackageComponents": []}, others=("Base",))
    (hmi / "Themes/Base-Dark").mkdir(parents=True)
    (hmi / "Themes/Base-Dark/Mine.theme").write_bytes(json.dumps({"$schema": "./x.json", "controlClassValues": {
        "tf-title": {"attributes": {"TextColor": {"color": "#000000"}}, "themedResources": {}}}}, indent=2).replace("\n", "\r\n").encode())
    theme = {"name": "Dark", "css": ".tf-card { outline: none; }",
             "classes": {"tf-card": {"BackgroundColor": {"color": "#111111"}}, "tf-title": {"TextColor": {"color": "#ffffff"}}}}
    pl = engine.plan(bundle([page(button(**{"class-names": ["tf-card", "tf-title"]}))], theme=theme), hmi, db)
    out = {o.path: o for o in pl["outputs"]}
    mine = out["Themes/Base-Dark/Mine.theme"]
    assert mine.action == "update" and mine.newline == "\r\n"                  # the line ends the Designer wrote
    doc = json.loads(mine.text)
    assert doc["$schema"] == "./x.json" and doc["controlClassValues"]["tf-title"]["attributes"]["TextColor"] == {"color": "#000000"}
    assert doc["controlClassValues"]["tf-card"]["attributes"] == {"BackgroundColor": {"color": "#111111"}}
    assert out["Themes/Base-Dark/DarkStyle.css"].kind == "theme-css"
    assert pl["registration"]["config"][0]["changes"] == ["themes: Base-Dark: Themes/Base-Dark/DarkStyle.css (Stylesheet)",
                                                          "content: Pages/P.content"]
    found = [(f.level, f.file, f.control) for f in pl["findings"] if f.rule == "THEME"]
    assert found == [("WARN", "Mine.theme", "tf-title"), ("INFO", "Mine.theme", "Dark")]
    assert "Base do not get them" in next(f.message for f in pl["findings"] if f.level == "INFO" and f.rule == "THEME")


def test_engine_theme_already_in_the_active_theme_is_unchanged(db, hmi):
    _active(hmi, "Base")
    theme = {"name": "Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#111111"}}}}
    (hmi / "Themes/Base").mkdir(parents=True)
    (hmi / "Themes/Base/Base.theme").write_bytes(fm.theme_text(fm.check_theme(theme, db)[0], None).encode())   # LF on every OS
    pl = engine.plan(bundle([page(button(**{"class-names": ["tf-card"]}))], theme=theme), hmi, db)
    assert next(o for o in pl["outputs"] if o.kind == "theme").action == "unchanged"
    assert next(o for o in pl["outputs"] if o.kind == "theme").newline == "\n"
    assert pl["registration"]["config"][0]["changes"] == ["themes: Base: Themes/Base/Base.theme (ThemedValues)", "content: Pages/P.content"]


@pytest.mark.parametrize("listed,text,fragment", [
    ("../Outside.theme", None, "not a .theme file inside the project"),
    ("Themes/Base/Base.css", None, "not a .theme file inside the project"),
    ("Themes/Base/Base.theme", "[1, 2]", "not a theme file this engine can read"),
])
def test_engine_theme_refuses_an_active_theme_file_it_cannot_use(db, hmi, listed, text, fragment):
    _active(hmi, "Base", {"resources": [{"name": listed, "description": "", "type": "ThemedValues"}]})
    if text is not None:
        (hmi / "Themes/Base").mkdir(parents=True)
        (hmi / listed).write_text(text, encoding="utf-8")
    pl = engine.plan(bundle([page(button())], theme={"name": "Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#111111"}}}}), hmi, db)
    assert not pl["ok"] and any(fragment in p for p in pl["problems"]) and not any(o.kind == "theme" for o in pl["outputs"])


# -------------------------------------------------------------------------------------- engine: no config

def test_engine_missing_config_is_a_warning(db, hmi):
    (hmi / "Properties/tchmiconfig.json").unlink()
    pl = engine.plan(bundle(localization={"de": {"A": "a"}}), hmi, db)
    assert pl["ok"] and any(f.rule == "CONFIG" for f in pl["findings"]) and pl["registration"]["config"] == []


# ------------------------------------------------------------------------------------------ engine: apply

def test_engine_apply_register_writes_config_keeps_bom_and_crlf(db, hmi):
    cb = [{"file_name": "A.ts", "handlers": [{"event": "onInitialized", "body": ""}]}]
    pl = engine.plan(bundle(localization={"de": {"A": "a"}}, code_behind=cb), hmi, db)
    lines = []
    res = engine.apply(pl, register=True, progress=lines.append)
    raw = (hmi / "Properties/tchmiconfig.json").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    cfg = json.loads(raw.decode("utf-8-sig"))
    assert cfg["languages"]["de"] == "Localization/de.localization" and cfg["dependencyFiles"][-1]["name"] == "A.js"
    assert "Properties/tchmiconfig.json" in res["backups"] and res["config_changed"] == ["Properties/tchmiconfig.json"]
    proj = (hmi / "Hmi.hmiproj").read_text(encoding="utf-8")
    assert "<IncludeAs>JavascriptModule</IncludeAs>" in proj and "a.ts" in registered_files(proj)
    assert any("config" in x for x in lines) and res["not_in_project_file"] == []


def test_engine_apply_without_register_leaves_config(db, hmi):
    before = (hmi / "Properties/tchmiconfig.json").read_bytes()
    pl = engine.plan(bundle(localization={"de": {"A": "a"}}), hmi, db)
    res = engine.apply(pl)
    assert (hmi / "Properties/tchmiconfig.json").read_bytes() == before
    assert res["config_changed"] == [] and res["config_not_changed"] == ["Properties/tchmiconfig.json"]


# ---------------------------------------------------------------------------------------- engine: controls

def test_engine_controls_need_framework_project(db, hmi):
    pl = engine.plan(bundle(controls=[gauge()]), hmi, db)
    assert not pl["ok"] and ".hmiextproj" in pl["problems"][0]
    # nothing in this bundle goes into the HMI project, so its .hmiproj was not looked for: no "no .hmiproj found"
    assert pl["registration"]["note"] is None                  # end-to-end test 2026-12-06: the note said it was missing


def test_engine_controls_plan_and_apply(db, ext):
    pl = engine.plan(bundle(controls=[gauge()]), ext, db)
    assert pl["ok"]
    assert sorted(o.path for o in pl["outputs"]) == sorted(f"DosingGauge/{x}" for x in
           ("Description.json", "Schema/Types.Schema.json", "Template.html", "Style.css", "DosingGauge.js", "Icons/16x16.png"))
    assert all(o.framework for o in pl["outputs"]) and pl["registration"]["missing"] == []
    fw = pl["registration"]["framework"]
    assert fw["project_file"] == "Ext.hmiextproj" and len(fw["missing"]) == 6
    assert pl["registration"]["config"] == [{"path": "Manifest.json", "changes": ["modules: Control ./DosingGauge"]}]
    icon = [o for o in pl["outputs"] if o.path.endswith(".png")][0]
    assert icon.data == fm.icon_png() and "text" not in icon.public()
    res = engine.apply(pl, register=True)
    assert (ext / "DosingGauge/Icons/16x16.png").read_bytes() == fm.icon_png()
    man = json.loads((ext / "Manifest.json").read_text(encoding="utf-8"))
    assert man["modules"][0]["type"] == "Language" and man["modules"][1]["basePath"] == "./DosingGauge"
    listed = registered_files((ext / "Ext.hmiextproj").read_text(encoding="utf-8"))
    assert "dosinggauge/description.json" in listed and "dosinggauge/icons/16x16.png" in listed
    assert res["not_in_project_file"] == []


def test_engine_controls_second_plan_is_unchanged(db, ext):
    engine.apply(engine.plan(bundle(controls=[gauge()]), ext, db), register=True)
    pl = engine.plan(bundle(controls=[gauge()]), ext, db)
    assert {o.action for o in pl["outputs"]} == {"unchanged"}
    assert pl["registration"]["framework"]["missing"] == [] and pl["registration"]["config"] == []


def test_engine_controls_twice_rejected(db, ext):
    with pytest.raises(engine.BundleError, match="given twice"):
        engine.plan(bundle(controls=[gauge(), gauge()]), ext, db)


# ------------------------------------------------------------------------- branch coverage of formats.py
# Every remaining branch of formats.py, so the CI gate (100 % lines and branches of formats.py) holds.

def test_check_localization_non_string_locale_and_partial_clean():
    loc, problems = fm.check_localization({5: {"A": "a"}, "en": {"A": "a", "B C": "x"}})
    assert loc == {"en": {"A": "a"}} and len(problems) == 2 and "'5' is not a locale" in problems[0]


def test_balanced_more_cases():
    assert fm.balanced("f() // trailing comment without newline")
    assert fm.balanced('f("a\\"b(")')
    assert fm.balanced("")
    assert not fm.balanced("(")


def test_code_behind_text_keeps_blank_lines_without_indent():
    items, _ = fm.check_code_behind([{"file_name": "A.js", "handlers": [{"event": "b.onPressed", "body": "\na();\n\nb();\n"}]}])
    text = fm.code_behind_text(items[0], "b1")
    assert "    a();\n\n    b();\n});" in text


def test_code_behind_explicit_once_false_for_initialized():
    items, _ = fm.check_code_behind([{"file_name": "A.js", "handlers": [{"event": " onInitialized ", "body": "", "once": False}]}])
    assert items[0]["handlers"][0] == {"event": "onInitialized", "body": "", "once": False, "unbalanced": False}
    assert "e.destroy()" not in fm.code_behind_text(items[0], "b1")


def test_code_behind_import_lists_only_used_api():
    items, _ = fm.check_code_behind([{"file_name": "A.ts", "handlers": [{"event": "b.onPressed", "body": "Symbol.x; Server.y; Logger.z;"}]}])
    assert "import { EventProvider, Server, Symbol }" in fm.code_behind_text(items[0], "b1")


def test_check_theme_non_string_keys(db):
    _, problems = fm.check_theme({"name": "Dark", "classes": {5: {"BackgroundColor": {"color": "#000"}}}}, db)
    assert "class name 5" in problems[0]
    _, problems = fm.check_theme({"name": "Dark", "classes": {"a": {5: 1}}}, db)
    assert "'5' must be a property name" in problems[0]


def test_check_theme_without_db_skips_property_check():
    theme, problems = fm.check_theme({"name": "Dark", "classes": {"a": {"AnythingGoes": 1}}, "css": ".a{}", "activate": 1}, None)
    assert problems == [] and theme["activate"] is True and theme["css"] == ".a{}"


def test_check_theme_collects_several_problems(db):
    theme, problems = fm.check_theme({"name": 5, "classes": "x", "css": 1, "extra": 0}, db)
    assert theme is None and len(problems) == 4


def test_theme_text_without_schema_and_css_without_body():
    t = {"name": "D", "classes": {"a": {"TextColor": {"color": "#fff"}}}, "css": "   ", "activate": False}
    assert "$schema" not in json.loads(fm.theme_text(t, None))
    assert fm.theme_css_text(t).endswith("generated */\n")


def test_check_control_not_an_object():
    assert fm.check_control("Gauge", None) == (None, ["a control spec must be an object"])


def test_check_control_without_db_keeps_base_as_given():
    c, problems = fm.check_control(gauge(base="My.Base", attributes=[{"name": "Value", "type": "REAL", "default": "x"}]), None)
    assert problems == [] and c["base"] == "My.Base" and c["attributes"][0]["default"] == "x"


def test_check_control_full_options(db):
    spec = gauge(namespace="TcHmi.Controls.Plant", description="d", display_name="Gauge", width=300, height=200, dir="GaugeDir",
                 attributes=[{"name": "Open", "type": "BOOL", "default": True, "description": "x", "category": "State", "bindable": False},
                             {"name": "Fill", "type": "Color"},
                             {"name": "Raw", "type": "tchmi:general#/definitions/Any"}],
                 events=[{"name": ".onOpened", "description": "opened"}], functions=[{"name": "reset", "description": "r"}])
    c, problems = fm.check_control(spec, db)
    assert problems == []
    assert c["attributes"][0] == {"property": "Open", "attribute": "data-tchmi-open", "type": "tchmi:general#/definitions/BOOL", "default": True,
                                  "description": "x", "category": "State", "bindable": False}
    assert c["attributes"][1]["type"] == "tchmi:framework#/definitions/Color" and c["attributes"][1]["category"] == "Common"
    assert c["attributes"][2]["type"] == "tchmi:general#/definitions/Any"
    assert c["events"] == [{"name": ".onOpened", "description": "opened"}] and c["functions"] == [{"name": "reset", "description": "r"}]
    assert (c["width"], c["height"], c["dir"], c["display_name"], c["description"]) == (300, 200, "GaugeDir", "Gauge", "d")


@pytest.mark.parametrize("kw,fragment", [
    ({"attributes": ["Value"]}, "property name"),
    ({"attributes": [{"type": "REAL"}]}, "property name"),
    ({"events": [{"description": "no name"}]}, "event name"),
    ({"functions": [{"description": "no name"}]}, "function name"),
    ({"height": 4001}, "height"),
    ({"width": 2.5}, "width"),
])
def test_check_control_rejects_more(db, kw, fragment):
    c, problems = fm.check_control(gauge(**kw), db)
    assert c is None and any(fragment in p for p in problems), problems


def test_type_ref_paths(db):
    assert fm._type_ref(" tchmi:framework#/definitions/X ", None) == "tchmi:framework#/definitions/X"
    assert fm._type_ref("real", None) == "tchmi:general#/definitions/REAL"
    assert fm._type_ref("Color", None) is None
    assert fm._type_ref("color", db) == "tchmi:framework#/definitions/Color"
    assert fm._type_ref("NoSuchType", db) is None


def test_control_script_converters_for_each_type_kind(db):
    c, _ = fm.check_control(gauge(attributes=[{"name": "Open", "type": "Boolean", "default": False}, {"name": "Flag", "type": "BOOL"},
                                              {"name": "Fill", "type": "Color"}, {"name": "Raw", "type": "Object", "default": {}}]), db)
    js = fm.control_script(c, "b1")
    assert "TcHmi.ValueConverter.toBoolean(valueNew, false)" in js and "TcHmi.ValueConverter.toBoolean(valueNew, null)" in js
    assert "(valueNew === null || valueNew === undefined ? null : valueNew)" in js
    assert "(valueNew === null || valueNew === undefined ? {} : valueNew)" in js


def test_control_without_attributes_events_functions(db):
    c, _ = fm.check_control({"name": "Plain"}, db)
    files = fm.control_files(c, "b1")
    d = json.loads(files["Description.json"])
    assert d["attributes"] == [] and d["events"] == [] and d["functions"] == []
    assert "export class Plain" in files["Plain.js"] and fm.balanced(files["Plain.js"])


def test_add_theme_activate_when_already_active():
    cfg = {"themes": {"Dark": {}}, "activeTheme": "Dark"}
    assert fm.add_theme(cfg, "Dark", "x", "y", True) is False


def test_add_manifest_control_skips_other_module_types():
    man = {"modules": [{"type": "Language", "basePath": "./Gauge"}, "junk"]}
    assert fm.add_manifest_control(man, "./Gauge/") is True and man["modules"][-1]["basePath"] == "./Gauge"


def test_add_dependency_ignores_non_objects():
    cfg = {"dependencyFiles": ["A.js"]}
    assert fm.add_dependency(cfg, "A.js") is True


# ------------------------------------------------------ adversarial review 2026-12-06, batch 1

def test_engine_languages_path_outside_the_project_is_refused(db, hmi, env):
    victim = env["roots"] / "victim.json"
    victim.write_text('{"permissions": 1}', encoding="utf-8")
    (hmi / "Properties/tchmiconfig.json").write_text(json.dumps({"languages": {"en": "../victim.json", "de": "Localization/de.json"}}), encoding="utf-8")
    pl = engine.plan(bundle(localization={"en": {"A": "a"}, "de": {"A": "a"}}), hmi, db)
    assert not pl["ok"] and len(pl["problems"]) == 2 and all("not a .localization file inside the project" in p for p in pl["problems"])
    assert pl["outputs"] == [] and victim.read_text(encoding="utf-8") == '{"permissions": 1}'


def test_engine_two_locales_mapped_to_one_file_are_a_problem(db, hmi):
    (hmi / "Properties/tchmiconfig.json").write_text(json.dumps({"languages": {"en": "Localization/en.localization", "en-GB": "Localization/en.localization"}}), encoding="utf-8")
    pl = engine.plan(bundle(localization={"en": {"A": "a"}, "en-GB": {"B": "b"}}), hmi, db)
    assert not pl["ok"] and any("would be written twice" in p for p in pl["problems"])


def test_read_localization_needs_localized_text(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text('{"permissions": {"allow": []}}', encoding="utf-8")
    assert fm.read_localization(p) is None


# ------------------------------------------------------------ review 2026-12-06, batch 2 (formats.py 1.2)

def test_framework_events_are_the_real_ones():
    assert {"onInitialized", "onLocaleChanged", "onThemeDataChanged", "onUserChanged", "onServerReady", "onWebsocketClosed"} <= fm.FRAMEWORK_EVENTS
    assert len(fm.FRAMEWORK_EVENTS) == 13
    assert not fm.FRAMEWORK_EVENTS & {"onConnectionLost", "onConnectionRestored", "onThemeChanged"}      # 1.0 had made these up


def test_split_event_with_the_frameworks_own_list():
    assert fm.split_event("onServerReady") == (None, "onServerReady")
    assert fm.split_event("onCustom", {"onCustom"}) == (None, "onCustom")
    assert fm.split_event("btn.onPressed", {"onCustom"}) == ("btn", ".onPressed")
    assert fm.split_event("btn.onPressed\n") == (None, "btn.onPressed\n")


@pytest.mark.parametrize("text,want", [("a\nb", "a b"), ("x */ y", "x * / y"), ("a\u2028b\u2029c", "a b c"),
                                       ("  many   spaces\t\r\n here ", "many spaces here"), (5, "5"), ("", "")])
def test_comment_text(text, want):
    assert fm.comment_text(text) == want


def test_check_localization_accepts_keys_real_projects_use():
    clean, problems = fm.check_localization({"es": {"LÍQUIDOS": "x", "Control::A::B": "y", "a.b-c_d": "z"}})
    assert problems == [] and set(clean["es"]) == {"LÍQUIDOS", "Control::A::B", "a.b-c_d"}


@pytest.mark.parametrize("section,fragment", [
    ({"en": {"A|B": "a"}}, "may hold no space"), ({"en": {"": "a"}}, "may hold no space"), ({"en": {"A" * 121: "a"}}, "(1-120 characters)"),
    ({"en": {"A\n": "a"}}, "may hold no space"), ({"en\n": {"A": "a"}}, "is not a locale"),
])
def test_check_localization_rejects_batch2(section, fragment):
    assert any(fragment in p for p in fm.check_localization(section)[1])


def test_unbalanced_body_is_flagged_not_refused():
    items, problems = fm.check_code_behind([{"file_name": "A.ts", "handlers": [{"event": "b.onPressed", "body": "ok();"},
                                                                               {"event": "onInitialized", "body": "f("}]}])
    assert problems == []
    assert [(h["event"], h["once"], h["unbalanced"]) for h in items[0]["handlers"]] == [("b.onPressed", False, False), ("onInitialized", True, True)]


def test_code_behind_text_cannot_be_broken_out_of_its_comments():
    items, _ = fm.check_code_behind([{"file_name": "A.ts", "description": "line1\r\nconsole.log('INJ'); */",
                                      "handlers": [{"event": "b.onPressed", "body": "x();"}]}])
    text = fm.code_behind_text(items[0], "b\n*/x")
    head = text.split("\nimport {")[0]
    assert all(ln.startswith("//") for ln in head.splitlines() if ln)            # 1.0: the second line of the description was code
    assert "// line1 console.log('INJ'); * /" in head and "from bundle 'b * /x'." in head


def test_code_behind_text_imports_a_framework_name_only_when_it_stands_alone():
    items, _ = fm.check_code_behind([{"file_name": "A.js", "handlers": [
        {"event": "b.onPressed", "body": "TcHmi.Symbol.writeEx(1); Log.info(2); my.Server.x(); $Theme.y(); myLocale.z(); Locale.get();"}]}])
    text = fm.code_behind_text(items[0], "b1")
    assert "import { EventProvider, Locale, Log } from 'Beckhoff.TwinCAT.HMI.Framework/index.esm.js';" in text
    assert 'EventProvider.register("b.onPressed", (e, data) => {' in text


def test_theme_and_control_comments_are_made_safe(db):
    css = fm.theme_css_text({"name": "D", "classes": {}, "css": "", "activate": False})
    assert css.count("*/") == 1                                # the name is checked by check_theme; no bundle text in it
    c, problems = fm.check_control({"name": "Gg", "functions": [{"name": "reset", "description": "x */ static { console.log(1); } /**"}]}, db)
    assert problems == []
    js = fm.control_script(c, "b\n*/")
    assert "    /** Function of the control. x * / static { console.log(1); } /** */" in js
    assert js.splitlines()[1].startswith("// Generated by the twincat-visu-mcp engine from bundle 'b * /'.")
    assert fm.control_files(c, "b\n*/")["Style.css"].splitlines()[0].endswith("from bundle 'b * /'.")


@pytest.mark.parametrize("kw,fragment", [
    ({"base": 5}, "base must be a control type name"),
    ({"attributes": {"name": "Value"}}, "attributes must be a list"),
    ({"events": "onX"}, "events must be a list"),
    ({"functions": "reset"}, "functions must be a list"),
    ({"attributes": [{"name": "Backgroundcolor", "type": "String"}]}, "'Backgroundcolor' is already a property of the base control"),
    ({"attributes": [{"name": "Id", "type": "String"}]}, "'Id' is already a property of the base control"),
    ({"functions": ["destroy"]}, "'destroy' is already a member of the control class"),
    ({"functions": ["getValue"]}, "'getValue' is already a member of the control class"),
    ({"functions": ["setOpacity"]}, "'setOpacity' is already a member of the control class"),
    ({"functions": ["resetView", {"name": "resetView"}]}, "functions[1]: 'resetView' is already a member of the control class"),
    ({"name": "DosingGauge\n"}, "capital letter"),
    ({"namespace": "TcHmi.Controls.Transflo\n"}, "namespace"),
    ({"events": ["onX\n"]}, "event name"),
    ({"functions": ["reset\n"]}, "function name"),
    ({"attributes": [{"name": "Value\n", "type": "REAL"}]}, "property name"),
])
def test_check_control_rejects_batch2(db, kw, fragment):
    c, problems = fm.check_control(gauge(**kw), db)
    assert c is None and any(fragment in p for p in problems), problems


def test_check_control_collisions_without_a_schema():
    assert any("'Id' is already a property" in p for p in fm.check_control(gauge(attributes=[{"name": "Id", "type": "String"}]), None)[1])
    assert any("'constructor' is already a member" in p for p in fm.check_control(gauge(functions=["constructor"]), None)[1])
    c, problems = fm.check_control(gauge(functions=["setOpacity"]), None)       # the base control's members are not known without a schema
    assert problems == [] and c["functions"] == [{"name": "setOpacity", "description": ""}]


def test_check_control_none_for_the_three_lists(db):
    c, problems = fm.check_control(gauge(attributes=None, events=None, functions=None), db)
    assert problems == [] and (c["attributes"], c["events"], c["functions"]) == ([], [], [])


def test_property_attribute_is_our_rule_not_beckhoffs():
    """'ShowXAxis' is data-tchmi-show-x-axis in Beckhoff's line chart; our rule gives another name, so the names
    of a base control are never derived with it."""
    assert fm.property_attribute("ShowXAxis") == "data-tchmi-show-xaxis"


# ------------------------------------------------------------ review 2026-12-06, batch 3 (formats.py 1.3)

@pytest.fixture
def two_types_db(env, mini_packages):
    """The mini schema plus three controls whose properties Value and BarColor have different types."""
    from conftest import BK, FW, GEN, SYS, _write, attr, desc
    from twincat_visu_mcp.te2000 import schema
    folder = mini_packages / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi"
    _write(folder / "TcHmiGauge" / "Description.json", desc("TcHmiGauge", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[
        attr("data-tchmi-value", GEN + "Number"), attr("data-tchmi-bar-color", FW + "SolidColor")]))
    _write(folder / "TcHmiInput" / "Description.json", desc("TcHmiInput", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[
        attr("data-tchmi-value", GEN + "String"), attr("data-tchmi-bar-color", FW + "Color")]))
    _write(folder / "TcHmiMeter" / "Description.json", desc("TcHmiMeter", BK, f"{SYS}.TcHmiControl", version="14.1.0.0", attributes=[
        attr("data-tchmi-value", GEN + "Number")]))
    return schema.SchemaDB(schema.ingest([mini_packages]))


def test_property_types_lists_every_type_with_its_controls(two_types_db):
    assert fm.property_types(two_types_db, "Value") == {"tchmi:general#/definitions/Number": ["TcHmiGauge", "TcHmiMeter"],
                                                         "tchmi:general#/definitions/String": ["TcHmiInput"]}
    assert fm.property_types(two_types_db, "NoSuchProperty") == {}
    assert list(fm.property_types(two_types_db, "BackgroundColor")) == ["tchmi:framework#/definitions/Color"]


def test_theme_value_that_fits_one_of_two_types_is_accepted_with_a_note(two_types_db):
    """1.2 checked against the control that sorts first: Value 5 was then refused or accepted by the alphabet."""
    theme, problems = fm.check_theme({"name": "D", "classes": {"c": {"Value": 5}}}, two_types_db)
    assert problems == [] and theme["classes"] == {"c": {"Value": 5}}
    assert theme["notes"] == ["theme.classes.c.Value: the value does not fit String, the type this property has on TcHmiInput "
                              "($: expected string, got number); do not give the class to those controls"]
    theme, problems = fm.check_theme({"name": "D", "classes": {"c": {"Value": "x"}}}, two_types_db)
    assert problems == [] and "does not fit Number, the type this property has on TcHmiGauge, TcHmiMeter" in theme["notes"][0]


def test_theme_value_that_fits_no_type_is_a_problem_naming_all_of_them(two_types_db):
    theme, problems = fm.check_theme({"name": "D", "classes": {"c": {"Value": True}}}, two_types_db)
    assert theme is None and problems == ["theme.classes.c.Value: value does not fit Number or String: $: expected number, got boolean"]


def test_theme_gradient_where_some_controls_take_a_solid_colour_only(two_types_db):
    gradient = {"angle": 90, "stopPoints": [{"color": "#000", "stop": "0%"}, {"color": "#fff", "stop": "100%"}]}
    theme, problems = fm.check_theme({"name": "D", "classes": {"c": {"BarColor": gradient}, "d": {"BarColor": {"color": "#fff"}}}}, two_types_db)
    assert problems == [] and len(theme["notes"]) == 1
    assert theme["notes"][0].startswith("theme.classes.c.BarColor: the value does not fit SolidColor, the type this property has on TcHmiGauge (")


def test_theme_note_lists_at_most_six_controls(db, monkeypatch):
    monkeypatch.setattr(fm, "property_types", lambda d, prop: {"tchmi:general#/definitions/Number": [f"C{i}" for i in range(8)],
                                                               "tchmi:general#/definitions/String": ["Other"]})
    theme, problems = fm.check_theme({"name": "D", "classes": {"c": {"Value": "x"}}}, db)
    assert problems == [] and "on C0, C1, C2, C3, C4, C5 ... ($: expected number, got string)" in theme["notes"][0]


def test_theme_value_of_a_type_that_is_not_ingested_is_not_judged(db, monkeypatch):
    monkeypatch.setattr(fm, "property_types", lambda d, prop: {"tchmi:framework#/definitions/NotIngested": ["Some"]})
    theme, problems = fm.check_theme({"name": "D", "classes": {"c": {"Value": {"anything": 1}}}}, db)
    assert problems == [] and theme["notes"] == []


def test_engine_reports_a_theme_note_as_a_warning(two_types_db, hmi):
    pl = engine.plan(bundle([page(button(**{"class-names": ["c"]}))], theme={"name": "D", "classes": {"c": {"Value": 5}}}), hmi, two_types_db)
    assert pl["ok"]
    assert [(f.level, f.file, f.control, f.message) for f in pl["findings"] if f.rule == "THEME"] == [
        ("WARN", "Base.theme", "c", "Value: the value does not fit String, the type this property has on TcHmiInput "
                                 "($: expected string, got number); do not give the class to those controls")]
