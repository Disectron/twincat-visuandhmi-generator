// controller.js - everything the 3D view does, without knowing the browser or the 3D library.
//
// The controller owns the scene, the channel values, the orbit camera and the scheduler. It talks to a
// renderer through a small interface (see adapter/nullRenderer.js for the full list of calls). Because the
// renderer is passed in, every behaviour here can be unit-tested with the NullRenderer, on any machine.
//
//   const c = new Controller(renderer, { onLoaded, onError, onPartPressed });
//   c.setScene(sceneObject);      c.setValues({ fLevel: 42 });      c.frame(performance.now());
//
// Version history
//   1.0  2026-12-05  First version.
//   1.1  2026-12-06  Adversarial review 2026-12-06 (Y-F1, Y-F2):
//                    - cancelPointers(): the control calls it when it leaves the page. A finger that was down at
//                      that moment never sends "up"; 1.0 kept that pointer for good, so no part could be pressed
//                      any more and one finger zoomed instead of turning.
//                    - requestRender(): a picture is needed although nothing in the scene changed (the browser
//                      gave the WebGL context back).
//                    - onSlow: raised once when drawing cannot keep up at the lowest resolution and the
//                      scheduler starts to draw less often.
//                    - the STL models of a scene share a triangle budget (LIMITS.triangles).

import { changes, evaluate } from './motion.js';
import { Orbit } from './orbit.js';
import { LIMITS, buildOrder, channelsOf, normaliseScene } from './scene.js';
import { Scheduler } from './scheduler.js';

const TAP_MOVE_LIMIT = 6;        // pixels a pointer may move and still count as a press

export class Controller {
    /**
     * @param {object} renderer  see adapter/nullRenderer.js
     * @param {{ onLoaded?: Function, onError?: Function, onPartPressed?: Function, onSlow?: Function }} callbacks
     * @param {{ maxFps?: number }} options
     */
    constructor(renderer, callbacks, options) {
        this.renderer = renderer;
        this.callbacks = callbacks || {};
        this.scheduler = new Scheduler(options);
        this.scene = null;
        this.values = {};
        this.states = null;
        this.orbit = null;
        this.interactive = true;
        this.errors = [];
        this.size = { width: 0, height: 0, pixelRatio: 1 };
        this.pointers = new Map();
        this.pinchDistance = 0;
        this.generation = 0;            // counts setScene calls; late model loads of an old scene are dropped
        this.pendingModels = 0;
        this.triangles = 0;             // triangles of the STL models loaded for the current scene
    }

    /** Replace the scene. Returns the list of errors (empty = accepted). */
    setScene(raw) {
        this.generation++;
        const generation = this.generation;
        this.triangles = 0;
        this.scheduler.resetOverload();
        if (raw === null || raw === undefined) {
            this.scene = null;
            this.states = null;
            this.errors = [];
            this.renderer.clear();
            this.scheduler.request();
            return [];
        }
        const result = normaliseScene(raw);
        this.errors = result.errors;
        if (result.scene === null) {
            this.scene = null;
            this.states = null;
            this.renderer.clear();
            this.scheduler.request();
            this._emit('onError', { errors: result.errors });
            return result.errors;
        }
        this.scene = result.scene;
        this.renderer.clear();
        this.renderer.setBackground(this.scene.background);
        this.renderer.setLights(this.scene.lights.ambient, this.scene.lights.directional);
        const byName = new Map(this.scene.parts.map((p) => [p.name, p]));
        this.pendingModels = 0;
        for (const name of buildOrder(this.scene)) {
            const part = byName.get(name);
            this.renderer.addPart(part);
            if (part.shape === 'stl') {
                this.pendingModels++;
                Promise.resolve(this.renderer.loadModel(part.name, part.url)).then(
                    (info) => this._modelDone(generation, null, part.name, info),
                    (err) => this._modelDone(generation, 'part "' + part.name + '": ' + (err && err.message ? err.message : String(err))));
            }
        }
        this.orbit = new Orbit(this.scene.camera.position, this.scene.camera.target);
        this.renderer.setCamera(this.orbit.position(), this.orbit.target, this.scene.camera.fov);
        this.states = null;
        this._applyValues();
        if (this.pendingModels === 0) {
            this._emit('onLoaded', { parts: this.scene.parts.length, channels: channelsOf(this.scene) });
        }
        return [];
    }

    _modelDone(generation, error, name, info) {
        if (generation !== this.generation) {
            return;                       // the scene was replaced while the model was loading
        }
        this.pendingModels--;
        const count = info && Number.isFinite(info.triangles) ? info.triangles : 0;
        if (error === null && this.triangles + count > LIMITS.triangles) {
            // the budget of all models together: this one is taken out again, the others stay
            if (typeof this.renderer.dropModel === 'function') {
                this.renderer.dropModel(name);
            }
            error = 'part "' + name + '": its model has ' + count + ' triangles and would bring the scene to '
                + (this.triangles + count) + '; the limit for all models of a scene together is ' + LIMITS.triangles;
        } else {
            this.triangles += count;
        }
        if (error !== null) {
            this.errors.push(error);
            this._emit('onError', { errors: [error] });
        }
        this.scheduler.request();
        if (this.pendingModels === 0 && this.scene !== null) {
            this._emit('onLoaded', { parts: this.scene.parts.length, channels: channelsOf(this.scene) });
        }
    }

    /** New channel values (the control's Values attribute). */
    setValues(values) {
        this.values = values !== null && typeof values === 'object' ? values : {};
        this._applyValues();
    }

    _applyValues() {
        if (this.scene === null) {
            return;
        }
        const next = evaluate(this.scene, this.values);
        const diff = changes(this.states, next);
        this.states = next;
        for (const change of diff) {
            this.renderer.updatePart(change.name, change.state, change.changed);
        }
        if (diff.length > 0) {
            this.scheduler.request();
        }
    }

    setMaxFps(fps) {
        this.scheduler.setMaxFps(fps);
    }

    setInteractive(on) {
        this.interactive = on !== false;
        if (!this.interactive) {
            this.pointers.clear();
        }
    }

    resize(width, height, pixelRatio) {
        const ratio = Number.isFinite(pixelRatio) && pixelRatio > 0 ? pixelRatio : 1;
        if (!(width > 0) || !(height > 0)) {
            return;
        }
        this.size = { width, height, pixelRatio: ratio };
        this.renderer.resize(width, height, ratio * this.scheduler.qualityFactor());
        this.scheduler.request();
    }

    resetCamera() {
        if (this.orbit !== null) {
            this.orbit.goHome();
            this._cameraMoved();
        }
    }

    _cameraMoved() {
        this.renderer.setCamera(this.orbit.position(), this.orbit.target, this.scene.camera.fov);
        this.scheduler.request();
    }

    // -- pointer input (the control passes plain numbers, no DOM events)

    pointerDown(id, x, y) {
        if (this.scene === null) {
            return;
        }
        this.pointers.set(id, { x, y, startX: x, startY: y, moved: 0 });
        if (this.pointers.size === 2) {
            this.pinchDistance = this._pinch();
        }
    }

    pointerMove(id, x, y) {
        const p = this.pointers.get(id);
        if (p === undefined || this.scene === null) {
            return;
        }
        const dx = x - p.x, dy = y - p.y;
        p.x = x;
        p.y = y;
        p.moved = Math.max(p.moved, Math.hypot(x - p.startX, y - p.startY));
        if (!this.interactive) {
            return;
        }
        if (this.pointers.size === 1) {
            if (p.moved > TAP_MOVE_LIMIT) {
                this.orbit.rotate(dx, dy, this.size.height);
                this._cameraMoved();
            }
        } else if (this.pointers.size === 2) {
            const d = this._pinch();
            if (this.pinchDistance > 0 && d > 0) {
                this.orbit.zoom(this.pinchDistance / d);
                this._cameraMoved();
            }
            this.pinchDistance = d;
        }
    }

    pointerUp(id, x, y) {
        const p = this.pointers.get(id);
        this.pointers.delete(id);
        this.pinchDistance = 0;
        if (p === undefined || this.scene === null) {
            return;
        }
        if (p.moved <= TAP_MOVE_LIMIT && this.pointers.size === 0) {
            const name = this.renderer.pick(x, y);
            if (typeof name === 'string' && name !== '') {
                this._emit('onPartPressed', { part: name });
            }
        }
    }

    pointerCancel(id) {
        this.pointers.delete(id);
        this.pinchDistance = 0;
    }

    /** Forget every pointer that is down: the view left the page, their "up" will never arrive. */
    cancelPointers() {
        this.pointers.clear();
        this.pinchDistance = 0;
    }

    /** A picture is needed although nothing in the scene changed. */
    requestRender() {
        this.scheduler.request();
    }

    /** Mouse wheel: positive delta moves away. */
    wheel(deltaY) {
        if (!this.interactive || this.scene === null || !Number.isFinite(deltaY) || deltaY === 0) {
            return;
        }
        this.orbit.zoom(deltaY > 0 ? 1.1 : 1 / 1.1);
        this._cameraMoved();
    }

    _pinch() {
        const pts = Array.from(this.pointers.values());
        return pts.length < 2 ? 0 : Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
    }

    /**
     * Called once per animation frame with the current time in milliseconds.
     * `clock` returns the current time; it is passed in so that tests can control it.
     * @returns {boolean} true when a picture was drawn
     */
    frame(now, clock) {
        if (!this.scheduler.shouldRender(now)) {
            return false;
        }
        const read = typeof clock === 'function' ? clock : () => now;
        const start = read();
        this.renderer.render();
        const quality = this.scheduler.rendered(now, read() - start);
        if (quality !== null && this.size.width > 0) {
            this.renderer.resize(this.size.width, this.size.height, this.size.pixelRatio * quality);
        }
        if (this.scheduler.takeOverload()) {
            this._emit('onSlow', { pictureMs: Math.round(this.scheduler.averageMs()), intervalMs: Math.round(this.scheduler.interval()) });
        }
        return true;
    }

    dispose() {
        this.generation++;
        this.pointers.clear();
        this.renderer.dispose();
        this.scene = null;
        this.states = null;
    }

    _emit(name, detail) {
        const fn = this.callbacks[name];
        if (typeof fn === 'function') {
            try {
                fn(detail);
            } catch (e) {
                // a faulty event handler must not stop the view
            }
        }
    }
}
