# twincat-visu-mcp

MCP server for TwinCAT **visualisation** work.

* **TE2000 / TF2000 HMI** (built for TE2000 1.14): builds and checks `.content`, `.view` and `.usercontrol`
  files, searches real pages for examples, keeps a pattern library, checks design rules.
* **TF1800 PLC HMI** (`.TcVIS`): reads, searches and diffs, and names members through a member map
  (member id = CRC-32 of the property path). It does not write `.TcVIS` files yet; `ROADMAP.md` has the plan.
* **Scene3d**, a 3D framework control of our own, is in `controls/` (see `controls/README.md`).

Python 3.10+, stdio transport, works with MCP Python SDK 1.x and 2.x.
Documentation lookup (InfoSys) and PLC access are deliberately not here: use your other servers for those.

## Idea

The server does not guess TE2000 markup. It takes its knowledge from three places, strongest first:

1. **Pages you have loaded in the Designer** (and real Designer errors).
2. **Designer-written pages**, above all Beckhoff's own samples: they decide how a file is written.
   66 of them are built in as the example source `beckhoff-te2000-client-samples` (Zero-Clause BSD).
3. **Beckhoff's package definitions** on your PC (`Description.json` per control, `Types.Schema.json`):
   the catalogue of every control, attribute, value type, event and function. You ingest them once.

Claude never writes page markup by hand. It writes a **spec** (controls + properties). The server checks
every control and property against the catalogue and writes the file the way the Designer does.

## The engine: one bundle in, every file out

`te2000_apply_bundle` (command line: `twincat-visu-mcp apply bundle.json --project <folder>`) takes ONE bundle:

    { "name": "dosing-valves",
      "files": [ { "dir": "UserControls", "spec": { "file_name": "DosingValve.usercontrol", "parameters": [...], ... } },
                 { "dir": "Pages",        "spec": { "file_name": "Valves.content", ... } } ],
      "localization": { "en": { "VALVE_OPEN": "Open" }, "de": { "VALVE_OPEN": "Offen" } },
      "code_behind":  [ { "file_name": "CodeBehindValves.ts", "handlers": [ { "event": "btn_Reset.onPressed", "body": "..." } ] } ],
      "theme":        { "name": "Transflo-Dark", "classes": { "tf-card": { "BackgroundColor": { "color": "#28282f" } } } },
      "controls":     [ { "name": "DosingGauge", "attributes": [ { "name": "Value", "type": "REAL", "default": 0 } ] } ] }

Every section is optional; the bundle must create something.

It checks the whole bundle together (ids across files and the project, parameters set on a user-control host
against the user control, targets of regions and hosts, `%l%KEY%/l%` against the language files, code-behind
events against the schema and the control ids, theme properties against their types) and then writes all files
or none:

| Output | When |
|---|---|
| `X.content`, `X.view` | one per spec |
| `X.usercontrol` **and** `X.usercontrol.json` | a user control is two files; the JSON holds its parameters |
| `Localization/<locale>.localization` | `localization`; keys are added to an existing file, a different existing text is kept and reported |
| `<Name>.ts` / `.js` code-behind ES module | `code_behind`; the handler bodies are not compiled here. A `.ts` goes into "files" of `tsconfig.tpl.json` and `tsconfig.json`, which is all TcXaeShell's build compiles; a project without `tsconfig.tpl.json` gets a warning (no TypeScript build there) |
| the classes merged into the active theme's `.theme` (`Themes/<Active>/<Active>.theme` unless the project lists another), `<Name>Style.css` beside it only when the section has CSS | `theme`; `activeTheme` is not changed, so Beckhoff's controls keep that theme's look. `"into": "own"` writes `Themes/<Name>/<Name>.theme` + `<Name>Style.css` instead (and `"activate": true` makes it active, with a warning). `te2000_house_theme` returns the house palette as a theme section |
| `<Name>/Description.json`, `Template.html`, `Style.css`, `<Name>.js`, `Schema/Types.Schema.json`, `Icons/16x16.png` | `controls`; needs a framework project (`.hmiextproj`); not yet built in TcXaeShell |
| entries in the `.hmiproj` / `.hmiextproj`, in `Properties/tchmiconfig.json` (languages, dependencyFiles, themes) and in `Manifest.json` (modules) | only with `register_in_project=true` / `--register` |

Replaced files and a changed project file get a `.bak` copy. A second run with the same bundle changes nothing.
The engine writes HMI files only; nothing on the PLC side. Its plan lists every PLC symbol the pages bind to.

**Not yet tried on a Designer:** changing the `.hmiproj` from outside. The entry form is copied from
Designer-written project files, the insertion is unit-tested, but TcXaeShell has not loaded such a file yet.
It is off by default. Close the project (or reload it when asked) and keep the `.bak` until it has loaded once.

## Install as a Claude Code plugin (marketplace)

The repository is also a plugin marketplace (`.claude-plugin/marketplace.json`, marketplace name
`disectron-hmi`) holding one plugin, `twincat-visu` (`.claude-plugin/plugin.json`):

    claude plugin marketplace add Disectron/twincat-visuandhmi-generator
    claude plugin install twincat-visu@disectron-hmi

When the plugin is enabled, Claude Code asks for three settings (later: `/config`): the Python command, the data
folder and, optionally, the example-repositories folder. There is no folder restriction in the plugin. The plugin
starts `plugin/launch.py`, which installs the server's two dependencies (`mcp`, `pydantic`) once with
`pip install --target` into the plugin's data folder: no virtual environment, nothing installed into the Python
itself. The first start therefore needs internet and takes longer.

That install took 50-63 s on the reference PC (`run-local-ci.cmd` stage 6b), close to the time Claude Code waits
for a server to answer. Install the dependencies once beforehand, with the Python the plugin is set to use; the
clone of the repository serves, as the dependency folder depends only on the plugin's data folder and the Python:

    C:\easytime\Python\python.exe D:\twincat-HMIgeneration-server\plugin\launch.py install-deps

It finds the plugin's data folder (`%USERPROFILE%\.claude\plugins\data\twincat-visu-disectron-hmi`; the name is
`twincat-visu@disectron-hmi` with every character other than a letter, digit, `_` or `-` replaced by `-`), fills
`deps-py311` there in three numbered steps and starts no server. A folder given after `install-deps` is used
instead; with several data folders of this plugin it names them and asks for one.

A private repository works when git on the PC can clone it (Git Credential Manager or `gh auth login`).
Remove a server registered earlier with `claude mcp add` first (`claude mcp remove twincat-visu --scope user`),
or the tools appear twice. Updates: `claude plugin marketplace update disectron-hmi`; the plugin version is the
`version` in `plugin.json`, kept equal to the package version by a unit test.

## Install from GitHub (Claude Code, Windows)

The repository is run in place: clone it, let the test runner fetch the libraries into a local `.deps`
folder, ingest your Beckhoff packages, register the server. Nothing is installed into your Python.

    git clone https://github.com/Disectron/twincat-visuandhmi-generator.git D:\twincat-HMIgeneration-server
    cd D:\twincat-HMIgeneration-server
    run-tests.cmd -Packages "C:\path\to\YourHmiProject\Packages"

Then, in PowerShell (options first, the server name after them, the command after `--`):

    $dst = "D:\twincat-HMIgeneration-server"
    $env:PYTHONPATH = "$dst\src;$dst\.deps"
    $env:TWINCAT_VISU_DATA = "$dst\_data"
    python -m twincat_visu_mcp schema-ingest "C:\path\to\YourHmiProject\Packages"
    claude mcp add --scope user --env "PYTHONPATH=$dst\src;$dst\.deps" --env "TWINCAT_VISU_DATA=$dst\_data" --transport stdio twincat-visu -- python -m twincat_visu_mcp

If the runner used a virtual environment (`.venv`) instead of `.deps`, register `.venv\Scripts\python.exe`
as the command and leave `PYTHONPATH` out.

**Update:** `git pull`, then `run-tests.cmd`, then restart Claude Code. `.deps` and `_data` are not touched.
To change the server's environment later (for example to add `TWINCAT_VISU_EXAMPLES`), remove and add it
again: `claude mcp remove twincat-visu`, then the `claude mcp add` line with the extra `--env`.

Alternative for a normal Python: `pip install git+https://github.com/Disectron/twincat-visuandhmi-generator.git`
and start the server with `twincat-visu-mcp`.

## Settings

* `schema-ingest` takes the folder that holds `Beckhoff.TwinCAT.HMI.Framework.*` and
  `Beckhoff.TwinCAT.HMI.Controls.*` (add BaseTemplate, ResponsiveNavigation, your own framework controls such
  as `controls/` the same way). Run it again after every TE2000 update. Nothing from Beckhoff's packages is
  shipped with this server. When a folder holds two versions of one package, the newest is read whole and the
  other is named in the output. A second call REPLACES the schema unless `--add` is given (tool: `add`), which
  keeps what is there and replaces only the packages found now. The tool `te2000_schema_ingest` does the same
  from inside Claude; a plugin install can also run `python <plugin folder>\plugin\launch.py schema-ingest <folder>`.
* `TWINCAT_VISU_ROOTS` is optional. Unset: no folder restriction, the server reads and writes wherever it is
  pointed (protection then rests on write=false by default, overwrite=true to replace, writes confined to the
  HMI project folder, a backup folder per run in the data folder, and the all-or-nothing engine). Set: only those folders (several separated with `;`). The plugin does not set it.
* `TWINCAT_VISU_DATA` holds the ingested schema, lessons, your patterns, design overrides and house-style
  overlay. Default `~/twincat-visu-mcp-data`. Use the same value for `schema-ingest` and for the server.
* `TWINCAT_VISU_EXAMPLES` (optional): folders to search for examples, separated with `;`. Your own projects,
  or the public corpus (next section). They are only read.

## Examples: the public projects on your PC

The server ships a list of 322 public GitHub repositories with TwinCAT HMI files (links only). To make them
searchable, download their page files once. This needs `git` and no GitHub account:

    python -m twincat_visu_mcp examples-fetch D:\twincat-HMIgeneration-server\_examples --category te2000 --version 1.14
    python -m twincat_visu_mcp examples-fetch D:\twincat-HMIgeneration-server\_examples            (everything, also .TcVIS)

Then add `--env "TWINCAT_VISU_EXAMPLES=D:\twincat-HMIgeneration-server\_examples"` to the server registration.
Each repository lands in its own folder with a `SOURCE.txt` (link and commit) and its licence file, if it has one.
Run the command again at any time: repositories already there are skipped, failed ones are retried. A few will
always fail (deleted or made private since the list was made). Git's full output for each failure is in
`_examples\fetch-log.txt`.

**Licences.** 238 of the 387 repositories found carry no licence. Every search hit names the licence of its
source; without one the hit is marked *reference only*. Study the technique, write your own page. Do not copy
those pages and do not put the downloaded folder into a repository of yours. Beckhoff's own samples (built in)
are Zero-Clause BSD and free to copy.

## Tools

| Tool | Writes? | Purpose |
|---|---|---|
| `te2000_schema_ingest` | data folder | read Beckhoff's packages into the control schema (`add` keeps what is there); needed once per PC and after a TE2000 update |
| `te2000_schema_status` | no | which packages and versions are ingested |
| `te2000_schema_get` | no | one control: every attribute (exact name, type, default, bindable), events, functions |
| `te2000_schema_search` | no | find controls, attributes, value types and functions (with the parameters a Function action passes) by keyword |
| `te2000_type_get` | no | JSON shape of a value type (Color, Padding, BoxShadowList, ...) |
| `te2000_project_context` | no | everything about an existing project before building for it, in one call: versions, the size new pages are shown at, pages, navigation, user controls with parameters, languages and missing keys, themes, the project's functions, code-behind, bound symbols, ids (`sections` to ask for some) |
| `te2000_scan_project` | no | TE2000 version, pages, regions, duplicate ids, pages missing from the .hmiproj |
| `te2000_lint_files` | no | schema-driven check of existing pages (`offset` / `limit` to read on) |
| `te2000_build_page` | only with `write=true` | one spec -> one page (a user control also gets its parameter file) |
| `te2000_apply_bundle` | only with `write=true` | the engine: one bundle -> every file, checked together, all or nothing |
| `te2000_house_theme` | no | the house palette as a `theme` section for a bundle |
| `te2000_binding_manifest` | no | every binding expression in the given pages (`offset` / `limit` to read on) |
| `te2000_examples_status` | no | example sources: pages, controls, control types |
| `te2000_find_examples` | no | controls by type, by attribute they set, by text in values / JSON; with licence |
| `te2000_example_get` | no | a real page or one control of it as a spec; says what was lost and whether it rebuilds identically |
| `te2000_pattern_list` / `te2000_pattern_get` | no | named reusable pieces: Beckhoff pages, house patterns, your own |
| `te2000_pattern_save` | data dir only | save a spec / bundle as a user pattern (unverified until a human marks it; a bundle is checked in every section; a verified pattern is not replaced) |
| `te2000_design_check` | no | house design rules in three profiles |
| `tf1800_scan_files` / `tf1800_find_elements` / `tf1800_diff_files` | no | read, search and diff `.TcVIS` files; known members are named |
| `tf1800_member_map` | no | what is known about a member id or property path, with its evidence level |
| `tf1800_probe_sheet` / `tf1800_probe_check` | no | the values to type in TcXaeShell, which member holds each in the saved file, and whether `--save` would accept the file |
| `te2000_lessons_list` / `te2000_lessons_add_pending` | pending only | mistake log; never changes a rule |

After a page is written without registration, add it to the project in the Solution Explorer
(Add > Existing Item); the tools say so when a file is not listed in the `.hmiproj`.

**Size of the answers.** A tool result is at most 60,000 characters. A longer list is shortened and the answer
says how many items it shows of how many (`truncated` in JSON, a last line in markdown). A spec or a bundle
(`te2000_example_get`, `te2000_pattern_get`) is never shortened: above the limit the call is refused and says
how to ask for a part. `te2000_build_page` and `te2000_apply_bundle` leave the text of what they wrote out of
the answer above 30,000 characters and name the file instead.

## Patterns

`te2000_pattern_list` shows three kinds:

* **beckhoff**: pages and controls from Beckhoff's samples (alarm list, recipe pages, settings page, data grid
  with paging / filtering, region with content switching, status lamp driven by a BOOL, user-control faceplates).
  Written by the Designer. With Beckhoff's Controls and Framework packages ingested they rebuild identically.
* **house**: card, KPI tile, and a two-stage dosing valve (user control + page that uses it twice). Checked
  against the control schema and against the balanced design profile. **Not yet loaded in a Designer.**
* **user**: what you save with `te2000_pattern_save`. Marked verified only by a human:
  `twincat-visu-mcp pattern-verify <name>`.

## Design check

`te2000_design_check` (command line: `twincat-visu-mcp design <folder> --profile strict|balanced|showcase`).
House rules, not a standards certificate:

| Rule | strict | balanced | showcase |
|---|---|---|---|
| TOUCH: smallest operable control | 48 px / 12 mm | 40 px / 10 mm | 32 px / 8 mm |
| FONT: smallest text | 14 px | 12 px | 10 px |
| CONTRAST: text against its background (large text) | 7 : 1 (4.5) | 4.5 : 1 (3) | 3 : 1 (3) |
| BOUNDS: control reaches beyond its parent | warning | warning | warning |
| OVERLAP: two operable controls overlap | warning | warning | note |
| RESERVED: alarm red / amber as a fixed colour | warning | note | off |
| DECOR: gradients, box shadows | warning | note above 2 layers or 24 px blur | off |
| PALETTE / TYPE: distinct strong colours / font sizes | 4 / 4 | 6 / 6 | off |

The contrast ratio is the one WCAG 2.x defines; 4.5 / 3 is its AA level, 7 / 4.5 its AAA level. The millimetre
minimum applies when you give the panel's diagonal and resolution, and only holds when the HMI is shown unscaled.
Everything else is our own judgement; change it in `<data dir>/te2000.design.user.json`.
The check counts what it cannot see (sizes in % or by anchors without a page size, theme colours, bound values).

Calibration on the 641 public 1.14 pages, balanced profile: TOUCH on 143 pages (the Designer's default control
sizes are small), BOUNDS on 20, CONTRAST on 9, FONT on 11, OVERLAP on 8.

## Linter calibration

Calibrated on 641 Designer-written TE2000 1.14 pages from 51 public repositories (160 of them Beckhoff's own):
616 pages have no ERROR; the rest are real defects (quote-wrapped values, unknown attributes, unclosed markup).
Three checks were dropped or relaxed because the Designer itself violates them: "-unit without value",
"read-only attribute set", and Beckhoff's own "required / no extra keys / no null" in value-type schemas.
Trigger blocks are checked for structure only: Beckhoff's TriggerList schema does not match Designer output.

Page -> spec -> page on the same 641 pages (with only Controls and Framework ingested): 411 come back
identical, 204 are blocked (controls from packages not ingested), 24 are rejected for real defects, 2 differ
(both through corrupt attribute names in the source).

## Human-only commands

    twincat-visu-mcp schema-ingest [--add] <folder>...
    twincat-visu-mcp schema-status
    twincat-visu-mcp backups [--project <name>]                 backup runs: what each run replaced and created
    twincat-visu-mcp restore <run folder> [--remove-created]    put the files of one run back
    twincat-visu-mcp context <project folder> [--section pages] [--json]   the project context (te2000_project_context)
    twincat-visu-mcp check <file-or-folder>...                  lint from the command line
    twincat-visu-mcp design <file-or-folder>... --profile ...   design check from the command line
    twincat-visu-mcp apply <bundle.json> --project <folder> [--write] [--overwrite] [--register]
    twincat-visu-mcp examples                                   list the example sources
    twincat-visu-mcp examples-fetch <folder> [--category te2000|tf1800] [--version 1.14] [--limit N]
    twincat-visu-mcp patterns
    twincat-visu-mcp tf1800-map                                 what the TF1800 member map knows
    twincat-visu-mcp tf1800-probe <file.TcVIS> --sheet rectangle [--save]
    twincat-visu-mcp pattern-verify <name>                      after the pattern has loaded in the Designer
    twincat-visu-mcp lessons
    twincat-visu-mcp lesson-promote L12                         INFERRED evidence becomes 'suspected', never a rule
    twincat-visu-mcp lesson-reject L12

(From the repository without installing: `python -m twincat_visu_mcp <command>`.)

## Tests

    run-tests.cmd                                     every test, step-by-step progress, log in test-results.txt
                                                      (fetches Beckhoff's packages from nuget.org the first time)
    run-tests.cmd -Packages "C:\...\Packages"          the real-package tests against your project's packages instead
    run-local-ci.cmd                                  the full local CI run (below), log and reports in local-ci\
    controls\run-3d-tests.cmd                         unit tests of the 3D control in your browser

`run-tests.cmd` starts `run-tests.ps1` (Windows blocks .ps1 files by default). The runner uses a virtual
environment in `.venv`, or a local `.deps` folder when the Python on the PC cannot create one; it never
installs into the Python itself. The unit tests use a small synthetic package tree, so they need nothing
from Beckhoff. Step 5 runs the JavaScript tests of the 3D control when Node.js is installed.

**State of the tests in 0.6.1:** 2,144 Python tests and 497 JavaScript tests, all of them run on GitHub Actions
(Windows, Python 3.11) with every push. **No test may be skipped:** `tests/conftest.py` reports a skipped test as
failed, and the workflow checks the result file once more. The tests against Beckhoff's real packages run there
too: `tools/fetch_test_packages.py` fetches Framework 14.3.500 and Controls 14.4.64 from nuget.org (pinned
versions, every file of each package checked; nothing from Beckhoff is kept in the repository). `run-tests.cmd` does the same on
the PC when no `-Packages` folder is given, and fails when Node.js is missing instead of skipping the 3D
control tests.

**GitHub Actions** (`.github/workflows/tests.yml`, Windows runners only): every push and pull request runs the
Python tests on 3.11 (the version on the reference PC) with line and branch coverage, and the 3D control's JavaScript tests on
Node.js 20. `te2000/formats.py` and `plugin/launch.py` must be covered 100 %, lines and branches; a third job checks the
marketplace and plugin files with `claude plugin validate`; the rest of the package is reported,
not gated. The tests against Beckhoff's real packages and the package sweep run there with the pinned packages.
During development, single functions were called by hand to check expected values, and that found and fixed
several bugs; it is not a test run. Expect a few failing tests on the first run and send `test-results.txt` back.

**Package sweep** (`tests/test_package_sweep.py`): goes through everything the given packages define instead of
chosen examples. Every control, attribute, event and function is in the index; every type the packages use and
every `$ref` inside a value type resolves; every default Beckhoff ships fits its type and reads back from its
attribute text; every visible control builds into a page with all of Beckhoff's defaults (each kind), the page
holds every accepted value and rebuilds identically; every bindable attribute takes a binding; every event works
in a trigger and in a code-behind handler, every control function in a ControlApiFunction action; every value in
Beckhoff's `.theme` files fits; every example page, pattern and example bundle passes. A failure lists every
offender by control and attribute. With `TWINCAT_VISU_SWEEP_REPORT=<file.json>` it writes what it checked and
every offender (and a `.md` beside it). Against Controls 14.4.64 / Framework 14.3.500 it finds nothing; three
slips in Beckhoff's own data are listed as notes. Against the reference project's packages (Controls 14.9.10,
Framework 14.7.23, BaseTemplate, Functions, ResponsiveNavigation, Alarm, EventLogger, RecipeManagement,
EcDiagnostics; 83 controls) every check holds as well; the general types BigInt, Locale, ProjectLocale and
TimeZone, used only by function descriptions of Functions 14.7.3, are not in the server's type table (a note:
nothing reads function descriptions yet).

**Local CI run** (`run-local-ci.cmd`, on the Windows PC): eight stages with progress and a summary, everything in
`local-ci\` (zip that folder and send it when something fails):

    1  Python and the test tools (.venv or .deps, as run-tests.cmd)
    2  the pinned packages from nuget.org
    3  the GitHub run, here: every test with coverage, the no-skip check and the coverage gate
    4  your project's packages (found inside -Project): real-package tests + package sweep against them,
       report in local-ci\sweep-project.md
    5  the 3D control's JavaScript tests (Node.js)
    6  the plugin's first start as Claude Code does it (tools/plugin_smoke.py): a copy of the plugin as a
       marketplace install has it, an empty dependency folder, an MCP handshake, the tool list, an ingest of
       your packages and a second start; 6a with your Python as it is, 6b with python -S (its own
       site-packages hidden, as on a PC whose Python has no mcp), where the launcher must install mcp and
       pydantic with pip --target (needs internet), and the pywin32 probe for review item 19
    7  the engine proof on a COPY of your project (tools/engine_proof.py, copy in _proof\): the proof bundle
       written with --register, linted and design-checked; the original is only read, so TcXaeShell may keep it
       open. Ends with the checklist for the Designer.
    8  summary

    run-local-ci.cmd -Project "C:\...\TcHmiProject6" -Packages "C:\...\Packages" -PluginPython "C:\...\python.exe"

**End-to-end test through Claude Code** (`tools/mcp-e2e-test.md`): a prompt that has Claude Code call every
tool, resource and human-only command against a second server instance with its own data folder, build and
save into a copy of the project, and write a report to paste back. First run (0.5.1): 119 calls, 117 passed.
Second run (0.5.2): 134 calls, all passed; its notes are fixed in 0.5.3.

`-Project` defaults to `TWINCAT_VISU_PROJECT`, else `%USERPROFILE%\OneDrive\Documents\TcXaeShell\TcHmiProject6`;
`-Packages` is found inside it; `-PluginPython` defaults to the `python` on PATH. Stage 7 writes into the HMI
project the `.sln` lists (backup copies of the project in the solution folder are left alone). Each run of
stage 7 makes a new copy in `_proof\`; delete old ones by hand.

Running the server from a `.deps` folder (no install): set `PYTHONPATH` to `<folder>\src;<folder>\.deps`
in the server's environment and start it with `python -m twincat_visu_mcp`.

## Known limits

* **No page built by this server has been loaded in a TE2000 Designer yet.** Everything rests on
  Designer-written files and Beckhoff's package definitions, which is strong evidence and still not a proof.
* **TF1800 is read-only.** A member id is the CRC-32 of the property's path (`m_StaticPosition.iX`), so ids
  can be named by hashing candidate paths; X, Y, width, height and angle are named that way, most colours and
  texts are not yet. Writing waits for probe files from TcXaeShell: `tf1800_probe_sheet` gives the values to
  type, `python -m twincat_visu_mcp tf1800-probe <file> --sheet <name> --save` stores what they prove.
* **The 3D control is not built or loaded in TwinCAT HMI Engineering**, and its speed on a CX9240 / CX8200 is
  unknown. Measure with `controls/webgl-probe.html` first.
* Controls from packages you have not ingested (BaseTemplate, your own framework controls) are reported as
  `TYPE` warnings and cannot be built until their package folder is ingested.
* Parameters of a hosted user control are checked for existence, not for their value type.
* Localisation files, code-behind, themes and framework controls are written from Beckhoff's 1.14 samples, but
  none has been loaded in TcXaeShell yet. Code-behind bodies are not compiled. The engine writes no server
  configuration.
* There is no render check: nothing looks at the page as a browser would draw it.

## Version history

* 0.6.1 (2026-12-06) Release gate: the Designer check verified, tested and scored; R1 scored on the real project
  (9/9). R1 through an agent is on the Pending list (ROADMAP, P1).
  * A folder with several project files below it means the one its `.sln` lists, when it lists exactly one:
    TcHmiProject6's solution folder holds two backup copies of the project, and `context`,
    `te2000_scan_project` and the engine refused it with "holds 3 projects".
  * `tools/engine_proof.py` 1.2 (stage 7 of `run-local-ci.cmd`): step 7 scores `te2000_project_context` on the
    copy of the real project after the bundle is written (R1 SCORE, 9 checks); step 8 checks that every
    `$schema` of the files written resolves (S2) and leaves `.twincat-visu-proof.json` in the copy.
  * `tools/designer_check.py <proof copy>`: after TcXaeShell opened, built and ran the copy, it checks the files
    (A1-A5: what TcXaeShell rewrote, the build's JavaScript, the page lists, the schema references) and asks
    the seven points only a person sees (M1-M7); one point each, PASS only at 12/12; writes designer-check.md
    and .json.
  * End-to-end prompt 1.3: B1 takes its page size from the context; report item 8 scores R1 (8 points).
  * Designer check, first scoring FAIL 9/12. M3: the engine proof made its theme of seven classes the active one,
    and every Beckhoff control in TcHmiProject6 lost its Base-Dark look (light grids, user lists and breadcrumbs
    in a dark page, labels cut off). A bundle's theme now goes into the project's active theme by default: its
    classes are merged into that theme's `.theme` file (a class already there with other values is kept and
    warned), `activeTheme` is left alone, and a style sheet is added only when the section has CSS. `"into":
    "own"` is the earlier theme of its own; activating it warns. The R1 theme check (engine proof 1.3) asks that
    the classes are in the active theme and that the active theme did not change - 1.2 asked that the bundle's
    theme was active, and scored the cause of the failure as a pass. `te2000_house_theme` takes `into`.
  * `tools/designer_check.py` 1.1: without a folder it scores the newest proof copy in `_proof`; a comma after
    y / n is not part of the note; M3 asks for readable, uncut texts as well as the house colours.
  * `tools/engine_proof.py` 1.3 copies a project TcXaeShell has open: a file in `.engineering_servers` that the
    running HMI engineering server holds (`TcHmiSrv.lock`) is left out and named; 1.2 stopped with "Permission
    denied" and a OneDrive hint. A project file held open stops the proof with what to close.
  * `tools/designer_check.py` 1.2: A4 looks for the build's JavaScript in the whole copy, as it said it did (1.1
    looked only inside the HMI project folder, and the first scoring failed A4 while the Reset handler ran in
    Live-View); without it, A4 names the .js files the build did write, or says it wrote none.
  * Designer check, second scoring 10/12 (M3 and M7 passed). A4: TcXaeShell built the copy and wrote no
    JavaScript - the `.ts` went to `bin` as content, and the `tsconfig.json` the build made listed nothing but the
    framework's `TcHmi.d.ts`. In the public projects 51 of 55 TypeScript files of a project file are in "files" of
    `tsconfig.tpl.json` and `tsconfig.json` (all 24 of the ES2022 projects). The engine (1.10) now puts a `.ts`
    code-behind file there (a configuration edit, like `tchmiconfig.json`); a project without the template is
    warned, a tsconfig file with comments stops the bundle. The engine proof (1.4) checks it before the Designer
    step and keeps both files in its record; designer_check 1.3 says, when A4 fails, whether the build's
    `tsconfig.json` lists the file. M5: Live-View has no language switch, so the proof page has EN / DE buttons
    (`SetLocaleEx`; checked against Functions 14.7.3: one parameter, the context added by the framework). M6
    asks for the Network tab as well: two scorings passed M6 while no JavaScript of the handler existed.
* 0.6.0 (2026-12-06) Roadmap R1: the project context.
  * `te2000_project_context` (and `context <folder>` on the command line): one call gives what an agent needs
    before it builds for an existing project - project file, versions and whether the ingested schema matches,
    the size new .content pages are shown at, the Packages folder new files point to, every page (size,
    controls, id prefix, whether the project file and the tchmiconfig page lists have it), navigation (regions,
    which control opens which page, pages nothing opens, pages opened that do not exist), user controls with
    parameters and hosts, languages and the keys each lacks, themes and their classes, code (dependency files,
    the project's own functions with their parameters, code-behind handlers and `Controls.get`), the server
    symbols the pages bind to, ids. Each section can be asked for alone; long lists stop at 150 lines.
  * Run over the 194 public projects before release: 192 read, 2 refused (two project files in one folder),
    none failed; the longest text 55,774 characters (a project with 1,130 pages), under the output budget.
    The page size is given only when every region the views show content in has a fixed pixel size (28 of
    192): a 250 x 250 numpad region beside anchored main regions was taken for the page size by the first
    version.
  * `te2000_schema_search` finds the functions of the ingested packages by name or description, with the
    parameters a Function action passes (`ctx` left out, `?` after an optional one, `...` before a rest
    parameter). Before, nothing told an agent which functions exist.
* 0.5.5 (2026-12-06) Engine stability S5 and S6 (ROADMAP).
  * A trigger's Function action is checked against the function descriptions (`*.function.json`) of the
    ingested packages and of the project: fewer parameters than the function requires, more than it takes, a
    name that differs from a known function's name in letter case alone, or a full name in a namespace whose
    functions are known but which is not among them (an invented `TcHmi.Functions.Beckhoff.FormatNumber`) is a
    REF warning. A `ctx` argument (ContextReference) is not counted, a Function object outside the trigger list
    (formatter, row classes provider) is not checked, and a name in a namespace nothing describes is left
    alone. Measured on the 761 trigger Function actions of the public projects against the function
    descriptions of TcHmiProject6's packages (Functions 14.7.3: 60; BaseTemplate, Controls: one each) and each
    project's own: none of the 301 calls into the packages warned; 4 of the 399 calls into a project's own
    functions did, each a real mismatch; the name rule 12 times, all in "Neuer Ordner" (new folder) copies of
    user controls calling functions their project does not describe.
  * `te2000_schema_ingest` reads the function descriptions of the packages; a package that holds only functions
    (`Beckhoff.TwinCAT.HMI.Functions`) is added to an ingested schema with `add`. Schema status and ingest show
    each package's function count.
  * `plugin/launch.py install-deps [folder]` installs `mcp` and `pydantic` into the plugin's data folder ahead
    of Claude Code's first start (see "Install as a Claude Code plugin").
  * The package sweep runs the Function actions of the built-in examples through the engine's rule.
* 0.5.4 (2026-12-06) Engine stability S1-S4 (ROADMAP), the Designer questions answered from the public projects.
  * With `register_in_project` every page of a bundle is also listed in `tchmiconfig.json` "content",
    "userControls" or "views", in the entry form the Designer writes; it lists every page there.
  * Schema references of new `.localization`, `.theme` and `.usercontrol.json` files reach the Packages folder
    that is really on disk (solution level in TcHmiProject6), not `<project>/Packages`.
  * A file held open by another program stops the run with its name and what to do; nothing is kept.
  * `te2000_scan_project` checks the code-behind files against the pages: a handler or `Controls.get` for a
    control that is on no page is a note.
* 0.5.3 (2026-12-06) Notes of the second end-to-end test through Claude Code (134 calls, none failed).
  * `te2000_schema_search` gives the total and says how to see the rest; its JSON is now
    `{"total", "more", "hits"}` instead of a bare list.
  * The binding manifest shows how often an expression is used (`(2x)`) in markdown as well.
  * `te2000_house_theme` refuses an invalid theme name instead of returning it with a "problems" line.
  * `te2000_pattern_save` says when it replaced an earlier user pattern of the same name.
  * A path that does not exist is named in the server's words (lint, design check, binding manifest, and the
    `check` / `design` commands), not as `[Errno 2]`.
  * `tf1800_member_map` says when nothing matches and how many entries it did not list.
  * `te2000_scan_project`'s refusal of a folder with several projects names its own parameter, `root`.
  * `te2000_pattern_get` says what `id_prefix` leaves as it is in a bundle (root ids, file names, bundle name).
  * `restore` names the later runs that wrote the same file again.
  * The design check's coverage counts texts whose colour comes from the theme, a class or a binding.
  * Not changed: pattern_get still renames only control ids in a bundle (the caller names the files); the
    linter does not read code-behind files, so a handler for a control that is no longer on any page is not
    reported.
* 0.5.2 (2026-12-06) Findings of the first end-to-end test through Claude Code (`tools/mcp-e2e-test.md`).
  * Every answer is sent once. SDKs from 1.10 on also sent each answer as structured content
    `{"result": "<the same text>"}`: a client showed JSON inside JSON, and every answer was twice as long.
  * `te2000_scan_project` takes one project per call, as the engine does: a solution folder with backup copies of
    the project is refused, and pages of another project below the one scanned are left out (the test scanned
    TcHmiProject6's solution folder and got 27 duplicate ids that were not there).
  * The theme style sheet no longer names the bundle: the house theme from a second bundle is "unchanged", not a
    one-byte replacement that needed overwrite.
  * The binding manifest lists an expression once per control and attribute, with `uses` (a Condition trigger
    names it in its test and its branches).
  * Messages: "600" for FontWeight says it is not one of the names (was "expected string, got number"); a bundle
    with only framework controls no longer says "no .hmiproj found"; an empty lesson list says so; "already
    exists"; the "not listed" note says when it shows only the first 8 names.
  * `run-local-ci.ps1` 1.2 and `run-tests.ps1` 1.5: every pytest run gets its own `--basetemp` under
    `%TEMP%\twincat-visu-pytest`. pytest's clean-up of `%TEMP%\pytest-of-<user>` raised "Access is denied" on
    its `pytest-current` link after every test had passed, and the run read FAIL. The local CI now says whether
    tests failed (each one named) or pytest failed after the last test.
* 0.5.1 (2026-12-06) Local CI run and package sweep.
  * `run-local-ci.cmd`: the GitHub run, your project's packages, the plugin's first start and the engine proof
    on a copy of the project, in one run on the PC (Tests section).
  * `tests/test_package_sweep.py`: every corner of the packages it is given (Tests section);
    `tools/plugin_smoke.py`, `tools/engine_proof.py` and their tests.
  * Builder: an empty text for a property whose type does not take one is left out with an INFO `EMPTY`
    finding (the control keeps its default), as the linter and the page-to-spec conversion already treat it.
    Before, the build was refused, also for Beckhoff's own default `TcHmiImage src=""`; the sweep found it.
  * `run-tests.ps1` 1.4 runs the sweep with the real-package tests.
  * `tools/engine_proof.py` takes the HMI project the `.sln` lists (`--hmi-project` to choose); the sweep makes
    control ids from full names (two packages of the reference project both have a `TcHmiBreadcrumb`).
  * Plugin launcher 1.2 (review item 19): the `.pth` files of the dependency folder are read
    (`site.addsitedir`), as Python does for its site-packages and `pip --target` does not. On Windows
    `import mcp` imports `pywintypes`, which pywin32 provides only through its `pywin32.pth`. The first local
    run on the reference PC could not show it: its Python has mcp itself, so nothing was installed; stage 6b
    now hides the Python's own site-packages to try the install path.
* 0.5.0 (2026-12-06) Fixes from the adversarial review of 0.4.0 (`reviews/2026-12-06-adversarial/`), in three
  batches. No new capability; what a clean result means has changed.
  * A project cannot be damaged by a second run: replaced files are copied to one folder per run in the data
    folder (`backups`, `restore`), a failed run puts everything back, project-file entries are escaped the way
    the Designer writes them, one HMI project per call, writes only inside that project.
  * A clean plan means more: an expression counts only when it is the whole value; objects without a known
    key, integers out of range and trigger actions without their required keys are errors; references to
    controls, functions and files that exist nowhere, and pages that host a replaced user control, are
    warnings; code-behind events come from the framework's own list.
  * `te2000_schema_ingest` (a plugin-only install could not ingest); one package version is read whole.
  * Every tool result is held to 60,000 characters and says what it left out; a spec or bundle is refused
    whole instead of shortened; lint and manifest take `offset` / `limit`; the four tools that replace
    something carry `destructiveHint`.
  * Design check: one TOUCH line per control type and size (783 lines instead of 3,191 on the public pages),
    contrast measured against the card under the text, overlap no longer skipped for visible controls.
  * `tf1800-probe --save` refuses a file that does not prove the sheet (position and size, element type,
    known paths, roles already stored).
  * 3D control: draws less often when a picture takes too long, refuses an STL by size before reading it,
    forgets a touch when the page is switched, draws again when the WebGL context is back.
* 0.4.0 (2026-12-05) TF1800 member ids decoded: an id is the CRC-32 of the property path, proven on the
  type-node trees of 818 public files. Member map with evidence levels (DECODED, DICTIONARY, INFERRED from
  the corpus; PROBE, DIFF, DESIGNER from TcXaeShell), built by `tools/tf1800_build_map.py`. Scan and diff
  name known members. Probe sheets and `tf1800-probe` turn a visualisation saved with typed values into
  PROBE evidence. `ROADMAP.md` added.
  Four more TE2000 formats in the engine (`te2000/formats.py`): `.localization` (with the LOC check of
  `%l%KEY%/l%`), code-behind ES modules (CODE check of events), themes (`te2000_house_theme`) and framework-control
  skeletons, with their project-file, `tchmiconfig.json` and `Manifest.json` entries. GitHub Actions workflow on
  Windows runners with a 100 % coverage gate on `formats.py` and `plugin/launch.py`. The repository is a Claude Code
  plugin marketplace (`disectron-hmi`, plugin `twincat-visu`).
* 0.3.1 (2026-12-05) `examples-fetch` failed for every repository on the first Windows run: `git checkout`
  of selected paths could not create folders ("cannot create directory at '...': Directory not empty").
  The cause inside Git for Windows was not established. The download no longer lets git write a working
  tree: it reads the wanted files from git's object store and writes them itself. A file whose name Windows
  cannot store is left out instead of failing its repository, and every failure is logged in full to
  `fetch-log.txt` in the destination folder. The example search skips dot-folders.
* 0.3.0 (2026-12-05) The engine (`te2000_apply_bundle`, `apply`): one bundle to every HMI file, all or
  nothing, with user-control parameter files and optional project-file entries. Example search over real
  pages with licence per hit, `examples-fetch` for the public repositories, page-to-spec with a rebuild
  check, id re-prefixing. Pattern library (Beckhoff, house, user). Design check with three profiles. First
  TF1800 tools (read, search, diff). Scene3d framework control with unit tests, demo and panel test in
  `controls/`. Found on the way: every user control needs a `.usercontrol.json`, which 0.2 did not write.
* 0.2.3 (2026-12-05) Prepared for GitHub: install-from-repository instructions, corpus tools under
  `tools/corpus`, `.gitattributes`. No change to the server code.
* 0.2.2 (2026-12-05) First scan of a real project: the package list came back empty because 1.14 projects
  keep it in `packages.config`, not in the `.hmiproj`. Fixed; `te2000_scan_project` now also says whether the
  ingested schema matches the project's package versions.
* 0.2.1 (2026-12-05) First run on Windows: 610 of 611 tests passed; the one failure was a test that
  looked at the wrong folder (fixed). Test runner falls back to `.deps` when `python -m venv` fails;
  `run-tests.cmd` added.
* 0.2.0 (2026-12-05) Schema-first rebuild for TE2000 1.14. Removed the L1-L11 rule set, the four-control
  generator, the hand-maintained registry and the corpus manifest. Works with MCP SDK 1.x and 2.x.
* 0.1.0 (2026-10-18) First version.
