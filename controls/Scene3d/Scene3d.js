// Scene3d.js - TwinCAT HMI framework control: a 3D view driven by PLC values.
//
// Full type name: TcHmi.Controls.Transflo.Scene3d
//
// This file is only the wrapper between the TwinCAT HMI framework and the Controller (core/controller.js):
// it receives the attributes, feeds pointer input and animation frames to the controller and raises the
// control's events. What the view does is in core/ and is unit-tested without the framework.
//
// Written as a plain JavaScript ES module with the global TcHmi object, after Beckhoff's own sample
// "ModuleImportsJs" (TE2000_Client_Samples/ExampleControls): no TypeScript build step is needed.
//
// Attributes   Scene (object)      the scene description, see core/scene.js
//              Values (object)     channel values, usually bound to a PLC structure
//              MaxFps (number)     most pictures per second, 1..60, default 30
//              Interactive (bool)  turn and zoom with touch / mouse, default true
// Events       .onSceneLoaded      scene accepted and every model loaded
//              .onSceneError       scene rejected or a model failed; argument { errors: [...] }. Also raised once,
//                                  with slow: true, when a picture takes so long that the view draws less often
//              .onPartPressed      a part was pressed; argument { part: "name" }
// Functions    resetCamera()
//
// Status: NOT yet built or loaded in TwinCAT HMI Engineering. The lifecycle methods follow Beckhoff's sample.
//
// Version history
//   1.0  2026-12-05  First version.
//   1.1  2026-12-06  Adversarial review 2026-12-06 (Y-F1, Y-F2): pointers are cancelled when the control leaves
//                    the page and when the browser takes the pointer capture away; a picture is asked for when
//                    the WebGL context comes back; .onSceneError is raised once when drawing cannot keep up.

import { NullRenderer } from './adapter/nullRenderer.js';
import { ThreeRenderer, webglAvailable } from './adapter/threeRenderer.js';
import { Controller } from './core/controller.js';
import { sameJson, toBoolean, toNumber, toObject } from './core/convert.js';

const CSS = 'TcHmi_Controls_Transflo_Scene3d';

export class Scene3d extends TcHmi.Controls.System.TcHmiControl {

    /**
     * Constructor of the control
     * @param {JQuery} element Element from HTML (internal, do not use)
     * @param {JQuery} pcElement precompiled Element (internal, do not use)
     * @param {TcHmi.Controls.ControlAttributeList} attrs Attributes defined in HTML in a special format (internal, do not use)
     */
    constructor(element, pcElement, attrs) {
        super(element, pcElement, attrs);
        /** Attribute values; undefined until the framework has called the setters. */
        this.__scene = undefined;
        this.__values = undefined;
        this.__maxFps = undefined;
        this.__interactive = undefined;
        /** Created on first attach, because the canvas needs the control to be in the document. */
        this.__controller = null;
        this.__frameHandle = 0;
        this.__resizeObserver = null;
        this.__listeners = [];
    }

    /**
     * Raised after the control was added to the control cache and the constructors of all base classes were called.
     */
    __previnit() {
        this.__elementTemplateRoot = this.__element.find('.' + CSS + '-Template');
        if (this.__elementTemplateRoot.length === 0) {
            throw new Error('Invalid Template.html');
        }
        this.__elementView = this.__element[0].querySelector('.' + CSS + '-view');
        this.__elementMessage = this.__element[0].querySelector('.' + CSS + '-message');
        if (!this.__elementView || !this.__elementMessage) {
            throw new Error('Invalid Template.html');
        }
        super.__previnit();
    }

    /**
     * Is called during control initialization after the attribute setters have been called.
     */
    __init() {
        super.__init();
    }

    /**
     * Is called by the system after the control instance is inserted into the active DOM.
     */
    __attach() {
        super.__attach();
        if (this.__controller === null) {
            this.__createController();
        }
        const view = this.__elementView;
        const point = (e) => {
            const r = view.getBoundingClientRect();
            return [e.clientX - r.left, e.clientY - r.top];
        };
        this.__listen(view, 'pointerdown', (e) => {
            view.setPointerCapture(e.pointerId);
            const p = point(e);
            this.__controller.pointerDown(e.pointerId, p[0], p[1]);
        });
        this.__listen(view, 'pointermove', (e) => {
            const p = point(e);
            this.__controller.pointerMove(e.pointerId, p[0], p[1]);
        });
        this.__listen(view, 'pointerup', (e) => {
            const p = point(e);
            this.__controller.pointerUp(e.pointerId, p[0], p[1]);
        });
        this.__listen(view, 'pointercancel', (e) => this.__controller.pointerCancel(e.pointerId));
        // capture taken away without an "up" or "cancel" (another element captured, the view was hidden)
        this.__listen(view, 'lostpointercapture', (e) => this.__controller.pointerCancel(e.pointerId));
        this.__listen(view, 'wheel', (e) => {
            e.preventDefault();
            this.__controller.wheel(e.deltaY);
        }, { passive: false });
        this.__resizeObserver = new ResizeObserver(() => this.__resize());
        this.__resizeObserver.observe(view);
        this.__resize();
        const loop = (now) => {
            this.__controller.frame(now, () => performance.now());
            this.__frameHandle = requestAnimationFrame(loop);
        };
        this.__frameHandle = requestAnimationFrame(loop);
    }

    /**
     * Is called by the system when the control instance is no longer part of the active DOM.
     */
    __detach() {
        super.__detach();
        cancelAnimationFrame(this.__frameHandle);
        this.__frameHandle = 0;
        if (this.__controller !== null) {
            // a finger that is down now will never send "up" to this view: forget it, or no part can be
            // pressed after the view comes back
            this.__controller.cancelPointers();
        }
        if (this.__resizeObserver !== null) {
            this.__resizeObserver.disconnect();
            this.__resizeObserver = null;
        }
        for (const l of this.__listeners) {
            l.target.removeEventListener(l.type, l.handler, l.options);
        }
        this.__listeners = [];
    }

    /**
     * Destroy the current control instance.
     * Will be called automatically if the framework destroys the control instance!
     */
    destroy() {
        if (this.__keepAlive) {
            return;
        }
        super.destroy();
        if (this.__controller !== null) {
            this.__controller.dispose();
            this.__controller = null;
        }
    }

    __listen(target, type, handler, options) {
        target.addEventListener(type, handler, options);
        this.__listeners.push({ target, type, handler, options });
    }

    __createController() {
        let renderer;
        if (webglAvailable()) {
            try {
                renderer = new ThreeRenderer(this.__elementView);
            } catch (e) {
                renderer = null;
            }
        }
        if (!renderer) {
            renderer = new NullRenderer();
            this.__showMessage('3D view is not available: this browser has no WebGL.');
        }
        renderer.onContextRestored = () => {
            if (this.__controller !== null) {
                this.__controller.requestRender();
            }
        };
        this.__controller = new Controller(renderer, {
            onLoaded: (detail) => {
                this.__showMessage('');
                TcHmi.EventProvider.raise(this.__id + '.onSceneLoaded', detail);
            },
            onError: (detail) => {
                this.__showMessage(detail.errors.join('\n'));
                TcHmi.EventProvider.raise(this.__id + '.onSceneError', detail);
            },
            onPartPressed: (detail) => TcHmi.EventProvider.raise(this.__id + '.onPartPressed', detail),
            // no message over the view: the picture is still right, it is only drawn less often
            onSlow: (detail) => TcHmi.EventProvider.raise(this.__id + '.onSceneError', {
                slow: true,
                errors: ['a picture takes about ' + detail.pictureMs + ' ms on this panel; the view now draws at most every '
                    + detail.intervalMs + ' ms so that the rest of the page stays responsive. Use models with fewer triangles.']
            })
        }, { maxFps: this.__maxFps });
        this.__controller.setInteractive(this.__interactive !== false);
        if (this.__scene) {
            this.__controller.setScene(this.__scene);
        }
        if (this.__values) {
            this.__controller.setValues(this.__values);
        }
    }

    __resize() {
        if (this.__controller === null) {
            return;
        }
        const r = this.__elementView.getBoundingClientRect();
        this.__controller.resize(Math.round(r.width), Math.round(r.height), Math.min(window.devicePixelRatio || 1, 2));
    }

    __showMessage(text) {
        this.__elementMessage.textContent = text;
        this.__elementMessage.style.display = text === '' ? 'none' : 'block';
    }

    /**
     * Setter function for 'data-tchmi-scene' attribute.
     * @param {object | string | null} valueNew the scene description, as object or JSON text
     */
    setScene(valueNew) {
        const converted = toObject(valueNew);
        if (sameJson(converted, this.__scene)) {
            return;
        }
        this.__scene = converted;
        TcHmi.EventProvider.raise(this.__id + '.onPropertyChanged', { propertyName: 'Scene' });
        if (this.__controller !== null) {
            if (converted === null) {
                this.__showMessage('');
            }
            this.__controller.setScene(converted);
        }
    }

    /** Getter function for 'data-tchmi-scene' attribute. */
    getScene() {
        return this.__scene;
    }

    /**
     * Setter function for 'data-tchmi-values' attribute.
     * @param {object | string | null} valueNew channel name -> value
     */
    setValues(valueNew) {
        const converted = toObject(valueNew);
        if (sameJson(converted, this.__values)) {
            return;
        }
        this.__values = converted;
        TcHmi.EventProvider.raise(this.__id + '.onPropertyChanged', { propertyName: 'Values' });
        if (this.__controller !== null) {
            this.__controller.setValues(converted);
        }
    }

    /** Getter function for 'data-tchmi-values' attribute. */
    getValues() {
        return this.__values;
    }

    /**
     * Setter function for 'data-tchmi-max-fps' attribute.
     * @param {number | null} valueNew pictures per second, 1..60
     */
    setMaxFps(valueNew) {
        const converted = Math.min(60, Math.max(1, toNumber(valueNew, 30)));
        if (converted === this.__maxFps) {
            return;
        }
        this.__maxFps = converted;
        TcHmi.EventProvider.raise(this.__id + '.onPropertyChanged', { propertyName: 'MaxFps' });
        if (this.__controller !== null) {
            this.__controller.setMaxFps(converted);
        }
    }

    /** Getter function for 'data-tchmi-max-fps' attribute. */
    getMaxFps() {
        return this.__maxFps;
    }

    /**
     * Setter function for 'data-tchmi-interactive' attribute.
     * @param {boolean | null} valueNew true = the operator can turn and zoom the view
     */
    setInteractive(valueNew) {
        const converted = toBoolean(valueNew, true);
        if (converted === this.__interactive) {
            return;
        }
        this.__interactive = converted;
        TcHmi.EventProvider.raise(this.__id + '.onPropertyChanged', { propertyName: 'Interactive' });
        if (this.__controller !== null) {
            this.__controller.setInteractive(converted);
        }
    }

    /** Getter function for 'data-tchmi-interactive' attribute. */
    getInteractive() {
        return this.__interactive;
    }

    /** Function of the control: put the camera back to the pose given in the scene. */
    resetCamera() {
        if (this.__controller !== null) {
            this.__controller.resetCamera();
        }
    }
}

/*
 * Register Control class object for control
 */
TcHmi.Controls.registerEx('Scene3d', 'TcHmi.Controls.Transflo', Scene3d);
