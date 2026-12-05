// Unit tests: core/color.js
import { parseColor, toHex } from '../Scene3d/core/color.js';
import { describe, expect, it } from './harness.js';

describe('color: parseColor accepts', () => {
    const cases = [
        ['#000000', [0, 0, 0, 1]], ['#ffffff', [1, 1, 1, 1]], ['#FF0000', [1, 0, 0, 1]], ['#00ff00', [0, 1, 0, 1]],
        ['#0000ff', [0, 0, 1, 1]], ['#fff', [1, 1, 1, 1]], ['#f00', [1, 0, 0, 1]], ['#f008', [1, 0, 0, 0x88 / 255]],
        ['#00000000', [0, 0, 0, 0]], ['#ffffff80', [1, 1, 1, 0x80 / 255]], ['  #2e7d32  ', [0x2e / 255, 0x7d / 255, 0x32 / 255, 1]],
        ['rgb(255, 0, 0)', [1, 0, 0, 1]], ['rgb(0,0,0)', [0, 0, 0, 1]], ['rgba(255, 255, 255, 0.5)', [1, 1, 1, 0.5]],
        ['rgba(40, 44, 50, 1)', [40 / 255, 44 / 255, 50 / 255, 1]], ['RGB(0, 128, 255)', [0, 128 / 255, 1, 1]],
        ['rgba(300, -5, 0, 2)', [1, 0, 0, 1]], ['rgb(10 20 30)', [10 / 255, 20 / 255, 30 / 255, 1]]
    ];
    for (const [text, want] of cases) {
        it(JSON.stringify(text), () => {
            const c = parseColor(text);
            expect(c === null).toBe(false);
            expect(c.r).toBeCloseTo(want[0]);
            expect(c.g).toBeCloseTo(want[1]);
            expect(c.b).toBeCloseTo(want[2]);
            expect(c.a).toBeCloseTo(want[3]);
        });
    }
});

describe('color: parseColor rejects', () => {
    const bad = ['', 'red', '#12', '#12345', '#1234567', '#gggggg', 'rgb()', 'rgb(1,2)', 'rgb(1,2,3,4,5)', 'rgb(a,b,c)', 'hsl(0, 100%, 50%)',
        '%s%PLC1.MAIN.x%/s%', 'ffffff', '# ffffff', null, undefined, 0, 16777215, {}, [], true];
    for (const text of bad) {
        it(JSON.stringify(text) === undefined ? 'undefined' : JSON.stringify(text), () => {
            expect(parseColor(text)).toBeNull();
        });
    }
});

describe('color: toHex', () => {
    const cases = [[{ r: 0, g: 0, b: 0 }, '#000000'], [{ r: 1, g: 1, b: 1 }, '#ffffff'], [{ r: 1, g: 0, b: 0 }, '#ff0000'],
        [{ r: 0.5, g: 0.5, b: 0.5 }, '#808080'], [{ r: 2, g: -1, b: 0 }, '#ff0000']];
    for (const [c, want] of cases) {
        it(want + ' from ' + JSON.stringify(c), () => expect(toHex(c)).toBe(want));
    }
    it('round trip of a hex colour', () => {
        for (const h of ['#2e7d32', '#f9a825', '#c62828', '#1c1e22', '#3c82c8']) {
            expect(toHex(parseColor(h))).toBe(h);
        }
    });
});
