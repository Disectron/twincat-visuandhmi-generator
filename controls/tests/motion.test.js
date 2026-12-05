// Unit tests: core/motion.js
import { changes, evaluate, mapLinear, matches, readChannel } from '../Scene3d/core/motion.js';
import { normaliseScene } from '../Scene3d/core/scene.js';
import { describe, expect, it } from './harness.js';

const sceneOf = (motions, parts) => {
    const r = normaliseScene({ parts: parts || [{ name: 'a', position: [1, 2, 3], rotation: [10, 20, 30], scale: [1, 1, 1], color: '#111111' }, { name: 'b' }], motions });
    if (r.scene === null) { throw new Error(r.errors.join('; ')); }
    return r.scene;
};

describe('motion: mapLinear', () => {
    const cases = [
        [0, [0, 100], [0, 50], true, 0], [100, [0, 100], [0, 50], true, 50], [50, [0, 100], [0, 50], true, 25],
        [150, [0, 100], [0, 50], true, 50], [-10, [0, 100], [0, 50], true, 0], [150, [0, 100], [0, 50], false, 75],
        [-10, [0, 100], [0, 50], false, -5], [25, [0, 100], [200, 100], true, 175], [5, [10, 0], [0, 1], true, 0.5],
        [4, [4, 20], [0, 100], true, 0], [20, [4, 20], [0, 100], true, 100], [12, [4, 20], [0, 100], true, 50],
        [0.5, [0, 1], [-90, 90], true, 0], [1, [0, 1], [5, 5], true, 5]
    ];
    for (const [v, i, o, clamp, want] of cases) {
        it(v + ' from ' + JSON.stringify(i) + ' to ' + JSON.stringify(o) + (clamp ? '' : ' unclamped') + ' = ' + want, () => {
            expect(mapLinear(v, i, o, clamp)).toBeCloseTo(want);
        });
    }
});

describe('motion: matches', () => {
    const yes = [[true, true], [false, false], [true, 1], [true, 'true'], [true, 'TRUE'], [false, 0], [false, 'false'], [false, 'FALSE'],
        [3, 3], [3, '3'], [3, ' 3 '], ['3', 3], ['Run', 'Run'], [0, 0], [null, null]];
    const no = [[true, false], [true, 0], [true, 2], [true, 'yes'], [false, 1], [false, ''], [3, 4], [3, '4'], [3, ''], ['Run', 'run'],
        ['a', 1], [0, false], [1, true], [null, 0], [0, null], [0, '']];
    for (const [when, value] of yes) {
        it(JSON.stringify(when) + ' matches ' + JSON.stringify(value), () => expect(matches(when, value)).toBe(true));
    }
    for (const [when, value] of no) {
        it(JSON.stringify(when) + ' does not match ' + JSON.stringify(value), () => expect(matches(when, value)).toBe(false));
    }
});

describe('motion: readChannel', () => {
    const values = { fLevel: 42, stTank: { fLevel: 7, stPump: { bRun: true } }, 'a.b': 'direct', zero: 0, nothing: null };
    const cases = [['fLevel', 42], ['stTank.fLevel', 7], ['stTank.stPump.bRun', true], ['a.b', 'direct'], ['zero', 0], ['nothing', null],
        ['missing', undefined], ['stTank.missing', undefined], ['fLevel.deeper', undefined], ['stTank.stPump.bRun.x', undefined]];
    for (const [channel, want] of cases) {
        it(channel, () => expect(readChannel(values, channel)).toBe(want));
    }
    for (const v of [null, undefined, 5, 'text']) {
        it('gives undefined when the values are ' + JSON.stringify(v), () => expect(readChannel(v, 'x')).toBe(undefined));
    }
    it('does not read inherited members', () => expect(readChannel({}, 'toString')).toBe(undefined));
});

describe('motion: evaluate', () => {
    it('gives the base state without motions', () => {
        const s = evaluate(sceneOf([]), {});
        expect(s.get('a')).toEqual({ position: [1, 2, 3], rotation: [10, 20, 30], scale: [1, 1, 1], color: '#111111', opacity: 1, visible: true });
        expect(s.size).toBe(2);
    });
    const axes = [['position.x', 'position', 0], ['position.y', 'position', 1], ['position.z', 'position', 2], ['rotation.x', 'rotation', 0],
        ['rotation.y', 'rotation', 1], ['rotation.z', 'rotation', 2], ['scale.x', 'scale', 0], ['scale.y', 'scale', 1], ['scale.z', 'scale', 2]];
    for (const [property, key, index] of axes) {
        it('drives ' + property + ' and nothing else', () => {
            const scene = sceneOf([{ part: 'a', property, channel: 'v', in: [0, 10], out: [0, 500] }]);
            const base = evaluate(scene, {}).get('a');
            const s = evaluate(scene, { v: 5 }).get('a');
            expect(s[key][index]).toBeCloseTo(250);
            for (const k of ['position', 'rotation', 'scale']) {
                for (let i = 0; i < 3; i++) {
                    if (k !== key || i !== index) { expect(s[k][i]).toBe(base[k][i]); }
                }
            }
        });
    }
    it('clamps by default', () => {
        const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'v', in: [0, 10], out: [0, 100] }]);
        expect(evaluate(scene, { v: 99 }).get('a').position[0]).toBe(100);
        expect(evaluate(scene, { v: -99 }).get('a').position[0]).toBe(0);
    });
    it('does not clamp when clamp is false', () => {
        const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'v', in: [0, 10], out: [0, 100], clamp: false }]);
        expect(evaluate(scene, { v: 20 }).get('a').position[0]).toBe(200);
    });
    it('keeps opacity inside 0..1 even unclamped', () => {
        const scene = sceneOf([{ part: 'a', property: 'opacity', channel: 'v', in: [0, 1], out: [0, 1], clamp: false }]);
        expect(evaluate(scene, { v: 5 }).get('a').opacity).toBe(1);
        expect(evaluate(scene, { v: -5 }).get('a').opacity).toBe(0);
    });
    const ignored = [undefined, null, 'abc', '', NaN, Infinity, {}, []];
    for (const v of ignored) {
        it('leaves the part alone when the channel is ' + (typeof v === 'number' ? String(v) : JSON.stringify(v)), () => {
            const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'v', in: [0, 10], out: [100, 200] }]);
            expect(evaluate(scene, { v }).get('a').position[0]).toBe(1);
        });
    }
    it('reads numbers from text and booleans', () => {
        const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'v', in: [0, 1], out: [0, 100] }]);
        expect(evaluate(scene, { v: '0.5' }).get('a').position[0]).toBe(50);
        expect(evaluate(scene, { v: true }).get('a').position[0]).toBe(100);
        expect(evaluate(scene, { v: false }).get('a').position[0]).toBe(0);
    });
    it('sets a colour by state', () => {
        const scene = sceneOf([{ part: 'a', property: 'color', channel: 'run', states: [{ when: true, value: '#00ff00' }, { when: false, value: '#888888' }] }]);
        expect(evaluate(scene, { run: true }).get('a').color).toBe('#00ff00');
        expect(evaluate(scene, { run: false }).get('a').color).toBe('#888888');
        expect(evaluate(scene, { run: 1 }).get('a').color).toBe('#00ff00');
        expect(evaluate(scene, {}).get('a').color).toBe('#111111');
    });
    it('keeps the base colour when no state matches', () => {
        const scene = sceneOf([{ part: 'a', property: 'color', channel: 'n', states: [{ when: 1, value: '#00ff00' }] }]);
        expect(evaluate(scene, { n: 7 }).get('a').color).toBe('#111111');
    });
    it('takes the first matching state', () => {
        const scene = sceneOf([{ part: 'a', property: 'color', channel: 'n', states: [{ when: 1, value: '#000001' }, { when: 1, value: '#000002' }] }]);
        expect(evaluate(scene, { n: 1 }).get('a').color).toBe('#000001');
    });
    it('sets visibility by state', () => {
        const scene = sceneOf([{ part: 'a', property: 'visible', channel: 'b', states: [{ when: true, value: false }, { when: false, value: true }] }]);
        expect(evaluate(scene, { b: true }).get('a').visible).toBe(false);
        expect(evaluate(scene, { b: false }).get('a').visible).toBe(true);
    });
    it('sets a number by state (an enum that selects an angle)', () => {
        const scene = sceneOf([{ part: 'a', property: 'rotation.z', channel: 'e', states: [{ when: 0, value: 0 }, { when: 1, value: 45 }, { when: 2, value: 90 }] }]);
        expect(evaluate(scene, { e: 2 }).get('a').rotation[2]).toBe(90);
        expect(evaluate(scene, { e: '1' }).get('a').rotation[2]).toBe(45);
    });
    it('reads a channel inside a structure', () => {
        const scene = sceneOf([{ part: 'a', property: 'position.y', channel: 'stTank.fLevel', in: [0, 100], out: [0, 1000] }]);
        expect(evaluate(scene, { stTank: { fLevel: 50 } }).get('a').position[1]).toBe(500);
    });
    it('applies several motions to several parts', () => {
        const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'x', in: [0, 1], out: [0, 10] },
            { part: 'a', property: 'rotation.y', channel: 'r', in: [0, 1], out: [0, 180] }, { part: 'b', property: 'scale.y', channel: 'x', in: [0, 1], out: [1, 3] }]);
        const s = evaluate(scene, { x: 1, r: 0.5 });
        expect(s.get('a').position[0]).toBe(10);
        expect(s.get('a').rotation[1]).toBe(90);
        expect(s.get('b').scale[1]).toBe(3);
    });
    it('never changes the scene itself', () => {
        const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'v', in: [0, 1], out: [0, 10] }]);
        const before = JSON.stringify(scene);
        evaluate(scene, { v: 1 });
        expect(JSON.stringify(scene)).toBe(before);
    });
    it('gives fresh arrays each time', () => {
        const scene = sceneOf([]);
        const one = evaluate(scene, {}), two = evaluate(scene, {});
        one.get('a').position[0] = 999;
        expect(two.get('a').position[0]).toBe(1);
    });
});

describe('motion: changes', () => {
    const scene = sceneOf([{ part: 'a', property: 'position.x', channel: 'x', in: [0, 1], out: [0, 10] },
        { part: 'a', property: 'color', channel: 'c', states: [{ when: 1, value: '#ff0000' }] },
        { part: 'b', property: 'visible', channel: 'v', states: [{ when: 0, value: false }] },
        { part: 'b', property: 'opacity', channel: 'o' }]);
    it('reports everything the first time', () => {
        const d = changes(null, evaluate(scene, {}));
        expect(d).toHaveLength(2);
        expect(d[0].changed).toEqual(['position', 'rotation', 'scale', 'color', 'opacity', 'visible']);
    });
    it('reports nothing when nothing changed', () => {
        expect(changes(evaluate(scene, { x: 0.5 }), evaluate(scene, { x: 0.5 }))).toEqual([]);
    });
    const one = [[{ x: 1 }, 'a', ['position']], [{ c: 1 }, 'a', ['color']], [{ v: 0 }, 'b', ['visible']], [{ o: 0.5 }, 'b', ['opacity']],
        [{ x: 1, c: 1 }, 'a', ['position', 'color']]];
    for (const [values, name, keys] of one) {
        it('reports only ' + keys.join(' + ') + ' of ' + name + ' for ' + JSON.stringify(values), () => {
            const d = changes(evaluate(scene, {}), evaluate(scene, values));
            expect(d).toHaveLength(1);
            expect(d[0].name).toBe(name);
            expect(d[0].changed).toEqual(keys);
        });
    }
    it('reports both parts when both change', () => {
        expect(changes(evaluate(scene, {}), evaluate(scene, { x: 1, v: 0 })).map((c) => c.name)).toEqual(['a', 'b']);
    });
    it('hands over the new state', () => {
        const d = changes(evaluate(scene, {}), evaluate(scene, { x: 1 }));
        expect(d[0].state.position[0]).toBe(10);
    });
});
