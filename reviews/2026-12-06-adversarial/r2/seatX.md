## 1. Kill shots on findings

- **B-F1: downgrade to MEDIUM.** Across all 66 Beckhoff sample pages and 2,467 corpus pages, 0 script blocks contain `<!--` (scratch `count.py`). The trigger needs `<!--` and `<script` in the same JSON string. An agent only produces that by copying a hostile example. The damage is a missing control, and the operator sees that at the first commissioning screen; it is not silent. Nobody has run it in TcHmi's own loader.
- **B-F5: downgrade to MEDIUM.** `code_behind[].body` is already arbitrary JavaScript written into the same file. Anyone who controls the bundle can write live code without the description trick. The "runnable index.js in any folder" variant also needs `overwrite=true` and a non-HMI `project_root`. A plain `body` does the same there, so the description path adds only concealment. Concealment is worth fixing, but it is not a new way to execute code.
- **D-F3 (a): downgrade to MEDIUM**, for the same reason as B-F5. The name collisions in (b) stay MEDIUM.
- **C-F1: downgrade to MEDIUM.** It needs the agent to write a mixed or mis-cased marker on a typed attribute. In real files that happens 1 time in 138,428 bound values (`bind.py`; the one case is a `data-tchmi-text`, which takes any text anyway). It is a check that passes when it should fail, which is the brief's definition of MEDIUM. It does not corrupt anything.
- **B-F7: downgrade to LOW.** The deepest real nesting is 8 levels in the corpus and 6 in the samples, against 1,100 in the attack file. The failure is a loud error with no data harmed, and it needs a hand-crafted file.
- **A-F7 / D-F4: downgrade to LOW.** From memory: the owner keeps his projects in git on GitHub. Git never sets the read-only bit, and Visual Studio does not hold its JSON files open. That leaves a passing antivirus scan or the "no anchor" path. The code path is real, but in this owner's setup it is unlikely.
- **B-F12, the existence-oracle part: KILL.** The agent driving this server already has Read and Bash on the same PC, so a yes/no answer about whether a path exists tells it nothing new. Only the `destructiveHint` half survives, and D-F14 already covers it.
- **E-F3 = C-F6: one finding, and it is two packaged patterns.** I ran every pattern with `id_prefix`. Both `recipe-select-page` and `event-grid-with-details` keep a stale `TcHmiPopup_n` in `control`, and both plan `ok`. The only hint is a "check by hand" line. I leave the severity at MEDIUM, but it should be counted once and ranked higher than either seat placed it.
- **E-F6: the one unverified claim the corpus can test.** In all 94 corpus projects that have `.content` pages, every page in the `.hmiproj` is also in `tchmiconfig.json` `content[]`: 0 mismatches. Whether or not the Designer regenerates the list, a page registered by this engine ends up in a state that no Designer-saved project is in. I leave it at MEDIUM; it is not overstated.

## 2. Bad fixes

1. **A-F1 / B-F3 (escaping): the fix misses MSBuild's `%XX` escaping.** The Designer writes `(`, `)` and `@` as `%28`, `%29`, `%40` in `Include` (16 of 194 corpus `.hmiproj` files, e.g. `Numpad %28plusminus%29 - indirect.keyboard.json`). `html.unescape` does not decode those. I reproduced it (`pct.py`): the Designer lists `Pages %28old%29\Dose.content`, the bundle uses `dir="Pages (old)"`, the plan reports it as `missing`, and apply adds a second item for the same file:
   ```
   <Content Include="Pages %28old%29\Dose.content" />
   <Content Include="Pages (old)\Dose.content">
   ```
   **Better fix:** when reading, apply `html.unescape` and then decode `%[0-9A-Fa-f]{2}`. When writing, escape `% $ @ ; ' ( )` the way MSBuild does, then XML-escape.
2. **A-F5's "or parse with ElementTree": it must locate, never write.** All 194 corpus `.hmiproj` files contain comments (`<!-- Any CPU -->`, `<!-- TypeScript START/END -->`). `ET.tostring` drops comments and the BOM and rewrites the MSBuild namespace as `ns0:`. **Better fix:** use comment-blanking or ET only to find the anchor offset, then splice text as today.
3. **Backups (A-F2 / B-F4 / D-F1), "write X.bak only if absent / keep the first": this breaks the rollback.** `apply` rolls back with `os.replace(backup, target)`. If the `.bak` from run 1 is kept and run 3 fails, the rollback restores run 1's original. That throws away run 2's accepted result and any Designer edits made since. **Better fix:** each run writes its own backup set and rolls back from it, and a separate first-time `.orig` is kept and never touched. Put the backups under `<data>/backups/<UTC stamp>/<rel path>`, not beside the pages, so they are not committed to git or listed in the project.
4. **C-F1's FULL rule "in build and lint": it must not reach trigger JSON.** Applied to every JSON string, it puts BIND errors on 11 of the 66 Beckhoff sample pages (17 %) and 291 corpus pages. The causes are Beckhoff's canonical event `%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onPressed` (38 in the samples), `functionExpression` values like `!%i%bRefresh%/i%`, and `sourceLines` JavaScript. **Better fix:** whole-value only for attribute text and typed (non-trigger) values, where the count is 1 attribute and 1 JSON value in the whole corpus.
5. **E limit 1 (REF pass): per-page ids give false errors.** Of the samples' 162 `%ctrl%` references, 20 point to an id on another page of the same project (2 files). In the corpus it is 1,459. With project-wide ids it is 0 in the samples and 166 in 36 corpus files, which are genuinely dangling. **Better fix:** check against `_project_ids(root)` plus the bundle's own ids. `engine.plan` already computes them.
6. **B-F6 "list every JavaScript action / `http` string as a finding": too noisy at WARN.** 4 of 66 Beckhoff sample pages (the UserGuidance popups) and 143 corpus pages contain JavaScript actions, so it would flag Beckhoff's own patterns. **Better fix:** WARN only for non-built-in sources, and only for `writeSymbol` / `fetch` / `eval` / `XMLHttpRequest`. Keep the "third-party text" prefix line.
7. **D-F2 "ingest events from the framework Description.json": not enough on its own.** `ingest` keeps only files that pass `_is_control_description` (they need `attributes`). With two framework versions on the PC, it is undefined which list wins (see section 4, N2). The ingest needs a framework branch that takes the newest version only.

## 3. Attack the consensus

1. **"A clean plan means little": the direction is right, and the new rules are safe on real data.** I ran the proposed rules over all real files (`count.py`):
   - **Required trigger keys (C-F3):** 0 violations in 71,677 corpus actions and 125 sample actions.
   - **Zero-key-overlap on every object type (D-F6):** 0 new failures in 32,625 checked JSON blocks.
   - **Integer types (C-F10):** 1 hit in 77,760 literals (`zindex=-99` on a UDINT).
   - **Whole-value bindings in attributes (C-F1):** 1 hit.

   These can be ERRORs from day one. Only the scoping traps in section 2 (items 4–6) would make users switch checks off.
2. **The priority order puts the safety net ahead of the things that cut.** Four seats lead with backups. But a backup only matters after something has broken the project, and the things that break it are the `&` / `%28` in `.hmiproj` (it stops parsing), `languages` path rewrites, and a second project's `tchmiconfig.json` being edited. All of those are cheap, local fixes. The backup fix is the only one that needs design work (section 2, item 3). Do the cheap corruption fixes first, then the backups, properly.
3. **"Design checker thin" should not be ranked beside corruption.** On Beckhoff's samples the balanced profile warns on 4 of 66 pages and strict on 12. Tightening it costs little, but no design finding can damage a project or a machine. It belongs below every engine finding.
4. **The consensus treats "rebuild check: identical" as proof. For user controls it is not.** It compares the markup only. Section 4, N1, shows a packaged pattern that rebuilds as "identical" while its parameter file comes out different. Several seats' fixes ("use example_get to edit existing pages", E limit 4) rely on this check.
5. **"Raise BundleError when `pf[0].parent != root`" (B-F2) is right and should be the single fix for A-F4 and B-F2.** Do not also add A-F4's "also resolve `files[].dir` against `pf[0].parent`". Two ways of resolving keeps the ambiguity alive. One rule, "project_root is the folder of exactly one `.hmiproj`", closes both.

## 4. What every seat missed

### N1 — Copying a user control drops `allowSymbolExpressionsInObject`, `visible:false` and `virtualRights`, and the rebuild check still says "identical"   [MEDIUM]
- **Where:**
  - `te2000/usercontrol.py:102` (`normalise` hard-codes `"allowSymbolExpressionsInObject": False` and `"visible": True`)
  - `:124` (`companion_text` always writes `"virtualRights": []`)
  - `:158-189` (`to_spec_parameters` cannot carry these values: `PARAM_KEYS` has no field for them)
  - `spec.rebuild_check` compares the markup only.
- **Scenario:** the packaged pattern `user-control-cylinder` (Beckhoff `UcCylinder`) has one parameter, `FunctionData`, of type `UcCylinderStruct`. Its `Symbols.ButtonLeft.Symbol` members are meant to hold symbol expressions, and Beckhoff sets `allowSymbolExpressionsInObject: true` on it. Through `te2000_pattern_get` and then apply, the parameter is written as `False`. A host page that sets `Symbol: "%s%PLC1.MAIN.bLeft%/s%"` inside the object is then, going by the flag's documented meaning, no longer resolved: the cylinder buttons bind nothing. The output shows `rebuild: identical`, 0 losses and plan `ok`. Corpus round trip: 14 parameters flipped True→False, 15 hidden parameters made visible, and 3 files lose their `virtualRights` (access rights). None of this is reported.
- **Evidence:** REPRODUCED (`cyl.py`, `uc.py`):
  ```
  losses: [creator-viewport-width/height only]   ok True
  written allowSymbolExpressionsInObject: [('data-tchmi-functiondata', False)]   (original: True)
  ```
  The effect on the runtime binding is inferred from the flag's documented meaning and was not run in TcHmi.
- **Fix:** carry `allow_symbol_expressions_in_object`, `visible` and `virtual_rights` through `to_spec_parameters` and `normalise`. Default the flag to `db.is_complex(type)` for new parameters, as C-F14 shows Beckhoff does. Include the `.usercontrol.json` in `rebuild_check`.

### N2 — Schema ingest mixes package versions: controls come from the newest, value types from whichever folder sorts first; re-ingesting replaces everything   [MEDIUM]
- **Where:** `te2000/schema.py:91-93` (controls: newest version wins), `:115-116` (`types.setdefault`: the first path in sorted order wins), `:125` (the index is overwritten, not merged).
- **Scenario:** the engineering PC's package folder holds Controls 14.4.64 and 14.9.11 side by side, which is normal after one update (seat E's project uses 14.9.11 against an ingested 14.4.64). TcHmiButton and the other controls come from 14.9.11, but `ChartLineStyle` and every other type keep the 14.4.64 definition. A value that is valid in 14.9 is reported as an ERROR; one that was removed passes. In a NuGet cache layout, `14.10.x` sorts before `14.4.x`, so the outcome depends on string order. Separately, running `schema-ingest <BaseTemplate folder>` to add the header and navigation controls seat E needed wipes the 71 controls already ingested.
- **Evidence:** REPRODUCED (`mix.py`; one enum member added in the 14.9.11 copy):
  ```
  changed type: TcHmi.Controls.Beckhoff.ChartLineStyle | in newer package: True
  index enum for it: ['Dashed', 'Dotted', 'Solid']
  control version used: 14.9.11.0
  ```
- **Fix:** group the files by (package, version), take the newest version of each package whole (controls and types from the same folder), and list the skipped versions. Add a `--merge` option, or state in the CLI help and `schema-status` that one ingest replaces the whole index.

### N3 — `registered_files` does not decode MSBuild `%XX`, so a page the Designer listed is registered a second time   [MEDIUM]
- **Where:** `te2000/project.py:97`; `engine.py:271-276` accepts `(`, `)` and `@` in `dir`.
- **Scenario:** the Designer writes `Pages %28old%29\Dose.content`, and 16 of 194 real projects contain such escapes. A bundle with `dir="Pages (old)"`, `overwrite`, `register` plans the page as `missing` and adds `<Content Include="Pages (old)\Dose.content">` beside the existing item. The project now has two items for one file.
- **Evidence:** REPRODUCED (`pct.py`; output in section 2, item 1).
- **Fix:** decode `%XX` (after `html.unescape`) when reading, and escape the same way when writing.

### N4 — Hand-edited override files with a UTF-8 BOM stop lint, build and apply, and the error does not name the file   [LOW]
- **Where:** `common/fsio.py:30` (`read_json` reads with `utf-8`, not `utf-8-sig`). It is called through `registry.load_house` (`server.py:242`, `:325`, `:436`), `design.load_profile`, `patterns.user()` and `lessons._user()`.
- **Scenario:** the owner edits `te2000.house.user.json`, which `house.json` tells him to do. From memory: he works in Windows PowerShell, and its 5.1 `Set-Content -Encoding UTF8` writes a BOM. After that, `te2000_lint_files`, `te2000_build_page` and `te2000_apply_bundle` all fail with `Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1`, with no path. A damaged `te2000.patterns.user.json` likewise breaks `pattern_list` / `pattern_get` for the built-in patterns, and `pattern_save` cannot repair it.
- **Evidence:** REPRODUCED (`bom.py`): `lint raised ToolError Unexpected UTF-8 BOM ...`
- **Fix:** read with `utf-8-sig`, put the file path in the error, and in `user()` / `load_house()` skip an unreadable overlay with a warning instead of failing.

**Pattern content check (requested):** all 14 packaged patterns, with and without `id_prefix` (28 plans in a throw-away copy of a Beckhoff project, real schema), plan `ok` with 0 problems and 0 errors (`pat.py`). None fails. What the clean plan hides is listed under C-F6 (two stale popup ids), N1 (`user-control-cylinder`), and the popup targets of `event-grid-with-details` and `recipe-select-page`: `UserControls/UserGuidance*.usercontrol` is not in the project and produces no finding. I also checked these and found nothing: licence classification on 143 corpus licence files, short-name collisions between corpus framework controls and Beckhoff controls (0), and `SKIP_DIRS` hiding real pages (0).

## 5. Ruling: the ten things to fix first

1. **A-F1, B-F3 and N3**: XML and MSBuild escaping and unescaping in `.hmiproj`. A real folder name leaves the project file unloadable or with duplicate items, and the fix is cheap.
2. **B-F2 and A-F4**: require `project_root` to be the folder of exactly one `.hmiproj`. Passing the solution folder is the most likely agent mistake, and it writes into the wrong machine's `tchmiconfig.json` or silently outside the project.
3. **A-F2, B-F4, D-F1 and E-F2**: backups per run, rollback from that run's own copies, plus a first-time `.orig` outside the project. The overwrite-and-iterate loop is the normal agent workflow.
4. **C-F3 and E-F1**: required keys per trigger action, plus a project-wide REF pass. A dead Stop or Write button on a machine; 0 false errors on real files.
5. **D-F7 and A-F10**: check `relative_dir` in `build_page` and require `overwrite` for the companion file. It writes into another project without the overwrite flag now that there is no folder restriction.
6. **A-F3 and B-F8**: confine `languages` paths to the project and to `.localization`. Rare (it needs an odd config), but it silently rewrites any JSON file and the fix is three lines.
7. **A-F5**: blank out comments before both regexes. Every real `.hmiproj` has comments, and this case is reported as success.
8. **C-F6 and E-F3**: rename `control` in `prefix_ids`. It breaks two packaged patterns on the documented `id_prefix` path.
9. **N1 and C-F14**: carry the user-control parameter flags, and add `allowSymbolExpressionsInObject` to generated controls. Bindings are silently dropped in a packaged pattern.
10. **D-F2**: framework events. The error message itself advertises invented events, so dead handlers get written.

Just outside the ten: A-F7/D-F4 (all-or-nothing), A-F6 (duplicate outputs), D-F6 (safe per section 3), B-F9, N2.

**Do not fix:**
- **B-F12 oracle:** it gives the agent nothing it does not already have.
- **D-F14 parameter renaming (`root` vs `project_root`):** it breaks the te2000-hmi-builder skill and the agent's existing calls, and causes no damage today. Fix the false texts only.
- **C-F9 (JSON in attribute text):** no runtime evidence; leave it until it fails in a Designer.
- **B-F13 and B-F14:** verify on the Windows PC first. Changing the launcher blind risks breaking the one path that works today.
- **B-F6 "flag all active content":** do not build it as proposed (section 2, item 6).
- **E's capability-matrix items (preview, recipe types, `.partial`):** these are features, not defects, and should not compete with this list.

Scripts are in `/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatX` (`pat.py`, `pat2.py`, `pat3.py`, `count.py`, `bind.py`, `refs.py`, `uc.py`, `cyl.py`, `mix.py`, `pct.py`, `bom.py`, `des.py`, `lic.py`, `ing.py`). Nothing was written under the repository or `/home/claude/visu-data`. The two owner facts above (git on GitHub, Windows PowerShell 5.1) come from stored memory, not the repository.