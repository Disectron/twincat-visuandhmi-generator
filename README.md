# twincat-visu-mcp

MCP server for TwinCAT **visualisation** work. Backend `te2000` (TE2000 / TF2000 HMI, built for TE2000 1.14)
is implemented; `tf1800` (PLC HMI / WebVisu) is a reserved placeholder.

Python 3.10+, stdio transport, works with MCP Python SDK 1.x and 2.x.
Documentation lookup (InfoSys) and PLC access are deliberately not here: use your other servers for those.

## Idea

The server does not guess TE2000 markup. It takes its knowledge from three places, strongest first:

1. **Pages you have loaded in the Designer** (and real Designer errors).
2. **Designer-written pages**, above all Beckhoff's own samples: they decide how a file is written.
   14 of them are in `tests/golden` as reference files.
3. **Beckhoff's package definitions** on your PC (`Description.json` per control, `Types.Schema.json`):
   the catalogue of every control, attribute, value type, event and function. You ingest them once.

Claude never writes page markup by hand. It writes a **spec** (controls + properties); `te2000_build_page`
checks every control and property against the catalogue and writes the file the way the Designer does.

## Install from GitHub (Claude Code, Windows)

The repository is run in place: clone it, let the test runner fetch the libraries into a local `.deps`
folder, ingest your Beckhoff packages, register the server. Nothing is installed into your Python.

    git clone https://github.com/Disectron/twincat-visuandhmi-generator.git D:\twincat-HMIgeneration-server
    cd D:\twincat-HMIgeneration-server
    run-tests.cmd -Packages "C:\path\to\YourHmiProject\Packages"

Then, in PowerShell:

    $dst = "D:\twincat-HMIgeneration-server"
    $env:PYTHONPATH = "$dst\src;$dst\.deps"
    $env:TWINCAT_VISU_DATA = "$dst\_data"
    python -m twincat_visu_mcp schema-ingest "C:\path\to\YourHmiProject\Packages"
    claude mcp add twincat-visu --env "PYTHONPATH=$dst\src;$dst\.deps" --env "TWINCAT_VISU_DATA=$dst\_data" --env "TWINCAT_VISU_ROOTS=C:\path\to\your\HMI\projects" -- python -m twincat_visu_mcp

If the runner used a virtual environment (`.venv`) instead of `.deps`, register `.venv\Scripts\python.exe`
as the command and leave `PYTHONPATH` out.

**Update:** `git pull`, then `run-tests.cmd`, then restart Claude Code. `.deps` and `_data` are not touched.

Alternative for a normal Python: `pip install git+https://github.com/Disectron/twincat-visuandhmi-generator.git`
and start the server with `twincat-visu-mcp`.

## Settings

* `schema-ingest` takes the folder that holds `Beckhoff.TwinCAT.HMI.Framework.*` and
  `Beckhoff.TwinCAT.HMI.Controls.*` (add BaseTemplate, ResponsiveNavigation, ... the same way).
  Run it again after every TE2000 update. Nothing from Beckhoff's packages is shipped with this server.
* `TWINCAT_VISU_ROOTS` has no default: with it unset every file tool refuses. Several folders: separate with `;`.
* `TWINCAT_VISU_DATA` holds the ingested schema, lessons and your house-style overlay. Default `~/twincat-visu-mcp-data`.
  Use the same value for `schema-ingest` and for the server.

## Tools

| Tool | Writes? | Purpose |
|---|---|---|
| `te2000_schema_status` | no | which packages and versions are ingested |
| `te2000_schema_get` | no | one control: every attribute (exact name, type, default, bindable), events, functions |
| `te2000_schema_search` | no | find controls, attributes, value types by keyword |
| `te2000_type_get` | no | JSON shape of a value type (Color, Padding, BoxShadowList, ...) |
| `te2000_scan_project` | no | TE2000 version, pages, regions, duplicate ids, pages missing from the .hmiproj |
| `te2000_lint_files` | no | schema-driven check of existing pages |
| `te2000_build_page` | only with `write=true` | spec -> page; rejects unknown properties and wrong values; `.bak` on overwrite |
| `te2000_binding_manifest` | no | every binding expression in the given pages |
| `te2000_lessons_list` / `te2000_lessons_add_pending` | pending only | mistake log; never changes a rule |

After `te2000_build_page` writes a new file, add it to the project in the Solution Explorer
(Add > Existing Item); the tool says so when the file is not listed in the `.hmiproj`.

## Linter calibration

Calibrated on 641 Designer-written TE2000 1.14 pages from 51 public repositories (160 of them Beckhoff's own):
616 pages have no ERROR; the rest are real defects (quote-wrapped values, unknown attributes, unclosed markup).
Three checks were dropped or relaxed because the Designer itself violates them: "-unit without value",
"read-only attribute set", and Beckhoff's own "required / no extra keys / no null" in value-type schemas.
Trigger blocks are checked for structure only: Beckhoff's TriggerList schema does not match Designer output.

## Human-only commands

    twincat-visu-mcp schema-ingest <folder>...
    twincat-visu-mcp schema-status
    twincat-visu-mcp check <file-or-folder>...      # lint from the command line
    twincat-visu-mcp lessons
    twincat-visu-mcp lesson-promote L12             # INFERRED evidence becomes 'suspected', never a rule
    twincat-visu-mcp lesson-reject L12

## Tests

    run-tests.cmd                                     # unit tests, step-by-step progress, log in test-results.txt
    run-tests.cmd -Packages "C:\...\Packages"          # plus tests against Beckhoff's real packages

`run-tests.cmd` starts `run-tests.ps1` (Windows blocks .ps1 files by default). The runner uses a virtual
environment in `.venv`, or a local `.deps` folder when the Python on the PC cannot create one; it never
installs into the Python itself. The unit tests use a small synthetic package tree, so they need nothing
from Beckhoff.

Running the server from a `.deps` folder (no install): set `PYTHONPATH` to `<folder>\src;<folder>\.deps`
in the server's environment and start it with `python -m twincat_visu_mcp`.

## Known limits

* Controls from packages you have not ingested (BaseTemplate, your own framework controls) are reported as
  `TYPE` warnings and cannot be built until their package folder is ingested.
* Parameters of a hosted user control are not checked yet.
* The builder does not edit the `.hmiproj`; adding the new page to the project is a manual step.
* Not yet rebuilt on the new core: example search over the public corpus, the pattern library, design-rule
  checks (touch size, contrast, alarm colours), the render check, the 3D control and the TF1800 backend.

## Version history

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
