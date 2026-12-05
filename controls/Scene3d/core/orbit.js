// orbit.js - camera that circles a target point. Pure: no DOM, no renderer.
//
// The camera sits on a sphere around `target`: azimuth (angle around the vertical Y axis), polar (angle
// from the Y axis; 0 = straight above) and distance. Dragging turns it, pinching or the wheel changes the
// distance. The polar angle is kept away from the poles so the view never flips.
//
// Version history
//   1.0  2026-12-05  First version.

export const POLAR_MIN = 0.05;
export const POLAR_MAX = Math.PI - 0.05;

export class Orbit {
    constructor(position, target) {
        this.reset(position, target);
    }

    /** Take a camera pose (position, target) as the home pose. */
    reset(position, target) {
        this.target = target.slice();
        const dx = position[0] - target[0], dy = position[1] - target[1], dz = position[2] - target[2];
        this.distance = Math.max(1e-6, Math.hypot(dx, dy, dz));
        this.polar = Math.min(POLAR_MAX, Math.max(POLAR_MIN, Math.acos(Math.min(1, Math.max(-1, dy / this.distance)))));
        this.azimuth = Math.atan2(dx, dz);
        this.minDistance = this.distance * 0.1;
        this.maxDistance = this.distance * 10;
        this.home = { azimuth: this.azimuth, polar: this.polar, distance: this.distance };
    }

    /** Turn by a drag of (dx, dy) pixels on a view `viewHeight` pixels high. A full height turns 180 degrees. */
    rotate(dx, dy, viewHeight) {
        const k = Math.PI / Math.max(1, viewHeight);
        this.azimuth -= dx * k;
        this.polar = Math.min(POLAR_MAX, Math.max(POLAR_MIN, this.polar - dy * k));
    }

    /** Multiply the distance: factor below 1 moves closer. */
    zoom(factor) {
        if (!(factor > 0) || !Number.isFinite(factor)) {
            return;
        }
        this.distance = Math.min(this.maxDistance, Math.max(this.minDistance, this.distance * factor));
    }

    /** Back to the home pose. */
    goHome() {
        this.azimuth = this.home.azimuth;
        this.polar = this.home.polar;
        this.distance = this.home.distance;
    }

    /** Camera position for the renderer. */
    position() {
        const s = Math.sin(this.polar);
        return [this.target[0] + this.distance * s * Math.sin(this.azimuth),
            this.target[1] + this.distance * Math.cos(this.polar),
            this.target[2] + this.distance * s * Math.cos(this.azimuth)];
    }
}
