// scheduler.js - decide when to draw. Pure: no DOM, no renderer; time is passed in.
//
// A 3D view on a small panel PC must not draw 60 pictures a second for a scene that does not move.
//   * draw only when something changed (request()),
//   * never more often than maxFps,
//   * watch how long a picture takes; when it takes too long, ask for a lower resolution (quality step down),
//     and step up again only after a long calm stretch.
//
//   const s = new Scheduler({ maxFps: 30 });
//   s.request();                       // something changed
//   if (s.shouldRender(now)) { draw(); s.rendered(now, drawMilliseconds); }
//
// Version history
//   1.0  2026-12-05  First version.

export const QUALITY_STEPS = [1, 0.75, 0.5];     // share of the full resolution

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

    shouldRender(now) {
        return this.dirty && now - this.lastRender >= this.minInterval - 0.5;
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
