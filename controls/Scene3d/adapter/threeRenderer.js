// threeRenderer.js - the renderer interface (see nullRenderer.js) implemented with three.js.
//
// This is the only file that knows three.js. Replacing the 3D library means rewriting this file; the core
// (scene, motion, orbit, scheduler, controller) and its unit tests stay as they are.
//
// three.js r160 is shipped in ../lib (MIT licence, see ../lib/three.LICENSE.txt). Only its core build is used:
// primitives, standard material, ray casting. STL files are read by ../core/stl.js, not by a three.js loader.
//
// Version history
//   1.0  2026-12-05  First version.
//   1.1  2026-12-06  Adversarial review 2026-12-06 (Y-F1, Y-F2): a model is refused by its size before it is
//                    read (Content-Length, then the bytes received) and is not parsed when its scene is gone;
//                    loadModel reports the triangle count; dropModel; onContextRestored lets the control ask
//                    for a picture after the browser gave the WebGL context back (three.js restores its own
//                    state, but nobody drew, so a scene that does not move stayed blank).

import * as THREE from '../lib/three.module.min.js';
import { parseColor } from '../core/color.js';
import { checkStlSize, parseStl } from '../core/stl.js';

const DEG = Math.PI / 180;

/** True when this browser can create a WebGL context. */
export function webglAvailable() {
    try {
        const canvas = document.createElement('canvas');
        return !!(window.WebGLRenderingContext && (canvas.getContext('webgl2') || canvas.getContext('webgl')));
    } catch (e) {
        return false;
    }
}

function geometryFor(part) {
    const s = part.size;
    switch (part.shape) {
        case 'box': return new THREE.BoxGeometry(s[0], s[1], s[2]);
        case 'cylinder': return new THREE.CylinderGeometry(s[0], s[0], s[1], 32);
        case 'sphere': return new THREE.SphereGeometry(s[0], 32, 16);
        case 'cone': return new THREE.ConeGeometry(s[0], s[1], 32);
        case 'plane': { const g = new THREE.PlaneGeometry(s[0], s[1]); g.rotateX(-Math.PI / 2); return g; }
        default: return null;       // stl (geometry arrives later) and group
    }
}

export class ThreeRenderer {
    /** @param {HTMLElement} host element the canvas is put into; it fills the host */
    constructor(host) {
        this.host = host;
        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
        this.renderer.setClearColor(0x000000, 0);
        this.canvas = this.renderer.domElement;
        this.canvas.style.display = 'block';
        this.canvas.style.width = '100%';
        this.canvas.style.height = '100%';
        this.canvas.style.touchAction = 'none';
        host.appendChild(this.canvas);
        this.scene = new THREE.Scene();
        this.camera = new THREE.PerspectiveCamera(40, 1, 1, 100000);
        this.ambient = new THREE.AmbientLight(0xffffff, 0.7);
        this.sun = new THREE.DirectionalLight(0xffffff, 0.9);
        this.scene.add(this.ambient, this.sun);
        this.root = new THREE.Group();
        this.scene.add(this.root);
        this.objects = new Map();
        this.raycaster = new THREE.Raycaster();
        this.width = 1;
        this.height = 1;
        this.onContextRestored = null;       // set by the control: called when the WebGL context is back
        this._lost = (e) => e.preventDefault();          // without this the browser does not restore the context
        this._restored = () => {
            if (typeof this.onContextRestored === 'function') {
                this.onContextRestored();
            }
        };
        this.canvas.addEventListener('webglcontextlost', this._lost);
        this.canvas.addEventListener('webglcontextrestored', this._restored);
    }

    clear() {
        for (const obj of this.objects.values()) {
            if (obj.geometry) { obj.geometry.dispose(); }
            if (obj.material) { obj.material.dispose(); }
        }
        this.objects.clear();
        this.root.clear();
    }

    setBackground(color) {
        const c = color === null ? null : parseColor(color);
        if (c === null) {
            this.renderer.setClearColor(0x000000, 0);
        } else {
            this.renderer.setClearColor(new THREE.Color(c.r, c.g, c.b), c.a);
        }
    }

    setLights(ambient, directional) {
        this.ambient.intensity = ambient;
        this.sun.intensity = directional;
    }

    addPart(part) {
        const geometry = geometryFor(part);
        let obj;
        if (part.shape === 'group') {
            obj = new THREE.Group();
        } else {
            const material = new THREE.MeshStandardMaterial({ roughness: 0.6, metalness: 0.1 });
            obj = new THREE.Mesh(geometry || new THREE.BufferGeometry(), material);
        }
        obj.name = part.name;
        const parent = part.parent !== null ? this.objects.get(part.parent) : null;
        (parent || this.root).add(obj);
        this.objects.set(part.name, obj);
    }

    async loadModel(name, url) {
        const response = await fetch(url);
        if (!response.ok) {
            throw new Error('could not load ' + url + ' (HTTP ' + response.status + ')');
        }
        const before = this.objects.get(name);
        checkStlSize(Number(response.headers.get('content-length')));       // refuse before reading (NaN = not stated)
        const buffer = await response.arrayBuffer();
        checkStlSize(buffer.byteLength);
        if (this.objects.get(name) !== before) {
            return undefined;             // the scene was replaced while loading: do not parse for nothing
        }
        const model = parseStl(buffer);
        const obj = this.objects.get(name);
        if (!obj || !obj.isMesh) {
            return undefined;
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(model.positions, 3));
        geometry.setAttribute('normal', new THREE.BufferAttribute(model.normals, 3));
        obj.geometry.dispose();
        obj.geometry = geometry;
        return { triangles: model.triangles };
    }

    dropModel(name) {
        const obj = this.objects.get(name);
        if (obj && obj.isMesh) {
            obj.geometry.dispose();
            obj.geometry = new THREE.BufferGeometry();
        }
    }

    updatePart(name, state, changed) {
        const obj = this.objects.get(name);
        if (!obj) {
            return;
        }
        if (changed.includes('position')) { obj.position.set(state.position[0], state.position[1], state.position[2]); }
        if (changed.includes('rotation')) { obj.rotation.set(state.rotation[0] * DEG, state.rotation[1] * DEG, state.rotation[2] * DEG, 'XYZ'); }
        if (changed.includes('scale')) { obj.scale.set(state.scale[0], state.scale[1], state.scale[2]); }
        if (changed.includes('visible')) { obj.visible = state.visible; }
        if (obj.material) {
            if (changed.includes('color')) {
                const c = parseColor(state.color);
                if (c !== null) { obj.material.color.setRGB(c.r, c.g, c.b); }
            }
            if (changed.includes('opacity')) {
                obj.material.opacity = state.opacity;
                obj.material.transparent = state.opacity < 1;
                obj.material.needsUpdate = true;
            }
        }
    }

    setCamera(position, target, fov) {
        this.camera.fov = fov;
        this.camera.position.set(position[0], position[1], position[2]);
        this.camera.lookAt(target[0], target[1], target[2]);
        const distance = Math.hypot(position[0] - target[0], position[1] - target[1], position[2] - target[2]);
        this.camera.near = Math.max(0.1, distance / 1000);
        this.camera.far = distance * 100;
        this.camera.updateProjectionMatrix();
        this.sun.position.set(position[0] + distance * 0.3, position[1] + distance * 0.8, position[2] + distance * 0.2);
    }

    resize(width, height, pixelRatio) {
        this.width = width;
        this.height = height;
        this.renderer.setPixelRatio(pixelRatio);
        this.renderer.setSize(width, height, false);
        this.camera.aspect = width / height;
        this.camera.updateProjectionMatrix();
    }

    render() {
        this.renderer.render(this.scene, this.camera);
    }

    pick(x, y) {
        const point = new THREE.Vector2((x / this.width) * 2 - 1, -(y / this.height) * 2 + 1);
        this.raycaster.setFromCamera(point, this.camera);
        const hits = this.raycaster.intersectObjects(this.root.children, true);
        for (const hit of hits) {
            let visible = true;
            for (let o = hit.object; o !== null && o !== this.root; o = o.parent) {
                if (!o.visible) { visible = false; break; }
            }
            if (visible && hit.object.name) {
                return hit.object.name;
            }
        }
        return null;
    }

    dispose() {
        this.canvas.removeEventListener('webglcontextlost', this._lost);
        this.canvas.removeEventListener('webglcontextrestored', this._restored);
        this.clear();
        this.renderer.dispose();
        if (this.canvas.parentNode) {
            this.canvas.parentNode.removeChild(this.canvas);
        }
    }
}
