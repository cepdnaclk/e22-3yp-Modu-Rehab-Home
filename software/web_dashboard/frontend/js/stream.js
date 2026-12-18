// WebSocket connection to the relay server with automatic reconnection.

export function defaultServerUrl() {
  const params = new URLSearchParams(location.search);
  if (params.get('server')) return params.get('server');
  if (location.protocol === 'file:') return 'ws://localhost:8000/ws/view';
  return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/view`;
}

export class MotionStream {
  constructor(url = defaultServerUrl()) {
    this.url = url;
    this.handlers = new Map();
    this.ws = null;
    this.retryMs = 1000;
    this.connected = false;
  }

  on(type, fn) {
    if (!this.handlers.has(type)) this.handlers.set(type, []);
    this.handlers.get(type).push(fn);
    return this;
  }

  emit(type, data) {
    for (const fn of this.handlers.get(type) ?? []) fn(data);
    for (const fn of this.handlers.get('*') ?? []) fn(data);
  }

  connect() {
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => {
      this.connected = true;
      this.retryMs = 1000;
      this.emit('open', {});
    };
    ws.onmessage = (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (msg && typeof msg.type === 'string') this.emit(msg.type, msg);
    };
    ws.onclose = () => {
      if (this.connected) this.emit('close', {});
      this.connected = false;
      setTimeout(() => this.connect(), this.retryMs);
      this.retryMs = Math.min(this.retryMs * 1.5, 8000);
    };
    ws.onerror = () => ws.close();
    return this;
  }

  send(obj) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(obj));
      return true;
    }
    return false;
  }
}
