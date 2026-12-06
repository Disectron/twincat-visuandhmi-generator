// scene.js - check a scene description and fill in its defaults. Pure: no DOM, no renderer.
//
// A scene is plain data (the control's Scene attribute):
//   {
//     "background": "#1c1e22" | null,                 null = transparent, the control's own background shows
//     "camera": { "position": [600, 400, 600], "target": [0, 100, 0], "fov": 40 },
//     "lights": { "ambient": 0.7, "directional": 0.9 },
//     "parts": [
//       { "name": "tank", "shape": "cylinder", "size": [80, 240], "position": [0, 120, 0], "color": "#607d8b" },
//       { "name": "lid",  "shape": "box", "size": [170, 10, 170], "parent": "tank", "position": [0, 125, 0] },
//       { "name": "pump", "shape": "stl", "url": "Models/pump.stl", "scale": [1, 1, 1] }
//     ],
//     "motions": [
//       { "part": "level", "property": "scale.y", "channel": "fLevel", "in": [0, 100], "out": [0.01, 1] },
//       { "part": "lamp",  "property": "color",   "channel": "bRun",
//         "states": [ { "when": true, "value": "#2e7d32" }, { "when": false, "value": "#9e9e9e" } ] }
//     ]
//   }
// Shapes and their "size":  box [width, height, depth] | cylinder [radius, height] | sphere [radius] |
//                           cone [radius, height] | plane [width, depth] | stl (no size; "url") | group (no size)
// Lengths are in scene units (use millimetres). Rotations are in degrees, order X then Y then Z.
// "parent" makes a part move with another part; its position is then relative to the parent.
//
// normaliseScene(raw) -> { scene, errors }. `scene` is null when there are errors; every error names the
// part and the field, so that it can be shown to the person who wrote the scene.
//
// Version history
//   1.0  2026-12-05  First version.

import { parseColor } from './color.js';

// triangles: all STL models of one scene together (each file has its own limit in stl.js); a scene of 500
// parts with 400,000 triangles each would otherwise be accepted (review 2026-12-06, Y-F1)
export const LIMITS = { parts: 500, motions: 2000, nameLength: 64, urlLength: 400, triangles: 1000000 };
export const SHAPES = { box: 3, cylinder: 2, sphere: 1, cone: 2, plane: 2, stl: 0, group: 0 };
export const NUMERIC_PROPERTIES = ['position.x', 'position.y', 'position.z', 'rotation.x', 'rotation.y', 'rotation.z',
    'scale.x', 'scale.y', 'scale.z', 'opacity'];
export const STATE_PROPERTIES = ['color', 'visible'];
const NAME = /^[A-Za-z_][A-Za-z0-9_\-]*$/;
const DEFAULT_COLOR = '#b0bec5';

function isNumber(v) {
    return typeof v === 'number' && Number.isFinite(v);
}

function vector(v, n, fallback, where, errors, positive) {
    if (v === undefined || v === null) {
        return fallback === null ? null : fallback.slice();
    }
    if (!Array.isArray(v) || v.length !== n || !v.every(isNumber)) {
        errors.push(where + ' must be a list of ' + n + ' number' + (n === 1 ? '' : 's'));
        return fallback === null ? null : fallback.slice();
    }
    if (positive && v.some((x) => x <= 0)) {
        errors.push(where + ' must hold only values greater than 0');
    }
    return v.slice();
}

function isPlainObject(v) {
    return v !== null && typeof v === 'object' && !Array.isArray(v);
}

/**
 * Check a raw scene and return it with every default filled in.
 * @param {unknown} raw
 * @returns {{ scene: object | null, errors: string[] }}
 */
export function normaliseScene(raw) {
    const errors = [];
    if (!isPlainObject(raw)) {
        return { scene: null, errors: ['the scene must be an object with a "parts" list'] };
    }
    const scene = { background: null, camera: null, lights: { ambient: 0.7, directional: 0.9 }, parts: [], motions: [] };

    if (raw.background !== undefined && raw.background !== null) {
        if (parseColor(raw.background) === null) {
            errors.push('background "' + raw.background + '" is not a colour (#rrggbb or rgb(r, g, b))');
        } else {
            scene.background = raw.background;
        }
    }
    const cam = isPlainObject(raw.camera) ? raw.camera : {};
    if (raw.camera !== undefined && raw.camera !== null && !isPlainObject(raw.camera)) {
        errors.push('camera must be an object');
    }
    scene.camera = {
        position: vector(cam.position, 3, [600, 450, 600], 'camera.position', errors, false),
        target: vector(cam.target, 3, [0, 0, 0], 'camera.target', errors, false),
        fov: 40
    };
    if (cam.fov !== undefined) {
        if (!isNumber(cam.fov) || cam.fov < 5 || cam.fov > 120) {
            errors.push('camera.fov must be a number from 5 to 120 (degrees)');
        } else {
            scene.camera.fov = cam.fov;
        }
    }
    if (scene.camera.position.every((v, i) => v === scene.camera.target[i])) {
        errors.push('camera.position and camera.target must differ');
    }
    if (raw.lights !== undefined && raw.lights !== null) {
        if (!isPlainObject(raw.lights)) {
            errors.push('lights must be an object');
        } else {
            for (const key of ['ambient', 'directional']) {
                if (raw.lights[key] === undefined) {
                    continue;
                }
                if (!isNumber(raw.lights[key]) || raw.lights[key] < 0 || raw.lights[key] > 10) {
                    errors.push('lights.' + key + ' must be a number from 0 to 10');
                } else {
                    scene.lights[key] = raw.lights[key];
                }
            }
        }
    }

    if (!Array.isArray(raw.parts) || raw.parts.length === 0) {
        errors.push('parts must be a list with at least one part');
        return { scene: null, errors };
    }
    if (raw.parts.length > LIMITS.parts) {
        errors.push('the scene has ' + raw.parts.length + ' parts; the limit is ' + LIMITS.parts);
        return { scene: null, errors };
    }
    const byName = new Map();
    raw.parts.forEach((p, index) => {
        const where = 'parts[' + index + ']';
        if (!isPlainObject(p)) {
            errors.push(where + ' must be an object');
            return;
        }
        if (typeof p.name !== 'string' || !NAME.test(p.name) || p.name.length > LIMITS.nameLength) {
            errors.push(where + '.name must start with a letter and hold only letters, digits, _ and - (at most ' + LIMITS.nameLength + ')');
            return;
        }
        const label = 'part "' + p.name + '"';
        if (byName.has(p.name)) {
            errors.push(label + ' is defined twice');
            return;
        }
        const shape = p.shape === undefined ? 'box' : p.shape;
        if (!Object.prototype.hasOwnProperty.call(SHAPES, shape)) {
            errors.push(label + ': shape "' + shape + '" is not known (' + Object.keys(SHAPES).join(', ') + ')');
            return;
        }
        const part = {
            name: p.name, shape, parent: null,
            size: SHAPES[shape] > 0 ? vector(p.size, SHAPES[shape], new Array(SHAPES[shape]).fill(100), label + ': size', errors, true) : null,
            position: vector(p.position, 3, [0, 0, 0], label + ': position', errors, false),
            rotation: vector(p.rotation, 3, [0, 0, 0], label + ': rotation', errors, false),
            scale: vector(p.scale, 3, [1, 1, 1], label + ': scale', errors, false),
            color: DEFAULT_COLOR, opacity: 1, visible: true, url: null
        };
        if (SHAPES[shape] === 0 && p.size !== undefined && p.size !== null) {
            errors.push(label + ': a ' + shape + ' has no size (use scale)');
        }
        if (p.color !== undefined && p.color !== null) {
            if (parseColor(p.color) === null) {
                errors.push(label + ': color "' + p.color + '" is not a colour (#rrggbb or rgb(r, g, b))');
            } else {
                part.color = p.color;
            }
        }
        if (p.opacity !== undefined) {
            if (!isNumber(p.opacity) || p.opacity < 0 || p.opacity > 1) {
                errors.push(label + ': opacity must be a number from 0 to 1');
            } else {
                part.opacity = p.opacity;
            }
        }
        if (p.visible !== undefined) {
            if (typeof p.visible !== 'boolean') {
                errors.push(label + ': visible must be true or false');
            } else {
                part.visible = p.visible;
            }
        }
        if (shape === 'stl') {
            if (typeof p.url !== 'string' || p.url.trim() === '' || p.url.length > LIMITS.urlLength) {
                errors.push(label + ': an stl part needs "url", the path of the .stl file');
            } else if (/^\s*(javascript|data|vbscript):/i.test(p.url)) {
                errors.push(label + ': url must be a file path or an http(s) address');
            } else {
                part.url = p.url.trim();
            }
        } else if (p.url !== undefined && p.url !== null) {
            errors.push(label + ': only an stl part has a url');
        }
        if (p.parent !== undefined && p.parent !== null) {
            if (typeof p.parent !== 'string') {
                errors.push(label + ': parent must be the name of another part');
            } else {
                part.parent = p.parent;
            }
        }
        byName.set(p.name, part);
        scene.parts.push(part);
    });

    // parents must exist and must not form a loop
    for (const part of scene.parts) {
        if (part.parent === null) {
            continue;
        }
        if (!byName.has(part.parent)) {
            errors.push('part "' + part.name + '": parent "' + part.parent + '" does not exist');
            part.parent = null;
            continue;
        }
        const seen = new Set([part.name]);
        let cur = part.parent;
        while (cur !== null && byName.has(cur)) {
            if (seen.has(cur)) {
                errors.push('part "' + part.name + '": its parents form a loop');
                part.parent = null;
                break;
            }
            seen.add(cur);
            cur = byName.get(cur).parent;
        }
    }

    const motions = raw.motions === undefined || raw.motions === null ? [] : raw.motions;
    if (!Array.isArray(motions)) {
        errors.push('motions must be a list');
    } else if (motions.length > LIMITS.motions) {
        errors.push('the scene has ' + motions.length + ' motions; the limit is ' + LIMITS.motions);
    } else {
        const taken = new Set();
        motions.forEach((m, index) => {
            const where = 'motions[' + index + ']';
            if (!isPlainObject(m)) {
                errors.push(where + ' must be an object');
                return;
            }
            if (typeof m.part !== 'string' || !byName.has(m.part)) {
                errors.push(where + ': part "' + m.part + '" does not exist');
                return;
            }
            if (typeof m.channel !== 'string' || m.channel === '') {
                errors.push(where + ': channel must be the name of a value (a key of the Values attribute)');
                return;
            }
            const numeric = NUMERIC_PROPERTIES.includes(m.property);
            if (!numeric && !STATE_PROPERTIES.includes(m.property)) {
                errors.push(where + ': property "' + m.property + '" is not known (' + NUMERIC_PROPERTIES.concat(STATE_PROPERTIES).join(', ') + ')');
                return;
            }
            const key = m.part + '|' + m.property;
            if (taken.has(key)) {
                errors.push(where + ': ' + m.property + ' of part "' + m.part + '" is already driven by another motion');
                return;
            }
            const out = { part: m.part, property: m.property, channel: m.channel, in: null, out: null, clamp: true, states: null };
            if (m.states !== undefined && m.states !== null) {
                if (!Array.isArray(m.states) || m.states.length === 0 || !m.states.every((s) => isPlainObject(s) && 'when' in s && 'value' in s)) {
                    errors.push(where + ': states must be a list of { "when": ..., "value": ... }');
                    return;
                }
                for (const s of m.states) {
                    const ok = m.property === 'color' ? parseColor(s.value) !== null
                        : m.property === 'visible' ? typeof s.value === 'boolean' : isNumber(s.value);
                    if (!ok) {
                        errors.push(where + ': state value ' + JSON.stringify(s.value) + ' does not fit ' + m.property);
                        return;
                    }
                }
                out.states = m.states.map((s) => ({ when: s.when, value: s.value }));
            } else if (numeric) {
                out.in = vector(m.in, 2, [0, 1], where + ': in', errors, false);
                out.out = vector(m.out, 2, [0, 1], where + ': out', errors, false);
                if (out.in[0] === out.in[1]) {
                    errors.push(where + ': the two "in" values must differ');
                    return;
                }
                if (m.clamp !== undefined) {
                    if (typeof m.clamp !== 'boolean') {
                        errors.push(where + ': clamp must be true or false');
                        return;
                    }
                    out.clamp = m.clamp;
                }
            } else {
                errors.push(where + ': a ' + m.property + ' motion needs "states"');
                return;
            }
            taken.add(key);
            scene.motions.push(out);
        });
    }
    return errors.length > 0 ? { scene: null, errors } : { scene, errors };
}

/** Names of the parts in an order where every parent comes before its children. */
export function buildOrder(scene) {
    const done = new Set();
    const order = [];
    const byName = new Map(scene.parts.map((p) => [p.name, p]));
    const visit = (p) => {
        if (done.has(p.name)) {
            return;
        }
        if (p.parent !== null && byName.has(p.parent)) {
            visit(byName.get(p.parent));
        }
        done.add(p.name);
        order.push(p.name);
    };
    scene.parts.forEach(visit);
    return order;
}

/** Channel names the scene reads, sorted. */
export function channelsOf(scene) {
    return Array.from(new Set(scene.motions.map((m) => m.channel))).sort();
}
