### F1 — The single `.bak` is overwritten on the second overwrite, so the Designer-written original is lost   [HIGH]
- Where: `src/twincat_visu_mcp/te2000/engine.py:572-574` (`apply`); `server.py:341,346` (`te2000_build_page`); promises at `server.py:314, 415, 416`
- Scenario: the agent iterates on an existing page with `overwrite=true` (build, look, adjust, build again). Call 1 saves the original to `X.content.bak`. Call 2 overwrites that `.bak` with call 1's output, and no copy of the hand-made page remains. The same applies to `tchmiconfig.json.bak` and `.hmiproj.bak` across two registrations. In `build_page` the `.bak` is also not a byte copy: it is read as text, so CRLF becomes LF and a BOM is dropped.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p20.py`, real schema, copy of Beckhoff's SystemEngineering_HMI, `Pages/Events.content`):
  ```
  apply 'first try':  backups: Pages/Events.content.bak | .bak == Designer original: True  | copies of the original left on disk: 1
  apply 'second try': backups: Pages/Events.content.bak | .bak == Designer original: False | copies of the original left on disk: 0
  ```
  `build_page` (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p13.py`): `.bak identical to the original bytes: False | original had CRLF: True | .bak has CRLF: False`; after the second overwrite the `.bak` no longer holds the hand-made page.
  Test gap: `test_engine.py:259-265` overwrites once. `test_stdio.py:135` asserts only `.bak ... .exists()`. A mutant that writes the new text into `.bak` passes every `build_page` test.
- Fix: never overwrite an existing backup (keep the first, or write `X.bak.<timestamp>`), and copy bytes in `build_page`. Add a test that overwrites twice and asserts the original bytes still exist.

### F2 — Code-behind accepts three framework events that do not exist and rejects the real ones   [HIGH]
- Where: `te2000/formats.py:55` (`FRAMEWORK_EVENTS`), used at `engine.py:443-448`
- Scenario: the agent writes a handler for `onConnectionLost` (show an "offline" banner, block inputs). The plan is clean, the file is written, and the handler never fires on the machine. A handler on Beckhoff's real `onThemeDataChanged` (15 uses in the corpus) is an ERROR and blocks the whole bundle.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p1.py`, `p21.py`):
  ```
  onConnectionLost     -> 1 file(s), 0 problem(s), 0 error(s), 0 warning(s)   -> EventProvider.register('onConnectionLost', (e, data) => {
  onThemeChanged       -> 0 error(s)        onConnectionRestored -> 0 error(s)
  onThemeDataChanged   -> ERROR [CODE] an event is 'ControlId.onEvent' or a framework event (onConnectionLost, ...)
  onWebsocketClosed / onServerNotReady -> ERROR
  ```
  Beckhoff's `Framework.14.3.500/runtimes/native1.12-tchmi/Description.json` lists: onInitialized, onLocaleChanged, onThemeDataChanged, onUserChanged, onUserDataChanged, onUserInGroupChanged, onConfigChanged, onSystemKeyboardOpened/Closed, onWebsocketOpened/Closed, onServerReady, onServerNotReady. The three invented names appear nowhere in the framework's `.d.ts` files or the 386 corpus repos.
  Why CI is green: `conftest.py:123` writes the framework description with `"events": []`, and ingest ignores that file. No test names any framework event except `onInitialized` and the negative `onBoot` (`test_formats.py:484`). The mutant `FRAMEWORK_EVENTS = {"onInitialized", "anything"}` passes all 1,592 tests with `formats.py` at 100 %.
- Fix: ingest `events` from the framework's own `Description.json` into the index and check against that. Keep a hard-coded list only as a fallback, corrected to the real names.

### F3 — A framework-control "description" becomes executable JavaScript, and attribute or function names can overwrite base-class members   [HIGH]
- Where: `te2000/formats.py:546` (function description into a `/** */` comment), `:520` (`this.__<prop> = undefined`), `:405-407` and `:430-435` (collision checks)
- Scenario (a): a bundle's `controls[].functions[].description` contains `*/ ... /*`, for example copied by the agent from an untrusted example repo. The generated `<Name>.js` then holds live code that runs in every HMI client, in a section that looks like metadata.
- Scenario (b): attribute `Id` is accepted and the constructor emits `this.__id = undefined;`, wiping the control's own id, plus `getId()`/`setId()` overriding the base. Function `destroy` emits a second empty `destroy()` that shadows the generated one, so `super.destroy()` is never called. Function `getValue` beside attribute `Value` replaces the getter.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p8.py`, plan against a copy of Beckhoff's framework project, all `ok: True problems: []`):
  ```
  functions:[{"name":"reset","description":"x */ alert(1); /*"}] -> JS line 78: /** Function of the control. x */ alert(1); /* */
  attributes:[{"name":"Id",...}]  -> 'getId() {' line 70, 'setId(valueNew) {' line 59
  functions:["destroy"]           -> '    destroy() {' at JS lines [46, 54]
  attribute Value + function getValue -> 'getValue() {' at lines [70, 79]
  ```
  Tests use only benign names and descriptions (`test_formats.py:654`).
- Fix: strip or escape `*/` and line terminators in every text written into a comment. Reject attribute names whose property, getter, setter or `__field` exists on the base class (compare by property name, not derived attribute name). Reject function names equal to lifecycle methods or to generated getters and setters.

### F4 — "All or nothing" stops before registration; a locked config file leaves a half-applied bundle and a bare error   [MEDIUM]
- Where: `engine.py:595-633` (config edits and project-file registration, outside the rollback block at `:568-591`); `server.py:84-91` (`_wrap` does not catch `OSError`); claims at `server.py:431`, `engine.py:545`
- Scenario: `write=true, register_in_project=true` while TcXaeShell or the HMI server holds `tchmiconfig.json` open (the documented situation). Pages and language files are written and stay, `tchmiconfig.json.bak` is created, the `.hmiproj` is not updated and the bundle is not saved. With MCP SDK 2.x the agent sees only `Error executing tool te2000_apply_bundle`.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p14.py`, lock simulated by raising `PermissionError` in `_write_bytes` for `tchmiconfig.json`):
  ```
  tool result: EXC builtins.PermissionError: ... being used by another process: .../Properties/tchmiconfig.json
  page written and left behind: True | fr.localization left behind: True
  .hmiproj changed: False | tchmiconfig.json.bak created: True | bundle saved under data dir: False
  ```
  Over real stdio with SDK 2.3.0 (`p18.py`), an unhandled exception arrives as the bare text `Error executing tool te2000_apply_bundle`. Test gap: `test_engine.py:276-293` fails only a page write.
- Fix: do config and project-file writes inside the same try/rollback (or write them first to temp files and replace last). Catch `OSError` in `_wrap` and report what was written.

### F5 — Without an ingested schema `te2000_lint_files` reports a broken page as clean   [MEDIUM]
- Where: `server.py:241-255` (default `min_level="WARN"`); `lint.py:110` (NOSCHEMA is INFO)
- Scenario: first use, or `TWINCAT_VISU_DATA` pointing at another folder than the one ingested into. The only trace of "nothing was checked" is an INFO line that the default level hides.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p16.py`; the page has two misspelt attributes, a wrong enum value, text in a number and a misspelt control type):
  ```
  empty data dir -> **1 file(s), 3 ids: 0 error(s), 0 warning(s), 1 info**
                    Nothing at this level.
  real schema    -> 4 error(s), 1 warning(s)
  ```
  `te2000_scan_project` and `te2000_house_theme` are equally silent about the missing schema (`p12.py`). Tests check NOSCHEMA only at `lint_file` level (`test_lint.py:308`); over stdio only `te2000_schema_status` is tried without a schema (`test_stdio.py:61`).
- Fix: when `db is None`, put "NO SCHEMA: only structure was checked" in the headline (or raise as the build tools do) and make NOSCHEMA a WARN.

### F6 — "Wrong value type is rejected" does not hold for object types: any object with no known key passes   [MEDIUM]
- Where: `te2000/schema.py:341-350` (required and unknown keys are checked only in strict mode; the zero-overlap guard `_no_overlap` at `:359-374` runs only for `anyOf` branches); used by `build.py:128-139`, `lint.py:195-199`; claim at `server.py:320`
- Scenario: `"text-color": {"colour": "#ff0000"}` (or `{}`) is written as a JSON block with no finding, and the text keeps its default colour. `"state-symbol": "PLC1.MAIN.bRun"` is refused with "expected object, got string"; the object the agent then tries, `{"symbol": "PLC1.MAIN.bRun"}`, is accepted and written.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p3.py`, `p9.py`, real schema):
  ```
  TcHmiTextblock {"text-color": {"colour": "#ff0000"}} => ACCEPTED ... { "colour": "#ff0000" } | findings:
  TcHmiTextblock {"text-color": {}}                    => ACCEPTED
  TcHmiButton {"border-radius": {"radius": 8}}         => ACCEPTED
  TcHmiButton {"box-shadow": [{"colour":"red","x":1}]} => ACCEPTED
  TcHmiButton {"state-symbol": {"symbol": "..."}}      => ACCEPTED
  object-kind types accepting {'zzz__':1}: 239 of 462; attributes typed with them: 178 (SolidColor 107, Padding 31, Function 17, ...)
  ```
  For comparison, `background-color` (type Color, an `anyOf`) with the same typo is rejected. Tests cover only that path and wrong scalars (`test_build.py:151-169`). The synthetic schema has no `frameworkInstanceOf` (Symbol) or `allOf` type at all.
- Fix: apply the zero-overlap rule to every object schema that has `properties`. Treat types with `frameworkInstanceOf: TcHmi.Symbol` as "binding expression only".

### F7 — CI asserts a path-escape refusal that the shipped configuration does not have; `build_page` also replaces a parameter file without `overwrite`   [MEDIUM]
- Where: `server.py:327` (`root / relative_dir / file_name`, no containment check; the engine has one at `engine.py:274`); `server.py:344-347`; `tests/conftest.py:141` and `tests/test_stdio.py:29-32` (every test sets `TWINCAT_VISU_ROOTS`); `test_stdio.py:127,137`
- Scenario: default and plugin configuration (ROOTS unset). `relative_dir="../../OtherProject/Pages"` or an absolute folder writes or replaces `*.content/.view/.usercontrol` in another project, while id uniqueness is checked against the wrong one. Separately, an existing `X.usercontrol.json` whose `.usercontrol` is missing is replaced with `overwrite=false`, although the description says "never overwrites without overwrite=true".
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p13.py`, `p21.py`):
  ```
  TWINCAT_VISU_ROOTS set: False
  relative_dir = ../../other/OtherProject/Pages -> written .../other/OtherProject/Pages/Overview.content   (target replaced: True)
  overwrite=false -> existing Valve.usercontrol.json replaced without overwrite=true: True
  ```
  The stdio test's `escape` case passes only because the fixture sets ROOTS. No test starts the server the way the plugin does.
- Fix: reject absolute paths and `..` in `relative_dir` regardless of ROOTS (same rule as the engine), apply the overwrite check to the companion file, and add one stdio test without ROOTS.

### F8 — Several read tools return far more than a context window; `tf1800_scan_files` does so with default arguments   [MEDIUM]
- Where: `server.py:734-760` (md: 40 files × 60 elements × 12 members; JSON uncapped); `:383-390` (manifest JSON); `:252-253` (lint JSON); `:827-832` (`limit` up to 500); `:203-226`
- Scenario: the agent points a tool at a project folder and the reply is cut off or refused by the client. As far as I recall Claude Code caps MCP output at 25,000 tokens by default; I did not re-check that because the brief forbids fetching. No tool has paging.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p4.py`, `p5.py`, `p6.py`); sizes in characters:

  | Call | Size |
  |---|---|
  | `tf1800_scan_files(paths=[corpus])`, defaults, markdown | 342,869 |
  | same, JSON | 1,501,270 |
  | same, `max_files=400` JSON | 19,126,195 |
  | `tf1800_scan_files`, one file, JSON | median 31,098; 16 of 101 sampled files above 100,000; max 318,808 |
  | `te2000_binding_manifest(paths=[Beckhoff samples, 66 pages])` JSON | 168,955 |
  | `te2000_lint_files(samples, min_level=INFO)` JSON | 86,737 |
  | `tf1800_member_map(limit=500)` JSON | 172,932 |
  | `te2000_scan_project(samples)` JSON | 56,073 |
  | `te2000_schema_get(TcHmiTrendLineChart)` JSON | 54,851 |

  The 25 tool definitions alone are 57,005 characters, the largest being `te2000_apply_bundle` at 8,634. The first `te2000_find_examples` with the corpus as example folder takes 7.9 s and holds 445 MB.
- Fix: one shared character budget in `_out` (truncate with "N more, narrow with …"), `limit`/`offset` on findings, bindings and elements, and a lower default for `max_files`.

### F9 — A plugin-only user cannot follow the "ingest first" instruction, and the launcher accepts outdated dependencies   [MEDIUM]
- Where: `te2000/schema.py:189-190` (message); `plugin/launch.py:81-84` (`main` discards arguments) and `:44-51` (`have_dependencies`); `README.md:63-80` (the plugin section has no ingest step)
- Scenario (a): fresh plugin install. Every build tool answers "Run once on this PC: twincat-visu-mcp schema-ingest <folder>". That command does not exist because the plugin does not pip-install the server. `python plugin/launch.py schema-ingest …` starts the server instead. A separately pip-installed CLI ingests into `~/twincat-visu-mcp-data`, not the plugin's `data_dir`, and the message does not name the folder it looks in. The same applies to the CLI commands quoted at `server.py:679, 884, 931`.
- Scenario (b): the configured Python already has an old `mcp` or pydantic 1.x. `have_dependencies()` only tries to import, so nothing is installed into the private folder and the server dies at import.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p12.py`, `p17.py`):
  ```
  te2000_build_page -> ERROR: No control schema ingested yet. Run once on this PC:  twincat-visu-mcp schema-ingest <folder ...>
  REQUIREMENTS ['mcp>=1.2.0', 'pydantic>=2'] | found mcp 0.9.1 pydantic 1.10.13 | pip install attempted: False
  server start -> ModuleNotFoundError No module named 'mcp.types'
  ```
  READ-ONLY for the missing console script (launcher docstring: "no pip install of the server itself"). `launch.py` is 100 % covered with `pip`, `runpy` and `have_dependencies` all mocked (`test_plugin.py`); CI never starts the server through it. I did: it lists 25 tools here.
- Fix: put `index_path()` and a runnable command in the message, let `launch.py` pass its arguments through to the CLI, check versions with `importlib.metadata`, and add one stdio test that launches `plugin/launch.py`.

### F10 — `te2000_pattern_save` stores bundles whose extra sections were never checked, and replaces a human-verified pattern without a copy   [MEDIUM]
- Where: `server.py:663-675` (only `bundle["files"]` are built); `te2000/patterns.py:130-131`; claim at `server.py:651`
- Scenario: a bundle pattern with an invalid theme, code-behind and control is "Saved" and later handed out by `te2000_pattern_get` as ready to adapt. Saving again under the name of a pattern a human marked verified discards the verified content; there is no backup and `destructiveHint` is false.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p19.py`):
  ```
  pattern_save(bundle with invalid theme/code_behind/controls, no files) -> Saved pattern **bad-bundle** ...
  apply the saved pattern -> Bundle rejected: code_behind[0]: file_name must look like ...; theme.name must be ...
  verified by a human: [True]  -> after the agent saves again: [(False, '{"controls": [... "v2 by the agent" ...')]
  ```
  The packaged bundle patterns the tests look at contain only `name` and `files` (`test_patterns.py:71`).
- Fix: run `fm.check_localization/check_code_behind/check_theme/check_control` in the bundle branch. Refuse to replace a verified pattern from the MCP tool, or keep the old entry.

### F11 — Theme values are checked against the first control (alphabetically) that has the property name   [LOW]
- Where: `te2000/formats.py:271-277` (`find_property`), `:309-318`
- Scenario: in the real schema 45 property names have different types on different controls. A gradient for `ProgressForegroundColor` is accepted because TcHmiLinearGauge takes Color, though TcHmiRadialGauge and TcHmiThermometer take SolidColor only. `Value: 5` and `MinValue: 0` are refused as "does not fit DateTime" because TcHmiDateTimeInput sorts first.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p20.py`). `test_formats.py:218` asserts only BackgroundColor, and the synthetic schema has no property with two types, so a mutant returning the last match passes.
- Fix: collect all types of the property; accept if the value fits any, and warn naming the controls it does not fit.

### F12 — Wrong-shaped `controls` sections raise unhandled exceptions; with SDK 2.x the agent gets no reason   [LOW]
- Where: `te2000/formats.py:387-398, 423, 430` (`check_control`); `server.py:84-91`
- Scenario: `"attributes": 5`, `"events": 7` or `"functions": true` raises TypeError. `"base": 5` raises AttributeError and `"base": ["TcHmiControl"]` raises TypeError (unhashable). None names the field.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p7.py`; over stdio in `p18.py`: `crash input over the wire -> True Error executing tool te2000_apply_bundle`). The other loose fields (localization, code_behind, theme) gave clear messages for every shape I tried.
- Fix: `isinstance` checks for `base`, `attributes`, `events` and `functions`; a catch-all in `_wrap` that returns `type: message`.

### F13 — Lint, manifest and design findings carry bare file names; several projects in one call produce hundreds of false DUPID errors   [LOW]
- Where: `server.py:248, 388`; `lint.py:97, 131` (`Path(p.path).name`)
- Scenario: `te2000_lint_files(paths=[folder with more than one HMI project])` shares one id table across projects. Two same-named pages in different folders cannot be told apart in any finding.
- Evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p11.py`) on Beckhoff's own samples: `{'ERROR': 201, ...} {('ERROR','DUPID'): 201}`, for example `Desktop.view DUPID id 'Desktop' is already used in Desktop.view`. Each project alone has 0 errors.
- Fix: report paths relative to the given root and keep one id table per project file found.

### F14 — Stale or false statements in the tool surface   [LOW]
- Where and what (READ-ONLY, each checked against the code):
  - `cli.py:9-10, 63` and `engine.py:549`: `--register` "adds the .hmiproj entries". It also rewrites `Properties/tchmiconfig.json` (languages, dependencyFiles, themes, activeTheme), `Manifest.json` and the `.hmiextproj` (`engine.py:558, 595-614`).
  - `server.py:81`: `destructiveHint=False` on every tool, including `te2000_apply_bundle`, `te2000_build_page` and `te2000_pattern_save`, which replace files (confirmed on the wire in `p18.py`).
  - `server.py:431` "written or none" (F4); `:314/:415` ".bak copy is kept" (F1); `:320` "never overwrites without overwrite=true" and `:309` "Sub-folder of the project" (F7); `:651` (F10).
  - `server.py:442-444`: `write=true` silently saves or overwrites `<data>/bundles/<name>.bundle.json`. The tool description does not mention it, and no tool reads it back.
  - `server.py:514, 531, 764, 777`: tell the user to set or change `TWINCAT_VISU_EXAMPLES`. In the plugin this is the option "Example repositories folder", and a running server cannot see a changed variable, so `refresh=true` "after changing TWINCAT_VISU_EXAMPLES" cannot work.
  - `server.py:5-22`: the tool list omits `te2000_house_theme` and says all tools are prefixed `te2000_`.
  - `server.py:728`: `include_members` is flagged "Long", while the default output is already 343 k characters (F8).
  - Naming: `root` (scan) vs `project_root` (build, apply) vs `paths` (lint, design, manifest, tf1800) vs `file`/`first`/`second`.
- Fix: correct the texts, set `destructiveHint=True` on the three writers, and use one name for the project folder.

### F15 — Hard-coded tables in the 100 %-covered module disagree with the real schema, and the synthetic fixtures cannot show it   [LOW]
- Where: `te2000/formats.py:369-371` (`property_attribute`, "the rule Beckhoff's controls follow"); `te2000/schema.py:37-46` (`GENERAL_TYPES`); `formats.py:195-226` (`balanced`); `.github/workflows/tests.yml` step 5
- Scenario and evidence: REPRODUCED (`/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD/p1.py`, `p20.py`):
  - 65 of 1,387 real attributes do not follow the rule (`ShowXAxis` is `data-tchmi-show-x-axis`; the function gives `show-xaxis`). The test expectation `("Show3D", "data-tchmi-show3-d")` at `test_formats.py:274` restates the implementation.
  - `tchmi:general#/definitions/UINT32` (`max-text-length` on TcHmiInput and TcHmiTextbox) is missing from the table, so any value is accepted there.
  - `balanced()` refuses valid JavaScript containing a regex literal with a quote or bracket (`v.replace(/"/g, '')` gives False, reported as "brackets in the body do not balance").
  - Gate itself (READ-ONLY): `--include="*formats.py,*launch.py" --fail-under=100` is arithmetically sound and matches only those two files today. It measures execution, not assertions; the surviving mutants are in F1, F2, F3 and F11. The server process started by `test_stdio.py` is not measured at all. Packaging is fine: a wheel built from a scratch copy contains all 111 files of `src/twincat_visu_mcp`.
- Fix: derive attribute names from real Description files in a real-package test, add UINT32, skip regex literals in `balanced()` or downgrade it to a warning, and add a small "real shapes" fixture (Symbol/`frameworkInstanceOf`, `allOf`, framework events) to `conftest.py`.

## Weakest two
- **F3 (severity).** The injection is real and reproduced, but it only executes after the owner builds the framework project and uses the control, and handler bodies in the same bundle are already free code. If the panel does not count "metadata field turns into code" as code execution, this is MEDIUM. The name collisions stand either way.
- **F8 (client limit).** The sizes are measured. That Claude Code refuses MCP output above 25,000 tokens by default is from memory, not checked here. The corpus folder is also larger than a real project: for the owner's own project the per-file figures and the 66-page sample figures are the relevant ones.

## Not covered
- `test_usercontrol.py`, `test_spec.py`, `test_tf1800_members.py` and `test_corpus.py` were not read in full; no mutation analysis of `spec.py`, `members.py`, `tcvis.py`, `design.py` or `corpus.py`.
- I could not run coverage (no pytest), so "formats.py is 100 %" is taken as given. Windows-only behaviour (file locks, trailing dots or spaces and reserved names in `dir`, `\\?\UNC` long paths, case-insensitive duplicates) is reasoned or simulated, not executed on Windows.
- `claude plugin validate` and the JavaScript job were not examined.
- Disclosure: my probe scripts imported the package from the repo without `PYTHONDONTWRITEBYTECODE`, so Python wrote git-ignored `__pycache__/*.cpython-313.pyc` files under `src/` and `plugin/`. No source, test or data file was changed, and `/home/claude/visu-data` was only copied from. All scripts and throw-away projects are in `/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatD`.