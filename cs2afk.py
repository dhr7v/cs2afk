#!/usr/bin/env python3
"""CS2 match-found log alerts on a local phone browser.

Remote clicking is disabled: a reservation log entry does not prove that the
accept dialog is still visible.
"""

import argparse
import json
import os
import re
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "1.1.0"
DEFAULT_PORT = 8777
MATCH_FOUND_RE = re.compile(rb"\[Client\] CheckServerReservation: 1 @ (=\[[^\]\r\n]+\])")
ALERT_SECONDS = 20

def default_log_path():
    """Find a CS2 installation in the default or a registered Steam library."""
    roots = []
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
        except OSError:
            pass
    roots.append(Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Steam")
    for steam in roots:
        libraries = [steam]
        try:
            vdf = (steam / "steamapps" / "libraryfolders.vdf").read_text(
                encoding="utf-8", errors="replace"
            )
            libraries.extend(Path(p.replace("\\\\", "\\")) for p in
                             re.findall(r'"\s*path\s*"\s*"([^"]+)"', vdf))
        except FileNotFoundError:
            pass
        except OSError as exc:
            print(f"[!] Cannot read Steam libraries: {exc}", file=sys.stderr)
        for library in libraries:
            game = library / "steamapps" / "common" / "Counter-Strike Global Offensive"
            if game.is_dir():
                return game / "game" / "csgo" / "console.log"
    return roots[0] / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "console.log"


class LogWatcher:
    """Watch only newly appended log lines, without exposing log contents."""

    def __init__(self, path, poll_interval=0.25):
        self.path = Path(path)
        self.poll_interval = poll_interval
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.health = "starting"
        self.monitor_id = secrets.token_hex(8)
        self.event_id = 0
        self.event_at = None
        self.last_session = None

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join()

    def snapshot(self):
        with self.lock:
            return {
                "monitor": self.health,
                "monitor_id": self.monitor_id,
                "event_id": self.event_id,
                "alert_active": (self.health == "watching" and self.event_at is not None
                                 and time.monotonic() - self.event_at < ALERT_SECONDS),
            }

    def _health(self, health):
        with self.lock:
            self.health = health
            if health != "watching":
                self.event_at = None

    def _line(self, line):
        match = MATCH_FOUND_RE.search(line)
        if not match:
            return
        with self.lock:
            session = match.group(1)
            if session != self.last_session:
                self.last_session = session
                self.event_id += 1
                self.event_at = time.monotonic()
                print("[match] Possible match found; return to the PC to accept.", flush=True)

    def _run(self):
        stream = None
        identity = None
        pending = b""
        try:
            while not self.stop_event.is_set():
                try:
                    stat = self.path.stat()
                    current_identity = (stat.st_dev, stat.st_ino)
                    if stream is None or current_identity != identity or stat.st_size < stream.tell():
                        if stream:
                            stream.close()
                        stream = self.path.open("rb")
                        identity = current_identity
                        # Ignore existing and rotated contents; they may be stale.
                        stream.seek(0, os.SEEK_END)
                        pending = b""
                        with self.lock:
                            self.event_at = None
                            self.last_session = None
                    self._health("watching")
                    data = stream.read(65536)
                    if data:
                        lines = (pending + data).split(b"\n")
                        pending = lines.pop()[-8192:]
                        for line in lines:
                            self._line(line)
                        continue
                except FileNotFoundError:
                    self._health("missing")
                    if stream:
                        stream.close()
                        stream = None
                except OSError as exc:
                    self._health("error")
                    print(f"[!] Cannot monitor CS2 log: {exc}", file=sys.stderr, flush=True)
                    if stream:
                        stream.close()
                        stream = None
                    self.stop_event.wait(2)
                    continue
                self.stop_event.wait(self.poll_interval)
        finally:
            if stream:
                stream.close()
            self._health("stopped")


# --------------------------------------------------------------------------
# Web page (mobile-first, no external assets)
# --------------------------------------------------------------------------

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cs2afk</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; touch-action: manipulation; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
         background:#10151c; color:#e8eef5; min-height:100vh; display:flex;
         flex-direction:column; align-items:center; padding:24px 16px; gap:20px; }
  h1 { font-size:20px; letter-spacing:2px; margin:8px 0 0; font-weight:700; }
  .pill { padding:6px 14px; border-radius:999px; font-size:13px; font-weight:600; }
  .on  { background:#173b22; color:#5ee08a; border:1px solid #2c7a47; }
  .off { background:#3b1d1d; color:#ff8585; border:1px solid #7a2c2c; }
  #alert { width:100%; max-width:420px; padding:32px 20px; font-size:22px;
           text-align:center; font-weight:700; border-radius:16px;
           background:#1c2632; border:1px solid #2d3c4d; }
  #alert.found { background:#795600; border-color:#ffcf56; color:#fff5d5; }
  .row { display:flex; gap:12px; width:100%; max-width:420px; }
  .btn { flex:1; padding:14px; font-size:15px; font-weight:600; color:#e8eef5;
         background:#1c2632; border:1px solid #2d3c4d; border-radius:12px; }
  .btn:active { transform:scale(.97); }
  .card { width:100%; max-width:420px; background:#161e28; border:1px solid #263343;
          border-radius:12px; padding:14px 16px; font-size:13px; line-height:1.7; }
  .card b { color:#9fc7ff; }
</style>
</head>
<body>
  <h1>CS2AFK</h1>
  <div id="pill" class="pill off">CONNECTING</div>
  <div id="alert" role="status" aria-live="polite">Connecting...</div>

  <div class="row">
    <button class="btn" id="sound">Enable sound</button>
  </div>
  <div class="card">
    Keep this page open and your phone awake. Sound requires a tap and may be
    silenced by your phone or browser. A log event is not proof the dialog
    is still visible; return to the PC to accept.
  </div>
  <div class="card">
    <b>Remote clicking is disabled.</b> The game log cannot confirm that the
    Accept dialog remains visible. This app does not confirm match acceptance.
  </div>
  <div class="card" id="info"></div>

<script>
const $ = id => document.getElementById(id);

let audio;
let seenEvent = '';
let alerting = false;

function beep() {
  if (!audio || audio.state !== 'running') return;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.frequency.value = 880;
  gain.gain.value = 0.15;
  osc.connect(gain).connect(audio.destination);
  osc.start();
  osc.stop(audio.currentTime + 0.5);
}

$('sound').onclick = async () => {
  try {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) throw new Error('Audio is not supported');
    audio = audio || new Audio();
    await audio.resume();
    if (audio.state !== 'running') throw new Error('Audio is blocked');
    $('sound').textContent = 'Sound enabled';
    beep();
  } catch (e) {
    $('info').textContent = 'Could not enable sound: ' + e.message;
  }
};

async function refresh() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 3000);
  try {
    const response = await fetch('/api/status', {cache: 'no-store', signal: controller.signal});
    if (!response.ok) throw new Error('Status request failed');
    const s = await response.json();
    $('pill').textContent = s.monitor === 'watching' ? 'MONITORING LOG' : 'MONITOR ' + s.monitor.toUpperCase();
    $('pill').className = 'pill ' + (s.monitor === 'watching' ? 'on' : 'off');
    alerting = s.alert_active;
    $('alert').className = alerting ? 'found' : '';
    $('alert').textContent = alerting ? 'Possible match found — return to PC!' : 'Waiting for a match event';
    $('info').textContent = s.monitor === 'watching'
      ? 'Watching for new log entries. This does not verify that CS2 logging is enabled.'
      : 'Log unavailable. Check -condebug and the log path shown on the PC.';
    const eventKey = s.monitor_id + ':' + s.event_id;
    if (alerting && eventKey !== seenEvent) {
      seenEvent = eventKey;
      beep();
      if (navigator.vibrate) navigator.vibrate([300, 150, 300]);
    }
  } catch (e) {
    alerting = false;
    $('pill').textContent = 'SERVER UNREACHABLE';
    $('pill').className = 'pill off';
    $('alert').className = '';
    $('alert').textContent = 'Connection lost';
    $('info').textContent = 'Reconnect before relying on alerts.';
  } finally {
    clearTimeout(timer);
  }
  setTimeout(refresh, 1000);
}
refresh();
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    watcher: LogWatcher = None  # set by serve()
    protocol_version = "HTTP/1.1"

    # -- helpers ----------------------------------------------------------
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, obj)

    def log_message(self, fmt, *args):  # quieter logging
        if self.path != "/api/status":
            sys.stderr.write("[http] %s\n" % (fmt % args))

    # -- routes -----------------------------------------------------------
    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self._json({"ok": True, **self.watcher.snapshot(), "can_accept": False})
        elif self.path == "/favicon.ico":
            self._send(204, b"")
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        if self.path == "/api/accept":
            self._json({"ok": False, "error": "remote clicking disabled: dialog visibility cannot be verified"}, 409)
        else:
            self._json({"ok": False, "error": "not found"}, 404)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def lan_urls(port):
    urls = {f"http://localhost:{port}"}
    try:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))  # no traffic is actually sent
            urls.add(f"http://{s.getsockname()[0]}:{port}")
    except Exception:
        pass
    return sorted(urls)


def serve(watcher, host, port):
    Handler.watcher = watcher
    httpd = ThreadingHTTPServer((host, port), Handler)
    try:
        watcher.start()
        print(f"cs2afk v{VERSION} listening on port {httpd.server_port}")
        print(f"Watching: {watcher.path}")
        for url in lan_urls(httpd.server_port):
            print(f"  -> {url}")
        print("Open on your phone; Ctrl+C to stop. Remote clicking is disabled.")
        httpd.serve_forever()
    finally:
        watcher.stop()
        httpd.server_close()


def main():
    ap = argparse.ArgumentParser(description="cs2afk - CS2 match-found log alerts")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--log", type=Path, default=None,
                    help="path to CS2 console.log (default: find Steam library)")
    args = ap.parse_args()

    watcher = LogWatcher(args.log or default_log_path())
    try:
        serve(watcher, args.host, args.port)
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
