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
| 1 | pushed (`b49306f`) | one project per plan, project-file escaping, write confinement, run-folder backups, single rollback |
| 2 | built; delivered as a zip for the push from the PC | whole-value bindings, object key rule, integer ranges, required trigger keys, one-version ingest with `add`, `te2000_schema_ingest`, real framework events, REF and host PARAM warnings, comment-safe generated text, member collisions of a control, launcher passes arguments on |
| 3 | open | design-check precision, output budgets, annotations, TF1800 `--save` guards, Scene3d, fixtures with real shapes |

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

