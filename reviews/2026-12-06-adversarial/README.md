# Adversarial review 2026-12-06 — index

- `verdict.md`  the result: fix list in order, capability gaps, open checks
- `facts.md`    what the moderator re-ran, with status per claim
- `problem.md`, `r2-instructions.md`  briefs given to the reviewers
- `r1/seatA.md` … `seatE.md`  round-1 reports (own words)
- `r2/seatX.md`, `seatY.md`   round-2 cross-attack reports (own words)

## Decisions (gate answered by Ryan on 2026-12-06; the gate is closed)

| # | Question | Answer |
|---|---|---|
| D1 | What to fix now | All three batches, as one release |
| D2 | Where backups go | A per-run folder in the data folder (`<data>/backups/<project>/<UTC stamp>/`), with a restore command; no `.bak` beside project files |
| D3 | Write limits without an allow-list | Each call may write only inside the HMI project folder (or framework project folder) it names; reading stays unrestricted |
| D4 | Capabilities after the fixes | All four, in batches: project-context tool, preview wireframe, editing existing pages, operator-HMI patterns |

## Locked without asking (technical, one right answer; object if you disagree)

| # | Item |
|---|---|
| L1 | `project_root`: a project file directly in it wins; exactly one below is used and named in the plan; several below are refused |
| L2 | Project-file entries are MSBuild-escaped and XML-escaped on write, decoded on read |
| L3 | New checks that had 0 false hits on 2,533 real pages are ERRORs (required trigger keys, objects with no known key); the reference pass and the older Condition shape are WARNs |
| L4 | The whole-value binding rule applies to attributes and typed values, not inside trigger JSON |
| L5 | Framework events come from the framework's own Description.json |
| L6 | Work goes to one branch, pushed batch by batch so CI checks each batch; merged once at the end = one release (0.5.0) |

## Progress on branch `fix/review-2026-12-06`

| Batch | State | What |
|---|---|---|
| 1 | pushed (`b49306f`), green on GitHub (Windows, Python 3.11) | one project per plan, project-file escaping, write confinement, run-folder backups, single rollback |
| 2 | pushed (`7e91bb5`), green on GitHub (Windows, Python 3.11) | whole-value bindings, object key rule, integer ranges, required trigger keys, one-version ingest with `add`, `te2000_schema_ingest`, real framework events, REF and host PARAM warnings, comment-safe generated text, member collisions of a control, launcher passes arguments on |
| 3 | built; delivered as a zip for the push from the PC | design-check precision, output budget, annotations, pattern save, theme check, TF1800 `--save` guards, Scene3d, fixtures with real shapes; version 0.5.0 |

### Batch 2: measured before release (2,533 Designer-written pages, real 14.4.64 / 14.3.500 schema)

| Measure | Before | After |
|---|---|---|
| page -> spec -> page | 1,997 identical / 498 blocked / 32 rejected / 6 differs | the same |
| lint of Beckhoff's sample pages | 0 findings | 0 findings |
| the 14 packaged patterns, with and without an id prefix | all plan | all plan |
| both example bundles (`examples/*.bundle.json`) | plan, no warning | plan, no warning |

Two rules were relaxed because Designer-written pages broke them: parameter names with a leading underscore
(`data-tchmi-_reload`) and the empty function expression `%f%%/f%`.

Deviations from the locked items:
- L3: the older Condition shape (`expressions` with `true` / `false`) is accepted without a warning. The
  trigger check returns errors only, and 518 Designer-written actions use that shape.
- Found while writing the tests and fixed in the same batch: a damaged `te2000.schema.json` stopped the ingest
  that would have replaced it; `te2000_schema_ingest` did not go through the folder check when
  `TWINCAT_VISU_ROOTS` is set; the host PARAM warning showed the file name in lower case; the ingest note
  blamed a missing framework package when the package was there and listed no events.

Tests for batch 2 were collected here (1,842) and NOT run: the rule stays that test runs happen on GitHub
Actions (Windows) and on Ryan's PC. Their expected values come from calling the functions by hand.

### Batch 3: measured before release (2,467 public pages and Beckhoff's 66 sample pages)

| Measure | Before | After |
|---|---|---|
| TOUCH lines, profile balanced, public pages | 3,191 | 783 (3,062 controls below the minimum; 675 operable controls are hidden or disabled by a fixed value and no longer counted) |
| TOUCH lines, profile balanced, Beckhoff samples | 22 | 18 |
| CONTRAST warnings, profile balanced, public pages | 499 | 479 (26 gone: measured against the wrong layer, or now unknown; 6 new: text on a card that lies under it) |
| OVERLAP warnings | 20 | 20 (counting a bound visibility as visible adds none) |
| page -> spec -> page, lint, the 14 packaged patterns, both example bundles | as after batch 2 | the same |
| largest answer: `tf1800_scan_files` on the public files, default arguments, JSON | 1,501,270 characters | 25,939 |
| house patterns against the real 14.4.64 schema (design check, plan) | no finding | no finding |

Decisions taken while building (object if you disagree):
- TOUCH keeps its thresholds. The lines came from Designer default sizes (a 26 px high checkbox), which are
  too small for a finger by the house rule; lowering the threshold below them would switch the rule off.
  What changed is the number of lines, not what counts as too small.
- An answer that is built from (a spec, a bundle) is refused above the budget, not shortened: 168 of the
  2,467 public pages give a spec above it, and half a spec builds a different page.
- Item 19 (launcher `site.addsitedir`) is not done: it waits for the first plugin start on the Windows PC.
- C-F13: the header of `tf1800/members.py` no longer says that every type-node name hashes to its id.
- Y-F4 also covered the user member map: an entry without an integer id or a known evidence level is left out
  instead of stopping every TF1800 tool.

Tests: 1,925 Python tests collected and 497 JavaScript tests listed here, NOT run. Expected values come from
calling the functions by hand.

### First run of batch 3 on GitHub: failed (2026-12-06)

The job log could not be read from here. Two expectations were found wrong by reading the tests against the
batch 3 code, and corrected:
- `test_design.py::test_touch_a_shape_with_a_press_trigger_is_operable` expected two TOUCH lines for two
  rectangles of the same size; batch 3 gives one line per type and size.
- `test_scene3d_static.py::test_renderer_adapters_offer_the_same_calls` listed the renderer calls without the
  new `dropModel`.

### No skipped tests (Ryan, 2026-12-06)

- `tests/conftest.py` reports every skipped test as failed.
- The 83 real-package tests run on GitHub: `tools/fetch_test_packages.py` fetches Framework 14.3.500 and
  Controls 14.4.64 from nuget.org (pinned versions and content) and the workflow points
  TWINCAT_VISU_PACKAGES at them. Every value these tests assert was measured here first with the same two
  packages: all hold.
- The workflow fails when its result file holds a skipped test (second guard).
- `run-tests.ps1` fetches the same packages when no `-Packages` folder is given, fails when Node.js is missing
  instead of skipping the 3D control tests, and returns 1 for any failure.

### Second run: failed in step 3 (2026-12-06)

The job stopped after about 10 seconds, in the package download. The PowerShell fetcher compared the SHA-512 of
the whole .nupkg with the reference copy. That copy carries only Beckhoff's author signature; nuget.org adds its
own repository signature to every package, so its file differs although the content is the same. Replaced by
`tools/fetch_test_packages.py`: it hashes every entry of the package except the signature file (those entries
are covered by Beckhoff's signature and cannot change). Checked here: a copy with another signature and another
compression gives the same digest, one changed Description.json does not, and the unpacked folder gives the same
values for every real-package test as the reference folder.


### Local CI run and package sweep (0.5.1, 2026-12-06)

- Item 19 (launcher `site.addsitedir`): `run-local-ci.cmd` stage 6 (`tools/plugin_smoke.py`) starts the plugin
  as Claude Code does, with an empty dependency folder, and probes pywin32 with and without `site.addsitedir`.
  The item is decided by that result: needed only if the handshake fails because of pywin32.
- The package sweep found one false refusal in the builder: Beckhoff's own default `TcHmiImage src=""` (type
  Path, minLength 1) was refused. Fixed in build.py 2.4 (an empty text a type does not take is left out, INFO
  EMPTY). It also lists three slips in Beckhoff's data as notes: `TcHmiTachometer.GaugeAlignment` names the
  default "Inside", which its own enum does not hold; `ChartYAxisDefinition(List)` is defined differently in
  TcHmiLineChart and TcHmiTrendLineChart (old aliases nothing refers to).
- Measured here against Controls 14.4.64 / Framework 14.3.500 by calling every check: no offender. Not run as a
  test suite here; the sweep runs on GitHub and in `run-local-ci.cmd`.

### First local CI run on the Windows PC (2026-12-06)

- Stage 3 (the GitHub run, locally): 1,979 passed, 0 skipped, formats.py and launch.py 100 %. Package sweep
  against the pinned packages: no offender (same three notes as measured here).
- Stage 6 passed but installed nothing: `C:\easytime\Python` imports mcp and pydantic from its own
  site-packages, so the pip --target path of item 19 was not tried. mcp's source (`mcp/os/win32/utilities.py`)
  imports `pywintypes` at import time on Windows; pywin32 reaches its modules and DLLs only through
  `pywin32.pth`, which nothing reads in a `--target` folder. Item 19 is done in launch.py 1.2
  (`use_site_dir`); `run-local-ci.cmd` 1.1 stage 6b (python -S) tries the install path, and its pywin32
  probe shows the import with and without `site.addsitedir`, which is the evidence the verdict asked for.
- Stages 4 and 7 did not run (the example placeholder was passed as -Project); rerun pending.

### Second local run: the project's own packages (2026-12-06)

- Stage 4 against TcHmiProject6\Packages (Controls 14.9.10, Framework 14.7.23, BaseTemplate 14.7.4, Functions
  14.7.3, ResponsiveNavigation 14.6.4, Alarm / EventLogger / RecipeManagement / EcDiagnostics 25.0.122; 83
  controls, 1,552 attributes): all 83 real-package tests pass; 15 of 17 sweep checks pass at once.
- Two sweep checks failed, both from the sweep itself, not the server:
  - code-behind events (2,129 offenders): two packages have a control named `TcHmiBreadcrumb`, the sweep's page
    of every visible control gave both the id `swp_TcHmiBreadcrumb`, the page was refused, and every handler then
    named a control "not in the bundle". Ids now come from the full name (test_package_sweep.py 1.1).
  - types (12 offenders): function descriptions of Functions 14.7.3 use `tchmi:general` BigInt, Locale,
    ProjectLocale and TimeZone, which the server's hand-written general table does not hold (the HMI server
    defines them; no package ships their schema). Nothing in the server reads function descriptions, so these
    are notes; an attribute with such a type would still be an offender.
- Stage 7 stopped: the solution folder holds three .hmiproj (the project and two backups). engine_proof.py 1.1
  takes the one the .sln lists.

### Third local run: RESULT: PASS (2026-12-06)

All seven stages pass on the Windows PC (`local-ci\local-ci-log.txt` of 07:54):
- Stage 3: 1,990 passed, 0 skipped; formats.py and launch.py 100 % (launch.py 72 statements, 18 branches).
- Stage 4: the project's packages (84 controls, 1,556 attributes, 556 value types, 62 function descriptions):
  100 of 100 tests pass. Sweep notes only: the four general types of Functions 14.7.3, three empty-text
  defaults of TcHmiBreadcrumb (left out by the builder), TcHmiBreadcrumb defined in BaseTemplate and in
  ResponsiveNavigation (nothing refers to the type name).
- Stage 6: 6a starts in 3 s with mcp 2.3.0 / pydantic 2.14.3 from `C:\easytime\Python\Lib\site-packages`. 6b
  (python -S) installs mcp 2.3.0 and pywin32 312 into the dependency folder (51 s) and answers. **Item 19
  closed with evidence**: `import pywintypes, win32api` fails with `ModuleNotFoundError: No module named
  'pywintypes'` when the folder is only put on the path, and works with `site.addsitedir`; launch.py 1.2 does
  the latter and 6b's handshake passes with it.
- Stage 7: the engine-proof bundle written into a copy of TcHmiProject6 (the project the .sln lists): 8 files,
  the two language files merged, 6 project-file entries, dependency file and theme registered; 0 lint errors,
  0 design warnings. The Designer step (open the copy in TcXaeShell, five checks) is Ryan's.
- Open, not in this branch: a first start that installs takes about a minute; Claude Code may mark the server
  failed before it answers (MCP_TIMEOUT, default not documented). A one-time install command before the first
  start would avoid it.

### Fourth local run: 0.5.2, every test passes, pytest fails after the last one (2026-12-06 14:17)

Branch `fix/e2e-2026-12-06` after the merge of `ci/local-full-run` (tree identical to the 0.5.2 tested here):
- Stage 3: 1,998 tests, 0 failed, 0 errors, 0 skipped (`github-run.xml`); formats.py and launch.py 100 %. Sweep
  of the pinned packages: no offender.
- Stage 4: 100 of 100 tests pass against TcHmiProject6's packages; sweep: no offender, the same notes as in the
  third run.
- Stages 3 and 4 still read FAIL: after the last test, pytest's clean-up of `%TEMP%\pytest-of-cctra`
  (`cleanup_dead_symlinks`) raised `PermissionError: [WinError 5] Access is denied` on the link
  `pytest-current`, and pytest ended with exit code 1. Python 3.11's `Path.exists()` passes WinError 5 on
  instead of returning False. The script reported it as "tests failed", which was wrong. Fixed in
  `run-local-ci.ps1` 1.2 / `run-tests.ps1` 1.5: every run gets its own `--basetemp` (pytest then makes no
  such link and checks none outside that folder), and the stage says which kind of failure happened. Why
  the link refused access on this run and not on the third is not known (a link left by an elevated run or a
  folder still held open are the likely causes).
- Stage 5 (497 JavaScript tests), stage 6 (6a 4 s; 6b installs in 63 s and answers; pywin32 evidence as in
  the third run) and stage 7 (engine proof into a copy, 0 lint errors, 0 design warnings) pass.

### Fifth local run: 0.5.2, RESULT: PASS (2026-12-06 14:39)

Branch `fix/e2e-2026-12-06` at the commit with `run-local-ci.ps1` 1.2 (pytest in
`%TEMP%\twincat-visu-pytest\<time>-<name>`); all seven stages pass:
- Stage 3: 1,998 passed, 0 failed, 0 skipped; pytest ends with exit code 0. formats.py and launch.py 100 %
  (whole package 91 % lines; server.py 55 %: test_stdio.py runs the tools in a server child process,
  `python -m twincat_visu_mcp`, and coverage does not follow child processes, so `__main__.py` reads 0 %).
  Sweep of the pinned packages: no offender.
- Stage 4: 100 of 100 against TcHmiProject6's packages; sweep: no offender, the same notes as before.
- Stage 5: 497 JavaScript tests. Stage 6: 6a answers in 3 s; 6b installs into an empty dependency folder and
  answers after 58 s, second start 2.4 s, pywin32 evidence unchanged. Stage 7: engine proof into a copy,
  0 lint errors, 0 design warnings.
- The --basetemp change removed the failure of the fourth run; the cause of that "Access is denied" is still
  not known, and nothing else changed between the two runs.
- Open: the Designer step (Ryan), the first-start install time against Claude Code's start timeout (58-63 s
  measured), Function actions not checked against function descriptions.

### Function actions against the function descriptions (0.5.5, engine stability S5)

The rule was measured before release on the 54 public projects (by `.hmiproj`) that ship function descriptions
of their own (251 functions; 705 Function actions in triggers and 143 elsewhere, 399 + 10 of them to a
function the project describes):
- First rule (every Function object, every argument counted): 29 warnings on the 409, 25 of them false. 21
  came from a `ctx` argument (type ContextReference) that the framework puts in and the page never passes -
  Beckhoff's own recipe samples call DeleteRecipe(ctx, recipeReference) with one parameter; 4 from Function
  objects outside the trigger list (row classes providers, formatters), which the control calls with its own
  leading parameters.
- With both exceptions: 4 warnings, each a real mismatch between a page and its project's description
  (F_NumInputOpen called with 0 of its 3 required parameters, three times; AddToTrendChart with one more than
  it takes).
- Unknown names. The first build of 0.5.5 dropped the warning for a full name in a namespace whose functions
  are known, on the claim that Beckhoff's recipe functions (TcHmi.Functions.Beckhoff.TeachRecipe ...) live in
  another package than Beckhoff.TwinCAT.HMI.Functions. That claim was inferred from the names and never
  measured. Ryan's local CI run of that build contradicted it (the examples' 10 recipe calls were described,
  and RecipeManagement 25.0.122 holds no description), and the function descriptions of his packages
  confirmed it: Functions 14.7.3 holds 60, the six recipe functions among them; BaseTemplate 14.7.4 and
  Controls 14.9.10 one each. Without the rule the engine could not catch an invented Beckhoff name, the most
  likely mistake of an agent writing triggers.
- Measured again before the correction, with the engine's own rule, on all 761 trigger Function actions of the
  public projects against those 62 descriptions and each project's own: 301 calls into the packages, none
  warned (the parameter-count rule's first test on Beckhoff's functions); 399 into a project's own functions,
  4 warned (the mismatches above); the name rule 12, every one in a "Neuer Ordner" (new folder) copy of a
  user control calling functions its project does not describe. A short name nothing has, and a full name in a
  namespace nothing describes (49 calls), are left alone. The rule is back; a name that differs in letter case
  alone is still reported first.
- Not checked: parameter types (BigInt, Locale, ProjectLocale, TimeZone have no schema in any package), and
  functions of packages that are not ingested. The pinned packages of the GitHub run hold no Functions
  package; the sweep's check of the built-in examples therefore proves the rule on Ryan's packages only.

### The open Designer questions, answered from the public projects (0.5.4, engine stability S1-S4)

Ryan does not know the answers, so they were measured in the corpus (386 repositories: 204 tchmiconfig.json, 194
.hmiproj, 350 theme files with a schema reference, 2,467 Designer-written pages):
- Does the Designer need `content[]` / `userControls[]` / `views[]`? It keeps them: of the 94 projects with
  .content pages, 86 list every page and 8 list some; none lists none. The 14.x entries are {url, preload,
  keepAlive, loadSync, preloadBindings} (content, 350 of 350), {url} (user controls, 184 of 184), {url, preload,
  keepAlive, preloadBindings} (views, 81 of 81), in url order (36 of 40). The engine did not add a page there; it
  does now (S1).
- Which schema path? TcHmiProject6 keeps its packages at solution level, beside the project folder; Beckhoff's
  themes go up one folder more than they are deep in 301 of 350 (the solution level). The engine pointed into
  `<project>/Packages`, which does not exist on Ryan's PC. It now finds the folder on disk (S2).
- `<!--` in a JSON block: 0 of 54,146 blocks hold one; the builder writes `\u003c!--`, the same JSON value. No change.
- A locked `tchmiconfig.json`: not answerable from files. The rollback existed; the message now names the file
  and says to close the project or program that holds it (S3).
- Run 2's handler without a button: `te2000_scan_project` now checks code-behind files against the pages (S4).

### Second end-to-end test through Claude Code (server 0.5.2, 2026-12-06 15:00)

134 MCP calls and 5 command-line steps, 0 failed (report of run 2). Both failures of the first run are gone:
the scan of the solution folder is refused like the engine's plan, and the binding on access-config is refused.
T20: every JSON answer arrives once, as a plain object or array. Twelve notes, each checked against the code:
- 1 pattern_get on a bundle with id_prefix renames control ids only: by design (the caller names the files;
  the engine refuses to replace existing files without overwrite). The answer now says so.
- 2 schema_search said "5 hit(s)" for 28: real, it cut the list before counting. Total and a "more" line now.
- 3 binding_manifest markdown had no "uses": real. Shown as "(2x)".
- 4 house_theme with an invalid name came back with a "problems" line, not an error: real. Refused now.
- 5 pattern_save under an existing name answered as for a new save: real. It says what it replaced.
- 6 lint / design check on a missing path gave the raw "[Errno 2]": real (collect_files passed it on). Refused
  in the server's words; the `check` / `design` commands too.
- 7 member_map with an unknown id gave only the counts: real. "No entry matches" line, and a "more" line.
- 8 scan_project's refusal named "project_root" (the engine's parameter): real. It names `root`.
- 9 restore went back past a later run without a word: the pre-restore state was saved; the answer now names
  the later runs. The handler left without a button after that restore is not reported: the linter does not
  read code-behind files (open).
- 10, 11 test procedure (T10c bundle, strict scope), not the server.
- 12 design check "contrast on 6 texts, 0 more with a theme background" for 8 texts: real; texts without a fixed
  colour were in no count. Counted as "take their text colour from the theme or a binding".

### End-to-end test through Claude Code (server 0.5.1, 2026-12-06)

`tools/mcp-e2e-test.md`: Claude Code called every tool, resource and human-only command against a second server
instance (own data folder), built into a copy of TcHmiProject6 and wrote a report: 119 calls, 117 PASS, 2 FAIL,
plus a realistic page (TestOverview: user controls, %l% texts, code-behind, house theme) written with
registration, 0 lint errors, 0 design warnings. Triage, each checked against the code before it was fixed:
- FAIL T6, `te2000_scan_project` on the solution folder merged three projects (27 false duplicate ids): real,
  the scanner did not follow `choose_project_file` as the engine does. Fixed (project.py 2.5).
- FAIL T8, binding on zindex accepted: wrong premise of the prompt. `data-tchmi-zindex` is bindable in
  Beckhoff's packages; the synthetic test schema marks it not bindable. Prompt corrected (access-config).
- Answers double-encoded (`{"result": "..."}`): real. The SDK infers structured output from `-> str` and sends
  the text twice. Fixed (structured_output=False where the SDK has it).
- Theme CSS "replace" on a second bundle: real; the header named the bundle. Fixed (formats.py 1.4).
- Bindings listed twice: real occurrences (test and branch of a Condition), shown once with `uses` now.
- "expected string, got number" for "600": real; tie-break of the literal readings. Fixed (schema.py 1.3).
- "no .hmiproj found" with a framework-control bundle: real; the project was not looked for. Fixed (engine 1.5).
- Not changed: pattern_get id_prefix leaves file names and root ids as they are (the caller names the files);
  the Scene3d package shows as "controls" (folder name); built pages have no left/top on the root (the Designer
  load will show whether that matters); no px/mm line in the design check.
