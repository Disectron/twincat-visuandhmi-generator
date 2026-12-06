### F1 — Any `%x%…%/x%` anywhere in a value turns off all type checking, so wrong values are written with no finding   [HIGH]
- **Where:** te2000/schema.py:34 (`BINDING`), used with `.search()` at schema.py:301 (`validate`), schema.py:380 (`check_literal`), build.py:122 (`_props`) and lint.py:171 (`lint_page`).
- **Scenario:** The regex accepts any run of letters as a marker (`%S%`, `%sym%`) and matches anywhere in the string. So:
  - `width:"%S%PLC1.MAIN.w%/S%"` is written as is.
  - `visibility:"Hidden %s%PLC1.MAIN.v%/s%"` gets no enum check.
  - `text-color:{"color":"x %s%…%/s%"}` gets no check either.
  - The builder returns 0 findings, and the linter would pass the same file.

  At runtime the framework sees a literal that is not a valid value, so the control silently gets the wrong visibility or size. Beckhoff's own Trigger/Function schema defines a symbol expression as the whole value, `^%(s|i|l|pp|tp|f|ctrl|ctx|tr|t)%.+%\/\1%$`. In the corpus plus samples, 30,355 of 30,356 bound attributes are whole-value; the one exception is a hand-written Textblock text in sebvc__TcHMI_DataGrids1/Desktop.view.
- **Evidence:** REPRODUCED (scratch b1.py). `build()` of a TcHmiTextblock with the three props above wrote all three. `findings == []`. The manifest lists `marker:'S'` and `'sym'` as kind `other`.
- **Fix:** Add `FULL = re.compile(r"^%(s|i|l|pp|tp|f|ctrl|ctx|tr|t)%.*%/\1%$", re.S)`. Treat a value as a binding only when `FULL.fullmatch(value.strip())`. Report any other `%marker%` text as BIND ERROR (both in build and lint).

### F2 — A user-control parameter whose name matches a host property is written to the host's own attribute   [MEDIUM]
- **Where:** build.py:89 (`_props`, `db.attr_by_any_name` is tried before the host-parameter branch); usercontrol.py:89-94 (`normalise` only blocks an exact attribute-name clash).
- **Scenario:**
  - `normalise` accepts a parameter `BackgroundColor`, which becomes `data-tchmi-backgroundcolor`. It is not equal to the host's `data-tchmi-background-color`, so it passes.
  - On a TcHmiUserControlHost, the key `BackgroundColor` (or `backgroundcolor`) resolves to the host's own `data-tchmi-background-color` through the dash rule / propertyName match.
  - The parameter is never set and the host is painted instead. There is no finding, even when `user_controls` declares the parameter.
  - Only the full attribute name routes correctly.
- **Evidence:** REPRODUCED (u1.py). The output holds `<script data-tchmi-target-attribute="data-tchmi-background-color">{"color":"red"}`, and findings are `[]`. The corpus has 0 such names among 1,165 parameters, but the builder lets you create one.
- **Fix:** In `_props`, when `is_host` and `declared` contains `_host_param(key)`, route to the parameter before `attr_by_any_name`. In `normalise`, reject names where `db.attr_by_any_name(USER_CONTROL_HOST, pn)` is not None.

### F3 — The trigger check passes triggers that cannot work   [MEDIUM]
- **Where:** schema.py:421 (`check_trigger_list`); build.py:129.
- **Scenario:** The builder accepted all of these with no ERROR:
  - a WriteToSymbol with no `symbolExpression` and `"active":"yes"`;
  - a Condition whose `if` is an object (every 1.14 sample writes a list: 22 of 22);
  - a Function with `fnParams:"oops"` and an unknown `fn`;
  - a trigger with `event:"onPressed"` and no control.

  The only finding was a WARN for a misspelt event. On the machine, the button press writes nothing. In the samples, WriteToSymbol always carries `symbolExpression` and `value` (52 of 52), and Function always carries `fn` and `fnParams` (31 of 31).
- **Evidence:** REPRODUCED (b2.py). `errors: []`. findings held only `[EVENT] … '.onPresssed'`.
- **Fix:** Add per-`objectType` required keys from the Designer shapes: WriteToSymbol needs `symbolExpression` and `value`; Function needs `fn` and a `fnParams` list; Condition needs a `parts` list whose `if` is a list; ControlApiFunction needs `control` and `fn`. `active` and `asyncWait` must be booleans. Report these as ERROR.

### F4 — The design check measures contrast against an ancestor and ignores the box drawn under the text   [MEDIUM]
- **Where:** design.py:390 (`_background`).
- **Scenario:** Designer pages build cards from sibling TcHmiRectangle/Container controls lying under the text. Only ancestors' `background-color` is read, and `fill-color` is never read. Test case: text `rgba(240,240,240,1)` on a white `#FFFFFF` rectangle, which is a sibling, on a dark page. Under strict, the contrast passes against the dark page and is counted as `contrast_checked: 1`.
- **Evidence:** REPRODUCED (d1.py). findings `[]`, coverage `contrast_checked: 1`, `contrast_unknown_background: 0`.
- **Fix:** Before walking ancestors, take earlier siblings (and their descendants) whose box contains the control's box. Use their `background-color` or `fill-color`. If such a sibling has a non-fixed colour, count the case as unknown.

### F5 — The overlap rule skips any control with a visibility attribute, including `"Visible"`   [MEDIUM]
- **Where:** design.py:257 (`_hidden`: `"data-tchmi-visibility" in c.attrs`).
- **Scenario:** Two buttons overlapping by 90 x 40 px, both with `data-tchmi-visibility="Visible"`, give no OVERLAP finding. The Designer writes `"Visible"` 367 times in the corpus and samples.
- **Evidence:** REPRODUCED (d1.py). With the attribute: no finding. With it removed: `WARN [OVERLAP] b1: overlaps b2 by 90 x 40 px`.
- **Fix:** Use `return c.attrs.get("data-tchmi-visibility") in ("Collapsed", "Hidden")`. Treat a bound value as unknown, not hidden.

### F6 — `prefix_ids` does not rename the `control` field of ControlApiFunction actions   [MEDIUM]
- **Where:** spec.py:189 (`prefix_ids`; only `%ctrl%…` and `Id.onX` are rewritten).
- **Scenario:** Copy a pattern with `id_prefix`. `TcHmiPopup_1` becomes `alm_TcHmiPopup_1`, but the button's action keeps `"control":"TcHmiPopup_1"`. The builder does not check that the control exists. The button then opens nothing, or the original page's popup if both are in the project. The Designer writes this field as a plain id: 2 in the samples and at least 63 in the corpus.
- **Evidence:** REPRODUCED (p1.py). `renamed` holds the popup, but the action still says `"control": "TcHmiPopup_1"`. It appears only in `check`.
- **Fix:** In `fix()`, when the key is `"control"` and the value is in `mapping`, replace it. In build, report a ControlApiFunction `control` that is not a known id.

### F7 — HtmlHost `html` can close its host and inject markup into the parent without any finding   [MEDIUM]
- **Where:** build.py:180 (`_control`, only `CONTROL_TAG` is rejected).
- **Scenario:** `html:"<p>note</p></div><div>"` closes TcHmiHtmlHost h1 early. A stray `<div>` then lands directly in the TcHmiContent root. The tag counts stay balanced, so the re-parse reports no STRUCT problem.
- **Evidence:** REPRODUCED (b4.py). `errors []`, `findings []`. Re-parse gives h1 → T and an extra raw `<div>` under T.
- **Fix:** Parse the fragment on its own with page.py and reject any end tag at depth 0, or any unclosed element.

### F8 — The framework-control skeleton breaks base properties whose Beckhoff attribute name does not follow `property_attribute`   [MEDIUM]
- **Where:** formats.py:369 (`property_attribute`), formats.py:406 (the collision check compares attribute names only).
- **Scenario:**
  - The rule gives `ShowXAxis` → `data-tchmi-show-xaxis`, but Beckhoff writes `data-tchmi-show-x-axis`. 192 of 1,387 attributes in /home/claude/pkg (13.8 %) differ from the rule. Of 148 unique mismatches in pkg+corpus, 62 are acronym splits like XAxis → x-axis.
  - `check_control` with base TcHmiLineChart and attribute `ShowXAxis` passes.
  - The generated .js then defines `setShowXAxis` / `getShowXAxis` without `super`, which overrides the chart's own property. Two attributes now map to one property.
- **Evidence:** REPRODUCED (c1.py, ucnames.py). problems `[]`. The base has `data-tchmi-show-x-axis: ShowXAxis`. The script contains `setShowXAxis(valueNew) {`.
- **Fix:** Also reject when `a["name"]` equals any base attribute's `propertyName`. Fix the docstring claim.

### F9 — The builder writes JSON object text into an attribute for complex types; the Designer never does   [LOW]
- **Where:** build.py:141 (`to_literal` → `check_literal` accepts the JSON reading).
- **Scenario:** `text-color:"{\"color\":\"red\"}"` is emitted as `data-tchmi-text-color="{&quot;color&quot;…}"`. rules.md says structured values go in script blocks. The corpus has 0 complex values in attribute text; the only `{` / `[` attribute values are 29 `data-tchmi-text` strings.
- **Evidence:** REPRODUCED (b5.py). findings `[]`.
- **Fix:** In `_props`, if a string value parses as a dict or list and `db.is_complex(type)`, emit `Script.of(name, parsed)`.

### F10 — All IEC integer types are a plain "number"   [LOW]
- **Where:** schema.py:37 (`_NUMERIC` → `{"type":"number"}`).
- **Scenario:** `data-tchmi-zindex` (UDINT) accepts `"-3"`, `"2.5"` and `"1e12"` with no finding from the builder or linter.
- **Evidence:** REPRODUCED (v1.py). `check_literal` returns `[]` for all three.
- **Fix:** Give the general integer types `"type":"integer"` plus minimum/maximum (UDINT 0..4294967295, INT −32768..32767, and so on).

### F11 — The theme check validates a property against whichever control sorts first   [LOW]
- **Where:** formats.py:271 (`find_property`).
- **Scenario:** 45 property names have different types on different controls. `Value` is checked against TcHmiDateTimeInput (DateTime, a string), so `"Value":"hello"` passes. A NumericInput given that class then gets a string.
- **Evidence:** REPRODUCED (th2.py). `check_theme({"c":{"Value":"hello"}})` reports no problem for Value.
- **Fix:** Validate against all controls with that property and require a fit for each type. Alternatively, require the theme class to name its control type.

### F12 — Localisation keys: real keys are rejected, and package keys get a false warning   [LOW]
- **Where:** formats.py:47 (`KEY`); engine.py:426 (`used_keys` → LOC WARN).
- **Scenario:** Of the 908 distinct `%l%…%/l%` keys in corpus and sample pages:
  - 6 are non-ASCII (for example `LÍQUIDOS`, `TAMAÑO`), and `check_localization` rejects them.
  - 17 are `Control::TcHmi.BuildingAutomation…::Key` package keys, and each gets "has no text … the page shows the key itself" even though the package supplies the text.
- **Evidence:** REPRODUCED (lk.txt analysis): 908 keys, 23 fail `KEY`, 17 of them `Control::`.
- **Fix:** Use `KEY = r"^[^\s%|]{1,120}$"` (Unicode). Skip keys starting with `Control::` in the missing-text warning.

### F13 — TF1800: the "every top-level name hashes to its member id" proof is false for a large share of nodes   [LOW]
- **Where:** tf1800/members.py:8 (docstring claim; `decode_type_nodes` filters, so no wrong name is produced).
- **Scenario:** Recomputed over 1,603 parseable .TcVIS files:
  - 2,976 top-level nodes match and 2,687 do not.
  - 2,663 members whose value is a type-node tree have Id equal to the node's id but CRC(name) ≠ Id. 68 of these are in visuelemmeter (e.g. `ColorAreas` = 3368668114; no tried variant of `m_` prefixes, case or UTF-16 matched).
  - 314 children of matching parents also do not hash, for example `m_References.pReferences.[0].[0].sTextId` and `m_StaticPosition.pPoints`.
  - No id has two paths and no path has two ids, so the DECODED/writable entries are sound.

  The consequence is that probes and the dictionary can never name these properties under the stated rule.
- **Evidence:** REPRODUCED (tn.py, tn2.py).
- **Fix:** Correct the docstring to "holds for library element nodes (≈97 %), not for meter ColorAreas, array-in-array references or library-less type trees".

### F14 — Generated Description.json leaves out keys Beckhoff writes on nearly every attribute   [LOW]
- **Where:** formats.py:475 (`control_files`).
- **Scenario:**
  - Generated attributes have no `defaultBindingMode` (present on 1,355 of 1,387 package attributes).
  - Object or array types get no `allowSymbolExpressionsInObject` (Beckhoff sets it on 286 attributes, almost every complex one).
  - The file has no top-level `defaultDesignerEvent` (71 of 71).

  So a generated control with a Color attribute differs from every Beckhoff control in whether symbol expressions inside its value are allowed.
- **Evidence:** READ-ONLY. Key counts from all /home/claude/pkg Description.json files compared with the generated dict at formats.py:467-485.
- **Fix:** Emit `"defaultBindingMode":"OneWay"`, `"allowSymbolExpressionsInObject": db.is_complex(type)` and `"defaultDesignerEvent":".onPressed"` (or `""`).

### Weakest two
- **F9:** I have not proven that the TE2000 runtime fails to parse JSON written as attribute text. The finding rests only on 0 Designer occurrences and the authors' own rule.
- **F14:** The runtime effect of a missing `allowSymbolExpressionsInObject` / `defaultBindingMode` on a custom control is inferred from Beckhoff's usage, not observed.

### Not covered
- **Checked and found clean:**
  - Round trip (`rebuild_check`) on all 66 sample pages: 32 identical; the other 34 are blocked by control types from packages that were not ingested.
  - Round trip on 2,467 corpus pages: 1,965 identical, 6 "differs". All 6 trace to source oddities: a plain-value script block, a mistyped target, free HTML.
  - Byte-level emit vs original on the 66 samples: only blank-line and indent differences. No `&` / `'` / `<` / `>` escaping difference occurs in the samples. The builder writes `'` as `&#x27;` where the Designer writes it raw (939 corpus attributes), which is cosmetic only.
  - Lint on the 66 samples: 0 ERRORs. Lint on the corpus: the ERRORs are almost all genuinely broken files; possible false positives are `Visibility="Inherited"` and `value-type="0"` (3 hits, likely an older framework).
  - `.theme` keys are PropertyNames (3,841 of 3,841). `house_theme` passes `check_theme`. The user-control naming rule held for 1,165 of 1,165 parameters.
  - TF1800 chance-hit maths (1,712,172 candidates × 1,472 ids / 2^32 ≈ 0.59) is consistent.
- **Not done:**
  - Writing out the full `.hmiproj` / `tchmiconfig` merge (only the entry shapes were compared; they match, minus `<Visible>`).
  - The independent value-range check of each DICTIONARY entry. In particular `m_iLine` and `m_dwFillColor`, with 2 uses each, are plausible chance hits.
  - The probe-learning false-match path, patterns.json content, and examples.py.