import { SimScene } from './scene.js';
import { LiveSession } from './session.js';
import { TimeChart } from './chart.js';
import {
  EXERCISE_PRESETS, JOINTS, JOINT_BY_KEY, LOW_QUALITY, SOURCE_STYLE, fmtDeg,
} from './joints.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const httpBase = location.protocol === 'file:' ? 'http://localhost:8000' : '';

const scene = new SimScene($('viewport'), { view: 'three_quarter' });
const session = new LiveSession(scene);

// ---- 3D view controls -----------------------------------------------------
function setActiveView(name) {
  scene.setView(name);
  for (const b of $('views').querySelectorAll('button')) b.classList.toggle('active', b.dataset.view === name);
}
$('views').addEventListener('click', (e) => {
  if (e.target.dataset.view) setActiveView(e.target.dataset.view);
});
setActiveView('three_quarter');
$('ghosts').addEventListener('change', (e) => scene.setShowGhosts(e.target.checked));
$('primary-select').addEventListener('change', (e) => session.setOverride(e.target.value));
for (const [src, st] of Object.entries(SOURCE_STYLE)) {
  $('primary-select').insertAdjacentHTML('beforeend', `<option value="${src}">${st.label}</option>`);
}
$('calibrate').addEventListener('click', () => session.send({ type: 'calibrate' }));

// ---- charts -----------------------------------------------------------------
const angleChart = new TimeChart($('angle-chart'), { min: -30, max: 120 });
const signalChart = new TimeChart($('signal-chart'), { min: 0, max: 400, unit: '' });
signalChart.setSeries([{ key: 'emg_mv', label: 'EMG', color: '#d6455d' }]);
const shown = new Set(['elbow_flex', 'wrist_flex', 'forearm_rot']);

function buildChips() {
  $('chart-chips').innerHTML = JOINTS.map((j) => `
    <label class="chip"><input type="checkbox" data-joint="${j.key}" ${shown.has(j.key) ? 'checked' : ''}>
      <span class="swatch" style="background:${j.color}"></span>${j.label}</label>`).join(' ');
  angleChart.setSeries(JOINTS.filter((j) => shown.has(j.key)).map((j) => ({ ...j })));
}
$('chart-chips').addEventListener('change', (e) => {
  const key = e.target.dataset.joint;
  if (!key) return;
  if (e.target.checked) shown.add(key); else shown.delete(key);
  angleChart.setSeries(JOINTS.filter((j) => shown.has(j.key)).map((j) => ({ ...j })));
});
buildChips();

session.stream.on('pose', (m) => {
  if (m.source !== session.primary) return;
  const t = performance.now();
  for (const key of shown) angleChart.push(key, t, m.joints[key]);
  if (m.signals) signalChart.push('emg_mv', t, m.signals.emg_mv);
});

function frame() {
  const ex = session.exercise;
  angleChart.setBand(ex && shown.has(ex.joint) ? ex : null);
  angleChart.draw();
  signalChart.draw();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

// ---- exercise setup -----------------------------------------------------------
$('preset').innerHTML = '<option value="">Choose a preset…</option>'
  + EXERCISE_PRESETS.map((p, i) => `<option value="${i}">${esc(p.name)}</option>`).join('');
$('ex-joint').innerHTML = JOINTS.map((j) => `<option value="${j.key}">${j.label}</option>`).join('');

function fillExercise(ex) {
  $('ex-joint').value = ex.joint;
  $('ex-low').value = ex.low;
  $('ex-high').value = ex.high;
  $('ex-reps').value = ex.target_reps;
}
fillExercise(EXERCISE_PRESETS[0]);
$('preset').addEventListener('change', (e) => {
  if (e.target.value !== '') fillExercise(EXERCISE_PRESETS[Number(e.target.value)]);
});
$('ex-send').addEventListener('click', () => {
  const preset = EXERCISE_PRESETS[Number($('preset').value)];
  const ex = {
    type: 'exercise',
    joint: $('ex-joint').value,
    low: Number($('ex-low').value),
    high: Number($('ex-high').value),
    target_reps: Number($('ex-reps').value),
    name: preset && preset.joint === $('ex-joint').value ? preset.name : JOINT_BY_KEY[$('ex-joint').value].label,
  };
  if (!(ex.low < ex.high)) {
    alert('"Start below" must be smaller than "Target above".');
    return;
  }
  session.send(ex);
});
$('reset-reps').addEventListener('click', () => session.send({ type: 'reset_reps' }));

// ---- recordings ---------------------------------------------------------------
async function loadRecordings() {
  try {
    const items = await (await fetch(`${httpBase}/api/recordings`)).json();
    $('rec-list').innerHTML = items.length ? items.map((r) => `
      <div class="rec-item"><span title="${esc(r.name)}">${esc(r.name)}</span>
        <small class="muted">${(r.bytes / 1024).toFixed(0)} kB</small>
        <button class="btn small" data-replay="${esc(r.name)}">Replay</button>
        <a class="btn small" href="${httpBase}/api/recordings/${encodeURIComponent(r.name)}" download>⬇</a>
      </div>`).join('') : '<div class="muted">No recordings yet.</div>';
  } catch {
    $('rec-list').innerHTML = '<div class="muted">Server not reachable.</div>';
  }
}
$('rec-list').addEventListener('click', async (e) => {
  const name = e.target.dataset.replay;
  if (!name) return;
  const res = await fetch(`${httpBase}/api/replay`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, speed: Number($('replay-speed').value), loop: $('replay-loop').checked }),
  });
  if (!res.ok) alert(`Replay failed: ${(await res.json()).detail}`);
});
$('replay-stop').addEventListener('click', () => fetch(`${httpBase}/api/replay/stop`, { method: 'POST' }));
$('rec-refresh').addEventListener('click', loadRecordings);
loadRecordings();
setInterval(loadRecordings, 15000);

// ---- periodic panel refresh ------------------------------------------------------
function renderSources() {
  const names = new Set([...session.sources, ...Object.keys(session.latest)]);
  if (!names.size) {
    $('source-list').textContent = 'No source connected.';
    $('legend').innerHTML = '';
    return;
  }
  const rows = [];
  const legend = [];
  for (const src of names) {
    const style = SOURCE_STYLE[src] ?? { label: src, color: '#999' };
    const live = session.isLive(src);
    const st = session.statuses[src];
    const lat = session.latencyMs[src];
    const state = st?.state && st.state !== 'tracking' ? ` · ${esc(st.state.replace('_', ' '))}` : '';
    rows.push(`<div class="stat"><span><span class="swatch" style="display:inline-block;width:10px;height:10px;border-radius:3px;background:${style.color}"></span>
      ${style.label}${src === session.primary ? ' (main)' : ''}${state}</span>
      <b>${live ? `live${lat !== undefined ? ` · ${lat} ms` : ''}` : 'no data'}</b></div>`);
    legend.push(`<span class="pill ${live ? 'on' : ''}"><span class="dot" style="background:${style.color}"></span>${style.label}</span>`);
  }
  $('source-list').innerHTML = rows.join('');
  $('legend').innerHTML = legend.join('');
}

function renderJoints() {
  const joints = session.primaryJoints() ?? {};
  const quality = session.primaryQuality();
  $('live-source').textContent = session.primary ? `(${SOURCE_STYLE[session.primary]?.label ?? session.primary})` : '';
  $('joint-table').innerHTML = JOINTS.map((j) => {
    const v = joints[j.key];
    const q = quality[j.key] ?? (v === undefined ? 0 : 1);
    const dir = v === undefined ? '' : v >= 0 ? j.pos : j.neg;
    return `<tr><td>${j.label}<br><span class="muted">${esc(dir)}</span></td>
      <td><div class="qbar" title="data quality ${q.toFixed(2)}"><span class="${q < LOW_QUALITY ? 'low' : ''}" style="width:${q * 100}%"></span></div></td>
      <td class="v">${fmtDeg(v)}</td></tr>`;
  }).join('');
}

function render() {
  const conn = $('conn-pill');
  conn.className = `pill ${session.connected ? 'on' : 'off'}`;
  conn.lastElementChild.textContent = session.connected ? 'Connected' : 'Offline';
  $('viewers-pill').textContent = `${session.viewers} viewer${session.viewers === 1 ? '' : 's'}`;
  $('banner').textContent = session.bannerText();
  renderSources();
  renderJoints();
  const reps = session.reps;
  $('rep-count').textContent = session.exercise ? `${reps.count} / ${session.exercise.target_reps}` : reps.count;
  $('rom').textContent = Number.isFinite(reps.min) ? `${fmtDeg(reps.min)} → ${fmtDeg(reps.max)}` : '—';
}
setInterval(render, 150);
