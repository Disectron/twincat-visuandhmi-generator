"""The release gate of 0.6.1: R1 (the project context) and the Designer check verified, tested and scored.

  - project.choose_project_file(): a solution folder with backup copies of the project means the project the
    .sln lists (TcHmiProject6: TcHmiProject6_backup_2026-12-05, tools/hmi-library/backup_before_register);
  - tools/engine_proof.py 1.2: step 7 scores te2000_project_context on the copy, step 8 checks the schema
    references of the files written (S2) and leaves the record tools/designer_check.py scores against;
  - tools/designer_check.py 1.0: the files after TcXaeShell (A1-A5) and the points only a person sees (M1-M7),
    one point each, PASS only with all of them.

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  Designer check M3 (engine 1.9, engine_proof 1.3, designer_check 1.1): the solution has Base-Dark
                   active with a Base-Dark.theme holding only $schema, as TcHmiProject6 has; the bundle's theme goes
                   into it and the R1 theme check asks that the active theme did not change - a bundle that
                   activates a theme of its own now fails it. designer_check takes the newest proof copy when no
                   folder is given, and a comma after y / n is not part of the note.
  1.2  2026-12-07  designer_check 1.2: A4 finds the build's .js anywhere in the copy (also in .engineering_servers
                   beside the HMI project folder) and, without it, names the .js files the build did write.
  1.3  2026-12-07  Designer check A4 (engine 1.10, engine_proof 1.4, designer_check 1.3): the solution has
                   TcHmiProject6's tsconfig.tpl.json and tsconfig.json (ES2022, no "files"); the proof puts the
                   code-behind into "files" of both and checks it in step 8; without a template the proof fails.
                   A4 without JavaScript says whether the tsconfig.json of the build lists the file.
"""
import importlib.util
import json
import os
import shutil
import time
from pathlib import Path

import pytest

from conftest import write_packages  # noqa: F401  (the fixture packages the solution below holds)
from twincat_visu_mcp.common.registry import load_house
from twincat_visu_mcp.te2000 import context
from twincat_visu_mcp.te2000.project import choose_project_file, find_project_files, sln_projects

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ("ThemeDescription.Schema.json", "LocalizationDescription.Schema.json", "UserControlConfig.Schema.json")


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def proof():
    return load("engine_proof")


@pytest.fixture(scope="module")
def dc():
    return load("designer_check")


@pytest.fixture
def isolated(monkeypatch):
    """engine_proof sets TWINCAT_VISU_DATA and the import path for its own process: both are put back after."""
    import sys
    monkeypatch.setenv("TWINCAT_VISU_DATA", "unused")
    monkeypatch.setattr(sys, "path", list(sys.path))


def ci_tools():
    return load_test_module("test_local_ci_tools")


def load_test_module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def button(cid, **props):
    return {"type": "TcHmiButton", "id": cid, "props": {"left": 10, "top": 10, "width": 100, "height": 40, **props}}


PROOF_THEME = {"name": "Proof-Dark", "classes": {"tf-card": {"BackgroundColor": {"color": "#222222"}}}}


def bundle(tmp_path, handler_control="prf_Reset", theme=PROOF_THEME):
    """A bundle with every kind of file the real engine-proof bundle has: user control with a parameter, page,
    two languages, code-behind, theme."""
    b = {"name": "proof", "files": [
        {"dir": "UserControls", "spec": {"file_name": "Card.usercontrol", "root": {"props": {"width": 200, "height": 100}},
                                         "controls": [button("Card_Go")], "parameters": [{"name": "Title", "type": "String"}]}},
        {"dir": "Pages", "spec": {"file_name": "Proof.content", "root": {"props": {"width": 800, "height": 480}},
                                  "controls": [button("prf_Reset", text="%l%PRF_RESET%/l%", **{"class-names": ["tf-card"]})]}}],
        "localization": {"en": {"PRF_RESET": "Reset"}, "de": {"PRF_RESET": "Zuruecksetzen"}},
        "code_behind": [{"file_name": "CodeBehindProof.ts", "handlers": [{"event": f"{handler_control}.onPressed", "body": "console.log('x');"}]}],
        "theme": theme}
    f = tmp_path / "proof.bundle.json"
    f.write_text(json.dumps(b), encoding="utf-8")
    return f


def ryans_solution(tmp_path, schemas=True):
    """TcHmiProject6 as on Ryan's PC (two backup copies of the project; Base-Dark active, its Base-Dark.theme holding
    only $schema), with the Framework's schema files."""
    sol, hmi = ci_tools().with_backups(tmp_path)
    fw = next((hmi / "Packages").glob("Beckhoff.TwinCAT.HMI.Framework.*"))
    if schemas:
        folder = fw / "runtimes" / "native1.12-tchmi" / "Schema"
        folder.mkdir(parents=True, exist_ok=True)
        for name in SCHEMAS:
            (folder / name).write_text("{}", encoding="utf-8")
    cfg_file = hmi / "Properties" / "tchmiconfig.json"
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    cfg["activeTheme"] = "Base-Dark"
    cfg["themes"] = {"Base-Dark": {"resources": [{"name": "Themes/Base-Dark/Base-DarkStyle.css", "description": "", "type": "Stylesheet"},
                                                 {"name": "Themes/Base-Dark/Base-Dark.theme", "description": "", "type": "ThemedValues"}],
                                   "replacesThemeForControls": [], "replacesThemeForPackageComponents": []}}
    cfg_file.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    (hmi / "Themes" / "Base-Dark").mkdir(parents=True)
    (hmi / "Themes" / "Base-Dark" / "Base-Dark.theme").write_text(json.dumps(
        {"$schema": f"./../../Packages/{fw.name}/runtimes/native1.12-tchmi/Schema/ThemeDescription.Schema.json"}, indent=2), encoding="utf-8")
    (hmi / "Themes" / "Base-Dark" / "Base-DarkStyle.css").write_text("", encoding="utf-8")
    for name, framework in (("tsconfig.tpl.json", "$(Beckhoff.TwinCAT.HMI.Framework).InstallPath"),
                            ("tsconfig.json", f"../Packages/{fw.name}/runtimes/native1.12-tchmi")):
        (hmi / name).write_text(json.dumps(TSCONFIG(framework), indent=2), encoding="utf-8")
    return sol, hmi


def TSCONFIG(framework: str) -> dict:
    """TcHmiProject6's tsconfig.tpl.json / tsconfig.json after the build of 2026-12-07 02:00 (a4-triage-2.txt), cut
    to the keys that matter: ES2022, no "files", the framework's TcHmi.d.ts alone under "include"."""
    return {"$schema": "http://json.schemastore.org/tsconfig", "compileOnSave": True,
            "compilerOptions": {"module": "ES2022", "target": "ES2022", "noEmitOnError": True},
            "exclude": ["bin/" if framework.startswith("..") else "$(Output).Path/"], "include": [f"{framework}/TcHmi.d.ts"]}


def run_proof(proof, tmp_path, capsys, **kw):
    sol, hmi = ryans_solution(tmp_path, kw.pop("schemas", True))
    rc = proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(bundle(tmp_path, **kw))])
    out = capsys.readouterr().out
    return rc, out, next((tmp_path / "out").iterdir())


# ----------------------------------------------------------------------------------- the project a folder means

SLN = ('Microsoft Visual Studio Solution File, Format Version 12.00\n'
       'Project("{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}") = "Hmi", "Hmi\\Hmi.hmiproj", "{1}"\nEndProject\n'
       'Project("{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}") = "Plc", "Plc\\Plc.tsproj", "{2}"\nEndProject\n')


def three_projects(root: Path, sln_text: str = SLN) -> Path:
    for rel in ("Hmi/Hmi.hmiproj", "Hmi_backup_2026-12-05/Hmi.hmiproj", "tools/hmi-library/backup_before_register/Hmi.hmiproj"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("<Project />", encoding="utf-8")
    (root / "Sln.sln").write_text(sln_text, encoding="utf-8-sig")
    return root


def test_the_solution_folder_means_the_project_the_sln_lists(tmp_path):
    root = three_projects(tmp_path / "Sln")
    assert sln_projects(root / "Sln.sln") == ["Hmi/Hmi.hmiproj"]
    chosen, note = choose_project_file(root, find_project_files(root))
    assert chosen == root / "Hmi" / "Hmi.hmiproj"
    assert note == ("project folder: Hmi (the HMI project Sln.sln lists; 2 more project file(s) below the folder are not in it: "
                    "Hmi_backup_2026-12-05/Hmi.hmiproj, tools/hmi-library/backup_before_register/Hmi.hmiproj)")


@pytest.mark.parametrize("sln_text", [
    SLN.replace('"Plc", "Plc\\Plc.tsproj"', '"Old", "Hmi_backup_2026-12-05\\Hmi.hmiproj"'),   # lists two of them
    "Microsoft Visual Studio Solution File\n",                                                   # lists none
])
def test_a_sln_that_does_not_name_exactly_one_of_them_decides_nothing(tmp_path, sln_text):
    root = three_projects(tmp_path / "Sln", sln_text)
    with pytest.raises(ValueError, match=r"holds 3 projects: .*Give the folder of ONE project as project_root\.$"):
        choose_project_file(root, find_project_files(root))


def test_an_unreadable_sln_is_passed_over(tmp_path):
    root = three_projects(tmp_path / "Sln")
    (root / "Broken.sln").mkdir()                                      # sorted before Sln.sln; reading it fails
    assert choose_project_file(root, find_project_files(root))[0] == root / "Hmi" / "Hmi.hmiproj"


def test_the_context_command_on_ryans_solution_folder(env, tmp_path, capsys):
    """The refusal Ryan got on 0.6.0 ("holds 3 projects ... as the folder"): now the project of the .sln."""
    from twincat_visu_mcp import cli
    sol, hmi = ryans_solution(tmp_path)
    assert cli.main(["context", str(sol), "--section", "project"]) == 0
    out = capsys.readouterr().out
    assert "## Project `TcHmiProject6/TcHmiProject6.hmiproj`" in out and "the HMI project TcHmiProject6.sln lists; 2 more project file(s)" in out
    shutil.rmtree(hmi)                                                 # the listed project gone: three become two, none chosen
    assert cli.main(["context", str(sol)]) == 1
    assert capsys.readouterr().err.rstrip().endswith("Give the folder of ONE project as the folder argument.")


# ----------------------------------------------------------------------------------------- engine proof 1.2

def test_the_engine_proof_scores_r1_and_leaves_the_record(proof, tmp_path, capsys, isolated):
    rc, out, copy = run_proof(proof, tmp_path, capsys)
    assert rc == 0, out
    assert "R1 SCORE: 9/9" in out and "ok   the solution folder means the same project (the .sln, not its backup copies)" in out
    assert out.count("\n      ok   ") >= 9 + 4                        # 9 R1 checks, 4 schema references
    record = json.loads((copy / ".twincat-visu-proof.json").read_text(encoding="utf-8"))
    assert record["hmi_project"] == "TcHmiProject6/TcHmiProject6.hmiproj" and record["theme"] == "Base-Dark"
    assert record["pages"] == ["UserControls/Card.usercontrol", "Pages/Proof.content"] and record["code_behind"] == ["CodeBehindProof.ts"]
    assert len(record["written"]) == 7 and set(record["config"]) == {"TcHmiProject6/Properties/tchmiconfig.json", "TcHmiProject6/TcHmiProject6.hmiproj",
                                                                     "TcHmiProject6/tsconfig.tpl.json", "TcHmiProject6/tsconfig.json"}
    assert all(c["ok"] for c in record["r1"]) and len(record["r1"]) == 9 and all(s["ok"] for s in record["schemas"])
    assert "Localization/en.localization" in record["listed"] and "Pages/Proof.content" in record["listed"]
    assert f'python tools\\designer_check.py "{copy}"' in out
    assert "ok   the bundle's theme classes are in the project's active theme, and the active theme did not change: " \
           "active Base-Dark (before: Base-Dark); 1 class(es) in it" in out
    theme = json.loads((copy / "TcHmiProject6" / "Themes" / "Base-Dark" / "Base-Dark.theme").read_text(encoding="utf-8-sig"))
    assert theme["$schema"].endswith("ThemeDescription.Schema.json") and list(theme["controlClassValues"]) == ["tf-card"]
    assert json.loads((copy / "TcHmiProject6" / "Properties" / "tchmiconfig.json").read_text(encoding="utf-8-sig"))["activeTheme"] == "Base-Dark"


def test_a_bundle_that_activates_a_theme_of_its_own_fails_r1(proof, tmp_path, capsys, isolated):
    """What broke M3 in TcHmiProject6: the proof activated a theme of its own. 1.2 scored that as a pass."""
    own = {**PROOF_THEME, "into": "own", "activate": True}
    rc, out, _ = run_proof(proof, tmp_path, capsys, theme=own)
    assert rc == 1 and "R1 SCORE: 8/9" in out
    assert "R1: the bundle's theme classes are in the project's active theme, and the active theme did not change: " \
           "active Proof-Dark (before: Base-Dark)" in out
    assert "WARN" in out and "'Proof-Dark' becomes the active theme" in out


def test_a_schema_reference_that_does_not_resolve_fails_the_proof(proof, tmp_path, capsys, isolated):
    rc, out, copy = run_proof(proof, tmp_path, capsys, schemas=False)
    assert rc == 1 and "ENGINE PROOF: FAIL" in out
    assert "S2: the $schema of Themes/Base-Dark/Base-Dark.theme does not resolve: ./../../Packages/" in out
    assert not any(s["ok"] for s in json.loads((copy / ".twincat-visu-proof.json").read_text(encoding="utf-8"))["schemas"])


def test_an_r1_check_that_fails_fails_the_proof(proof, tmp_path, capsys, isolated):
    """A code-behind handler for a control no page has: the engine only warns, the R1 score names it."""
    rc, out, _ = run_proof(proof, tmp_path, capsys, handler_control="prf_Gone")
    assert rc == 1 and "R1 SCORE: 8/9" in out
    assert "R1: every control the code-behind written names is on a page: CodeBehindProof.ts:" in out and "prf_Gone" in out


def test_r1_checks_say_n_a_for_what_a_bundle_does_not_write(proof, tmp_path, capsys, isolated):
    sol, hmi = ryans_solution(tmp_path)
    lone = ci_tools().bundle_file(tmp_path)                            # one page, nothing else
    assert proof.main(["--project", str(sol), "--into", str(tmp_path / "out"), "--bundle", str(lone)]) == 0
    out = capsys.readouterr().out
    assert "R1 SCORE: 5/5 (n/a: not in this bundle)" in out and out.count("      n/a  ") == 4


# ------------------------------------------------------------------------------------------- designer check

def answers(tmp_path, **override):
    a = {f"M{i}": "y" for i in range(1, 8)}
    a.update(override)
    f = tmp_path / "answers.json"
    f.write_text(json.dumps(a), encoding="utf-8")
    return str(f)


def built(copy: Path):
    """What a TcXaeShell build leaves: the code-behind's JavaScript, newer than the record."""
    js = copy / "TcHmiProject6" / "CodeBehindProof.js"
    js.write_text("// built", encoding="utf-8")
    later = time.time() + 5
    os.utime(js, (later, later))
    return js


def test_the_designer_check_passes_when_every_point_does(proof, dc, tmp_path, capsys, isolated):
    _, _, copy = run_proof(proof, tmp_path, capsys)
    built(copy)
    assert dc.main([str(copy), "--answers", answers(tmp_path), "--report-to", str(tmp_path / "local-ci")]) == 0
    out = capsys.readouterr().out
    for step in ("[1/5]", "[2/5]", "[3/5]", "[4/5]", "[5/5] DESIGNER CHECK: PASS, score 12/12"):
        assert step in out
    assert "ok   A4 the build wrote JavaScript for every code-behind file: CodeBehindProof.ts -> TcHmiProject6/CodeBehindProof.js" in out
    for folder in (copy, tmp_path / "local-ci"):
        result = json.loads((folder / "designer-check.json").read_text(encoding="utf-8"))
        assert result["verdict"] == "PASS" and result["score"] == "12/12" and len(result["points"]) == 12
        md = (folder / "designer-check.md").read_text(encoding="utf-8")
        assert md.startswith("# Designer check: PASS, score 12/12") and "## R1 checks of the engine proof: 9/9" in md


def test_what_tcxaeshell_changed_is_shown_and_scored(proof, dc, tmp_path, capsys, isolated):
    _, _, copy = run_proof(proof, tmp_path, capsys)
    built(copy)
    cfg = copy / "TcHmiProject6" / "Properties" / "tchmiconfig.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["content"] = []                                               # the Designer dropped the page list entry
    cfg.write_text(json.dumps(data), encoding="utf-8")
    (copy / "TcHmiProject6" / "CodeBehindProof.ts").unlink()
    assert dc.main([str(copy), "--answers", answers(tmp_path, M3="n, the button is grey", M7="")]) == 1
    out = capsys.readouterr().out
    assert "changed   TcHmiProject6/Properties/tchmiconfig.json (keys now:" in out
    assert "GONE      TcHmiProject6/CodeBehindProof.ts" in out
    assert "FAIL A1 every file the engine wrote is still there: gone: TcHmiProject6/CodeBehindProof.ts" in out
    assert "FAIL A2 tchmiconfig.json still lists the pages, the theme and the code-behind module (S1): missing: Pages/Proof.content" in out
    assert ("FAIL M3 the page written opens in the Designer: the title and button show the house colours, and every text is "
            "readable and not cut off (the controls keep the look of the project's active theme): the button is grey") in out
    assert "FAIL M7" in out and "no answer" in out
    assert "[5/5] DESIGNER CHECK: FAIL, score 8/12" in out


def test_without_a_build_and_with_a_rewritten_project_file(proof, dc, tmp_path, capsys, isolated):
    _, _, copy = run_proof(proof, tmp_path, capsys)
    hmiproj = copy / "TcHmiProject6" / "TcHmiProject6.hmiproj"
    hmiproj.write_text(hmiproj.read_text(encoding="utf-8").replace('Include="Pages\\Proof.content"', 'Include="Pages\\Other.content"'), encoding="utf-8")
    assert dc.main([str(copy), "--answers", answers(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "FAIL A3 the project file still lists the files written: not listed any more: Pages/Proof.content" in out
    assert ("FAIL A4 the build wrote JavaScript for every code-behind file: no JavaScript built for: CodeBehindProof.ts; "
            "no .js file in the copy is newer than the engine proof (was the copy built?); tsconfig.json lists it in its files") in out
    assert "changed   TcHmiProject6/TcHmiProject6.hmiproj (" in out


def test_the_proof_lists_the_code_behind_for_the_typescript_build(proof, tmp_path, capsys, isolated):
    """What A4 found in TcHmiProject6: TcXaeShell compiles only what "files" of the tsconfig files lists."""
    rc, out, copy = run_proof(proof, tmp_path, capsys)
    assert rc == 0
    assert "config  tsconfig.tpl.json: files: CodeBehindProof.ts" in out and "config  tsconfig.json: files: CodeBehindProof.ts" in out
    assert "ok   CodeBehindProof.ts for the TypeScript build: tsconfig.tpl.json: in its files" in out
    assert "ok   CodeBehindProof.ts for the TypeScript build: tsconfig.json: in its files" in out
    hmi = copy / "TcHmiProject6"
    for name in ("tsconfig.tpl.json", "tsconfig.json"):
        doc = json.loads((hmi / name).read_text(encoding="utf-8"))
        assert list(doc)[-1] == "files" and doc["files"] == ["CodeBehindProof.ts"]
        assert doc["include"][0].endswith("/TcHmi.d.ts")                       # the rest as it was
    record = json.loads((copy / ".twincat-visu-proof.json").read_text(encoding="utf-8"))
    assert record["tool"] == "engine_proof 1.4" and {"TcHmiProject6/tsconfig.tpl.json", "TcHmiProject6/tsconfig.json"} <= set(record["config"])
    assert [c["ok"] for c in record["compile"]] == [True, True]


def test_a_project_without_a_typescript_build_fails_the_proof(proof, tmp_path, capsys, isolated, monkeypatch):
    real = ryans_solution

    def without_tsconfig(tmp, schemas=True):
        sol, hmi = real(tmp, schemas)
        for name in ("tsconfig.tpl.json", "tsconfig.json"):
            (hmi / name).unlink()
        return sol, hmi
    monkeypatch.setitem(globals(), "ryans_solution", without_tsconfig)
    rc, out, _ = run_proof(proof, tmp_path, capsys)
    assert rc == 1 and "the project has no tsconfig.tpl.json: TcXaeShell compiles no TypeScript in it" in out
    assert "compile: CodeBehindProof.ts: tsconfig.tpl.json: not there: the project has no TypeScript build" in out


def test_a4_says_when_the_builds_tsconfig_does_not_list_the_file(proof, dc, tmp_path, capsys, isolated):
    _, _, copy = run_proof(proof, tmp_path, capsys)
    f = copy / "TcHmiProject6" / "tsconfig.json"
    doc = json.loads(f.read_text(encoding="utf-8"))
    doc.pop("files")                                                   # as TcHmiProject6's build left it
    f.write_text(json.dumps(doc), encoding="utf-8")
    assert dc.main([str(copy), "--answers", answers(tmp_path)]) == 1
    assert ("no .js file in the copy is newer than the engine proof (was the copy built?); tsconfig.json does not list "
            "CodeBehindProof.ts in its files (the build compiles only those)") in capsys.readouterr().out
    f.write_text("{not json", encoding="utf-8")
    assert dc.main([str(copy), "--answers", answers(tmp_path)]) == 1
    assert "(was the copy built?); tsconfig.json not readable" in capsys.readouterr().out


def test_a4_finds_the_javascript_outside_the_hmi_project_folder(proof, dc, tmp_path, capsys, isolated):
    """The solution folder of the copy holds .engineering_servers beside the HMI project; 1.1 looked only inside it."""
    _, _, copy = run_proof(proof, tmp_path, capsys)
    js = built(copy)
    served = copy / ".engineering_servers" / "TcHmiProject6" / "www" / "codebehindproof.js"
    served.parent.mkdir(parents=True)
    js.rename(served)
    assert dc.main([str(copy), "--answers", answers(tmp_path)]) == 0
    assert ("ok   A4 the build wrote JavaScript for every code-behind file: CodeBehindProof.ts -> "
            ".engineering_servers/TcHmiProject6/www/codebehindproof.js") in capsys.readouterr().out


def test_a4_names_the_javascript_the_build_did_write(proof, dc, tmp_path, capsys, isolated):
    _, _, copy = run_proof(proof, tmp_path, capsys)
    for i in range(12):
        js = built(copy)
        js.rename(js.with_name(f"Other{i:02}.js"))
    old = copy / "TcHmiProject6" / "CodeBehindProof.js"          # there, but from before the engine proof
    old.write_text("// old", encoding="utf-8")
    os.utime(old, (1, 1))
    assert dc.main([str(copy), "--answers", answers(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert ("FAIL A4 the build wrote JavaScript for every code-behind file: no JavaScript built for: CodeBehindProof.ts; "
            ".js files newer than the engine proof: TcHmiProject6/Other00.js, ") in out
    assert "TcHmiProject6/Other09.js (+2 more)" in out and "Other10.js" not in out


def test_the_questions_are_asked_until_answered(proof, dc, tmp_path, capsys, isolated, monkeypatch):
    _, _, copy = run_proof(proof, tmp_path, capsys)
    built(copy)
    replies = iter(["", "maybe", "y", "y", "y", "n Error List shows TS2304", "y", "y", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
    assert dc.main([str(copy)]) == 1
    result = json.loads((copy / "designer-check.json").read_text(encoding="utf-8"))
    m4 = next(p for p in result["points"] if p["id"] == "M4")
    assert m4 == {"id": "M4", "point": "Build: the Error List is empty for the code-behind file", "ok": False, "detail": "Error List shows TS2304"}
    assert result["score"] == "11/12"


def test_without_a_folder_the_newest_proof_copy_is_scored(proof, dc, tmp_path, capsys, isolated, monkeypatch):
    """A paste block once carried a placeholder for the copy's folder, and it was run literally."""
    monkeypatch.setattr(dc, "PROOF_DIR", tmp_path / "out")
    assert dc.main(["--answers", answers(tmp_path)]) == 1
    assert "FAILED: no proof copy in" in capsys.readouterr().out
    _, _, copy = run_proof(proof, tmp_path, capsys)
    built(copy)
    older = tmp_path / "out" / "TcHmiProject6-proof-20000101-000000"
    older.mkdir()
    (older / ".twincat-visu-proof.json").write_text(json.dumps({"created": 1}), encoding="utf-8")
    (tmp_path / "out" / "TcHmiProject6-proof-29991231-235959").mkdir()          # no record: not a proof copy
    assert dc.main(["--answers", answers(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert f"the newest proof copy: {copy}" in out and "score 12/12" in out


def test_newest_copy_reads_the_records(dc, tmp_path):
    assert dc.newest_copy(tmp_path / "missing") is None and dc.newest_copy(tmp_path) is None
    for name, created in (("a-proof-1", 5), ("b-proof-2", 9), ("c-proof-3", None)):
        (tmp_path / name).mkdir()
        (tmp_path / name / ".twincat-visu-proof.json").write_text("[]" if created is None else json.dumps({"created": created}), encoding="utf-8")
    assert dc.newest_copy(tmp_path) == tmp_path / "b-proof-2"


def test_the_designer_check_needs_the_record_and_readable_answers(dc, tmp_path, capsys):
    assert dc.main([str(tmp_path)]) == 1
    assert "FAILED: no readable .twincat-visu-proof.json" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert dc.main([str(tmp_path), "--answers", str(bad)]) == 1
    assert "FAILED: --answers" in capsys.readouterr().out


def test_a_record_without_code_behind_needs_no_build(dc, tmp_path, capsys):
    copy = tmp_path / "copy"
    (copy / "Hmi" / "Properties").mkdir(parents=True)
    (copy / "Hmi" / "Hmi.hmiproj").write_text('<Project><ItemGroup><Content Include="P.content" /></ItemGroup></Project>', encoding="utf-8")
    (copy / "Hmi" / "Properties" / "tchmiconfig.json").write_text(json.dumps({"content": [{"url": "P.content"}]}), encoding="utf-8")
    (copy / "Hmi" / "P.content").write_text("x", encoding="utf-8")
    (copy / ".twincat-visu-proof.json").write_text(json.dumps({
        "created": time.time(), "created_text": "now", "hmi_project": "Hmi/Hmi.hmiproj", "written": {"Hmi/P.content": "0" * 64},
        "config": {}, "pages": ["P.content"], "code_behind": [], "theme": None, "listed": ["P.content"], "schemas": [], "r1": []}),
        encoding="utf-8")
    assert dc.main([str(copy), "--answers", answers(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "ok   A4 the build wrote JavaScript for every code-behind file: no code-behind in the bundle" in out
    assert "changed   Hmi/P.content (1 lines now)" in out and "score 12/12" in out


def test_the_engine_and_the_scan_take_the_project_the_sln_lists(db, env, tmp_path):
    """te2000_apply_bundle and te2000_scan_project on Ryan's solution folder: the project, not a refusal."""
    from twincat_visu_mcp.te2000 import engine
    from twincat_visu_mcp.te2000.project import scan_project
    sol, hmi = ryans_solution(env["roots"])
    pl = engine.plan(json.loads(ci_tools().bundle_file(tmp_path).read_text(encoding="utf-8")), sol, db)
    assert pl["ok"], pl["problems"]
    assert [o.path for o in pl["outputs"]] == ["TcHmiProject6/Pages/Proof.content"]
    scan = scan_project(sol)
    assert scan["project_files"] == ["TcHmiProject6/TcHmiProject6.hmiproj"]
    assert any("the HMI project TcHmiProject6.sln lists" in n for n in scan["notes"])
