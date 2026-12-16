// Lightweight scrolling time-series chart on a <canvas> (no chart library).

export class TimeChart {
  constructor(canvas, { windowS = 20, min = -90, max = 150, unit = '°' } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.windowS = windowS;
    this.fixedMin = min;
    this.fixedMax = max;
    this.unit = unit;
    this.series = new Map(); // key -> {label, color, points: [[tMs, v]]}
    this.band = null;
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.resize();
  }

  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const { clientWidth: w, clientHeight: h } = this.canvas;
    this.canvas.width = Math.max(1, w * dpr);
    this.canvas.height = Math.max(1, h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  setSeries(defs) {
    const next = new Map();
    for (const d of defs) {
      next.set(d.key, { ...d, points: this.series.get(d.key)?.points ?? [] });
    }
    this.series = next;
  }

  setBand(band) {
    this.band = band; // {low, high} or null
  }

  push(key, tMs, value) {
    const s = this.series.get(key);
    if (!s || value === undefined || value === null) return;
    s.points.push([tMs, value]);
    const cutoff = tMs - this.windowS * 1000 - 1000;
    while (s.points.length && s.points[0][0] < cutoff) s.points.shift();
  }

  clear() {
    for (const s of this.series.values()) s.points = [];
  }

  draw(nowMs = performance.now()) {
    const { ctx } = this;
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    const padL = 38;
    const padR = 8;
    const padT = 8;
    const padB = 18;
    ctx.clearRect(0, 0, w, h);

    let lo = this.fixedMin;
    let hi = this.fixedMax;
    for (const s of this.series.values()) {
      for (const [, v] of s.points) {
        lo = Math.min(lo, v);
        hi = Math.max(hi, v);
      }
    }
    const span = hi - lo || 1;
    const x = (t) => padL + ((t - (nowMs - this.windowS * 1000)) / (this.windowS * 1000)) * (w - padL - padR);
    const y = (v) => padT + (1 - (v - lo) / span) * (h - padT - padB);

    if (this.band) {
      ctx.fillStyle = 'rgba(12,148,136,0.10)';
      ctx.fillRect(padL, y(this.band.high), w - padL - padR, y(this.band.low) - y(this.band.high));
      ctx.strokeStyle = 'rgba(12,148,136,0.55)';
      ctx.setLineDash([5, 4]);
      for (const v of [this.band.low, this.band.high]) {
        ctx.beginPath();
        ctx.moveTo(padL, y(v));
        ctx.lineTo(w - padR, y(v));
        ctx.stroke();
      }
      ctx.setLineDash([]);
    }

    ctx.font = '11px system-ui, sans-serif';
    ctx.fillStyle = '#6b7685';
    ctx.strokeStyle = '#e4e9ef';
    ctx.lineWidth = 1;
    const step = span > 200 ? 60 : span > 100 ? 30 : span > 40 ? 15 : 5;
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
      ctx.beginPath();
      ctx.moveTo(padL, y(v));
      ctx.lineTo(w - padR, y(v));
      ctx.stroke();
      ctx.fillText(`${v}${this.unit}`, 2, y(v) + 4);
    }
    for (let s = 0; s <= this.windowS; s += 5) {
      ctx.fillText(`-${this.windowS - s}s`, x(nowMs - (this.windowS - s) * 1000) - 10, h - 4);
    }

    ctx.lineWidth = 2;
    for (const s of this.series.values()) {
      if (!s.points.length) continue;
      ctx.strokeStyle = s.color;
      ctx.beginPath();
      s.points.forEach(([t, v], i) => (i ? ctx.lineTo(x(t), y(v)) : ctx.moveTo(x(t), y(v))));
      ctx.stroke();
    }
  }
}
