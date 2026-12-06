// Unit tests: core/stl.js
import { checkStlSize, isBinaryStl, MAX_ASCII_BYTES, MAX_BINARY_BYTES, MAX_BYTES, MAX_TRIANGLES, parseStl } from '../Scene3d/core/stl.js';
import { describe, expect, it } from './harness.js';

/** Build a binary STL from triangles [[normal], [a], [b], [c]]. */
function binary(triangles, declaredCount) {
    const buffer = new ArrayBuffer(84 + triangles.length * 50);
    const view = new DataView(buffer);
    view.setUint32(80, declaredCount === undefined ? triangles.length : declaredCount, true);
    triangles.forEach((t, i) => {
        t.forEach((vec, v) => vec.forEach((n, a) => view.setFloat32(84 + i * 50 + v * 12 + a * 4, n, true)));
    });
    return buffer;
}

function ascii(text) {
    const bytes = new Uint8Array(text.length);
    for (let i = 0; i < text.length; i++) { bytes[i] = text.charCodeAt(i) & 0xff; }
    return bytes.buffer;
}

const TRI = [[0, 0, 1], [0, 0, 0], [10, 0, 0], [0, 10, 0]];
const ASCII_ONE = 'solid test\n facet normal 0 0 1\n  outer loop\n   vertex 0 0 0\n   vertex 10 0 0\n   vertex 0 10 0\n  endloop\n endfacet\nendsolid test\n';

describe('stl: binary', () => {
    it('recognises a binary file by its size', () => {
        expect(isBinaryStl(binary([TRI]))).toBe(true);
        expect(isBinaryStl(binary([TRI, TRI]))).toBe(true);
        expect(isBinaryStl(new ArrayBuffer(10))).toBe(false);
        expect(isBinaryStl(binary([TRI], 5))).toBe(false);
        expect(isBinaryStl(ascii(ASCII_ONE))).toBe(false);
    });
    it('reads one triangle', () => {
        const m = parseStl(binary([TRI]));
        expect(m.triangles).toBe(1);
        expect(Array.from(m.positions)).toEqual([0, 0, 0, 10, 0, 0, 0, 10, 0]);
        expect(Array.from(m.normals)).toEqual([0, 0, 1, 0, 0, 1, 0, 0, 1]);
    });
    it('reads many triangles', () => {
        const tris = [];
        for (let i = 0; i < 100; i++) { tris.push([[0, 0, 1], [i, 0, 0], [i + 1, 0, 0], [i, 1, 0]]); }
        const m = parseStl(binary(tris));
        expect(m.triangles).toBe(100);
        expect(m.positions.length).toBe(900);
        expect(m.positions[99 * 9]).toBe(99);
    });
    it('computes bounds', () => {
        const m = parseStl(binary([[[0, 0, 1], [-5, 2, 0], [10, -3, 0], [0, 10, 7]]]));
        expect(m.bounds).toEqual({ min: [-5, -3, 0], max: [10, 10, 7] });
    });
    it('reads a file with no triangles', () => {
        const m = parseStl(binary([]));
        expect(m.triangles).toBe(0);
        expect(m.positions.length).toBe(0);
    });
    it('computes the normal when the file gives none', () => {
        const m = parseStl(binary([[[0, 0, 0], [0, 0, 0], [10, 0, 0], [0, 10, 0]]]));
        expect(Array.from(m.normals)).toEqual([0, 0, 1, 0, 0, 1, 0, 0, 1]);
    });
    it('computes a normal that points along -X', () => {
        const m = parseStl(binary([[[0, 0, 0], [0, 0, 0], [0, 0, 5], [0, 5, 0]]]));
        expect(m.normals[0]).toBeCloseTo(-1);
        expect(m.normals[1]).toBeCloseTo(0);
        expect(m.normals[2]).toBeCloseTo(0);
    });
    it('gives a unit normal for a slanted triangle', () => {
        const m = parseStl(binary([[[0, 0, 0], [0, 0, 0], [3, 0, 4], [0, 7, 0]]]));
        expect(Math.hypot(m.normals[0], m.normals[1], m.normals[2])).toBeCloseTo(1, 1e-5);
    });
    it('gives a fixed normal for a triangle without area', () => {
        const m = parseStl(binary([[[0, 0, 0], [1, 1, 1], [1, 1, 1], [1, 1, 1]]]));
        expect(Array.from(m.normals).slice(0, 3)).toEqual([0, 0, 1]);
    });
    it('keeps a normal the file gives', () => {
        const m = parseStl(binary([[[1, 0, 0], [0, 0, 0], [10, 0, 0], [0, 10, 0]]]));
        expect(Array.from(m.normals).slice(0, 3)).toEqual([1, 0, 0]);
    });
    it('refuses a coordinate that is not a number', () => {
        expect(() => parseStl(binary([[[0, 0, 1], [NaN, 0, 0], [10, 0, 0], [0, 10, 0]]]))).toThrow('not a number');
    });
    it('refuses more triangles than the limit', () => {
        const buffer = new ArrayBuffer(84 + (MAX_TRIANGLES + 1) * 50);
        new DataView(buffer).setUint32(80, MAX_TRIANGLES + 1, true);
        expect(() => parseStl(buffer)).toThrow('the limit is ' + MAX_TRIANGLES);
    });
    it('ignores what the 80 byte header says, even "solid"', () => {
        const buffer = binary([TRI]);
        new Uint8Array(buffer).set([115, 111, 108, 105, 100, 32], 0);     // "solid "
        expect(parseStl(buffer).triangles).toBe(1);
    });
});

describe('stl: ASCII', () => {
    it('reads one facet', () => {
        const m = parseStl(ascii(ASCII_ONE));
        expect(m.triangles).toBe(1);
        expect(Array.from(m.positions)).toEqual([0, 0, 0, 10, 0, 0, 0, 10, 0]);
        expect(Array.from(m.normals)).toEqual([0, 0, 1, 0, 0, 1, 0, 0, 1]);
    });
    it('reads exponent notation and signs', () => {
        const text = 'solid s\nfacet normal 0.0e+00 0.0e+00 1.0e+00\nouter loop\nvertex -1.5e+01 +2.5E0 .5\nvertex 1e1 0 0\nvertex 0 1e1 0\nendloop\nendfacet\nendsolid';
        const m = parseStl(ascii(text));
        expect(Array.from(m.positions).slice(0, 3)).toEqual([-15, 2.5, 0.5]);
    });
    it('reads several facets with Windows line ends and tabs', () => {
        const facet = 'facet normal 0 0 1\r\n\touter loop\r\n\t\tvertex 0 0 0\r\n\t\tvertex 1 0 0\r\n\t\tvertex 0 1 0\r\n\tendloop\r\nendfacet\r\n';
        const m = parseStl(ascii('solid w\r\n' + facet + facet + facet + 'endsolid w\r\n'));
        expect(m.triangles).toBe(3);
    });
    it('computes the normal when the file gives none', () => {
        const m = parseStl(ascii(ASCII_ONE.replace('normal 0 0 1', 'normal 0 0 0')));
        expect(Array.from(m.normals).slice(0, 3)).toEqual([0, 0, 1]);
    });
    it('accepts leading white space before "solid"', () => {
        expect(parseStl(ascii('\n  ' + ASCII_ONE)).triangles).toBe(1);
    });
    it('computes bounds', () => {
        expect(parseStl(ascii(ASCII_ONE)).bounds).toEqual({ min: [0, 0, 0], max: [10, 10, 0] });
    });
});

describe('stl: rejected input', () => {
    const cases = [
        ['an empty file', new ArrayBuffer(0), 'empty'],
        ['text that is not STL', ascii('hello world, this is a text file and not a model at all, really not'), 'not an STL file'],
        ['"solid" without any facet', ascii('solid nothing\nendsolid nothing\n'), 'no triangles found'],
        ['a binary file cut short', binary([TRI, TRI]).slice(0, 100), 'not an STL file'],
        ['a facet with a missing vertex', ascii('solid s\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nendloop\nendfacet\nendsolid'), 'no triangles found']
    ];
    for (const [title, data, message] of cases) {
        it(title, () => expect(() => parseStl(data)).toThrow(message));
    }
    for (const v of [null, undefined, 'solid', 5, {}, new Uint8Array(4)]) {
        it('refuses ' + Object.prototype.toString.call(v) + ' instead of an ArrayBuffer', () => expect(() => parseStl(v)).toThrow('ArrayBuffer'));
    }
});

// Byte limits (stl.js 1.1, review 2026-12-06 Y-F1): refuse by size before any work is done.
describe('stl: size limits', () => {
    it('the binary limit is the size of a file with the most triangles allowed', () => expect(MAX_BINARY_BYTES).toBe(84 + MAX_TRIANGLES * 50));
    it('the overall limit is the larger of the two', () => expect(MAX_BYTES).toBe(Math.max(MAX_BINARY_BYTES, MAX_ASCII_BYTES)));
    it('checkStlSize accepts a size up to the limit', () => {
        checkStlSize(0);
        checkStlSize(MAX_BYTES);
        expect(true).toBe(true);
    });
    it('checkStlSize refuses a larger size and names both sizes', () => {
        expect(() => checkStlSize(MAX_BYTES + 1)).toThrow('the limit is ' + Math.round(MAX_BYTES / 1048576) + ' MB');
        expect(() => checkStlSize(80 * 1048576)).toThrow('the STL file is 80.0 MB');
    });
    for (const v of [NaN, undefined, null, 'abc', Infinity]) {
        it('checkStlSize says nothing when the size is not known (' + String(v) + ')', () => {
            checkStlSize(Number(v === null ? NaN : v));
            expect(true).toBe(true);
        });
    }
    it('refuses an ASCII file above the ASCII limit before it reads it', () => {
        const bytes = new Uint8Array(MAX_ASCII_BYTES + 1);          // zeros after the first line: never parsed
        bytes.set([115, 111, 108, 105, 100, 32, 120, 10], 0);       // "solid x\n"
        const started = Date.now();
        expect(() => parseStl(bytes.buffer)).toThrow('the limit for ASCII is ' + Math.round(MAX_ASCII_BYTES / 1048576) + ' MB');
        expect(Date.now() - started).toBeLessThan(1000);
    });
    it('says "not an STL file" for large data that is neither, without reading all of it', () => {
        const bytes = new Uint8Array(MAX_ASCII_BYTES + 1);
        bytes.fill(65);
        expect(() => parseStl(bytes.buffer)).toThrow('not an STL file');
    });
    it('still reads an ASCII file below the limit', () => expect(parseStl(ascii(ASCII_ONE)).triangles).toBe(1));
});
