# Verdict — adversarial review of twincat-visu-mcp 0.4.0

Date 2026-12-06. Code state: `release/0.4.0` at `05ce7ae` (0.4.0 plus the removal of the folder restriction).
Records: `problem.md`, `r1/seatA-E.md`, `facts.md`, `r2-instructions.md`, `r2/seatX.md`, `r2/seatY.md` in this folder.

## How it was done

- Round 1: five reviewers, each alone, each with a different lens (write path; untrusted input; fidelity to
  Beckhoff's files; tests and tool surface; the server as a whole against the goal "best possible HMI output").
- The moderator re-ran the claims (`facts.md`, 41 rows): 33 verified by re-running or independent scripts,
  3 verified by a second reviewer only, 5 open because they need the Windows PC or TcXaeShell.
- Round 2: two reviewers attacked the round-1 findings, the proposed fixes and the consensus, measured the
  proposed stricter checks against 2,533 real pages, and looked where nobody had.
- Limits: all reviewers are Claude models (two different ones), not two vendors. Nothing was run on Windows
  or in TwinCAT HMI Engineering. No test suite was run.

Raw findings: 73. Distinct defects after merging: about 45.

## The short version

1. **The engine can damage a project today, with an honest agent and no hostile input.** Passing the
   solution folder, a folder name with `&` or `(`, two controls in one folder, or iterating twice with
   overwrite each lose or misplace data, and the plan says ok.
2. **"0 problems" proves names and enums, nothing more.** 17 of 18 deliberately broken bundles planned clean,
   among them a write action without a target. A Stop button that does nothing passes.
3. **CI was green because the tests share the code's assumptions.** The synthetic schema lacks the real shapes;
   invented framework event names and a wrong naming rule sit in the module gated at 100 % coverage.
4. **For the goal (best possible screens) the cap is not the control catalogue.** It is: no reference
   checks, no view of the real project (symbols, user groups, images), no preview, no editing of existing
   pages, thin design rules, 14 patterns of which 3 are operator-HMI pieces.
5. **What held:** rebuild of real pages (1,965 of 2,467 corpus pages identical, the rest blocked by
   un-ingested packages or broken sources), 0 lint errors on Beckhoff's samples, theme keys, the user-control
   naming rule (1,165 of 1,165), the TF1800 writable entries, the .TcVIS parser against entity tricks, the
   GitHub downloader's path handling, packaging.

## Fix list, in order

Severity after the round-2 corrections. "Safe" = measured on real files, 0 or 1 false hits.

### Batch 1 — a project can be damaged (do first; all cheap except 5)

| # | Fix | Closes | Sev |
|---|---|---|---|
| 1 | One rule for `project_root`: a project file directly in it wins; exactly one below → use that folder and say so in the first plan line; several below → refuse and list them. Everything (pages, formats, registration) relative to that one folder | A-F4, B-F2 | HIGH |
| 2 | Project-file entries: MSBuild-escape then XML-escape on write; XML-unescape then percent-decode on read; ignore commented-out entries when locating; parse the result before writing | A-F1, B-F3, X-N3, A-F5 | HIGH |
| 3 | No output path twice in one plan (two controls one folder, two locales one file) | A-F6 | MEDIUM |
| 4 | Every write stays inside the project folder: `languages` paths (and must end in `.localization`, file must have `locale` + `localizedText`), `te2000_build_page` `relative_dir`, and the parameter file obeys `overwrite` | A-F3, B-F8, D-F7, A-F10 | MEDIUM |
| 5 | Backups: one folder per run outside the project (`<data>/backups/<project>/<UTC stamp>/…` + manifest), rollback copies and never consumes, config and registration writes inside the same rollback, `OSError` reported as a tool error, a restore command | A-F2, B-F4, D-F1, E-F2, A-F7, D-F4 | HIGH |

### Batch 2 — a clean plan must mean something

| # | Fix | Closes | Sev |
|---|---|---|---|
| 6 | Trigger actions: required keys per action type as ERROR (safe); older Condition shape accepted with WARN | C-F3, E-F1 | HIGH |
| 7 | Reference pass against project ids + bundle ids, as WARN: `%ctrl%` ids, `control` of ControlApiFunction, event ids, content / user-control / image paths in values | E-F1, E limit 1, A-F8 | HIGH |
| 8 | Objects with no known key are an ERROR (safe); integer IEC types are integers with ranges; a binding must be the whole value in attributes and typed values (not inside trigger JSON) | D-F6, C-F10, C-F1 | MEDIUM |
| 9 | Framework events read from the framework's own Description.json; the hard-coded list goes | D-F2 | HIGH |
| 10 | Patterns and user controls: `prefix_ids` renames `control`; parameter flags (`allowSymbolExpressionsInObject`, `visible`, `virtualRights`) carried; a parameter named like a host property is refused; host keys must look like attribute names; parameter file included in the rebuild check | C-F6, E-F3, X-N1, C-F2, B-F9 | MEDIUM |
| 11 | First day: lint without schema says so in the headline; the "ingest first" message names a command that works with the plugin and the folder it looks in; ingest takes one version per package whole and can add to the index; data-folder files read BOM-tolerant, errors name the file, override values validated | D-F5, D-F9, X-N2, Y-F5, X-N4, Y-F4 | MEDIUM |
| 12 | Generated text: `<` escaped in JSON blocks; descriptions sanitised before going into comments; control attribute / function names checked against base members by property name; validators use full match; the bracket check becomes a warning | B-F1, B-F5, D-F3, C-F8, B-F10, D-F15 | MEDIUM |

### Batch 3 — after that

| # | Fix | Closes |
|---|---|---|
| 13 | Design check precision before coverage: overlap rule only skips Collapsed / Hidden; contrast uses the box under the text; calibrate TOUCH (76 % of its corpus warnings); "no page files found" | C-F4, C-F5, E-F11, Y consensus 4 |
| 14 | Tool surface: output budget with "N more" in every tool, lower defaults for TF1800 scans; `destructiveHint` on the three writers; stale descriptions; INFO lines shown; `te2000_type_get` no silent cut | D-F8, D-F14, E-F4, E-F7 |
| 15 | `te2000_pattern_save` checks all bundle sections and does not replace a verified pattern | D-F10 |
| 16 | Theme check against every control that has the property | C-F11, D-F11 |
| 17 | TF1800 `--save`: refuse unless position and size are all found, element type matches the sheet, path and role agree; show what the map had | Y-F3 |
| 18 | Scene3d before the first panel: back-off when drawing cannot keep up, byte limit before reading an STL, pointers cleared on detach, redraw after context restore | Y-F1, Y-F2 |
| 19 | Launcher: `site.addsitedir` for the dependency folder — only after the first plugin start on the Windows PC shows whether `import mcp` fails | B-F13 |
| 20 | Tests: a "real shapes" fixture (Symbol types, allOf, framework events), a stdio test without ROOTS, one through `plugin/launch.py`, overwrite-twice, config-write failure | D (all) |

### Not to be fixed (both round-2 reviewers, with reasons in their reports)

C-F9 (JSON as attribute text: no runtime evidence), C-F13 (docstring only — corrected with the next edit),
B-F11 (downloader bounds: human-run, fixed list), B-F12 read side (follows from the no-restriction decision),
A-F9 (plan/apply race), B-F7 beyond a cheap iterative walk, renaming tool parameters (breaks the skill),
B-F6 as proposed (flags Beckhoff's own patterns; only a "third-party text" line and a narrow WARN).
E-F6 and C-F14 wait for the first Designer load.

## Capability gaps against the goal (features, not defects)

Ranked by how much they lift the output, from reviewer E's three built screens and its capability table:

1. Reference and required-key checks (items 6 and 7 above) — the largest single gain.
2. Project context, read-only: PLC / server symbols (from a symbol list or the server config), user groups,
   images, keyboard layouts, recipe types, internal symbols, localisation keys — with WARN in the plan.
3. Preview: a wireframe (HTML / SVG from the layout the design checker already computes) the agent can look at.
4. Editing: read a project page as a spec; list ids on disk that the spec lacks before replacing.
5. Operator-HMI patterns (about ten): app shell with navigation, command bar, confirm dialog, state
   indicator, parameter row, gauge, trend, login, alarm banner; house theme classes for inputs, grids, popups.
6. Design guidance: a real design section in rules.md, palette conformance, command adjacency / confirmation,
   colour-only state, default level showing what was not checked.
7. Schema tools: compact output (no inherited repeats, enums shown, refs resolved); example search ranked
   (Beckhoff and licensed first, one hit per repository, version on each hit).
8. Project layer: internal symbols, user functions, themed resources, start-up / login page — each only after
   a Designer load shows the engine's edits to tchmiconfig.json survive.
9. BaseTemplate / navigation packages ingested (blocks 34 of 66 Beckhoff sample pages today).

## Open until checked on the Windows PC / in TcXaeShell

| What | How to settle it |
|---|---|
| Plugin first start: does `import mcp` work after `pip --target`? | install the plugin; if it stops with "still cannot be imported", item 19 |
| Locked or read-only tchmiconfig.json during registration | run the engine-proof script with the project open in TcXaeShell (on a copy) |
| Does the Designer need / regenerate the `content[]`, `userControls[]`, `views[]` lists? | engine-proof step 8 |
| Does a JSON block with `<!--` break TcHmi's own loader as it breaks Chromium? | one hand-made page in Live-View |
| Bare `python` resolved from the session folder | start Claude Code in a folder holding a `python.cmd` |

## Decisions

Answered on 2026-12-06 and recorded in `README.md` (D1-D4, L1-L6). The gate is closed.
