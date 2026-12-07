# Roadmap

State on 2026-12-06, version 0.5.4 (0.5.0 plus the local CI run, the package sweep, the fixes of the two
end-to-end tests through Claude Code and engine stability S1-S4). Each step names what proves it is done. "Proof" means a test on
Ryan's PC or a file loaded in TcXaeShell, not a statement in this file.

## 0. Before anything else: proof of what exists

| Step | Proof |
|---|---|
| Run the test suite (`run-tests.cmd`; GitHub Actions runs it on every push, no test skipped) | `test-results.txt` with 0 failed |
| Run the local CI (`run-local-ci.cmd`): your project's packages, plugin first start, engine proof into a copy | `local-ci\local-ci-log.txt` ends with RESULT: PASS; `sweep-project.md` without offenders |
| Load `examples\dosing-valve.bundle.json` in TcHmiProject6 | the three files open in the Designer, cards show, a lamp turns green on a real BOOL |
| Fetch the public repositories (`examples-fetch`) | most repositories `fetched`, failures explained in `fetch-log.txt` |
| WebGL test on the CX9240 (`controls\webgl-probe.html`) | the verdict line |

Everything below builds on these. A failure here changes the plan, not the other way round.

## 1. TF1800 (PLC HMI, `.TcVIS`): from reading to writing

### What was found

A member id in a `.TcVIS` file is the **CRC-32 of the property's path** in the visual element's function
block, parts joined with `.`:

    crc32("m_StaticPosition.iX")     = 1649127785   X
    crc32("m_StaticPosition.iY")     =  357335551   Y
    crc32("m_StaticPosition.iWidth") = 2422045748   width
    crc32("m_StaticPosition.iHeight")= 2134141914   height

Proof: 818 of the 1,604 public `.TcVIS` files hold type-node trees where names and ids sit side by side, and
every name hashes to its id, nested ones as `parent.child`. The earlier attempt failed because it hashed the
names the editor shows ("X", "Width"), which are not the function block's member names.

CRC-32 cannot be reversed. A path is found by hashing candidates, and with enough candidates some hits are
chance (expected chance hits = candidates x ids / 2^32). So every entry in the member map carries its
evidence; see `src/twincat_visu_mcp/tf1800/members.py`.

### Where the map stands (built from the corpus)

| | |
|---|---|
| member ids in the corpus | 1,472 |
| named by the files' own type nodes (DECODED) | 645 paths, mostly structured members (references, polygon points) |
| named by a guessed path that hashes right and fits the values (DICTIONARY) | 21, among them X, Y, width, height, angle; 0.59 chance hits expected over all 21 |
| role only, inferred from values (INFERRED) | 112: alignments, font name, text format, line style, fill attributes, shape, scaling, colours |
| share of all member uses named or given a role | 49 % |

What is still unknown is mostly where it matters for writing: which colour member is fill, frame or alarm
colour, and the text and tooltip members.

### The plan

| Step | What | Proof | State |
|---|---|---|---|
| T1 | Member map with evidence levels; scan and diff name the members they know | unit tests | **done in 0.4.0** |
| T2 | Probe sheets: Ryan types unique values into one element per kind and saves; `tf1800-probe` finds the member holding each value | a probe file per sheet, read with `tf1800-probe --save` | **tooling done**; needs 5 probe files from TcXaeShell (rectangle, button, text field, lamp, image), about 10 minutes each |
| T3 | Name the probed ids: for each id found by a probe, search paths around the known parents (`m_StaticPosition`, ...) and the role's words; a probe + a hashing path = PROBE with path | `tf1800_member_map` shows PROBE entries with paths | after T2 |
| T4 | Patch writer: take a visualisation saved in TcXaeShell as the template, change members that are PROBE/DESIGNER with a path, clone an element (new identifier, new GUID), write a copy | unit tests; then the copy opens in TcXaeShell = DESIGNER | after T3 |
| T5 | Spec for TF1800 like the TE2000 one (elements + properties by editor name), built only through the patch writer | a page with 10 elements opens and runs in the PLC HMI | after T4 |
| T6 | `.TcVIS` in the engine: a bundle may hold TF1800 pages | engine tests, Designer load | after T5 |

Why a patch writer and not a generator: a `.TcVIS` holds more than elements (language-model descriptions,
GUIDs, generated code references). Starting from a file TcXaeShell wrote keeps all of that valid, and only
values the map has proven are touched.

Not planned: text lists (`.TcTLO`, `.TcGTLO`), the visualisation manager (`.TcVMO`), image pools. They become
worth it after T5, with probe evidence of their own.

## 2. TE2000 formats

All four are written by the engine since 0.4.0 (`formats.py`, bundle sections `localization`, `code_behind`,
`theme`, `controls`). Unit tests exist; what is still missing is the proof in TcXaeShell.

| Step | Format | State | Proof still needed |
|---|---|---|---|
| E1 | `.localization` (locale + key/text); `%l%KEY%/l%` checked against the language files (LOC); keys only added, never changed | **done in 0.4.0** | the Designer shows the text after a language switch |
| E2 | Code-behind ES module (`.ts` / `.js`), `IncludeAs JavascriptModule`, `dependencyFiles` EsModule; events checked against schema and ids (CODE). Bodies not compiled | **done in 0.4.0** | TcXaeShell builds the `.ts`; the handler runs in Live-View |
| E3 | Theme (`.theme` + `<Name>Style.css`), property names and value types checked; `te2000_house_theme` gives the house palette as classes | **done in 0.4.0** | Designer load; a control with `class-names` takes the theme values |
| E4 | Framework control skeleton (`Description.json`, `Template.html`, `Style.css`, `<Name>.js`, `Schema/Types.Schema.json`, icon) + `Manifest.json` modules + `.hmiextproj` entries | **done in 0.4.0, unverified** | builds in a framework project and shows in the toolbox (same proof as Scene3d, D3) |

Open question found while building: Beckhoff's own `.localization` / `.theme` files mostly reference the
schema one folder deeper than the file is (`./../../Packages` from `Localization/`). The engine writes the
geometric path. It only affects editor completion; check it once on the PC.

Left out on purpose: `packages.config` (NuGet owns it), server configuration under `Server\` (the HMI server
writes and migrates it; recipe types are the only candidate, and only with evidence), keyboard layouts,
images, fonts, `.partial`.

## 3. Using the corpus fully (TE2000)

| Step | What | Proof |
|---|---|---|
| C1 | TE2000 version on every search hit; prefer 1.14 | unit tests |
| C2 | Fetch and ingest control definitions inside the repositories (custom framework controls), so blocked pages become specs | share of the 641 pages that rebuild rises above 411 |
| C3 | Statistics tool: per control, which attributes people set and how; common trigger actions; ranked search | unit tests |
| C4 | Patterns from permissively licensed repositories (MIT, Apache, BSD, 0BSD) | each pattern rebuilds identically |

## 4. 3D control

| Step | What | Proof |
|---|---|---|
| D1 | JavaScript unit tests on Ryan's PC | `run-3d-tests.cmd` shows 0 failed |
| D2 | Panel measurement | `webgl-probe.html` verdict on the CX9240 |
| D3 | Build Scene3d in a TwinCAT HMI framework project | it appears in the toolbox, a page with it loads in Live-View |

## Order

0, then T2 (only Ryan can do it, and it unblocks the whole TF1800 track), the E1-E4 Designer proofs, C1, T3, T4, C2-C4, the rest.

CI: `.github/workflows/tests.yml` runs the unit tests on GitHub's Windows runners (Python 3.11, the version on Ryan's PC) and
the 3D control's JavaScript tests; `te2000/formats.py` and `plugin/launch.py` must be covered 100 % (lines and branches).

## Engine stability (Ryan, 2026-12-06: a priority beside R1-R4)

The open Designer questions, answered from the public projects (204 `tchmiconfig.json`, 350 theme files, 2,467
Designer-written pages), and what a real project on Ryan's PC needs from the engine.

| Step | What | State |
|---|---|---|
| S1 | Pages listed in `tchmiconfig.json` content / userControls / views: the Designer lists every page there (86 of the 94 projects with pages; 14.x entries `{url, preload, keepAlive, loadSync, preloadBindings}`, `{url}`, `{url, preload, keepAlive, preloadBindings}`, flags false, url order). The engine adds them with register_in_project | **done in 0.5.4**; proof: the Designer opens a registered page without complaint |
| S2 | Schema references reach the Packages folder really on disk. TE2000 restores packages at solution level (TcHmiProject6); the old `<project>/Packages` did not exist. Beckhoff's themes point one folder higher in 301 of 350 | **done in 0.5.4**; proof: the editor offers completion in a generated `.theme` |
| S3 | A file held open by another program (TcXaeShell, an editor, a virus scanner): named, with what to do; nothing kept (the rollback existed) | **done in 0.5.4** |
| S4 | Code-behind files checked against the pages: a handler or `Controls.get` for a control on no page is a note of `te2000_scan_project` | **done in 0.5.4** |
| S5 | Function actions in triggers checked against the function descriptions of the ingested packages and of the project: too few or too many parameters, or a name that differs from a known one in letter case alone, is a REF warning. Rule measured on the 54 public projects with functions of their own: 409 calls to a described function (399 in triggers); the first rule gave 29 warnings, 25 of them false (a `ctx` ContextReference argument the framework puts in; formatters and row classes providers, called by the control with its own leading parameters); with those two exceptions 4, each a real mismatch (a page passing 0 of 3 required parameters, a call with one more than the description takes). A full name in a namespace whose functions are known but which is not among them is a REF warning (an invented Beckhoff function name); against TcHmiProject6's 62 package descriptions, 0 of the 301 public calls into the packages warned, and the name rule fired 12 times, all in stray "Neuer Ordner" copies. (A first build of 0.5.5 dropped that rule on the unmeasured claim that the recipe functions live in another package; Ryan's packages hold them in Functions 14.7.3.) BigInt, Locale, ProjectLocale, TimeZone stay out of the type table: no package ships their schema, so parameter types are not checked | **done in 0.5.5**; proof on Ryan's packages: the sweep's Function-action check of the built-in examples |
| S6 | One-time install command for the plugin's dependencies, so Claude Code's first start does not wait about a minute (50-63 s measured): `launch.py install-deps [folder]` | **done in 0.5.5**; proof: Claude Code's first start after it installs nothing |

Answered without a change: `<!--` in a JSON block. The Designer never writes one (0 of 54,146 JSON blocks in
2,467 pages); the builder writes `\u003c!--`, the same JSON value. Not answerable from files: whether TcXaeShell
locks `tchmiconfig.json` while the project is open (S3 covers both cases).

## Release gate of 0.6.1: the Designer check verified, tested, scored (Ryan, 2026-12-06)

0.6.1 is released only when every line below holds, each with its evidence in the release's PR. R1 through an
agent was part of this gate; on 2026-12-06 Ryan moved it to the Pending list below (his decision, recorded here:
not waived, and not counted as done until it is scored there).

| Gate | Scored by | Pass | Evidence |
|---|---|---|---|
| R1 on the real project | `run-local-ci.cmd` stage 7 (engine proof 1.3, step 7): `te2000_project_context` on the copy of TcHmiProject6 after the bundle is written, 9 checks (the solution folder with its backup copies means the project the .sln lists; pages in the project file and the tchmiconfig page lists; the user control's parameters; no missing language key; the bundle's theme classes in the project's active theme, and the active theme unchanged; code-behind references on a page; the Packages folder holds the Framework; the text fits the output budget) | R1 SCORE 9/9 | `local-ci-log.txt` - passed 2026-12-06 20:00 with engine proof 1.2, whose theme check ("the theme active") scored the cause of the M3 failure as a pass; **to be run again with 1.3** |
| S2 on disk | engine proof step 8: every `$schema` of the JSON files written resolves | every reference ok | `local-ci-log.txt` - **passed 2026-12-06 20:00, 4 of 4** |
| Designer check | `tools/designer_check.py [<proof copy>]` (1.1: the newest copy in `_proof` when none is given) after TcXaeShell opened, built and ran the copy: A1-A5 from the files (what TcXaeShell rewrote, the build's JavaScript, the page lists, the schema references) and M1-M7 answered by Ryan (opens cleanly, files in the Solution Explorer, house colours with every text readable and uncut, Error List, Live-View en/de, Reset in the console, theme completion) | DESIGNER CHECK: PASS 12/12 | `designer-check.md` - first scoring 2026-12-06: **FAIL 9/12** (A4 no JavaScript found, M3, M7). M3: the proof made Transflo-Dark (seven classes) the active theme, and every Beckhoff control lost its Base-Dark look (light grids and lists in a dark page, labels cut off); set back to Base-Dark, all of it read correctly. Fixed in engine 1.9: a theme goes into the active theme by default. A4: designer_check 1.1 looked for the JavaScript only inside the HMI project folder (1.2 looks in the whole copy and names what the build wrote). M7: to be tried in the active theme's own .theme file. Second scoring 2026-12-07: **FAIL 10/12** (M3, M7 pass). A4: no JavaScript anywhere - the tsconfig.json of the build listed no "files"; engine 1.10 lists the code-behind there, engine proof 1.4 checks it. M5: no language switch in Live-View; the proof page gets EN / DE buttons. M6 now needs the Network tab (status 200) |

A point that fails is fixed and the run repeated; a gate is not waived. What TcXaeShell rewrote in the files the
engine wrote (designer-check.md, "What TcXaeShell did") is read even on a pass: the engine then writes it that way.

## Pending

Work that is built but not verified, kept here until it is scored. An item leaves this list only with its
evidence; it does not count as done before. P2 is work to do, not to verify: it makes the Designer check
repeatable without Ryan at the keyboard, and the 0.6.1 gate does not wait for it.

| # | What | Built | Missing | Scored by | Evidence |
|---|---|---|---|---|---|
| P1 | R1 through an agent: an agent builds a page for an existing project from `te2000_project_context` alone | 0.6.0 (tool), 0.6.1 (score); on the real project R1 SCORE 9/9 | the agent run (moved out of the 0.6.1 gate by Ryan, 2026-12-06) | end-to-end prompt 1.3, report item 8, each point checked against the B0/B1 logs (the agent grades itself, so its own score is not the evidence) | `report.md` and `logs\B0*`, `logs\B1*` with R1 SCORE 8/8 |
| P2 | The Designer check run by Claude Code CLI on the Windows PC instead of by hand (Ryan, 2026-12-06), in four parts by what each needs: | | | | |
| P2a | file checks: A1-A5 of `tools/designer_check.py` and the look-ups behind a failed point (where the build put the JavaScript, the `$schema` lines of the themes, the region sizes from `context`) | A1-A5 exist; they need a shell, nothing else | a Claude Code session with the shell allowed (the end-to-end session allows only the MCP tools) | the same script; Claude Code runs it | designer-check.md |
| P2b | build and Error List: A4, M4 | - | how TcXaeShell builds an HMI project without the window: its command line (`/build`, as devenv) or the Visual Studio automation interface (Solution.SolutionBuild, the Error List) - not tried yet | the build's exit code and its error list, read by the script, not by eye | build log |
| P2c | what Live-View shows: M3 (no control outside the visible area, text readable), M5 (texts in en and de), M6 (Reset writes its line) | - | a script with a browser (Playwright, on the PC) against the Live-View address TcXaeShell serves: element boxes against the viewport, contrast of each text's computed colour on its computed background (4.5:1), the texts after switching the locale through the framework's API, the console line after a click | measured values, not a model looking at a screenshot (that would be the agent grading itself) | liveview-check.md |
| P2d | what only the TcXaeShell window shows: M1 (no reload or error prompt on opening), M7 (completion in the theme editor) | - | eyes on the window: Ryan, or computer use where a session has it (Claude Code CLI has none); M7 may be replaced by a check of the file once it is known whether the editor completes Beckhoff's own theme files | Ryan's y/n | designer-check.md |

## After 0.5.0 (decision D4 of the review, in this order)

| Step | What | Proof |
|---|---|---|
| R1 | Project-context tool: one call that gives an agent the project's pages, ids, regions, user controls with parameters, languages, themes, symbols in use. **Built in 0.6.0** (`te2000_project_context`, `context` command); read over the 194 public projects without a failure; 0.6.1: the solution folder means the project its .sln lists | on the real project: R1 SCORE 9/9 (0.6.1, passed); through an agent: Pending P1 |
| R2 | Preview wireframe: boxes, texts and colours of a spec as an image, before anything is written | the wireframe of a Beckhoff sample matches a Designer screenshot in layout |
| R3 | Edit existing pages: change, add and remove controls of a page on disk through its spec, with the round-trip check as the gate | a page edited twice still rebuilds identically apart from the edit |
| R4 | Operator-HMI patterns (alarm list, recipe, manual operation, trend, login) | each loads in the Designer and is marked verified by a human |

Checked on the Windows PC (`run-local-ci.cmd`, RESULT: PASS on 2026-12-06): the plugin's first start, also on a
Python without mcp (pip --target needs the `.pth` files read: launcher 1.2), and the real-package tests plus the
package sweep against the project's own packages. Still open until checked in TcXaeShell: the engine-proof bundle
in TcHmiProject6 (stage 7 of `run-local-ci.cmd` writes it into a copy; the Designer load is Ryan's step), and with it
S1 and S2 above.
