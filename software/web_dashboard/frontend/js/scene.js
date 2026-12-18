// Three.js scene: body, one arm per pose source, camera presets, smooth motion.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { ArmRig, Body } from './arm.js';
import { JOINTS, NEUTRAL, SOURCE_STYLE, STALE_MS } from './joints.js';

const TARGET = new THREE.Vector3(0, 1.22, 0);
const VIEWS = {
  front: new THREE.Vector3(0.0, 1.35, 1.9),
  three_quarter: new THREE.Vector3(-1.15, 1.45, 1.45),
  side: new THREE.Vector3(-1.9, 1.3, 0.05),
  behind: new THREE.Vector3(0.0, 1.55, -1.75),
  top: new THREE.Vector3(0.0, 3.0, 0.35),
};

export class SimScene {
  constructor(container, { view = 'three_quarter' } = {}) {
    this.container = container;
    this.tracks = new Map(); // source -> {rig, current, target, quality, lastMs, side}
    this.primary = null;
    this.showGhosts = true;

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.05, 50);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.copy(TARGET);
    this.controls.enableDamping = true;
    this.controls.minDistance = 0.6;
    this.controls.maxDistance = 5;
    this.setView(view);

    this.scene.add(new THREE.HemisphereLight('#ffffff', '#b9c3d0', 1.6));
    const key = new THREE.DirectionalLight('#ffffff', 1.9);
    key.position.set(-1.5, 3, 2.5);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.left = -1.5;
    key.shadow.camera.right = 1.5;
    key.shadow.camera.top = 2.5;
    key.shadow.camera.bottom = -0.5;
    this.scene.add(key);
    const rim = new THREE.DirectionalLight('#cfe3ff', 0.7);
    rim.position.set(2, 2, -2);
    this.scene.add(rim);

    const floor = new THREE.Mesh(new THREE.CircleGeometry(1.6, 48),
      new THREE.ShadowMaterial({ opacity: 0.12 }));
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    this.scene.add(floor);
    const grid = new THREE.GridHelper(3.2, 16, '#c3ccd8', '#dfe5ec');
    grid.material.transparent = true;
    grid.material.opacity = 0.6;
    this.scene.add(grid);

    this.body = new Body();
    this.scene.add(this.body.group);

    this.clock = new THREE.Clock();
    this.resize = this.resize.bind(this);
    new ResizeObserver(this.resize).observe(container);
    this.resize();
    this.renderer.setAnimationLoop(() => this.tick());
  }

  setView(name) {
    const pos = VIEWS[name] ?? VIEWS.three_quarter;
    this.camera.position.copy(pos);
    this.controls.target.copy(TARGET);
    this.controls.update();
  }

  resize() {
    const w = this.container.clientWidth || 1;
    const h = this.container.clientHeight || 1;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  track(source, side) {
    let t = this.tracks.get(source);
    if (t && t.side !== side) {
      this.scene.remove(t.rig.group);
      t.rig.dispose();
      t = null;
    }
    if (!t) {
      const color = SOURCE_STYLE[source]?.color ?? '#2463c5';
      const rig = new ArmRig(side, color, { ghost: source !== this.primary });
      this.scene.add(rig.group);
      t = { rig, side, current: { ...NEUTRAL }, target: { ...NEUTRAL }, quality: {}, lastMs: 0 };
      this.tracks.set(source, t);
      this.updateVisibility();
    }
    return t;
  }

  /** Feed one pose message. */
  setPose(msg) {
    const t = this.track(msg.source, msg.side);
    Object.assign(t.target, msg.joints);
    t.quality = { ...t.quality, ...(msg.quality ?? {}) };
    t.lastMs = performance.now();
  }

  setPrimary(source) {
    if (source === this.primary) return;
    this.primary = source;
    // Rebuild rigs so the primary is solid and the rest are ghosts.
    for (const [src, t] of this.tracks) {
      this.scene.remove(t.rig.group);
      t.rig.dispose();
      t.rig = new ArmRig(t.side, SOURCE_STYLE[src]?.color ?? '#2463c5', { ghost: src !== source });
      this.scene.add(t.rig.group);
    }
    this.updateVisibility();
  }

  setShowGhosts(show) {
    this.showGhosts = show;
    this.updateVisibility();
  }

  removeSource(source) {
    const t = this.tracks.get(source);
    if (!t) return;
    this.scene.remove(t.rig.group);
    t.rig.dispose();
    this.tracks.delete(source);
    this.updateVisibility();
  }

  updateVisibility() {
    const sides = new Set();
    for (const [src, t] of this.tracks) {
      const visible = src === this.primary || this.showGhosts;
      t.rig.setVisible(visible);
      if (visible) sides.add(t.side);
    }
    this.body.setTrackedSides(sides);
  }

  currentJoints(source) {
    return this.tracks.get(source)?.current;
  }

  isStale(source) {
    const t = this.tracks.get(source);
    return !t || performance.now() - t.lastMs > STALE_MS;
  }

  tick() {
    const dt = Math.min(this.clock.getDelta(), 0.1);
    const k = 1 - Math.exp(-dt * 14); // ease toward the newest angles
    for (const t of this.tracks.values()) {
      for (const { key } of JOINTS) {
        t.current[key] += (t.target[key] - t.current[key]) * k;
      }
      t.rig.update(t.current, t.quality, performance.now() - t.lastMs > STALE_MS);
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }
}
