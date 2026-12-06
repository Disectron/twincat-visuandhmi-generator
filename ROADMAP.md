# Roadmap

State on 2026-12-06, version 0.5.2 (0.5.0 plus the local CI run, the package sweep and the fixes of the first
end-to-end test through Claude Code). Each step names what proves it is done. "Proof" means a test on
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

## After 0.5.0 (decision D4 of the review, in this order)

| Step | What | Proof |
|---|---|---|
| R1 | Project-context tool: one call that gives an agent the project's pages, ids, regions, user controls with parameters, languages, themes, symbols in use | an agent builds a page for an existing project without a second read tool |
| R2 | Preview wireframe: boxes, texts and colours of a spec as an image, before anything is written | the wireframe of a Beckhoff sample matches a Designer screenshot in layout |
| R3 | Edit existing pages: change, add and remove controls of a page on disk through its spec, with the round-trip check as the gate | a page edited twice still rebuilds identically apart from the edit |
| R4 | Operator-HMI patterns (alarm list, recipe, manual operation, trend, login) | each loads in the Designer and is marked verified by a human |

Checked on the Windows PC (`run-local-ci.cmd`, RESULT: PASS on 2026-12-06): the plugin's first start, also on a
Python without mcp (pip --target needs the `.pth` files read: launcher 1.2), and the real-package tests plus the
package sweep against the project's own packages. Still open until checked in TcXaeShell: a locked `tchmiconfig.json`, whether the Designer needs or regenerates
`content[]` / `userControls[]` / `views[]`, `<!--` in a JSON block in the Designer's own loader, and the
engine-proof bundle in TcHmiProject6 (stage 7 of `run-local-ci.cmd` writes it into a copy; the Designer load is
Ryan's step).
