// Unit tests: core/orbit.js
import { Orbit, POLAR_MAX, POLAR_MIN } from '../Scene3d/core/orbit.js';
import { describe, expect, it } from './harness.js';

const close = (a, b) => { for (let i = 0; i < 3; i++) { expect(a[i]).toBeCloseTo(b[i], 1e-6); } };
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

describe('orbit: pose', () => {
    const poses = [[[600, 450, 600], [0, 0, 0]], [[0, 100, 500], [0, 100, 0]], [[-300, 50, 10], [20, 30, 40]], [[10, 10, -10], [0, 0, 0]],
        [[100, 500, 100], [0, 0, 0]], [[100, -200, 100], [0, 0, 0]]];
    for (const [position, target] of poses) {
        it('returns the position it was given: ' + JSON.stringify(position), () => {
            close(new Orbit(position, target).position(), position);
        });
    }
    it('keeps a camera straight above the target off the pole', () => {
        const o = new Orbit([0, 500, 0], [0, 0, 0]);
        expect(o.polar).toBe(POLAR_MIN);
        expect(distance(o.position(), [0, 0, 0])).toBeCloseTo(500, 1e-6);
    });
    it('keeps a camera straight below the target off the pole', () => {
        expect(new Orbit([0, -500, 0], [0, 0, 0]).polar).toBe(POLAR_MAX);
    });
    it('copies the target', () => {
        const target = [1, 2, 3];
        const o = new Orbit([10, 10, 10], target);
        target[0] = 99;
        expect(o.target).toEqual([1, 2, 3]);
    });
});

describe('orbit: rotate', () => {
    it('keeps the distance to the target', () => {
        const o = new Orbit([600, 450, 600], [0, 100, 0]);
        const before = distance(o.position(), o.target);
        for (const [dx, dy] of [[10, 0], [0, 10], [-250, 40], [1000, -1000], [3, 3]]) {
            o.rotate(dx, dy, 400);
            expect(distance(o.position(), o.target)).toBeCloseTo(before, 1e-6);
        }
    });
    it('a drag of the full view height turns half a circle', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.rotate(400, 0, 400);
        close(o.position(), [0, 0, -500]);
    });
    it('dragging right moves the camera to the left (the scene follows the finger)', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.rotate(50, 0, 400);
        expect(o.position()[0]).toBeLessThan(0);
    });
    it('dragging down raises the camera', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.rotate(0, 50, 400);
        expect(o.position()[1]).toBeGreaterThan(0);
    });
    it('never passes the upper pole', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.rotate(0, 100000, 400);
        expect(o.polar).toBe(POLAR_MIN);
    });
    it('never passes the lower pole', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.rotate(0, -100000, 400);
        expect(o.polar).toBe(POLAR_MAX);
    });
    it('survives a view height of 0', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.rotate(1, 1, 0);
        expect(o.position().every(Number.isFinite)).toBe(true);
    });
});

describe('orbit: zoom', () => {
    it('halves the distance', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.zoom(0.5);
        expect(o.distance).toBeCloseTo(250);
        close(o.position(), [0, 0, 250]);
    });
    it('doubles the distance', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        o.zoom(2);
        expect(o.distance).toBeCloseTo(1000);
    });
    it('stops at a tenth of the home distance', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        for (let i = 0; i < 50; i++) { o.zoom(0.5); }
        expect(o.distance).toBeCloseTo(50);
    });
    it('stops at ten times the home distance', () => {
        const o = new Orbit([0, 0, 500], [0, 0, 0]);
        for (let i = 0; i < 50; i++) { o.zoom(2); }
        expect(o.distance).toBeCloseTo(5000);
    });
    for (const bad of [0, -1, NaN, Infinity, undefined, null, 'x']) {
        it('ignores a factor of ' + String(bad), () => {
            const o = new Orbit([0, 0, 500], [0, 0, 0]);
            o.zoom(bad);
            expect(o.distance).toBeCloseTo(500);
        });
    }
});

describe('orbit: home', () => {
    it('goes back after turning and zooming', () => {
        const o = new Orbit([600, 450, 600], [0, 100, 0]);
        o.rotate(123, -45, 400);
        o.zoom(0.3);
        o.goHome();
        close(o.position(), [600, 450, 600]);
    });
    it('reset takes a new home pose', () => {
        const o = new Orbit([600, 450, 600], [0, 0, 0]);
        o.reset([0, 0, 100], [0, 0, 0]);
        o.rotate(50, 50, 400);
        o.goHome();
        close(o.position(), [0, 0, 100]);
        expect(o.maxDistance).toBeCloseTo(1000);
    });
});
