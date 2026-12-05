# Round 2 — cross-attack

Read, in this order:
1. /home/claude/twincat-visu-mcp/reviews/2026-12-06-adversarial/problem.md   (rules: read-only on the repo, no pytest, snippets only in your scratch folder; set PYTHONDONTWRITEBYTECODE=1)
2. .../r1/seatA.md, seatB.md, seatC.md, seatD.md, seatE.md   (round-1 reports of five seats)
3. .../facts.md   (what the moderator re-ran; VERIFIED rows are settled as behaviour — you may still attack their SEVERITY or their FIX)

Your job is to attack the panel's output, not the code afresh. Deliver, as your final message (markdown only):

## 1. Kill shots on findings
For every round-1 finding you think is wrong, overstated or understated: `<seat>-F<n>: KILL | DOWNGRADE to X | UPGRADE to X` plus a concrete reason (a timeline or input showing it cannot happen / happens more easily / hurts less or more). Check claims that are not VERIFIED in facts.md by running a snippet where you can. At most 12. "Might be overstated" without a reason is rejected.

## 2. Bad fixes
Proposed fixes that would not close the defect, would break something real, or miss a cheaper fix. Name the seat-finding, say what goes wrong with the fix (concrete input), give the better fix. At most 8.

## 3. Attack the consensus
Several seats agree on some things (backups, escaping, "plan ok means little", design checker thin). Where is the consensus itself wrong or dangerous — e.g. a fix direction that makes the tool unusable for an LLM agent, a check that would produce so many false errors on real Beckhoff files that users switch it off (use the samples/corpus to count), or a priority order that fixes cosmetics before the thing that corrupts a project? At most 5 points, each with evidence.

## 4. What every seat missed
Up to 5 NEW findings in the brief's F-format (claim, where, scenario, evidence REPRODUCED or READ-ONLY, fix) that no round-1 report contains. Look where no seat looked: see each report's "Not covered" section (schema.py ingest, spec.py, lint.py rules, design.py profiles/overrides, patterns.py + patterns.json content, examples.py, lessons.py, usercontrol.py, tf1800 members/probe learning, tools/tf1800_build_map.py, controls/Scene3d, cli.py commands other than apply, run-tests.ps1).

## 5. Ruling: the ten things to fix first
One ordered list of ten, across all seats and your own section 4, by (damage to the owner's real projects and machines) × (likelihood in normal agent use). One line each: finding ids, why this rank. Then: which findings should NOT be fixed at all, and why.
