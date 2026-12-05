// motion.js - turn channel values into the state of every part. Pure: no DOM, no renderer.
//
//   evaluate(scene, values)  -> Map(name -> { position, rotation, scale, color, opacity, visible })
//   changes(previous, next)  -> [{ name, state, changed: ['position', 'color', ...] }]  only what differs
//
// A channel value comes from the PLC through the control's Values attribute. Missing, null or non-numeric
// values leave the part at its base state: a symbol that has not arrived yet must not move anything.
//
// Version history
//   1.0  2026-12-05  First version.

export function mapLinear(value, inRange, outRange, clamp) {
    let t = (value - inRange[0]) / (inRange[1] - inRange[0]);
    if (clamp) {
        t = Math.min(1, Math.max(0, t));
    }
    return outRange[0] + t * (outRange[1] - outRange[0]);
}

/** Loose equality for PLC values: true matches 1 and "true", numbers match their text form. */
export function matches(when, value) {
    if (when === value) {
        return true;
    }
    if (typeof when === 'boolean') {
        return typeof value === 'boolean' ? false : (when ? value === 1 || value === 'true' || value === 'TRUE' : value === 0 || value === 'false' || value === 'FALSE');
    }
    if (typeof when === 'number') {
        return typeof value === 'string' && value.trim() !== '' && Number(value) === when;
    }
    return typeof when === 'string' && typeof value === 'number' && Number(when) === value;
}

function toNumber(v) {
    if (typeof v === 'number') {
        return Number.isFinite(v) ? v : null;
    }
    if (typeof v === 'boolean') {
        return v ? 1 : 0;
    }
    if (typeof v === 'string' && v.trim() !== '') {
        const n = Number(v);
        return Number.isFinite(n) ? n : null;
    }
    return null;
}

/** Read a channel. "a.b" walks into nested objects, so a bound PLC structure can be used as it is. */
export function readChannel(values, channel) {
    if (values === null || typeof values !== 'object') {
        return undefined;
    }
    if (Object.prototype.hasOwnProperty.call(values, channel)) {
        return values[channel];
    }
    let cur = values;
    for (const key of channel.split('.')) {
        if (cur === null || typeof cur !== 'object' || !Object.prototype.hasOwnProperty.call(cur, key)) {
            return undefined;
        }
        cur = cur[key];
    }
    return cur;
}

function baseState(part) {
    return { position: part.position.slice(), rotation: part.rotation.slice(), scale: part.scale.slice(),
        color: part.color, opacity: part.opacity, visible: part.visible };
}

const AXIS = { x: 0, y: 1, z: 2 };

export function evaluate(scene, values) {
    const states = new Map(scene.parts.map((p) => [p.name, baseState(p)]));
    for (const m of scene.motions) {
        const state = states.get(m.part);
        const raw = readChannel(values, m.channel);
        if (raw === undefined || raw === null) {
            continue;
        }
        let result;
        if (m.states !== null) {
            const hit = m.states.find((s) => matches(s.when, raw));
            if (hit === undefined) {
                continue;
            }
            result = hit.value;
        } else {
            const n = toNumber(raw);
            if (n === null) {
                continue;
            }
            result = mapLinear(n, m.in, m.out, m.clamp);
        }
        const dot = m.property.indexOf('.');
        if (dot > 0) {
            state[m.property.slice(0, dot)][AXIS[m.property.slice(dot + 1)]] = result;
        } else if (m.property === 'opacity') {
            state.opacity = Math.min(1, Math.max(0, result));
        } else {
            state[m.property] = result;
        }
    }
    return states;
}

function sameVector(a, b) {
    return a[0] === b[0] && a[1] === b[1] && a[2] === b[2];
}

/** What differs between two results of evaluate(). `previous` may be null: then everything is new. */
export function changes(previous, next) {
    const out = [];
    for (const [name, state] of next) {
        const old = previous === null ? undefined : previous.get(name);
        const changed = [];
        if (old === undefined) {
            changed.push('position', 'rotation', 'scale', 'color', 'opacity', 'visible');
        } else {
            for (const key of ['position', 'rotation', 'scale']) {
                if (!sameVector(old[key], state[key])) {
                    changed.push(key);
                }
            }
            for (const key of ['color', 'opacity', 'visible']) {
                if (old[key] !== state[key]) {
                    changed.push(key);
                }
            }
        }
        if (changed.length > 0) {
            out.push({ name, state, changed });
        }
    }
    return out;
}
