"""WebSocket client that pushes messages to the relay server.

It reconnects automatically, never blocks the capture loop for long, and
collects control commands (such as "calibrate") sent back by the server.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time

from websockets.sync.client import connect

log = logging.getLogger(__name__)


def _open(url: str):
    # Windows needs ~2 s to refuse "localhost" over IPv6 before trying IPv4,
    # so allow 5 s. websockets >= 16 wants legacy=True for a plain connection.
    try:
        return connect(url, open_timeout=5, close_timeout=1, legacy=True)
    except TypeError:  # older websockets without the legacy flag
        return connect(url, open_timeout=5, close_timeout=1)


class Publisher:
    def __init__(self, server_url: str, source: str, retry_s: float = 2.0):
        self.url = f"{server_url.rstrip('/')}/ws/publish?source={source}"
        self.retry_s = retry_s
        self.commands: "queue.Queue[dict]" = queue.Queue()
        self._ws = None
        self._lock = threading.Lock()
        self._next_attempt = 0.0
        self._closed = False

    @property
    def connected(self) -> bool:
        return self._ws is not None

    def _ensure_connected(self) -> bool:
        if self._ws is not None:
            return True
        if time.monotonic() < self._next_attempt:
            return False
        try:
            self._ws = _open(self.url)
        except OSError as exc:  # server not running yet
            self._next_attempt = time.monotonic() + self.retry_s
            log.warning("server not reachable at %s (%s); retrying", self.url, exc)
            return False
        except Exception as exc:  # handshake errors, etc.
            self._next_attempt = time.monotonic() + self.retry_s
            log.warning("could not connect to %s: %s", self.url, exc)
            return False
        log.info("connected to %s", self.url)
        threading.Thread(target=self._receive_loop, args=(self._ws,), daemon=True).start()
        return True

    def _receive_loop(self, ws) -> None:
        try:
            for raw in ws:
                try:
                    self.commands.put(json.loads(raw))
                except (TypeError, ValueError):
                    continue
        except Exception:
            pass
        with self._lock:
            if self._ws is ws:
                self._ws = None

    def send(self, message: dict) -> bool:
        """Send one message; returns False (and drops it) when offline."""
        with self._lock:
            if self._closed or not self._ensure_connected():
                return False
            try:
                self._ws.send(json.dumps(message, separators=(",", ":")))
                return True
            except Exception as exc:
                log.warning("send failed (%s); reconnecting", exc)
                self._ws = None
                self._next_attempt = time.monotonic() + self.retry_s
                return False

    def poll_commands(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self.commands.get_nowait())
            except queue.Empty:
                return out

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._ws is not None:
                try:
                    self._ws.close()
                except Exception:
                    pass
                self._ws = None
