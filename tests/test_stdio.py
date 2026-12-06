"""End-to-end over the real stdio protocol: starts the server as a child process and calls the tools.
Works with MCP Python SDK 1.x and 2.x (the result flag is isError in 1.x, is_error in 2.x)."""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from conftest import BTN, SYS, page_src, write_packages
from twincat_visu_mcp.te2000 import schema

EXPECTED = {"te2000_schema_status", "te2000_schema_get", "te2000_schema_search", "te2000_type_get", "te2000_scan_project",
            "te2000_lint_files", "te2000_build_page", "te2000_binding_manifest", "te2000_lessons_list", "te2000_lessons_add_pending",
            "te2000_apply_bundle", "te2000_examples_status", "te2000_find_examples", "te2000_example_get", "te2000_pattern_list",
            "te2000_pattern_get", "te2000_pattern_save", "te2000_design_check", "tf1800_scan_files", "tf1800_find_elements",
            "tf1800_diff_files", "tf1800_member_map", "tf1800_probe_sheet", "tf1800_probe_check", "te2000_house_theme", "te2000_schema_ingest",
            "te2000_project_context"}


def failed(res) -> bool:
    return bool(getattr(res, "isError", getattr(res, "is_error", False)))


def text(res) -> str:
    return res.content[0].text


def session_env(env):
    e = dict(os.environ)
    e.update({"TWINCAT_VISU_DATA": str(env["data"]), "TWINCAT_VISU_ROOTS": str(env["roots"])})
    return e


def run(env, coro_fn):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "twincat_visu_mcp"], env=session_env(env))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await coro_fn(s)
    return asyncio.run(go())


def call(s, tool, /, **params):
    """`tool` is positional-only: several tools have a parameter called `name`."""
    return s.call_tool(tool, {"params": params})


def test_tools_and_resources_are_listed(env):
    async def body(s):
        tools = {t.name: t for t in (await s.list_tools()).tools}
        res = {str(x.uri) for x in (await s.list_resources()).resources}
        return tools, res
    tools, res = run(env, body)
    assert set(tools) == EXPECTED
    assert all(t.description and len(t.description) > 40 for t in tools.values())
    assert res >= {"visu://te2000/rules", "visu://te2000/palette", "visu://te2000/lessons"}


def test_schema_tools_explain_missing_ingest(env):
    async def body(s):
        return await call(s, "te2000_schema_status")
    r = run(env, body)
    assert failed(r) and "schema-ingest" in text(r) and "te2000_schema_ingest" in text(r)


def test_schema_tools(env, mini_packages):
    schema.ingest([mini_packages])

    async def body(s):
        return (await call(s, "te2000_schema_status", response_format="json"),
                await call(s, "te2000_schema_get", control="TcHmiButton", name_filter="font", response_format="json"),
                await call(s, "te2000_schema_get", control="TcHmiNope"),
                await call(s, "te2000_schema_search", query="shadow", response_format="json"),
                await call(s, "te2000_type_get", type="BoxShadowList", response_format="json"),
                await call(s, "te2000_type_get", type="NoSuchType"))
    status, get, miss, search, typ, typ_miss = run(env, body)
    assert json.loads(text(status))["controls"] == 14
    g = json.loads(text(get))
    assert g["control"] == BTN and {a["attribute"] for a in g["attributes"]} == {"data-tchmi-text-font-size", "data-tchmi-text-font-size-unit", "data-tchmi-text-font-weight"}
    assert g["is_container"] is False and ".onStateChanged" in g["events"]
    assert failed(miss) and "not in the ingested schema" in text(miss)
    found = json.loads(text(search))
    assert any(h["kind"] == "attribute" for h in found["hits"]) and found["total"] == len(found["hits"]) and found["more"] is None
    assert json.loads(text(typ))["kinds"] == ["array"]
    assert failed(typ_miss)


def test_project_tools_and_access_control(env, mini_packages):
    schema.ingest([mini_packages])
    (env["roots"] / "Desktop.view").write_text(page_src(f'<div id="MainRegion" data-tchmi-type="{SYS}.TcHmiRegion" data-tchmi-width="800" data-tchmi-height="480"></div>',
                                                         root_type=f"{SYS}.TcHmiView", root_id="Desktop"), encoding="utf-8")
    (env["roots"] / "Bad.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-left="abc" data-tchmi-text="%s%PLC1.MAIN.x%/s%"></div>', root_id="Bad"), encoding="utf-8")

    async def body(s):
        return (await call(s, "te2000_scan_project", root=str(env["roots"]), response_format="json"),
                await call(s, "te2000_lint_files", paths=[str(env["roots"])], response_format="json"),
                await call(s, "te2000_binding_manifest", paths=[str(env["roots"])], response_format="json"),
                await call(s, "te2000_lint_files", paths=[str(env["tmp"])]),
                await call(s, "te2000_scan_project", root=str(env["roots"] / "missing")))
    scan, lint, man, outside, missing = run(env, body)
    sc = json.loads(text(scan))
    assert sc["files"] == 2 and sc["regions"][0]["id"] == "MainRegion" and "all_ids" not in sc
    assert sc["schema_vs_project"] == [] and any("No .hmiproj" in n for n in sc["notes"])
    li = json.loads(text(lint))
    assert li["counts"]["ERROR"] == 1 and li["findings"][0]["rule"] == "VALUE"
    assert json.loads(text(man))["bindings"][0]["expression"] == "PLC1.MAIN.x"
    assert failed(outside) and "outside the allowed folders" in text(outside)
    assert failed(missing)


def test_build_preview_write_overwrite_and_rejection(env, mini_packages):
    schema.ingest([mini_packages])
    spec = {"file_name": "Alarms.content", "root": {"props": {"width": 800, "height": 480}},
            "controls": [{"type": "TcHmiButton", "id": "alm_ack", "props": {"left": 10, "top": 10, "text": "Ack"}}]}
    bad = {"file_name": "Alarms.content", "controls": [{"type": "TcHmiButton", "id": "alm_ack", "props": {"colour": "red"}}]}
    target = env["roots"] / "Pages" / "Alarms.content"

    async def body(s):
        base = {"project_root": str(env["roots"]), "relative_dir": "Pages"}
        preview = await call(s, "te2000_build_page", spec=spec, response_format="json", **base)
        existed_after_preview = target.exists()
        written = await call(s, "te2000_build_page", spec=spec, write=True, response_format="json", **base)
        again = await call(s, "te2000_build_page", spec=spec, write=True, **base)
        over = await call(s, "te2000_build_page", spec=spec, write=True, overwrite=True, response_format="json", **base)
        rejected = await call(s, "te2000_build_page", spec=bad, write=True, **base)
        escape = await call(s, "te2000_build_page", spec=spec, write=True, project_root=str(env["roots"]), relative_dir="../outside")
        return preview, existed_after_preview, written, again, over, rejected, escape
    preview, existed_after_preview, written, again, over, rejected, escape = run(env, body)
    assert json.loads(text(preview))["written"] is None and existed_after_preview is False
    w = json.loads(text(written))
    assert w["written"] == str(target.resolve()) and target.exists() and "Existing Item" in w["next_step"]
    assert 'id="alm_ack"' in target.read_text(encoding="utf-8")
    assert failed(again) and "overwrite=true" in text(again)
    ov = json.loads(text(over))
    assert not failed(over) and not target.with_suffix(".content.bak").exists()
    assert (Path(ov["backup_folder"]) / "files" / "Pages" / target.name).is_file()
    assert failed(rejected) and "'colour' is not a property" in text(rejected)
    assert failed(escape) and "inside the project" in text(escape)


def test_build_refuses_an_id_used_in_another_file(env, mini_packages):
    schema.ingest([mini_packages])
    (env["roots"] / "Other.content").write_text(page_src(f'<div id="taken" data-tchmi-type="{BTN}"></div>', root_id="Other"), encoding="utf-8")
    spec = {"file_name": "New.content", "controls": [{"type": "TcHmiButton", "id": "taken"}]}

    async def body(s):
        return await call(s, "te2000_build_page", project_root=str(env["roots"]), spec=spec)
    r = run(env, body)
    assert failed(r) and "already exists in another file" in text(r)


def test_lessons_tools(env):
    async def body(s):
        listed = await call(s, "te2000_lessons_list", status="promoted", response_format="json")
        added = await call(s, "te2000_lessons_add_pending", title="A lesson logged over the protocol", wrong="w", right="r",
                           evidence="INFERRED", source="test", response_format="json")
        dup = await call(s, "te2000_lessons_add_pending", title="A lesson logged over the protocol", wrong="w", right="r", evidence="INFERRED", source="test")
        return listed, added, dup
    listed, added, dup = run(env, body)
    assert len(json.loads(text(listed))) == 5
    assert json.loads(text(added))["status"] == "pending"
    assert failed(dup) and "Duplicate" in text(dup)


def test_every_answer_is_sent_once(env):
    """No structured copy of the text ({"result": "..."}): a client showed JSON inside JSON, and every answer was
    twice as long (end-to-end test, 2026-12-06; server 0.5.2). An empty lesson list says so."""
    async def body(s):
        return (await call(s, "te2000_lessons_list", status="pending"),
                await call(s, "te2000_lessons_list", status="pending", response_format="json"),
                (await s.list_tools()).tools)
    md, js, tools = run(env, body)
    assert text(md) == "No lessons with status pending." and json.loads(text(js)) == []
    for r in (md, js):
        assert getattr(r, "structuredContent", getattr(r, "structured_content", None)) is None
    assert all(getattr(t, "outputSchema", getattr(t, "output_schema", None)) is None for t in tools)


def test_unknown_parameter_is_refused(env):
    async def body(s):
        return await call(s, "te2000_lessons_list", nonsense=1)
    assert failed(run(env, body))


# ------------------------------------------------------------------- 0.3: engine, examples, patterns, design, tf1800

def run_with(env, extra, coro_fn):
    """Like run(), with extra environment variables for the server process."""
    async def go():
        e = session_env(env)
        e.pop("TWINCAT_VISU_EXAMPLES", None)
        e.update(extra)
        params = StdioServerParameters(command=sys.executable, args=["-m", "twincat_visu_mcp"], env=e)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await coro_fn(s)
    return asyncio.run(go())


UC_SPEC = {"file_name": "Valve.usercontrol", "parameters": [{"name": "Title", "type": "String"}],
           "controls": [{"type": "TcHmiTextblock", "id": "Valve_Title", "props": {"text": "%pp%Title%/pp%"}}]}
HOST_PAGE = {"file_name": "Valves.content", "controls": [{"type": "TcHmiUserControlHost", "id": "vlv_One", "props": {
    "target-user-control": "UserControls/Valve.usercontrol", "Title": "Valve 1", "width": 200, "height": 80}}]}
BUNDLE = {"name": "valves", "files": [{"dir": "Pages", "spec": HOST_PAGE}, {"dir": "UserControls", "spec": UC_SPEC}]}


def test_apply_bundle_plans_then_writes_everything(env, mini_packages):
    schema.ingest([mini_packages])
    root = env["roots"] / "Hmi"
    root.mkdir()
    (root / "Hmi.hmiproj").write_text('<Project>\n  <ItemGroup>\n    <Content Include="Desktop.view">\n      <SubType>Content</SubType>\n    </Content>\n  </ItemGroup>\n</Project>', encoding="utf-8")

    async def body(s):
        plan = await call(s, "te2000_apply_bundle", project_root=str(root), bundle=BUNDLE, response_format="json")
        exists_after_plan = (root / "Pages").exists()
        written = await call(s, "te2000_apply_bundle", project_root=str(root), bundle=BUNDLE, write=True, register_in_project=True, response_format="json")
        again = await call(s, "te2000_apply_bundle", project_root=str(root), bundle=BUNDLE, write=True)
        bad = dict(BUNDLE, files=[{"dir": "Pages", "spec": dict(HOST_PAGE, controls=[dict(HOST_PAGE["controls"][0], props={"target-user-control": "UserControls/Valve.usercontrol", "Nope": 1})])},
                                  BUNDLE["files"][1]])
        refused = await call(s, "te2000_apply_bundle", project_root=str(root), bundle=bad, write=True, overwrite=True)
        outside = await call(s, "te2000_apply_bundle", project_root=str(env["tmp"]), bundle=BUNDLE)
        return plan, exists_after_plan, written, again, refused, outside
    plan, exists_after_plan, written, again, refused, outside = run(env, body)
    p = json.loads(text(plan))
    assert p["ok"] and p["applied"] is None and exists_after_plan is False
    assert [(o["path"], o["action"]) for o in p["outputs"]] == [("Pages/Valves.content", "create"), ("UserControls/Valve.usercontrol", "create"),
                                                               ("UserControls/Valve.usercontrol.json", "create")]
    assert "text" not in p["outputs"][0] and len(p["registration"]["missing"]) == 3
    w = json.loads(text(written))["applied"]
    assert len(w["written"]) == 3 and len(w["registered"]) == 3 and w["not_in_project_file"] == []
    assert (root / "UserControls" / "Valve.usercontrol.json").is_file() and "Valves.content" in (root / "Hmi.hmiproj").read_text(encoding="utf-8")
    assert (env["data"] / "bundles" / "valves.bundle.json").is_file()
    assert "unchanged: 3" in text(again)
    assert failed(refused) and "'Nope' is not a parameter" in text(refused)
    assert failed(outside) and "outside the allowed folders" in text(outside)


def test_build_page_writes_the_parameter_file_of_a_user_control(env, mini_packages):
    schema.ingest([mini_packages])

    async def body(s):
        return await call(s, "te2000_build_page", project_root=str(env["roots"]), relative_dir="UserControls", spec=UC_SPEC, write=True, response_format="json")
    r = json.loads(text(run(env, body)))
    assert r["parameter_file"]["name"] == "Valve.usercontrol.json" and r["parameter_file"]["written"] is True
    doc = json.loads((env["roots"] / "UserControls" / "Valve.usercontrol.json").read_text(encoding="utf-8"))
    assert doc["parameters"][0]["propertyName"] == "Title"


def test_example_and_pattern_tools(env, mini_packages):
    schema.ingest([mini_packages])
    extra = env["tmp"] / "mine"
    extra.mkdir()
    (extra / "Own.content").write_text(page_src(f'<div id="Go" data-tchmi-type="{BTN}" data-tchmi-text="Start"></div>', root_id="Own"), encoding="utf-8")

    async def body(s):
        return (await call(s, "te2000_examples_status", response_format="json"),
                await call(s, "te2000_find_examples", control="TcHmiButton", source="mine", response_format="json"),
                await call(s, "te2000_find_examples", text="WriteToSymbol", limit=2, response_format="json"),
                await call(s, "te2000_find_examples"),
                await call(s, "te2000_example_get", source="mine", file="Own.content", id_prefix="pg", file_name="Copy.content", response_format="json"),
                await call(s, "te2000_example_get", source="mine", file="../secret.txt"),
                await call(s, "te2000_pattern_list", response_format="json"),
                await call(s, "te2000_pattern_get", name="house-card", id_prefix="ovw", response_format="json"),
                await call(s, "te2000_pattern_get", name="no-such"),
                await call(s, "te2000_pattern_save", name="go-button", title="A go button", use_when="When something has to go.", kind="snippet",
                           controls=[{"type": "TcHmiButton", "id": "Go", "props": {"text": "Go"}}]),
                await call(s, "te2000_pattern_save", name="bad-one", title="A bad one", use_when="Never, it does not build.", kind="snippet",
                           controls=[{"type": "TcHmiButton", "id": "Go", "props": {"nope": 1}}]),
                await call(s, "te2000_pattern_list", origin="user", response_format="json"))
    status, find, find2, find_none, get, get_bad, plist, pget, pget_bad, psave, psave_bad, puser = run_with(env, {"TWINCAT_VISU_EXAMPLES": str(extra)}, body)
    assert [x["source"] for x in json.loads(text(status))["sources"]] == ["beckhoff-te2000-client-samples", "mine"]
    assert [h["control_id"] for h in json.loads(text(find))["hits"]] == ["Go"]
    f2 = json.loads(text(find2))
    assert f2["total"] > 2 and f2["shown"] == 2 and f2["hits"][0]["licence"]["name"] == "0BSD"
    assert failed(find_none) and "at least one" in text(find_none)
    g = json.loads(text(get))
    assert g["spec"]["file_name"] == "Copy.content" and g["spec"]["root"]["id"] == "Copy" and g["spec"]["controls"][0]["id"] == "pg_Go"
    assert g["rebuild"]["status"] == "identical" and g["licence"]["copy_allowed"] is False and "markup" not in g
    assert failed(get_bad) and "outside the example source" in text(get_bad)
    names = [p["name"] for p in json.loads(text(plist))]
    assert "event-grid-page" in names and "house-dosing-valve" in names
    assert [c["id"] for c in json.loads(text(pget))["spec"]["controls"]] == ["ovw_Card"]
    assert failed(pget_bad) and "not known" in text(pget_bad)
    assert not failed(psave) and "pattern-verify go-button" in text(psave)
    assert failed(psave_bad) and "is not a property" in text(psave_bad)
    assert [(p["name"], p["designer_verified"]) for p in json.loads(text(puser))] == [("go-button", False)]


def test_design_check_tool(env):
    (env["roots"] / "Small.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-width="100" data-tchmi-height="20"></div>'), encoding="utf-8")

    async def body(s):
        return (await call(s, "te2000_design_check", paths=[str(env["roots"])], response_format="json"),
                await call(s, "te2000_design_check", paths=[str(env["roots"])], profile="strict", panel_diagonal_inch=15.6, panel_width_px=1920, panel_height_px=1080),
                await call(s, "te2000_design_check", paths=[str(env["tmp"])]),
                await s.read_resource("visu://te2000/design-profiles"))
    r, strict, outside, profiles = run(env, body)
    d = json.loads(text(r))
    assert (d["profile"], d["files"], d["counts"]["WARN"]) == ("balanced", 1, 1) and d["findings"][0]["rule"] == "TOUCH"
    assert d["coverage"]["touch_checked"] == 1 and d["px_per_mm"] is None
    assert "12 mm = 67 px on this panel" in text(strict)
    assert failed(outside) and "outside the allowed folders" in text(outside)
    assert json.loads(profiles.contents[0].text)["strict"]["touch_min_px"] == 48


VIS = ('<?xml version="1.0" encoding="utf-8"?><TcPlcObject><Visu Name="Main"><XmlArchive><Data><o t="VisualObject"><o n="VisualElemList">'
       '<l n="VisualElementList"><o><o n="VisualElemMemberList"><l n="VisualElemMemberList"><o><v n="Id">7L</v><v n="Value" t="Int16">{x}</v></o>'
       '<o><v n="Id">8L</v><v n="Value">"GVL.bStart"</v></o></l></o><v n="VisualElementName">"Button"</v><v n="VisualElementTypeName">"VisuFbElemButton"</v>'
       '<v n="VisualElementIdentifier">"GenElemInst_1"</v></o></l><v n="BackgroundColor">0</v></o></o></Data></XmlArchive></Visu></TcPlcObject>')


def test_tf1800_tools(env):
    (env["roots"] / "A.TcVIS").write_text(VIS.format(x=100), encoding="utf-8")
    (env["roots"] / "B.TcVIS").write_text(VIS.format(x=110), encoding="utf-8")

    async def body(s):
        return (await call(s, "tf1800_scan_files", paths=[str(env["roots"])], response_format="json"),
                await call(s, "tf1800_find_elements", paths=[str(env["roots"])], element_type="button", text="bstart", response_format="json"),
                await call(s, "tf1800_find_elements", element_type="button"),
                await call(s, "tf1800_diff_files", first=str(env["roots"] / "A.TcVIS"), second=str(env["roots"] / "B.TcVIS"), response_format="json"),
                await call(s, "tf1800_diff_files", first=str(env["tmp"] / "A.TcVIS"), second=str(env["roots"] / "B.TcVIS")))
    scan, find, find_nowhere, diff, outside = run_with(env, {}, body)
    sc = json.loads(text(scan))
    assert sc["files_read"] == 2 and sc["visualisations"][0]["elements"][0]["expressions"] == ["GVL.bStart"]
    assert json.loads(text(find))["total"] == 2
    assert failed(find_nowhere) and "TWINCAT_VISU_EXAMPLES" in text(find_nowhere)
    assert json.loads(text(diff))["changed"] == [{"identifier": "GenElemInst_1", "type": "VisuFbElemButton",
                                                  "members": [{"member_id": 7, "before": "100", "after": "110",
                                                                   "name": None, "role": None, "evidence": None}]}]
    assert failed(outside) and "outside the allowed folders" in text(outside)



def test_tf1800_member_map_and_probe_tools(env):
    x = 1649127785   # crc32("m_StaticPosition.iX")
    probe = VIS.replace('<v n="Id">7L</v><v n="Value" t="Int16">{x}</v>', f'<v n="Id">{x}L</v><v n="Value" t="Int16">111</v>').replace('"GVL.bStart"', '"PROBE_TEXT"')
    probe = probe.replace('"VisuFbElemButton"', '"VisuFbElemSimple"')
    (env["roots"] / "Probe.TcVIS").write_text(probe, encoding="utf-8")

    async def body(s):
        return (await call(s, "tf1800_member_map", path="m_StaticPosition.iX", response_format="json"),
                await call(s, "tf1800_member_map", evidence="DECODED", limit=3, response_format="json"),
                await call(s, "tf1800_probe_sheet"),
                await call(s, "tf1800_probe_sheet", sheet="rectangle", response_format="json"),
                await call(s, "tf1800_probe_sheet", sheet="nope"),
                await call(s, "tf1800_probe_check", file=str(env["roots"] / "Probe.TcVIS"), sheet="rectangle", response_format="json"),
                await call(s, "tf1800_scan_files", paths=[str(env["roots"])]),
                await call(s, "tf1800_probe_check", file=str(env["roots"] / "Probe.TcVIS"), sheet="button"))
    one, decoded, sheets, rect, nope, check, scan, wrong = run_with(env, {}, body)
    o = json.loads(text(one))
    assert o["member_id"] == x and o["entry"]["path"] == "m_StaticPosition.iX" and o["entry"]["evidence"] == "DICTIONARY"
    d = json.loads(text(decoded))
    assert len(d["entries"]) == 3 and all(e["evidence"] == "DECODED" for e in d["entries"]) and d["counts"]["PROBE"] == 0
    assert "rectangle" in text(sheets) and json.loads(text(rect))["element_type"] == "VisuFbElemSimple"
    assert failed(nope)
    c = json.loads(text(check))
    res = {r["property"]: r for r in c["results"]}
    assert res["Position > X"]["status"] == "found" and res["Position > X"]["ids"] == [x] and res["Texts > Text"]["status"] == "found"
    assert res["Position > X"]["map_before"] == {"label": "m_StaticPosition.iX", "evidence": "DICTIONARY"}
    assert not (env["data"] / "tf1800.member_map.user.json").exists(), "checking a probe must not store anything"
    assert "m_StaticPosition.iX=111 [DICTIONARY]" in text(scan)
    assert failed(wrong) and "give identifier" in text(wrong)


def test_house_theme_and_bundle_sections_over_stdio(env, mini_packages):
    """te2000_house_theme, and te2000_apply_bundle with only a localization section (no pages)."""
    schema.ingest([mini_packages])
    root = env["roots"] / "Loc"
    (root / "Properties").mkdir(parents=True)
    (root / "Loc.hmiproj").write_text('<Project>\n  <ItemGroup>\n  </ItemGroup>\n</Project>\n', encoding="utf-8")
    (root / "Properties" / "tchmiconfig.json").write_text('{"languages": {}}', encoding="utf-8")

    async def body(s):
        return (await call(s, "te2000_house_theme", response_format="json"),
                await call(s, "te2000_house_theme", name="1bad", response_format="json"),
                await call(s, "te2000_apply_bundle", project_root=str(root), bundle={"name": "loc", "localization": {"de": {"A": "a"}}}, response_format="json"),
                await call(s, "te2000_apply_bundle", project_root=str(root), bundle={"name": "loc", "localization": {"de": {"A": "a"}}}, write=True,
                           register_in_project=True))
    theme, bad, plan, applied = run_with(env, {}, body)
    t = json.loads(text(theme))
    assert t["theme"]["name"] == "Transflo-Dark" and "tf-card" in t["theme"]["classes"]
    assert failed(bad) and "theme name '1bad' is not valid" in text(bad)          # refused since 0.5.3, no longer returned with "problems"
    p = json.loads(text(plan))
    assert [o["path"] for o in p["outputs"]] == ["Localization/de.localization"] and p["applied"] is None
    assert p["registration"]["config"] == [{"path": "Properties/tchmiconfig.json", "changes": ["languages: de -> Localization/de.localization"]}]
    assert "Configuration changed: Properties/tchmiconfig.json" in text(applied)
    assert json.loads((root / "Properties" / "tchmiconfig.json").read_text(encoding="utf-8"))["languages"] == {"de": "Localization/de.localization"}


# ------------------------------------------------------------ review 2026-12-06, batch 2 (server 0.5)

def test_schema_ingest_tool(env):
    """A plugin-only install has no command line: the schema is ingested through a tool."""
    packages = write_packages(env["roots"] / "Packages")
    own = env["roots"] / "Own"
    from conftest import _write, desc
    _write(own / "Transflo.Controls.1.0.0" / "Gauge" / "Description.json", desc("Gauge", "TcHmi.Controls.Transflo", f"{SYS}.TcHmiControl", version="1.0.0.0"))

    async def body(s):
        return (await call(s, "te2000_schema_status"),
                await call(s, "te2000_schema_ingest", folders=[str(packages)]),
                await call(s, "te2000_schema_ingest", folders=[str(own)], add=True, response_format="json"),
                await call(s, "te2000_schema_ingest", folders=[str(own)], response_format="json"),
                await call(s, "te2000_schema_ingest", folders=[str(env["roots"] / "Nope")]),
                await call(s, "te2000_schema_ingest", folders=[str(env["tmp"])]),
                await call(s, "te2000_schema_ingest", folders=[]),
                await call(s, "te2000_schema_status", response_format="json"))
    before, first, added, replaced, missing, outside, empty, after = run(env, body)
    assert failed(before)
    assert not failed(first) and "**Schema ingested: 14 controls" in text(first) and "Beckhoff.TwinCAT.HMI.Controls.14.1.0: 4 controls" in text(first)
    assert "checked against a built-in list" in text(first) and "1 unreadable file(s) skipped" in text(first)
    a = json.loads(text(added))
    assert a["controls"] == 15 and a["note"] is None and a["index"].endswith("te2000.schema.json") and a["unreadable_files"] == 0
    r = json.loads(text(replaced))
    assert r["controls"] == 1 and r["note"].startswith("the index was REPLACED and no longer holds: Beckhoff.TwinCAT.HMI.Controls")
    assert failed(missing) and "not a folder" in text(missing)
    assert failed(outside) and "outside the allowed folders" in text(outside)
    assert failed(empty)
    assert json.loads(text(after))["controls"] == 1


def test_lint_says_when_there_was_no_schema_to_check_against(env):
    (env["roots"] / "A.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-nonsense="1"></div>'), encoding="utf-8")
    (env["roots"] / "Empty").mkdir()

    async def body(s):
        return (await call(s, "te2000_lint_files", paths=[str(env["roots"])]),
                await call(s, "te2000_lint_files", paths=[str(env["roots"])], response_format="json"),
                await call(s, "te2000_lint_files", paths=[str(env["roots"] / "Empty")]))
    md, js, empty = run(env, body)
    assert text(md).startswith("**NO CONTROL SCHEMA: only the page structure was checked") and "te2000_schema_ingest" in text(md)
    d = json.loads(text(js))
    assert d["schema"] is None and "NOT checked" in d["not_checked"] and d["counts"]["ERROR"] == 0
    assert "No page files (.content, .view, .usercontrol, .partial) found under the given paths." in text(empty)


def test_lint_with_a_schema_has_no_such_headline(env, mini_packages):
    schema.ingest([mini_packages])
    (env["roots"] / "A.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-text="Level %s%PLC1.x%/s% mm"></div>'), encoding="utf-8")

    async def body(s):
        return (await call(s, "te2000_lint_files", paths=[str(env["roots"])]),
                await call(s, "te2000_lint_files", paths=[str(env["roots"])], response_format="json"))
    md, js = run(env, body)
    assert text(md).startswith("**1 file(s), ") and "NO CONTROL SCHEMA" not in text(md) and "[BIND]" in text(md)
    d = json.loads(text(js))
    assert "not_checked" not in d and [f["rule"] for f in d["findings"] if f["level"] == "WARN"] == ["BIND"]


def test_design_check_names_overridden_settings_and_refuses_a_wrong_override(env):
    (env["roots"] / "Small.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}" data-tchmi-width="100" data-tchmi-height="20"></div>'), encoding="utf-8")
    env["data"].mkdir(parents=True, exist_ok=True)
    user = env["data"] / "te2000.design.user.json"
    user.write_text(json.dumps({"balanced": {"touch_min_px": 10, "overlap": "INFO"}, "strict": {"overlap": "warn"}}), encoding="utf-8")

    async def body(s):
        return (await call(s, "te2000_design_check", paths=[str(env["roots"])]),
                await call(s, "te2000_design_check", paths=[str(env["roots"])], profile="showcase"),
                await call(s, "te2000_design_check", paths=[str(env["roots"])], profile="strict"))
    balanced, showcase, strict = run(env, body)
    assert text(balanced).startswith("**Design check, profile 'balanced' (2 setting(s) overridden in te2000.design.user.json: overlap, touch_min_px): "
                                     "1 file(s), 0 warning(s)")
    assert text(showcase).startswith("**Design check, profile 'showcase': 1 file(s)")
    assert failed(strict) and 'strict.overlap must be "WARN", "INFO" or null' in text(strict) and "te2000.design.user.json" in text(strict)


def test_server_started_through_the_plugin_launcher(env, mini_packages):
    """plugin/launch.py is what Claude Code starts; the dependencies are importable here, so it installs nothing."""
    schema.ingest([mini_packages])
    launcher = Path(__file__).resolve().parent.parent / "plugin" / "launch.py"

    async def go():
        e = session_env(env)
        e.pop("TWINCAT_VISU_ROOTS")                      # the plugin sets no folder restriction
        e["TWINCAT_VISU_DEPS"] = str(env["tmp"] / "deps")
        params = StdioServerParameters(command=sys.executable, args=[str(launcher)], env=e)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return {t.name for t in (await s.list_tools()).tools}, await call(s, "te2000_schema_status", response_format="json")
    names, status = asyncio.run(go())
    assert names == EXPECTED and json.loads(text(status))["controls"] == 14
    assert not (env["tmp"] / "deps").exists()            # nothing was installed


# ------------------------------------------------------------ review 2026-12-06, batch 3 (server 0.5)

def hint(tool, name):
    """An annotation by its protocol name; MCP Python SDK 2.x exposes it in snake case."""
    snake = {"destructiveHint": "destructive_hint", "readOnlyHint": "read_only_hint"}[name]
    return getattr(tool.annotations, name, getattr(tool.annotations, snake, None))


def test_annotations_paging_and_what_a_tool_says_when_it_checked_nothing(env, mini_packages):
    schema.ingest([mini_packages])
    work = env["roots"] / "L"
    work.mkdir()
    (work / "A.content").write_text(page_src("\n".join(f'<div id="b{i}" data-tchmi-type="{BTN}" data-tchmi-nonsense="1"></div>' for i in range(7))), encoding="utf-8")
    (work / "B.content").write_text(page_src(f'<div id="x" data-tchmi-type="{BTN}" data-tchmi-text="%s%PLC1.a%/s%" data-tchmi-tooltip="%s%PLC1.b%/s%"></div>',
                                             root_id="B"), encoding="utf-8")
    (env["roots"] / "Empty").mkdir()
    vis = env["roots"] / "Vis"
    vis.mkdir()
    for i in range(12):
        (vis / f"V{i:02}.TcVIS").write_text(VIS.replace("{x}", "5"), encoding="utf-8")

    async def body(s):
        return ((await s.list_tools()).tools,
                await call(s, "te2000_lint_files", paths=[str(work / "A.content")], limit=3, response_format="json"),
                await call(s, "te2000_lint_files", paths=[str(work / "A.content")], limit=3, offset=6, response_format="json"),
                await call(s, "te2000_lint_files", paths=[str(work / "A.content")], limit=3),
                await call(s, "te2000_binding_manifest", paths=[str(work)], limit=1, response_format="json"),
                await call(s, "te2000_binding_manifest", paths=[str(work)], limit=1, offset=1),
                await call(s, "te2000_design_check", paths=[str(env["roots"] / "Empty")]),
                await call(s, "te2000_design_check", paths=[str(env["roots"] / "Empty")], response_format="json"),
                await call(s, "te2000_type_get", type="SolidColor", response_format="json"),
                await call(s, "tf1800_scan_files", paths=[str(vis)]),
                await call(s, "tf1800_scan_files", paths=[str(vis)], response_format="json"))
    tools, first, last, md, man, man_rest, design_md, design_json, type_json, scan_md, scan_json = run(env, body)
    by_name = {t.name: t for t in tools}
    assert {n for n, t in by_name.items() if hint(t, "destructiveHint")} == {"te2000_apply_bundle", "te2000_build_page", "te2000_pattern_save",
                                                                           "te2000_schema_ingest"}
    assert {n for n, t in by_name.items() if not hint(t, "readOnlyHint")} == {"te2000_apply_bundle", "te2000_build_page", "te2000_pattern_save",
                                                                            "te2000_schema_ingest", "te2000_lessons_add_pending"}
    f = json.loads(text(first))
    assert (f["findings_at_level"], f["offset"], f["more"]) == (7, 0, "4 more not shown: call again with offset=3")
    assert [x["control"] for x in f["findings"]] == ["b0", "b1", "b2"]
    r = json.loads(text(last))
    assert r["more"] is None and [x["control"] for x in r["findings"]] == ["b6"]
    assert text(md).splitlines()[-1] == "**4 more not shown: call again with offset=3.**"
    m = json.loads(text(man))
    assert (m["count"], m["more"]) == (2, "1 more not shown: call again with offset=1") and [b["expression"] for b in m["bindings"]] == ["PLC1.a"]
    assert text(man_rest).splitlines() == ["**2 binding(s)**", "- B.content:2 `x`.data-tchmi-tooltip [server symbol] `PLC1.b`"]
    assert text(design_md).startswith("**NO PAGE FILES (.content, .view, .usercontrol, .partial) under the given paths: nothing was checked.**")
    assert json.loads(text(design_json))["not_checked"] == "no page files found under the given paths"
    assert json.loads(text(type_json))["left_out"] == []
    assert "**10 of 12 visualisation(s) read**" in text(scan_md) and "**2 more file(s) not read (max_files=10).**" in text(scan_md)
    j = json.loads(text(scan_json))
    assert (j["files_found"], j["files_read"]) == (12, 10) and len(text(scan_json)) <= 60000


def test_without_allowed_folders_reading_is_free_and_writing_stays_inside_the_project(env, mini_packages):
    """The plugin sets no TWINCAT_VISU_ROOTS (decision D3): every tool reads where it is pointed; a tool that
    writes still writes only inside the project folder it was given."""
    schema.ingest([mini_packages])
    outside = env["tmp"] / "Elsewhere"                # not under env["roots"]
    (outside / "Hmi").mkdir(parents=True)
    (outside / "Hmi" / "Hmi.hmiproj").write_text('<Project>\n  <ItemGroup>\n    <Content Include="Old.content">\n      <SubType>Content</SubType>\n    </Content>\n'
                                                 '  </ItemGroup>\n</Project>\n', encoding="utf-8")
    (outside / "A.content").write_text(page_src(f'<div id="b" data-tchmi-type="{BTN}"></div>'), encoding="utf-8")
    desktop = {"file_name": "Desktop.view", "root": {"props": {"width": 800, "height": 480}}, "controls": [
        {"type": "TcHmiRegion", "id": "MainRegion", "props": {"left": 0, "top": 0, "width": 100, "height": 100}},
        {"type": "TcHmiButton", "id": "Other", "props": {"left": 0, "top": 200, "width": 100, "height": 50}}]}

    async def go():
        e = session_env(env)
        e.pop("TWINCAT_VISU_ROOTS")
        params = StdioServerParameters(command=sys.executable, args=["-m", "twincat_visu_mcp"], env=e)
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return (await call(s, "te2000_lint_files", paths=[str(outside / "A.content")]),
                        await call(s, "te2000_apply_bundle", project_root=str(outside / "Hmi"), bundle={"name": "d", "files": [{"dir": "", "spec": desktop}]}),
                        await call(s, "te2000_build_page", project_root=str(outside / "Hmi"), spec=desktop, relative_dir="..", write=True),
                        await call(s, "te2000_build_page", project_root=str(outside / "Hmi"), spec=desktop, write=True))
    lint, plan, escape, written = asyncio.run(go())
    assert not failed(lint) and text(lint).startswith("**1 file(s), ")
    assert not failed(plan) and "1 info" in text(plan).splitlines()[0]
    assert "- INFO Desktop.view:4 [PREFIX] Other: id lacks the page prefix 'dsk_'" in text(plan) and "MainRegion: id lacks" not in text(plan)
    assert failed(escape) and "must be a folder inside the project" in text(escape) and not (outside / "Desktop.view").exists()
    assert not failed(written) and (outside / "Hmi" / "Desktop.view").is_file()
