## 1. Kill shots on findings

1. **A-F4: UPGRADE to HIGH.** The solution folder is where an agent session normally starts, and `<Solution>/<HmiProject>/X.hmiproj` is the TcXaeShell layout. The agent passes its working folder, the page lands beside the project, the plan says ok, and the HMI never gets the page. It is the same root cause as B-F2 and needs no hostile input. In the corpus, 49 of 194 project files sit in a parent folder that holds more than one HMI project, so B-F2's wrong-project case is common too.
2. **C-F3: UPGRADE to HIGH (same level as E-F1).** The agent writes raw action JSON from memory, so `"symbol"` instead of `"symbolExpression"` is a normal slip, and a Stop or Start button that writes nothing passes clean. The proposed required-key rule is safe as an ERROR: 0 violations in 56,633 real WriteToSymbol, 662 Function and 76 ControlApiFunction actions (samples plus corpus, `m2.py`). The Condition rule is the exception, see section 2.
3. **B-F13: UPGRADE to MEDIUM.** From stored memory (`/topics/engineering-pc.md`): the owner's `python` is `C:\easytime\Python` and `python -m venv` fails there. So `pip --target` plus a path insert is his only route, not a fallback. `run-tests.ps1` uses the same mechanism in `.deps` mode (`PYTHONPATH = src;.deps`, no `.pth` processing). The SDK installed here (2.3.0) requires `pywin32>=311` on win32 and imports `pywintypes, win32api, win32con, win32job` unconditionally. Not run on Windows; the first plugin start decides it.
4. **A-F5: DOWNGRADE to LOW.** All 207 real project files (194 corpus, 13 samples) contain comments, and none wraps a `<Content Include` (`m1.py`). The comments are the Designer's header blocks. It needs a hand edit nobody in the corpus made.
5. **B-F7: DOWNGRADE to LOW.** The deepest real page nests 8 controls (corpus, 2,467 pages) and 6 in the samples. 1,100 levels is a crafted file, and the result is a failed tool call, not a damaged project.
6. **B-F1: DOWNGRADE to MEDIUM on likelihood.** It needs `<!--` and `<script` inside one JSON string with no `-->` between them. Of 32,625 typed script blocks in real pages, none holds `<!--`; the only three hits are one already-broken file with unclosed tags. Keep the one-line escape, but it is not a top-five item.
7. **B-F5 and D-F3 scenario (a): DOWNGRADE to MEDIUM.** A `description` is written by the same agent that writes `body`, which is free JavaScript by design. Whoever can steer one can steer the other. In normal use an LLM does not put `*/` or a bare CR in a description. D-F3 scenario (b), attribute `Id` and function `destroy`, is the real defect and stays MEDIUM.
8. **C-F1: DOWNGRADE to MEDIUM.** The outcome is visible on first load: a literal `Level: %s%…%/s% mm` on the screen, or a control at its default. One of 30,178 real bound attribute values is partial. It is a wrong result the user will notice, not a silent one.
9. **E-F6: DOWNGRADE to LOW.** The entries hold only load options, all false in the samples: `{"url":…, "preload":false, "keepAlive":false, "loadSync":false, "preloadBindings":false}`. In the corpus 86 projects list every content file and 8 list only some of them. Whether an unlisted page loads was not tested in the Designer.
10. **A-F3: DOWNGRADE to MEDIUM (B-F8's rating).** It needs a hostile or hand-edited `languages` entry. 0 of 449 real entries (40 samples, 409 corpus) leave the project or lack `.localization`. The containment fix is still right and cannot hurt a real project.
11. **D-F7 path part: DOWNGRADE to LOW (A-F10's rating).** With no folder restriction, `project_root` itself may be any folder. `relative_dir="../x"` reaches nothing that `project_root=<parent>` does not. The companion file replaced without `overwrite` is the part worth fixing.
12. **D-F5 (facts row 27): now reproduced by a second seat.** `f_noschema.py`, empty data folder, page with a misspelt type, attribute and enum value: `1 file(s), 2 ids: 0 error(s), 0 warning(s), 1 info / Nothing at this level.` Severity stays MEDIUM. D-F9 makes this the default state for a plugin-only install.

## 2. Bad fixes

1. **A-F1 and B-F3 (escaping).** `html.unescape` covers only half of what the Designer writes. It also MSBuild-escapes: the corpus has 22 entries such as `Imports\Images\mobileAP %284%29.svg`, `JS\sweetalert2%4011.js` and `pngwave%2520%284%29.png`. B-F3's "reject `;`, `%`, `$`, `@` in dir" goes the wrong way, because those characters are legal and the Designer encodes them.
   - Reproduced (`f_msb.py`): existing entry `Pages %28old%29\Alarm.content`, bundle with `dir "Pages (old)"`. The plan reports it as not listed, and after register the file holds both `Include="Pages %28old%29\Alarm.content"` and `Include="Pages (old)\Alarm.content"`.
   - Better: one pair of helpers. On write, MSBuild-escape (`% ; $ @ ( ) ' * ?` to `%XX`) and then XML-escape. In `registered_files`, XML-unescape and then percent-decode. Check with `ET.fromstring` before writing.
2. **B-F2 and A-F4 contradict each other.** B-F2 says raise when `len(pf) > 1 or pf[0].parent != root`. A-F4 says resolve `dir` against `pf[0].parent` when the project is below root. Also, 3 of 194 real projects have another project file below their own folder, and B-F2's rule refuses those for good.
   - Better: a project file directly in `root` wins, and deeper ones are ignored with a note. If none is in root and exactly one is below, re-root everything on it and print "project folder: …" as the first plan line. If several are below, raise and list them.
3. **D-F1, E-F2 and A-F2's first option ("never overwrite an existing `.bak`").** Run 1 saves v0. The owner edits the page in the Designer (v1). Run 2 finds a `.bak`, keeps v0 and replaces v1 with no copy. It is the same loss moved one step.
   - Timestamped names (B-F4) fix that, but they put one file per replaced file per run inside the HMI project, and the rollback still uses up a backup with `os.replace`.
   - Better: one folder per run outside the project (`<data>/backups/<project>/<UTC stamp>/<relative path>` plus a manifest of what was replaced or created). Rollback copies instead of moving. Add a restore command.
4. **C-F1 ("report any other `%marker%` text as BIND ERROR, in build and lint").** Inside trigger blocks Beckhoff embeds markers in larger expressions: 58 of 411 binding strings in the 66 sample pages, and 1,452 in the corpus. Example from `UcCylinder.usercontrol`: `'{"color":"'+%pp%FunctionData::…%/pp%+'"}'`.
   - Apply the whole-value rule to attribute text and to typed non-trigger values only. There it costs 0 false errors in the samples and 1 in the corpus.
5. **E-F1, E's limit 1 and C-F6 (reference pass).** Checked against the page being built, it would flag Beckhoff's own files: 20 of 65 `%ctrl%` references in the samples point to a control in another file, and 16 of 74 ControlApiFunction `control` ids in the corpus do. Against the whole project the samples have 0 misses, and the corpus has 290 of 54,646.
   - Resolve against project ids plus bundle ids, and report as WARN. An agent blocked by a false ERROR writes the file with its own file tool, which skips every check.
6. **C-F3 (Condition needs a `parts` list, as ERROR).** 518 real Condition actions in 32 corpus files use the older shape `expressions` / `true` / `false`. Make it an ERROR in the builder (new 1.14 output) and a WARN in lint, or accept both shapes. The existing `check_trigger_list` also does not walk the older `true` / `false` branches.
7. **C-F5 ("treat a bound value as unknown").** If unknown means skipped, the Start/Delete pair with bound visibility still passes. Counting bound visibility as visible flags that pair (`m5.py`: `as shipped: []`, patched: `['OVERLAP']`) and adds no warning on any of the 2,533 real pages (`m4.py`). Use `return attrs.get("data-tchmi-visibility") in ("Collapsed", "Hidden")` and nothing else.
8. **B-F1's lint half (ERROR for HtmlHost `html` containing `<!--`).** HtmlHost content is ordinary markup where a comment is harmless, and 6 real pages have one. Restrict the rule to script blocks. The escape in `_emit_script` is the actual fix.

## 3. Attack the consensus

1. **Backups: the agreed direction keeps the safety net inside the thing it protects.** Every proposal leaves `.bak` files in the project tree and leaves the rollback consuming them. Section 2 item 3 shows "keep the first" loses hand edits. Backups belong in a per-run folder outside the project, with a restore command.
2. **Escaping: the consensus fixes XML and misses the encoding the Designer actually uses.** See section 2 item 1. After the agreed fix, any existing file in a folder with `(`, `)`, `@` or `%` still gets a duplicate entry on every registering run.
3. **"Plan ok means little": the fix must be calibrated on Designer files or it will be switched off.** Measured on real pages:
   - Safe as ERROR: object with no known key (D-F6), 0 hits in 32,625 real blocks (`m3.py`); required keys for WriteToSymbol, Function and ControlApiFunction, 0 hits.
   - Not safe as ERROR: same-page reference check (31 % of Beckhoff's own `%ctrl%` references), whole-value rule inside triggers (58 of 411), Condition shape (518 older ones).
   - Rule for every new check: run it over the 66 samples first. Any hit there means WARN.
4. **"Design checker thin": precision is the problem before coverage.** As shipped, `balanced` gives 24 warnings on 13 of Beckhoff's 66 sample pages (22 are TOUCH) and 4,204 on the corpus (3,191 are TOUCH, 76 %). E's deliberately bad page gets 0. Showing INFO by default adds 1,185 lines on the corpus. Adding rules and widening the operable list before TOUCH is calibrated makes the owner ignore the tool. First fix the two rules that are cheap and exact (C-F5 as in section 2 item 7, and D-F5-style "nothing was checked" headlines). Then add command-adjacency.
5. **Priority order: four seats put HIGH on hostile-input cases while the normal-use failures sit at MEDIUM.** B-F1, B-F5, D-F3 and A-F3 need text an attacker planted. A-F4/B-F2 (wrong folder or project), C-F3/E-F1 (dead buttons), A-F6 (one output overwrites another) and D-F5 (lint says clean with no schema) happen with an honest agent on the first day. Fix those first.

## 4. What every seat missed

### Y-F1 — Scene3d has no back-off: a slow picture with changing PLC values takes about 95 % of the browser's main thread, and STL files are parsed on that thread with no byte limit   [MEDIUM]
- Where: `controls/Scene3d/core/scheduler.js:44-46` (`shouldRender`), `:55-75` (only three resolution steps); `core/stl.js:17, 106-121` (ASCII path has no size check before building one string); `adapter/threeRenderer.js:104-110` (`arrayBuffer()` then `parseStl`, before checking the scene is still current).
- Scenario: a scene with a few STL parts on a panel without a graphics chip (target from stored memory: CX9240 or a 2-core CX8000). A picture takes 300 ms. A bound level value changes every cycle, so every frame is dirty. `lastRender` is the frame's start time, so the next frame draws at once. Resolution drops to 0.5 and stays there; triangle count does not shrink. Every other control on the page, Stop button included, answers late. Loading is worse: a 77 MB ASCII STL blocks the thread for the whole parse.
- Evidence: REPRODUCED (`s1.mjs`, Node 22, server processor):
  ```
  2 after 60 s: pictures 190 quality 0.5 share of main thread spent drawing 0.95 interval 33.3
  3a binary 400000 triangles: ms 93 bytes in 20000084 bytes out 28800000
  3b ascii 400000 triangles: MB in 77 ms 1234 rss +MB 202
  3c refused after ms 1100 the STL file has more than 400000 triangles
  ```
  A 1.2 GHz Cortex-A53 will be many times slower (not measured). Scene limit is 500 parts with no total triangle budget (`scene.js:32`).
- Fix: at the lowest quality step, when the average still exceeds the interval, set `minInterval = max(minInterval, 2 * avg)` so at least half the thread stays free, and raise `onSceneError` once. Refuse an STL response above a byte limit before reading it (Content-Length, then `byteLength`). Add a scene-wide triangle budget.

### Y-F2 — A touch that is still down when the page is switched leaves a pointer in the controller for good: parts can no longer be pressed and one finger zooms instead of turning   [MEDIUM]
- Where: `controls/Scene3d/Scene3d.js:117-128` (`__detach` removes the listeners and tells the controller nothing); `core/controller.js:147-155, 181-193` (`pointers` is cleared only by `setInteractive(false)`).
- Scenario: the operator has a finger on the 3D view when the PLC or an alarm changes the content. `pointerup` never arrives. After the view comes back, every new touch has a new pointer id, the map holds two, `pointerUp` never sees size 0, and `.onPartPressed` never fires again until the control is destroyed. A valve that is opened by pressing its part is dead with no error.
- Evidence: REPRODUCED (`s1.mjs`, `Controller` with `NullRenderer`):
  ```
  1a tap before: [ 'valve' ]
  1b taps after a detach in mid-touch: [ 'valve' ] pointers held: 1
  ```
  A one-finger drag then goes through the two-pointer branch (pinch). Not reproduced in a browser; `controller.test.js` has no detach case.
  READ-ONLY, same class: no `webglcontextlost` / `webglcontextrestored` handling outside three.js (grep: none). three.js restores its state but nobody calls `scheduler.request()`, so a static scene should stay blank until a value changes. My headless Chrome attempt did not give a usable result.
- Fix: in `__detach` call a new `controller.cancelPointers()`; also listen for `lostpointercapture`. On `webglcontextrestored` call `scheduler.request()`.

### Y-F3 — `tf1800-probe --save` stores a wrong member as PROBE, the level that makes it writable, from a file that is plainly not a probe file   [MEDIUM]
- Where: `tf1800/members.py:361-383` (`learn`), `:346-358` (`match_probe`); `cli.py:238-245`; `server.py:888-899` (`_probe_element`).
- Scenario: the sheet says Height = 144. The element read has width 144 (the sheet was typed into another element, or two fields were swapped). One of 25 typed values is "found", and `--save` stores it. `learn` copies the path from the packaged map without comparing it, so a DICTIONARY guess becomes PROBE and `writable()` turns true. The CLI, the only place that stores, does not show what the map held before; the MCP tool does. A sheet can be pointed at an element of another type with `--identifier`. A second probe silently replaces the first.
- Evidence: REPRODUCED (`t5.py`, `t8.py`; a real corpus file, `PH_TaskInfo.TcVIS`, element `GenElemInst_118`):
  ```
  [2/3] matching 25 typed values in GenElemInst_118 (VisuFbElemSimple) ...
        found     Position > Height -> [2422045748]
  [3/3] DONE: 1 member id(s) stored as PROBE
  {"id": 2422045748, "role": "Position > Height", "evidence": "PROBE", "path": "m_StaticPosition.iWidth"}
  writable before probe (packaged only): False | after: True
  ids now called "Position > Height" [PROBE]: [(2422045748, 'm_StaticPosition.iWidth'), (2134141914, 'm_StaticPosition.iHeight'), (1649127785, 'm_StaticPosition.iX')]
  ```
  Checked and sound: two members holding one typed value give `ambiguous` and nothing is stored. No default value in the corpus collides with a sheet value in more than 1 % of elements (`t2.py`).
- Fix: refuse `--save` unless X, Y, Width and Height are all found and at least half the sheet matched. Refuse when the element type differs from the sheet's. Give each sheet property its expected path and refuse a mismatch with a known path. Refuse a role already stored on another id. Print the "map had" column in the CLI.

### Y-F4 — Hand-edited files in the data folder can switch design rules off without a trace or stop a tool with an error that names no file   [MEDIUM]
- Where: `te2000/design.py:84-92` (`load_profile`, values copied with no type or range check); `server.py:711-712` (only WARN and INFO are counted and shown); `common/fsio.py:27-30` (`read_json` uses `utf-8`, not `utf-8-sig`); same reader in `registry.py:39`, `members.py:252`, `lessons.py:40`, `patterns.py:50`.
- Scenario: `te2000.design.user.json` with `{"strict":{"overlap":"warn"}}` (lower case) or `"ERROR"` (meant as stricter). The finding gets a level nothing counts or shows, so the overlap rule is off and the headline still reads "profile 'strict'". The same file saved by Notepad or PowerShell 5.1 with a BOM stops every design check. A BOM in `te2000.house.user.json` stops build and apply the same way, by reading.
- Evidence: REPRODUCED (`t3.py`, page with a 16 px button on top of another):
  ```
  no override file            -> 3 warning(s)  ... [OVERLAP] b1: overlaps b2 by 14 x 14 px
  {"strict":{"overlap":"warn"}}   -> 2 warning(s)      (OVERLAP gone)
  {"strict":{"overlap":"ERROR"}}  -> 2 warning(s)      (OVERLAP gone)
  {"strict":{"touch_min_px":"48px"}} -> ToolError: could not convert string to float: '48px'
  {"strict":{"font_min_px":null}}    -> TypeError (not caught by _wrap)
  BOM                              -> ToolError: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1
  ```
  The user member map behaves the same (`t5.py`): `"id": null` gives an uncaught TypeError, a top-level list an AttributeError, and all TF1800 tools stop.
- Fix: read with `utf-8-sig` and put the file path in every error. In `load_profile` accept only `WARN`, `INFO` or null for level keys and numbers in range for the rest, and reject anything else by name. Add "(N overrides from te2000.design.user.json)" to the headline.

### Y-F5 — `schema-ingest` mixes package versions: controls come from the newest version, value types from whichever folder sorts first   [MEDIUM]
- Where: `te2000/schema.py:88-90` (controls: newest wins) against `:113-114` (`types.setdefault`, first seen wins); `:120-124` (the index is replaced, not merged).
- Scenario: a Packages folder holding Controls 14.4.64 and 14.9.11, which is normal after a package update. The index takes each control from 14.9.11 and each type definition from 14.4.64. An enum member added in the newer version is refused as invalid, and one removed is accepted. The status lists both packages as if both applied. Separately, running `schema-ingest` on the folder of an own control alone leaves an index with only that control, with no warning.
- Evidence: REPRODUCED (`t7.py`, two synthetic package versions in one folder):
  ```
  control taken from version 14.9.11 attributes ['data-tchmi-mode', 'data-tchmi-blink-rate']
  type Mode enum taken: ['On', 'Off']            # 14.9.11 defines On, Off, Blink
  ```
  The replace behaviour is READ-ONLY (`atomic_write_json(index_path(), index)` with a fresh dict).
- Fix: pick one version per package first (the newest, or the one named in the project's `packages.config`) and read both controls and types only from it. Print which version was used and which was skipped. Warn when the new index has fewer packages than the old one.

Also seen, not counted in the five:
- `run-tests.ps1:100-107`: a mistyped `-Packages` path prints "skipped - pass -Packages" and the run ends `RESULT: PASS`. That is the only place the real-package tests run.
- `run-tests.ps1:124`: `[Math]::Max` returns 0 when a step ends with a negative exit code (a crashed interpreter), although the text says FAIL.
- `tcvis.py` over all 1,604 corpus files: 1 unreadable (merge-conflict markers), 25 empty visualisations, 0 non-integer ids, and 2 files with duplicate identifiers (nested templates) that `diff()` would collapse. No finding.

## 5. Ruling: the ten things to fix first

1. **B-F2 + A-F4 — wrong project or outside the project, plan ok.** Most likely misuse (agent passes the solution folder) and it rewrites another project's config.
2. **A-F2 / B-F4 / D-F1 / E-F2 — backups.** The original is gone after two iterations, and iterating is the normal way of working. Fix as in section 2 item 3.
3. **C-F3 + E-F1 — dead trigger actions pass.** A Stop or Start button that writes nothing; the required-key rule has 0 false errors on real files.
4. **A-F1 / B-F3 plus section 2 item 1 — project-file escaping.** `&` breaks the `.hmiproj`; `%XX` entries get duplicated on every registering run.
5. **A-F7 / D-F4 — registration outside the rollback.** A locked config leaves pages written, the project file untouched and a bare error.
6. **A-F6 — duplicate output paths.** Two controls in one folder or two locales in one file overwrite each other silently, with no hostile input.
7. **D-F5 + D-F9 — no schema reads as clean, and a plugin-only user cannot ingest.** This is the first-day state; add Y-F5 while in `ingest`.
8. **D-F2 — framework event list.** Real events are refused and invented ones accepted; a one-table fix from the framework's own file.
9. **D-F6 + C-F1 (attribute scope) + C-F6 / E-F3 — value checks.** No-known-key objects as ERROR (0 false hits), whole-value bindings outside triggers, `control` renamed by `prefix_ids`.
10. **Y-F1 + Y-F2 — Scene3d before it goes on a panel.** Not urgent today (the control is not yet loaded in the Designer), but both must be closed before the first machine.

Next in line: B-F1's one-line escape, B-F9's attribute-name pattern, A-F3/B-F8 containment, B-F13 (`site.addsitedir`), Y-F3, Y-F4.

Should not be fixed:
- **C-F9** (JSON text in an attribute): no proven runtime failure.
- **C-F14** (extra Description.json keys): effect inferred, not observed; wait for the first Designer load.
- **C-F13**: a docstring.
- **B-F11** (corpus fetch bounds): a human-run command against a fixed list; pin commits if anything.
- **B-F12 read side** (walk time, existence oracle): follows from the owner's no-restriction decision.
- **A-F9** (plan/apply race): needs the Designer to save within the scan time.
- **B-F7**: iterative walk only if it is free; real pages nest 8 deep.
- **E-F6**: do not write tchmiconfig lists until a Designer load shows they are needed.
- **A-F5**: no real project has the pattern.
- **Design-rule additions from E**: not before TOUCH is calibrated (section 3 item 4).

Notes for the moderator:
- Scratch folder: `/tmp/claude-0/-home-claude/d8af5480-6b9f-5f4b-b7e5-5a2ab9109c84/scratchpad/seatY`. Nothing was written under the repository or `/home/claude/visu-data`.
- For the Chrome attempt I ran a local web server on 127.0.0.1:8799 for a few seconds and stopped it.
- Two facts come from stored memory, not from the repo: the owner's Python (`C:\easytime\Python`, venv fails) and the target panels (CX9240 / 2-core CX8000).