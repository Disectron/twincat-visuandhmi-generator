// color.js - colour text to numbers. Pure: no DOM, no renderer.
//
// parseColor("#2e7d32") -> { r, g, b, a } with every channel in 0..1, or null when the text is not a
// colour this module knows. Accepted: #rgb, #rgba, #rrggbb, #rrggbbaa, rgb(r, g, b), rgba(r, g, b, a).
//
// Version history
//   1.0  2026-12-05  First version.

const HEX = /^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i;
const FUNC = /^rgba?\(\s*([^)]*)\)$/i;

export function parseColor(text) {
    if (typeof text !== 'string') {
        return null;
    }
    const s = text.trim();
    const hex = HEX.exec(s);
    if (hex) {
        let h = hex[1];
        if (h.length <= 4) {
            h = h.split('').map((ch) => ch + ch).join('');
        }
        const n = [0, 2, 4, 6].filter((i) => i < h.length).map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
        return { r: n[0], g: n[1], b: n[2], a: n.length === 4 ? n[3] : 1 };
    }
    const fn = FUNC.exec(s);
    if (!fn) {
        return null;
    }
    const parts = fn[1].split(/[\s,/]+/).filter((p) => p !== '');
    if (parts.length !== 3 && parts.length !== 4) {
        return null;
    }
    const nums = parts.map((p) => Number(p));
    if (nums.some((v) => !Number.isFinite(v))) {
        return null;
    }
    const clamp01 = (v) => Math.min(1, Math.max(0, v));
    return { r: clamp01(nums[0] / 255), g: clamp01(nums[1] / 255), b: clamp01(nums[2] / 255), a: parts.length === 4 ? clamp01(nums[3]) : 1 };
}

/** { r, g, b } in 0..1 -> "#rrggbb". */
export function toHex(c) {
    const h = (v) => Math.round(Math.min(1, Math.max(0, v)) * 255).toString(16).padStart(2, '0');
    return '#' + h(c.r) + h(c.g) + h(c.b);
}
