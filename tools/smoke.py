#!/usr/bin/env python3
"""Development smoke run (not a unit test): start the server over stdio and call each tool once.

Usage: python tools/smoke.py <project_folder>     (needs TWINCAT_VISU_DATA with an ingested schema)
"""
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

proj = sys.argv[1]

async def go():
    env = {k: v for k, v in os.environ.items()}
    env["TWINCAT_VISU_ROOTS"] = proj
    async with stdio_client(StdioServerParameters(command=sys.executable, args=["-m", "twincat_visu_mcp"], env=env)) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = sorted(t.name for t in (await s.list_tools()).tools); print(len(tools), "tools:", tools)
            async def call(name, **p):
                res = await s.call_tool(name, {"params": p}); txt = res.content[0].text
                print(f"\n== {name} {'ERROR' if getattr(res, 'isError', getattr(res, 'is_error', False)) else 'ok'}\n{txt[:700]}"); return res
            await call("te2000_schema_status")
            await call("te2000_schema_get", control="TcHmiRectangle", name_filter="color")
            await call("te2000_schema_search", query="shadow", limit=5)
            await call("te2000_type_get", type="BoxShadowList")
            await call("te2000_scan_project", root=proj)
            await call("te2000_lint_files", paths=[proj])
            await call("te2000_binding_manifest", paths=[proj])
            spec = {"file_name": "Smoke.content", "root": {"props": {"width": 800, "height": 480}},
                    "controls": [{"type": "TcHmiButton", "id": "smk_btn", "props": {"left": 10, "top": 10, "width": 120, "height": 40, "text": "Go"}}]}
            await call("te2000_build_page", project_root=proj, spec=spec)
            spec["controls"][0]["props"]["colour"] = "red"
            await call("te2000_build_page", project_root=proj, spec=spec)
            await call("te2000_lessons_list", status="rejected")
            await call("te2000_lint_files", paths=["/etc"])
asyncio.run(go())
