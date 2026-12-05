"""End-to-end over the real stdio protocol: starts the server as a child process and calls the tools.
Works with MCP Python SDK 1.x and 2.x (the result flag is isError in 1.x, is_error in 2.x)."""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from conftest import BTN, SYS, page_src
from twincat_visu_mcp.te2000 import schema

EXPECTED = {"te2000_schema_status", "te2000_schema_get", "te2000_schema_search", "te2000_type_get", "te2000_scan_project",
            "te2000_lint_files", "te2000_build_page", "te2000_binding_manifest", "te2000_lessons_list", "te2000_lessons_add_pending"}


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


def call(s, name, **params):
    return s.call_tool(name, {"params": params})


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
    assert failed(r) and "schema-ingest" in text(r)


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
    assert any(h["kind"] == "attribute" for h in json.loads(text(search)))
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
    assert not failed(over) and target.with_suffix(".content.bak").exists()
    assert failed(rejected) and "'colour' is not a property" in text(rejected)
    assert failed(escape) and "outside the allowed folders" in text(escape)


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


def test_unknown_parameter_is_refused(env):
    async def body(s):
        return await call(s, "te2000_lessons_list", nonsense=1)
    assert failed(run(env, body))
