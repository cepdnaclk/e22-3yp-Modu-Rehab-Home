// Joint angles -> segment directions. A direct port of
// software/data_processing/modurehab_motion/kinematics.py (which the Python
// tests verify against the angle calculations), in Three.js coordinates:
//   the avatar faces +z, +y is up, and the person's right is -x.

import { Vector3 } from 'three';

const RIGHT = new Vector3(-1, 0, 0);
const UP = new Vector3(0, 1, 0);
const FWD = new Vector3(0, 0, 1);
const D2R = Math.PI / 180;

function rotate(v, axis, deg) {
  const k = axis.clone().normalize();
  const t = deg * D2R;
  const c = Math.cos(t);
  const s = Math.sin(t);
  return v.clone().multiplyScalar(c)
    .add(new Vector3().crossVectors(k, v).multiplyScalar(s))
    .add(k.clone().multiplyScalar(k.dot(v) * (1 - c)));
}

function reject(v, unitAxis) {
  return v.clone().sub(unitAxis.clone().multiplyScalar(v.dot(unitAxis)));
}

export function sideSign(side) {
  return side === 'left' ? -1 : 1;
}

export function lateral(side) {
  return RIGHT.clone().multiplyScalar(sideSign(side));
}

/**
 * Returns unit vectors for one arm:
 *   dU upper arm (shoulder->elbow), dF forearm (elbow->wrist),
 *   n0 forearm palm side, h hand (wrist->knuckles), n palm normal,
 *   a thumb (radial) direction, flexAxis elbow hinge axis.
 */
export function armDirections(j, side) {
  const s = sideSign(side);
  const lat = lateral(side);
  const f = (j.shoulder_flex ?? 0) * D2R;
  const ab = (j.shoulder_abd ?? 0) * D2R;
  const elbow = j.elbow_flex ?? 0;

  const dU = lat.clone().multiplyScalar(Math.sin(ab) * Math.cos(f))
    .add(UP.clone().multiplyScalar(-Math.cos(ab) * Math.cos(f)))
    .add(FWD.clone().multiplyScalar(Math.sin(f) * Math.cos(ab)));
  if (dU.lengthSq() < 1e-9) dU.copy(FWD);
  dU.normalize();

  let flexAxis = new Vector3().crossVectors(dU, FWD);
  if (flexAxis.length() < 1e-3) flexAxis = RIGHT.clone();
  flexAxis.normalize();
  const dF = rotate(dU, flexAxis, elbow).normalize();

  const w = Math.min(Math.max((elbow - 20) / 30, 0), 1);
  let ref = reject(dU.clone().negate(), dF).multiplyScalar(w)
    .add(reject(FWD, dF).multiplyScalar(1 - w));
  if (ref.length() < 0.2) ref = reject(UP, dF);
  ref.normalize();
  const medial = new Vector3().crossVectors(dF, ref).multiplyScalar(-s);
  const rho = (j.forearm_rot ?? 0) * D2R;
  const n0 = medial.clone().multiplyScalar(Math.cos(rho))
    .add(ref.clone().multiplyScalar(Math.sin(rho))).normalize();
  const a0 = new Vector3().crossVectors(dF, n0).multiplyScalar(s);

  const k1 = new Vector3().crossVectors(dF, n0);
  let h = rotate(dF, k1, j.wrist_flex ?? 0);
  const n = rotate(n0, k1, j.wrist_flex ?? 0).normalize();
  h = rotate(h, new Vector3().crossVectors(a0, h), j.wrist_dev ?? 0).normalize();
  const a = new Vector3().crossVectors(h, n).multiplyScalar(s).normalize();

  return { dU, dF, n0, h, n, a, flexAxis };
}
