# Adversarial code review: twincat-visu-mcp 0.4.0 — brief for every seat

You are one seat of a review panel. You work alone; other seats review the same code through other lenses.
Your job is to BREAK this software: find defects that would hurt its owner in real use. Praise is worthless here.

## What it is
An MCP server (Python, stdio) plus CLI that generates and checks Beckhoff TwinCAT 3 HMI files:
- TE2000 1.14 (TwinCAT HMI): pages (.content/.view), user controls (.usercontrol + .usercontrol.json),
  .localization, code-behind ES modules (.ts/.js), themes (.theme + css), framework-control skeletons.
  One "bundle" (JSON) goes through `te2000/engine.py`: plan() checks everything, apply() writes all or nothing.
- TF1800 (PLC HMI, .TcVIS): read-only parsing, a member map (member id = CRC-32 of a property path),
  probe tooling.
- Also: schema ingest from Beckhoff packages, a linter, example search over public repos, a design checker,
  a corpus downloader (git), a Claude Code plugin (.claude-plugin/, plugin/launch.py), GitHub Actions CI.

Repo (read-only for you): /home/claude/twincat-visu-mcp
  src/twincat_visu_mcp/   server.py (25 MCP tools), cli.py, config.py, common/, te2000/, tf1800/
  tests/                  1,592 tests; CI green on Windows / Python 3.11
  plugin/launch.py, .claude-plugin/, .github/workflows/tests.yml, README.md, ROADMAP.md, examples/

## Hard environment facts
- Runs on the owner's Windows engineering PC (Python 3.11), started by Claude Code over stdio. The caller of
  every tool is an LLM agent (Claude), so tool inputs are LLM-written and can be wrong or adversarially
  influenced by files the agent has read (example repos from GitHub are untrusted input).
- Target files live inside real TwinCAT HMI projects that drive real machines (drum filling / dispensing).
  A corrupted .hmiproj or tchmiconfig.json costs the owner a working project.
- Owner decision 2026-12-06: NO folder restriction any more. `config.resolve_in_roots` accepts every path
  unless TWINCAT_VISU_ROOTS is set. Do not report "restriction removed" itself; DO report what it now exposes.
- Reference material you may read to check fidelity:
  /home/claude/study/samples            Beckhoff TE2000_Client_Samples (1.14, Designer-written files)
  /home/claude/te2000-corpus/work/corpus   387 public repos with TE2000 / .TcVIS files
  /home/claude/pkg/controls-14.4.64     a real Beckhoff controls package
  /home/claude/visu-data/te2000.schema.json   the ingested real schema (use: TWINCAT_VISU_DATA=/home/claude/visu-data)

## Already known and acknowledged — do NOT report these
- No generated file has been loaded in TwinCAT HMI Engineering yet; code-behind bodies are not compiled.
- The `$schema` relative depth in .localization/.theme differs from most Beckhoff files (documented).
- TF1800 is read-only; DICTIONARY/INFERRED map entries are labels only.
- Tests against real Beckhoff packages are skipped on CI.
- Whole-package coverage is ~89 %; only formats.py and launch.py are gated at 100 %.

## Rules
- READ-ONLY on /home/claude/twincat-visu-mcp: edit, create or delete nothing there.
- Do NOT run pytest or any test suite. You MAY reproduce a suspected defect by calling single functions:
  write a short script under your own scratch folder (given in your instructions) and run it with
  `PYTHONPATH=/home/claude/twincat-visu-mcp/src python3 script.py`. Build throw-away projects only in
  your scratch folder.
- No network access is needed; do not fetch anything.
- A finding without a concrete failure scenario is not a finding. "Might be fragile" is rejected.

## Deliverable (your final message, markdown, nothing else)
For each finding, most severe first, at most 15:

### F<n> — <one-line claim>   [HIGH | MEDIUM | LOW]
- Where: file:line (function)
- Scenario: concrete inputs / state -> what goes wrong (wrong output, lost data, crash, silent corruption)
- Evidence: REPRODUCED (the exact snippet you ran + its output, trimmed) or READ-ONLY (why you are sure)
- Fix: the smallest change that closes it

Severity: HIGH = data loss / project corruption / code execution / silently wrong HMI on a machine;
MEDIUM = wrong result the user will notice or a check that passes when it must fail; LOW = the rest.
End with: "Weakest two" (the two findings you are least sure of, and why) and
"Not covered" (what in your lens you did not get to).
