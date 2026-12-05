// nullRenderer.js - a renderer that draws nothing and writes down every call.
//
// It documents the renderer interface the Controller needs, and it is what the unit tests use. It is also the
// fallback when the browser has no WebGL: the control then shows a text instead of a picture.
//
// Renderer interface
//   clear()                               remove every part
//   setBackground(color | null)           null = transparent
//   setLights(ambient, directional)
//   addPart(part)                         part as produced by core/scene.js; parents are added before children
//   loadModel(name, url) -> Promise       load the geometry of an "stl" part; rejects with an Error on failure
//   updatePart(name, state, changed)      state from core/motion.js; `changed` lists the keys that differ
//   setCamera(position, target, fovDegrees)
//   resize(width, height, pixelRatio)
//   render()
//   pick(x, y) -> string | null           name of the part under a point of the view, in view pixels
//   dispose()
//
// Version history
//   1.0  2026-12-05  First version.

export class NullRenderer {
    constructor() {
        this.calls = [];
        this.parts = new Map();
        this.pickResult = null;          // tests set this to choose what pick() returns
        this.modelError = null;          // tests set this to make loadModel() fail
        this.renders = 0;
        this.disposed = false;
    }

    _log(name, args) {
        this.calls.push({ name, args });
    }

    /** Names of the calls made so far, in order. */
    names() {
        return this.calls.map((c) => c.name);
    }

    /** Calls with the given name. */
    of(name) {
        return this.calls.filter((c) => c.name === name);
    }

    clear() { this._log('clear', []); this.parts.clear(); }
    setBackground(color) { this._log('setBackground', [color]); }
    setLights(ambient, directional) { this._log('setLights', [ambient, directional]); }
    addPart(part) { this._log('addPart', [part]); this.parts.set(part.name, { part, state: null }); }
    loadModel(name, url) {
        this._log('loadModel', [name, url]);
        return this.modelError === null ? Promise.resolve() : Promise.reject(new Error(this.modelError));
    }
    updatePart(name, state, changed) {
        this._log('updatePart', [name, state, changed]);
        if (this.parts.has(name)) {
            this.parts.get(name).state = state;
        }
    }
    setCamera(position, target, fov) { this._log('setCamera', [position, target, fov]); }
    resize(width, height, pixelRatio) { this._log('resize', [width, height, pixelRatio]); }
    render() { this._log('render', []); this.renders++; }
    pick(x, y) { this._log('pick', [x, y]); return this.pickResult; }
    dispose() { this._log('dispose', []); this.disposed = true; }
}
