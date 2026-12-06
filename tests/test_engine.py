"""engine.py: one bundle -> every HMI file, all or nothing; and project.add_content_entries."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from conftest import BTN, SYS, page_src
from twincat_visu_mcp.te2000 import engine
from twincat_visu_mcp.te2000.project import add_content_entries, registered_files

HMIPROJ = ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="12.0">\n  <ItemGroup>\n'
           '    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n    </Content>\n'
           '    <Content Include="Pages\\Old.content">\n      <SubType>Content</SubType>\n    </Content>\n'
           '    <Folder Include="Pages" />\n  </ItemGroup>\n</Project>\n')
PACKAGES = '<packages>\n  <package id="Beckhoff.TwinCAT.HMI.Framework" version="14.7.23.0" />\n</packages>'


@pytest.fixture
def project(env):
    root = env["roots"] / "Hmi"
    (root / "Pages").mkdir(parents=True)
    (root / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    (root / "packages.config").write_text(PACKAGES, encoding="utf-8")
    (root / "Desktop.view").write_text(page_src(f'<div id="dsk_Title" data-tchmi-type="{BTN}"></div>', root_type=f"{SYS}.TcHmiView", root_id="Desktop"), encoding="utf-8")
    (root / "Pages" / "Old.content").write_text(page_src("", root_id="Old"), encoding="utf-8")
    return root


def valve_uc():
    return {"dir": "UserControls", "spec": {"file_name": "Valve.usercontrol", "parameters": [{"name": "Title", "type": "String"}, {"name": "Open", "type": "BOOL"}],
            "root": {"props": {"width": 200, "height": 80}},
            "controls": [{"type": "TcHmiTextblock", "id": "Valve_Title", "props": {"text": "%pp%Title%/pp%"}},
                         {"type": "TcHmiRectangle", "id": "Valve_Lamp", "props": {"trigger": [{"event": "%pp%Open%/pp%", "actions": []}]}}]}}


def valves_page(**host_props):
    props = {"left": 10, "top": 10, "width": 200, "height": 80, "target-user-control": "UserControls/Valve.usercontrol",
             "Title": "Valve 1", "Open": "%s%PLC1.GVL.bOpen%/s%"}
    props.update(host_props)
    return {"dir": "Pages", "spec": {"file_name": "Valves.content", "root": {"props": {"width": 800, "height": 480}},
            "controls": [{"type": "TcHmiUserControlHost", "id": "vlv_One", "props": props}]}}


def bundle(*files, name="valves"):
    return {"name": name, "files": list(files)}


# ----------------------------------------------------------------------------------------------- plan

def test_plan_lists_every_output_in_bundle_order(db, project):
    pl = engine.plan(bundle(valves_page(), valve_uc()), project, db)
    assert pl["ok"] and pl["problems"] == []
    assert [(o.path, o.kind, o.action) for o in pl["outputs"]] == [
        ("Pages/Valves.content", "page", "create"),
        ("UserControls/Valve.usercontrol", "user-control", "create"),
        ("UserControls/Valve.usercontrol.json", "user-control-parameters", "create")]
    assert pl["outputs"][2].depends_on == "UserControls/Valve.usercontrol"


def test_plan_writes_nothing(db, project):
    before = sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))
    engine.plan(bundle(valves_page(), valve_uc()), project, db)
    assert sorted(p.relative_to(project).as_posix() for p in project.rglob("*")) == before


def test_parameter_file_points_at_the_projects_framework_schema(db, project):
    pl = engine.plan(bundle(valve_uc()), project, db)
    doc = json.loads(pl["outputs"][1].text)
    # no Packages folder on disk: the solution level is assumed, where TE2000 restores packages (engine stability S2)
    assert doc["$schema"] == "./../../Packages/Beckhoff.TwinCAT.HMI.Framework.14.7.23/runtimes/native1.12-tchmi/Schema/UserControlConfig.Schema.json"
    assert pl["framework_version"] == "14.7.23.0"
    assert [p["propertyName"] for p in doc["parameters"]] == ["Title", "Open"]


def test_parameter_file_has_no_schema_reference_without_packages_config(db, project):
    (project / "packages.config").unlink()
    doc = json.loads(engine.plan(bundle(valve_uc()), project, db)["outputs"][1].text)
    assert "$schema" not in doc


def test_plan_collects_bindings_of_all_files(db, project):
    pl = engine.plan(bundle(valves_page(), valve_uc()), project, db)
    assert {(b["file"], b["marker"]) for b in pl["bindings"]} == {("Valves.content", "s"), ("Valve.usercontrol", "pp")}


def test_host_parameters_are_checked_against_the_bundles_user_control(db, project):
    pl = engine.plan(bundle(valves_page(Titel="x"), valve_uc()), project, db)
    assert not pl["ok"]
    assert any("Pages/Valves.content" in p and "'Titel' is not a parameter" in p for p in pl["problems"])
    assert [o.path for o in pl["outputs"]] == ["UserControls/Valve.usercontrol", "UserControls/Valve.usercontrol.json"]


def test_host_parameters_are_checked_against_a_user_control_already_in_the_project(db, project):
    engine.apply(engine.plan(bundle(valve_uc()), project, db))
    assert engine.plan(bundle(valves_page()), project, db)["ok"]
    pl = engine.plan(bundle(valves_page(Nope=1)), project, db)
    assert any("'Nope' is not a parameter" in p for p in pl["problems"])


def test_ids_must_be_unique_across_the_bundle(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "A.content", "controls": [{"type": "TcHmiButton", "id": "same"}]}}
    b = {"dir": "Pages", "spec": {"file_name": "B.content", "controls": [{"type": "TcHmiButton", "id": "same"}]}}
    pl = engine.plan(bundle(a, b), project, db)
    assert not pl["ok"] and any("Pages/B.content" in p and "already exists" in p for p in pl["problems"])


def test_ids_must_not_clash_with_the_project(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "A.content", "controls": [{"type": "TcHmiButton", "id": "dsk_Title"}]}}
    assert any("already exists" in p for p in engine.plan(bundle(a), project, db)["problems"])


def test_rebuilding_an_existing_page_does_not_clash_with_itself(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_Go"}]}}
    pl = engine.plan(bundle(a), project, db)
    assert pl["ok"] and pl["outputs"][0].action == "replace"


def test_one_bad_file_does_not_hide_the_problems_of_another(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "A.content", "controls": [{"type": "NoSuchControl", "id": "x"}]}}
    b = {"dir": "Pages", "spec": {"file_name": "B.content", "controls": [{"type": "TcHmiButton", "id": "y", "props": {"nope": 1}}]}}
    problems = engine.plan(bundle(a, b), project, db)["problems"]
    assert any(p.startswith("Pages/A.content") for p in problems) and any(p.startswith("Pages/B.content") for p in problems)


def test_target_that_exists_nowhere_is_a_warning(db, project):
    page = {"dir": "Pages", "spec": {"file_name": "Nav.content", "controls": [
        {"type": "TcHmiRegion", "id": "nav_R1", "props": {"target-content": "Pages/Missing.content"}},
        {"type": "TcHmiRegion", "id": "nav_R2", "props": {"target-content": "Pages/Old.content"}},
        {"type": "TcHmiRegion", "id": "nav_R3", "props": {"target-content": "Pages/Nav.content"}},
        {"type": "TcHmiRegion", "id": "nav_R4", "props": {"target-content": "%s%PLC1.MAIN.sPage%/s%"}}]}}
    pl = engine.plan(bundle(page), project, db)
    targets = [f for f in pl["findings"] if f.rule == "TARGET"]
    assert [(f.level, f.control) for f in targets] == [("WARN", "nav_R1")]
    assert pl["ok"]


def test_registration_lists_what_the_project_file_lacks(db, project):
    pl = engine.plan(bundle(valves_page(), valve_uc()), project, db)
    assert pl["registration"]["project_file"] == "Hmi.hmiproj"
    assert pl["registration"]["missing"] == [
        {"path": "Pages/Valves.content", "depends_on": None},
        {"path": "UserControls/Valve.usercontrol", "depends_on": None},
        {"path": "UserControls/Valve.usercontrol.json", "depends_on": "UserControls/Valve.usercontrol"}]


def test_registration_skips_what_is_listed_already(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}}}
    assert engine.plan(bundle(a), project, db)["registration"]["missing"] == []


def test_registration_without_a_project_file(db, project):
    (project / "Hmi.hmiproj").unlink()
    reg = engine.plan(bundle(valve_uc()), project, db)["registration"]
    assert reg["project_file"] is None and reg["missing"] == [] and "no .hmiproj" in reg["note"]


def test_house_prefix_notes_are_passed_on(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "Alarms.content", "controls": [{"type": "TcHmiButton", "id": "Go"}]}}
    pl = engine.plan(bundle(a), project, db, prefix_for=lambda name: "alm" if name == "Alarms.content" else None)
    assert any(f.rule == "PREFIX" and f.control == "Go" for f in pl["findings"])


def test_check_path_sees_every_target_and_can_refuse(db, project):
    seen = []

    def check(p):
        seen.append(p.name)
        return p
    engine.plan(bundle(valves_page(), valve_uc()), project, db, check_path=check)
    assert sorted(seen) == ["Valve.usercontrol", "Valves.content"]

    def refuse(p):
        raise ValueError("outside the allowed folders")
    with pytest.raises(ValueError, match="outside the allowed folders"):
        engine.plan(bundle(valve_uc()), project, db, check_path=refuse)


@pytest.mark.parametrize("bad,message", [
    ("text", "must be an object"),
    ({"files": [{"dir": "Pages", "spec": {"file_name": "A.content"}}]}, "name must be"),
    ({"name": "a b", "files": [{"dir": "Pages", "spec": {"file_name": "A.content"}}]}, "name must be"),
    ({"name": "x"}, "nothing to create"),
        ({"name": "x", "files": "A.content"}, "files must be a list"),
    ({"name": "x", "files": []}, "nothing to create"),
    ({"name": "x", "files": ["A.content"]}, "must be an object with a 'spec'"),
    ({"name": "x", "files": [{"dir": "Pages"}]}, "must be an object with a 'spec'"),
    ({"name": "x", "files": [{"dir": "Pages", "spec": {"file_name": "A.content"}, "extra": 1}]}, "unknown key"),
    ({"name": "x", "extra": 1, "files": [{"dir": "Pages", "spec": {"file_name": "A.content"}}]}, "unknown bundle key"),
    ({"name": "x", "plc": {}, "files": [{"dir": "Pages", "spec": {"file_name": "A.content"}}]}, "unknown bundle key"),
    ({"name": "x", "files": [{"dir": "Pages", "spec": {"file_name": "A.html"}}]}, "must end in one of"),
    ({"name": "x", "files": [{"dir": "Pages", "spec": {"file_name": "GVL_HMI.TcGVL"}}]}, "must end in one of"),
    ({"name": "x", "files": [{"dir": "Pages", "spec": {}}]}, "must end in one of"),
    ({"name": "x", "files": [{"dir": "../Other", "spec": {"file_name": "A.content"}}]}, "inside the HMI project"),
    ({"name": "x", "files": [{"dir": "Pages/../..", "spec": {"file_name": "A.content"}}]}, "inside the HMI project"),
    ({"name": "x", "files": [{"dir": "/abs", "spec": {"file_name": "A.content"}}]}, "inside the HMI project"),
    ({"name": "x", "files": [{"dir": "C:\\Other", "spec": {"file_name": "A.content"}}]}, "inside the HMI project"),
    ({"name": "x", "files": [{"dir": "\\\\server\\share", "spec": {"file_name": "A.content"}}]}, "inside the HMI project"),
    ({"name": "x", "files": [{"dir": "Pages", "spec": {"file_name": "A.content"}}, {"dir": "pages", "spec": {"file_name": "a.content"}}]}, "is also files[0]"),
])
def test_bundles_that_cannot_be_planned(db, project, bad, message):
    with pytest.raises(engine.BundleError) as e:
        engine.plan(bad, project, db)
    assert any(message in p for p in e.value.problems), e.value.problems


def test_bundle_error_lists_every_shape_problem(db, project):
    with pytest.raises(engine.BundleError) as e:
        engine.plan({"name": "a b", "extra": 1, "files": [{"dir": "Pages", "spec": {"file_name": "A.html"}}]}, project, db)
    assert len(e.value.problems) == 3


def test_an_empty_dir_means_the_project_folder(db, project):
    pl = engine.plan(bundle({"dir": "", "spec": {"file_name": "Top.content"}}, {"spec": {"file_name": "Top2.content"}}), project, db)
    assert [o.path for o in pl["outputs"]] == ["Top.content", "Top2.content"]


def test_back_slashes_in_dir(db, project):
    pl = engine.plan(bundle({"dir": "Pages\\Sub", "spec": {"file_name": "A.content"}}), project, db)
    assert pl["outputs"][0].path == "Pages/Sub/A.content"


def test_emitters_cover_the_three_page_kinds():
    assert sorted(engine.EMITTERS) == [".content", ".usercontrol", ".view"]


# ---------------------------------------------------------------------------------------------- apply

def test_apply_writes_every_file(db, project):
    lines = []
    res = engine.apply(engine.plan(bundle(valves_page(), valve_uc()), project, db), progress=lines.append)
    assert res["written"] == ["Pages/Valves.content", "UserControls/Valve.usercontrol", "UserControls/Valve.usercontrol.json"]
    assert res["backups"] == [] and res["registered"] == [] and res["unchanged"] == []
    assert sorted(res["not_in_project_file"]) == ["Pages/Valves.content", "UserControls/Valve.usercontrol", "UserControls/Valve.usercontrol.json"]
    assert (project / "Pages" / "Valves.content").read_text(encoding="utf-8").startswith('<div id="Valves"')
    assert json.loads((project / "UserControls" / "Valve.usercontrol.json").read_text(encoding="utf-8"))["parameters"][1]["name"] == "data-tchmi-open"
    assert [ln[:5] for ln in lines] == ["[1/3]", "[2/3]", "[3/3]"]
    assert not list(project.rglob("*.tmp"))


def test_apply_twice_changes_nothing(db, project):
    b = bundle(valves_page(), valve_uc())
    engine.apply(engine.plan(b, project, db))
    pl = engine.plan(b, project, db)
    assert [o.action for o in pl["outputs"]] == ["unchanged"] * 3
    res = engine.apply(pl)
    assert res["written"] == [] and len(res["unchanged"]) == 3 and res["backups"] == []
    assert not list(project.rglob("*.bak"))


def test_apply_refuses_to_replace_without_overwrite(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_Go"}]}}
    new = {"dir": "Pages", "spec": {"file_name": "New.content"}}
    pl = engine.plan(bundle(a, new), project, db)
    before = (project / "Pages" / "Old.content").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="would be replaced: Pages/Old.content"):
        engine.apply(pl)
    assert (project / "Pages" / "Old.content").read_text(encoding="utf-8") == before
    assert not (project / "Pages" / "New.content").exists()


def test_apply_with_overwrite_keeps_a_backup(db, project, env):
    a = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_Go"}]}}
    before = (project / "Pages" / "Old.content").read_text(encoding="utf-8")
    res = engine.apply(engine.plan(bundle(a), project, db), overwrite=True)
    assert res["backups"] == ["Pages/Old.content"]
    copy = Path(res["backup_folder"]) / "files" / "Pages" / "Old.content"
    assert copy.read_text(encoding="utf-8") == before and env["data"] in copy.parents
    assert not list(project.rglob("*.bak"))
    assert "old_Go" in (project / "Pages" / "Old.content").read_text(encoding="utf-8")


def test_apply_refuses_a_plan_with_problems(db, project):
    good = {"dir": "Pages", "spec": {"file_name": "Good.content"}}
    bad = {"dir": "Pages", "spec": {"file_name": "Bad.content", "controls": [{"type": "NoSuchControl", "id": "x"}]}}
    with pytest.raises(ValueError, match="Nothing written"):
        engine.apply(engine.plan(bundle(good, bad), project, db))
    assert not (project / "Pages" / "Good.content").exists()


def test_apply_rolls_back_when_a_write_fails(db, project, monkeypatch):
    a = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_Go"}]}}
    b = {"dir": "Pages", "spec": {"file_name": "New1.content"}}
    c = {"dir": "Pages", "spec": {"file_name": "New2.content"}}
    pl = engine.plan(bundle(a, b, c), project, db)
    before = (project / "Pages" / "Old.content").read_text(encoding="utf-8")
    real = engine._write_bytes

    def flaky(path, data):
        if path.name == "New2.content":
            raise OSError("disk full")
        real(path, data)
    monkeypatch.setattr(engine, "_write_bytes", flaky)
    with pytest.raises(ValueError, match="every file was put back"):
        engine.apply(pl, overwrite=True)
    assert (project / "Pages" / "Old.content").read_text(encoding="utf-8") == before
    assert not (project / "Pages" / "New1.content").exists() and not (project / "Pages" / "New2.content").exists()
    assert not (project / "Pages" / "Old.content.bak").exists()


def test_apply_register_adds_the_entries_and_keeps_a_backup(db, project):
    res = engine.apply(engine.plan(bundle(valves_page(), valve_uc()), project, db), register=True)
    assert res["registered"] == ["Pages\\Valves.content", "UserControls\\Valve.usercontrol", "UserControls\\Valve.usercontrol.json"]
    assert res["not_in_project_file"] == [] and "Hmi.hmiproj" in res["backups"]
    text = (project / "Hmi.hmiproj").read_text(encoding="utf-8")
    assert {"pages/valves.content", "usercontrols/valve.usercontrol", "usercontrols/valve.usercontrol.json"} <= registered_files(text)
    assert "<DependentUpon>UserControls\\Valve.usercontrol</DependentUpon>" in text
    assert (Path(res["backup_folder"]) / "files" / "Hmi.hmiproj").read_text(encoding="utf-8") == HMIPROJ
    assert engine.plan(bundle(valves_page(), valve_uc()), project, db)["registration"]["missing"] == []


def test_apply_register_keeps_bom_and_windows_line_ends(db, project):
    (project / "Hmi.hmiproj").write_bytes(b"\xef\xbb\xbf" + HMIPROJ.replace("\n", "\r\n").encode("utf-8"))
    engine.apply(engine.plan(bundle({"dir": "Pages", "spec": {"file_name": "A.content"}}), project, db), register=True)
    raw = (project / "Hmi.hmiproj").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.count(b"\r\n") == raw.count(b"\n") and b'<Content Include="Pages\\A.content">\r\n' in raw


def test_apply_register_with_nothing_missing_does_not_touch_the_project_file(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_Go"}]}}
    res = engine.apply(engine.plan(bundle(a), project, db), overwrite=True, register=True)
    assert res["registered"] == [] and "Hmi.hmiproj" not in res["backups"]
    assert (project / "Hmi.hmiproj").read_text(encoding="utf-8") == HMIPROJ


def test_apply_register_without_a_project_file_still_writes_the_pages(db, project):
    (project / "Hmi.hmiproj").unlink()
    lines = []
    res = engine.apply(engine.plan(bundle({"dir": "Pages", "spec": {"file_name": "A.content"}}), project, db), register=True, progress=lines.append)
    assert res["written"] == ["Pages/A.content"] and res["registered"] == []
    assert "skipped" in lines[-1]


def test_apply_writes_utf8_and_unix_line_ends_for_pages(db, project):
    a = {"dir": "Pages", "spec": {"file_name": "A.content", "controls": [{"type": "TcHmiTextblock", "id": "a_T", "props": {"text": "Füllstand °C"}}]}}
    engine.apply(engine.plan(bundle(a), project, db))
    raw = (project / "Pages" / "A.content").read_bytes()
    assert "Füllstand °C".encode("utf-8") in raw and b"\r" not in raw and not raw.startswith(b"\xef\xbb\xbf")


def test_public_plan_is_plain_data(db, project):
    pl = engine.plan(bundle(valves_page(), valve_uc()), project, db)
    pub = engine.public_plan(pl, with_text=False)
    json.dumps(pub)
    assert "text" not in pub["outputs"][0] and pub["outputs"][0]["bytes"] > 0 and pub["ok"] is True
    assert "text" in engine.public_plan(pl)["outputs"][0]


# ------------------------------------------------------------------------- project.add_content_entries

def test_entries_go_after_the_last_content_entry():
    new, added = add_content_entries(HMIPROJ, [("Pages/New.content", None)])
    assert added == ["Pages\\New.content"]
    assert new == HMIPROJ.replace('    <Folder Include="Pages" />',
                                  '    <Content Include="Pages\\New.content">\n      <SubType>Content</SubType>\n    </Content>\n    <Folder Include="Pages" />')


def test_dependent_entry():
    new, _ = add_content_entries(HMIPROJ, [("UC/V.usercontrol.json", "UC/V.usercontrol")])
    assert ('    <Content Include="UC\\V.usercontrol.json">\n      <SubType>Content</SubType>\n'
            '      <DependentUpon>UC\\V.usercontrol</DependentUpon>\n    </Content>\n') in new


@pytest.mark.parametrize("entry", ["Desktop.view", "desktop.VIEW", "Pages/Old.content", "Pages\\Old.content", "pages\\old.content"])
def test_listed_entries_are_left_alone(entry):
    assert add_content_entries(HMIPROJ, [(entry, None)]) == (HMIPROJ, [])


def test_the_same_entry_twice_is_added_once():
    new, added = add_content_entries(HMIPROJ, [("A.content", None), ("a.content", None), ("B.content", None)])
    assert added == ["A.content", "B.content"] and new.count('Include="A.content"') == 1 and new.count('Include="a.content"') == 0


def test_windows_line_ends_are_kept():
    new, _ = add_content_entries(HMIPROJ.replace("\n", "\r\n"), [("A.content", None)])
    assert "\r\n".join(['    <Content Include="A.content">', "      <SubType>Content</SubType>", "    </Content>", ""]) in new
    assert new.count("\n") == new.count("\r\n")


def test_self_closing_entries_are_recognised():
    text = '<Project>\n  <ItemGroup>\n    <Content Include="A.content" />\n  </ItemGroup>\n</Project>'
    new, added = add_content_entries(text, [("B.content", None), ("A.content", None)])
    assert added == ["B.content"]
    assert new == ('<Project>\n  <ItemGroup>\n    <Content Include="A.content" />\n    <Content Include="B.content">\n'
                   '      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>')


def test_project_file_without_content_entries_uses_the_item_group():
    new, added = add_content_entries("<Project>\n  <ItemGroup>\n  </ItemGroup>\n</Project>", [("A.content", None)])
    assert added == ["A.content"]
    assert new == "<Project>\n  <ItemGroup>\n    <Content Include=\"A.content\">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>"


def test_project_file_without_an_anchor_is_not_guessed_at():
    with pytest.raises(ValueError, match="Solution Explorer"):
        add_content_entries("<Project>\n</Project>", [("A.content", None)])


def test_nothing_to_add_returns_the_text_untouched():
    assert add_content_entries(HMIPROJ, []) == (HMIPROJ, [])


def test_result_is_still_well_formed_xml():
    import xml.dom.minidom
    new, _ = add_content_entries(HMIPROJ, [("Pages/A.content", None), ("UC/V.usercontrol", None), ("UC/V.usercontrol.json", "UC/V.usercontrol")])
    xml.dom.minidom.parseString(new)


# ------------------------------------------------------ adversarial review 2026-12-06, batch 1 (engine 1.2)

def _hmi(folder, hmiproj=HMIPROJ):
    (folder / "Pages").mkdir(parents=True)
    (folder / (folder.name + ".hmiproj")).write_text(hmiproj, encoding="utf-8")
    (folder / "packages.config").write_text(PACKAGES, encoding="utf-8")
    return folder


def _page(name="Dose.content", directory="Pages", ids=("dos_Go",)):
    return {"dir": directory, "spec": {"file_name": name, "controls": [{"type": "TcHmiButton", "id": i} for i in ids]}}


def test_solution_folder_with_one_project_is_re_rooted_and_named(db, env):
    sol = env["roots"] / "Sol"
    hmi = _hmi(sol / "DrumHmi")
    pl = engine.plan(bundle(_page()), sol, db)
    assert pl["ok"] and [o.path for o in pl["outputs"]] == ["DrumHmi/Pages/Dose.content"]
    assert pl["project_dir"] == str(hmi.resolve()) and "project folder: DrumHmi" in pl["registration"]["note"]
    assert pl["registration"]["missing"] == [{"path": "Pages/Dose.content", "depends_on": None}]
    res = engine.apply(pl, register=True)
    assert (hmi / "Pages" / "Dose.content").is_file() and not (sol / "Pages").exists()
    assert res["registered"] == ["Pages\\Dose.content"] and res["not_in_project_file"] == []


def test_user_control_in_a_re_rooted_project_keeps_project_relative_names(db, env):
    sol = env["roots"] / "Sol"
    hmi = _hmi(sol / "DrumHmi")
    pl = engine.plan(bundle(valves_page(), valve_uc()), sol, db)
    assert pl["ok"], pl["problems"]
    assert pl["outputs"][2].depends_on == "DrumHmi/UserControls/Valve.usercontrol"
    assert {"path": "UserControls/Valve.usercontrol.json", "depends_on": "UserControls/Valve.usercontrol"} in pl["registration"]["missing"]
    assert not [f for f in pl["findings"] if f.rule == "TARGET"]


def test_several_projects_below_the_folder_are_refused(db, env):
    sol = env["roots"] / "Machines"
    _hmi(sol / "Archive_OldLine")
    _hmi(sol / "DrumFiller")
    with pytest.raises(engine.BundleError) as e:
        engine.plan(bundle(_page()), sol, db)
    assert "holds 2 projects" in e.value.problems[0] and "Archive_OldLine" in e.value.problems[0] and "DrumFiller" in e.value.problems[0]


def test_project_file_in_the_folder_wins_over_deeper_ones(db, project):
    _hmi(project / "Samples" / "Old")
    pl = engine.plan(bundle(_page()), project, db)
    assert pl["ok"] and pl["project_dir"] == str(project.resolve()) and "ignored" in pl["registration"]["note"]
    assert [o.path for o in pl["outputs"]] == ["Pages/Dose.content"]


def test_two_project_files_in_one_folder_are_refused(db, project):
    (project / "Second.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    with pytest.raises(engine.BundleError, match="holds 2 project files"):
        engine.plan(bundle(_page()), project, db)


def test_folder_name_with_ampersand_and_brackets_keeps_the_project_file_well_formed(db, project):
    b = bundle(_page("Alarm.content", "Pumps & Valves", ("pv_Go",)), _page("Legacy.content", "Pages (old)", ("po_Go",)))
    res = engine.apply(engine.plan(b, project, db), register=True)
    text = (project / "Hmi.hmiproj").read_text(encoding="utf-8")
    assert 'Include="Pumps &amp; Valves\\Alarm.content"' in text and 'Include="Pages %28old%29\\Legacy.content"' in text
    assert [e.get("Include") for e in ET.fromstring(text).iter("Content")][-2:] == ["Pumps & Valves\\Alarm.content", "Pages %28old%29\\Legacy.content"]
    assert res["not_in_project_file"] == []
    assert engine.plan(b, project, db)["registration"]["missing"] == []          # recognised on the next plan: no second entry


def test_two_outputs_for_one_path_are_a_problem(db, env):
    ext = env["roots"] / "Ext"
    ext.mkdir()
    (ext / "Ext.hmiextproj").write_text(HMIPROJ.replace('"Desktop.view"', '"Manifest.json"'), encoding="utf-8")
    (ext / "Manifest.json").write_text('{"modules": []}', encoding="utf-8")
    pl = engine.plan({"name": "c", "controls": [{"name": "DosingGauge", "dir": "Gauges"}, {"name": "LevelGauge", "dir": "Gauges"}]}, ext, db)
    assert not pl["ok"] and any("Gauges/Description.json would be written twice" in p for p in pl["problems"])
    with pytest.raises(ValueError, match="Nothing written"):
        engine.apply(pl)
    assert not (ext / "Gauges").exists()


def test_several_framework_projects_are_refused(db, env):
    top = env["roots"] / "Top"
    for n in ("A", "B"):
        (top / n).mkdir(parents=True)
        (top / n / f"{n}.hmiextproj").write_text(HMIPROJ, encoding="utf-8")
    pl = engine.plan({"name": "c", "controls": [{"name": "DosingGauge"}]}, top, db)
    assert not pl["ok"] and "holds 2 projects" in pl["problems"][0]


def test_the_original_survives_two_overwrites_and_no_bak_is_left_in_the_project(db, project):
    target = project / "Pages" / "Old.content"
    original = target.read_bytes()
    first = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_A"}]}}
    second = {"dir": "Pages", "spec": {"file_name": "Old.content", "root": {"id": "Old"}, "controls": [{"type": "TcHmiButton", "id": "old_B"}]}}
    r1 = engine.apply(engine.plan(bundle(first), project, db), overwrite=True)
    after_first = target.read_bytes()
    r2 = engine.apply(engine.plan(bundle(second), project, db), overwrite=True)
    assert r1["backup_folder"] != r2["backup_folder"]
    assert (Path(r1["backup_folder"]) / "files" / "Pages" / "Old.content").read_bytes() == original
    assert (Path(r2["backup_folder"]) / "files" / "Pages" / "Old.content").read_bytes() == after_first
    assert not list(project.rglob("*.bak")) and not list(project.rglob("*.tmp"))


def test_a_failing_project_file_write_rolls_everything_back(db, project, monkeypatch):
    before = {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*") if p.is_file()}
    pl = engine.plan(bundle(valves_page(), valve_uc()), project, db)
    real = engine._write_bytes

    def locked(path, data):
        if path.name == "Hmi.hmiproj":
            raise PermissionError("being used by another process")
        real(path, data)
    monkeypatch.setattr(engine, "_write_bytes", locked)
    with pytest.raises(ValueError, match="Nothing kept .* step 4 of 4"):
        engine.apply(pl, register=True)
    after = {p.relative_to(project).as_posix(): p.read_bytes() for p in project.rglob("*") if p.is_file()}
    assert after == before


def test_a_project_file_that_cannot_take_entries_stops_before_anything_is_written(db, project):
    (project / "Hmi.hmiproj").write_text("<Project>\n</Project>\n", encoding="utf-8")
    pl = engine.plan(bundle(_page()), project, db)
    with pytest.raises(ValueError, match="Nothing written - Hmi.hmiproj"):
        engine.apply(pl, register=True)
    assert not (project / "Pages" / "Dose.content").exists()


def test_commented_out_entry_is_not_listed_and_new_entries_go_outside_the_comment():
    text = HMIPROJ.replace('    <Folder Include="Pages" />',
                           '    <!-- removed: <Content Include="Pages\\Gone.content"><SubType>Content</SubType></Content> -->\n    <Folder Include="Pages" />')
    assert "pages/gone.content" not in registered_files(text)
    new, added = add_content_entries(text, [("Pages/Gone.content", None), ("Pages/New.content", None)])
    assert added == ["Pages\\Gone.content", "Pages\\New.content"]
    assert [e.get("Include") for e in ET.fromstring(new).iter("Content")] == ["Desktop.view", "Pages\\Old.content", "Pages\\Gone.content", "Pages\\New.content"]


def test_designer_escapes_are_recognised_as_listed():
    text = HMIPROJ.replace('Include="Pages\\Old.content"', 'Include="Pages %28old%29\\Recipe &amp; Batch.content"')
    assert "pages (old)/recipe & batch.content" in registered_files(text)
    assert add_content_entries(text, [("Pages (old)/Recipe & Batch.content", None)]) == (text, [])


@pytest.mark.parametrize("path", ["a (b)/x.content", "a & b/x.content", "50%/x.content", "it's/x;y@z.content", "q?*$/x.content", 'a"b<c>/x.content'])
def test_item_escape_round_trips_and_stays_well_formed(path):
    from twincat_visu_mcp.te2000.project import item_escape, item_unescape
    assert item_unescape(item_escape(path)) == path
    ET.fromstring(f'<P><Content Include="{item_escape(path)}" /></P>')
