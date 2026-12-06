// Unit tests: core/controller.js with the NullRenderer (no browser, no 3D library)
import { NullRenderer } from '../Scene3d/adapter/nullRenderer.js';
import { Controller } from '../Scene3d/core/controller.js';
import { LIMITS } from '../Scene3d/core/scene.js';
import { describe, expect, it } from './harness.js';

const SCENE = {
    camera: { position: [0, 0, 500], target: [0, 0, 0], fov: 50 },
    parts: [{ name: 'child', parent: 'base', position: [0, 50, 0] }, { name: 'base', shape: 'cylinder', size: [40, 100] }, { name: 'lamp', shape: 'sphere', size: [10] }],
    motions: [{ part: 'child', property: 'position.y', channel: 'fLift', in: [0, 100], out: [50, 250] },
        { part: 'lamp', property: 'color', channel: 'bRun', states: [{ when: true, value: '#00ff00' }, { when: false, value: '#888888' }] }]
};

function make(options) {
    const renderer = new NullRenderer();
    const events = [];
    const controller = new Controller(renderer, {
        onLoaded: (d) => events.push(['loaded', d]), onError: (d) => events.push(['error', d]), onPartPressed: (d) => events.push(['pressed', d]),
        onSlow: (d) => events.push(['slow', d])
    }, options);
    return { renderer, events, controller };
}
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

describe('controller: setScene', () => {
    it('builds the scene in the renderer, parents first', () => {
        const { renderer, controller } = make();
        expect(controller.setScene(SCENE)).toEqual([]);
        expect(renderer.of('addPart').map((c) => c.args[0].name)).toEqual(['base', 'child', 'lamp']);
    });
    it('clears before it builds', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        expect(renderer.names().indexOf('clear')).toBeLessThan(renderer.names().indexOf('addPart'));
    });
    it('passes background, lights and camera on', () => {
        const { renderer, controller } = make();
        controller.setScene(Object.assign({ background: '#101010', lights: { ambient: 0.3, directional: 2 } }, SCENE));
        expect(renderer.of('setBackground')[0].args).toEqual(['#101010']);
        expect(renderer.of('setLights')[0].args).toEqual([0.3, 2]);
        const cam = renderer.of('setCamera')[0].args;
        expect(cam[0][2]).toBeCloseTo(500);
        expect(cam[1]).toEqual([0, 0, 0]);
        expect(cam[2]).toBe(50);
    });
    it('sends the first state of every part', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        const updates = renderer.of('updatePart');
        expect(updates).toHaveLength(3);
        expect(updates[0].args[2]).toEqual(['position', 'rotation', 'scale', 'color', 'opacity', 'visible']);
    });
    it('raises onLoaded with part count and channels', () => {
        const { events, controller } = make();
        controller.setScene(SCENE);
        expect(events).toEqual([['loaded', { parts: 3, channels: ['bRun', 'fLift'] }]]);
    });
    it('rejects a bad scene, clears the view and raises onError', () => {
        const { renderer, events, controller } = make();
        const errors = controller.setScene({ parts: [{ name: 'a', shape: 'torus' }] });
        expect(errors).toHaveMessage('shape "torus" is not known');
        expect(events[0][0]).toBe('error');
        expect(events[0][1].errors).toHaveMessage('torus');
        expect(renderer.of('addPart')).toHaveLength(0);
        expect(renderer.of('clear')).toHaveLength(1);
        expect(controller.scene).toBeNull();
    });
    it('a bad scene after a good one removes the old picture', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.setScene({ parts: [] });
        expect(renderer.parts.size).toBe(0);
    });
    for (const empty of [null, undefined]) {
        it('setScene(' + String(empty) + ') clears without an error event', () => {
            const { renderer, events, controller } = make();
            controller.setScene(SCENE);
            events.length = 0;
            expect(controller.setScene(empty)).toEqual([]);
            expect(renderer.parts.size).toBe(0);
            expect(events).toEqual([]);
        });
    }
    it('a second scene replaces the first', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.setScene({ parts: [{ name: 'only' }] });
        expect(Array.from(renderer.parts.keys())).toEqual(['only']);
    });
    it('a faulty event handler does not stop the controller', () => {
        const renderer = new NullRenderer();
        const controller = new Controller(renderer, { onLoaded: () => { throw new Error('handler bug'); } });
        expect(controller.setScene(SCENE)).toEqual([]);
        expect(renderer.of('addPart')).toHaveLength(3);
    });
    it('works without any callbacks', () => {
        const controller = new Controller(new NullRenderer());
        expect(controller.setScene(SCENE)).toEqual([]);
    });
});

describe('controller: models', () => {
    const WITH_MODEL = { parts: [{ name: 'pump', shape: 'stl', url: 'Models/pump.stl' }, { name: 'box' }] };
    it('asks the renderer to load an stl part', () => {
        const { renderer, controller } = make();
        controller.setScene(WITH_MODEL);
        expect(renderer.of('loadModel')[0].args).toEqual(['pump', 'Models/pump.stl']);
    });
    it('raises onLoaded only after the model arrived', async () => {
        const { events, controller } = make();
        controller.setScene(WITH_MODEL);
        expect(events).toEqual([]);
        await tick();
        expect(events).toEqual([['loaded', { parts: 2, channels: [] }]]);
    });
    it('raises onError with the part name when a model fails, then onLoaded', async () => {
        const { renderer, events, controller } = make();
        renderer.modelError = 'could not load Models/pump.stl (HTTP 404)';
        controller.setScene(WITH_MODEL);
        await tick();
        expect(events[0][0]).toBe('error');
        expect(events[0][1].errors).toHaveMessage('part "pump": could not load');
        expect(events[1][0]).toBe('loaded');
    });
    it('ignores a model that arrives after the scene was replaced', async () => {
        const { events, controller } = make();
        controller.setScene(WITH_MODEL);
        controller.setScene({ parts: [{ name: 'other' }] });
        events.length = 0;
        await tick();
        expect(events).toEqual([]);
    });
    it('asks for a picture when a model arrived', async () => {
        const { controller } = make();
        controller.setScene(WITH_MODEL);
        controller.frame(0);
        await tick();
        expect(controller.scheduler.dirty).toBe(true);
    });
});

describe('controller: setValues', () => {
    it('moves only the part that changed', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        renderer.calls.length = 0;
        controller.setValues({ fLift: 50 });
        const updates = renderer.of('updatePart');
        expect(updates).toHaveLength(1);
        expect(updates[0].args[0]).toBe('child');
        expect(updates[0].args[1].position).toEqual([0, 150, 0]);
        expect(updates[0].args[2]).toEqual(['position']);
    });
    it('sends nothing when the values did not change anything', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.setValues({ fLift: 50 });
        renderer.calls.length = 0;
        controller.setValues({ fLift: 50, unrelated: 1 });
        expect(renderer.of('updatePart')).toHaveLength(0);
    });
    it('changes a colour by state', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        renderer.calls.length = 0;
        controller.setValues({ bRun: true });
        expect(renderer.of('updatePart')[0].args[1].color).toBe('#00ff00');
        expect(renderer.of('updatePart')[0].args[2]).toEqual(['color']);
    });
    it('goes back to the base state when a value disappears', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.setValues({ fLift: 100 });
        controller.setValues({});
        expect(renderer.parts.get('child').state.position).toEqual([0, 50, 0]);
    });
    for (const bad of [null, undefined, 5, 'text']) {
        it('treats values of ' + JSON.stringify(bad) + ' as no values', () => {
            const { renderer, controller } = make();
            controller.setScene(SCENE);
            controller.setValues(bad);
            expect(renderer.parts.get('child').state.position).toEqual([0, 50, 0]);
        });
    }
    it('keeps values that arrive before the scene', () => {
        const { renderer, controller } = make();
        controller.setValues({ fLift: 100 });
        controller.setScene(SCENE);
        expect(renderer.parts.get('child').state.position).toEqual([0, 250, 0]);
    });
    it('applies the values again to a new scene', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.setValues({ fLift: 100 });
        controller.setScene(SCENE);
        expect(renderer.parts.get('child').state.position).toEqual([0, 250, 0]);
    });
});

describe('controller: frames', () => {
    it('draws once and then rests', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        expect(controller.frame(0)).toBe(true);
        expect(controller.frame(100)).toBe(false);
        expect(controller.frame(200)).toBe(false);
        expect(renderer.renders).toBe(1);
    });
    it('draws again after a value changed', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.frame(0);
        controller.setValues({ fLift: 10 });
        expect(controller.frame(100)).toBe(true);
        expect(renderer.renders).toBe(2);
    });
    it('does not draw again for unchanged values', () => {
        const { controller } = make();
        controller.setScene(SCENE);
        controller.setValues({ fLift: 10 });
        controller.frame(0);
        controller.setValues({ fLift: 10 });
        expect(controller.frame(100)).toBe(false);
    });
    it('respects maxFps while values change every millisecond', () => {
        const { renderer, controller } = make({ maxFps: 10 });
        controller.setScene(SCENE);
        for (let t = 0; t < 1000; t++) {
            controller.setValues({ fLift: t % 100 });
            controller.frame(t);
        }
        expect(renderer.renders).toBe(10);
    });
    it('setMaxFps changes the rate', () => {
        const { renderer, controller } = make({ maxFps: 10 });
        controller.setScene(SCENE);
        controller.setMaxFps(50);
        for (let t = 0; t < 1000; t++) {
            controller.setValues({ fLift: t % 100 });
            controller.frame(t);
        }
        expect(renderer.renders).toBe(50);
    });
    it('lowers the resolution when pictures are slow', () => {
        const { renderer, controller } = make({ maxFps: 30 });
        controller.setScene(SCENE);
        controller.resize(800, 600, 1);
        let now = 0;
        for (let i = 0; i < 20; i++) {
            controller.setValues({ fLift: i });
            let calls = 0;
            controller.frame(now, () => now + (calls++ === 0 ? 0 : 60));     // every picture takes 60 ms
            now += 100;
        }
        const last = renderer.of('resize').pop().args;
        expect(last).toEqual([800, 600, 0.75]);
    });
    it('draws even without a scene (an empty view)', () => {
        const { renderer, controller } = make();
        expect(controller.frame(0)).toBe(true);
        expect(renderer.renders).toBe(1);
    });
});

describe('controller: resize', () => {
    it('passes size and pixel ratio on and asks for a picture', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.frame(0);
        controller.resize(640, 480, 2);
        expect(renderer.of('resize')[0].args).toEqual([640, 480, 2]);
        expect(controller.frame(100)).toBe(true);
    });
    for (const [w, h] of [[0, 100], [100, 0], [-5, 5], [NaN, 5], [undefined, undefined]]) {
        it('ignores a size of ' + String(w) + ' x ' + String(h), () => {
            const { renderer, controller } = make();
            controller.resize(w, h, 1);
            expect(renderer.of('resize')).toHaveLength(0);
        });
    }
    for (const ratio of [0, -1, NaN, undefined]) {
        it('uses pixel ratio 1 when it is ' + String(ratio), () => {
            const { renderer, controller } = make();
            controller.resize(100, 100, ratio);
            expect(renderer.of('resize')[0].args).toEqual([100, 100, 1]);
        });
    }
});

describe('controller: pointer input', () => {
    const ready = (options) => {
        const m = make(options);
        m.controller.setScene(SCENE);
        m.controller.resize(400, 400, 1);
        m.renderer.calls.length = 0;
        m.events.length = 0;
        return m;
    };
    it('a drag turns the camera', () => {
        const { renderer, controller } = ready();
        controller.pointerDown(1, 100, 100);
        controller.pointerMove(1, 150, 100);
        const cam = renderer.of('setCamera').pop().args[0];
        expect(cam[0]).toBeLessThan(0);
        expect(Math.hypot(cam[0], cam[1], cam[2])).toBeCloseTo(500, 1e-6);
    });
    it('a small wobble does not turn the camera', () => {
        const { renderer, controller } = ready();
        controller.pointerDown(1, 100, 100);
        controller.pointerMove(1, 103, 102);
        expect(renderer.of('setCamera')).toHaveLength(0);
    });
    it('a press picks a part and raises onPartPressed', () => {
        const { renderer, events, controller } = ready();
        renderer.pickResult = 'lamp';
        controller.pointerDown(1, 200, 210);
        controller.pointerUp(1, 201, 211);
        expect(renderer.of('pick')[0].args).toEqual([201, 211]);
        expect(events).toEqual([['pressed', { part: 'lamp' }]]);
    });
    it('a press on empty space raises nothing', () => {
        const { events, controller } = ready();
        controller.pointerDown(1, 200, 210);
        controller.pointerUp(1, 200, 210);
        expect(events).toEqual([]);
    });
    it('a drag does not count as a press', () => {
        const { renderer, events, controller } = ready();
        renderer.pickResult = 'lamp';
        controller.pointerDown(1, 100, 100);
        controller.pointerMove(1, 180, 100);
        controller.pointerUp(1, 180, 100);
        expect(renderer.of('pick')).toHaveLength(0);
        expect(events).toEqual([]);
    });
    it('a drag that returns to its start is still a drag', () => {
        const { renderer, controller } = ready();
        renderer.pickResult = 'lamp';
        controller.pointerDown(1, 100, 100);
        controller.pointerMove(1, 180, 100);
        controller.pointerMove(1, 100, 100);
        controller.pointerUp(1, 100, 100);
        expect(renderer.of('pick')).toHaveLength(0);
    });
    it('a pinch apart moves the camera closer', () => {
        const { renderer, controller } = ready();
        controller.pointerDown(1, 150, 200);
        controller.pointerDown(2, 250, 200);
        controller.pointerMove(2, 350, 200);
        const cam = renderer.of('setCamera').pop().args[0];
        expect(Math.hypot(cam[0], cam[1], cam[2])).toBeCloseTo(250, 1e-6);
    });
    it('a pinch together moves the camera away', () => {
        const { renderer, controller } = ready();
        controller.pointerDown(1, 100, 200);
        controller.pointerDown(2, 300, 200);
        controller.pointerMove(2, 200, 200);
        const cam = renderer.of('setCamera').pop().args[0];
        expect(Math.hypot(cam[0], cam[1], cam[2])).toBeCloseTo(1000, 1e-6);
    });
    it('lifting one finger of a pinch does not press', () => {
        const { renderer, events, controller } = ready();
        renderer.pickResult = 'lamp';
        controller.pointerDown(1, 100, 200);
        controller.pointerDown(2, 300, 200);
        controller.pointerUp(2, 300, 200);
        expect(events).toEqual([]);
    });
    it('the wheel zooms', () => {
        const { renderer, controller } = ready();
        controller.wheel(120);
        expect(Math.hypot(...renderer.of('setCamera').pop().args[0])).toBeCloseTo(550, 1e-6);
        controller.wheel(-120);
        expect(Math.hypot(...renderer.of('setCamera').pop().args[0])).toBeCloseTo(500, 1e-6);
    });
    for (const d of [0, NaN, undefined, Infinity]) {
        it('ignores a wheel delta of ' + String(d), () => {
            const { renderer, controller } = ready();
            controller.wheel(d);
            expect(renderer.of('setCamera')).toHaveLength(0);
        });
    }
    it('camera movement asks for a picture', () => {
        const { controller } = ready();
        controller.frame(0);
        controller.wheel(120);
        expect(controller.frame(100)).toBe(true);
    });
    it('with Interactive off a drag and the wheel do nothing', () => {
        const { renderer, controller } = ready();
        controller.setInteractive(false);
        controller.pointerDown(1, 100, 100);
        controller.pointerMove(1, 200, 100);
        controller.wheel(120);
        expect(renderer.of('setCamera')).toHaveLength(0);
    });
    it('with Interactive off a press still picks', () => {
        const { renderer, events, controller } = ready();
        controller.setInteractive(false);
        renderer.pickResult = 'base';
        controller.pointerDown(1, 10, 10);
        controller.pointerUp(1, 10, 10);
        expect(events).toEqual([['pressed', { part: 'base' }]]);
    });
    it('a cancelled pointer is forgotten', () => {
        const { renderer, events, controller } = ready();
        renderer.pickResult = 'lamp';
        controller.pointerDown(1, 10, 10);
        controller.pointerCancel(1);
        controller.pointerUp(1, 10, 10);
        expect(events).toEqual([]);
    });
    it('moves and releases of unknown pointers are ignored', () => {
        const { renderer, events, controller } = ready();
        controller.pointerMove(9, 10, 10);
        controller.pointerUp(9, 10, 10);
        expect(renderer.calls).toHaveLength(0);
        expect(events).toEqual([]);
    });
    it('pointer input without a scene is ignored', () => {
        const { renderer, controller } = make();
        controller.pointerDown(1, 10, 10);
        controller.pointerMove(1, 100, 10);
        controller.pointerUp(1, 100, 10);
        controller.wheel(120);
        expect(renderer.calls).toHaveLength(0);
    });
    it('resetCamera goes back to the scene pose', () => {
        const { renderer, controller } = ready();
        controller.pointerDown(1, 100, 100);
        controller.pointerMove(1, 250, 160);
        controller.pointerUp(1, 250, 160);
        controller.wheel(120);
        controller.resetCamera();
        const cam = renderer.of('setCamera').pop().args[0];
        expect(cam[0]).toBeCloseTo(0, 1e-6);
        expect(cam[1]).toBeCloseTo(0, 1e-6);
        expect(cam[2]).toBeCloseTo(500, 1e-6);
    });
    it('resetCamera without a scene does nothing', () => {
        const { renderer, controller } = make();
        controller.resetCamera();
        expect(renderer.calls).toHaveLength(0);
    });
});

describe('controller: dispose', () => {
    it('disposes the renderer and forgets the scene', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.dispose();
        expect(renderer.disposed).toBe(true);
        expect(controller.scene).toBeNull();
    });
    it('a model that arrives after dispose raises nothing', async () => {
        const { events, controller } = make();
        controller.setScene({ parts: [{ name: 'pump', shape: 'stl', url: 'p.stl' }] });
        controller.dispose();
        await tick();
        expect(events).toEqual([]);
    });
});

// controller.js 1.1 (review 2026-12-06, Y-F1 and Y-F2)
describe('controller: leaving the page in mid-touch', () => {
    const ready = () => {
        const m = make();
        m.controller.setScene(SCENE);
        m.controller.resize(400, 400, 1);
        m.renderer.pickResult = 'base';
        m.events.length = 0;
        return m;
    };
    const tap = (controller, id) => { controller.pointerDown(id, 50, 50); controller.pointerUp(id, 50, 50); };
    it('a tap presses a part', () => {
        const { events, controller } = ready();
        tap(controller, 1);
        expect(events).toEqual([['pressed', { part: 'base' }]]);
    });
    it('without cancelPointers a finger that never came up blocks every later tap (what 1.0 did)', () => {
        const { events, controller } = ready();
        controller.pointerDown(1, 50, 50);          // down, then the page is switched: no "up" arrives
        tap(controller, 2);
        expect(events).toEqual([]);
        expect(controller.pointers.size).toBe(1);
    });
    it('cancelPointers forgets the finger, and taps work again', () => {
        const { events, controller } = ready();
        controller.pointerDown(1, 50, 50);
        controller.cancelPointers();
        expect(controller.pointers.size).toBe(0);
        tap(controller, 2);
        expect(events).toEqual([['pressed', { part: 'base' }]]);
    });
    it('after cancelPointers one finger turns the camera again instead of zooming', () => {
        const { renderer, controller } = ready();
        controller.pointerDown(1, 50, 50);
        controller.cancelPointers();
        renderer.calls.length = 0;
        controller.pointerDown(2, 100, 100);
        controller.pointerMove(2, 150, 100);
        const cam = renderer.of('setCamera').pop().args[0];
        expect(Math.hypot(cam[0], cam[1], cam[2])).toBeCloseTo(500, 1e-6);      // turned: the distance did not change
        expect(cam[0]).toBeLessThan(0);
    });
    it('cancelPointers ends a pinch', () => {
        const { controller } = ready();
        controller.pointerDown(1, 100, 100);
        controller.pointerDown(2, 200, 100);
        expect(controller.pinchDistance).toBe(100);
        controller.cancelPointers();
        expect(controller.pinchDistance).toBe(0);
    });
});

describe('controller: a picture without a change', () => {
    it('requestRender draws the scene again (the WebGL context came back)', () => {
        const { renderer, controller } = make();
        controller.setScene(SCENE);
        controller.frame(0);
        expect(controller.frame(1000)).toBe(false);
        controller.requestRender();
        expect(controller.frame(2000)).toBe(true);
        expect(renderer.renders).toBe(2);
    });
});

describe('controller: drawing cannot keep up', () => {
    /** Draw `count` pictures that each take `ms` milliseconds, with values changing before every one. */
    const drive = (controller, ms, count) => {
        let now = 0, drawn = 0;
        for (let guard = 0; drawn < count && guard < 100000; guard++) {
            controller.setValues({ fLift: guard % 100 });
            let clock = now;
            if (controller.frame(now, () => { const t = clock; clock += ms; return t; })) { drawn++; }
            now += 10;
        }
        return now;
    };
    it('raises onSlow once, with the time a picture takes and the new gap', () => {
        const { events, controller } = make({ maxFps: 30 });
        controller.setScene(SCENE);
        controller.resize(400, 400, 1);
        events.length = 0;
        drive(controller, 300, 120);
        const slow = events.filter((e) => e[0] === 'slow');
        expect(slow).toHaveLength(1);
        expect(slow[0][1]).toEqual({ pictureMs: 300, intervalMs: 600 });
    });
    it('does not raise onSlow for a scene that draws fast', () => {
        const { events, controller } = make({ maxFps: 30 });
        controller.setScene(SCENE);
        controller.resize(400, 400, 1);
        drive(controller, 2, 200);
        expect(events.filter((e) => e[0] === 'slow')).toEqual([]);
    });
    it('a new scene may report again', () => {
        const { events, controller } = make({ maxFps: 30 });
        controller.setScene(SCENE);
        controller.resize(400, 400, 1);
        drive(controller, 300, 120);
        controller.setScene(SCENE);
        expect(controller.scheduler.backoff).toBe(0);
        expect(controller.scheduler.takeOverload()).toBe(false);
    });
});

describe('controller: triangle budget of a scene', () => {
    const three = { parts: [{ name: 'a', shape: 'stl', url: 'a.stl' }, { name: 'b', shape: 'stl', url: 'b.stl' }, { name: 'c', shape: 'stl', url: 'c.stl' }] };
    it('counts the triangles of the models it loaded', async () => {
        const { renderer, events, controller } = make();
        renderer.modelTriangles = { a: 1000, b: 2000 };
        controller.setScene(three);
        await tick();
        expect(controller.triangles).toBe(3000);                // c reports no count: counted as 0
        expect(events.map((e) => e[0])).toEqual(['loaded']);
    });
    it('takes out the model that goes over the budget and names it', async () => {
        const { renderer, events, controller } = make();
        renderer.modelTriangles = { a: LIMITS.triangles - 10, b: 11, c: 5 };
        controller.setScene(three);
        await tick();
        expect(renderer.of('dropModel').map((c) => c.args[0])).toEqual(['b']);
        expect(controller.triangles).toBe(LIMITS.triangles - 5);
        const errors = events.filter((e) => e[0] === 'error');
        expect(errors).toHaveLength(1);
        expect(errors[0][1].errors).toHaveMessage('part "b": its model has 11 triangles');
        expect(errors[0][1].errors).toHaveMessage('the limit for all models of a scene together is ' + LIMITS.triangles);
        expect(events[events.length - 1][0]).toBe('loaded');
    });
    it('a model exactly at the budget is accepted', async () => {
        const { renderer, events, controller } = make();
        renderer.modelTriangles = { a: LIMITS.triangles };
        controller.setScene({ parts: [{ name: 'a', shape: 'stl', url: 'a.stl' }] });
        await tick();
        expect(renderer.of('dropModel')).toHaveLength(0);
        expect(events.map((e) => e[0])).toEqual(['loaded']);
    });
    it('starts counting again with a new scene', async () => {
        const { renderer, controller } = make();
        renderer.modelTriangles = { a: 500 };
        controller.setScene({ parts: [{ name: 'a', shape: 'stl', url: 'a.stl' }] });
        await tick();
        controller.setScene({ parts: [{ name: 'a', shape: 'stl', url: 'a.stl' }] });
        await tick();
        expect(controller.triangles).toBe(500);
    });
    it('works with a renderer that has no dropModel', async () => {
        const { renderer, events, controller } = make();
        renderer.dropModel = undefined;
        renderer.modelTriangles = { a: LIMITS.triangles + 1 };
        controller.setScene({ parts: [{ name: 'a', shape: 'stl', url: 'a.stl' }] });
        await tick();
        expect(events[0][0]).toBe('error');
    });
});
