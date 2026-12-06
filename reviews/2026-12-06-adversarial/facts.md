# Facts checked by the moderator after round 1 (2026-12-06)

Method: each claim re-run by the moderator, either with the seat's own script or with an independent script
(scratchpad/mod/m1.py, m2.js, m3.py). VERIFIED = the moderator saw the behaviour. UNVERIFIED = not run, with the reason.

| # | Claim | Seats | Status | How |
|---|---|---|---|---|
| 1 | `&` in a folder name is written unescaped into the .hmiproj; file no longer parses as XML | A-F1, B-F3 | VERIFIED | seat A f_amp.py re-run: `XML BROKEN: not well-formed` |
| 2 | One `.bak` per file; second overwrite loses the original; a failed run consumes the `.bak` | A-F2, B-F4, D-F1, E-F2 | VERIFIED | f_bak.py re-run: `ORIGINAL anywhere? False` |
| 3 | tchmiconfig "languages" path escapes the project; any JSON object file is rewritten without overwrite | A-F3, B-F8 | VERIFIED | f_langesc.py re-run |
| 4 | Solution folder as project_root: pages land outside the HMI project, plan ok, nothing reported | A-F4 | VERIFIED | f_root.py re-run |
| 5 | Two HMI projects under project_root: formats + registration go to the alphabetically first one | B-F2 | VERIFIED | independent m1.py: outputs under Archive_OldLine, only a note |
| 6 | Commented-out `<Content>` swallows new entries, reported as registered | A-F5 | VERIFIED | f_comment.py re-run |
| 7 | Duplicate output paths (two controls same dir; two locales one file) not detected | A-F6 | VERIFIED | f_ctrl.py, f_dup2.py re-run |
| 8 | Config/registration writes are outside the rollback | A-F7, D-F4 | VERIFIED by reading engine.py apply(); failure injected by the seats, real Windows lock not run | code read |
| 9 | Replacing a user control does not re-check existing hosts in the project | A-F8 | VERIFIED | f_param.py re-run |
| 10 | `%x%..%/x%` anywhere in a value disables type checks; unknown markers accepted | C-F1 | VERIFIED | b1.py re-run: findings [] |
| 11 | Broken trigger actions pass (no symbolExpression, wrong shapes, missing control) | C-F3, E-F1 | VERIFIED | b2.py, neg.py re-run (17 of 18 broken bundles clean) |
| 12 | Contrast measured against ancestors only; overlap skipped when visibility attribute present | C-F4, C-F5 | VERIFIED | d1.py re-run |
| 13 | prefix_ids leaves ControlApiFunction "control" unrenamed | C-F6, E-F3 | VERIFIED | p1.py re-run |
| 14 | HtmlHost html can close its host | C-F7 | VERIFIED | b4.py re-run |
| 15 | property_attribute rule wrong for acronym names; base property can be overridden | C-F8, D-F15 | VERIFIED | c1.py re-run (ShowXAxis) |
| 16 | `<!--` + `<script` inside a JSON block: browser drops following controls; server parser sees all | B-F1 | VERIFIED | independent m1.py + m2.js in Chromium: ids ["S","btn_Info"], btn_Stop/btn_Start gone. Not run in TcHmi's own loader |
| 17 | Description fields break out of JS comments (CR; `*/`); injected class body executes | B-F5, D-F3 | VERIFIED | independent m1.py; node printed IN-CLASS |
| 18 | balanced() fooled by regex literals (accepts unbalanced, rejects valid) | B-F5, D-F15 | VERIFIED | m1.py True on the trick; m3.py False on `v.replace(/"/g,'')` |
| 19 | Host property keys become attribute names verbatim (markup injection) | B-F9 | VERIFIED | independent m1.py: onmouseover element written |
| 20 | 1,100 nested controls raise RecursionError in every walker | B-F7 | VERIFIED | independent m1.py |
| 21 | FRAMEWORK_EVENTS holds invented names; real list differs | D-F2 | VERIFIED | m3.py: real Framework 14.3.500 Description.json lists 13 events; onConnectionLost / onConnectionRestored occur in 0 sample or package files. onThemeChanged occurs in 6 files (not checked what kind of event) |
| 22 | Object types accept objects with no known key (`{"colour":..}`), except anyOf types | D-F6 | VERIFIED | m3.py |
| 23 | Integer IEC types accept negatives/fractions | C-F10 | VERIFIED | m3.py check_literal returns [] for -3, 2.5, 1e12 on UDINT |
| 24 | Theme check uses the first control with the property (Value -> DateTime) | C-F11, D-F11 | VERIFIED | m3.py: "hello" accepted, 5 rejected |
| 25 | check_control raises on wrong shapes (attributes: 5, base: 5) | D-F12 | VERIFIED | m3.py: TypeError / AttributeError |
| 26 | Deliberately bad screen passes the default design check | E | VERIFIED | ugly2.py re-run: balanced 0 warnings; strict 3 relevant warnings |
| 27 | Lint without schema reports a broken page as clean | D-F5 | UNVERIFIED by moderator (seat reproduced); plausible from lint.py NOSCHEMA=INFO and default min_level=WARN |
| 28 | pywin32 .pth not processed with pip --target; `import mcp` may fail on Windows | B-F13 | UNVERIFIED: needs the owner's Windows PC |
| 29 | Bare `python` resolved from the session folder on Windows | B-F14 | UNVERIFIED: depends on how Claude Code spawns plugin servers |
| 30 | Read-only PermissionError on tchmiconfig.json under source control / open Designer | A-F7, D-F4 | UNVERIFIED on Windows; code path certain |
| 31 | Claude Code caps MCP tool output at 25,000 tokens | D-F8 | UNVERIFIED (seat recalled it); the measured output sizes are VERIFIED by the seat only |
| 32 | Designer regenerates tchmiconfig content/userControls/views lists on load | E-F6 | UNVERIFIED: needs TcXaeShell |

Side effect found: a seat's probe saved bundles under /home/claude/visu-data/bundles and wrote __pycache__ under src/ (git-ignored). No source file changed.

## Added after round 2

| # | Claim | Seats | Status | How |
|---|---|---|---|---|
| 33 | Designer MSBuild-escapes `( ) @` as %28 %29 %40; registered_files does not decode; same file registered twice | X-N3, Y bad-fix 1 | VERIFIED | m4.py: 2 entries for Dose.content; 16 corpus .hmiproj contain such escapes |
| 34 | usercontrol.normalise hard-codes allowSymbolExpressionsInObject False, visible True; companion writes virtualRights [] | X-N1 | VERIFIED by code read (m4.py); runtime effect in TcHmi UNVERIFIED |
| 35 | read_json fails on a UTF-8 BOM without naming the file | X-N4, Y-F4 | VERIFIED | m4.py: JSONDecodeError "Unexpected UTF-8 BOM" |
| 36 | ingest: controls newest-wins, types first-seen-wins (setdefault), index replaced not merged | X-N2, Y-F5 | VERIFIED by code read (m4.py); both seats reproduced with two versions |
| 37 | Design override with level "warn"/"ERROR" yields a level the tool neither counts nor shows | Y-F4 | VERIFIED | m5.py: finding level becomes 'warn' / 'ERROR' |
| 38 | learn() keeps the packaged path for an id without comparing it with the probed role | Y-F3 | VERIFIED by code read (m5.py); seat reproduced width stored as "Height" with PROBE evidence |
| 39 | Scene3d: pointer stays in the controller after a detach in mid-touch; drawing takes ~95 % of the main thread with no back-off; 77 MB ASCII STL parsed on the main thread | Y-F1, Y-F2 | VERIFIED in Node (seat's s1.mjs re-run: "pointers held: 1", "share ... 0.95", ASCII 400k triangles 1.2 s). Consequences in a browser / on a CX panel UNVERIFIED |
| 40 | Lint with no schema: broken page reported clean | D-F5, Y kill 12 | VERIFIED by a second seat (f_noschema.py); not re-run by the moderator |
| 41 | New strict checks on real files: required trigger keys 0 violations (WriteToSymbol/Function/ControlApiFunction); no-known-key objects 0 in 32,625 blocks; whole-value binding in attributes 1 hit; same-page reference check would flag 20 of 65 Beckhoff %ctrl% references; 518 older-shape Condition actions exist | X, Y | VERIFIED by two seats independently with matching counts; not re-run by the moderator |
