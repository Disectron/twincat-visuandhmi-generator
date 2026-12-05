# TE2000 authoring rules (rule set v2, TE2000 1.14)

Where the rules come from, strongest first:
1. A page the user has loaded in the Designer, or a real Designer error.
2. Designer-written pages, above all Beckhoff's own samples. They decide how a file is written.
3. Beckhoff's package definitions (Description.json, Types.Schema.json), ingested into this server.
   They are the catalogue of controls, attributes and value types. Where they are stricter than (2), (2) wins.
4. Documentation.
Training data alone is never enough for markup.

## How to produce a page
- Do not write markup by hand. Call `te2000_schema_get` for each control you intend to use, then
  `te2000_build_page` with a spec. The builder rejects unknown controls, unknown properties and wrong values.
- Run `te2000_scan_project` first: it gives the TE2000 version, existing ids and the regions.
- More than one file (a user control and the page that uses it, several pages): put them in ONE bundle and call
  `te2000_apply_bundle`. It checks the files together and writes all of them or none.
- Before inventing a layout, look for a real one: `te2000_pattern_list`, `te2000_find_examples`. Take it as a
  spec with `te2000_pattern_get` / `te2000_example_get` (use `id_prefix` so the ids cannot clash) and adapt it.
- After building, run `te2000_design_check` on the result.

## File format (as the Designer writes it)
- `.view` root is `TcHmi.Controls.System.TcHmiView`, `.content` root `TcHmiContent`, `.usercontrol` root `TcHmiUserControl`.
- Every control is `<div id="..." data-tchmi-type="Full.Type.Name" ...>`.
- Simple values are attributes: numbers as text, booleans as `True` / `False`, enums by member name.
- Structured values (colours, padding, border radius, box shadow, class names, triggers) are
  `<script data-tchmi-target-attribute="data-tchmi-..." type="application/json">` blocks inside the control.
- Units are separate `-unit` attributes and optional; the default is `px`.
- Containers (`TcHmiContainer`, `TcHmiGrid`, the root) hold child controls. Other controls do not.
- Free HTML is only allowed inside `TcHmiHtmlHost`.
- ids are unique across the whole project.

## Bindings
Written straight into the attribute: `%s%PLC1.MAIN.x%/s%` (server symbol, options after `|`),
`%ctrl%Id::Property%/ctrl%`, `%l%KEY%/l%`, `%f%...%/f%`, `%i%...%/i%`, `%pp%...%/pp%`, `%ctx%...%/ctx%`.

## Events
`data-tchmi-trigger` script block: a list of `{ "event": "...", "actions": [...] }`.
The 1.14 Designer writes a control's own event as `%ctx%owner::Id|EventRegistrationMode=Resolve%/ctx%.onPressed`
(844 of 1,840 triggers in the 1.14 pages studied); `<ControlId>.onPressed` also occurs (257). A symbol expression
as the event (`%s%PLC1.MAIN.bFlag%/s%`, `%ctrl%Id::Property%/ctrl%`) fires on change of that value (702).
Action objects carry an `objectType`: WriteToSymbol, Condition, Function, SwitchCase, JavaScript, ...

## Styling that exists as real attributes
`background-color` / `fill-color` (solid or `{angle, stopPoints}` gradient), `border-color`, `border-width`,
`border-style`, `border-radius` (per corner), `box-shadow` (list), `opacity`, `class-names`, `transform`.

## User controls
A user control is two files: `X.usercontrol` (markup, root `TcHmiUserControl`) and `X.usercontrol.json` (its
parameters). 337 of 338 user controls in the projects studied have both. Give `parameters` in the spec; the
builder writes the JSON file. Inside the user control a parameter is read as `%pp%Name%/pp%` (also as a trigger
event; `%pp%Name::Member%/pp%` walks into a structure). A page shows it with `TcHmiUserControlHost`,
`target-user-control` = path of the `.usercontrol`, and one attribute per parameter (`data-tchmi-<name in lower case>`).
The project file lists both files; the JSON entry carries `<DependentUpon>` naming the `.usercontrol`.

## Examples and licences
`te2000_find_examples` / `te2000_example_get` name the licence of each hit. Beckhoff's own samples (built in)
are free to copy. A source with no licence file is reference only: learn the technique from it, write your own.

## Design check
`te2000_design_check` applies house rules in three profiles (strict / balanced / showcase): touch target size,
font size, text contrast (WCAG ratio), bounds, overlap of operable controls, alarm colours as decoration,
gradients / shadows, number of colours and font sizes. It is not a standards certificate, and it says how much it
could not check (sizes in % or by anchors without a page size, theme colours, bound values).
A shadow is a real attribute (`box-shadow`); stacking a darker box behind another is not needed.
