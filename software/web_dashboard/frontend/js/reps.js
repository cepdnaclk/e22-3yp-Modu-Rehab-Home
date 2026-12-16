// Repetition counter with hysteresis: a repetition is counted when the joint
// rises above `high` and then returns below `low`. Using two thresholds stops
// small wobbles around a single threshold from counting as extra reps.

export class RepCounter {
  constructor() {
    this.exercise = null;
    this.reset();
  }

  setExercise(exercise) {
    this.exercise = exercise;
    this.reset();
  }

  reset() {
    this.count = 0;
    this.phase = 'start'; // start -> low -> high -> low (+1) ...
    this.min = Infinity;
    this.max = -Infinity;
    this.repStartMs = null;
    this.lastRepMs = null;
  }

  /** Feed the joint value; returns true when a repetition completes. */
  update(joints, nowMs = performance.now()) {
    const ex = this.exercise;
    if (!ex || joints[ex.joint] === undefined) return false;
    const v = joints[ex.joint];
    this.min = Math.min(this.min, v);
    this.max = Math.max(this.max, v);
    if (this.phase !== 'high' && v <= ex.low) {
      this.phase = 'low';
    } else if (this.phase === 'low' && v >= ex.high) {
      this.phase = 'high';
      this.repStartMs ??= nowMs;
    } else if (this.phase === 'high' && v <= ex.low) {
      this.phase = 'low';
      this.count += 1;
      this.lastRepMs = nowMs;
      return true;
    }
    return false;
  }

  get done() {
    return Boolean(this.exercise) && this.count >= this.exercise.target_reps;
  }

  /** Short instruction for the patient. */
  hint(joints) {
    const ex = this.exercise;
    if (!ex) return 'Waiting for the therapist to choose an exercise';
    if (this.done) return 'Exercise complete — well done!';
    const v = joints?.[ex.joint];
    if (v === undefined) return 'Waiting for movement data…';
    if (this.phase === 'start') return 'Move to the start position';
    return this.phase === 'low' ? 'Now move up to the target' : 'Good — now return slowly';
  }
}
