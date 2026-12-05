// Unit tests: core/scheduler.js
import { QUALITY_STEPS, Scheduler } from '../Scene3d/core/scheduler.js';
import { describe, expect, it } from './harness.js';

describe('scheduler: frame rate', () => {
    it('draws the first picture at once', () => expect(new Scheduler().shouldRender(0)).toBe(true));
    it('does not draw again when nothing changed', () => {
        const s = new Scheduler();
        s.rendered(0, 1);
        expect(s.shouldRender(1000)).toBe(false);
    });
    it('draws after a request', () => {
        const s = new Scheduler();
        s.rendered(0, 1);
        s.request();
        expect(s.shouldRender(1000)).toBe(true);
    });
    const rates = [[30, 33.4], [10, 100], [60, 16.7], [1, 1000], [25, 40]];
    for (const [fps, interval] of rates) {
        it('at ' + fps + ' fps waits about ' + interval + ' ms between pictures', () => {
            const s = new Scheduler({ maxFps: fps });
            s.rendered(0, 1);
            s.request();
            expect(s.shouldRender(interval - 2)).toBe(false);
            expect(s.shouldRender(interval + 0.1)).toBe(true);
        });
    }
    it('counts at most maxFps pictures in a second of constant requests', () => {
        const s = new Scheduler({ maxFps: 20 });
        let drawn = 0;
        for (let t = 0; t < 1000; t += 1) {
            s.request();
            if (s.shouldRender(t)) { s.rendered(t, 1); drawn++; }
        }
        expect(drawn).toBe(20);
    });
    const limits = [[0, 1], [-5, 1], [61, 60], [1000, 60], ['abc', 30], [NaN, 30], [undefined, 30], [null, 1], ['15', 15]];
    for (const [given, want] of limits) {
        it('maxFps ' + String(given) + ' becomes ' + want, () => {
            const s = new Scheduler();
            s.setMaxFps(given);
            expect(s.maxFps).toBe(want);
        });
    }
    it('uses 30 fps when no option is given', () => expect(new Scheduler().maxFps).toBe(30));
});

describe('scheduler: quality', () => {
    const feed = (s, ms, count, start) => {
        let last = null;
        for (let i = 0; i < count; i++) {
            const q = s.rendered((start || 0) + i * 100, ms);
            if (q !== null) { last = q; }
        }
        return last;
    };
    it('starts at full resolution', () => expect(new Scheduler().qualityFactor()).toBe(1));
    it('keeps full resolution while pictures are fast', () => {
        const s = new Scheduler({ maxFps: 30 });
        expect(feed(s, 5, 200)).toBeNull();
        expect(s.qualityFactor()).toBe(1);
    });
    it('steps down when pictures take longer than the frame time', () => {
        const s = new Scheduler({ maxFps: 30 });
        expect(feed(s, 50, 20)).toBe(QUALITY_STEPS[1]);
        expect(s.qualityFactor()).toBe(QUALITY_STEPS[1]);
    });
    it('does not judge before it has 20 samples', () => {
        const s = new Scheduler({ maxFps: 30 });
        expect(feed(s, 500, 19)).toBeNull();
    });
    it('asks for a new picture after a step', () => {
        const s = new Scheduler({ maxFps: 30 });
        feed(s, 50, 20);
        expect(s.dirty).toBe(true);
    });
    it('steps down twice and then stays at the lowest step', () => {
        const s = new Scheduler({ maxFps: 30 });
        feed(s, 50, 20);
        feed(s, 50, 20);
        expect(s.qualityFactor()).toBe(QUALITY_STEPS[2]);
        expect(feed(s, 50, 100)).toBeNull();
        expect(s.qualityFactor()).toBe(QUALITY_STEPS[2]);
    });
    it('does not step up after a short calm stretch', () => {
        const s = new Scheduler({ maxFps: 30 });
        feed(s, 50, 20);
        feed(s, 1, 100);
        expect(s.qualityFactor()).toBe(QUALITY_STEPS[1]);
    });
    it('steps up after a long calm stretch', () => {
        const s = new Scheduler({ maxFps: 30 });
        feed(s, 50, 20);
        expect(feed(s, 1, 240)).toBe(QUALITY_STEPS[0]);
    });
    it('a slow picture in between restarts the calm count', () => {
        const s = new Scheduler({ maxFps: 30 });
        feed(s, 50, 20);
        feed(s, 1, 150);
        feed(s, 400, 1);
        feed(s, 1, 150);
        expect(s.qualityFactor()).toBe(QUALITY_STEPS[1]);
    });
    it('ignores durations that are not numbers', () => {
        const s = new Scheduler();
        for (const d of [NaN, -1, undefined, Infinity]) { s.rendered(0, d); }
        expect(s.samples).toHaveLength(0);
        expect(s.averageMs()).toBe(0);
    });
    it('averages the last 20 durations', () => {
        const s = new Scheduler({ maxFps: 1 });
        for (let i = 0; i < 30; i++) { s.rendered(i, i < 10 ? 100 : 10); }
        expect(s.averageMs()).toBeCloseTo(10);
    });
    it('counts pictures', () => {
        const s = new Scheduler();
        feed(s, 1, 7);
        expect(s.frames).toBe(7);
    });
});
