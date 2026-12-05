// Unit tests: core/scene.js
import { buildOrder, channelsOf, LIMITS, normaliseScene, NUMERIC_PROPERTIES, SHAPES } from '../Scene3d/core/scene.js';
import { describe, expect, it } from './harness.js';

const box = (name, extra) => Object.assign({ name, shape: 'box', size: [10, 20, 30] }, extra || {});
const ok = (raw) => {
    const r = normaliseScene(raw);
    if (r.scene === null) {
        throw new Error('scene was rejected: ' + r.errors.join('; '));
    }
    return r.scene;
};
const errorsOf = (raw) => normaliseScene(raw).errors;

describe('scene: defaults', () => {
    it('accepts the smallest scene', () => {
        const s = ok({ parts: [{ name: 'a' }] });
        expect(s.parts).toHaveLength(1);
        expect(s.parts[0]).toEqual({ name: 'a', shape: 'box', parent: null, size: [100, 100, 100], position: [0, 0, 0],
            rotation: [0, 0, 0], scale: [1, 1, 1], color: '#b0bec5', opacity: 1, visible: true, url: null });
    });
    it('fills camera and lights', () => {
        const s = ok({ parts: [box('a')] });
        expect(s.camera).toEqual({ position: [600, 450, 600], target: [0, 0, 0], fov: 40 });
        expect(s.lights).toEqual({ ambient: 0.7, directional: 0.9 });
        expect(s.background).toBeNull();
        expect(s.motions).toEqual([]);
    });
    it('keeps given values', () => {
        const s = ok({ background: '#1c1e22', camera: { position: [1, 2, 3], target: [0, 1, 0], fov: 60 }, lights: { ambient: 0.2, directional: 1.5 },
            parts: [box('a', { position: [1, 2, 3], rotation: [10, 20, 30], scale: [2, 2, 2], color: '#ff0000', opacity: 0.5, visible: false })] });
        expect(s.background).toBe('#1c1e22');
        expect(s.camera).toEqual({ position: [1, 2, 3], target: [0, 1, 0], fov: 60 });
        expect(s.lights).toEqual({ ambient: 0.2, directional: 1.5 });
        expect(s.parts[0].position).toEqual([1, 2, 3]);
        expect(s.parts[0].rotation).toEqual([10, 20, 30]);
        expect(s.parts[0].scale).toEqual([2, 2, 2]);
        expect(s.parts[0].color).toBe('#ff0000');
        expect(s.parts[0].opacity).toBe(0.5);
        expect(s.parts[0].visible).toBe(false);
    });
    it('does not change the object it was given', () => {
        const raw = { parts: [box('a', { position: [1, 2, 3] })] };
        const copy = JSON.parse(JSON.stringify(raw));
        const s = ok(raw);
        s.parts[0].position[0] = 99;
        expect(raw).toEqual(copy);
    });
});

describe('scene: every shape with its size', () => {
    for (const shape of Object.keys(SHAPES)) {
        const n = SHAPES[shape];
        it(shape + ' takes ' + n + ' size value(s)', () => {
            const part = { name: 'p', shape };
            if (n > 0) { part.size = new Array(n).fill(5); }
            if (shape === 'stl') { part.url = 'Models/p.stl'; }
            const s = ok({ parts: [part] });
            expect(s.parts[0].shape).toBe(shape);
            expect(s.parts[0].size).toEqual(n > 0 ? new Array(n).fill(5) : null);
        });
        if (n > 0) {
            it(shape + ' rejects ' + (n + 1) + ' size values', () => {
                expect(errorsOf({ parts: [{ name: 'p', shape, size: new Array(n + 1).fill(5) }] })).toHaveMessage('size must be a list of ' + n);
            });
            it(shape + ' rejects a size of 0', () => {
                expect(errorsOf({ parts: [{ name: 'p', shape, size: new Array(n).fill(0) }] })).toHaveMessage('greater than 0');
            });
        } else {
            it(shape + ' rejects a size', () => {
                expect(errorsOf({ parts: [{ name: 'p', shape, size: [1], url: 'a.stl' }] })).toHaveMessage('has no size');
            });
        }
    }
});

describe('scene: rejected input', () => {
    const cases = [
        ['not an object: null', null, 'must be an object'],
        ['not an object: list', [], 'must be an object'],
        ['not an object: text', 'scene', 'must be an object'],
        ['no parts', {}, 'at least one part'],
        ['empty parts', { parts: [] }, 'at least one part'],
        ['parts not a list', { parts: {} }, 'at least one part'],
        ['part is not an object', { parts: [5] }, 'parts[0] must be an object'],
        ['part without name', { parts: [{ shape: 'box' }] }, 'parts[0].name'],
        ['name starting with a digit', { parts: [{ name: '1a' }] }, 'parts[0].name'],
        ['name with a space', { parts: [{ name: 'a b' }] }, 'parts[0].name'],
        ['name too long', { parts: [{ name: 'a'.repeat(65) }] }, 'parts[0].name'],
        ['duplicate name', { parts: [box('a'), box('a')] }, 'defined twice'],
        ['unknown shape', { parts: [{ name: 'a', shape: 'torus' }] }, 'shape "torus" is not known'],
        ['size as text', { parts: [{ name: 'a', size: '10' }] }, 'size must be a list'],
        ['size with text inside', { parts: [{ name: 'a', size: [1, 'x', 3] }] }, 'size must be a list'],
        ['size with NaN', { parts: [{ name: 'a', size: [1, NaN, 3] }] }, 'size must be a list'],
        ['negative size', { parts: [{ name: 'a', size: [1, -2, 3] }] }, 'greater than 0'],
        ['position too short', { parts: [box('a', { position: [1, 2] })] }, 'position must be a list of 3'],
        ['rotation as object', { parts: [box('a', { rotation: { x: 1 } })] }, 'rotation must be a list of 3'],
        ['scale with Infinity', { parts: [box('a', { scale: [1, Infinity, 1] })] }, 'scale must be a list of 3'],
        ['bad colour', { parts: [box('a', { color: 'red' })] }, 'is not a colour'],
        ['opacity above 1', { parts: [box('a', { opacity: 1.5 })] }, 'opacity must be a number from 0 to 1'],
        ['opacity as text', { parts: [box('a', { opacity: '1' })] }, 'opacity must be a number'],
        ['visible as number', { parts: [box('a', { visible: 1 })] }, 'visible must be true or false'],
        ['stl without url', { parts: [{ name: 'a', shape: 'stl' }] }, 'needs "url"'],
        ['stl with empty url', { parts: [{ name: 'a', shape: 'stl', url: '  ' }] }, 'needs "url"'],
        ['stl with javascript url', { parts: [{ name: 'a', shape: 'stl', url: 'javascript:alert(1)' }] }, 'file path or an http(s) address'],
        ['stl with data url', { parts: [{ name: 'a', shape: 'stl', url: 'data:text/plain,x' }] }, 'file path or an http(s) address'],
        ['url on a box', { parts: [box('a', { url: 'x.stl' })] }, 'only an stl part has a url'],
        ['parent does not exist', { parts: [box('a', { parent: 'zz' })] }, 'parent "zz" does not exist'],
        ['parent is not text', { parts: [box('a', { parent: 5 })] }, 'parent must be the name'],
        ['part is its own parent', { parts: [box('a', { parent: 'a' })] }, 'form a loop'],
        ['two parts are each other\'s parent', { parts: [box('a', { parent: 'b' }), box('b', { parent: 'a' })] }, 'form a loop'],
        ['loop of three', { parts: [box('a', { parent: 'c' }), box('b', { parent: 'a' }), box('c', { parent: 'b' })] }, 'form a loop'],
        ['bad background', { background: 'blue', parts: [box('a')] }, 'background "blue" is not a colour'],
        ['camera not an object', { camera: 5, parts: [box('a')] }, 'camera must be an object'],
        ['camera position too short', { camera: { position: [1, 2] }, parts: [box('a')] }, 'camera.position'],
        ['camera fov too small', { camera: { fov: 1 }, parts: [box('a')] }, 'camera.fov'],
        ['camera fov too large', { camera: { fov: 170 }, parts: [box('a')] }, 'camera.fov'],
        ['camera on its target', { camera: { position: [1, 1, 1], target: [1, 1, 1] }, parts: [box('a')] }, 'must differ'],
        ['lights not an object', { lights: 1, parts: [box('a')] }, 'lights must be an object'],
        ['negative light', { lights: { ambient: -1 }, parts: [box('a')] }, 'lights.ambient'],
        ['light too strong', { lights: { directional: 11 }, parts: [box('a')] }, 'lights.directional'],
        ['motions not a list', { parts: [box('a')], motions: {} }, 'motions must be a list']
    ];
    for (const [title, raw, message] of cases) {
        it(title, () => {
            const r = normaliseScene(raw);
            expect(r.scene).toBeNull();
            expect(r.errors).toHaveMessage(message);
        });
    }
    it('reports several problems at once', () => {
        const e = errorsOf({ background: 'x', parts: [box('a', { color: 'y', opacity: 5 })] });
        expect(e.length).toBeGreaterThan(2);
    });
    it('refuses more parts than the limit', () => {
        const parts = [];
        for (let i = 0; i <= LIMITS.parts; i++) { parts.push({ name: 'p' + i }); }
        expect(errorsOf({ parts })).toHaveMessage('the limit is ' + LIMITS.parts);
    });
    it('accepts exactly the limit', () => {
        const parts = [];
        for (let i = 0; i < LIMITS.parts; i++) { parts.push({ name: 'p' + i }); }
        expect(ok({ parts }).parts).toHaveLength(LIMITS.parts);
    });
});

describe('scene: motions', () => {
    const base = (m) => ({ parts: [box('a'), box('b')], motions: [m] });
    for (const property of NUMERIC_PROPERTIES) {
        it('accepts a linear motion on ' + property, () => {
            const s = ok(base({ part: 'a', property, channel: 'v', in: [0, 100], out: [0, 50] }));
            expect(s.motions[0]).toEqual({ part: 'a', property, channel: 'v', in: [0, 100], out: [0, 50], clamp: true, states: null });
        });
    }
    it('defaults in and out to 0..1', () => {
        const m = ok(base({ part: 'a', property: 'position.x', channel: 'v' })).motions[0];
        expect(m.in).toEqual([0, 1]);
        expect(m.out).toEqual([0, 1]);
    });
    it('keeps clamp false', () => expect(ok(base({ part: 'a', property: 'position.x', channel: 'v', clamp: false })).motions[0].clamp).toBe(false));
    it('accepts colour states', () => {
        const s = ok(base({ part: 'a', property: 'color', channel: 'b', states: [{ when: true, value: '#00ff00' }, { when: false, value: '#888888' }] }));
        expect(s.motions[0].states).toHaveLength(2);
        expect(s.motions[0].in).toBeNull();
    });
    it('accepts visible states', () => {
        expect(ok(base({ part: 'a', property: 'visible', channel: 'b', states: [{ when: 1, value: true }, { when: 0, value: false }] })).motions).toHaveLength(1);
    });
    it('accepts numeric states', () => {
        expect(ok(base({ part: 'a', property: 'rotation.z', channel: 'n', states: [{ when: 0, value: 0 }, { when: 1, value: 90 }] })).motions).toHaveLength(1);
    });
    it('accepts two motions on different properties of one part', () => {
        const s = ok({ parts: [box('a')], motions: [{ part: 'a', property: 'position.x', channel: 'x' }, { part: 'a', property: 'position.y', channel: 'y' }] });
        expect(s.motions).toHaveLength(2);
    });
    const bad = [
        ['motion is not an object', 5, 'motions[0] must be an object'],
        ['unknown part', { part: 'zz', property: 'position.x', channel: 'v' }, 'part "zz" does not exist'],
        ['missing channel', { part: 'a', property: 'position.x' }, 'channel must be the name'],
        ['empty channel', { part: 'a', property: 'position.x', channel: '' }, 'channel must be the name'],
        ['unknown property', { part: 'a', property: 'size.x', channel: 'v' }, 'property "size.x" is not known'],
        ['equal in values', { part: 'a', property: 'position.x', channel: 'v', in: [5, 5] }, 'must differ'],
        ['in too long', { part: 'a', property: 'position.x', channel: 'v', in: [0, 1, 2] }, 'in must be a list of 2'],
        ['out as text', { part: 'a', property: 'position.x', channel: 'v', out: 'far' }, 'out must be a list of 2'],
        ['clamp as number', { part: 'a', property: 'position.x', channel: 'v', clamp: 1 }, 'clamp must be true or false'],
        ['colour without states', { part: 'a', property: 'color', channel: 'v' }, 'a color motion needs "states"'],
        ['visible without states', { part: 'a', property: 'visible', channel: 'v' }, 'a visible motion needs "states"'],
        ['empty states', { part: 'a', property: 'color', channel: 'v', states: [] }, 'states must be a list'],
        ['state without value', { part: 'a', property: 'color', channel: 'v', states: [{ when: 1 }] }, 'states must be a list'],
        ['state colour that is none', { part: 'a', property: 'color', channel: 'v', states: [{ when: 1, value: 'green' }] }, 'does not fit color'],
        ['visible state that is a number', { part: 'a', property: 'visible', channel: 'v', states: [{ when: 1, value: 1 }] }, 'does not fit visible'],
        ['numeric state that is text', { part: 'a', property: 'position.x', channel: 'v', states: [{ when: 1, value: 'x' }] }, 'does not fit position.x']
    ];
    for (const [title, motion, message] of bad) {
        it('rejects: ' + title, () => {
            const r = normaliseScene(base(motion));
            expect(r.scene).toBeNull();
            expect(r.errors).toHaveMessage(message);
        });
    }
    it('rejects two motions on the same property of one part', () => {
        const e = errorsOf({ parts: [box('a')], motions: [{ part: 'a', property: 'position.x', channel: 'x' }, { part: 'a', property: 'position.x', channel: 'y' }] });
        expect(e).toHaveMessage('already driven');
    });
    it('refuses more motions than the limit', () => {
        const motions = new Array(LIMITS.motions + 1).fill({ part: 'a', property: 'position.x', channel: 'x' });
        expect(errorsOf({ parts: [box('a')], motions })).toHaveMessage('the limit is ' + LIMITS.motions);
    });
});

describe('scene: buildOrder and channelsOf', () => {
    it('keeps the given order without parents', () => {
        expect(buildOrder(ok({ parts: [box('c'), box('a'), box('b')] }))).toEqual(['c', 'a', 'b']);
    });
    it('puts a parent before its child', () => {
        expect(buildOrder(ok({ parts: [box('child', { parent: 'base' }), box('base')] }))).toEqual(['base', 'child']);
    });
    it('handles a chain given in reverse', () => {
        const order = buildOrder(ok({ parts: [box('c', { parent: 'b' }), box('b', { parent: 'a' }), box('a')] }));
        expect(order).toEqual(['a', 'b', 'c']);
    });
    it('lists every part exactly once', () => {
        const s = ok({ parts: [box('a'), box('b', { parent: 'a' }), box('c', { parent: 'a' }), box('d', { parent: 'c' })] });
        expect(buildOrder(s).slice().sort()).toEqual(['a', 'b', 'c', 'd']);
    });
    it('lists channels once, sorted', () => {
        const s = ok({ parts: [box('a')], motions: [{ part: 'a', property: 'position.x', channel: 'z' }, { part: 'a', property: 'position.y', channel: 'b' },
            { part: 'a', property: 'position.z', channel: 'z' }] });
        expect(channelsOf(s)).toEqual(['b', 'z']);
    });
    it('gives no channels for a still scene', () => expect(channelsOf(ok({ parts: [box('a')] }))).toEqual([]));
});
