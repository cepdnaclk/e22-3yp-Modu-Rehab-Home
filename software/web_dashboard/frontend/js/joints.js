// Joint metadata shared by every page. Must match docs/design/motion-protocol.md.

export const JOINTS = [
  { key: 'shoulder_flex', label: 'Shoulder flexion', min: -60, max: 180, color: '#7c5cff',
    pos: 'raise forward', neg: 'extend back' },
  { key: 'shoulder_abd', label: 'Shoulder abduction', min: -30, max: 180, color: '#b04ae0',
    pos: 'raise sideways', neg: 'across body' },
  { key: 'elbow_flex', label: 'Elbow flexion', min: -10, max: 150, color: '#2463c5',
    pos: 'bend', neg: 'straighten' },
  { key: 'forearm_rot', label: 'Forearm rotation', min: -90, max: 90, color: '#0c9488',
    pos: 'supination (palm up)', neg: 'pronation (palm down)' },
  { key: 'wrist_flex', label: 'Wrist flexion', min: -80, max: 90, color: '#e0812b',
    pos: 'flexion', neg: 'extension' },
  { key: 'wrist_dev', label: 'Wrist deviation', min: -25, max: 40, color: '#d6455d',
    pos: 'ulnar', neg: 'radial' },
];

export const JOINT_BY_KEY = Object.fromEntries(JOINTS.map((j) => [j.key, j]));

export const NEUTRAL = {
  shoulder_flex: 0, shoulder_abd: 0, elbow_flex: 90, forearm_rot: 0, wrist_flex: 0, wrist_dev: 0,
};

export const RELAXED = {
  shoulder_flex: 0, shoulder_abd: 4, elbow_flex: 8, forearm_rot: 0, wrist_flex: 0, wrist_dev: 0,
};

export const SOURCE_STYLE = {
  sensors: { label: 'Sensors', color: '#2463c5' },
  camera: { label: 'Camera', color: '#0c9488' },
  replay: { label: 'Replay', color: '#d98a1c' },
  demo: { label: 'Demo', color: '#8a63d2' },
};

// Preferred source when several are live: real sensors first.
export const SOURCE_PRIORITY = ['sensors', 'camera', 'replay', 'demo'];

export const EXERCISE_PRESETS = [
  { name: 'Elbow curl', joint: 'elbow_flex', low: 30, high: 100, target_reps: 10 },
  { name: 'Wrist flexion / extension', joint: 'wrist_flex', low: -20, high: 30, target_reps: 10 },
  { name: 'Forearm rotation', joint: 'forearm_rot', low: -40, high: 40, target_reps: 10 },
  { name: 'Wrist deviation', joint: 'wrist_dev', low: -5, high: 20, target_reps: 10 },
  { name: 'Forward arm raise', joint: 'shoulder_flex', low: 20, high: 80, target_reps: 8 },
];

export const LOW_QUALITY = 0.4;
export const STALE_MS = 1500;

export function fmtDeg(v) {
  return v === undefined || v === null || Number.isNaN(v) ? '—' : `${v.toFixed(0)}°`;
}
