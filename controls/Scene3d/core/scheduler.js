// scheduler.js - decide when to draw. Pure: no DOM, no renderer; time is passed in.
//
// A 3D view on a small panel PC must not draw 60 pictures a second for a scene that does not move.
//   * draw only when something changed (request()),
//   * never more often than maxFps,
//   * watch how long a picture takes; when it takes too long, ask for a lower resolution (quality step down),
//     and step up again only after a long calm stretch,
//   * when a picture still takes too long at the lowest resolution, draw less often (back-off): the gap between
//     two pictures becomes twice the time a picture takes, so at least half of the browser's main thread stays
//     free for the rest of the page (the Stop button included).
//
//   const s = new Scheduler({ maxFps: 30 });
//   s.request();                       // something changed
//   if (s.shouldRender(now)) { draw(); s.rendered(now, drawMilliseconds); }
//
// Version history
//   1.0  2026-12-05  First version.
//   1.1  2026-12-06  Back-off (adversarial review 2026-12-06, Y-F1). 1.0 had three resolution steps and nothing
//                    after them: a picture that took 300 ms with values changing every cycle was drawn again at
//                    once, and drawing took 95 % of the main thread. takeOverload() reports the first back-off
//                    once, so the control can raise an event.

export const QUALITY_STEPS = [1, 0.75, 0.5];     // share of the full resolution
export const BACKOFF_LIMIT_MS = 5000;            // longest gap between two pictures while backing off

export class Scheduler {
    constructor(options) {
        const o = options || {};
        this.setMaxFps(o.maxFps === undefined ? 30 : o.maxFps);
        this.dirty = true;
        this.lastRender = -Infinity;
        this.samples = [];
        this.sampleLimit = 20;
        this.quality = 0;                 // index into QUALITY_STEPS
        this.calm = 0;                    // pictures in a row that were fast enough to consider stepping up
        this.frames = 0;
        this.backoff = 0;                 // ms between two pictures while drawing cannot keep up (0 = not backing off)
        this.overload = false;            // a back-off started and takeOverload() has not reported it yet
        this.overloadTold = false;
    }

    setMaxFps(fps) {
        const n = Number(fps);
        this.maxFps = Number.isFinite(n) ? Math.min(60, Math.max(1, n)) : 30;
        this.minInterval = 1000 / this.maxFps;
    }

    /** Something changed: a picture is needed. */
    request() {
        this.dirty = true;
    }

    /** Milliseconds that must pass between the starts of two pictures. */
    interval() {
        return Math.max(this.minInterval, this.backoff);
    }

    shouldRender(now) {
        return this.dirty && now - this.lastRender >= this.interval() - 0.5;
    }

    /**
     * True once, the first time drawing could not keep up even at the lowest resolution.
     * resetOverload() (a new scene) lets it report again.
     */
    takeOverload() {
        if (this.overload && !this.overloadTold) {
            this.overloadTold = true;
            return true;
        }
        return false;
    }

    resetOverload() {
        this.backoff = 0;
        this.overload = false;
        this.overloadTold = false;
    }

    /**
     * Report a finished picture.
     * @returns {number | null} the new quality (share of full resolution) when it changed, else null
     */
    rendered(now, durationMs) {
        this.dirty = false;
        this.lastRender = now;
        this.frames++;
        if (Number.isFinite(durationMs) && durationMs >= 0) {
            this.samples.push(durationMs);
            if (this.samples.length > this.sampleLimit) {
                this.samples.shift();
            }
        }
        if (this.samples.length < this.sampleLimit) {
            return null;
        }
        const avg = this.averageMs();
        if (this.quality === QUALITY_STEPS.length - 1) {
            // lowest resolution: nothing left to lower, so draw less often while a picture takes too long
            if (avg > this.minInterval) {
                this.backoff = Math.min(BACKOFF_LIMIT_MS, Math.max(this.backoff, 2 * avg));
                this.overload = true;
            } else {
                this.backoff = 0;
            }
        }
        if (avg > this.minInterval && this.quality < QUALITY_STEPS.length - 1) {
            this.quality++;
            this.samples = [];
            this.calm = 0;
            this.dirty = true;            // draw again at the new resolution
            return QUALITY_STEPS[this.quality];
        }
        if (avg < this.minInterval * 0.4 && this.quality > 0) {
            this.calm++;
            if (this.calm >= 200) {
                this.quality--;
                this.backoff = 0;
                this.samples = [];
                this.calm = 0;
                this.dirty = true;
                return QUALITY_STEPS[this.quality];
            }
        } else {
            this.calm = 0;
        }
        return null;
    }

    averageMs() {
        return this.samples.length === 0 ? 0 : this.samples.reduce((a, b) => a + b, 0) / this.samples.length;
    }

    qualityFactor() {
        return QUALITY_STEPS[this.quality];
    }
}
