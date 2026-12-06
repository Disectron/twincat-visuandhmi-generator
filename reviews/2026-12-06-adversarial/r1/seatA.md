### F1 — A folder name containing `&` writes broken XML into the .hmiproj, and the `&amp;` the Designer writes is never recognised   [HIGH]
- Where: project.py:214-217 (`add_content_entries`), project.py:97 (`registered_files`); engine.py:271-275 checks only for `/`, a drive letter and `..` in `dir` (code_behind `dir` is checked the same way at 250-253).
- Scenario: the bundle has `{"dir": "Pages & Popups", ...}` and `register=True`. The path goes into `Include="..."` without escaping, so the .hmiproj is no longer well-formed XML and TcXaeShell cannot load the project. `&` is a legal Windows folder name character and real projects use it: the corpus has `Include="...Bed Knife Removal &amp; Install.mp4"` and `machineoverviewB&amp;W.png`. The reverse also fails: `registered_files` does not unescape, so a Designer-listed `Recipe &amp; Batch\X.content` never matches `recipe & batch/x.content`. The file shows as "not listed", and registering it adds a second, broken entry. A `"` or `<` in the folder name (possible in a code_behind dir) breaks the file the same way.
- Evidence: REPRODUCED (f_amp.py, f_amp2.py)
  ```
  ok: True [] ['Pages & Popups/Alarm.content']
  registered: ['Pages & Popups\\Alarm.content']
  XML BROKEN: not well-formed (invalid token): line 375, column 29
  375:    <Content Include="Pages & Popups\Alarm.content">
  registered_files sees: ['pages/recipe &amp; batch.content']
  ```
- Fix: escape with `xml.sax.saxutils.escape(v, {'"': "&quot;"})` for Include, DependentUpon and the extra values. Apply `html.unescape()` to `m.group(1)` in `registered_files`.

### F2 — Each run overwrites the single `.bak`, and a failed run deletes it, so the true original is lost   [HIGH]
- Where: engine.py:572-574 (output backups), 599 (config .bak), 610/630 (project-file .bak), 583-588 (rollback), 533-540 (`_write_bytes` leaves a `.engine.tmp` behind on failure).
- Scenario: Ryan's hand-made `Main.content` is replaced (run 1, so `.bak` holds the original). Run 2 replaces it again and copies run 1's output over the `.bak`, so the original is gone. In run 3 a later output fails, and the rollback calls `os.replace(backup, target)`, which uses up the `.bak` without putting back the older one. The same happens to `tchmiconfig.json.bak`, `Manifest.json.bak` and `X.hmiproj.bak` on every registering run. After two runs the "a .bak copy is kept" promise no longer protects the original project file.
- Evidence: REPRODUCED (f_bak.py)
  ```
  after run 1 .bak: ORIGINAL hand-made page by Ryan
  after run 2 .bak: <div id="Main" data-tchmi-type="TcHmi.Controls.System.TcHmiContent"> ...
  run 3: Nothing kept - writing failed and the files written so far were rolled back: [Errno 21] Is
  .bak exists after failed run 3: False
  leftover tmp: ['Zed.content.engine.tmp']
  ORIGINAL anywhere? False
  ```
- Fix: never overwrite an existing `.bak`. Either use a timestamped name (`X.content.20261206T101500.bak`), or move the old `.bak` aside before the run and put it back on rollback. In `_write_bytes`, unlink the tmp file on exception.

### F3 — A path in tchmiconfig "languages" lets the engine rewrite any JSON file outside the project, with no overwrite flag   [HIGH]
- Where: engine.py:396-414 (`_plan_formats`), formats.py:121-126 (`read_localization` accepts any JSON object, because `localizedText` defaults to `{}`), engine.py:559 (`update` is exempt from the overwrite check).
- Scenario: the `languages` entry comes from file content, for example a project cloned from GitHub, or a hand edit: `{"en-US": "../victim_settings.json"}`. `relative_to(root)` is purely lexical, so `p/../victim_settings.json` passes and the output path becomes `../victim_settings.json`. Any JSON object there counts as a "language file". It is rewritten (re-indented, with a `localizedText` key added) as action `update`, which needs no `overwrite`, and nothing confines the path any more. With enough `../` this reaches any drive location.
- Evidence: REPRODUCED (f_langesc.py, `apply(pl)` with overwrite=False and register=False)
  ```
  ok True [('../victim_settings.json', 'update')]
  written: ['../victim_settings.json']
  { "permissions": {"allow": ["Bash(git:*)"]}, "theme": "dark", "localizedText": {"HELLO": "Hello"} }
  ```
- Fix: resolve `base / rel_base` and require it to be inside `base` with suffix `.localization`; otherwise report a problem. Make `read_localization` require `locale` and a `localizedText` dict.

### F4 — With the solution folder as project_root, pages land outside the HMI project and the plan reports nothing   [MEDIUM]
- Where: engine.py:277 (page paths are relative to `root`) against engine.py:384 (localization, code-behind and theme are relative to the .hmiproj folder); engine.py:354-357 (`except ValueError: continue` silently skips outputs outside the project).
- Scenario: TcXaeShell's layout is `<Solution>/<HmiProject>/<HmiProject>.hmiproj`. The agent passes `<Solution>`, and `find_project_files` finds the project. `{"dir": "Pages"}` is written to `<Solution>/Pages/Dose.content`, outside the HMI project, while the localization goes inside it. The page is not in `registration.missing` or `not_in_project_file`, the plan is `ok`, and the page never becomes part of the HMI.
- Evidence: REPRODUCED (f_root.py)
  ```
  ok True [('Pages/Dose.content', 'create'), ('PagingInControl/Localization/en-US.localization', 'update')]
  registration: PagingInControl/PagingInControl.hmiproj missing: [] note: None
  written [...] registered [] not_in_project_file []
  page inside HMI project? False | at True
  ```
- Fix: when a .hmiproj is found, resolve `files[].dir` against `pf[0].parent` as well. An output that falls outside it should become a problem, not a silent `continue`.

### F5 — A commented-out `<Content>` entry swallows the new entries, and both are reported as registered   [MEDIUM]
- Where: project.py:173 (`_CONTENT_BLOCK`), 201-205 (anchor = last match), 97 (`registered_files` also counts entries inside comments).
- Scenario: Ryan disabled an old page with `<!-- <Content Include="Pages\Old.content">...</Content> -->` after the last real entry. The new entries are inserted after that match, which is still inside the comment, so MSBuild ignores them. `Old.content` is treated as already listed. The result says `registered: ['Pages\\New.content']` and `not_in_project_file: []`, but an XML parser sees neither entry.
- Evidence: REPRODUCED (f_comment.py)
  ```
  registered: ['Pages\\New.content'] not_in_project_file: []
  <!-- removed 2026-11: <Content Include="Pages\Old.content">...</Content>
   <Content Include="Pages\New.content"> ... </Content> -->
  real entries containing New/Old: []
  ```
- Fix: blank out `<!--...-->` spans (replace them with spaces of the same length) before both regex searches, or parse with ElementTree to find the anchor and the listed set.

### F6 — The plan never checks for duplicate output paths, so one output silently overwrites another   [MEDIUM]
- Where: engine.py:254-256 (control `dir` is checked for syntax only), 507-518 (`_plan_controls`), 396-414 (two locales can share one file). Only `files[]` is checked for duplicates (278).
- Scenario A: `controls: [{"name":"DosingGauge","dir":"Gauges"},{"name":"LevelGauge","dir":"Gauges"}]` gives five duplicate outputs, all `create`, so no overwrite flag is needed. `Description.json` ends up describing LevelGauge, DosingGauge.js is orphaned, and there is only one Manifest module. Scenario B: `languages` maps en-US and en-GB to one file. Each merge starts from the plan-time file, so the second write drops the first locale's keys, while both are reported `update`.
- Evidence: REPRODUCED (f_ctrl.py, f_dup2.py)
  ```
  ok True []
  duplicate output paths: ['Gauges/Description.json', 'Gauges/Icons/16x16.png', 'Gauges/Schema/Types.Schema.json', 'Gauges/Style.css', 'Gauges/Template.html']
  Description.json name: LevelGauge | js files: ['DosingGauge.js', 'LevelGauge.js']
  ---
  [('Localization/en-US.localization', 'update'), ('Localization/en-US.localization', 'update')] True
  keys in file: ['Text1', 'Text2', 'B']        # 'A' lost
  ```
- Fix: after all outputs are built, add a problem for any `o.path.lower()` that occurs twice. Reject two controls with the same `dir.lower()`.

### F7 — The config / registration phase is outside the rollback, so "all or nothing" is false and the error escapes the error handler   [MEDIUM]
- Where: engine.py:594-633 (config edits and `add_content_entries` run after the try/except of 568-591); server.py:89 (`_wrap` catches ValueError but not PermissionError or OSError); cli.py:175 (`except ValueError` only).
- Scenario: on Windows, `os.replace` onto a read-only `tchmiconfig.json` fails, which happens with a TFS or Perforce working copy. `add_content_entries` raising "no anchor" fails the same way. The pages and new .localization files are already written and stay. The language is not added to the config, the .hmiproj is not touched, and a `tchmiconfig.json.engine.tmp` is left in Properties. The MCP tool returns a generic error instead of a ToolError, the CLI prints a traceback, and the bundle is not saved.
- Evidence: REPRODUCED by simulating the read-only replace with a monkeypatched `engine.os.replace` (f_atomic.py)
  ```
  apply raised PermissionError [Errno 13] Access is denied: '.../Properties/tchmiconfig.json'
  page on disk: True  de.localization on disk: True
  languages in config: {'de-DE': ..., 'en-US': ...}       # 'de' not added
  hmiproj mentions Dose: False
  leftovers: [..., 'tchmiconfig.json.engine.tmp', ..., 'tchmiconfig.json.bak', ...]
  ```
- Fix: compute the new project-file and config texts before any write. Run all writes (outputs, configs, project files) in one try that records `(target, backup)` and rolls back on `Exception`, then raise ValueError.

### F8 — Replacing a user control does not re-check the hosts already in the project, so the plan says ok while pages set removed parameters   [MEDIUM]
- Where: engine.py:299-302 (only pages built in this bundle are checked against the bundle's user-control parameters).
- Scenario: `Valve.usercontrol` has parameter `Flow`, and the project's `Main.content` hosts it with `data-tchmi-flow="%s%PLC1.MAIN.rFlow%/s%"`. A new bundle rebuilds Valve with `Pressure` instead. The plan is `ok`, with no problem or finding, and Main.content keeps a binding to a parameter that no longer exists. The same host inside one bundle is rejected, so the check exists but only looks one way.
- Evidence: REPRODUCED (f_param.py)
  ```
  in-bundle host with undeclared param -> ok: False ["...'pressure' is not a parameter of UserControls/Valve.usercontrol (declared: data-tchmi-flow)"]
  bundle 2 ok: True problems: [] findings: []
  Main.content still sets: [... data-tchmi-target-user-control="UserControls/Valve.usercontrol" data-tchmi-flow="%s%PLC1.MAIN.rFlow%/s%">]
  ```
- Fix: for each replaced `.usercontrol`, scan project pages for TcHmiUserControlHost controls that target it, and check their non-host attributes against the new parameter set (WARN, or ERROR in the plan).

### F9 — apply writes the text worked out at plan time, so edits saved in between are lost   [LOW]
- Where: engine.py:409-414 (localization merge done in plan), 487/528 (config text done in plan), 598-600 and 576 (written blindly).
- Scenario: between plan and apply, the Designer saves a new localisation key or a project property such as `startupView`. apply overwrites both with the plan-time content. A localization `update` needs no overwrite flag. In the MCP tool and the CLI the window is only the length of the plan's scan, so this needs the project open in TcXaeShell, which the tool description advises against.
- Evidence: REPRODUCED (f_stale.py)
  ```
  USER_KEY kept: False | startupView: Desktop.view      # 'Other.view' written in between, reverted
  ```
- Fix: store the bytes or hash of each file read in the plan. In apply, compare before writing and abort if it changed, or redo the merge at apply time.

### F10 — te2000_build_page does not check relative_dir, and overwrites the parameter file without the overwrite flag   [LOW]
- Where: server.py:327 (`root / params.relative_dir / file_name` with no `..`/absolute check, unlike engine.py:274) and server.py:344-346.
- Scenario: (a) `relative_dir="../../OtherProject/Pages"` or `"C:/x"` writes a page anywhere, now that there is no folder restriction. (b) The target `Valve.usercontrol` does not exist (it was renamed), but `Valve.usercontrol.json` does: the overwrite check is skipped and the JSON is replaced. Separately, its `.bak` is written through `read_text`/`atomic_write_text`, so it drops the BOM and turns CRLF into LF, which makes it not a byte copy.
- Evidence: READ-ONLY. The companion branch checks only `companion.exists()` and never looks at `params.overwrite`. `relative_dir` reaches `resolve_in_roots`, which accepts every path when TWINCAT_VISU_ROOTS is unset.
- Fix: reuse the engine's dir check. Require `overwrite` when the companion exists. Copy the `.bak` as bytes.

## Weakest two
- **F7**: the failure was injected by monkeypatching `os.replace`. The real trigger (MoveFileEx refusing a read-only destination on Windows) is standard Windows behaviour, but I could not run it on a Windows PC from here. The non-atomic code path itself is certain.
- **F9**: the race window inside a single tool call is only the plan's scan time. It matters only if the Designer saves during that window, which the documented workflow tries to avoid.

## Not covered
- Windows-only path forms in `dir` and names (CON/NUL/COM1 as control or theme names, which pass the regexes; trailing dots and spaces; `:` alternate-data-stream forms; UNC; junctions and symlinks). None can be run on Linux and I did not want to report them by reasoning alone. Two `dir` aliases of one folder (`Pages` vs `./Pages`) are blocked, but only incidentally, by the root-id clash when the file stems match.
- CDATA, wildcard `Include`, conditional ItemGroups and single-quoted attributes in .hmiproj files. None of the 194 corpus .hmiproj files uses wildcards, so I did not build cases for them.
- JSON round-trip, checked with no finding: 294 of 310 real tchmiconfig.json, Manifest.json and .localization files are byte-identical after `fm.dumps(json.loads())`. The other 16 differ only cosmetically: an empty `{}` is collapsed, and one tab-indented Manifest.json is re-indented. Duplicate keys and comments or trailing commas were not tested on real files; comments make `_read_json` return None and the edit is skipped with a WARN, so no crash.
- The pattern_get and pattern_save storage paths beyond reading them, and the possibility of `_existing()` reporting "unchanged" for a file that differs (I found no concrete case).

All reproduction scripts and throw-away projects are in `/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatA`.