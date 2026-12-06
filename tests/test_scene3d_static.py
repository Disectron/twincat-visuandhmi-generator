"""The 3D control (controls/Scene3d): consistency of its files, checked without a JavaScript engine.

The behaviour of the control is tested by the JavaScript unit tests in controls/tests (run-3d-tests.cmd).
These checks catch what a JavaScript test cannot: a definition file and a script that drifted apart, an
import of a file that is not there, a test file that was never added to the test run."""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "controls"
CTRL = ROOT / "Scene3d"
DESC = json.loads((CTRL / "Description.json").read_text(encoding="utf-8"))
MAIN = (CTRL / "Scene3d.js").read_text(encoding="utf-8")
JS_FILES = sorted(p for p in CTRL.rglob("*.js") if p.parent.name != "lib") + sorted((ROOT / "tests").glob("*.js")) + [ROOT / "tests" / "run-node.mjs"]
IMPORT = re.compile(r"""^\s*import\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]""", re.M)
CSS = "TcHmi_Controls_Transflo_Scene3d"


def test_definition_names_the_control_as_the_script_registers_it():
    assert (DESC["name"], DESC["namespace"], DESC["base"]) == ("Scene3d", "TcHmi.Controls.Transflo", "TcHmi.Controls.System.TcHmiControl")
    assert "TcHmi.Controls.registerEx('Scene3d', 'TcHmi.Controls.Transflo', Scene3d);" in MAIN
    assert "export class Scene3d extends TcHmi.Controls.System.TcHmiControl" in MAIN


@pytest.mark.parametrize("a", DESC["attributes"], ids=lambda a: a["name"])
def test_every_attribute_has_its_setter_and_getter_in_the_script(a):
    assert a["name"] == "data-tchmi-" + re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", a["propertyName"]).lower()
    assert a["propertySetterName"] == "set" + a["propertyName"] and a["propertyGetterName"] == "get" + a["propertyName"]
    assert re.search(rf"^\s+{a['propertySetterName']}\(valueNew\) \{{", MAIN, re.M), "setter missing"
    assert re.search(rf"^\s+{a['propertyGetterName']}\(\) \{{", MAIN, re.M), "getter missing"
    assert f"{{ propertyName: '{a['propertyName']}' }}" in MAIN, "the setter must raise onPropertyChanged"


def test_every_setter_in_the_script_is_declared():
    setters = set(re.findall(r"^\s+(set[A-Z]\w*)\(valueNew\) \{", MAIN, re.M))
    assert setters == {a["propertySetterName"] for a in DESC["attributes"]}


@pytest.mark.parametrize("e", DESC["events"], ids=lambda e: e["name"])
def test_every_declared_event_is_raised(e):
    assert f"this.__id + '{e['name']}'" in MAIN


def test_every_raised_event_is_declared():
    raised = set(re.findall(r"this\.__id \+ '(\.on\w+)'", MAIN)) - {".onPropertyChanged"}
    assert raised == {e["name"] for e in DESC["events"]}
    assert DESC["defaultDesignerEvent"] in raised


@pytest.mark.parametrize("f", DESC["functions"], ids=lambda f: f["name"])
def test_every_declared_function_exists(f):
    assert re.search(rf"^\s+{f['name']}\(\) \{{", MAIN, re.M)


def test_files_named_in_the_definition_exist():
    names = [DESC["template"]] + [d["name"] for d in DESC["dependencyFiles"]] + [i["name"] for i in DESC["icons"]] + [t["schema"] for t in DESC["dataTypes"]]
    assert [n for n in names if not (CTRL / n).is_file()] == []
    assert [d["type"] for d in DESC["dependencyFiles"]] == ["EsModule", "Stylesheet"]


def test_template_and_style_use_the_classes_the_script_looks_for():
    template = (CTRL / "Template.html").read_text(encoding="utf-8")
    style = (CTRL / "Style.css").read_text(encoding="utf-8")
    assert f"const CSS = '{CSS}';" in MAIN
    for suffix in ("-Template", "-view", "-message"):
        assert f'class="{CSS}{suffix}' in template and f".{CSS}{suffix}" in style and f"CSS + '{suffix}'" in MAIN


def test_scene_type_is_defined_and_matches_the_core():
    types = json.loads((CTRL / "Schema" / "Types.Schema.json").read_text(encoding="utf-8"))["definitions"]
    scene_attr = next(a for a in DESC["attributes"] if a["propertyName"] == "Scene")
    name = scene_attr["type"].rsplit("/", 1)[1]
    assert name in types and "TcHmi.Controls.Transflo.Scene3d" in types
    core = (CTRL / "core" / "scene.js").read_text(encoding="utf-8")
    shapes = re.search(r"export const SHAPES = \{([^}]*)\}", core).group(1)
    assert types[name]["properties"]["parts"]["items"]["properties"]["shape"]["enum"] == re.findall(r"(\w+):", shapes)
    numeric = re.findall(r"'([a-z.]+)'", re.search(r"export const NUMERIC_PROPERTIES = \[(.*?)\];", core, re.S).group(1))
    state = re.findall(r"'([a-z.]+)'", re.search(r"export const STATE_PROPERTIES = \[(.*?)\];", core, re.S).group(1))
    assert types[name]["properties"]["motions"]["items"]["properties"]["property"]["enum"] == numeric + state
    limits = dict(re.findall(r"(\w+): (\d+)", re.search(r"export const LIMITS = \{([^}]*)\}", core).group(1)))
    assert types[name]["properties"]["parts"]["maxItems"] == int(limits["parts"]) and types[name]["properties"]["motions"]["maxItems"] == int(limits["motions"])


@pytest.mark.parametrize("path", JS_FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_import_points_at_a_file_that_exists(path):
    text = path.read_text(encoding="utf-8")
    for target in IMPORT.findall(text):
        assert target.startswith("."), f"{target}: only relative imports work without an import map"
        assert target.endswith((".js", ".mjs")), f"{target}: the browser needs the file extension"
        assert (path.parent / target).resolve().is_file(), f"{path.name} imports {target}, which does not exist"


def test_the_core_knows_neither_the_browser_nor_the_3d_library():
    for f in sorted((CTRL / "core").glob("*.js")):
        code = "\n".join(line for line in f.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("//"))
        for word in ("document.", "window.", "three.module", "TcHmi.", "requestAnimationFrame", "fetch("):
            assert word not in code, f"{f.name} uses {word}"
        assert all(t.startswith("./") for t in IMPORT.findall(code)), f"{f.name} imports from outside core/"


def test_only_the_adapter_imports_the_3d_library():
    users = [p.relative_to(CTRL).as_posix() for p in CTRL.rglob("*.js") if p.parent.name != "lib" and "three.module" in p.read_text(encoding="utf-8")]
    assert users == ["adapter/threeRenderer.js"]


def test_the_3d_library_is_shipped_with_its_licence():
    lib = CTRL / "lib" / "three.module.min.js"
    assert lib.stat().st_size > 400_000 and "SPDX-License-Identifier: MIT" in lib.read_text(encoding="utf-8")[:300]
    assert "MIT License" in (CTRL / "lib" / "three.LICENSE.txt").read_text(encoding="utf-8")


def test_every_test_file_is_part_of_the_test_run():
    tests = sorted(p.name for p in (ROOT / "tests").glob("*.test.js"))
    listed = re.findall(r"import './([\w.]+)';", (ROOT / "tests" / "all.js").read_text(encoding="utf-8"))
    assert sorted(listed) == tests and len(tests) == 8
    core = sorted(p.stem for p in (CTRL / "core").glob("*.js"))
    assert [c for c in core if f"{c}.test.js" not in tests] == [], "a core module without its own test file"


def test_every_source_file_starts_with_a_header_and_version_history():
    for p in JS_FILES + [CTRL / "Style.css"]:
        head = p.read_text(encoding="utf-8")[:4000]
        assert head.lstrip().startswith(("//", "/*")), p.name
        if p.name not in ("all.js", "run-node.mjs") and not p.name.endswith(".test.js"):
            assert "Version history" in head, p.name


def test_renderer_adapters_offer_the_same_calls():
    names = lambda text: set(re.findall(r"^    (?:async )?([a-z]\w*)\([^)]*\) \{", text, re.M))
    null = names((CTRL / "adapter" / "nullRenderer.js").read_text(encoding="utf-8")) - {"constructor", "names", "of"}
    three = names((CTRL / "adapter" / "threeRenderer.js").read_text(encoding="utf-8")) - {"constructor"}
    assert null == three == {"clear", "setBackground", "setLights", "addPart", "loadModel", "dropModel", "updatePart", "setCamera", "resize", "render",
                             "pick", "dispose"}


def test_pages_for_the_browser_exist():
    for name in ("demo.html", "webgl-probe.html", "tests/run.html", "run-3d-tests.cmd", "README.md"):
        assert (ROOT / name).is_file(), name
    probe = (ROOT / "webgl-probe.html").read_text(encoding="utf-8")
    assert "<script src=" not in probe and "import " not in probe, "the panel test must be one file without dependencies"
