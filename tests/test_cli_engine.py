"""Command line: apply (engine), design, examples, patterns, pattern-verify."""
import json

import pytest

from conftest import BTN, page_src
from twincat_visu_mcp import cli
from twincat_visu_mcp.te2000 import patterns as pt
from test_engine import HMIPROJ, PACKAGES, bundle, valve_uc, valves_page


@pytest.fixture
def setup(env, mini_packages, capsys):
    assert cli.main(["schema-ingest", str(mini_packages)]) == 0
    root = env["roots"] / "Hmi"
    root.mkdir()
    (root / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    (root / "packages.config").write_text(PACKAGES, encoding="utf-8")
    capsys.readouterr()
    return root


def write_bundle(tmp, b):
    f = tmp / "bundle.json"
    f.write_text(json.dumps(b), encoding="utf-8")
    return str(f)


def test_apply_plans_by_default(setup, env, capsys):
    f = write_bundle(env["tmp"], bundle(valves_page(), valve_uc()))
    assert cli.main(["apply", f, "--project", str(setup)]) == 0
    out = capsys.readouterr().out
    assert "[1/4]" in out and "[2/4]" in out and "[3/4] plan only" in out and "[4/4]" not in out
    assert "create    Pages/Valves.content (page)" in out and "UserControls/Valve.usercontrol.json" in out
    assert not (setup / "Pages").exists()


def test_apply_write_and_register(setup, env, capsys):
    f = write_bundle(env["tmp"], bundle(valves_page(), valve_uc()))
    assert cli.main(["apply", f, "--project", str(setup), "--write", "--register"]) == 0
    out = capsys.readouterr().out
    assert "[4/4] DONE: 3 written, 0 unchanged" in out and "register: 3 entries added to Hmi.hmiproj" in out
    assert (setup / "UserControls" / "Valve.usercontrol.json").is_file() and "replaced files backed up: 1 in " in out
    assert not list(setup.rglob("*.bak"))
    assert cli.main(["apply", f, "--project", str(setup), "--write"]) == 0
    assert "[4/4] DONE: 0 written, 3 unchanged" in capsys.readouterr().out


def test_apply_write_without_register_says_what_is_left(setup, env, capsys):
    f = write_bundle(env["tmp"], bundle(valve_uc()))
    assert cli.main(["apply", f, "--project", str(setup), "--write"]) == 0
    assert "Next: add to the project" in capsys.readouterr().out


def test_apply_with_problems_writes_nothing_and_fails(setup, env, capsys):
    f = write_bundle(env["tmp"], bundle(valves_page(Nope=1), valve_uc()))
    assert cli.main(["apply", f, "--project", str(setup), "--write"]) == 1
    out = capsys.readouterr().out
    assert "PROBLEM Pages/Valves.content" in out and "nothing is written" in out
    assert not (setup / "UserControls").exists()


def test_apply_needs_overwrite_for_existing_files(setup, env, capsys):
    f = write_bundle(env["tmp"], bundle(valve_uc()))
    cli.main(["apply", f, "--project", str(setup), "--write"])
    b = bundle(valve_uc())
    b["files"][0]["spec"]["parameters"].append({"name": "Extra", "type": "BOOL"})
    b["files"][0]["spec"]["controls"].append({"type": "TcHmiTextblock", "id": "Valve_Extra", "props": {"text": "%pp%Extra%/pp%"}})
    f2 = write_bundle(env["tmp"], b)
    capsys.readouterr()
    assert cli.main(["apply", f2, "--project", str(setup), "--write"]) == 1
    assert "would be replaced" in capsys.readouterr().err
    assert cli.main(["apply", f2, "--project", str(setup), "--write", "--overwrite"]) == 0
    from twincat_visu_mcp.common import backups
    assert any("UserControls/Valve.usercontrol" in r["replaced"] for r in backups.list_runs())


@pytest.mark.parametrize("content,message", [("{ not json", "FAILED"), ('{"name": "x", "files": []}', "nothing to create"), ('"text"', "must be an object")])
def test_apply_with_a_bad_bundle_file(setup, env, capsys, content, message):
    f = env["tmp"] / "bundle.json"
    f.write_text(content, encoding="utf-8")
    assert cli.main(["apply", str(f), "--project", str(setup)]) == 1
    assert message in capsys.readouterr().err


def test_apply_with_a_missing_project_folder(setup, env, capsys):
    f = write_bundle(env["tmp"], bundle(valve_uc()))
    assert cli.main(["apply", f, "--project", str(env["roots"] / "Nope")]) == 1
    assert "is not a folder" in capsys.readouterr().err


def test_apply_without_schema_says_how_to_get_one(env, capsys):
    f = write_bundle(env["tmp"], bundle(valve_uc()))
    assert cli.main(["apply", f, "--project", str(env["roots"])]) == 1
    assert "schema-ingest" in capsys.readouterr().err


def test_design_command(setup, capsys):
    (setup / "Small.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-width="100" data-tchmi-height="20"></div>'), encoding="utf-8")
    assert cli.main(["design", str(setup)]) == 0
    out = capsys.readouterr().out
    assert "[1/1] Small.content: 1 finding(s)" in out and "[TOUCH]" in out and "DONE: 1 file(s), 1 warning(s), profile balanced" in out
    assert cli.main(["design", str(setup), "--profile", "showcase"]) == 0
    assert "profile showcase" in capsys.readouterr().out


def test_examples_and_patterns_commands(env, capsys, monkeypatch):
    monkeypatch.delenv("TWINCAT_VISU_EXAMPLES", raising=False)
    assert cli.main(["examples"]) == 0
    assert "beckhoff-te2000-client-samples: 66 pages" in capsys.readouterr().out
    assert cli.main(["patterns"]) == 0
    out = capsys.readouterr().out
    assert "event-grid-page" in out and "house-dosing-valve" in out and "UNVERIFIED" in out


def test_pattern_verify_commands(env, capsys):
    pt.save("go-button", "A go button", "When something has to go.", "snippet", spec={"controls": [{"type": "TcHmiButton", "id": "Go"}]})
    assert cli.main(["pattern-verify", "go-button"]) == 0
    assert "designer_verified = True" in capsys.readouterr().out and pt.find("go-button")["designer_verified"] is True
    assert cli.main(["pattern-unverify", "go-button"]) == 0
    assert pt.find("go-button")["designer_verified"] is False
    assert cli.main(["pattern-verify", "house-card"]) == 1
    assert "not a user pattern" in capsys.readouterr().err


def test_examples_fetch_command(env, capsys, monkeypatch):
    from twincat_visu_mcp.common import corpus
    seen = {}

    def fake_fetch(dest, category, version, limit, progress=None):
        seen.update(dest=dest, category=category, version=version, limit=limit)
        progress("[1/1] fetched owner/repo (2 files)")
        return {"dest": str(dest), "repositories": 1, "fetched": 1, "skipped": 0, "failed": 0, "failed_list": []}
    monkeypatch.setattr(corpus, "fetch", fake_fetch)
    dest = env["tmp"] / "ex"
    assert cli.main(["examples-fetch", str(dest), "--category", "te2000", "--version", "1.14", "--limit", "1"]) == 0
    out = capsys.readouterr().out
    assert (seen["category"], seen["version"], seen["limit"]) == ("te2000", "1.14", 1) and seen["dest"] == dest.resolve()
    assert "[1/1] fetched owner/repo" in out and "DONE: 1 fetched" in out and "TWINCAT_VISU_EXAMPLES" in out and "do not copy" in out


def test_examples_fetch_without_git(env, capsys, monkeypatch):
    from twincat_visu_mcp.common import corpus
    monkeypatch.setattr(corpus.shutil, "which", lambda name: None)
    assert cli.main(["examples-fetch", str(env["tmp"] / "ex")]) == 1
    assert "git was not found" in capsys.readouterr().err



def full_probe_file(folder, sheet="rectangle", swap=None, name="Probe.TcVIS"):
    """A probe visualisation with every value of the sheet typed in: position and size in the members their
    paths hash to, the rest in members of their own. swap=(i, j) exchanges two typed values."""
    from test_tf1800 import element, member, visu
    from twincat_visu_mcp.tf1800 import members
    sh = members.probe_sheets()["sheets"][sheet]
    raws = [sorted(members.stored_forms(p["value"]))[0] for p in sh["properties"]]
    if swap:
        raws[swap[0]], raws[swap[1]] = raws[swap[1]], raws[swap[0]]
    ids = [members.member_id(members.EXPECTED_PATHS[p["property"]]) if p["property"] in members.EXPECTED_PATHS else 9000 + i
           for i, p in enumerate(sh["properties"])]
    f = folder / name
    f.write_text(visu([element("GenElemInst_1", sh["element_type"], "Probe", [member(i, r) for i, r in zip(ids, raws)])]), encoding="utf-8")
    return f


def test_tf1800_map_and_probe_commands(env, capsys):
    from twincat_visu_mcp.tf1800 import members
    f = full_probe_file(env["tmp"])
    assert cli.main(["tf1800-map"]) == 0
    assert "PROBE 0" in capsys.readouterr().out
    assert cli.main(["tf1800-probe", str(f), "--sheet", "rectangle"]) == 0
    out = capsys.readouterr().out
    assert "[1/3]" in out and "found     Position > X -> [1649127785]   (map had: m_StaticPosition.iX [DICTIONARY])" in out
    assert "found     Texts > Text -> [9005]   (new)" in out and "CHECK" not in out
    assert "25 found, nothing stored (add --save to store them)" in out and not members.user_map_path().exists()
    assert cli.main(["tf1800-probe", str(f), "--sheet", "rectangle", "--save"]) == 0
    assert "25 member id(s) stored as PROBE" in capsys.readouterr().out
    assert cli.main(["tf1800-map"]) == 0
    assert "PROBE 25" in capsys.readouterr().out
    assert members.MemberMap.load().writable(members.member_id("m_StaticPosition.iHeight"), "VisuFbElemSimple")
    assert cli.main(["tf1800-probe", str(f), "--sheet", "nope"]) == 1
    assert cli.main(["tf1800-probe", str(f), "--sheet", "button"]) == 1
    assert "give identifier" in capsys.readouterr().err


def test_tf1800_probe_save_is_refused_for_a_file_that_is_not_the_probe(env, capsys):
    """Review Y-F3: one matching value out of 25 was stored as PROBE, the level that allows writing."""
    from test_tf1800 import element, member, visu
    from twincat_visu_mcp.tf1800 import members
    f = env["tmp"] / "NotAProbe.TcVIS"
    f.write_text(visu([element("GenElemInst_1", "VisuFbElemSimple", "Rectangle",
                               [member(members.member_id("m_StaticPosition.iWidth"), "144"), member(9, '"PROBE_TEXT"')])]), encoding="utf-8")
    assert cli.main(["tf1800-probe", str(f), "--sheet", "rectangle"]) == 0
    out = capsys.readouterr().out
    assert "--save would be refused: 3 check(s) failed" in out
    assert cli.main(["tf1800-probe", str(f), "--sheet", "rectangle", "--save"]) == 1
    captured = capsys.readouterr()
    assert "CHECK     position and size must all be found; not found: Position > X, Position > Y, Position > Width" in captured.out
    assert "CHECK     only 2 of 25 typed values were found; at least half are needed" in captured.out
    assert ("CHECK     'Position > Height' was found in member 2422045748, which is m_StaticPosition.iWidth; "
            "m_StaticPosition.iHeight is member 2134141914") in captured.out
    assert "NOT STORED: 3 check(s) failed" in captured.err and not members.user_map_path().exists()


def test_tf1800_probe_save_is_refused_when_two_values_were_swapped(env, capsys):
    f = full_probe_file(env["tmp"], swap=(2, 3))            # width typed into height and the other way round
    assert cli.main(["tf1800-probe", str(f), "--sheet", "rectangle", "--save"]) == 1
    captured = capsys.readouterr()
    assert "'Position > Width' was found in member 2134141914, which is m_StaticPosition.iHeight" in captured.out
    assert "NOT STORED: 2 check(s) failed" in captured.err


def test_tf1800_probe_of_another_element_type_is_refused(env, capsys):
    from twincat_visu_mcp.tf1800 import members
    f = full_probe_file(env["tmp"], sheet="button")
    assert cli.main(["tf1800-probe", str(f), "--sheet", "rectangle", "--identifier", "GenElemInst_1", "--save"]) == 1
    captured = capsys.readouterr()
    assert "CHECK     the element is a VisuFbElemButton, the sheet is for VisuFbElemSimple" in captured.out and not members.user_map_path().exists()


# ------------------------------------------------------------ review 2026-12-06, batch 2 (cli 0.5)

def test_schema_ingest_add_and_replace_notes(env, mini_packages, tmp_path, capsys):
    from conftest import SYS, _write, desc
    own = tmp_path / "own"
    _write(own / "Transflo.Controls.1.0.0" / "Gauge" / "Description.json", desc("Gauge", "TcHmi.Controls.Transflo", f"{SYS}.TcHmiControl", version="1.0.0.0"))
    older = mini_packages / "Beckhoff.TwinCAT.HMI.Controls.13.0.0" / "runtimes" / "x" / "TcHmiButton" / "Description.json"
    _write(older, desc("TcHmiButton", "TcHmi.Controls.Beckhoff", f"{SYS}.TcHmiControl", version="13.0.0.0"))
    assert cli.main(["schema-ingest", str(mini_packages)]) == 0
    out = capsys.readouterr().out
    assert "[1/2] reading packages from 1 folder(s)" in out and "[2/2] written to" in out and "DONE: 14 controls" in out
    assert "older versions found and not read: Beckhoff.TwinCAT.HMI.Controls.13.0.0" in out and "NOTE:" not in out
    assert cli.main(["schema-ingest", "--add", str(own)]) == 0
    out = capsys.readouterr().out
    assert "DONE: 15 controls" in out and "Transflo.Controls.1.0.0: 1 controls, version 1.0.0.0" in out and "NOTE:" not in out
    assert cli.main(["schema-ingest", str(own)]) == 0
    out = capsys.readouterr().out
    assert "DONE: 1 controls" in out and "NOTE: the index was REPLACED and no longer holds: Beckhoff.TwinCAT.HMI.Controls, Beckhoff.TwinCAT.HMI.Framework." in out


def test_schema_ingest_failure_is_reported(env, tmp_path, capsys):
    assert cli.main(["schema-ingest", str(tmp_path / "nope")]) == 1
    err = capsys.readouterr().err
    assert "FAILED:" in err and "not a folder" in err


# ------------------------------------------------------------ review 2026-12-06, batch 3 (cli)

def test_design_command_on_a_folder_without_pages_is_not_a_pass(setup, env, capsys):
    (env["tmp"] / "Empty").mkdir()
    assert cli.main(["design", str(env["tmp"] / "Empty")]) == 1
    assert capsys.readouterr().out.startswith("NO PAGE FILES (.content, .view, .usercontrol, .partial) under the given paths: nothing was checked.")
