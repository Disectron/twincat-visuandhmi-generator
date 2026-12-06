"""Engine stability S5: Function actions checked against the function descriptions (*.function.json) of the
ingested packages and of the project.

What is checked, and what is not (engine.py 1.7, schema.py 1.4):
  - a trigger's Function action that passes fewer parameters than the function requires, or more than it takes
    (a rest parameter takes any number), is a REF warning;
  - a ContextReference argument (ctx) is not counted: the framework puts it in;
  - a name that differs from a known function's name in letter case alone is a REF warning;
  - so is a full name in a namespace whose functions are known but which is not among them (an invented
    TcHmi.Functions.Beckhoff.FormatNumber once the Functions package is ingested);
  - a short name nothing has, and a full name in a namespace nothing describes, are left alone (a package that
    is not ingested, a function registered by script alone);
  - a Function object outside the trigger list (a formatter, a row classes provider) is not checked: the control
    passes its leading parameters.
Measured on the 761 trigger Function actions of the public projects against TcHmiProject6's 62 package
descriptions and each project's own (ROADMAP, Engine stability S5).

Version history
  1.0  2026-12-06  First version.
  1.1  2026-12-06  The namespace rule is back (Ryan's run: the recipe functions are in Functions 14.7.3, not in
                   another package as the first version claimed).
  1.2  2026-12-06  schema.py 1.5 (roadmap R1): a function description keeps its description text.
"""
import json
from pathlib import Path

import pytest

from conftest import BTN, SYS, _write, page_src, write_packages
from twincat_visu_mcp.te2000 import engine, schema
from twincat_visu_mcp.te2000.schema import SchemaDB, find_function, project_functions, read_function_description

GEN = "tchmi:general#/definitions/"
CTX = "tchmi:framework#/definitions/ContextReference"
HMIPROJ = ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="12.0">\n  <ItemGroup>\n'
           '    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>\n')


def fn_file(path: Path, name: str, namespace: str = "TcHmi.Functions.Beckhoff", args=(), version: str = "") -> Path:
    """A function description as Beckhoff writes it; args: (name, type, required[, rest])."""
    d = {"$schema": "../TcHmiFramework/Schema/FunctionDescription.Schema.json",
         "function": {"name": name, "namespace": namespace, "returnValue": {"type": GEN + "String"},
                      "arguments": [{"name": a[0], "type": a[1], "required": a[2], "restParameter": a[3] if len(a) > 3 else False}
                                    for a in args]}}
    if version:
        d["version"] = {"full": version}
    _write(path, d)
    return path


def action(fn, n=0):
    return {"objectType": "Function", "fn": fn, "fnParams": [{"objectType": "StaticValue", "valueType": GEN + "String", "value": str(i)}
                                                            for i in range(n)]}


def desc(*args):
    return {"name": "F", "namespace": "N", "arguments": [{"name": a[0], "type": a[1], "required": a[2], "rest": a[3] if len(a) > 3 else False}
                                                       for a in args], "result": None, "version": ""}


def told(act, d, functions=None):
    out = []
    engine._check_function_call(act, d, lambda what, text: out.append((what, text)), functions)
    return out


# ------------------------------------------------------------------------------------- reading descriptions

def test_a_function_description_is_read_with_its_arguments_and_version(tmp_path):
    p = fn_file(tmp_path / "SetLocale.function.json", "SetLocale", args=[("ctx", CTX, True), ("locale", GEN + "String", True),
                                                                          ("more", GEN + "Any", False, True)], version="14.7.3.0")
    full, d = read_function_description(p)
    assert full == "TcHmi.Functions.Beckhoff.SetLocale"
    assert d == {"name": "SetLocale", "namespace": "TcHmi.Functions.Beckhoff", "result": GEN + "String", "version": "14.7.3.0", "description": "",
                 "arguments": [{"name": "ctx", "type": CTX, "required": True, "rest": False},
                               {"name": "locale", "type": GEN + "String", "required": True, "rest": False},
                               {"name": "more", "type": GEN + "Any", "required": False, "rest": True}]}


def test_a_function_without_namespace_or_version_and_odd_argument_entries(tmp_path):
    p = tmp_path / "Plain.function.json"
    _write(p, {"function": {"name": "Plain", "arguments": ["not an object", {"name": "x"}], "returnValue": "not an object"}})
    full, d = read_function_description(p)
    assert full == "Plain" and d["namespace"] == "" and d["version"] == "" and d["result"] is None
    assert d["arguments"] == [{"name": "x", "type": None, "required": False, "rest": False}]


@pytest.mark.parametrize("content", [{"x": 1}, {"function": {"name": ""}}, {"function": "SetLocale"}, ["not", "an", "object"]])
def test_a_file_that_holds_no_function_is_none(tmp_path, content):
    p = tmp_path / "X.function.json"
    _write(p, content)
    assert read_function_description(p) is None


def test_a_broken_function_description_raises(tmp_path):
    p = tmp_path / "Broken.function.json"
    p.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ValueError):
        read_function_description(p)


def test_project_functions_reads_the_projects_own_and_leaves_out_skipped_and_broken_files(tmp_path):
    fn_file(tmp_path / "Functions" / "Add.function.json", "Add", "TcHmi.Functions.Hmi", [("a", GEN + "Number", True)])
    fn_file(tmp_path / "Scripts" / "deep" / "Fmt.function.json", "Fmt", "")
    fn_file(tmp_path / "Packages" / "Beckhoff.TwinCAT.HMI.Functions.14.7.3" / "SetLocale.function.json", "SetLocale")
    (tmp_path / "Functions" / "Broken.function.json").write_text("{", encoding="utf-8")
    _write(tmp_path / "Functions" / "Empty.function.json", {"nothing": True})
    found = project_functions(tmp_path, ["Packages"])
    assert sorted(found) == ["Fmt", "TcHmi.Functions.Hmi.Add"]
    assert found["TcHmi.Functions.Hmi.Add"]["file"] == "Functions/Add.function.json"
    assert found["Fmt"]["file"] == "Scripts/deep/Fmt.function.json"
    assert "TcHmi.Functions.Beckhoff.SetLocale" in project_functions(tmp_path)          # nothing skipped


def test_find_function_by_full_name_or_by_a_short_name_only_one_function_has():
    functions = {"A.SetLocale": {"name": "SetLocale"}, "A.Join": {"name": "Join"}, "B.Join": {"name": "Join"}}
    assert find_function(functions, "A.SetLocale") is functions["A.SetLocale"]
    assert find_function(functions, "SetLocale") is functions["A.SetLocale"]
    assert find_function(functions, "B.Join") is functions["B.Join"]
    assert find_function(functions, "Join") is None                             # two functions have it
    assert find_function(functions, "Nothing") is None
    assert find_function({}, "SetLocale") is None


# ------------------------------------------------------------------------------------------------- ingest

def functions_package(root: Path, version: str, *names: str) -> Path:
    base = root / f"Beckhoff.TwinCAT.HMI.Functions.{version}" / "runtimes" / "native1.12-tchmi"
    for n in names:
        fn_file(base / n / f"{n}.function.json", n, args=[("value", GEN + "Any", True)], version=f"{version}.0")
    return root


def test_ingest_reads_the_function_descriptions_of_the_packages(env, tmp_path):
    pkgs = write_packages(tmp_path / "pkgs")
    fn_file(pkgs / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi" / "Fn" / "ToTimeString.function.json",
            "ToTimeString", args=[("value", GEN + "Number", True)], version="14.1.0.0")
    functions_package(pkgs, "14.7.3", "SetLocale", "Logout")
    idx = schema.ingest([pkgs])
    fns = idx["function_descriptions"]
    assert sorted(fns) == ["TcHmi.Functions.Beckhoff.Logout", "TcHmi.Functions.Beckhoff.SetLocale", "TcHmi.Functions.Beckhoff.ToTimeString"]
    assert fns["TcHmi.Functions.Beckhoff.ToTimeString"]["package"] == "Beckhoff.TwinCAT.HMI.Controls.14.1.0"
    assert fns["TcHmi.Functions.Beckhoff.SetLocale"]["package"] == "Beckhoff.TwinCAT.HMI.Functions.14.7.3"
    packages = {p["name"]: p for p in idx["packages"]}
    assert packages["Beckhoff.TwinCAT.HMI.Functions.14.7.3"] == {"name": "Beckhoff.TwinCAT.HMI.Functions.14.7.3", "controls": 0,
                                                                "functions": 2, "versions": ["14.7.3.0"]}
    assert packages["Beckhoff.TwinCAT.HMI.Controls.14.1.0"]["functions"] == 1
    assert packages["Beckhoff.TwinCAT.HMI.Controls.14.1.0"]["versions"] == ["14.1.0.0"]
    assert "functions" not in packages["Beckhoff.TwinCAT.HMI.Framework.14.0.0"]
    assert SchemaDB(idx).function_descriptions() == fns
    assert SchemaDB.load().function_descriptions() == fns                       # written to the data folder


def test_an_unreadable_function_description_is_listed_as_skipped(env, tmp_path):
    pkgs = write_packages(tmp_path / "pkgs")
    bad = pkgs / "Beckhoff.TwinCAT.HMI.Controls.14.1.0" / "runtimes" / "native1.12-tchmi" / "Fn" / "Bad.function.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("{", encoding="utf-8")
    idx = schema.ingest([pkgs])
    assert idx["function_descriptions"] == {} and any("Bad.function.json" in s for s in idx["skipped"])


def test_a_functions_only_package_is_added_to_an_ingested_schema_and_replaces_its_older_version(env, tmp_path):
    first = schema.ingest([write_packages(tmp_path / "pkgs")])
    added = schema.ingest([functions_package(tmp_path / "f1", "14.7.3", "SetLocale", "Logout")], add=True)
    assert added["controls"] == first["controls"]                              # nothing of the schema lost
    assert sorted(added["function_descriptions"]) == ["TcHmi.Functions.Beckhoff.Logout", "TcHmi.Functions.Beckhoff.SetLocale"]
    assert [p["name"] for p in added["packages"]] == ["Beckhoff.TwinCAT.HMI.Controls.14.1.0", "Beckhoff.TwinCAT.HMI.Framework.14.0.0",
                                                      "Beckhoff.TwinCAT.HMI.Functions.14.7.3"]
    newer = schema.ingest([functions_package(tmp_path / "f2", "14.8.1", "SetLocale")], add=True)
    assert sorted(newer["function_descriptions"]) == ["TcHmi.Functions.Beckhoff.SetLocale"]     # Logout went with 14.7.3
    assert newer["function_descriptions"]["TcHmi.Functions.Beckhoff.SetLocale"]["package"] == "Beckhoff.TwinCAT.HMI.Functions.14.8.1"
    assert "Beckhoff.TwinCAT.HMI.Functions.14.7.3" not in [p["name"] for p in newer["packages"]]


def test_adding_a_control_package_keeps_the_function_descriptions_of_the_others(env, tmp_path):
    schema.ingest([functions_package(write_packages(tmp_path / "pkgs"), "14.7.3", "SetLocale")])
    own = tmp_path / "own" / "Transflo.Controls.1.0.0" / "Gauge"
    _write(own / "Description.json", {"$schema": "x/ControlDescription.Schema.json", "name": "Gauge", "namespace": "Transflo",
                                      "base": f"{SYS}.TcHmiControl", "version": {"full": "1.0.0.0"}, "attributes": []})
    idx = schema.ingest([tmp_path / "own"], add=True)
    assert "Transflo.Gauge" in idx["controls"] and list(idx["function_descriptions"]) == ["TcHmi.Functions.Beckhoff.SetLocale"]


def test_a_functions_only_package_alone_is_refused(env, tmp_path):
    folder = functions_package(tmp_path / "f", "14.7.3", "SetLocale")
    with pytest.raises(ValueError, match="No control Description.json files found") as e:
        schema.ingest([folder])                                                # replacing the schema with no controls
    assert "can be added" not in str(e.value)
    with pytest.raises(ValueError, match="can be added to an ingested schema"):
        schema.ingest([folder], add=True)                                      # nothing ingested to add them to
    assert not schema.index_path().exists()


def test_an_index_older_than_the_function_descriptions_has_none(env, tmp_path):
    idx = schema.ingest([write_packages(tmp_path / "pkgs")])
    idx.pop("function_descriptions")
    assert SchemaDB(idx).function_descriptions() == {}


# ------------------------------------------------------------------------------- the rule for one call

def test_fewer_parameters_than_required_is_a_warning_and_ctx_is_not_counted():
    d = desc(("ctx", CTX, True), ("recipe", GEN + "String", True), ("target", GEN + "String", True), ("opt", GEN + "Any", False))
    assert told(action("Teach", 2), d) == []                                   # ctx is put in by the framework
    assert told(action("Teach", 3), d) == []                                   # the optional one given
    assert told(action("Teach", 1), d) == [("fn-args:Teach", "'Teach' needs at least 2 parameter(s) (recipe, target); the Function action passes 1")]
    assert told({"objectType": "Function", "fn": "Teach"}, d)[0][1].endswith("passes 0")      # no fnParams at all


def test_more_parameters_than_the_function_takes_is_a_warning_unless_it_has_a_rest_parameter():
    assert told(action("One", 2), desc(("a", GEN + "Any", True))) == [
        ("fn-args:One", "'One' takes 1 parameter(s) (a); the Function action passes 2")]
    assert told(action("None", 1), desc()) == [("fn-args:None", "'None' takes 0 parameter(s) (none); the Function action passes 1")]
    assert told(action("Join", 7), desc(("first", GEN + "Any", True), ("rest", GEN + "Any", False, True))) == []
    assert told(action("Join", 0), desc(("rest", GEN + "Any", True, True))) == []         # a rest parameter is never "needed"


def test_an_unknown_name_is_reported_when_it_differs_in_letter_case_or_its_namespace_is_known():
    functions = {"TcHmi.Functions.Beckhoff.SetLocale": desc(), "TcHmi.Functions.Beckhoff.CreateBinding": desc()}
    for full, d in functions.items():
        d["name"], d["namespace"] = full.rsplit(".", 1)[1], full.rsplit(".", 1)[0]
    assert told(action("TcHmi.Functions.Beckhoff.setlocale"), None, functions) == [
        ("fn:TcHmi.Functions.Beckhoff.setlocale", "a Function action calls 'TcHmi.Functions.Beckhoff.setlocale'; the function is named "
                                                  "'TcHmi.Functions.Beckhoff.SetLocale' (function names are case-sensitive)")]
    assert told(action("createBinding"), None, functions)[0][1].endswith("named 'CreateBinding' (function names are case-sensitive)")
    assert told(action("TcHmi.Functions.Beckhoff.FormatNumber", 2), None, functions) == [
        ("fn:TcHmi.Functions.Beckhoff.FormatNumber", "a Function action calls 'TcHmi.Functions.Beckhoff.FormatNumber', which the known "
                                                     "functions of TcHmi.Functions.Beckhoff do not include (te2000_schema_search finds the "
                                                     "functions there; a function of a package or file that is not ingested needs its "
                                                     "*.function.json)")]
    assert told(action("TcHmi.Functions.Other.Anything"), None, functions) == []           # a namespace nothing describes
    assert told(action("FormatNumber"), None, functions) == []                             # a short name nothing has
    assert told(action("Whatever"), None, None) == []
    assert told(action("TcHmi.Functions.Beckhoff.X"), None, None) == []


def test_a_short_name_several_functions_have_is_not_checked():
    functions = {"A.Join": {**desc(), "name": "Join"}, "B.Join": {**desc(), "name": "Join"}}
    assert told(action("Join", 9), None, functions) == []                     # exact, but which one is meant is not known
    assert told(action("join"), None, functions)[0][1].endswith("named 'Join' (function names are case-sensitive)")


# ------------------------------------------------------------------------------------- through the engine

@pytest.fixture
def hmi(env):
    root = env["roots"] / "Hmi"
    (root / "Pages").mkdir(parents=True)
    (root / "Hmi.hmiproj").write_text(HMIPROJ, encoding="utf-8")
    (root / "Desktop.view").write_text(page_src('<div id="dsk_Title" data-tchmi-type="TcHmi.Controls.Beckhoff.TcHmiButton"></div>',
                                                root_type=f"{SYS}.TcHmiView", root_id="Desktop"), encoding="utf-8")
    return root


@pytest.fixture
def fn_db(env, tmp_path):
    """The synthetic schema with the functions package added."""
    pkgs = functions_package(write_packages(tmp_path / "pkgs"), "14.7.3", "SetLocale")
    fn_file(pkgs / "Beckhoff.TwinCAT.HMI.Functions.14.7.3" / "runtimes" / "native1.12-tchmi" / "Logout" / "Logout.function.json",
            "Logout", args=[("ctx", CTX, True)])
    return SchemaDB(schema.ingest([pkgs]))


def plan_with(db, hmi, *actions):
    b1 = {"type": "TcHmiButton", "id": "b1", "props": {"left": 1, "top": 1, "width": 100, "height": 40,
                                                        "trigger": [{"event": "b1.onPressed", "actions": list(actions)}]}}
    pl = engine.plan({"name": "fa", "files": [{"dir": "Pages", "spec": {"file_name": "P.content", "root": {"props": {"width": 400, "height": 300}},
                                                                        "controls": [b1]}}]}, hmi, db)
    assert pl["ok"], pl["problems"]
    return [(f.level, f.control, f.message) for f in pl["findings"] if f.rule == "REF"]


def test_the_engine_checks_calls_into_the_ingested_packages(fn_db, hmi):
    assert plan_with(fn_db, hmi, action("TcHmi.Functions.Beckhoff.SetLocale", 1), action("Logout"),
                     action("TcHmi.Functions.Recipes.TeachRecipe", 4)) == []                # a namespace nothing describes
    assert plan_with(fn_db, hmi, action("SetLocale"), action("TcHmi.Functions.Beckhoff.logout"), action("TcHmi.Functions.Beckhoff.FormatNumber")) == [
        ("WARN", "b1", "'SetLocale' needs at least 1 parameter(s) (value); the Function action passes 0"),
        ("WARN", "b1", "a Function action calls 'TcHmi.Functions.Beckhoff.logout'; the function is named 'TcHmi.Functions.Beckhoff.Logout' "
                       "(function names are case-sensitive)"),
        ("WARN", "b1", "a Function action calls 'TcHmi.Functions.Beckhoff.FormatNumber', which the known functions of "
                       "TcHmi.Functions.Beckhoff do not include (te2000_schema_search finds the functions there; a function of a "
                       "package or file that is not ingested needs its *.function.json)")]


def test_the_engine_checks_calls_into_the_projects_own_functions(db, hmi):
    fn_file(hmi / "Functions" / "AddValue.function.json", "AddValue", "TcHmi.Functions.Hmi",
            [("ctx", CTX, True), ("a", GEN + "Number", True), ("b", GEN + "Number", True)])
    assert plan_with(db, hmi, action("TcHmi.Functions.Hmi.AddValue", 2)) == []
    assert plan_with(db, hmi, action("AddValue", 3)) == [
        ("WARN", "b1", "'AddValue' takes 2 parameter(s) (a, b); the Function action passes 3")]


def test_without_any_function_description_no_function_action_is_checked(db, hmi):
    assert db.function_descriptions() == {}
    assert plan_with(db, hmi, action("TcHmi.Functions.Beckhoff.setlocale", 5), action("Anything")) == []


def test_a_function_object_outside_the_trigger_list_is_not_checked(fn_db, hmi):
    """A formatter or row classes provider is called by the control with its own leading parameters (the public
    projects pass 0 of a row classes provider's 3)."""
    trigger = json.dumps([{"event": "b1.onPressed", "actions": [action("SetLocale")]}])
    other = json.dumps({"objectType": "Function", "fn": "SetLocale", "fnParams": []})
    text = page_src(f'<div id="b1" data-tchmi-type="{BTN}">\n'
                    f'<script data-tchmi-target-attribute="data-tchmi-state-Images" type="application/json">{other}</script>\n'
                    f'<script data-tchmi-target-attribute="data-tchmi-trigger" type="application/json">{trigger}</script>\n</div>')
    findings = []
    engine._check_references(fn_db, hmi, [({"spec": {"file_name": "P.content"}}, {"text": text})], {"b1": BTN}, set(), findings, {})
    assert [(f.rule, f.message) for f in findings] == [("REF", "'SetLocale' needs at least 1 parameter(s) (value); the Function action passes 0")]
