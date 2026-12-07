"""The notes of the second end-to-end test through Claude Code (server 0.5.2, 134 calls, 0 failed; report of
2026-12-06 15:00), one test or more per note that led to a change in 0.5.3. The numbers are the report's.

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  te2000_house_theme takes into (Designer check M3 of 0.6.1): activate only with into 'own'.
"""
import json
from pathlib import Path

import pytest

from conftest import BTN, SYS, TXT, page_src
from test_project_manifest import _hmi
from twincat_visu_mcp import server
from twincat_visu_mcp.common import backups
from twincat_visu_mcp.common.backups import BackupRun
from twincat_visu_mcp.te2000 import design as d
from twincat_visu_mcp.te2000 import page as pg
from twincat_visu_mcp.te2000.lint import collect_files
from twincat_visu_mcp.te2000.project import choose_project_file, find_project_files

CONTAINER = f"{SYS}.TcHmiContainer"


# ------------------------------------------------------------------ note 1: pattern_get on a bundle with id_prefix

def test_pattern_get_says_what_id_prefix_leaves_in_a_bundle(db):
    md = server.te2000_pattern_get(server.PatGetIn(name="house-dosing-valve", id_prefix="zz"))
    assert "- note: id_prefix renamed" in md and "DosingValve.usercontrol" in md and "Valves.content" in md
    assert "rename them in the bundle before applying it next to the original" in md
    data = json.loads(server.te2000_pattern_get(server.PatGetIn(name="house-dosing-valve", id_prefix="zz", response_format="json")))
    assert data["note"].startswith("id_prefix renamed") and data["renamed"]
    plain = json.loads(server.te2000_pattern_get(server.PatGetIn(name="house-dosing-valve", response_format="json")))
    assert "note" not in plain                     # nothing renamed: nothing to say


# -------------------------------------------------------------------- note 2: schema_search names what it left out

def test_schema_search_gives_the_total_and_how_to_see_the_rest(db):
    every = json.loads(server.te2000_schema_search(server.SearchIn(query="font", limit=200, response_format="json")))
    assert every["total"] == len(every["hits"]) >= 3 and every["more"] is None
    one = json.loads(server.te2000_schema_search(server.SearchIn(query="font", limit=1, response_format="json")))
    assert one["total"] == every["total"] and len(one["hits"]) == 1 and one["hits"][0] == every["hits"][0]
    assert one["more"].startswith(f"{every['total'] - 1} more not shown")
    md = server.te2000_schema_search(server.SearchIn(query="font", limit=1))
    assert md.startswith(f"**{every['total']} hit(s)** for 'font', the first 1 listed") and "more not shown" in md
    assert "more not shown" not in server.te2000_schema_search(server.SearchIn(query="font", limit=200))


# ------------------------------------------------------------------- note 3: binding manifest shows "uses" in markdown

def test_binding_manifest_markdown_shows_how_often_an_expression_is_used(env):
    trig = ('<script data-tchmi-target-attribute="data-tchmi-trigger" type="application/json">'
            '[{"event": "a.onAttached", "actions": [{"objectType": "Condition", "parts": [{"if": [{"compare1": '
            '{"objectType": "Symbol", "symbolExpression": "%pp%Open%/pp%"}, "compare2": {"objectType": "StaticValue", "value": true}}],'
            ' "then": [{"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%Lamp::FillColor%/ctrl%", "value": 1}]},'
            ' {"else": [{"objectType": "WriteToSymbol", "symbolExpression": "%ctrl%Lamp::FillColor%/ctrl%", "value": 2}]}]}]}]</script>')
    (env["roots"] / "Lamp.content").write_text(page_src(f'<div id="a" data-tchmi-type="{BTN}">{trig}</div>', root_id="Lamp"), encoding="utf-8")
    md = server.te2000_binding_manifest(server.ManIn(paths=[str(env["roots"])]))
    lines = [x for x in md.splitlines() if x.startswith("- ")]
    assert any("`Lamp::FillColor` (2x)" in x for x in lines)
    assert any(x.endswith("`Open`") for x in lines)                    # used once: no count


# ---------------------------------------------------------------------- note 4: house_theme refuses an invalid name

def test_house_theme_refuses_an_invalid_theme_name(env):
    with pytest.raises(Exception, match="theme name 'Bad Name!' is not valid: 1-41 letters, digits or '-'"):
        server.te2000_house_theme(server.HouseThemeIn(name="Bad Name!"))
    good = json.loads(server.te2000_house_theme(server.HouseThemeIn(name="Transflo-Dark", response_format="json")))
    assert good["theme"]["name"] == "Transflo-Dark" and good["problems"] == []
    assert good["theme"]["into"] == "active" and good["theme"]["activate"] is False


def test_house_theme_activates_only_a_theme_of_its_own(env):
    """Designer check M3 (formats.py 1.6): activate goes with into 'own'; with 'active' it is a problem."""
    own = json.loads(server.te2000_house_theme(server.HouseThemeIn(into="own", activate=True, response_format="json")))
    assert own["problems"] == [] and own["theme"]["into"] == "own" and own["theme"]["activate"] is True
    bad = json.loads(server.te2000_house_theme(server.HouseThemeIn(activate=True, response_format="json")))
    assert any("theme.activate needs into 'own'" in p for p in bad["problems"])


# ------------------------------------------------------------ note 5: pattern_save says when it replaced a pattern

SNIPPET = [{"type": "TcHmiButton", "id": "tsz_go", "props": {"left": 0, "top": 0, "width": 100, "height": 50}}]


def _save(title, fmt="markdown"):
    return server.te2000_pattern_save(server.PatSaveIn(name="test-snippet-zz", title=title, use_when="only for this test",
                                                       kind="snippet", controls=SNIPPET, response_format=fmt))


def test_pattern_save_says_when_it_replaced_an_earlier_pattern(db):
    first = json.loads(_save("Snippet one", "json"))
    assert first["replaced"] is None
    md = _save("Snippet two")
    assert "replacing the earlier user pattern of that name (snippet, 'Snippet one', saved " in md
    again = json.loads(_save("Snippet three", "json"))
    assert again["replaced"]["title"] == "Snippet two" and again["replaced"]["kind"] == "snippet"


# --------------------------------------------------------------- note 6: a path that does not exist, in our words

def test_collect_files_refuses_a_path_that_does_not_exist(tmp_path):
    (tmp_path / "A.content").write_text(page_src(""), encoding="utf-8")
    with pytest.raises(ValueError, match=r"'.*Nope\.content' does not exist: give existing page files or folders"):
        collect_files([tmp_path / "A.content", tmp_path / "Nope.content"])
    with pytest.raises(ValueError, match=r"' do not exist"):
        collect_files([tmp_path / "x", tmp_path / "y"])
    assert collect_files([tmp_path]) == [tmp_path / "A.content"]


@pytest.mark.parametrize("call", [
    lambda p: server.te2000_lint_files(server.LintIn(paths=[p])),
    lambda p: server.te2000_design_check(server.DesignIn(paths=[p])),
    lambda p: server.te2000_binding_manifest(server.ManIn(paths=[p])),
])
def test_tools_name_a_missing_path_in_the_servers_words(env, call):
    with pytest.raises(Exception) as e:
        call(str(env["roots"] / "does-not-exist"))
    assert "does not exist: give existing page files or folders" in str(e.value) and "Errno" not in str(e.value)


# ----------------------------------------------------------------- note 7: member_map says when nothing matches

def test_member_map_says_when_nothing_matches(env):
    md = server.tf1800_member_map(server.MapIn(member_id=1))
    assert md.splitlines()[-1] == "No entry matches member id 1: not seen in the corpus or the map."
    data = json.loads(server.tf1800_member_map(server.MapIn(member_id=1, evidence="PROBE", response_format="json")))
    assert data["total"] == 0 and data["note"] == "No entry matches member id 1, evidence PROBE: not seen in the corpus or the map."


def test_member_map_says_how_many_entries_it_did_not_list(env):
    data = json.loads(server.tf1800_member_map(server.MapIn(limit=1, response_format="json")))
    assert data["total"] > 1 and len(data["entries"]) == 1
    md = server.tf1800_member_map(server.MapIn(limit=1))
    assert md.splitlines()[-1] == f"**{data['total'] - 1} more not shown: call again with a higher limit (up to 500) or a filter.**"


# ------------------------------------------------------- note 8: scan_project's refusal names its own parameter

def test_scan_project_refusal_names_root_and_the_engine_keeps_project_root(env):
    _hmi(env["roots"] / "Sln" / "Hmi")
    _hmi(env["roots"] / "Sln" / "Hmi_backup")
    with pytest.raises(Exception, match=r"holds 2 projects: Hmi/Hmi.hmiproj, Hmi_backup/Hmi.hmiproj\. Give the folder of ONE project as root\.$"):
        server.te2000_scan_project(server.ScanIn(root=str(env["roots"] / "Sln")))
    sln = env["roots"] / "Sln"
    with pytest.raises(ValueError, match=r"Give the folder of ONE project as project_root\.$"):
        choose_project_file(sln, find_project_files(sln))


# ------------------------------------------------- note 9: restore names the later runs that wrote the file again

@pytest.fixture
def proj(env):
    root = env["roots"] / "Hmi"
    (root / "Pages").mkdir(parents=True)
    (root / "Pages" / "Valves.content").write_text("v1", encoding="utf-8")
    return root


def _run(proj, text, label):
    run = BackupRun(proj, label=label)
    run.save(proj / "Pages" / "Valves.content")
    (proj / "Pages" / "Valves.content").write_text(text, encoding="utf-8")
    run.close()
    return run


def test_restore_names_the_later_runs_that_wrote_the_same_file(proj):
    first = _run(proj, "v2", "dosing-valve-c")
    second = _run(proj, "v3", "engine-proof")
    assert backups.written_later(second.folder, ["Pages/Valves.content"]) == {}        # the latest run: nothing after it
    res = backups.restore(first.folder)
    assert res["restored"] == ["Pages/Valves.content"] and (proj / "Pages" / "Valves.content").read_text(encoding="utf-8") == "v1"
    assert res["written_later"] == {"Pages/Valves.content": [second.folder.name]}       # its own "before restore" run is not counted
    # a restore writes the file too: its "before restore" run is now later than the second run
    assert backups.written_later(second.folder, ["Pages/Valves.content"]) == {"Pages/Valves.content": [Path(res["state_before_restore"]).name]}


def test_written_later_ignores_runs_of_another_project_with_the_same_folder_name(proj, env):
    first = _run(proj, "v2", "a")
    other = env["roots"] / "Elsewhere" / "Hmi"
    (other / "Pages").mkdir(parents=True)
    (other / "Pages" / "Valves.content").write_text("x1", encoding="utf-8")
    _run(other, "x2", "b")                         # same backups/<Hmi> folder, other project_root
    assert backups.written_later(first.folder, ["Pages/Valves.content"]) == {}


def test_run_folders_sort_by_number_after_the_stamp():
    names = ["20261206T093741Z-10", "20261206T093741Z-9", "20261206T093700Z-2"]
    assert sorted(names, key=backups._run_order) == ["20261206T093700Z-2", "20261206T093741Z-9", "20261206T093741Z-10"]


def test_restore_command_prints_the_later_runs(proj, capsys):
    from twincat_visu_mcp import cli
    first = _run(proj, "v2", "a")
    second = _run(proj, "v3", "b")
    assert cli.main(["restore", str(first.folder)]) in (0, None)
    out = capsys.readouterr().out
    assert f"note: Pages/Valves.content was written again after that run, by {second.folder.name}; this restore went back past that run too" in out


# ------------------------------------------- note 12: texts whose colour comes from the theme are counted, not lost

def _check(body):
    page = pg.parse_text(page_src(body, root_attrs=' data-tchmi-width="800" data-tchmi-height="480"'), "Page.content")
    return d.check_page(page, d.load_profile("balanced"))


def test_design_coverage_counts_texts_whose_colour_comes_from_the_theme(env):
    card = (f'<div id="card" data-tchmi-type="{CONTAINER}" data-tchmi-left="0" data-tchmi-top="0" data-tchmi-width="400" data-tchmi-height="200">'
            '<script data-tchmi-target-attribute="data-tchmi-background-color" type="application/json">{"color": "#1c1e22"}</script>'
            f'<div id="t" data-tchmi-type="{TXT}" data-tchmi-text="Title">'
            '<script data-tchmi-target-attribute="data-tchmi-text-color" type="application/json">{"color": "#f0f0f0"}</script></div>'
            f'<div id="start" data-tchmi-type="{BTN}" data-tchmi-text="Start" data-tchmi-class-names="tf-button"></div>'
            f'<div id="bound" data-tchmi-type="{TXT}" data-tchmi-text="x" data-tchmi-text-color="%s%PLC1.MAIN.c%/s%"></div>'
            f'<div id="empty" data-tchmi-type="{TXT}"></div></div>')
    cov = _check(card)["coverage"]
    assert cov["contrast_checked"] == 1 and cov["contrast_unknown_background"] == 0 and cov["contrast_unknown_text"] == 2
    (env["roots"] / "Page.content").write_text(page_src(card, root_id="Page"), encoding="utf-8")
    md = server.te2000_design_check(server.DesignIn(paths=[str(env["roots"])]))
    assert "contrast on 1 texts (0 more have a theme-defined background, 2 more take their text colour from the theme or a binding)" in md
