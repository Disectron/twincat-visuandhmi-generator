"""Roadmap R1: te2000_project_context - what an agent needs to know about an existing project before it builds.

The project below has what a real one has (TcHmiProject6's layout: packages at solution level): a view with a
region, content pages, a user control with a parameter file and a host, two languages of which one lacks a key, a
theme, a function of its own, a code-behind file, bound PLC symbols, a page the project file does not list, and
a backup copy of the project beside it whose pages must not count.

Version history
  1.0  2026-12-06  First version.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import BTN, SYS, page_src
from twincat_visu_mcp import cli, server
from twincat_visu_mcp.common.registry import load_house
from twincat_visu_mcp.te2000 import context
from twincat_visu_mcp.te2000.schema import SchemaDB, call_parameters

TXT = "TcHmi.Controls.Beckhoff.TcHmiTextblock"
HOST = f"{SYS}.TcHmiUserControlHost"
REGION = f"{SYS}.TcHmiRegion"
GEN = "tchmi:general#/definitions/"
CTX = "tchmi:framework#/definitions/ContextReference"
FW = "Beckhoff.TwinCAT.HMI.Framework.14.7.23"


def hmiproj(*includes):
    items = "".join(f'    <Content Include="{i}">\n      <SubType>Content</SubType>\n    </Content>\n' for i in includes)
    return f'<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="4.0">\n  <ItemGroup>\n{items}  </ItemGroup>\n</Project>\n'


def write(path: Path, text) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if isinstance(text, str) else json.dumps(text, indent=2), encoding="utf-8")
    return path


def script(target, value):
    return f'<script data-tchmi-target-attribute="{target}" type="application/json">{json.dumps(value)}</script>'


@pytest.fixture
def project(env):
    """<solution>/Hmi/Hmi.hmiproj with the packages at solution level, and a backup copy of the project."""
    sln = env["roots"] / "Sln"
    hmi = sln / "Hmi"
    write(sln / "Sln.sln", "")
    (sln / "Packages" / FW).mkdir(parents=True)
    write(hmi / "Hmi.hmiproj", hmiproj("Desktop.view", "Pages\\Valves.content", "UserControls\\Card.usercontrol"))
    write(hmi / "packages.config", '<packages>\n  <package id="Beckhoff.TwinCAT.HMI.Framework" version="14.7.23" />\n</packages>')
    write(hmi / "Properties" / "tchmiconfig.json", {
        "startupView": "Desktop.view", "scaleMode": "ScaleToFit", "loginPage": "",
        "languages": {"en": "Localization/en.localization", "de": "Localization/de.localization"}, "languageFallback": "en",
        "activeTheme": "Base", "themes": {"Base": {"resources": [{"name": "Themes/Base/Base.theme", "type": "ThemedValues"},
                                                              {"name": "Themes/Base/Base.css", "type": "Stylesheet"}]}},
        "dependencyFiles": [{"name": "CodeBehind.js", "type": "EsModule"}],
        "symbols": {"internal": {"SelectedValve": {"type": GEN + "String"}}},
        "content": [{"url": "Pages/Valves.content", "preload": False, "keepAlive": False, "loadSync": False, "preloadBindings": False}],
        "userControls": [{"url": "UserControls/Card.usercontrol"}],
        "views": [{"url": "Desktop.view", "preload": False, "keepAlive": False, "preloadBindings": False}]})
    nav = [{"event": "dsk_GoAlarms.onPressed", "actions": [
        {"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%MainRegion::TargetContent%/ctrl%", "value": "Pages/Alarms.content",
         "valueType": "tchmi:framework#/definitions/ContentPath"}]}]
    write(hmi / "Desktop.view", page_src(
        f'<div id="MainRegion" data-tchmi-type="{REGION}" data-tchmi-width="1200" data-tchmi-height="800" '
        f'data-tchmi-target-content="Pages/Valves.content"></div>\n'
        f'<div id="dsk_Title" data-tchmi-type="{BTN}" data-tchmi-text="%l%Title%/l%">{script("data-tchmi-class-names", ["house-title"])}</div>\n'
        f'<div id="dsk_GoAlarms" data-tchmi-type="{BTN}">{script("data-tchmi-trigger", nav)}</div>',
        root_type=f"{SYS}.TcHmiView", root_id="Desktop", root_attrs=' data-tchmi-width="1280" data-tchmi-height="1024"'))
    write(hmi / "Pages" / "Valves.content", page_src(
        f'<div id="vlv_Speed" data-tchmi-type="{TXT}" data-tchmi-text="%s%PLC1.MAIN.fSpeed%/s%"></div>\n'
        f'<div id="vlv_Unit" data-tchmi-type="{TXT}" data-tchmi-text="%l%Unit%/l%" data-tchmi-tooltip="%s%PLC1.MAIN.fSpeed|BindingMode=OneWay%/s%"></div>\n'
        f'<div id="vlv_Card" data-tchmi-type="{HOST}" data-tchmi-target-user-control="UserControls/Card.usercontrol" data-tchmi-title="Valve 1"></div>\n'
        f'<div id="vlv_Start" data-tchmi-type="{BTN}" data-tchmi-text="%s%PLC1.GVL_HMI.bStart%/s%"></div>', root_id="Valves"))
    write(hmi / "Pages" / "Orphan.content", page_src(f'<div id="TcHmiButton_3" data-tchmi-type="{BTN}"></div>', root_id="Orphan"))
    write(hmi / "UserControls" / "Card.usercontrol", page_src(
        f'<div id="Card_Title" data-tchmi-type="{TXT}"></div>', root_type=f"{SYS}.TcHmiUserControl", root_id="Card",
        root_attrs=' data-tchmi-width="200" data-tchmi-height="100"'))
    write(hmi / "UserControls" / "Card.usercontrol.json", {"parameters": [
        {"name": "data-tchmi-title", "propertyName": "Title", "type": GEN + "String", "defaultValueInternal": "Card"}], "virtualRights": []})
    write(hmi / "Localization" / "en.localization", {"locale": "en", "localizedText": {"Title": "Valves", "Unit": "l/min"}})
    write(hmi / "Localization" / "de.localization", {"locale": "de", "localizedText": {"Title": "Ventile"}})
    write(hmi / "Themes" / "Base" / "Base.theme", {"controlClassValues": {"house-title": {"data-tchmi-text-color": {"color": "#fff"}}},
                                                   "controlTypeValues": {}})
    write(hmi / "Functions" / "AddValue.function.json", {"function": {
        "name": "AddValue", "namespace": "TcHmi.Functions.Hmi", "arguments": [
            {"name": "ctx", "type": CTX, "required": True}, {"name": "a", "type": GEN + "Number", "required": True},
            {"name": "b", "type": GEN + "Number", "required": False}, {"name": "more", "type": GEN + "Any", "restParameter": True}]}})
    write(hmi / "CodeBehind.ts", "TcHmi.EventProvider.register('vlv_Start.onPressed', () => {});\n"
                                 "const c = TcHmi.Controls.get('gone_Ctrl');\n")
    # a backup copy of the project in a folder of its own: its pages are not this project's
    write(hmi / "Backup" / "Hmi.hmiproj", hmiproj("Desktop.view"))
    write(hmi / "Backup" / "Desktop.view", page_src(f'<div id="vlv_Speed" data-tchmi-type="{TXT}"></div>', root_type=f"{SYS}.TcHmiView"))
    return hmi


def ctx_of(project, db=None, **kw):
    return context.project_context(project, db, load_house("te2000"), **kw)


# ------------------------------------------------------------------------------------------- sections

def test_project_section(project, db):
    p = ctx_of(project, db)["project"]
    assert p["project_file"] == "Hmi.hmiproj" and p["te2000"] and p["packages"] == {"Beckhoff.TwinCAT.HMI.Framework": "14.7.23"}
    assert p["startup_view"] == "Desktop.view" and p["scale_mode"] == "ScaleToFit"
    assert p["content_page_size"] == {"width": 1200, "height": 800, "from": "region MainRegion in Desktop.view"}
    assert p["packages_folder"] == "../Packages"                    # solution level, as in TcHmiProject6
    assert any(r["package"] == "Beckhoff.TwinCAT.HMI.Framework" and r["project"] == "14.7.23" and not r["match"] for r in p["schema"])
    assert any("the project uses 14.7.23: ingest this project's Packages folder" in n for n in ctx_of(project, db)["notes"])


def test_pages_say_what_the_project_file_and_tchmiconfig_list(project):
    ctx = ctx_of(project)
    pages = {p["file"]: p for p in ctx["pages"]}
    assert sorted(pages) == ["Desktop.view", "Pages/Orphan.content", "Pages/Valves.content", "UserControls/Card.usercontrol"]
    assert "Backup/Desktop.view" not in pages                       # the backup copy is another project
    assert pages["Pages/Valves.content"]["in_project_file"] is True and pages["Pages/Valves.content"]["in_config"] is True
    assert pages["Pages/Orphan.content"]["in_project_file"] is False and pages["Pages/Orphan.content"]["in_config"] is False
    assert pages["Desktop.view"]["id_prefix"] == "dsk" and pages["Desktop.view"]["house_prefix"] == "dsk"
    assert pages["Pages/Valves.content"]["id_prefix"] == "vlv" and pages["Pages/Valves.content"]["types"] == {"TcHmiTextblock": 2, "TcHmiUserControlHost": 1, "TcHmiButton": 1}
    assert pages["Pages/Orphan.content"]["id_prefix"] is None       # TcHmiButton_3 is the Designer's id, not a prefix
    assert pages["UserControls/Card.usercontrol"]["width"] == 200
    assert any("not in the page lists of Properties/tchmiconfig.json" in n and "Pages/Orphan.content" in n for n in ctx["notes"])
    assert any("1 page file(s) are on disk but not in the project file: Pages/Orphan.content" in n for n in ctx["notes"])


def test_navigation_names_who_opens_what_and_what_nothing_opens(project):
    nav = ctx_of(project)["navigation"]
    assert [g["id"] for g in nav["regions"]] == ["MainRegion"]
    valves = next(c for c in nav["contents"] if c["file"] == "Pages/Valves.content")
    assert valves["shown_at_start_by"] == ["MainRegion (Desktop.view)"]
    assert nav["not_reached"] == ["Pages/Orphan.content"]
    assert nav["missing_targets"] == ["Pages/Alarms.content"]       # as written, not lower-cased


def test_user_controls_with_parameters_and_hosts(project):
    [card] = ctx_of(project)["user_controls"]
    assert card["file"] == "UserControls/Card.usercontrol" and card["parameter_file"] is True
    assert card["parameters"] == [{"name": "Title", "attribute": "data-tchmi-title", "type": "String", "default": "Card", "bindable": True}]
    assert card["hosted_by"] == [{"file": "Pages/Valves.content", "control": "vlv_Card", "sets": ["data-tchmi-title"]}]


def test_languages_name_the_keys_a_locale_lacks(project):
    lang = ctx_of(project)["languages"]
    by = {x["locale"]: x for x in lang["locales"]}
    assert lang["keys_used"] == 2 and lang["fallback"] == "en"
    assert by["en"]["missing_count"] == 0 and by["de"]["missing"] == ["Unit"] and by["de"]["texts"] == 1


def test_themes_and_the_classes_the_pages_use(project):
    th = ctx_of(project)["themes"]
    assert th["active"] == "Base" and th["themes"] == [{"name": "Base", "files": ["Themes/Base/Base.theme", "Themes/Base/Base.css"],
                                                         "classes": ["house-title"]}]
    assert th["classes_used"] == {"house-title": 1} and th["classes_used_not_in_a_theme"] == []


def test_code_lists_the_projects_functions_as_a_function_action_calls_them(project, db):
    ctx = ctx_of(project, db)
    code = ctx["code"]
    assert code["dependency_files"] == [{"name": "CodeBehind.js", "type": "EsModule"}]
    assert code["functions"] == [{"name": "TcHmi.Functions.Hmi.AddValue", "parameters": ["a", "b?", "...more"], "file": "Functions/AddValue.function.json"}]
    assert code["package_functions"] == 0
    assert code["internal_symbols"] == [{"name": "SelectedValve", "type": "String"}]
    assert [(r["control"], r["use"], r["found"]) for r in code["code_behind"]] == [("vlv_Start", "onPressed", True), ("gone_Ctrl", "Controls.get", False)]
    assert any("CodeBehind.ts:2: Controls.get('gone_Ctrl'), but no page of the project has a control 'gone_Ctrl'" in n for n in ctx["notes"])
    assert ctx_of(project)["code"]["package_functions"] is None     # no schema: not known


def test_symbols_and_ids(project):
    ctx = ctx_of(project, include_ids=True)
    sy = ctx["symbols"]
    assert [(s["expression"], s["uses"], s["files"]) for s in sy["list"]] == [
        ("PLC1.GVL_HMI.bStart", 1, ["Pages/Valves.content"]), ("PLC1.MAIN.fSpeed", 2, ["Pages/Valves.content"])]
    assert sy["groups"] == {"PLC1.MAIN": 1, "PLC1.GVL_HMI": 1}
    assert [s["expression"] for s in ctx_of(project, symbol_filter="gvl_hmi")["symbols"]["list"]] == ["PLC1.GVL_HMI.bStart"]
    ids = ctx["ids"]
    assert ids["prefixes"] == {"vlv": 4, "dsk": 2, "Card": 1} and ids["duplicates"] == {}
    assert "MainRegion" in ids["house_unprefixed"] and "MainRegion" not in ids["without_prefix"]
    assert ids["without_prefix"] == ["TcHmiButton_3"] and "vlv_Speed" in ids["all"]
    assert "all" not in ctx_of(project)["ids"]


def test_one_section_alone(project):
    ctx = ctx_of(project, sections=["languages"])
    assert ctx["sections"] == ["languages"] and "pages" not in ctx and "languages" in ctx
    assert "### Languages" in context.markdown(ctx) and "### Pages" not in context.markdown(ctx)


# ------------------------------------------------------------------------------------------- rules

def test_the_page_size_comes_only_from_regions_that_all_have_a_fixed_size(project):
    view = project / "Desktop.view"
    text = view.read_text(encoding="utf-8")
    pad = f'<div id="dsk_Pad" data-tchmi-type="{REGION}" data-tchmi-width="250" data-tchmi-height="250" data-tchmi-target-content="Pages/Orphan.content"></div>'
    view.write_text(text[:text.rfind("</div>")] + pad + "\n</div>", encoding="utf-8")         # a second region, inside the view
    p = ctx_of(project)["project"]["content_page_size"]
    assert p["width"] == 1200 and "the largest of 2 regions, sizes 250 x 250, 1200 x 800" in p["from"]
    anchored = view.read_text(encoding="utf-8").replace('data-tchmi-width="1200" data-tchmi-height="800"',
                                                       'data-tchmi-width="100" data-tchmi-width-unit="%" data-tchmi-height="80" data-tchmi-height-unit="%"')
    view.write_text(anchored, encoding="utf-8")
    ctx = ctx_of(project)
    assert ctx["project"]["content_page_size"] is None              # a 250 x 250 pad beside an anchored main region
    assert any("sized by anchors or %" in n and "MainRegion (Desktop.view)" in n and "fixed size: dsk_Pad 250 x 250 px" in n for n in ctx["notes"])


def test_the_house_prefix_note_only_for_a_project_that_follows_the_house(project):
    assert not any("another prefix than the house expects" in n for n in ctx_of(project)["notes"])
    view = project / "Desktop.view"
    view.write_text(view.read_text(encoding="utf-8").replace("dsk_", "hdr_"), encoding="utf-8")
    assert not any("another prefix than the house expects" in n for n in ctx_of(project)["notes"])      # follows it nowhere
    ovw = write(project / "Overview.content", page_src(f'<div id="ovw_A" data-tchmi-type="{BTN}"></div>'))
    notes = ctx_of(project)["notes"]
    assert ovw.exists() and any("another prefix than the house expects: Desktop.view" in n for n in notes)


def test_a_folder_above_one_project_and_refusals(project):
    with pytest.raises(ValueError, match="Give the folder of ONE project as project_root"):
        ctx_of(project.parent)                                      # the solution folder: the project and its backup copy
    import shutil
    shutil.rmtree(project / "Backup")
    ctx = ctx_of(project.parent)                                    # now one project below it
    assert ctx["project_folder"] == str(project.resolve()) and any("project folder: Hmi" in n for n in ctx["notes"])
    with pytest.raises(ValueError, match="is not a folder"):
        ctx_of(project / "nothing")
    with pytest.raises(ValueError, match="unknown section"):
        ctx_of(project, sections=["pages", "nonsense"])


def test_a_folder_without_a_project_file(env):
    loose = env["roots"] / "Loose"
    write(loose / "A.content", page_src(f'<div id="x_A" data-tchmi-type="{BTN}"></div>'))
    ctx = ctx_of(loose)
    assert ctx["project"]["project_file"] is None and [p["file"] for p in ctx["pages"]] == ["A.content"]
    assert ctx["pages"][0]["in_project_file"] is None and ctx["pages"][0]["in_config"] is None
    assert any("No .hmiproj found" in n for n in ctx["notes"])


def test_the_text_form_stops_long_lists(project, monkeypatch):
    monkeypatch.setattr(context, "LINES", 2)
    md = context.markdown(ctx_of(project))
    assert "- ... 2 more pages: ask for this section alone with response_format=json" in md
    assert md.count("\n- `") >= 2


def test_markdown_holds_what_an_agent_builds_from(project, db):
    md = context.markdown(ctx_of(project, db))
    for line in ("## Project `Hmi.hmiproj`", "**New .content pages: 1200 x 800 px** (region MainRegion in Desktop.view)",
                 "Schema references of new files point to `../Packages`", "- `Pages/Orphan.content` content", "NOT in the project file",
                 "not in the tchmiconfig page list", "shows Pages/Valves.content at start", "- not opened by anything: Pages/Orphan.content",
                 "- opened but not in the project: Pages/Alarms.content", "- `UserControls/Card.usercontrol` (Title: String = \"Card\")",
                 "lacks 1 key(s) the pages use: Unit", "- Base: classes house-title", "- function `TcHmi.Functions.Hmi.AddValue`(a, b?, ...more)",
                 "- the ingested packages describe 0 function(s)", "code-behind names 2 control(s): 1 handler(s), 1 Controls.get; 1 on no page",
                 "- `PLC1.MAIN.fSpeed` x2", "### Ids (", "### Notes"):
        assert line in md, line


def test_call_parameters():
    desc = {"arguments": [{"name": "ctx", "type": CTX, "required": True}, {"name": "x", "type": GEN + "Any", "required": True},
                          {"name": "y", "type": None, "required": False}, {"name": "z", "type": GEN + "Any", "required": False, "rest": True}]}
    assert call_parameters(desc) == ["x", "y?", "...z"] and call_parameters({}) == []


# ------------------------------------------------------------------------------------------- tool and CLI

def test_the_tool(project, db, monkeypatch):
    monkeypatch.setattr(SchemaDB, "load", classmethod(lambda cls: db))
    md = server.te2000_project_context(server.ContextIn(project_root=str(project)))
    assert "## Project `Hmi.hmiproj`" in md and "### Notes" in md
    data = json.loads(server.te2000_project_context(server.ContextIn(project_root=str(project), sections=["code"], response_format="json")))
    assert data["sections"] == ["code"] and data["code"]["functions"][0]["parameters"] == ["a", "b?", "...more"]
    with pytest.raises(Exception):
        server.ContextIn(project_root=str(project), sections=["nonsense"])


def test_schema_search_finds_functions(env, tmp_path, monkeypatch):
    from conftest import write_packages
    from twincat_visu_mcp.te2000 import schema
    pkgs = write_packages(tmp_path / "pkgs")
    write(pkgs / "Beckhoff.TwinCAT.HMI.Functions.14.7.3" / "runtimes" / "native1.12-tchmi" / "SetLocale" / "SetLocale.function.json",
          {"function": {"name": "SetLocale", "namespace": "TcHmi.Functions.Beckhoff", "description": "Changes the language of the HMI.",
                        "arguments": [{"name": "ctx", "type": CTX, "required": True}, {"name": "locale", "type": GEN + "ProjectLocale", "required": True}]}})
    db = SchemaDB(schema.ingest([pkgs]))
    hits = [h for h in db.search("language") if h["kind"] == "function"]
    assert hits == [{"kind": "function", "function": "TcHmi.Functions.Beckhoff.SetLocale", "parameters": ["locale"],
                     "description": "Changes the language of the HMI.", "package": "Beckhoff.TwinCAT.HMI.Functions.14.7.3"}]
    assert [h["kind"] for h in db.search("setlocale")] == ["function"]
    monkeypatch.setattr(SchemaDB, "require", classmethod(lambda cls: db))
    md = server.te2000_schema_search(server.SearchIn(query="locale"))
    assert "- function `TcHmi.Functions.Beckhoff.SetLocale`(locale) - Changes the language of the HMI." in md


def test_the_cli_command(project, capsys):
    assert cli.main(["context", str(project), "--section", "user_controls"]) == 0
    out = capsys.readouterr()
    assert "### User controls (1)" in out.out and "[1/2] reading the project" in out.err and "[2/2] done" in out.err
    assert cli.main(["context", str(project), "--section", "pages", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["sections"] == ["pages"] and len(data["pages"]) == 4
    assert cli.main(["context", str(project / "nothing")]) == 1
    assert "FAILED:" in capsys.readouterr().err
