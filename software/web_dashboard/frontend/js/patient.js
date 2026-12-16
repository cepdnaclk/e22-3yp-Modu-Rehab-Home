import { SimScene } from './scene.js';
import { LiveSession } from './session.js';
import { JOINT_BY_KEY, SOURCE_STYLE, fmtDeg } from './joints.js';

const $ = (id) => document.getElementById(id);

const scene = new SimScene($('viewport'), { view: 'behind' });
const session = new LiveSession(scene, {
  onRep: (reps) => {
    const el = $('rep-count');
    el.animate([{ transform: 'scale(1.35)' }, { transform: 'scale(1)' }], { duration: 300 });
    if (reps.done) el.classList.add('done');
  },
});

function setActiveView(name) {
  scene.setView(name);
  for (const b of $('views').querySelectorAll('button')) b.classList.toggle('active', b.dataset.view === name);
}
$('views').addEventListener('click', (e) => {
  if (e.target.dataset.view) setActiveView(e.target.dataset.view);
});
setActiveView('behind');

$('calibrate').addEventListener('click', () => session.send({ type: 'calibrate' }));

function render() {
  const conn = $('conn-pill');
  conn.className = `pill ${session.connected ? 'on' : 'off'}`;
  conn.lastElementChild.textContent = session.connected ? 'Connected' : 'Offline';

  const src = session.primary;
  const sp = $('source-pill');
  sp.className = `pill ${src && session.isLive(src) ? 'on' : ''}`;
  sp.lastElementChild.textContent = src ? `Source: ${SOURCE_STYLE[src]?.label ?? src}` : 'No source';

  $('banner').textContent = session.bannerText();

  const ex = session.exercise;
  const reps = session.reps;
  const joints = session.primaryJoints();
  $('rep-count').textContent = reps.count;
  $('rep-count').classList.toggle('done', reps.done);
  $('rep-target').textContent = ex ? `of ${ex.target_reps} repetitions` : 'repetitions';
  $('hint').textContent = reps.hint(joints);

  if (ex) {
    const meta = JOINT_BY_KEY[ex.joint];
    const pad = 15;
    const lo = Math.max(meta.min, Math.min(ex.low, ex.high) - (ex.high - ex.low) * 0.4 - pad);
    const hi = Math.min(meta.max, ex.high + (ex.high - ex.low) * 0.4 + pad);
    const pct = (v) => `${Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100))}%`;
    $('exercise-name').textContent = ex.name || meta.label;
    $('range-label').textContent = `target ${fmtDeg(ex.low)} → ${fmtDeg(ex.high)}`;
    $('gauge-band').style.left = pct(ex.low);
    $('gauge-band').style.width = `calc(${pct(ex.high)} - ${pct(ex.low)})`;
    const v = joints?.[ex.joint];
    $('gauge-marker').style.left = v === undefined ? '0%' : pct(v);
    $('angle-value').textContent = fmtDeg(v);
    $('angle-name').textContent = meta.label;
  } else {
    $('exercise-name').textContent = 'No exercise selected';
    $('range-label').textContent = '';
    $('gauge-band').style.width = '0';
    const v = joints?.elbow_flex;
    $('angle-value').textContent = fmtDeg(v);
    $('angle-name').textContent = 'Elbow flexion';
  }
}
setInterval(render, 100);
