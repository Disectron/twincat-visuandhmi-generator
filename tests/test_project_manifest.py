"""project.py (scan, version) and manifest.py (bindings)."""
from pathlib import Path

import pytest

from conftest import BTN, CONTENT, SYS, page_src
from twincat_visu_mcp.te2000 import manifest
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.project import (collect_ids, find_project_files, iter_files, read_packages_config, registered_files,
                                                 scan_project, te2000_version)

REGION = f"{SYS}.TcHmiRegion"
VIEW = f"{SYS}.TcHmiView"


def hmiproj(body: str) -> str:
    return f'<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="12.0">\n{body}\n</Project>'


@pytest.mark.parametrize("body,version", [
    ('<PackageReference Include="Beckhoff.TwinCAT.HMI.Framework" Version="14.3.500" />', "1.14"),
    ('<PackageReference Include="Beckhoff.TwinCAT.HMI.Controls" Version="12.760.59" />', "1.12"),
    ('<PackageReference Include="Other.Package" Version="14.0.0" /><HmiRecent>1.10.1336.404</HmiRecent>', "1.10"),
    ('<HmiRecent>14.3.765.1</HmiRecent><HmiInitial>14.2.116.1</HmiInitial>', "1.14"),
    ('<HmiInitial>1.12.750.1</HmiInitial>', "1.12"),
    ('<TcHmiCreatorVersion>(1.5,1.10]</TcHmiCreatorVersion>', "unknown"),
    ('', "unknown"),
])
def test_te2000_version(body, version):
    assert te2000_version(hmiproj(body))["te2000"] == version


def test_te2000_version_lists_packages_and_markers():
    v = te2000_version(hmiproj('<PackageReference Include="Beckhoff.TwinCAT.HMI.Framework" Version="14.3.500" />'
                               '<PackageReference Include="Beckhoff.TwinCAT.HMI.RecipeManagement" Version="14.3.1" /><HmiRecent>14.3.765.1</HmiRecent>'))
    assert v["packages"]["Beckhoff.TwinCAT.HMI.RecipeManagement"] == "14.3.1" and v["markers"]["HmiRecent"] == "14.3.765.1"


PKG_CONFIG = ('<?xml version="1.0" encoding="utf-8"?>\n<packages>\n'
              '  <package id="Beckhoff.TwinCAT.HMI.Controls" version="14.9.10" targetFramework="native1.12-tchmi" />\n'
              '  <package id="Beckhoff.TwinCAT.HMI.Framework" version="14.7.23" targetFramework="native1.12-tchmi" />\n'
              '  <package version="1.0.2" id="Reversed.Attribute.Order" />\n  <package id="No.Version" />\n</packages>')


def test_read_packages_config():
    assert read_packages_config(PKG_CONFIG) == {"Beckhoff.TwinCAT.HMI.Controls": "14.9.10", "Beckhoff.TwinCAT.HMI.Framework": "14.7.23",
                                                "Reversed.Attribute.Order": "1.0.2", "No.Version": ""}
    assert read_packages_config("") == {} and read_packages_config("<packages></packages>") == {}


def test_te2000_version_uses_packages_config():
    v = te2000_version(hmiproj("<HmiRecent>1.10.1336.404</HmiRecent>"), PKG_CONFIG)
    assert v["te2000"] == "1.14" and v["packages"]["Beckhoff.TwinCAT.HMI.Controls"] == "14.9.10"


def test_te2000_version_new_marker_numbering_without_packages():
    assert te2000_version(hmiproj("<HmiRecent>14.18.55.1</HmiRecent>"))["te2000"] == "1.14"


def test_scan_reads_packages_config_beside_the_project_file(tmp_path):
    p = tmp_path / "Sln" / "Hmi"
    p.mkdir(parents=True)
    (p / "Hmi.hmiproj").write_text(hmiproj("<HmiRecent>14.18.55.1</HmiRecent>"), encoding="utf-8")
    (p / "packages.config").write_text(PKG_CONFIG, encoding="utf-8")
    (p / "Desktop.view").write_text(page_src("", root_type=VIEW, root_id="Desktop"), encoding="utf-8")
    s = scan_project(tmp_path / "Sln")
    assert s["version"]["te2000"] == "1.14" and s["version"]["packages"]["Beckhoff.TwinCAT.HMI.Framework"] == "14.7.23"
    assert not any("No package list" in n for n in s["notes"])


def _hmi(folder: Path, ids=("a",)):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Hmi.hmiproj").write_text(hmiproj("<HmiRecent>14.18.55.1</HmiRecent>"), encoding="utf-8")
    (folder / "Desktop.view").write_text(page_src("".join(f'<div id="{i}" data-tchmi-type="{BTN}"></div>' for i in ids),
                                                  root_type=VIEW, root_id="Desktop"), encoding="utf-8")


def test_scan_refuses_a_folder_with_several_projects_like_the_engine(tmp_path):
    """TcHmiProject6's solution folder holds the project and two backup copies of it (end-to-end test, 2026-12-06):
    the scan merged all three and reported 27 duplicate ids that were not there."""
    _hmi(tmp_path / "Sln" / "Hmi")
    _hmi(tmp_path / "Sln" / "Hmi_backup")
    with pytest.raises(ValueError, match="holds 2 projects: Hmi/Hmi.hmiproj, Hmi_backup/Hmi.hmiproj. Give the folder of ONE project"):
        scan_project(tmp_path / "Sln")


def test_scan_leaves_out_the_pages_of_another_project_below_the_one_it_scans(tmp_path):
    _hmi(tmp_path / "Hmi", ids=("a", "b"))
    _hmi(tmp_path / "Hmi" / "tools" / "backup_before_register", ids=("a", "b"))
    s = scan_project(tmp_path / "Hmi")
    assert s["files"] == 1 and s["duplicate_ids"] == {} and s["project_files"] == ["Hmi.hmiproj"]
    assert "1 more project file(s) below this folder are ignored" in s["notes"]


def test_scan_of_a_solution_folder_with_one_project_scans_that_project(tmp_path):
    _hmi(tmp_path / "Sln" / "Hmi")
    (tmp_path / "Sln" / "Stray.content").write_text(page_src("", root_id="Stray"), encoding="utf-8")
    s = scan_project(tmp_path / "Sln")
    assert [x["file"] for x in s["pages"]] == ["Hmi/Desktop.view"] and s["project_files"] == ["Hmi/Hmi.hmiproj"]
    assert any(n.startswith("project folder: Hmi") for n in s["notes"])


def test_the_not_listed_note_says_when_it_shows_only_the_first_eight(tmp_path):
    _hmi(tmp_path)
    for i in range(10):
        (tmp_path / f"P{i}.content").write_text(page_src("", root_id=f"P{i}"), encoding="utf-8")
    [note] = [n for n in scan_project(tmp_path)["notes"] if "not listed" in n]
    assert note.startswith("11 page file(s)") and "(the first 8)" in note


def test_scan_notes_a_missing_package_list(tmp_path):
    (tmp_path / "Hmi.hmiproj").write_text(hmiproj("<HmiRecent>14.18.55.1</HmiRecent>"), encoding="utf-8")
    (tmp_path / "Desktop.view").write_text(page_src("", root_type=VIEW, root_id="Desktop"), encoding="utf-8")
    s = scan_project(tmp_path)
    assert s["version"]["packages"] == {} and any("No package list" in n for n in s["notes"])


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "Proj"
    (p / "Pages").mkdir(parents=True)
    (p / "Server" / "Extensions").mkdir(parents=True)
    (p / "Proj.hmiproj").write_text(hmiproj('<PackageReference Include="Beckhoff.TwinCAT.HMI.Framework" Version="14.3.500" />'), encoding="utf-8")
    region = (f'<div id="MainRegion" data-tchmi-type="{REGION}" data-tchmi-left="200" data-tchmi-top="72" data-tchmi-width="1720" '
              f'data-tchmi-height="1008" data-tchmi-target-content="Pages/Overview.content"></div>')
    (p / "Desktop.view").write_text(page_src(region, root_type=VIEW, root_id="Desktop", root_attrs=' data-tchmi-width="100" data-tchmi-width-unit="%"'), encoding="utf-8")
    (p / "Pages" / "Overview.content").write_text(page_src(f'<div id="ovw_a" data-tchmi-type="{BTN}"></div>', root_id="Overview"), encoding="utf-8")
    (p / "Pages" / "Alarms.content").write_text(page_src(f'<div id="ovw_a" data-tchmi-type="{BTN}"></div>', root_id="Alarms"), encoding="utf-8")
    (p / "Server" / "Secret.content").write_text(page_src("", root_id="Secret"), encoding="utf-8")
    return p


def test_scan_lists_pages_and_skips_server(project):
    s = scan_project(project)
    assert s["files"] == 3 and sorted(x["file"] for x in s["pages"]) == ["Desktop.view", "Pages/Alarms.content", "Pages/Overview.content"]
    assert "Secret" not in s["all_ids"]


def test_scan_reads_version_and_project_file(project):
    s = scan_project(project)
    assert s["version"]["te2000"] == "1.14" and s["project_files"] == ["Proj.hmiproj"]


def test_scan_reports_regions_with_size_and_target(project):
    r = scan_project(project)["regions"]
    assert len(r) == 1 and r[0]["id"] == "MainRegion" and (r[0]["width"], r[0]["height"]) == (1720.0, 1008.0)
    assert r[0]["target_content"] == "Pages/Overview.content" and r[0]["anchors"] == {"left": "200", "top": "72"}


def test_scan_reports_page_sizes_and_units(project):
    pages = {x["file"]: x for x in scan_project(project)["pages"]}
    assert pages["Desktop.view"]["width"] == 100.0 and pages["Desktop.view"]["width_unit"] == "%"
    assert pages["Pages/Overview.content"]["width"] == 800.0 and pages["Pages/Overview.content"]["controls"] == 2


def test_scan_finds_duplicate_ids(project):
    assert scan_project(project)["duplicate_ids"] == {"ovw_a": ["Pages/Alarms.content", "Pages/Overview.content"]}


def test_scan_notes_missing_project_file_and_regions(tmp_path):
    (tmp_path / "A.content").write_text(page_src(""), encoding="utf-8")
    notes = " ".join(scan_project(tmp_path)["notes"])
    assert "No .hmiproj" in notes and "No TcHmiRegion" in notes


def test_scan_notes_anchor_sized_regions(tmp_path):
    (tmp_path / "Desktop.view").write_text(page_src(f'<div id="R" data-tchmi-type="{REGION}" data-tchmi-left="0" data-tchmi-right="0"></div>', root_type=VIEW), encoding="utf-8")
    assert any("anchors" in n for n in scan_project(tmp_path)["notes"])


def test_registered_files():
    text = hmiproj('<Content Include="Desktop.view">\n<SubType>Content</SubType>\n</Content>\n<Content Include="Pages\\Recipes.content" />\n<Folder Include="Pages" />')
    assert registered_files(text) == {"desktop.view", "pages/recipes.content"}


def test_scan_flags_pages_missing_from_the_project_file(project):
    (project / "Proj.hmiproj").write_text(hmiproj('<PackageReference Include="Beckhoff.TwinCAT.HMI.Framework" Version="14.3.500" />'
                                                  '<Content Include="Desktop.view" /><Content Include="Pages\\Overview.content" />'), encoding="utf-8")
    s = scan_project(project)
    assert {x["file"]: x["in_project_file"] for x in s["pages"]} == {"Desktop.view": True, "Pages/Overview.content": True, "Pages/Alarms.content": False}
    assert any("not listed in Proj.hmiproj" in n and "Pages/Alarms.content" in n for n in s["notes"])


def test_iter_files_and_find_project_files(project):
    assert [f.name for f in iter_files(project)] == ["Desktop.view", "Alarms.content", "Overview.content"]
    assert [f.name for f in find_project_files(project)] == ["Proj.hmiproj"]


def test_collect_ids_can_exclude_the_file_being_rebuilt(project):
    assert "Alarms" in collect_ids(project)
    ids = collect_ids(project, exclude=project / "Pages" / "Alarms.content")
    assert "Alarms" not in ids and "ovw_a" in ids and "MainRegion" in ids


# ---------------------------------------------------------------- manifest

def rows(body):
    return manifest.extract(pg.parse_text(page_src(body)))


def test_no_bindings():
    assert rows(f'<div id="a" data-tchmi-type="{BTN}" data-tchmi-text="50% done"></div>') == []


@pytest.mark.parametrize("value,marker,kind,expr", [
    ("%s%PLC1.MAIN.x%/s%", "s", "server symbol", "PLC1.MAIN.x"),
    ("%s%PLC1.MAIN.x|BindingMode=TwoWay%/s%", "s", "server symbol", "PLC1.MAIN.x|BindingMode=TwoWay"),
    ("%ctrl%Other::Text%/ctrl%", "ctrl", "control property", "Other::Text"),
    ("%l%KEY%/l%", "l", "localisation", "KEY"),
    ("%i%Flag%/i%", "i", "internal symbol", "Flag"),
    ("%pp%Param%/pp%", "pp", "user-control parameter", "Param"),
    ("%tr%TR_Icon%/tr%", "tr", "themed resource", "TR_Icon"),
    ("%zz%thing%/zz%", "zz", "other", "thing"),
])
def test_attribute_binding(value, marker, kind, expr):
    r = rows(f'<div id="a" data-tchmi-type="{BTN}" data-tchmi-text="{value}"></div>')
    assert len(r) == 1 and (r[0]["control"], r[0]["type"], r[0]["attribute"]) == ("a", "TcHmiButton", "data-tchmi-text")
    assert (r[0]["marker"], r[0]["kind"], r[0]["expression"]) == (marker, kind, expr)


def test_nested_function_expression_yields_outer_and_inner():
    r = rows(f'<div id="a" data-tchmi-type="{BTN}" data-tchmi-text="%f%%s%PLC1.MAIN.n%/s% + 1%/f%"></div>')
    assert [(x["marker"], x["expression"]) for x in r] == [("f", "%s%PLC1.MAIN.n%/s% + 1"), ("s", "PLC1.MAIN.n")]


def test_two_bindings_in_one_attribute():
    r = rows(f'<div id="a" data-tchmi-type="{BTN}" data-tchmi-text="%s%A%/s% / %s%B%/s%"></div>')
    assert [x["expression"] for x in r] == ["A", "B"]


def test_bindings_inside_script_blocks():
    trig = ('<script data-tchmi-target-attribute="data-tchmi-trigger" type="application/json">'
            '[{"event": "a.onPressed", "actions": [{"objectType": "WriteToSymbol", "symbolExpression": "%s%PLC1.MAIN.bStart%/s%",'
            ' "value": {"objectType": "Symbol", "symbolExpression": "%ctrl%Other::Text%/ctrl%"}}]}]</script>')
    r = rows(f'<div id="a" data-tchmi-type="{BTN}">{trig}</div>')
    assert [(x["attribute"], x["marker"], x["expression"]) for x in r] == [
        ("data-tchmi-trigger", "s", "PLC1.MAIN.bStart"), ("data-tchmi-trigger", "ctrl", "Other::Text")]


def test_an_expression_used_twice_in_one_attribute_is_one_row_with_its_uses():
    """A Condition trigger names an expression in its test and in its branches (the dosing valve: every %pp% and
    %ctrl% twice); the manifest listed each occurrence (end-to-end test, 2026-12-06)."""
    trig = ('<script data-tchmi-target-attribute="data-tchmi-trigger" type="application/json">'
            '[{"event": "a.onAttached", "actions": [{"objectType": "Condition", "parts": [{"if": [{"compare1": '
            '{"objectType": "Symbol", "symbolExpression": "%pp%Open%/pp%"}, "compare2": {"objectType": "StaticValue", "value": true}}],'
            ' "then": [{"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%Lamp::FillColor%/ctrl%", "value": 1}]},'
            ' {"else": [{"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%Lamp::FillColor%/ctrl%", "value": 2}]}]}]}]</script>')
    r = rows(f'<div id="a" data-tchmi-type="{BTN}" data-tchmi-text="%pp%Open%/pp%">{trig}</div>')
    assert [(x["attribute"], x["expression"], x["uses"]) for x in r] == [
        ("data-tchmi-text", "Open", 1), ("data-tchmi-trigger", "Open", 1), ("data-tchmi-trigger", "Lamp::FillColor", 2)]


def test_bindings_in_invalid_json_block_are_still_found():
    r = rows(f'<div id="a" data-tchmi-type="{BTN}"><script data-tchmi-target-attribute="data-tchmi-x" type="application/json">{{bad %s%PLC1.X%/s%</script></div>')
    assert [x["expression"] for x in r] == ["PLC1.X"]


def test_rows_carry_line_numbers():
    r = rows(f'\n<div id="a" data-tchmi-type="{BTN}" data-tchmi-text="%s%A%/s%"></div>')
    assert r[0]["line"] == 3
