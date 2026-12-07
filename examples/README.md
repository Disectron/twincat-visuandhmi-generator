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

## engine-proof.bundle.json

`dosing-valve` plus every other format the engine writes, for one Designer test of all of them:
a `%l%` title, a Reset button and EN / DE buttons that switch the language (Function action
`TcHmi.Functions.Beckhoff.SetLocaleEx`; `en` and `de` language files), a code-behind module
`CodeBehindValves.ts` that logs on start and when Reset is pressed (listed in "files" of `tsconfig.tpl.json`
and `tsconfig.json`, so the build compiles it), and the house theme `Transflo-Dark`, whose classes go into the
project's active theme; the title and the buttons use `tf-title` and `tf-button`.
Apply it to a COPY of a project, with `--write --register`, while that copy is closed in TcXaeShell.

What to look at:
1. The project opens without a reload or error prompt; the new files are in the Solution Explorer.
2. `Valves.content` opens; title and button show the house colours, every text readable and not cut off.
3. Build the project: `CodeBehindValves.ts` compiles (Error List empty for it).
4. Live-View: the title reads "Dosing valves"; press DE and it reads "Dosierventile", EN and it is English again.
5. Press Reset; the browser console (F12) shows "vlv_Reset pressed", and the Network tab (filter CodeBehind,
   reload) shows `CodeBehindValves.js` loaded with status 200.
