#!/usr/bin/env python3
"""cs2afk - remote "Accept Match" button for Counter-Strike 2.

A tiny zero-dependency web server that runs on your gaming PC and serves a
mobile-friendly page to any device on your local network. Tapping the button
on your phone makes the PC perform a single OS-level mouse click on CS2's
ACCEPT button, at a preselected position scaled to the current screen
resolution.

No injection, no reading of CS2 memory, no screen capture: just one
synthetic mouse click per tap (the same class of input as AutoHotkey or a
Stream Deck macro).

Usage:
    python cs2afk.py [--port 8777] [--host 0.0.0.0] [--dry-run]

Then open the printed URL on your phone (same network).
"""

import argparse
import ctypes
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "1.0.0"
DEFAULT_PORT = 8777
CONFIG_PATH = Path(__file__).resolve().with_name("config.json")

# Default normalized position of CS2's ACCEPT button (fraction of screen
# width/height). Works as a starting point on 16:9; run one calibration
# from the web page to make it exact for your setup.
DEFAULT_CONFIG = {
    "accept": {"x": 0.500, "y": 0.610},
    "port": DEFAULT_PORT,
    "enabled": True,
}


# --------------------------------------------------------------------------
# Mouse backends
# --------------------------------------------------------------------------

class WindowsMouse:
    """Real mouse control via Win32 (physical pixels, DPI-aware)."""

    def __init__(self):
        user32 = ctypes.windll.user32
        # Make sure coordinates are physical pixels so that measurement,
        # calibration and clicking all agree regardless of display scaling.
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass
        self._u = user32

    def resolution(self):
        return self._u.GetSystemMetrics(0), self._u.GetSystemMetrics(1)

    def position(self):
        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        pt = POINT()
        self._u.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def click(self, x, y):
        self._u.SetCursorPos(int(x), int(y))
        time.sleep(0.03)
        self._u.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
        time.sleep(0.03)
        self._u.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP


class DryRunMouse:
    """Fallback backend: logs instead of clicking.

    Used automatically off-Windows (dev machines) and with --dry-run.
    """

    def __init__(self, width=1920, height=1080):
        self._res = (width, height)
        self._pos = (width // 2, height // 2)
        self.clicks = []  # (x, y) history, handy for tests

    def resolution(self):
        return self._res

    def position(self):
        return self._pos

    def set_position(self, x, y):
        self._pos = (x, y)

    def click(self, x, y):
        self._pos = (int(x), int(y))
        self.clicks.append((int(x), int(y)))
        print(f"[dry-run] would click at ({int(x)}, {int(y)})")


# --------------------------------------------------------------------------
# Application state
# --------------------------------------------------------------------------

class AppState:
    def __init__(self, mouse, config_path=CONFIG_PATH, dry_run=False):
        self.mouse = mouse
        self.dry_run = dry_run
        self.config_path = Path(config_path)
        self.lock = threading.Lock()  # serialize mouse operations
        self.config = self._load_config()

    def _load_config(self):
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            on_disk = json.loads(self.config_path.read_text())
            if isinstance(on_disk, dict):
                cfg.update({k: v for k, v in on_disk.items() if k in cfg or k == "accept"})
                if isinstance(on_disk.get("accept"), dict):
                    cfg["accept"] = {
                        "x": float(on_disk["accept"]["x"]),
                        "y": float(on_disk["accept"]["y"]),
                    }
        except FileNotFoundError:
            self._save(cfg)
        except Exception as exc:
            print(f"[!] could not parse {self.config_path}: {exc}; using defaults")
        return cfg

    def _save(self, cfg=None):
        self.config_path.write_text(json.dumps(cfg or self.config, indent=2))

    @property
    def enabled(self):
        return bool(self.config.get("enabled", True))

    def set_enabled(self, value):
        self.config["enabled"] = bool(value)
        self._save()

    def accept_pixels(self):
        """Normalized accept coords -> current-resolution pixel coords."""
        w, h = self.mouse.resolution()
        return round(self.config["accept"]["x"] * w), round(self.config["accept"]["y"] * h)

    def accept_click(self):
        with self.lock:
            x, y = self.accept_pixels()
            self.mouse.click(x, y)
            return x, y

    def calibrate(self):
        """Store the current cursor position as the accept position."""
        with self.lock:
            cx, cy = self.mouse.position()
            w, h = self.mouse.resolution()
            self.config["accept"] = {"x": round(cx / w, 4), "y": round(cy / h, 4)}
            self._save()
            return self.config["accept"], (cx, cy), (w, h)


# --------------------------------------------------------------------------
# Web page (mobile-first, no external assets)
# --------------------------------------------------------------------------

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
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
  #accept { width:100%; max-width:420px; height:140px; font-size:28px; font-weight:800;
            letter-spacing:1px; color:#08130b; background:linear-gradient(180deg,#5ee08a,#37b566);
            border:none; border-radius:16px; box-shadow:0 6px 24px rgba(55,181,102,.35); }
  #accept:active { transform:scale(.97); }
  #accept:disabled { filter:grayscale(1) brightness(.6); box-shadow:none; }
  .row { display:flex; gap:12px; width:100%; max-width:420px; }
  .btn { flex:1; padding:14px; font-size:15px; font-weight:600; color:#e8eef5;
         background:#1c2632; border:1px solid #2d3c4d; border-radius:12px; }
  .btn:active { transform:scale(.97); }
  .card { width:100%; max-width:420px; background:#161e28; border:1px solid #263343;
          border-radius:12px; padding:14px 16px; font-size:13px; line-height:1.7; }
  .card b { color:#9fc7ff; }
  #toast { min-height:22px; font-size:14px; color:#5ee08a; }
  code { background:#0b0f14; padding:1px 6px; border-radius:6px; }
</style>
</head>
<body>
  <h1>CS2AFK</h1>
  <div id="pill" class="pill off">...</div>

  <button id="accept">ACCEPT MATCH</button>
  <div id="toast"></div>

  <div class="row">
    <button class="btn" id="toggle">Arm / Disarm</button>
    <button class="btn" id="calibrate">Calibrate</button>
  </div>

  <div class="card">
    <b>Calibrate once:</b> on the PC, hover the mouse exactly over CS2's
    <b>ACCEPT</b> button, then tap <b>Calibrate</b> here. The position is
    stored as a fraction of your resolution and re-scaled automatically.
  </div>

  <div class="card" id="info">loading...</div>

<script>
const $ = id => document.getElementById(id);

async function api(path) {
  const r = await fetch(path, {method: path.startsWith('/api/') && path !== '/api/status' && path !== '/api/pos' ? 'POST' : 'GET', cache: 'no-store'});
  return r.json();
}

function toast(msg, bad) {
  $('toast').textContent = msg;
  $('toast').style.color = bad ? '#ff8585' : '#5ee08a';
  setTimeout(() => { $('toast').textContent = ''; }, 4000);
}

async function refresh() {
  try {
    const s = await fetch('/api/status', {cache: 'no-store'}).then(r => r.json());
    $('pill').textContent = s.enabled ? 'ARMED' : 'DISARMED';
    $('pill').className = 'pill ' + (s.enabled ? 'on' : 'off');
    $('accept').disabled = !s.enabled;
    $('info').innerHTML =
      'Resolution: <code>' + s.resolution.join(' x ') + '</code><br>' +
      'Target: <code>' + s.accept_pixels.join(', ') + ' px</code> ' +
      '(norm ' + s.accept_normalized.x + ', ' + s.accept_normalized.y + ')' +
      (s.dry_run ? '<br><b>dry-run mode: no real clicks</b>' : '');
  } catch (e) { $('pill').textContent = 'SERVER UNREACHABLE'; }
}

$('accept').onclick = async () => {
  $('accept').disabled = true;
  try {
    const r = await api('/api/accept');
    if (r.ok) toast('Clicked at ' + r.pixel.join(', ') + (r.dry_run ? ' (dry-run)' : ''));
    else toast(r.error || 'failed', true);
  } catch (e) { toast('request failed', true); }
  refresh();
};

$('toggle').onclick = async () => { await api('/api/toggle'); refresh(); };

$('calibrate').onclick = async () => {
  const r = await api('/api/calibrate');
  if (r.ok) toast('Saved: ' + r.normalized.x + ', ' + r.normalized.y);
  else toast(r.error || 'failed', true);
  refresh();
};

refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    state: AppState = None  # set by serve()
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
        sys.stderr.write("[http] %s\n" % (fmt % args))

    # -- routes -----------------------------------------------------------
    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            s = self.state
            self._json({
                "ok": True,
                "enabled": s.enabled,
                "dry_run": s.dry_run,
                "platform": sys.platform,
                "resolution": list(s.mouse.resolution()),
                "accept_normalized": s.config["accept"],
                "accept_pixels": list(s.accept_pixels()),
            })
        elif self.path == "/api/pos":
            x, y = self.state.mouse.position()
            w, h = self.state.mouse.resolution()
            self._json({"ok": True, "cursor": [x, y], "resolution": [w, h],
                        "normalized": [round(x / w, 4), round(y / h, 4)]})
        elif self.path == "/favicon.ico":
            self._send(204, b"")
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        if self.path == "/api/accept":
            if not self.state.enabled:
                self._json({"ok": False, "error": "disarmed - enable it first"}, 409)
                return
            x, y = self.state.accept_click()
            print(f"[click] accept at ({x}, {y})")
            self._json({"ok": True, "pixel": [x, y], "dry_run": self.state.dry_run})
        elif self.path == "/api/toggle":
            self.state.set_enabled(not self.state.enabled)
            print(f"[state] enabled = {self.state.enabled}")
            self._json({"ok": True, "enabled": self.state.enabled})
        elif self.path == "/api/calibrate":
            norm, cursor, res = self.state.calibrate()
            print(f"[calibrate] cursor={cursor} res={res} -> {norm}")
            self._json({"ok": True, "normalized": norm, "cursor": list(cursor),
                        "resolution": list(res)})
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


def make_mouse(dry_run):
    if not dry_run and sys.platform == "win32":
        return WindowsMouse(), False
    if not dry_run:
        print("[!] non-Windows host detected - running in dry-run mode (no real clicks)")
    return DryRunMouse(), True


def serve(state, host, port):
    Handler.state = state
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"cs2afk v{VERSION} listening on port {port}")
    for url in lan_urls(port):
        print(f"  -> {url}")
    print("Open one of these URLs on your phone (same network). Ctrl+C to stop.")
    httpd.serve_forever()


def main():
    ap = argparse.ArgumentParser(description="cs2afk - remote CS2 accept button")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="log clicks instead of performing them")
    args = ap.parse_args()

    mouse, dry = make_mouse(args.dry_run)
    state = AppState(mouse, dry_run=dry or args.dry_run)
    port = args.port or int(state.config.get("port", DEFAULT_PORT))
    try:
        serve(state, args.host, port)
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
