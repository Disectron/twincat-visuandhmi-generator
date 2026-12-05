// Unit tests: core/convert.js
import { sameJson, toBoolean, toNumber, toObject } from '../Scene3d/core/convert.js';
import { describe, expect, it } from './harness.js';

describe('convert: toObject', () => {
    it('passes an object through unchanged', () => { const o = { a: 1 }; expect(toObject(o)).toBe(o); });
    it('parses JSON text of an object', () => expect(toObject('{"parts": []}')).toEqual({ parts: [] }));
    it('parses JSON text with leading white space', () => expect(toObject('  {"a": 1}')).toEqual({ a: 1 }));
    const nothing = [null, undefined, '', 'abc', '[1,2]', '{broken', 12, true, [], [1], '"text"', 'null'];
    for (const v of nothing) {
        it('gives null for ' + (JSON.stringify(v) === undefined ? 'undefined' : JSON.stringify(v)), () => expect(toObject(v)).toBeNull());
    }
});

describe('convert: toNumber', () => {
    const cases = [[5, 5], [0, 0], [-2.5, -2.5], ['12', 12], [' 3.5 ', 3.5], ['1e2', 100], [null, 30], [undefined, 30], ['', 30],
        ['abc', 30], [NaN, 30], [Infinity, 30], [true, 30], [{}, 30], [[], 30]];
    for (const [v, want] of cases) {
        it(String(JSON.stringify(v)) + ' -> ' + want, () => expect(toNumber(v, 30)).toBe(want));
    }
});

describe('convert: toBoolean', () => {
    const cases = [[true, true], [false, false], [1, true], [0, false], ['true', true], ['FALSE', false], [' True ', true],
        [null, true], [undefined, true], ['yes', true], [2, true], [{}, true]];
    for (const [v, want] of cases) {
        it(String(JSON.stringify(v)) + ' -> ' + want + ' (fallback true)', () => expect(toBoolean(v, true)).toBe(want));
    }
    it('uses the fallback false as well', () => expect(toBoolean('maybe', false)).toBe(false));
});

describe('convert: sameJson', () => {
    it('same reference', () => { const o = { a: 1 }; expect(sameJson(o, o)).toBe(true); });
    it('equal content', () => expect(sameJson({ a: [1, 2], b: { c: null } }, { a: [1, 2], b: { c: null } })).toBe(true));
    it('different content', () => expect(sameJson({ a: 1 }, { a: 2 })).toBe(false));
    it('null against undefined', () => expect(sameJson(null, undefined)).toBe(false));
    it('null against null', () => expect(sameJson(null, null)).toBe(true));
    it('object that cannot be written as JSON', () => { const o = {}; o.self = o; expect(sameJson(o, { self: 1 })).toBe(false); });
});
