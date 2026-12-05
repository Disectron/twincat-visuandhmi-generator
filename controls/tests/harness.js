// harness.js - a very small test runner (describe / it / expect) with no dependencies.
//
// It runs in a browser (run.html) and in Node (run-node.mjs), so the unit tests of the 3D control need
// nothing installed beyond a browser and the Python that the MCP server already uses to serve the files.
//
// Version history
//   1.0  2026-12-05  First version.

const suites = [];
let current = null;

export function describe(name, fn) {
    const suite = { name, tests: [] };
    suites.push(suite);
    current = suite;
    fn();
    current = null;
}

export function it(name, fn) {
    if (current === null) {
        throw new Error('it() must be called inside describe()');
    }
    current.tests.push({ name, fn });
}

/** Names and test counts of the registered groups (for a listing that runs nothing). */
export function registered() {
    return suites.map((s) => ({ name: s.name, tests: s.tests.length }));
}

function show(v) {
    try {
        const s = JSON.stringify(v, (k, x) => (x instanceof Map ? { map: Array.from(x.entries()) } : typeof x === 'number' && !Number.isFinite(x) ? String(x) : x));
        return s === undefined ? String(v) : (s.length > 300 ? s.slice(0, 300) + '...' : s);
    } catch (e) {
        return String(v);
    }
}

export function deepEqual(a, b) {
    if (a === b) {
        return true;
    }
    if (typeof a === 'number' && typeof b === 'number') {
        return Number.isNaN(a) && Number.isNaN(b);
    }
    if (a === null || b === null || typeof a !== 'object' || typeof b !== 'object') {
        return false;
    }
    if (ArrayBuffer.isView(a) || ArrayBuffer.isView(b)) {
        return ArrayBuffer.isView(a) && ArrayBuffer.isView(b) && a.length === b.length && Array.prototype.every.call(a, (v, i) => deepEqual(v, b[i]));
    }
    if (Array.isArray(a) !== Array.isArray(b)) {
        return false;
    }
    if (a instanceof Map || b instanceof Map) {
        return a instanceof Map && b instanceof Map && a.size === b.size && Array.from(a.keys()).every((k) => b.has(k) && deepEqual(a.get(k), b.get(k)));
    }
    const ka = Object.keys(a), kb = Object.keys(b);
    return ka.length === kb.length && ka.every((k) => Object.prototype.hasOwnProperty.call(b, k) && deepEqual(a[k], b[k]));
}

function fail(message) {
    throw new Error(message);
}

export function expect(actual) {
    return {
        toBe(expected) { if (actual !== expected) { fail('expected ' + show(actual) + ' to be ' + show(expected)); } },
        toEqual(expected) { if (!deepEqual(actual, expected)) { fail('expected ' + show(actual) + ' to equal ' + show(expected)); } },
        toBeCloseTo(expected, tolerance) {
            const t = tolerance === undefined ? 1e-6 : tolerance;
            if (typeof actual !== 'number' || !(Math.abs(actual - expected) <= t)) { fail('expected ' + show(actual) + ' to be within ' + t + ' of ' + show(expected)); }
        },
        toBeNull() { if (actual !== null) { fail('expected ' + show(actual) + ' to be null'); } },
        toBeTruthy() { if (!actual) { fail('expected ' + show(actual) + ' to be truthy'); } },
        toBeFalsy() { if (actual) { fail('expected ' + show(actual) + ' to be falsy'); } },
        toContain(item) {
            const ok = typeof actual === 'string' ? actual.includes(item) : Array.isArray(actual) && actual.some((x) => deepEqual(x, item));
            if (!ok) { fail('expected ' + show(actual) + ' to contain ' + show(item)); }
        },
        toHaveLength(n) { if (!actual || actual.length !== n) { fail('expected length ' + n + ', got ' + (actual ? actual.length : show(actual)) + ': ' + show(actual)); } },
        toBeGreaterThan(n) { if (!(actual > n)) { fail('expected ' + show(actual) + ' to be greater than ' + n); } },
        toBeLessThan(n) { if (!(actual < n)) { fail('expected ' + show(actual) + ' to be less than ' + n); } },
        toThrow(part) {
            let thrown = null;
            try { actual(); } catch (e) { thrown = e; }
            if (thrown === null) { fail('expected the function to throw'); }
            if (part !== undefined && !String(thrown.message).includes(part)) { fail('expected the error "' + thrown.message + '" to contain "' + part + '"'); }
        },
        /** At least one text of the list contains `part`. */
        toHaveMessage(part) {
            if (!Array.isArray(actual) || !actual.some((m) => String(m).includes(part))) { fail('expected one of ' + show(actual) + ' to contain "' + part + '"'); }
        }
    };
}

/** Run every registered test. `report(line)` receives one line per failure and per suite. */
export async function run(report) {
    const say = report || (() => {});
    let passed = 0;
    const failures = [];
    for (const suite of suites) {
        let ok = 0;
        for (const test of suite.tests) {
            try {
                await test.fn();
                passed++;
                ok++;
            } catch (e) {
                failures.push({ suite: suite.name, test: test.name, message: e && e.message ? e.message : String(e) });
                say('FAIL  ' + suite.name + ' > ' + test.name + ': ' + (e && e.message ? e.message : String(e)));
            }
        }
        say((ok === suite.tests.length ? 'ok    ' : 'FAILED') + ' ' + suite.name + ' (' + ok + '/' + suite.tests.length + ')');
    }
    return { passed, failed: failures.length, total: passed + failures.length, failures };
}
