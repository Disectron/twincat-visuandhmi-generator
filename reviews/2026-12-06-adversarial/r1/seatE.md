## Verdict in five lines
1. As a spec-to-markup writer it works: all three screens planned clean on the first attempt and all 71 controls instantiate. The page output itself is unproven, because nothing has been loaded in a Designer.
2. "0 problems" means much less than it reads. 17 of 18 deliberately broken inputs passed with no finding, including a `WriteToSymbol` with no target and a missing control, image and PLC symbol.
3. The agent works blind: no render, no view of the project's symbols, user groups, images or recipe types, and no way to read an existing project page back as a spec.
4. Design steering is nine numeric checks on a minority of controls. A screen with a blinking red header, a 16 px Stop, a destructive button stacked on Start and an invisible weight value returns "0 warning(s) … Nothing at this level" on the default call.
5. "Endless possibilities" is capped by the project layer, not the control catalogue: tchmiconfig entries, internal symbols, functions, themed resources, server config and BaseTemplate navigation cannot be produced.

## What I built (a/b/c)

All scripts and the throw-away project are in `/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatE` (`a_overview.py`, `b_recipes.py`, `c_alarms.py`, `neg.py`, `cap.py`, `cap2.py`, `ugly2.py`, `tally.py`, `matrix.py`, `samples.py`; project `proj/DrumHmi`). Call counts are the same tool functions with default parameters (`tally.py`).

| Screen | Result | Calls | Tool output | Spec written |
|---|---|---|---|---|
| a) Overview + `Desktop.view` | worked with gaps | 29 | 110,616 chars (~27k tokens) | 10.4k chars |
| b) Recipes / parameters | worked with gaps | 22 | 100,235 chars (~25k tokens) | 8.8k chars |
| c) Alarms + trend | worked with gaps | 20 | 70,147 chars (~17k tokens) | 4.2k chars |

**a) Overview gaps**
- Beckhoff's own header and navigation (`TcHmiHeader`, `TcHmiAccordionNavigation`) are not in the ingested schema, so I hand-built them from containers and buttons.
- Navigation writes `%ctrl%MainRegion::TargetContent%/ctrl%` from a trigger; the targets `Pages/Recipes.content` and `Pages/Alarms.content` were not checked. Only the EventLine's attribute got a TARGET warning.
- `valueType` strings (`…/BOOL`, `…/ContentPath`) and the `%f%` enable conditions were guesses and are unchecked.
- Machine state is plain text. `TcHmiMultiState` has no example in the Beckhoff samples or the corpus, so I did not attempt a state-coloured indicator.
- Nothing suggested a confirmation on Start.
- The alarm banner uses the theme's text colour on a dark card; the checker says nothing about it.
- The project uses Controls 14.9.11 / Framework 14.7.23 against an ingested 14.4.64 / 14.3.500. Only `te2000_scan_project` says so; `te2000_apply_bundle` wrote without mentioning it.

**b) Recipes gaps**
- The recipe list is a `TcHmiDatagrid` on a PLC array. Real TcHmiRecipeManagement recipe types cannot be created.
- The group `Engineer` in `access-config` was accepted unverified; a misspelt group and access right also pass.
- The confirmation popup's `ControlApiFunction` (`control`, `fn`) is unchecked.
- Datagrid columns pass with five required keys missing.
- Inputs, grid and popup keep the light Base theme inside dark house cards; the house theme has no classes for them.
- Strict design check: 0 findings, with contrast looked at on 7 of 21 controls.

**c) Alarms + trend gaps**
- The `eventFilter` type is unresolved in the schema. My "active only" filter is a guess and was accepted, as was `[{"banana": 1}]`.
- `te2000_find_examples text="confirmSelectedAlarm"` returned 0 hits across all example pages; I copied the action shape from a popup example.
- The trend chart's two PLC symbols are plain strings, so the plan printed no symbol list at all. Nothing mentions that the historize server extension must be configured.
- Strict design check examined one text on the whole page.

## Capability matrix

All 71 controls build with position and size. I configured 28 of them with real content. For structured values the builder checks property names, value kinds and enums only; missing required keys and unknown keys pass.

| Feature | Status | Smallest failing example | Impact |
|---|---|---|---|
| Plain controls, scalar properties, enums | expressible | none; error messages give the closest name | – |
| Datagrid columns, gauge ranges, StateImage list, tabs, combobox data, popup buttons, chart axes and lines | partly | `state-list: [{"state":0,"stateImage":"a.svg"}]` passes (the key is `stateIcon`) | HIGH |
| Trigger action lists (WriteToSymbol, Condition, SwitchCase, Function, JavaScript, ControlApiFunction, ActionTemplate) | partly (raw JSON, only `objectType` checked) | `{"objectType":"WriteToSymbol","symbol":"…","val":1}` passes | HIGH |
| Cross-control references | partly | `%ctrl%Ghost::Text%/ctrl%`, event `Ghost.onPressed`, `control:"NoSuchPopup"` all pass | HIGH |
| Function expressions `%f%` | partly (free text) | `%f%(%s%PLC1.a%/s% &&%/f%` passes | MEDIUM |
| User functions (`.function.json` + `.ts`) | no | 12 in Beckhoff's samples; no bundle section | MEDIUM |
| Code-behind | partly (event handlers only) | no imports, helpers or module state; a misspelt API name passes | MEDIUM |
| Popups | partly | in-page `TcHmiPopup` works; `target-file.path` to a missing user control passes | MEDIUM |
| Internal symbols `%i%` | partly (use only) | `%i%NeverDeclared%/i%` passes; nothing writes `symbols.internal` (35 declared in the samples) | HIGH |
| Server symbols | partly (use only) | `PLC1.DOES.NOT.EXIST` and `%s%%/s%` pass; no link to PLC, TMC or server mapping | HIGH |
| Recipe management | partly | controls yes, recipe types no | MEDIUM |
| Access rights | partly | `{"accessright":"opperate","group":"Enginer"}` passes; a user control's `virtualRights` is always `[]` | HIGH |
| User management, login | partly | control yes; `loginPage`, users and groups no | MEDIUM |
| Responsive layout | partly | grid, %, min/max and size modes work; BaseTemplate responsive behaviour does not | MEDIUM |
| z-order, transforms, opacity | expressible | the design check ignores transforms | LOW |
| Animation | partly | CSS through the theme's `css`, unchecked | LOW |
| Images, SVG, fonts | partly (path text only) | `src: "Images/nope.svg"` passes; no asset listing or emitter | HIGH |
| Keyboard layouts | partly | `layout-file` path unchecked; type unresolved | LOW |
| Themes | partly | class values only; no `themedResources` (`%tr%` is used 158 times in the samples) | MEDIUM |
| Localisation | partly | keys are added but an existing text cannot be corrected | LOW |
| View and region shell | partly | `.view` and regions work; `startupView` and the tchmiconfig lists are not written | MEDIUM |
| Navigation between contents | partly | trigger and TabNavigation work, targets unchecked | MEDIUM |
| BaseTemplate / ResponsiveNavigation controls | no (with this schema) | 34 of 66 Beckhoff sample pages are blocked, including all 13 `Desktop.view` | HIGH |
| `.partial` | no | `Footer.partial` is rejected | LOW |
| Charts with history | partly | attributes yes, historize config no | MEDIUM |
| Edit an existing page | no | `te2000_example_get source="project"` → "not known" | HIGH |
| Render or preview | no | – | HIGH |

## Top 12 limits on outcome quality, ranked

1. **A clean plan only proves names and enums.** `neg.py`: 18 broken bundles, 17 returned "0 problem(s), 0 error(s), 0 warning(s)". The one finding was a WARN for `onPresed`. *Lift:* add a REF pass in `engine.plan` (control ids, API function names, `%ctrl%` ids, content and file paths inside trigger values, `symbolExpression` present), and run the existing `validate(strict=True)` a second time, reporting differences as WARN.
2. **No visual feedback.** Nothing draws the page. *Lift:* a `te2000_preview` tool that emits a plain HTML or SVG wireframe from `design.layout()`, for the agent to screenshot.
3. **No knowledge of the real project.** A missing image, PLC symbol, user group and keyboard layout were all accepted. *Lift:* one read-only project-context tool (image and layout files, `Server/*/…Config` user groups and recipe types, `symbols.internal`, localisation keys), plus an optional symbol list file, with WARN in the plan.
4. **Regenerate-only.** A project page cannot be read as a spec. Re-applying after a hand edit showed only `replace`, dropped the added control `ovw_HandMade`, and the next re-apply overwrote the `.bak`. *Lift:* accept the project as an example source, list "on disk but not in spec" ids in the plan, timestamp backups.
5. **Design steering is thin** (details in the next section). *Lift:* show INFO by default, widen the operable list, apply translate transforms, check every `*-color` text attribute, add a command-adjacency rule, and write a real design section in `rules.md`.
6. **The pattern library does not cover an operator HMI.** Of 14 patterns, 11 are Beckhoff teaching pages styled with classes a new project lacks, and 3 are house snippets. There is none for an app shell, command bar, parameter row, confirm dialog, state indicator, gauge, trend or login. *Lift:* about ten house bundles; the three screens above are a starting set.
7. **Example search is unranked.** The top 20 came entirely from one unlicensed repository for `TcHmiLinearGauge`, `TcHmiNumericInput` and `SwitchCase` (18 of 20 for `access-config`). 2,057 of 2,103 NumericInput hits are reference-only. Hits carry no TE2000 version, and snippets cut off before the useful part. The first call took 10 s. *Lift:* rank Beckhoff, licensed and 1.14 first, one hit per repository, longer excerpts.
8. **Schema tools are costly and incomplete.** `te2000_schema_get` repeats 57 inherited attributes on every call (about 41k chars in screen a) and shows no enum members or descriptions in markdown. `te2000_type_get` leaves `$ref`s unresolved, is mostly `propertiesMeta`, and cuts off at 12,000 chars. `te2000_schema_search "WriteToSymbol"` returns 0 hits. *Lift:* a compact printer that strips metadata, inlines refs two levels deep and shows enums; default `include_inherited=false`.
9. **Project-level files are out of reach.** `register_in_project` writes `.hmiproj` entries plus `languages`, `dependencyFiles` and `themes`. It does not write `content[]`, `userControls[]`, `views[]`, `symbols.internal`, `userFunctions`, `startupView` or `loginPage`. Every Beckhoff sample project lists all its contents and user controls there. *Lift:* add those entries the way `add_language` does.
10. **Package coverage and version drift are silent at write time.** *Lift:* have `te2000_apply_bundle` warn about packages in `packages.config` that are not ingested or differ in version.
11. **The logic layer is thin.** Code-behind is handlers only, with a bracket check. *Lift:* a module prelude field, a `functions` section, and `node --check` when Node is present.
12. **Nothing carries across sessions.** Bundles are saved to the data folder, but the path appears only in JSON output and no tool lists or reads them. Lessons never appear in plan findings. The server sets no MCP `instructions`, and `rules.md` is only a resource. *Lift:* bundle list/get tools, attach promoted lessons to plans, pass the workflow as `instructions`.

## Design-guidance gaps

`ugly2.py` builds a page with:
- a blinking alarm-red header;
- a title sized in % and a status line with a bound font size;
- a red Start button labelled "STOP?" with no confirmation or enable condition;
- the real Stop as a 16 px image wired in code-behind, 0 px from Start;
- "Delete all recipes" translated exactly onto Start;
- the weight value near-white on a near-white plate;
- 14 px grid rows and a 10 px editable slider;
- colour-only 12 px lamps.

Default call, as `rules.md` instructs:
```
**Design check, profile 'balanced': 1 file(s), 0 warning(s), 2 info**
Coverage: touch size checked on 2 of 2 operable controls; contrast on 2 texts (0 more have a theme-defined background); 1 font sizes; bounds on 12 controls. …
Nothing at this level.
```
Strict, with page and panel size, at INFO level:
```
WARN [RESERVED] ugl_Header: background-color is a fixed alarm red …
WARN [CONTRAST] ugl_Title: text contrast is 6.08:1; the minimum is 7:1
WARN [RESERVED] ugl_Start: background-color is a fixed alarm red …
```
Nothing else was reported in either run.

Why it passes:
- **Operable controls:** the list omits editable gauges, grids, tab navigation and pickers, and anything wired in code-behind.
- **Geometry:** `transform` is ignored.
- **Font size:** sizes in % or bound are skipped.
- **Contrast:** only `text-color` against ancestor backgrounds is compared. A separate probe with theme-default text on the dark house page, and a `value-color` equal to its background, got "contrast on 0 texts", 0 findings.
- **Reporting:** the default level hides INFO, and RESERVED is INFO in the default profile.
- **No rules at all for:** density, alignment or spacing, palette conformance (`house.json` is never read by the checker), colour-only state, command adjacency or confirmation, number format and units, blinking.

Positive guidance amounts to one dark palette, a shadowed card and a KPI tile. `rules.md` contains no design rule: nothing on display hierarchy, alarm priorities or analogue indicators.

## Product bugs met on the way

### F1 — Broken trigger actions and references are written with zero findings   [HIGH]
- Where: `te2000/schema.py:421` (`check_trigger_list`), `te2000/engine.py:320-332` (TARGET covers two attributes only)
- Scenario: a Stop button whose `WriteToSymbol` lacks `symbolExpression`, or a `ControlApiFunction` naming a missing control, goes through `write=true`. The button does nothing on the machine.
- Evidence: REPRODUCED, `neg.py` cases 1, 2, 3, 6, 12 → `0 problem(s), 0 error(s), 0 warning(s)`.
- Fix: the REF pass from limit 1.

### F2 — The second overwrite destroys the only backup of a hand-edited page   [HIGH]
- Where: `te2000/engine.py:573`
- Scenario: the owner edits `Overview.content` in the Designer; the agent re-applies twice with `overwrite=true`.
- Evidence: REPRODUCED: `bak has hand edit before 2nd iteration: True` / `after 2nd iteration: False`.
- Fix: timestamped backups, or never overwrite an existing `.bak`.

### F3 — `recipe-select-page` with `id_prefix` keeps a stale control id   [MEDIUM]
- Where: `te2000/spec.py:164-190` (`prefix_ids` rewrites `%ctrl%` and `Id.onEvent` only)
- Scenario: `te2000_pattern_get name=recipe-select-page id_prefix=rc2` yields `"control": "TcHmiPopup_2"` while the popup is now `rc2_TcHmiPopup_2`. The create button opens nothing. The popup's `UserControls/UserGuidanceRecipe.usercontrol` is not in the pattern or its `needs`.
- Evidence: REPRODUCED: the plan shows only two LOC warnings. The pattern lists it under "check by hand", which the plan does not repeat.
- Fix: rewrite `control` in `ControlApiFunction` objects; add the user control to the pattern.

### F4 — `te2000_type_get` silently cuts schemas at 12,000 characters   [MEDIUM]
- Where: `server.py:191`
- Scenario: five types exceed it. `Trigger` (21,235) loses its `expression`, `actionList` and its own `event`/`actions`; Datagrid `ColumnDefinitionList` (21,044) loses the SimpleColumn shape.
- Evidence: REPRODUCED: output ends mid-object, 12,130 chars, no notice.
- Fix: strip `propertiesMeta` before printing and state any truncation.

### F5 — The plan's symbol list is incomplete, contrary to the README   [MEDIUM]
- Where: `server.py:473`, `te2000/manifest.py`
- Scenario: trend chart `symbol` strings are not listed; `%s%%/s%` is listed as an empty symbol.
- Evidence: REPRODUCED: the alarms plan prints no symbols line; `neg.py` case 14 lists `` ``.
- Fix: collect keys typed `historizedSymbol`; reject empty expressions.

### F6 — Registration skips tchmiconfig `content` / `userControls` / `views`   [MEDIUM]
- Where: `te2000/formats.py:571-600`, `te2000/engine.py` (`_plan_formats`)
- Scenario: after registration the config has `"content": []` while the `.hmiproj` lists three pages.
- Evidence: READ-ONLY: every Beckhoff sample project lists every content and user control there.
- Fix: add entries in the Designer's form.

### F7 — INFO findings are counted but never shown; PREFIX ignores `unprefixed_ids`   [LOW]
- Where: `server.py:451`, `te2000/build.py:228`
- Evidence: REPRODUCED: "1 info" is visible only in JSON, as `MainRegion: id lacks the page prefix 'dsk_'`, although `MainRegion` is in `house.json` `unprefixed_ids`.
- Fix: print INFO lines; pass the list to `lint_page`.

### F8 — `region-with-slides` does not do what it says   [LOW]
- Where: `te2000/data/patterns.json:125-139`
- Evidence: READ-ONLY: the buttons have no trigger; the switching is in `CodeBehindSwipe.ts`, which is neither included nor named.
- Fix: reword it, or ship a real navigation pattern.

### F9 — `te2000_schema_get` gives the wrong storage for `filter` attributes   [LOW]
- Where: `server.py:141`
- Evidence: REPRODUCED: `eventFilter` shows "attribute text"; the Beckhoff pattern stores `"data-tchmi-filter": []` as a block.
- Fix: say "unknown type" instead.

### F10 — Code-behind imports `Symbol` whenever the body contains `Symbol.`   [LOW]
- Where: `te2000/formats.py:243`
- Evidence: REPRODUCED: a body using `TcHmi.Symbol.writeEx` produced `import { EventProvider, Symbol } …`. A body using `Symbol.iterator` would get the JS global shadowed.
- Fix: match only names not preceded by `.`.

### F11 — Design check on a folder with no pages reads as a pass   [LOW]
- Where: `server.py:715-720`
- Evidence: REPRODUCED: `0 file(s), 0 warning(s) … Nothing at this level.`
- Fix: report "no page files found".

## Weakest two / Not covered

**Weakest two**
- F6: the Designer may regenerate those tchmiconfig lists on load or build. I could not test that.
- F10: I do not know whether the framework module exports `Symbol` or how the TypeScript build treats the unused import. Only the shadowing case is certain.

**Not covered**
- TF1800 tools, the `controls` (framework-control) section, `te2000_pattern_save`, and the lesson promote flow.
- Real MCP transport sizes and timings on Windows.
- Anything needing BaseTemplate ingested: the package is not on this machine, so the header and navigation verdict holds for the reference schema only.
- Meaningful configuration of the remaining 43 controls beyond a minimal build.