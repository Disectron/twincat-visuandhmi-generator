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
