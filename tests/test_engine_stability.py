"""Engine stability S1-S4: the Designer questions answered from the public projects, and what a real project on
Ryan's PC needs from the engine.

  S1  every page listed in tchmiconfig.json content / userControls / views, in the Designer's 14.x entry form
  S2  schema references that reach the Packages folder really on disk (solution level on Ryan's PC)
  S3  a file held open by another program: named, with what to do; nothing kept
  S4  code-behind files checked against the pages: a handler or Controls.get for a control on no page

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  Designer check M3 (engine 1.9): a bundle's theme goes into the active theme, here the framework's
                   Base (no activeTheme), so the S2 theme file is Themes/Base/Base.theme.
"""
import json
from pathlib import Path

import pytest

from conftest import BTN, SYS, page_src
from twincat_visu_mcp import server
from twincat_visu_mcp.te2000 import engine
from twincat_visu_mcp.te2000 import formats as fm
from twincat_visu_mcp.te2000.project import code_behind_refs, scan_project

HMIPROJ = ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="4.0">\n  <ItemGroup>\n'
           '    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>\n')
PACKAGES = '<packages>\n  <package id="Beckhoff.TwinCAT.HMI.Framework" version="14.7.23.0" />\n</packages>'
FW = "Beckhoff.TwinCAT.HMI.Framework.14.7.23"


@pytest.fixture
def sln(env):
    """TcHmiProject6's layout: <solution>/<project>/<project>.hmiproj, and the packages at solution level."""
    solution = env["roots"] / "Sln"
    hmi = solution / "Hmi"
    (hmi / "Properties").mkdir(parents=True)
    (solution / "Sln.sln").write_text("", encoding="utf-8")
    (solution / "Packages" / FW).mkdir(parents=True)
    (hmi / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    (hmi / "packages.config").write_text(PACKAGES, encoding="utf-8")
    (hmi / "Desktop.view").write_text(page_src(f'<div id="MainRegion" data-tchmi-type="{SYS}.TcHmiRegion"></div>',
                                               root_type=f"{SYS}.TcHmiView", root_id="Desktop"), encoding="utf-8")
    config = {"languages": {}, "dependencyFiles": [], "themes": {},
              "content": [{"url": "Pages/Alarms.content", "preload": False, "keepAlive": True, "loadSync": False, "preloadBindings": False},
                          {"url": "Pages/Zones.content", "preload": False, "keepAlive": False, "loadSync": False, "preloadBindings": False}],
              "userControls": [], "views": [{"url": "Desktop.view", "preload": False, "keepAlive": False, "preloadBindings": False}]}
    (hmi / "Properties" / "tchmiconfig.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    return hmi


def page(name, *controls, folder="Pages"):
    return {"dir": folder, "spec": {"file_name": name, "root": {"props": {"width": 400, "height": 300}}, "controls": list(controls)}}


def button(cid):
    return {"type": "TcHmiButton", "id": cid, "props": {"left": 0, "top": 0, "width": 100, "height": 50}}


UC = {"dir": "UserControls", "spec": {"file_name": "Card.usercontrol", "root": {"props": {"width": 200, "height": 100}},
                                      "controls": [button("Card_Go")], "parameters": [{"name": "Title", "type": "String"}]}}


# --------------------------------------------------------------------------------------------- S1: page lists

def test_add_page_writes_the_designers_entry_for_each_page_type():
    cfg = {}
    assert fm.add_page(cfg, "Pages/B.content") and fm.add_page(cfg, "UserControls/Card.usercontrol") and fm.add_page(cfg, "Second.view")
    assert cfg == {"content": [{"url": "Pages/B.content", "preload": False, "keepAlive": False, "loadSync": False, "preloadBindings": False}],
                   "userControls": [{"url": "UserControls/Card.usercontrol"}],
                   "views": [{"url": "Second.view", "preload": False, "keepAlive": False, "preloadBindings": False}]}


def test_add_page_keeps_a_sorted_list_sorted_and_appends_to_any_other():
    cfg = {"content": [{"url": "Pages/A.content"}, {"url": "pages/c.content"}]}
    assert fm.add_page(cfg, "Pages/B.content")                              # between A and c, case ignored
    assert fm.add_page(cfg, "Pages/D.content")                              # after the last one
    assert [e["url"] for e in cfg["content"]] == ["Pages/A.content", "Pages/B.content", "pages/c.content", "Pages/D.content"]
    unsorted = {"content": [{"url": "Pages/Z.content"}, {"url": "Pages/A.content"}]}
    assert fm.add_page(unsorted, "Pages/M.content") and unsorted["content"][-1]["url"] == "Pages/M.content"
    odd = {"content": ["Pages/A.content", {"url": "Pages/C.content"}]}       # not every entry an object: append
    assert fm.add_page(odd, "Pages/B.content") and odd["content"][-1] == {"url": "Pages/B.content", "preload": False,
                                                                          "keepAlive": False, "loadSync": False, "preloadBindings": False}


def test_add_page_leaves_what_it_does_not_add():
    cfg = {"content": [{"url": "Pages\\A.content"}], "views": {"not": "a list"}}
    assert not fm.add_page(cfg, "pages/a.content")                          # listed already (any case, any slash)
    assert not fm.add_page(cfg, "Main.view") and cfg["views"] == {"not": "a list"}
    assert not fm.add_page(cfg, "Parts/Header.partial")                     # no list for this type
    assert cfg == {"content": [{"url": "Pages\\A.content"}], "views": {"not": "a list"}}


def test_the_engine_lists_new_pages_in_tchmiconfig_with_register(db, sln):
    pl = engine.plan({"name": "s1", "files": [page("Valves.content", button("vlv_Go")), UC]}, sln, db)
    assert pl["ok"]
    changes = pl["registration"]["config"][0]["changes"]
    assert changes == ["content: Pages/Valves.content", "userControls: UserControls/Card.usercontrol"]
    engine.apply(pl, register=True)
    cfg = json.loads((sln / "Properties" / "tchmiconfig.json").read_text(encoding="utf-8"))
    assert [e["url"] for e in cfg["content"]] == ["Pages/Alarms.content", "Pages/Valves.content", "Pages/Zones.content"]
    assert cfg["content"][0]["keepAlive"] is True                           # an existing entry keeps its flags
    assert cfg["userControls"] == [{"url": "UserControls/Card.usercontrol"}]
    again = engine.plan({"name": "s1", "files": [page("Valves.content", button("vlv_Go")), UC]}, sln, db)
    assert again["registration"]["config"] == []                            # listed now: nothing more to add


def test_without_register_the_page_list_is_left_alone(db, sln):
    before = (sln / "Properties" / "tchmiconfig.json").read_bytes()
    engine.apply(engine.plan({"name": "s1", "files": [page("Valves.content", button("vlv_Go"))]}, sln, db))
    assert (sln / "Properties" / "tchmiconfig.json").read_bytes() == before


# ------------------------------------------------------------------------------------- S2: schema references

def test_packages_location_finds_the_packages_folder_on_disk(tmp_path):
    solution, project = tmp_path / "Sln", tmp_path / "Sln" / "Hmi"
    project.mkdir(parents=True)
    (solution / "Packages" / FW).mkdir(parents=True)
    assert fm.packages_location(project, "14.7.23.0") == "../Packages"      # solution level, as on Ryan's PC
    (project / "Packages" / FW).mkdir(parents=True)
    assert fm.packages_location(project, "14.7.23") == "Packages"           # the nearest one with this version wins
    assert fm.packages_location(solution, "14.7.23") == "Packages"


def test_packages_location_takes_any_beckhoff_package_folder_when_the_version_is_missing(tmp_path):
    project = tmp_path / "Sln" / "Hmi"
    project.mkdir(parents=True)
    (tmp_path / "Sln" / "Packages" / "Beckhoff.TwinCAT.HMI.Controls.14.9.10").mkdir(parents=True)
    (project / "Packages" / "SomethingElse").mkdir(parents=True)            # a Packages folder without Beckhoff packages
    assert fm.packages_location(project, "14.7.23") == "../Packages"
    assert fm.packages_location(project, None) == "../Packages"


def test_packages_location_without_packages_on_disk(tmp_path):
    project = tmp_path / "Sln" / "Hmi"
    project.mkdir(parents=True)
    assert fm.packages_location(project, "14.7.23") == "../Packages"        # the solution level, where TE2000 restores
    (project / "Hmi.sln").write_text("", encoding="utf-8")
    assert fm.packages_location(project, "14.7.23") == "Packages"           # the folder given is the solution folder


def test_framework_folder_drops_trailing_zero_parts():
    assert fm.framework_folder("14.7.23.0") == FW and fm.framework_folder("14.3.500") == "Beckhoff.TwinCAT.HMI.Framework.14.3.500"
    assert fm.framework_folder("14.7.23.5") == "Beckhoff.TwinCAT.HMI.Framework.14.7.23.5"


def test_schema_ref_with_the_packages_at_solution_level():
    assert fm.schema_ref("Themes/Dark", "14.7.23", "T.json", "../Packages") == f"./../../../Packages/{FW}/runtimes/native1.12-tchmi/Schema/T.json"
    assert fm.schema_ref("", "14.7.23", "T.json", "../Packages/") == f"./../Packages/{FW}/runtimes/native1.12-tchmi/Schema/T.json"


def test_new_files_of_a_bundle_reach_the_solutions_packages(db, sln):
    theme = {"name": "Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#222222"}}}}
    pl = engine.plan({"name": "s2", "files": [UC], "localization": {"de": {"A": "a"}}, "theme": theme}, sln, db)
    texts = {o.path: o.text for o in pl["outputs"]}
    tail = f"Packages/{FW}/runtimes/native1.12-tchmi/Schema/"
    assert json.loads(texts["UserControls/Card.usercontrol.json"])["$schema"] == f"./../../{tail}UserControlConfig.Schema.json"
    assert json.loads(texts["Localization/de.localization"])["$schema"] == f"./../../{tail}LocalizationDescription.Schema.json"
    assert json.loads(texts["Themes/Base/Base.theme"])["$schema"] == f"./../../../{tail}ThemeDescription.Schema.json"
    for path, text in texts.items():                                        # each one resolves to the real folder
        if path.endswith((".json", ".localization", ".theme")) and "$schema" in text:
            ref = json.loads(text)["$schema"]
            assert (sln / path).parent.joinpath(ref).resolve().parent.parent.parent.parent == (sln.parent / "Packages" / FW).resolve()


def test_build_page_reaches_the_solutions_packages_too(db, sln):
    data = json.loads(server.te2000_build_page(server.BuildIn(project_root=str(sln), relative_dir="UserControls", spec=UC["spec"],
                                                              response_format="json")))
    assert json.loads(data["parameter_file"]["text"])["$schema"].startswith(f"./../../Packages/{FW}/")


# ------------------------------------------------------------------------------------- S3: a file held open

def _hold(monkeypatch, name, exc):
    real = engine._write_bytes

    def write(path, data):
        if path.name == name:
            raise exc
        real(path, data)
    monkeypatch.setattr(engine, "_write_bytes", write)


@pytest.mark.parametrize("exc", [PermissionError(13, "Permission denied"), OSError(22, "Invalid argument")])
def test_a_file_held_open_is_named_with_what_to_do(db, sln, monkeypatch, exc):
    before = {p.relative_to(sln).as_posix(): p.read_bytes() for p in sln.rglob("*") if p.is_file()}
    pl = engine.plan({"name": "s3", "files": [page("Valves.content", button("vlv_Go"))]}, sln, db)
    _hold(monkeypatch, "tchmiconfig.json", exc)
    with pytest.raises(ValueError) as e:
        engine.apply(pl, register=True)
    text = str(e.value)
    assert text.startswith("Nothing kept - writing Properties/tchmiconfig.json failed at step 2 of 3 and every file was put back")
    held = "is held open by another program (TcXaeShell with the project open, an editor or a virus scanner)"
    assert (held in text) is isinstance(exc, PermissionError)               # only a refused write gets the hint
    assert {p.relative_to(sln).as_posix(): p.read_bytes() for p in sln.rglob("*") if p.is_file()} == before


def test_a_windows_sharing_violation_counts_as_held_open():
    err = OSError("The process cannot access the file because it is being used by another process")
    err.winerror = 32                                                       # as Windows reports a sharing violation
    assert engine._held_open(err) and engine._held_open(PermissionError()) and not engine._held_open(OSError(28, "No space left"))


def test_build_page_names_a_file_held_open(db, sln, monkeypatch):
    import twincat_visu_mcp.server as srv

    def refuse(path, text):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(srv, "atomic_write_text", refuse)
    with pytest.raises(Exception) as e:
        server.te2000_build_page(server.BuildIn(project_root=str(sln), relative_dir="Pages", spec=page("Valves.content", button("vlv_Go"))["spec"],
                                                write=True))
    assert "Nothing kept - writing Valves.content failed" in str(e.value) and "is held open by another program" in str(e.value)
    assert not (sln / "Pages" / "Valves.content").exists()


# ------------------------------------------------------------------------------ S4: code-behind against pages

CODE = """// generated
import { EventProvider, Controls } from 'tchmi';
EventProvider.register("vlv_Reset.onPressed", (e, data) => { Log.info('reset'); });
TcHmi.EventProvider.register('onInitialized', function (e, data) { });
TcHmi.EventProvider.register(`dsk_${name}.onPressed`, () => {});
const lamp = TcHmi.Controls.get('vlv_Lamp');
const known = TcHmi.Controls.get("MainRegion");
const odd = TcHmi.Controls.get('%ctx%owner::Id%/ctx%');
"""


def test_code_behind_refs_reads_handlers_and_controls_get(tmp_path):
    (tmp_path / "CodeBehind.ts").write_text(CODE, encoding="utf-8")
    (tmp_path / "CodeBehind.js").write_text("TcHmi.Controls.get('only_in_js');", encoding="utf-8")       # compiled copy of the .ts
    (tmp_path / "Other.js").write_text("TcHmi.EventProvider.register('btn_Go.onPressed', f);", encoding="utf-8")
    (tmp_path / "Types.d.ts").write_text("TcHmi.Controls.get('in_d_ts');", encoding="utf-8")
    (tmp_path / "Packages").mkdir()
    (tmp_path / "Packages" / "lib.js").write_text("TcHmi.Controls.get('in_packages');", encoding="utf-8")
    refs = code_behind_refs(tmp_path, [])
    assert [(r["file"], r["line"], r["control"], r["use"]) for r in refs] == [
        ("CodeBehind.ts", 3, "vlv_Reset", "onPressed"), ("CodeBehind.ts", 6, "vlv_Lamp", "Controls.get"),
        ("CodeBehind.ts", 7, "MainRegion", "Controls.get"), ("Other.js", 1, "btn_Go", "onPressed")]


def test_code_behind_refs_leaves_out_other_projects_and_large_files(tmp_path, monkeypatch):
    from twincat_visu_mcp.te2000 import project as pj
    (tmp_path / "Backup").mkdir()
    (tmp_path / "Backup" / "Old.ts").write_text("TcHmi.Controls.get('x');", encoding="utf-8")
    (tmp_path / "Big.js").write_text("TcHmi.Controls.get('y');" + " " * 100, encoding="utf-8")
    monkeypatch.setattr(pj, "CODE_FILE_LIMIT", 50)
    assert code_behind_refs(tmp_path, [(tmp_path / "Backup").resolve()]) == []


def test_scan_project_names_a_handler_for_a_control_on_no_page(env, sln):
    (sln / "CodeBehindValves.ts").write_text(CODE, encoding="utf-8")
    s = scan_project(sln)
    assert [(c["control"], c["found"]) for c in s["code_behind"]] == [("vlv_Reset", False), ("vlv_Lamp", False), ("MainRegion", True)]
    assert "CodeBehindValves.ts:3: a handler for vlv_Reset.onPressed, but no page of the project has a control 'vlv_Reset'" in s["notes"]
    assert "CodeBehindValves.ts:6: Controls.get('vlv_Lamp'), but no page of the project has a control 'vlv_Lamp'" in s["notes"]
    md = server.te2000_scan_project(server.ScanIn(root=str(sln)))
    assert "- note: CodeBehindValves.ts:3: a handler for vlv_Reset.onPressed" in md
