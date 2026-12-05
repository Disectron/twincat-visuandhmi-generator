// stl.js - read an STL model (binary or ASCII) into flat arrays. Pure: no DOM, no renderer.
//
//   parseStl(arrayBuffer) -> { positions: Float32Array, normals: Float32Array, triangles, bounds: { min, max } }
// positions holds 9 numbers per triangle (three corners), normals the facet normal repeated per corner.
// A facet normal of (0, 0, 0), which many CAD exports write, is replaced by the normal computed from the
// corners. Throws an Error with a plain message when the data is not an STL file or is larger than the limit.
//
// Binary layout: 80 byte header, uint32 triangle count, then per triangle 12 float32 (normal, 3 corners)
// and a uint16 attribute: 50 bytes, little endian.
//
// Version history
//   1.0  2026-12-05  First version.

export const MAX_TRIANGLES = 400000;

function computeNormal(p, o) {
    const ux = p[o + 3] - p[o], uy = p[o + 4] - p[o + 1], uz = p[o + 5] - p[o + 2];
    const vx = p[o + 6] - p[o], vy = p[o + 7] - p[o + 1], vz = p[o + 8] - p[o + 2];
    const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz);
    return len === 0 ? [0, 0, 1] : [nx / len, ny / len, nz / len];
}

function finish(positions, normals, triangles) {
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < positions.length; i += 3) {
        for (let a = 0; a < 3; a++) {
            const v = positions[i + a];
            if (!Number.isFinite(v)) {
                throw new Error('the STL file holds a coordinate that is not a number');
            }
            if (v < min[a]) { min[a] = v; }
            if (v > max[a]) { max[a] = v; }
        }
    }
    for (let t = 0; t < triangles; t++) {
        const o = t * 9;
        if (normals[o] === 0 && normals[o + 1] === 0 && normals[o + 2] === 0) {
            const n = computeNormal(positions, o);
            for (let c = 0; c < 3; c++) {
                normals.set(n, o + c * 3);
            }
        }
    }
    return { positions, normals, triangles, bounds: { min, max } };
}

export function isBinaryStl(buffer) {
    if (buffer.byteLength < 84) {
        return false;
    }
    const count = new DataView(buffer).getUint32(80, true);
    return buffer.byteLength === 84 + count * 50;
}

function parseBinary(buffer) {
    const view = new DataView(buffer);
    const triangles = view.getUint32(80, true);
    if (triangles > MAX_TRIANGLES) {
        throw new Error('the STL file has ' + triangles + ' triangles; the limit is ' + MAX_TRIANGLES);
    }
    const positions = new Float32Array(triangles * 9);
    const normals = new Float32Array(triangles * 9);
    for (let t = 0; t < triangles; t++) {
        const base = 84 + t * 50;
        const nx = view.getFloat32(base, true), ny = view.getFloat32(base + 4, true), nz = view.getFloat32(base + 8, true);
        for (let c = 0; c < 3; c++) {
            const o = t * 9 + c * 3;
            positions[o] = view.getFloat32(base + 12 + c * 12, true);
            positions[o + 1] = view.getFloat32(base + 16 + c * 12, true);
            positions[o + 2] = view.getFloat32(base + 20 + c * 12, true);
            normals[o] = nx; normals[o + 1] = ny; normals[o + 2] = nz;
        }
    }
    return finish(positions, normals, triangles);
}

function parseAscii(text) {
    const number = '([-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:[eE][-+]?\\d+)?)';
    const facet = new RegExp('facet\\s+normal\\s+' + number + '\\s+' + number + '\\s+' + number
        + '\\s+outer\\s+loop\\s+vertex\\s+' + number + '\\s+' + number + '\\s+' + number
        + '\\s+vertex\\s+' + number + '\\s+' + number + '\\s+' + number
        + '\\s+vertex\\s+' + number + '\\s+' + number + '\\s+' + number + '\\s+endloop\\s+endfacet', 'g');
    const pos = [];
    const nor = [];
    let m;
    while ((m = facet.exec(text)) !== null) {
        if (pos.length / 9 >= MAX_TRIANGLES) {
            throw new Error('the STL file has more than ' + MAX_TRIANGLES + ' triangles');
        }
        const n = [Number(m[1]), Number(m[2]), Number(m[3])];
        for (let c = 0; c < 3; c++) {
            pos.push(Number(m[4 + c * 3]), Number(m[5 + c * 3]), Number(m[6 + c * 3]));
            nor.push(n[0], n[1], n[2]);
        }
    }
    if (pos.length === 0) {
        throw new Error('no triangles found: this is not an STL file');
    }
    return finish(new Float32Array(pos), new Float32Array(nor), pos.length / 9);
}

export function parseStl(buffer) {
    if (!(buffer instanceof ArrayBuffer)) {
        throw new Error('parseStl needs an ArrayBuffer');
    }
    if (buffer.byteLength === 0) {
        throw new Error('the STL file is empty');
    }
    if (isBinaryStl(buffer)) {
        return parseBinary(buffer);
    }
    const bytes = new Uint8Array(buffer);
    let text = '';
    for (let i = 0; i < bytes.length; i += 32768) {
        text += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
    }
    if (!/^\s*solid\b/.test(text)) {
        throw new Error('this is not an STL file (neither binary STL of the stated size nor ASCII starting with "solid")');
    }
    return parseAscii(text);
}
