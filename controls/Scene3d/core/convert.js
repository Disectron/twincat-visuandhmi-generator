// convert.js - make sense of the values the framework hands to attribute setters. Pure.
//
// A setter can receive null (a binding that has no value yet), a JSON string (a value written in the HTML),
// or the value itself. These helpers never throw.
//
// Version history
//   1.0  2026-12-05  First version.

/** Object or JSON text of an object -> object; anything else -> null. */
export function toObject(value) {
    if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
        return value;
    }
    if (typeof value === 'string' && value.trim().charAt(0) === '{') {
        try {
            const parsed = JSON.parse(value);
            return parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
        } catch (e) {
            return null;
        }
    }
    return null;
}

/** Number or numeric text -> number; anything else -> fallback. */
export function toNumber(value, fallback) {
    if (typeof value === 'number' && Number.isFinite(value)) {
        return value;
    }
    if (typeof value === 'string' && value.trim() !== '') {
        const n = Number(value);
        return Number.isFinite(n) ? n : fallback;
    }
    return fallback;
}

/** true / false / "true" / "false" / 1 / 0 -> boolean; anything else -> fallback. */
export function toBoolean(value, fallback) {
    if (typeof value === 'boolean') {
        return value;
    }
    if (value === 1 || value === 0) {
        return value === 1;
    }
    if (typeof value === 'string') {
        const s = value.trim().toLowerCase();
        if (s === 'true' || s === 'false') {
            return s === 'true';
        }
    }
    return fallback;
}

/** Same content? Used to skip work when a binding delivers an unchanged object. */
export function sameJson(a, b) {
    if (a === b) {
        return true;
    }
    try {
        return JSON.stringify(a) === JSON.stringify(b);
    } catch (e) {
        return false;
    }
}
