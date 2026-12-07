# End-to-end test of the MCP server through Claude Code

Every tool, every resource and the human-only commands, called by Claude Code against a second instance of the
server with its own data folder, building into a COPY of TcHmiProject6. The real `_data` folder and the real
project are never written to. Result: `D:\twincat-visu-test\report.md`, short enough to paste into a chat.

Version history
  1.0  2026-12-06  First run (server 0.5.1): 119 calls, 117 PASS, 2 FAIL (T6 scan of the solution folder, fixed
                   in 0.5.2; T8 zindex, a wrong premise of this prompt: data-tchmi-zindex is bindable in
                   Beckhoff's packages). Corrected here: T6 expects the refusal, T8 uses access-config.
  1.1  2026-12-06  Second run (server 0.5.2): 134 calls, 0 failed. Its notes are fixed in 0.5.3 and checked here:
                   T4 total and "more", T6 refusal names 'root', T7/T15 a missing path, T9 "(2x)" in markdown,
                   T11 an invalid theme name, T14 pattern_get note and "replacing" on a second save, T16 an
                   unknown member id, T19 the restore note, B2 the coverage line.
  1.2  2026-12-06  Server 0.6.0: T6b te2000_project_context (roadmap R1); T4 finds a function with its parameters;
                   T10i a Function action with a wrong parameter count (engine stability S5); B1 is planned from the
                   project context alone; 27 tools.
  1.3  2026-12-06  Server 0.6.1 release gate: B1 takes its page size from the context; report item 8 scores R1
                   (8 points, verified only at 8/8); T6, T6b and T10h: SOL now means the project its .sln lists
                   (project.py 2.8), with a note naming the backup copies.
  1.4  2026-12-06  T11: te2000_house_theme takes into ("active" by default, "own"); activate only with "own"
                   (Designer check M3: the bundle's theme goes into the project's active theme).
  1.5  2026-12-07  T10d: the config edits of the engine-proof bundle include the tsconfig "files" entry of the
                   code-behind (engine 1.10: TcXaeShell compiles only what tsconfig lists).

## 1. Setup (PowerShell, once)

```powershell
New-Item -ItemType Directory -Force D:\twincat-visu-test | Out-Null
@'
{
  "mcpServers": {
    "twincat-visu-test": {
      "command": "C:\\easytime\\Python\\python.exe",
      "args": ["D:\\twincat-HMIgeneration-server\\plugin\\launch.py"],
      "env": {
        "TWINCAT_VISU_DATA": "D:\\twincat-visu-test\\data",
        "TWINCAT_VISU_DEPS": "D:\\twincat-visu-test\\deps",
        "TWINCAT_VISU_EXAMPLES": ""
      }
    }
  }
}
'@ | Set-Content -Path D:\twincat-visu-test\mcp-test.json -Encoding ascii
cd D:\twincat-HMIgeneration-server
claude --mcp-config D:\twincat-visu-test\mcp-test.json --strict-mcp-config --add-dir D:\twincat-visu-test --allowedTools "mcp__twincat-visu-test" --permission-mode acceptEdits
```

Before a rerun, delete `D:\twincat-visu-test\data` and `D:\twincat-visu-test\work` so T1 starts without a schema
and S1 copies the project fresh.

## 2. Prompt (paste into that session)

```text
You are testing the twincat-visu MCP server (TwinCAT 3 HMI, TE2000 1.14 / TF1800) end to end and writing a report. Test only; do not fix anything, do not edit the repository, do not stop at the first failure.

RULES
- Use ONLY the tools of the MCP server named "twincat-visu-test" (mcp__twincat-visu-test__*). If they are not available, stop and write the report with that as the only finding.
- Never write into C:\Users\cctra\OneDrive\Documents\TcXaeShell\TcHmiProject6 (the original project). Read it only to copy it.
- Everything you create goes under D:\twincat-visu-test\ . Never hand-write .content/.view/.usercontrol files into the project; build them with the server's tools. The only hand-written files allowed are deliberately broken pages for lint tests, in D:\twincat-visu-test\scratch\ .
- A negative test PASSES when the tool refuses with a clear message; record the message.
- When an answer says it left something out (the 60,000-character answer budget), record it as a note, not a failure.
- Record every tool call in the report table. For failures, quote the first 400 characters of the answer verbatim.
- Put long tool outputs in D:\twincat-visu-test\logs\<step>.txt and reference them; keep the report itself under 30,000 characters so it can be pasted into a chat.

SETUP
S1. Copy the project with Python (works from any shell):
    python -c "import shutil; shutil.copytree(r'C:\Users\cctra\OneDrive\Documents\TcXaeShell\TcHmiProject6', r'D:\twincat-visu-test\work\TcHmiProject6', ignore=shutil.ignore_patterns('bin','obj','.vs','_Boot','_CompileInfo'), dirs_exist_ok=True)"
    HMI project folder for every tool below: D:\twincat-visu-test\work\TcHmiProject6\TcHmiProject6  (call it PROJ)
    Solution folder: D:\twincat-visu-test\work\TcHmiProject6  (call it SOL; it holds two backup copies of the .hmiproj)
    Packages: C:\Users\cctra\OneDrive\Documents\TcXaeShell\TcHmiProject6\Packages  (call it PKG)
S2. List the .TcVIS files under C:\Users\cctra\OneDrive\Documents\TcXaeShell and D:\ (depth 6, read only) for the TF1800 tests.

TESTS (every tool, positive and negative; use response_format "json" in at least one call of each tool)
T1 te2000_schema_status: before any ingest (expect the "no schema ingested" message), after T2 (expect 83 controls / 1552 attributes / 547 value types), after T2c (84).
T2 te2000_schema_ingest: (a) folders=[PKG]; (b) a folder that does not exist -> refused; (c) add=true with D:\twincat-HMIgeneration-server\controls (the Scene3d control) -> 84 controls, PKG packages kept; (d) a folder without packages (D:\twincat-visu-test\scratch) -> refused.
T3 te2000_schema_get: TcHmiButton with name_filter "color"; TcHmiRegion (expect namespace TcHmi.Controls.System); TcHmiNumericInput include_inherited=false; TcHmiBreadcrumb by short name (two packages define it -> expect "ambiguous", then both full names work); Scene3d; an unknown control -> refused.
T4 te2000_schema_search: "shadow", "gauge", "recipe" (limit 5: the headline gives the total and a "more not shown" line names the rest); one call with limit 200 in json ({"total", "more", "hits"}); "locale" -> function hits such as TcHmi.Functions.Beckhoff.SetLocale with the parameters a Function action passes (no ctx).
T5 te2000_type_get: BoxShadowList, Color, tchmi:framework#/definitions/Padding, tchmi:general#/definitions/UDINT, an unknown type.
T6 te2000_scan_project: PROJ (include_ids false, then true); SOL -> the project TcHmiProject6.sln lists, with a note naming the 2 backup copies it left out (0.6.1; before: refused with 3 projects).
T6b te2000_project_context: PROJ (all sections, markdown); sections ["user_controls", "code"] in json; symbol_filter "GVL"; include_ids true; SOL -> the same project as PROJ, with the note "the HMI project TcHmiProject6.sln lists; 2 more project file(s) ..."; a section name that does not exist -> refused. Record: the "New .content pages" line or the note that says why there is none, the Packages folder it names, pages it says are not in the project file or the tchmiconfig page lists, and every note.
T7 te2000_lint_files: PROJ at min_level WARN, then INFO; paging limit=5 then offset=5; one .content of PROJ with expected_width/height; scratch pages you write: (a) unknown attribute on TcHmiButton, (b) malformed binding "%s%PLC1.MAIN.x", (c) duplicate id, (d) a .content whose root is a TcHmiView -> each must give its ERROR; a path that does not exist -> refused with "does not exist" (not "[Errno 2]").
T8 te2000_build_page (relative_dir "Pages" unless stated):
   positive: preview a page with TcHmiTextblock (text bound "%s%PLC1.MAIN.sText%/s%"), TcHmiButton (house colours, border-radius, box-shadow, a trigger with WriteToSymbol), TcHmiContainer with two children, TcHmiHtmlHost with balanced html, TcHmiImage with src "" (expect INFO EMPTY, attribute left out); write=true as TestBuild.content; same again without overwrite -> refused; again with overwrite=true -> backup named; a .usercontrol "TestCard.usercontrol" with 2 parameters (writes .usercontrol + .usercontrol.json, relative_dir "UserControls"); a page hosting it via TcHmiUserControlHost with both parameters; a Scene3d page (scene with one cylinder part, values bound).
   negative (each refused, message recorded): unknown property; "text-font-weight": "600" (expect "is not one of"); a binding on data-tchmi-access-config (not bindable in Beckhoff's packages; zindex IS bindable); duplicate id; children on a TcHmiButton; html containing a data-tchmi-type control; a parameter the hosted user control does not declare; file_name "Bad Name.content".
T9 te2000_binding_manifest: PROJ; then paging limit=5. Each JSON row carries "uses" (how often the expression occurs in that attribute); in markdown a row used more than once ends with "(2x)".
T10 te2000_apply_bundle (project_root PROJ):
   (a) D:\twincat-HMIgeneration-server\examples\dosing-valve.bundle.json: plan, then write with register_in_project=true; (b) the same again -> "unchanged"; (c) the same with one text changed, write without overwrite -> refused; with overwrite=true -> backup folder named; (d) D:\twincat-HMIgeneration-server\examples\engine-proof.bundle.json with write and register (languages, code-behind, theme; the config edits must include "files: CodeBehindValves.ts" for tsconfig.tpl.json and, when the project has one, tsconfig.json); (e) include_text=true on a plan; (f) a bundle with only a "controls" section (framework control) -> expect the "no framework project (.hmiextproj)" problem and no note about a missing .hmiproj; (g) a bundle whose page refers to a control id that exists nowhere -> REF warning; (h) project_root=SOL -> planned against the project the .sln lists (outputs under TcHmiProject6/, the note names the 2 backup copies), not refused; plan only, write nothing; (i) Function actions (take the parameters from T4's "locale" hits: a parameter without "?" is required): plan a bundle whose button trigger calls TcHmi.Functions.Beckhoff.SetLocale with one parameter fewer than it requires (skip this case if it requires none), with one more than it takes, and TcHmi.Functions.Beckhoff.setlocale (wrong letter case) with the right number -> one REF warning each; then the right name with the right number -> no REF warning; a name no package has (TcHmi.Functions.Beckhoff.NoSuchFunction) -> record whether a warning comes (0.5.5: none; this may change).
T11 te2000_house_theme: default (into "active"); into "own" with activate=true -> no problems; activate=true alone -> the problem "theme.activate needs into 'own'"; json; name "Bad Name!" -> refused.
T12 te2000_examples_status (then refresh=true); te2000_find_examples: control TcHmiEventGrid; attribute box-shadow; text WriteToSymbol; one with source set.
T13 te2000_example_get: a whole page from a T12 hit with id_prefix "ex" and file_name "ExCopy.content"; one control subtree via control_id; include_markup=true; then build the returned spec with te2000_build_page as a preview -> must build without ERROR.
T14 te2000_pattern_list; te2000_pattern_get for one pattern of each kind (page with file_name, control, snippet, the bundle house-dosing-valve with id_prefix "zz": a note says root ids and file names are unchanged); te2000_pattern_save: a snippet "test-snippet-zz", a page "test-page-zz", a bundle "test-bundle-zz" -> all listed afterwards; an invalid name "Bad Name" -> refused; saving "test-snippet-zz" again -> the answer says it replaced the earlier pattern.
T15 te2000_design_check: PROJ with profiles strict, balanced, showcase; with page_width/page_height; with panel_diagonal_inch 21.5 and panel 1920x1080; min_level INFO; a path that does not exist -> refused with "does not exist".
T16 TF1800 (with the files from S2): tf1800_scan_files (max_files 3, then include_members on one file); tf1800_find_elements (element_type "Button", then a text); tf1800_diff_files (a file against itself -> no differences; once in json); tf1800_member_map (path "m_StaticPosition.iX", the member_id it returns, element_type filter, member_id 1 -> "No entry matches member id 1"); tf1800_probe_sheet (list, then "button"); tf1800_probe_check on one file with sheet "button" -> record the answer. If no .TcVIS exists on this PC, run member_map and probe_sheet anyway and mark the rest NOT TESTABLE with that reason.
T17 Lessons: te2000_lessons_list (all, then each status; an empty status must say "No lessons with status ..."); te2000_lessons_add_pending with title "TEST lesson from the MCP test run, reject me", evidence INFERRED; list again -> it is pending.
T18 Resources: read visu://te2000/rules, visu://te2000/palette, visu://te2000/design-profiles, visu://te2000/lessons (first 300 characters each into the log).
T19 Command line against the test data folder (run from D:\twincat-HMIgeneration-server, with TWINCAT_VISU_DATA=D:\twincat-visu-test\data in the command's environment): python plugin\launch.py schema-status ; python plugin\launch.py backups ; python plugin\launch.py restore <the run folder of T10c> (it must add a note that a later run, T10d, wrote Pages/Valves.content again) ; check that the file of T10c has its text from before the overwrite again ; python plugin\launch.py lesson-reject <the id from T17>.
T20 Answers are sent once: note whether any tool answer arrives as JSON inside {"result": "..."} (it must not, from 0.5.2 on).

BUILD AND SAVE (a realistic page, into PROJ, with the tools only)
B0. Before B1, call te2000_project_context on PROJ once and take the page size, the ids in use, the user control's parameters and the languages from it; read no project file by hand for B1. Note anything B1 needed that the context did not give.
B1. One bundle "test-overview": a page Pages\TestOverview.content (the size the context's "New .content pages" line gives; when it gives none, 1720 x 1008 and say why the context gave none; house page colour) with a title (%l%TOV_TITLE%/l%, en "Dispensing overview", de "Dosier-Uebersicht"), two hosted DosingValve user controls (from T10a) for valves 3 and 4, a TcHmiTextblock bound to %s%PLC1.GVL_HMI.fTotalWeight%/s%, a Start and a Stop button using the house theme classes tf-button / tf-accent; a code-behind CodeBehindOverview.ts with a handler for the Start button that logs "Start pressed"; the house theme (from T11). Plan it, fix nothing by hand except the bundle itself, write it with register_in_project=true. The theme files from T10d must come out "unchanged", not "replace".
B2. te2000_lint_files and te2000_design_check (balanced) on everything B1 wrote: expect 0 ERROR; list every WARN; the coverage line counts the Start and Stop texts as "take their text colour from the theme or a binding".
B3. List the files of PROJ that this run created or changed (with sizes), and the entries added to TcHmiProject6.hmiproj and Properties\tchmiconfig.json (read them).

REPORT: write D:\twincat-visu-test\report.md with
1. Header: date and time, server version (the plugin.json version in D:\twincat-HMIgeneration-server\.claude-plugin), packages ingested with versions, data folder, work folder.
2. Summary: number of calls, PASS / FAIL / NOT TESTABLE, and the failures in one line each.
3. Table: step | tool | case | expected | actual (short) | result.
4. Failures: each with the call's input (short) and the first 400 characters of the answer.
5. Notes: answers that left things out, odd messages, slow calls (over 10 s), anything that surprised you.
6. Coverage: every one of the 27 tools and 4 resources with the steps that used it; any not used, with the reason.
7. Files written into PROJ (B3) and what to open in TcXaeShell to check them by eye.
8. R1 SCORE (B0/B1), one point each, with the evidence for each: (1) te2000_project_context was called on PROJ before B1; (2) no project file was read by hand for B1 (name every read; none = the point); (3) B1's page size is the context's "New .content pages" size, or the context's note said why there is none and B1 followed it; (4) no id of B1 is one the context lists (the plan has no duplicate-id finding); (5) the DosingValve parameters B1 sets are the ones the context lists for it (the plan is clean for them); (6) every language the context lists gets B1's keys (the plan has no missing-key finding); (7) B1 planned with 0 ERROR and 0 REF warnings; (8) nothing B1 needed was missing from the context (name each thing otherwise). Write "R1 SCORE: n/8"; R1 counts as verified only at 8/8.
Then print the path of the report and its size.
```

## 3. What comes back

`D:\twincat-visu-test\report.md`, and from `D:\twincat-visu-test\logs\` any file the report names next to a
failure. What it cannot show: whether the written files open and render in TcXaeShell (report section 7 lists
what to open).
