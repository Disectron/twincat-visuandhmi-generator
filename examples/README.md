# Example bundles

`dosing-valve.bundle.json` is the built-in pattern `house-dosing-valve` as a file: one user control with three
parameters (Title, BulkOpen, FineOpen) and one page that shows it twice.

It is the smallest real test of the engine on your PC. Plan first, then write:

    python -m twincat_visu_mcp apply examples\dosing-valve.bundle.json --project "C:\path\to\YourHmiProject"
    python -m twincat_visu_mcp apply examples\dosing-valve.bundle.json --project "C:\path\to\YourHmiProject" --write

It creates `UserControls\DosingValve.usercontrol`, `UserControls\DosingValve.usercontrol.json` and
`Pages\Valves.content`. Add the three files to the project in the Solution Explorer (Add > Existing Item),
or run the second line again with `--register` while the project is closed in TcXaeShell.

What to look at in the Designer:
1. Does `Valves.content` open, and do the two valve cards show?
2. Does the user control appear with its three parameters in the Properties window of a card?
3. The cards bind to `PLC1.GVL_HMI.bValve1BulkOpen` and three more symbols that your PLC does not have.
   Bind one card to a BOOL you do have and check that its lamp turns green.

Whatever happens, the result is evidence: a clean load proves the builder's output, an error message shows
exactly what to fix.
