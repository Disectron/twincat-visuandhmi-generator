"""The tools of the local CI run (tools/plugin_smoke.py, tools/engine_proof.py), and proof that the package
sweep (test_package_sweep.py) finds what is wrong.

Everything here runs without Beckhoff's packages and without internet: the plugin smoke test starts the real
launcher with --inherit-pythonpath (the dependencies come from where they are), the engine proof and the sweep
use the synthetic packages of conftest.py. The sweep's own run against the real packages is in
test_package_sweep.py; here defects are planted into the synthetic packages and each check must name them.

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  plugin_smoke 1.1: --no-site, where mcp comes from, the pywin32 probe after a failed start.
  1.2  2026-12-06  engine_proof 1.1 (the project the .sln lists, --hmi-project); sweep 1.1 (two controls with
                   one short name, types only function descriptions use).
  1.3  2026-12-06  sweep 1.2: the Function actions of the built-in examples through the engine's rule - clean on
                   the synthetic packages, and a planted description with another parameter count and one with
                   another letter case are named; with TcHmi.Functions.Beckhoff described, a call into it that
                   nothing describes is named (the engine's namespace rule).
  1.4  2026-12-06  engine_proof 1.2: nine steps (R1 score, S2 schema references and the record for
                   tools/designer_check.py; tests/test_release_gate.py holds their tests).
  1.5  2026-12-06  engine_proof 1.3: a file in .engineering_servers held open by TcXaeShell's running server
                   (TcHmiSrv.lock) is left out and named; held open anywhere else, the proof stops with what to close.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from conftest import write_packages

REPO = Path(__file__).resolve().parent.parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def smoke():
    return load("plugin_smoke")


@pytest.fixture(scope="module")
def proof():
    return load("engine_proof")


# ------------------------------------------------------------------------------------------------ plugin_smoke

def test_the_copy_takes_exactly_the_tracked_files(smoke, tmp_path, monkeypatch):
    root, dest = tmp_path / "repo", tmp_path / "copy"
    for rel in ("a.txt", "src/x.py", "untracked.txt"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(rel, encoding="utf-8")
    monkeypatch.setattr(smoke, "tracked_files", lambda r: ["a.txt", "src/x.py", "deleted-in-working-copy.txt"])
    assert smoke.copy_plugin(root, dest) == (2, "the files git tracks")
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()) == ["a.txt", "src/x.py"]


def test_without_git_the_copy_takes_the_plugin_folders(smoke, tmp_path, monkeypatch):
    root, dest = tmp_path / "repo", tmp_path / "copy"
    for rel in ("src/x.py", "src/__pycache__/x.cpython-311.pyc", "plugin/launch.py", "pyproject.toml", "tests/test_x.py"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(rel, encoding="utf-8")
    monkeypatch.setattr(smoke, "tracked_files", lambda r: None)
    n, how = smoke.copy_plugin(root, dest)
    assert n == 3 and how.startswith("git could not list the tracked files")
    assert sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()) == ["plugin/launch.py", "pyproject.toml", "src/x.py"]


def test_a_folder_that_is_no_clone_has_no_tracked_files(smoke, tmp_path):
    assert smoke.tracked_files(tmp_path) is None


def test_a_server_that_writes_no_json_rpc_is_reported(smoke):
    server = smoke.Server([sys.executable, "-c", "import sys; print('hello', flush=True); sys.stdin.read()"], None)
    try:
        with pytest.raises(smoke.Failed, match="not JSON-RPC"):
            server.request("initialize", {}, 20)
    finally:
        server.stop()


def test_a_server_that_stops_is_reported(smoke):
    server = smoke.Server([sys.executable, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)"], None)
    try:
        with pytest.raises(smoke.Failed, match="stopped|closed its output"):
            server.request("initialize", {}, 20)
    finally:
        server.stop()
    assert "boom" in server.stderr


def test_the_pywin32_probe_answers_on_every_platform(smoke, tmp_path):
    lines = smoke.pywin32_probe(sys.executable, tmp_path)
    assert len(lines) == 1 and lines[0].startswith(("not Windows", "no pywin32 in"))


def test_the_plugin_starts_and_answers_over_stdio(smoke, tmp_path, capsys):
    """The real launcher from a copy of the plugin, a real handshake, tools/list and two tool calls."""
    pkgs = write_packages(tmp_path / "pkgs")
    assert smoke.main(["--inherit-pythonpath", "--keep", str(tmp_path / "work"), "--packages", str(pkgs)]) == 0
    out = capsys.readouterr().out
    for step in ("[1/7]", "[2/7]", "[3/7]", "[4/7]", "[5/7]", "[6/7]", "[7/7]", "PLUGIN SMOKE: PASS"):
        assert step in out
    assert "te2000_schema_status" in out and "te2000_build_page" in out and "Schema ingested:" in out


def test_the_smoke_test_says_where_mcp_comes_from(smoke):
    lines = smoke.import_origin(sys.executable, dict(os.environ), [])
    assert len(lines) == 2 and lines[0].startswith("mcp ") and " from " in lines[0] and lines[1].startswith("pydantic ")


class FakeServer:
    """Records the command; the handshake fails, as when the server cannot import mcp."""
    commands: list = []

    def __init__(self, cmd, env):
        FakeServer.commands.append(cmd)
        self.stderr = ["ModuleNotFoundError: No module named 'pywintypes'"]

    def request(self, method, params, timeout):
        raise FakeServer.failed(f"the server stopped (exit 1) before it answered {method}")

    def send(self, msg):
        pass

    def stop(self):
        return 1


def test_no_site_starts_the_python_with_dash_s_and_probes_after_a_failed_start(smoke, tmp_path, monkeypatch, capsys):
    FakeServer.commands, FakeServer.failed = [], smoke.Failed
    monkeypatch.setattr(smoke, "Server", FakeServer)
    probed = []
    monkeypatch.setattr(smoke, "pywin32_probe", lambda python, deps, flags=(): probed.append(list(flags)) or ["probe line"])
    assert smoke.main(["--no-site", "--keep", str(tmp_path / "w")]) == 1
    out = capsys.readouterr().out
    assert FakeServer.commands[0][:2] == [sys.executable, "-S"] and FakeServer.commands[0][2].endswith("launch.py")
    assert probed == [["-S"]] and "pywin32 probe after the failed start" in out and "probe line" in out
    assert "No module named 'pywintypes'" in out and "PLUGIN SMOKE: FAIL" in out


def test_without_no_site_the_python_starts_as_configured(smoke, tmp_path, monkeypatch, capsys):
    FakeServer.commands, FakeServer.failed = [], smoke.Failed
    monkeypatch.setattr(smoke, "Server", FakeServer)
    monkeypatch.setattr(smoke, "pywin32_probe", lambda python, deps, flags=(): ["probe line"])
    assert smoke.main(["--keep", str(tmp_path / "w")]) == 1
    assert FakeServer.commands[0][0] == sys.executable and FakeServer.commands[0][1].endswith("launch.py")


def test_a_packages_folder_that_does_not_exist_fails(smoke, tmp_path, capsys):
    assert smoke.main(["--packages", str(tmp_path / "nope")]) == 1
    assert "is not a folder" in capsys.readouterr().out


# ------------------------------------------------------------------------------------------------ engine_proof

def test_the_solution_folder_is_found(proof, tmp_path):
    sol = tmp_path / "Sol"
    (sol / "Hmi").mkdir(parents=True)
    (sol / "Sol.sln").write_text("x", encoding="utf-8")
    assert proof.find_solution(sol) == (sol, sol / "Sol.sln")
    assert proof.find_solution(sol / "Hmi") == (sol, sol / "Sol.sln")
    lone = tmp_path / "a" / "b"
    lone.mkdir(parents=True)
    assert proof.find_solution(lone) == (lone, None)


def test_the_copy_leaves_build_output_out(proof, tmp_path):
    src = tmp_path / "src"
    for rel in ("Hmi/Hmi.hmiproj", "Hmi/bin/x.dll", "Hmi/obj/y", ".vs/z", "Plc/_Boot/b", "Plc/_CompileInfo/c", "Plc/POUs/MAIN.TcPOU"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text("x", encoding="utf-8")
    assert proof.copy_tree(src, tmp_path / "dest") == 2
    assert sorted(p.relative_to(tmp_path / "dest").as_posix() for p in (tmp_path / "dest").rglob("*") if p.is_file()) == \
        ["Hmi/Hmi.hmiproj", "Plc/POUs/MAIN.TcPOU"]


def solution(tmp_path):
    """A solution with one HMI project and its packages inside, as TcXaeShell keeps it."""
    sol = tmp_path / "TcHmiProject6"
    hmi = sol / "TcHmiProject6"
    (hmi / "Properties").mkdir(parents=True)
    (sol / "TcHmiProject6.sln").write_text("Microsoft Visual Studio Solution File\n", encoding="utf-8")
    (hmi / "TcHmiProject6.hmiproj").write_text('<Project>\n  <ItemGroup>\n    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n'
                                               '    </Content>\n  </ItemGroup>\n</Project>\n', encoding="utf-8")
    (hmi / "packages.config").write_text('<packages><package id="Beckhoff.TwinCAT.HMI.Framework" version="14.0.0" /></packages>\n', encoding="utf-8")
    (hmi / "Properties" / "tchmiconfig.json").write_text('{"startupView": "Desktop.view", "themes": {}, "languages": {}, "dependencyFiles": []}',
                                                       encoding="utf-8")
    write_packages(hmi / "Packages")
    return sol, hmi


def bundle_file(tmp_path, control_type="TcHmiButton"):
    f = tmp_path / "proof.bundle.json"
    f.write_text(json.dumps({"name": "proof", "files": [{"dir": "Pages", "spec": {
        "file_name": "Proof.content", "root": {"props": {"width": 800, "height": 480}},
        "controls": [{"type": control_type, "id": "prf_Start", "props": {"left": 20, "top": 20, "width": 160, "height": 60, "text": "Start"}}]}}]}),
        encoding="utf-8")
    return f


@pytest.fixture
def isolated(monkeypatch):
    """engine_proof sets TWINCAT_VISU_DATA and the import path for its own process: both are put back after."""
    monkeypatch.setenv("TWINCAT_VISU_DATA", "unused")
    monkeypatch.setattr(sys, "path", list(sys.path))


def test_the_engine_proof_writes_into_a_copy_only(proof, tmp_path, capsys, isolated):
    sol, hmi = solution(tmp_path)
    assert proof.main(["--project", str(hmi), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path))]) == 0
    out = capsys.readouterr().out
    for step in ("[1/9]", "[2/9]", "[3/9]", "[4/9]", "[5/9]", "[6/9]", "[7/9]", "[8/9]", "[9/9]", "ENGINE PROOF: PASS"):
        assert step in out
    copies = list((tmp_path / "out").iterdir())
    assert len(copies) == 1 and copies[0].name.startswith("TcHmiProject6-proof-")
    page = copies[0] / "TcHmiProject6" / "Pages" / "Proof.content"
    assert page.is_file() and 'Include="Pages\\Proof.content"' in (copies[0] / "TcHmiProject6" / "TcHmiProject6.hmiproj").read_text(encoding="utf-8")
    assert not (hmi / "Pages").exists() and "Proof.content" not in (hmi / "TcHmiProject6.hmiproj").read_text(encoding="utf-8")
    assert f"Open {copies[0] / 'TcHmiProject6.sln'} in TcXaeShell" in out


def test_a_plan_that_is_not_clean_writes_nothing(proof, tmp_path, capsys, isolated):
    sol, hmi = solution(tmp_path)
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path, "TcHmiNoSuchControl"))]) == 1
    assert "FAILED: the plan is not clean" in capsys.readouterr().out
    assert not list((tmp_path / "out").rglob("Proof.content"))


def test_a_project_without_packages_needs_the_packages_option(proof, tmp_path, capsys, isolated):
    sol, hmi = solution(tmp_path)
    import shutil
    shutil.rmtree(hmi / "Packages")
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path))]) == 1
    assert "give it with --packages" in capsys.readouterr().out
    pkgs = write_packages(tmp_path / "elsewhere")
    # with --packages the proof writes; its R1 score then names what the project lacks: new files point their
    # schema references to a Packages folder that is not there
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out2"), "--bundle", str(bundle_file(tmp_path)), "--packages", str(pkgs)]) == 1
    out = capsys.readouterr().out
    assert "[5/9] writing into the copy" in out and "R1: the Packages folder the context names holds the project's Framework package" in out


SLN = """\ufeff
Microsoft Visual Studio Solution File, Format Version 12.00
Project("{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}") = "TcHmiProject6", "TcHmiProject6\\TcHmiProject6.hmiproj", "{11111111-2222-3333-4444-555555555555}"
EndProject
Project("{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}") = "Plc", "Plc\\Plc.tsproj", "{66666666-2222-3333-4444-555555555555}"
EndProject
"""


def test_the_solution_file_names_the_hmi_project(proof, tmp_path):
    (tmp_path / "S.sln").write_text(SLN, encoding="utf-8")
    assert proof.sln_projects(tmp_path / "S.sln", (".hmiproj", ".tchmiproj")) == ["TcHmiProject6/TcHmiProject6.hmiproj"]


def with_backups(tmp_path, sln_text=SLN):
    """TcHmiProject6 as it is on Ryan's PC: two backup copies of the project in the solution folder."""
    sol, hmi = solution(tmp_path)
    for backup in ("TcHmiProject6_backup_2026-12-05", "tools/hmi-library/backup_before_register"):
        (sol / backup).mkdir(parents=True)
        (sol / backup / "TcHmiProject6.hmiproj").write_text((hmi / "TcHmiProject6.hmiproj").read_text(encoding="utf-8"), encoding="utf-8")
    (sol / "TcHmiProject6.sln").write_text(sln_text, encoding="utf-8")
    return sol, hmi


def _held_open(monkeypatch, proof, name):
    """shutil.copy2 as Windows answers it for a file another program holds open."""
    real = proof.shutil.copy2

    def copy2(src, dst, *a, **k):
        if Path(src).name == name:
            raise PermissionError(13, "Permission denied", str(src))
        return real(src, dst, *a, **k)
    monkeypatch.setattr(proof.shutil, "copy2", copy2)


def test_a_file_the_running_hmi_server_holds_is_left_out(proof, tmp_path, capsys, isolated, monkeypatch):
    """Ryan's run with TcXaeShell open: .engineering_servers/TcHmiProject6/TcHmiSrv.lock, Permission denied."""
    sol, hmi = with_backups(tmp_path)
    server = sol / ".engineering_servers" / "TcHmiProject6"
    server.mkdir(parents=True)
    (server / "TcHmiSrv.lock").write_text("", encoding="utf-8")
    (server / "tchmi.project.Schema.json").write_text("{}", encoding="utf-8")
    _held_open(monkeypatch, proof, "TcHmiSrv.lock")
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "left out 1 file(s) the running HMI engineering server holds open" in out and ".engineering_servers/TcHmiProject6/TcHmiSrv.lock" in out
    copy = next((tmp_path / "out").iterdir())
    assert (copy / ".engineering_servers" / "TcHmiProject6" / "tchmi.project.Schema.json").is_file()
    assert not (copy / ".engineering_servers" / "TcHmiProject6" / "TcHmiSrv.lock").exists()


def test_a_project_file_held_open_stops_the_proof_with_what_to_close(proof, tmp_path, capsys, isolated, monkeypatch):
    sol, hmi = with_backups(tmp_path)
    _held_open(monkeypatch, proof, "TcHmiProject6.hmiproj")
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path))]) == 1
    out = capsys.readouterr().out
    assert "FAILED: could not copy" in out and "Another program holds it open: close it there (TcXaeShell: close the solution)" in out
    assert "OneDrive" not in out


def test_copy_tree_without_a_list_raises_for_a_held_file(proof, tmp_path, monkeypatch):
    src = tmp_path / "src" / ".engineering_servers" / "P"
    src.mkdir(parents=True)
    (src / "TcHmiSrv.lock").write_text("", encoding="utf-8")
    _held_open(monkeypatch, proof, "TcHmiSrv.lock")
    with pytest.raises(PermissionError):
        proof.copy_tree(tmp_path / "src", tmp_path / "dest")


def test_backup_copies_of_the_project_do_not_stop_the_proof(proof, tmp_path, capsys, isolated):
    sol, hmi = with_backups(tmp_path)
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "HMI project TcHmiProject6" in out and "the HMI project TcHmiProject6.sln lists" in out
    copy = next((tmp_path / "out").iterdir())
    assert (copy / "TcHmiProject6" / "Pages" / "Proof.content").is_file()
    assert not list(copy.glob("TcHmiProject6_backup_*/Pages")) and not list(copy.glob("tools/**/Pages"))


def test_a_solution_that_lists_two_hmi_projects_needs_hmi_project(proof, tmp_path, capsys, isolated):
    two = SLN.replace('"Plc", "Plc\\Plc.tsproj"', '"Old", "TcHmiProject6_backup_2026-12-05\\TcHmiProject6.hmiproj"')
    sol, hmi = with_backups(tmp_path, two)
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle_file(tmp_path))]) == 1
    assert "lists 2 HMI projects" in capsys.readouterr().out
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out2"), "--bundle", str(bundle_file(tmp_path)),
                       "--hmi-project", "TcHmiProject6\\TcHmiProject6.hmiproj"]) == 0
    assert "given with --hmi-project" in capsys.readouterr().out
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out3"), "--bundle", str(bundle_file(tmp_path)),
                       "--hmi-project", "Nope/Nope.hmiproj"]) == 1
    assert "no such file in the solution folder" in capsys.readouterr().out


# ------------------------------------------------------------------------------------------------ the sweep finds defects

def plant(root: Path) -> Path:
    """The synthetic packages with one defect of each kind the sweep looks for."""
    write_packages(root)
    ct = root / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi"
    fw = root / "Beckhoff.TwinCAT.HMI.Framework.14.0.0" / "runtimes" / "native1.12-tchmi"
    p = ct / "TcHmiTextblock" / "Description.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    base = {"propertyGetterName": "get", "visible": True, "category": "Common", "description": "", "readOnly": False, "bindable": True, "heritable": True}
    d["attributes"] += [
        {**base, "name": "data-tchmi-planted-weight", "propertyName": "PlantedWeight", "displayName": "W",
         "type": "tchmi:framework#/definitions/FontWeight", "defaultValueInternal": "Huge"},
        {**base, "name": "data-tchmi-planted-type", "propertyName": "PlantedType", "displayName": "T",
         "type": "tchmi:framework#/definitions/NoSuchType", "defaultValueInternal": None}]
    p.write_text(json.dumps(d), encoding="utf-8")
    t = fw / "Schema" / "Types.Schema.json"
    d = json.loads(t.read_text(encoding="utf-8"))
    d["definitions"]["PlantedRef"] = {"$ref": "#/definitions/NotThere"}
    t.write_text(json.dumps(d), encoding="utf-8")
    theme = ct / "TcHmiTextblock" / "Themes" / "Base" / "Defaults.theme"
    theme.parent.mkdir(parents=True)
    theme.write_text(json.dumps({"controlTypeValues": {"TcHmi.Controls.Beckhoff.TcHmiTextblock": {
        "attributes": {"NoSuchProperty": 1, "TextFontWeight": "Huge"}, "themedResources": {}}}}), encoding="utf-8")
    return root


@pytest.fixture
def planted(tmp_path, monkeypatch):
    import test_package_sweep as sweep_module
    from twincat_visu_mcp.te2000 import schema
    monkeypatch.setenv("TWINCAT_VISU_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(sweep_module, "_results", {})          # keep the real run's report clean
    folders = [plant(tmp_path / "pkgs")]
    return sweep_module, sweep_module.Sweep(schema.SchemaDB(schema.ingest(folders)), folders)


@pytest.mark.parametrize("check,expected", [
    ("test_every_control_and_member_of_the_packages_is_in_the_index", "not readable, so not in the index:"),
    ("test_every_type_the_packages_use_resolves", "TcHmiTextblock.data-tchmi-planted-type: type $ref tchmi:framework#/definitions/NoSuchType does not resolve"),
    ("test_every_ref_inside_every_value_type_resolves", "PlantedRef at $: $ref #/definitions/NotThere does not resolve"),
    ("test_every_beckhoff_default_fits_its_type", 'TcHmiTextblock.data-tchmi-planted-weight defaultValueInternal="Huge"'),
    ("test_every_visible_control_builds_with_beckhoff_defaults", "TcHmiTextblock (defaultValueInternal): build refused"),
    ("test_every_value_in_beckhoffs_theme_files_fits", "property NoSuchProperty is not an attribute of the control"),
    ("test_every_value_in_beckhoffs_theme_files_fits", 'TextFontWeight="Huge"'),
])
def test_the_sweep_names_a_planted_defect(planted, check, expected):
    sweep_module, sw = planted
    with pytest.raises(pytest.fail.Exception) as e:
        getattr(sweep_module, check)(sweep=sw)
    assert expected in str(e.value)


def clean(root: Path) -> Path:
    """The synthetic packages without their deliberate defects (the control without its base, the broken file),
    with framework events, a second control named TcHmiButton in another namespace (as TcHmiBreadcrumb is in
    ResponsiveNavigation and BaseTemplate), and a function description with a general type the server's table
    does not hold (as Functions 14.7.3 has)."""
    import shutil
    write_packages(root)
    ct = root / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi"
    fw = root / "Beckhoff.TwinCAT.HMI.Framework.14.0.0" / "runtimes" / "native1.12-tchmi"
    shutil.rmtree(ct / "Orphan")
    shutil.rmtree(ct / "TcHmiButton" / "Broken")
    d = json.loads((fw / "Description.json").read_text(encoding="utf-8"))
    d["events"] = [{"name": "onInitialized"}]
    (fw / "Description.json").write_text(json.dumps(d), encoding="utf-8")
    twin = json.loads((ct / "TcHmiButton" / "Description.json").read_text(encoding="utf-8"))
    twin["namespace"] = "TcHmi.Controls.Other"
    (ct / "OtherButton").mkdir()
    (ct / "OtherButton" / "Description.json").write_text(json.dumps(twin), encoding="utf-8")
    (ct / "Fn").mkdir()
    (ct / "Fn" / "ToTimeString.function.json").write_text(json.dumps({"function": {
        "name": "ToTimeString", "namespace": "TcHmi.Functions.Beckhoff", "returnValue": {"type": "tchmi:general#/definitions/String"},
        "arguments": [{"name": "timeZone", "type": "tchmi:general#/definitions/TimeZone"}]}}), encoding="utf-8")
    return root


@pytest.fixture
def cleaned(tmp_path, monkeypatch):
    import test_package_sweep as sweep_module
    from twincat_visu_mcp.te2000 import schema
    monkeypatch.setenv("TWINCAT_VISU_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(sweep_module, "_results", {})
    folders = [clean(tmp_path / "pkgs")]
    return sweep_module, sweep_module.Sweep(schema.SchemaDB(schema.ingest(folders)), folders)


def test_two_controls_with_one_short_name_get_their_own_ids(cleaned, tmp_path):
    sweep_module, sw = cleaned
    assert {"TcHmi.Controls.Beckhoff.TcHmiButton", "TcHmi.Controls.Other.TcHmiButton"} <= set(sw.visible)
    assert sweep_module._cid("TcHmi.Controls.Beckhoff.TcHmiButton") != sweep_module._cid("TcHmi.Controls.Other.TcHmiButton")
    sweep_module.test_every_event_is_accepted_in_code_behind(sweep=sw, tmp_path=tmp_path)
    assert sweep_module._results["events: every event in a code-behind handler"]["offenders"] == []


def test_a_type_only_a_function_description_uses_is_a_note(cleaned):
    sweep_module, sw = cleaned
    sweep_module.test_every_type_the_packages_use_resolves(sweep=sw)
    r = sweep_module._results["types: every type the packages use resolves"]
    assert r["offenders"] == [] and r["checked"]["function descriptions"] == 2
    assert any("tchmi:general#/definitions/TimeZone" in n and "TcHmi.Functions.Beckhoff.ToTimeString(timeZone)" in n for n in r["notes"])


FN_CHECK = "functions: every Function action of the built-in examples"


def test_the_function_actions_of_the_built_in_examples_pass_the_engines_rule(tmp_path, monkeypatch):
    """Packages without function descriptions (the pinned ones of the GitHub run have none in
    TcHmi.Functions.Beckhoff): every call of the examples is left alone and named in a note."""
    import shutil
    import test_package_sweep as sweep_module
    from twincat_visu_mcp.te2000 import schema
    monkeypatch.setenv("TWINCAT_VISU_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(sweep_module, "_results", {})
    root = clean(tmp_path / "pkgs")
    shutil.rmtree(root / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi" / "Fn")
    sweep_module.test_every_function_action_of_the_built_in_examples(sweep=sweep_module.Sweep(schema.SchemaDB(schema.ingest([root])), [root]))
    r = sweep_module._results[FN_CHECK]
    assert r["offenders"] == [] and r["checked"]["function actions"] > 0 and r["checked"]["described"] == 0
    assert any("TcHmi.Functions.Beckhoff.CreateBinding (2x)" in n for n in r["notes"])        # not described here: a note


def test_a_function_the_examples_call_otherwise_is_named(tmp_path, monkeypatch):
    import test_package_sweep as sweep_module
    from twincat_visu_mcp.te2000 import schema
    monkeypatch.setenv("TWINCAT_VISU_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(sweep_module, "_results", {})
    root = clean(tmp_path / "pkgs")
    fn = root / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi" / "Fn"
    for name, args in (("CreateBinding", [{"name": "source", "type": "tchmi:general#/definitions/String", "required": True}]),
                       ("activaterecipe", [])):
        (fn / f"{name}.function.json").write_text(json.dumps({"function": {"name": name, "namespace": "TcHmi.Functions.Beckhoff",
                                                                           "arguments": args}}), encoding="utf-8")
    sw = sweep_module.Sweep(schema.SchemaDB(schema.ingest([root])), [root])
    with pytest.raises(pytest.fail.Exception):
        sweep_module.test_every_function_action_of_the_built_in_examples(sweep=sw)
    r = sweep_module._results[FN_CHECK]
    assert r["checked"]["described"] == 2
    assert any("'TcHmi.Functions.Beckhoff.CreateBinding' takes 1 parameter(s) (source); the Function action passes 3" in o for o in r["offenders"])
    assert any("the function is named 'TcHmi.Functions.Beckhoff.activaterecipe'" in o for o in r["offenders"])
    # TcHmi.Functions.Beckhoff is described now, so a call into it that nothing describes is a wrong name
    assert any("'TcHmi.Functions.Beckhoff.TeachRecipe', which the known functions of TcHmi.Functions.Beckhoff do not include" in o
               for o in r["offenders"])
    assert not any("TcHmi.Functions.Beckhoff" in n for n in r["notes"])


def test_a_sweep_that_checks_nothing_fails(planted):
    sweep_module, _ = planted
    with pytest.raises(AssertionError, match="nothing was checked"):
        sweep_module._verdict("x", {"controls": 0}, [])
    sweep_module._verdict("y", {"controls": 0, "function descriptions": 0}, [], may_be_none=("controls", "function descriptions"))


def test_the_sweep_report_holds_every_check(planted, tmp_path):
    sweep_module, sw = planted
    for check in ("test_every_ref_inside_every_value_type_resolves", "test_every_value_type_can_be_used"):
        try:
            getattr(sweep_module, check)(sweep=sw)
        except pytest.fail.Exception:
            pass
    sweep_module._write_report(tmp_path / "r" / "sweep.json")
    data = json.loads((tmp_path / "r" / "sweep.json").read_text(encoding="utf-8"))
    assert set(data["checks"]) == {"types: every $ref inside every value type resolves", "types: every value type can be used"}
    md = (tmp_path / "r" / "sweep.md").read_text(encoding="utf-8")
    assert "PlantedRef at $" in md and "## types: every value type can be used: OK" in md
