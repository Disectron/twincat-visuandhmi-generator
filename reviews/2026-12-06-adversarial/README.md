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
