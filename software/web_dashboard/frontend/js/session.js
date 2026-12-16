// Shared live state for the patient and therapist pages: connects the stream,
// the 3D scene, the choice of main (primary) source and the rep counter.

import { RepCounter } from './reps.js';
import { MotionStream } from './stream.js';
import { SOURCE_PRIORITY, STALE_MS } from './joints.js';

export class LiveSession {
  constructor(scene, { onRep = () => {} } = {}) {
    this.scene = scene;
    this.onRep = onRep;
    this.stream = new MotionStream();
    this.connected = false;
    this.sources = [];
    this.viewers = 0;
    this.statuses = {};
    this.latest = {}; // source -> last pose message
    this.lastSeen = {}; // source -> performance.now()
    this.override = null; // source chosen by the user, or null = automatic
    this.primary = null;
    this.exercise = null;
    this.reps = new RepCounter();
    this.latencyMs = {};

    const s = this.stream;
    s.on('open', () => { this.connected = true; });
    s.on('close', () => { this.connected = false; });
    s.on('hello', (m) => {
      this.sources = m.sources ?? [];
      for (const st of m.statuses ?? []) this.statuses[st.source] = st;
      if (m.exercise) this.setExercise(m.exercise);
      for (const p of m.poses ?? []) this.handlePose(p, { replayed: true });
    });
    s.on('server_status', (m) => {
      this.sources = m.sources ?? [];
      this.viewers = m.viewers ?? 0;
    });
    s.on('status', (m) => {
      this.statuses[m.source] = m;
      if (m.state === 'disconnected') {
        delete this.latest[m.source];
        delete this.lastSeen[m.source];
        this.scene.removeSource(m.source);
        this.choosePrimary();
      }
    });
    s.on('pose', (m) => this.handlePose(m));
    s.on('exercise', (m) => this.setExercise(m));
    s.on('reset_reps', () => this.reps.reset());
    s.connect();
    setInterval(() => this.choosePrimary(), 500);
  }

  handlePose(msg, { replayed = false } = {}) {
    if (!msg?.joints) return;
    this.latest[msg.source] = msg;
    if (!replayed) {
      this.lastSeen[msg.source] = performance.now();
      if (msg.rx_ms) this.latencyMs[msg.source] = msg.rx_ms - msg.t_ms;
    }
    this.scene.setPose(msg);
    if (replayed) this.scene.tracks.get(msg.source).lastMs = 0; // show as stale until live
    this.choosePrimary();
    if (!replayed && msg.source === this.primary && this.reps.update(msg.joints)) {
      this.onRep(this.reps);
    }
  }

  isLive(source) {
    return performance.now() - (this.lastSeen[source] ?? -1e9) < STALE_MS;
  }

  choosePrimary() {
    let pick = null;
    if (this.override && this.latest[this.override]) {
      pick = this.override;
    } else {
      const known = Object.keys(this.latest);
      pick = SOURCE_PRIORITY.find((s) => known.includes(s) && this.isLive(s))
        ?? SOURCE_PRIORITY.find((s) => known.includes(s)) ?? null;
    }
    if (pick !== this.primary) {
      this.primary = pick;
      this.scene.setPrimary(pick);
    }
  }

  setOverride(source) {
    this.override = source || null;
    this.choosePrimary();
  }

  setExercise(ex) {
    this.exercise = ex;
    this.reps.setExercise(ex);
  }

  primaryJoints() {
    return this.primary ? this.latest[this.primary]?.joints : undefined;
  }

  primaryQuality() {
    return this.primary ? this.latest[this.primary]?.quality ?? {} : {};
  }

  /** Text for a banner: calibration instructions or connection problems. */
  bannerText() {
    if (!this.connected) return 'Connecting to the simulator server…';
    for (const st of Object.values(this.statuses)) {
      if (st.state === 'calibrating') return `${st.detail || 'Calibrating…'}  (neutral pose: upper arm at your side, elbow bent 90°, thumb up)`;
    }
    const p = this.primary && this.statuses[this.primary];
    if (p?.state === 'no_person') return 'Camera cannot see you — step into view';
    if (p?.state === 'no_data') return 'No data from the sensors — check the USB cable';
    if (p?.state === 'calibration_failed') return `Calibration failed: ${p.detail}`;
    if (!this.primary) return 'Waiting for a movement source (camera, sensors or demo)…';
    if (!this.isLive(this.primary)) return 'Movement data paused';
    return '';
  }

  send(msg) {
    return this.stream.send(msg);
  }
}
