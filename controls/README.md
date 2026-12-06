# Scene3d: a 3D view for TwinCAT HMI (TE2000 1.14)

A framework control of our own. It draws a scene made of simple shapes and STL models and moves or colours
its parts from PLC values.

Full type name: `TcHmi.Controls.Transflo.Scene3d`

## Status: what is proven and what is not

| Part | State |
|---|---|
| Core logic (`Scene3d/core/`): scene check, motions, STL reader, orbit camera, scheduler, controller | 462 unit tests written. They have **not** been run by the author's tooling: run them on your PC (below). A few single functions were spot-checked. |
| three.js renderer (`Scene3d/adapter/threeRenderer.js`) | Drew the demo scene correctly in headless Chromium (software rendering), including picking parts. |
| TwinCAT HMI wrapper (`Scene3d/Scene3d.js`, `Description.json`, `Template.html`) | **Not built, not loaded in TwinCAT HMI Engineering.** Written after Beckhoff's own sample control `ModuleImportsJs` (TE2000_Client_Samples/ExampleControls). Expect to fix details on the first build. |
| Speed on a CX9240 / CX8200 | **Unknown.** Measure it with `webgl-probe.html` before designing a screen around a 3D view. |

## Layout

```
Scene3d/                 the control folder: copy it into a TwinCAT HMI framework (package) project
  Description.json       attributes, events, functions (the MCP server can ingest this file)
  Scene3d.js             wrapper between the HMI framework and the controller (plain JavaScript ES module)
  Template.html  Style.css  Schema/Types.Schema.json  Icons/16x16.png
  core/                  everything the view does; no browser, no 3D library  -> unit-tested
  adapter/               nullRenderer.js (records calls; tests and no-WebGL fallback), threeRenderer.js
  lib/                   three.js r160 core build (MIT, see three.LICENSE.txt)
tests/                   unit tests, a small test runner without dependencies, run.html, run-node.mjs
demo.html                the view in a plain browser page, without TwinCAT HMI
webgl-probe.html         can this panel draw 3D, and how fast?
run-3d-tests.cmd         starts a local web server and opens the tests
```

Why this split: three.js is only used in `adapter/threeRenderer.js`. Replacing the 3D library, or drawing
with plain WebGL, means rewriting that one file. The rules of the view are in `core/` and stay tested.

## 1. Run the unit tests (on your PC)

Double-click `run-3d-tests.cmd`. It starts `python -m http.server` for this folder and opens
`http://localhost:8765/tests/run.html`. The page ends with `N passed, M failed`.

With Node.js 18 or newer the same tests run in a terminal: `node controls/tests/run-node.mjs`
(`--list` only counts them).

## 2. Measure the panel

Open `http://<your PC>:8765/webgl-probe.html` in the browser or UI client of the target panel (start the
server with `python -m http.server 8765` without `--bind` so the panel can reach it), press Start and
read the verdict. "Drawn by the processor" means there is no usable graphics chip: 3D will be slow.

For reference: the same page in software rendering on a server processor gave 52 pictures per second for
1,600 triangles, 14 for 19,600 and 7 for 102,400. A 1.2 GHz Cortex-A53 without a graphics chip will be well
below that.

## 3. Put the control into a TwinCAT HMI package project

1. In TcXaeShell create a new **TwinCAT HMI Framework Project** (package project), for example `TransfloControls`.
2. Copy the folder `Scene3d` into the project folder and add it in the Solution Explorer
   (Add > Existing Folder / Existing Item, all files).
3. Add the control to the project's `Manifest.json`, in `modules`:
   ```json
   { "type": "Control", "basePath": "./Scene3d", "descriptionFile": "Description.json", "toolboxCategory": "" }
   ```
4. Build the package project and reference it from the HMI project (References > Add Reference, or as a NuGet package).
5. Let the MCP server know the control: `python -m twincat_visu_mcp schema-ingest <Packages folder> <folder that holds Scene3d>`.
   After that `te2000_schema_get Scene3d` lists its attributes and `te2000_build_page` checks pages that use it.

Open point for step 2: `Description.json` lists no theme files (`"themes": {}`). If the build asks for them,
add `Themes/Base/Style.css` and `Themes/Base-Dark/Style.css` as in Beckhoff's sample.

## Scene description

The `Scene` attribute is an object. Lengths are scene units (use millimetres), rotations are degrees.

```json
{
  "camera": { "position": [520, 380, 620], "target": [0, 150, 0], "fov": 40 },
  "parts": [
    { "name": "tank",    "shape": "cylinder", "size": [110, 300], "position": [0, 170, 0], "color": "#90a4ae", "opacity": 0.35 },
    { "name": "product", "shape": "cylinder", "size": [104, 290], "position": [0, 25, 0], "color": "#3c82c8" },
    { "name": "valve",   "shape": "box", "size": [50, 50, 50], "position": [-190, 60, 0] },
    { "name": "pump",    "shape": "stl", "url": "Models/pump.stl", "parent": "tank" }
  ],
  "motions": [
    { "part": "product", "property": "scale.y", "channel": "fLevel", "in": [0, 100], "out": [0.001, 1] },
    { "part": "valve",   "property": "color",   "channel": "bBulkOpen",
      "states": [ { "when": true, "value": "#2e7d32" }, { "when": false, "value": "#9e9e9e" } ] }
  ]
}
```

- Shapes and `size`: `box` [width, height, depth], `cylinder` [radius, height], `sphere` [radius],
  `cone` [radius, height], `plane` [width, depth], `stl` (no size, `url`), `group` (no size, only a parent for other parts).
- Motion properties: `position.x|y|z`, `rotation.x|y|z`, `scale.x|y|z`, `opacity` (linear `in` -> `out`, clamped
  unless `"clamp": false`), `color` and `visible` (by `states`). Numeric properties can use `states` too.
- A channel is a key of the `Values` attribute. Bind `Values` to a PLC structure; `"channel": "stTank.fLevel"` reads a nested member.
- A wrong scene is rejected as a whole; `.onSceneError` carries every problem, and the control shows them.

Limits: 500 parts, 2,000 motions, 400,000 triangles per STL file and 1,000,000 for all STL files of a scene
together; an STL file is refused above 25 MB before it is read (binary STL is a fifth of the size of ASCII).
No textures, no glTF, no shadows in this version.

When a picture takes longer than the frame time even at the lowest resolution, the view draws less often (the gap
becomes twice the time a picture takes), so the rest of the page stays responsive. `.onSceneError` is then raised
once with `slow: true`; the picture stays right. A touch that is still down when the page is switched is
forgotten, and a picture is drawn again when the browser gives the WebGL context back. None of this has been
seen on a panel yet: it is unit-tested with Node only.
