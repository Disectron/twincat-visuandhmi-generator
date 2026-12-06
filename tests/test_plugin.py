"""The Claude Code marketplace and plugin files, and plugin/launch.py.

Version history
  1.0  2026-12-05  First version.
  1.1  2026-12-06  launch.py 1.1: arguments are passed on, version check of the dependencies, purge().
  1.2  2026-12-06  launch.py 1.2: the .pth files of the dependency folder are processed (review item 19).
  1.3  2026-12-06  launch.py 1.3: install-deps, the one-time install before Claude Code's first start (S6).
"""
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import twincat_visu_mcp

REPO = Path(__file__).resolve().parent.parent
MARKET = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
PLUGIN = json.loads((REPO / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
_TOML = (REPO / "pyproject.toml").read_text(encoding="utf-8")
# tomllib needs Python 3.11; the package supports 3.10, so the three values are read with patterns.
PYPROJECT = {"project": {"version": re.search(r'(?m)^version = "([^"]+)"', _TOML).group(1),
                         "requires-python": re.search(r'(?m)^requires-python = "([^"]+)"', _TOML).group(1),
                         "dependencies": json.loads(re.search(r"(?m)^dependencies = (\[.*\])$", _TOML).group(1))}}
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


@pytest.fixture
def launch(monkeypatch):
    spec = importlib.util.spec_from_file_location("twincat_visu_launch", REPO / "plugin" / "launch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "path", list(sys.path))
    return mod


# ------------------------------------------------------------------------------------------- marketplace

def test_marketplace_required_fields():
    assert ID.match(MARKET["name"]) and ".." not in MARKET["name"]
    assert MARKET["owner"]["name"] and MARKET["description"] and isinstance(MARKET["plugins"], list)


def test_marketplace_name_not_reserved():
    n = MARKET["name"].lower()
    assert "claude" not in n and "anthropic" not in n and not n.startswith("claudeai-")
    assert n not in {"inline", "builtin", "skills-dir", "synced", "claude-plugin-test"}


def test_marketplace_entry_points_at_repo_root():
    [entry] = MARKET["plugins"]
    assert entry["name"] == PLUGIN["name"] and ID.match(entry["name"])
    assert entry["source"] == "./"
    assert "version" not in entry          # plugin.json wins anyway; a second copy only drifts


# ---------------------------------------------------------------------------------------------- plugin.json

def test_plugin_version_matches_package_and_pyproject():
    assert PLUGIN["version"] == twincat_visu_mcp.__version__ == PYPROJECT["project"]["version"]


def test_plugin_name_rules():
    n = PLUGIN["name"]
    assert ID.match(n) and n == n.lower() and " " not in n
    assert not re.match(r"^(claude|anthropic|anthropics|cc-plugin)-", n)


def test_plugin_mcp_server_starts_the_launcher():
    [(name, srv)] = PLUGIN["mcpServers"].items()
    assert name == "twincat-visu"
    assert srv["command"] == "${user_config.python}"
    assert srv["args"] == ["${CLAUDE_PLUGIN_ROOT}/plugin/launch.py"]
    assert set(srv["env"]) == {"TWINCAT_VISU_DATA", "TWINCAT_VISU_EXAMPLES", "TWINCAT_VISU_DEPS"}
    assert "TWINCAT_VISU_ROOTS" not in srv["env"]          # no folder restriction in the plugin (Ryan, 2026-12-06)
    assert (REPO / "plugin" / "launch.py").is_file()


def test_every_user_config_reference_is_declared_and_used():
    text = json.dumps(PLUGIN["mcpServers"])
    used = set(re.findall(r"\$\{user_config\.([A-Za-z_][A-Za-z0-9_]*)\}", text))
    assert used == set(PLUGIN["userConfig"])


def test_user_config_options_are_strict_and_complete():
    allowed = {"type", "title", "description", "required", "default", "options", "multiple", "sensitive", "min", "max"}
    for key, opt in PLUGIN["userConfig"].items():
        assert re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key)
        assert set(opt) <= allowed, key
        assert opt["type"] in {"string", "number", "boolean", "directory", "file"}
        assert opt["title"] and opt["description"]


def test_env_names_match_config_module():
    from twincat_visu_mcp import config
    from twincat_visu_mcp.te2000 import examples
    env = PLUGIN["mcpServers"]["twincat-visu"]["env"]
    assert config.ENV_DATA in env and examples.ENV_EXAMPLES in env and config.ENV_ROOTS not in env


def test_component_paths_exist_and_are_relative():
    for key in ("skills", "commands", "agents", "hooks"):
        for p in ([PLUGIN[key]] if isinstance(PLUGIN.get(key), str) else PLUGIN.get(key, [])):
            assert p.startswith("./") and (REPO / p).exists()


# -------------------------------------------------------------------------------------------- launch.py

def test_launcher_requirements_match_pyproject(launch):
    assert launch.REQUIREMENTS == PYPROJECT["project"]["dependencies"]


def test_launcher_min_python_matches_pyproject(launch):
    assert PYPROJECT["project"]["requires-python"] == ">=%d.%d" % launch.MIN_PYTHON


def test_deps_folder_from_env_and_default(launch, tmp_path):
    tag = f"deps-py{sys.version_info[0]}{sys.version_info[1]}"
    assert launch.deps_folder({"TWINCAT_VISU_DEPS": str(tmp_path)}) == tmp_path / tag
    assert launch.deps_folder({}) == REPO / ".deps-plugin" / tag
    assert launch.deps_folder({"TWINCAT_VISU_DEPS": ""}) == REPO / ".deps-plugin" / tag


def test_deps_folder_reads_os_environ(launch, tmp_path, monkeypatch):
    monkeypatch.setenv("TWINCAT_VISU_DEPS", str(tmp_path))
    assert launch.deps_folder().parent == tmp_path


def test_have_dependencies_true_here(launch):
    assert launch.have_dependencies() is True


def test_have_dependencies_false_when_missing(launch, monkeypatch):
    monkeypatch.setitem(sys.modules, "mcp", None)       # None in sys.modules makes the import raise ImportError
    assert launch.have_dependencies() is False


def test_install_runs_pip_into_target_with_output_on_stderr(launch, tmp_path, capsys):
    calls = []

    def fake_run(cmd, stdout, stderr):
        calls.append((cmd, stdout, stderr))
        return SimpleNamespace(returncode=0)
    launch.install(tmp_path / "deps", fake_run)
    [(cmd, out, err)] = calls
    assert cmd[:4] == [sys.executable, "-m", "pip", "install"] and "--target" in cmd
    assert cmd[cmd.index("--target") + 1] == str(tmp_path / "deps") and cmd[-2:] == launch.REQUIREMENTS
    assert out is sys.stderr and err is sys.stderr and (tmp_path / "deps").is_dir()
    captured = capsys.readouterr()
    assert captured.out == "" and "first start" in captured.err and "installed" in captured.err


def test_install_failure_stops_with_the_command(launch, tmp_path):
    with pytest.raises(SystemExit, match="pip failed"):
        launch.install(tmp_path, lambda *a, **k: SimpleNamespace(returncode=1))


def test_prepare_puts_src_and_deps_first_without_installing(launch, tmp_path):
    deps = launch.prepare({"TWINCAT_VISU_DEPS": str(tmp_path)}, run=lambda *a, **k: pytest.fail("must not install"))
    assert sys.path[0] == str(REPO / "src") and sys.path[1] == str(deps)
    launch.prepare({"TWINCAT_VISU_DEPS": str(tmp_path)}, run=lambda *a, **k: pytest.fail("must not install"))
    assert sys.path.count(str(deps)) == 1 and sys.path.count(str(REPO / "src")) == 1


def test_the_pth_files_of_the_dependency_folder_are_processed(launch, tmp_path):
    """pip --target writes pywin32.pth into the folder; Python reads .pth files only in site-packages."""
    deps = tmp_path / "deps"
    (deps / "win32" / "lib").mkdir(parents=True)
    (deps / "pywin32.pth").write_text("# pywin32\nwin32\nwin32/lib\n", encoding="utf-8")   # pywin32 writes win32\\lib
    launch.use_site_dir(deps)
    assert str(deps / "win32") in sys.path and str(deps / "win32" / "lib") in sys.path


def test_a_dependency_folder_that_is_not_there_changes_nothing(launch, tmp_path):
    before = list(sys.path)
    launch.use_site_dir(tmp_path / "not-there")
    assert sys.path == before


def test_prepare_reads_the_pth_files_pip_has_just_written(launch, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(launch, "use_site_dir", lambda d: seen.append(d))
    monkeypatch.setattr(launch, "have_dependencies", iter([False, True]).__next__)
    launch.prepare({"TWINCAT_VISU_DEPS": str(tmp_path)}, run=lambda cmd, **k: SimpleNamespace(returncode=0))
    assert len(seen) == 2 and seen[0] == seen[1] == launch.deps_folder({"TWINCAT_VISU_DEPS": str(tmp_path)})


def test_prepare_installs_when_missing(launch, tmp_path, monkeypatch):
    state = {"n": 0}

    def have():
        state["n"] += 1
        return state["n"] > 1
    monkeypatch.setattr(launch, "have_dependencies", have)
    ran = []
    launch.prepare({"TWINCAT_VISU_DEPS": str(tmp_path)}, run=lambda cmd, **k: ran.append(cmd) or SimpleNamespace(returncode=0))
    assert len(ran) == 1


def test_prepare_fails_when_install_did_not_help(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "have_dependencies", lambda: False)
    with pytest.raises(SystemExit, match="still cannot be imported"):
        launch.prepare({"TWINCAT_VISU_DEPS": str(tmp_path)}, run=lambda *a, **k: SimpleNamespace(returncode=0))


def test_prepare_refuses_old_python(launch, monkeypatch):
    monkeypatch.setattr(launch, "MIN_PYTHON", (99, 0))
    with pytest.raises(SystemExit, match="99.0 or newer"):
        launch.prepare({})


def test_main_runs_the_server_module_without_arguments(launch, monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(launch, "prepare", lambda: seen.setdefault("prepared", True))
    monkeypatch.setattr(launch.runpy, "run_module", lambda name, run_name, alter_sys: seen.update(name=name, run_name=run_name, argv=list(sys.argv)))
    monkeypatch.setattr(sys, "argv", ["launch.py", "--junk"])
    launch.main()
    assert seen == {"prepared": True, "name": "twincat_visu_mcp", "run_name": "__main__", "argv": ["twincat_visu_mcp", "--junk"]}


def test_main_without_arguments_serves(launch, monkeypatch):
    seen = {}
    monkeypatch.setattr(launch, "prepare", lambda: None)
    monkeypatch.setattr(launch.runpy, "run_module", lambda name, run_name, alter_sys: seen.update(argv=list(sys.argv)))
    monkeypatch.setattr(sys, "argv", ["launch.py"])
    launch.main()
    assert seen == {"argv": ["twincat_visu_mcp"]}


@pytest.mark.parametrize("requirement,have,ok", [
    ("mcp>=1.2.0", "1.2.0", True), ("mcp>=1.2.0", "2.3.0", True), ("mcp>=1.2.0", "0.9.1", False), ("mcp>=1.2.0", "1.1.9", False),
    ("pydantic>=2", "2.11.3", True), ("pydantic>=2", "1.10.13", False), ("pydantic >= 2", "2.0", True),
])
def test_version_ok(launch, requirement, have, ok):
    assert launch.version_ok(requirement, lambda name: have) is ok


def test_version_ok_asks_for_the_distribution_by_name(launch):
    asked = []
    launch.version_ok("pydantic >= 2", lambda name: asked.append(name) or "2.0")
    assert asked == ["pydantic"]


def test_version_ok_when_the_version_cannot_be_read(launch):
    def missing(name):
        raise LookupError(name)
    assert launch.version_ok("mcp>=1.2.0", missing) is True


def test_purge_forgets_only_the_named_packages(launch, monkeypatch):
    for name in ("fakepkg", "fakepkg.sub", "fakepkg_other", "keepme"):
        monkeypatch.setitem(sys.modules, name, object())
    launch.purge(("fakepkg",))
    assert "fakepkg" not in sys.modules and "fakepkg.sub" not in sys.modules
    assert "fakepkg_other" in sys.modules and "keepme" in sys.modules


def test_importable_but_too_old_dependencies_do_not_count(launch, monkeypatch):
    purged = []
    monkeypatch.setattr(launch, "version_ok", lambda requirement: not requirement.startswith("mcp"))
    monkeypatch.setattr(launch, "purge", purged.append)
    assert launch.have_dependencies() is False
    assert purged == [("mcp", "pydantic", "pydantic_core")]


# ---------------------------------------------------------------- install-deps (launch.py 1.3, stability S6)

def _plugin_root(tmp_path, plugin="twincat-visu", market="disectron-hmi"):
    root = tmp_path / "plugin-root"
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": plugin}), encoding="utf-8")
    (root / ".claude-plugin" / "marketplace.json").write_text(json.dumps({"name": market}), encoding="utf-8")
    return root


def test_the_data_folder_is_named_as_claude_code_names_it(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", _plugin_root(tmp_path, market="disectron.hmi"))
    home = tmp_path / "home"
    assert launch.plugin_data_folders(home) == [home / ".claude" / "plugins" / "data" / "twincat-visu-disectron-hmi"]
    (home / ".claude" / "plugins" / "data" / "other-plugin").mkdir(parents=True)          # the data root exists, no folder of ours
    assert launch.plugin_data_folders(home) == [home / ".claude" / "plugins" / "data" / "twincat-visu-disectron-hmi"]


def test_existing_data_folders_of_the_plugin_are_found(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", _plugin_root(tmp_path))
    data = tmp_path / "home" / ".claude" / "plugins" / "data"
    (data / "twincat-visu-my-market").mkdir(parents=True)
    (data / "twincat-visu-not-a-folder").write_text("", encoding="utf-8")
    assert launch.plugin_data_folders(tmp_path / "home") == [data / "twincat-visu-my-market"]
    assert launch.plugin_data_folders() is not None                                       # the real home folder works too


def test_without_the_plugins_names_the_folder_must_be_given(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", tmp_path / "empty")
    with pytest.raises(SystemExit, match="cannot read the plugin's names .* install-deps <the plugin's data folder>"):
        launch.plugin_data_folders(tmp_path)


def test_install_deps_with_dependencies_present_installs_nothing(launch, tmp_path, capsys):
    rc = launch.install_deps([str(tmp_path / "data")], env={}, run=lambda *a, **k: pytest.fail("must not install"))
    err = capsys.readouterr().err
    deps = launch.deps_folder({"TWINCAT_VISU_DEPS": str(tmp_path / "data")})
    assert rc == 0 and f"[1/3] dependency folder {deps}" in err and "can be imported already" in err and "[3/3] DONE" in err
    launch.install_deps([str(tmp_path / "data")], env={}, run=lambda *a, **k: pytest.fail("must not install"))
    assert sys.path.count(str(deps)) == 1                                                  # a second run adds it once


def test_install_deps_installs_into_the_folder_from_the_environment(launch, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(launch, "have_dependencies", iter([False, True]).__next__)
    ran = []
    rc = launch.install_deps([], env={"TWINCAT_VISU_DEPS": str(tmp_path / "env")},
                             run=lambda cmd, **k: ran.append(cmd) or SimpleNamespace(returncode=0))
    target = launch.deps_folder({"TWINCAT_VISU_DEPS": str(tmp_path / "env")})
    assert rc == 0 and ran[0][ran[0].index("--target") + 1] == str(target)
    assert "installing them now" in capsys.readouterr().err


def test_install_deps_finds_the_claude_code_data_folder(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", _plugin_root(tmp_path))
    monkeypatch.setattr(launch, "have_dependencies", iter([False, True]).__next__)
    ran = []
    launch.install_deps([], env={}, run=lambda cmd, **k: ran.append(cmd) or SimpleNamespace(returncode=0), home=tmp_path / "home")
    want = tmp_path / "home" / ".claude" / "plugins" / "data" / "twincat-visu-disectron-hmi"
    assert ran[0][ran[0].index("--target") + 1] == str(launch.deps_folder({"TWINCAT_VISU_DEPS": str(want)}))


def test_install_deps_refuses_to_guess_between_several_data_folders(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", _plugin_root(tmp_path))
    data = tmp_path / "home" / ".claude" / "plugins" / "data"
    for name in ("twincat-visu-a", "twincat-visu-b"):
        (data / name).mkdir(parents=True)
    with pytest.raises(SystemExit, match="several data folders: .*twincat-visu-a, .*twincat-visu-b. Name the one to fill"):
        launch.install_deps([], env={}, home=tmp_path / "home")


def test_install_deps_fails_when_the_install_did_not_help(launch, tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "have_dependencies", lambda: False)
    with pytest.raises(SystemExit, match="still cannot be imported"):
        launch.install_deps([str(tmp_path)], env={}, run=lambda *a, **k: SimpleNamespace(returncode=0))


def test_install_deps_refuses_old_python(launch, monkeypatch, tmp_path):
    monkeypatch.setattr(launch, "MIN_PYTHON", (99, 0))
    with pytest.raises(SystemExit, match="99.0 or newer"):
        launch.install_deps([str(tmp_path)], env={})


def test_install_deps_reads_os_environ_by_default(launch, tmp_path, monkeypatch):
    monkeypatch.setenv("TWINCAT_VISU_DEPS", str(tmp_path / "from-os"))
    assert launch.install_deps([], run=lambda *a, **k: pytest.fail("must not install")) == 0
    assert str(launch.deps_folder({"TWINCAT_VISU_DEPS": str(tmp_path / "from-os")})) in sys.path


def test_main_with_install_deps_starts_no_server(launch, monkeypatch):
    seen = {}
    monkeypatch.setattr(launch, "install_deps", lambda args: seen.setdefault("args", args) and 0)
    monkeypatch.setattr(launch, "prepare", lambda: pytest.fail("must not prepare the server"))
    monkeypatch.setattr(launch.runpy, "run_module", lambda *a, **k: pytest.fail("must not start the server"))
    monkeypatch.setattr(sys, "argv", ["launch.py", "install-deps", "D:/data"])
    with pytest.raises(SystemExit) as e:
        launch.main()
    assert seen == {"args": ["D:/data"]} and e.value.code == 0
