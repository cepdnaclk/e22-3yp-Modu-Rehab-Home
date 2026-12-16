// 3D arm (upper arm, forearm, hand) and a simple body, built from primitives.
//
// Each segment is placed directly from the directions in kinematics.js:
// a segment's mesh points along its local -y axis, and its local +x axis is
// the palm side, so the segment's orientation is a basis built from
// (direction, palm side).

import * as THREE from 'three';
import { armDirections, sideSign } from './kinematics.js';
import { LOW_QUALITY } from './joints.js';

export const DIMS = {
  shoulderHalfWidth: 0.19,
  shoulderHeight: 1.42,
  upper: 0.29,
  forearm: 0.25,
  palm: 0.09,
  finger: 0.075,
};

const GREY = new THREE.Color('#9aa4b2');

function segmentGeometry(radiusTop, radiusBottom, length) {
  const g = new THREE.CylinderGeometry(radiusTop, radiusBottom, length, 20, 1);
  g.translate(0, -length / 2, 0);
  return g;
}

function basisQuaternion(direction, sideVector) {
  const y = direction.clone().negate().normalize();
  const x = sideVector.clone().sub(y.clone().multiplyScalar(sideVector.dot(y)));
  if (x.lengthSq() < 1e-9) x.set(1, 0, 0);
  x.normalize();
  const z = new THREE.Vector3().crossVectors(x, y);
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
}

export class ArmRig {
  constructor(side, color, { ghost = false } = {}) {
    this.side = side;
    this.ghost = ghost;
    this.baseColor = new THREE.Color(color);
    this.group = new THREE.Group();
    this.materials = {};

    const mat = (key, c = this.baseColor) => {
      const m = new THREE.MeshStandardMaterial({
        color: c.clone(), roughness: 0.55, metalness: 0.05,
        transparent: true, opacity: ghost ? 0.38 : 1, depthWrite: !ghost,
      });
      this.materials[key] = m;
      return m;
    };

    const shoulderPos = new THREE.Vector3(-sideSign(side) * DIMS.shoulderHalfWidth, DIMS.shoulderHeight, 0);
    this.shoulderPos = shoulderPos;

    this.joints = {
      shoulder: new THREE.Mesh(new THREE.SphereGeometry(0.055, 20, 14), mat('shoulder')),
      elbow: new THREE.Mesh(new THREE.SphereGeometry(0.045, 20, 14), mat('elbow')),
      wrist: new THREE.Mesh(new THREE.SphereGeometry(0.032, 20, 14), mat('wrist')),
    };
    this.joints.shoulder.position.copy(shoulderPos);

    this.upper = new THREE.Mesh(segmentGeometry(0.048, 0.04, DIMS.upper), mat('upper'));
    this.forearm = new THREE.Group();
    this.forearm.add(new THREE.Mesh(segmentGeometry(0.04, 0.029, DIMS.forearm), mat('forearm')));
    // Watch face on the back of the wrist: shows forearm rotation clearly.
    const watch = new THREE.Mesh(new THREE.BoxGeometry(0.012, 0.035, 0.03),
      mat('watch', new THREE.Color('#1f2937')));
    watch.position.set(-0.03, -DIMS.forearm + 0.05, 0);
    this.forearm.add(watch);

    this.hand = this.buildHand(mat);
    this.group.add(this.joints.shoulder, this.joints.elbow, this.joints.wrist,
      this.upper, this.forearm, this.hand);
    this.group.traverse((o) => { if (o.isMesh) o.castShadow = !ghost; });
  }

  buildHand(mat) {
    const s = sideSign(this.side);
    const hand = new THREE.Group();
    const skin = mat('hand');
    const palmSide = mat('palm', new THREE.Color('#f4b183'));

    // Palm: local -y = fingers, +x = palm side, +z*s = thumb side.
    const palm = new THREE.Mesh(new THREE.BoxGeometry(0.026, DIMS.palm, 0.08), skin);
    palm.position.set(0, -DIMS.palm / 2, 0);
    hand.add(palm);
    const pad = new THREE.Mesh(new THREE.BoxGeometry(0.004, DIMS.palm * 0.9, 0.072), palmSide);
    pad.position.set(0.0135, -DIMS.palm / 2, 0);
    hand.add(pad);

    const fingerGeo = segmentGeometry(0.0095, 0.008, DIMS.finger);
    [-0.03, -0.01, 0.01, 0.03].forEach((zOff, i) => {
      const finger = new THREE.Mesh(fingerGeo, skin);
      const len = [0.82, 1, 0.95, 0.78][i];
      finger.scale.set(1, len, 1);
      // index finger on the thumb side
      finger.position.set(0.002, -DIMS.palm, -zOff * s);
      finger.rotation.z = 0.12; // slight relaxed curl toward the palm
      hand.add(finger);
    });
    const thumb = new THREE.Mesh(segmentGeometry(0.011, 0.009, 0.06), skin);
    thumb.position.set(0.006, -0.025, 0.038 * s);
    thumb.rotation.x = -0.75 * s;
    thumb.rotation.z = 0.25;
    hand.add(thumb);
    return hand;
  }

  update(joints, quality = {}, stale = false) {
    const d = armDirections(joints, this.side);
    const elbowPos = this.shoulderPos.clone().addScaledVector(d.dU, DIMS.upper);
    const wristPos = elbowPos.clone().addScaledVector(d.dF, DIMS.forearm);

    this.upper.position.copy(this.shoulderPos);
    this.upper.quaternion.copy(basisQuaternion(d.dU, d.flexAxis));
    this.joints.elbow.position.copy(elbowPos);
    this.forearm.position.copy(elbowPos);
    this.forearm.quaternion.copy(basisQuaternion(d.dF, d.n0));
    this.joints.wrist.position.copy(wristPos);
    this.hand.position.copy(wristPos);
    this.hand.quaternion.copy(basisQuaternion(d.h, d.n));

    const q = (k) => (quality[k] === undefined ? 1 : quality[k]);
    this.tint(['upper', 'shoulder'], Math.min(q('shoulder_flex'), q('shoulder_abd')), stale);
    this.tint(['forearm', 'elbow'], q('elbow_flex'), stale);
    this.tint(['watch'], q('forearm_rot'), stale, new THREE.Color('#1f2937'));
    this.tint(['hand', 'wrist'], Math.min(q('wrist_flex'), q('wrist_dev')), stale);
    this.tint(['palm'], Math.min(q('wrist_flex'), q('forearm_rot')), stale, new THREE.Color('#f4b183'));
  }

  tint(keys, q, stale, base = this.baseColor) {
    const low = q < LOW_QUALITY;
    for (const k of keys) {
      const m = this.materials[k];
      m.color.copy(base);
      if (low || stale) m.color.lerp(GREY, 0.75);
      const full = this.ghost ? 0.38 : 1;
      m.opacity = stale ? full * 0.35 : low ? full * 0.6 : full;
    }
  }

  setVisible(v) {
    this.group.visible = v;
  }

  dispose() {
    this.group.traverse((o) => {
      if (o.isMesh) {
        o.geometry.dispose();
      }
    });
    Object.values(this.materials).forEach((m) => m.dispose());
  }
}

export class Body {
  constructor() {
    this.group = new THREE.Group();
    const skin = new THREE.MeshStandardMaterial({ color: '#cfd6df', roughness: 0.8 });
    const shirt = new THREE.MeshStandardMaterial({ color: '#dde3ea', roughness: 0.85 });

    const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.15, 0.32, 8, 24), shirt);
    torso.scale.set(1.25, 1, 0.68);
    torso.position.y = 1.2;
    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.05, 0.08, 16), skin);
    neck.position.y = 1.5;
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.105, 32, 24), skin);
    head.scale.set(0.9, 1.08, 1);
    head.position.y = 1.64;
    const nose = new THREE.Mesh(new THREE.ConeGeometry(0.018, 0.04, 12), skin);
    nose.rotation.x = Math.PI / 2;
    nose.position.set(0, 1.63, 0.105);
    const hips = new THREE.Mesh(new THREE.CapsuleGeometry(0.14, 0.1, 6, 20), shirt);
    hips.scale.set(1.3, 1, 0.7);
    hips.position.y = 0.92;
    for (const m of [torso, neck, head, nose, hips]) {
      m.castShadow = true;
      this.group.add(m);
    }
    this.restArms = { right: new ArmRig('right', '#cfd6df'), left: new ArmRig('left', '#cfd6df') };
    for (const rig of Object.values(this.restArms)) {
      rig.update({ shoulder_abd: 6, elbow_flex: 10 });
      this.group.add(rig.group);
    }
  }

  // Hide the resting arm on the side(s) driven by live data.
  setTrackedSides(sides) {
    for (const [side, rig] of Object.entries(this.restArms)) rig.setVisible(!sides.has(side));
  }
}
