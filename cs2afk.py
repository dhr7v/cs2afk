#!/usr/bin/env python3
"""Local phone control for a CS2 match-ready button."""

import argparse
import ipaddress
import json
import queue
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from local_tls import create_server_context
from windows_capture import WindowsCapture

VERSION = "2.0.0"
DEFAULT_PORT = 8777
MIN_SAMPLE_INTERVAL = 0.75
MAX_SAMPLE_AGE = 2.5


class UnavailableCapture:
    dry_run = False

    def probe(self):
        raise RuntimeError("Screen detection requires Windows.")

    def click(self, target):
        raise RuntimeError("Screen detection requires Windows.")


def same_target(a, b):
    return (a is not None and b is not None and a.window == b.window
            and abs(a.x - b.x) <= 20 and abs(a.y - b.y) <= 20)


class VisualGate:
    """Require two stable observations and recheck before each single click."""

    def __init__(self, backend):
        self.backend = backend
        self.lock = threading.Lock()
        self.monitor_id = secrets.token_hex(8)
        self.event_id = 0
        self.last_sample = None
        self.target = None
        self.confirmations = 0
        self.absent_samples = 0
        self.ready = False
        self.consumed = False
        self.error = None

    def _sample(self, force=False):
        now = time.monotonic()
        if not force and self.last_sample is not None and now - self.last_sample < MIN_SAMPLE_INTERVAL:
            return
        self.last_sample = now
        try:
            target = self.backend.probe()
        except (OSError, RuntimeError) as exc:
            self.error = str(exc)
            self.target = None
            self.confirmations = 0
            self.ready = False
            self.absent_samples = 0
            return
        self.error = None
        if target is None:
            self.target = None
            self.confirmations = 0
            self.ready = False
            self.absent_samples += 1
            if self.absent_samples >= 2:
                self.consumed = False
            return
        self.absent_samples = 0
        if self.consumed:
            self.target = target
            self.ready = False
            return
        if same_target(self.target, target):
            self.confirmations += 1
        else:
            self.confirmations = 1
            self.ready = False
        self.target = target
        if self.confirmations >= 2 and not self.ready:
            self.event_id += 1
            self.ready = True

    def snapshot(self):
        with self.lock:
            self._sample()
            return {
                "monitor": "error" if self.error else "watching",
                "error": self.error,
                "monitor_id": self.monitor_id,
                "event_id": self.event_id,
                "can_accept": self.ready,
                "dry_run": self.backend.dry_run,
            }

    def accept(self, event_id):
        with self.lock:
            if (not self.ready or self.event_id != event_id or self.last_sample is None
                    or time.monotonic() - self.last_sample > MAX_SAMPLE_AGE):
                raise ValueError("The detected button is no longer available.")
            previous = self.target
            self._sample(force=True)
            if self.error:
                raise RuntimeError(self.error)
            if not self.ready or not same_target(previous, self.target) or self.event_id != event_id:
                raise ValueError("The button could not be verified again.")
            self.consumed = True
            self.ready = False
            try:
                self.backend.click(self.target)
            except (OSError, RuntimeError):
                self.target = None
                self.confirmations = 0
                raise
            return self.backend.dry_run


PAGE = """<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cs2afk</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; touch-action: manipulation; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,sans-serif;
         background:#10151c; color:#e8eef5; min-height:100vh; display:flex;
         flex-direction:column; align-items:center; padding:24px 16px; gap:20px; }
  h1 { font-size:20px; letter-spacing:2px; margin:8px 0 0; }
  .pill { padding:6px 14px; border-radius:999px; font-size:13px; font-weight:600; }
  .on { background:#173b22; color:#5ee08a; border:1px solid #2c7a47; }
  .off { background:#3b1d1d; color:#ff8585; border:1px solid #7a2c2c; }
  #alert, .card, .row { width:100%; max-width:420px; }
  #alert { padding:24px 20px; font-size:20px; text-align:center; font-weight:700;
           border-radius:16px; background:#1c2632; border:1px solid #2d3c4d; }
  #alert.found { background:#795600; border-color:#ffcf56; color:#fff5d5; }
  button { border-radius:12px; cursor:pointer; font-weight:700; }
  #accept { width:100%; max-width:420px; padding:32px 12px; font-size:24px;
            color:#08130b; background:#5ee08a; border:0; }
  #accept:disabled { filter:grayscale(1) brightness(.6); }
  .btn { width:100%; padding:14px; font-size:15px; color:#e8eef5;
         background:#1c2632; border:1px solid #2d3c4d; }
  .card { background:#161e28; border:1px solid #263343; border-radius:12px;
          padding:14px 16px; font-size:13px; line-height:1.6; }
</style></head>
<body>
<h1>CS2AFK</h1>
<div id="pill" class="pill off">CONNECTING</div>
<div id="alert" role="status" aria-live="polite">Connecting...</div>
<button id="accept" disabled>ACCEPT MATCH</button>
<div class="row"><button class="btn" id="sound">Enable alerts and keep screen on</button></div>
<div class="card">Keep this page open, your phone awake and CS2 in the foreground.
The app samples part of the screen locally; images are not sent or saved.
Detection is approximate and a click does not confirm acceptance.</div>
<div class="card" id="info"></div>
<script>
const $ = id => document.getElementById(id);
let key = location.hash.slice(1);
if (key) {
  sessionStorage.setItem('cs2afk-key', key);
  history.replaceState(null, '', location.pathname);
} else {
  key = sessionStorage.getItem('cs2afk-key') || '';
}
let audio;
let seenEvent = '';
let currentEvent = null;
let posting = false;
let hasAccepted = false;
let dryRunResult = false;
let message = '';
let alertTimer = null;
let dismissedEvent = '';
let wakeLock = null;
let wakeRequested = false;
let wakePending = false;

function beep() {
  if (!audio || audio.state !== 'running') return;
  const osc = audio.createOscillator(), gain = audio.createGain();
  osc.frequency.value = 880;
  gain.gain.value = 0.15;
  osc.connect(gain).connect(audio.destination);
  osc.start();
  osc.stop(audio.currentTime + 0.5);
}
function stopAlert() {
  if (alertTimer !== null) clearInterval(alertTimer);
  alertTimer = null;
}
function notify(title, body) {
  try {
    if ('Notification' in window && Notification.permission === 'granted')
      new Notification(title, {body});
  } catch (e) { /* Notifications are not supported in every browser. */ }
}
async function keepAwake() {
  if (!wakeRequested || wakePending || document.visibilityState !== 'visible' ||
      !('wakeLock' in navigator) || (wakeLock && !wakeLock.released)) return;
  wakePending = true;
  try { wakeLock = await navigator.wakeLock.request('screen'); }
  catch (e) { /* Wake lock is best effort. */ }
  finally { wakePending = false; }
}
document.addEventListener('visibilitychange', keepAwake);
$('sound').onclick = async () => {
  wakeRequested = true;
  keepAwake();
  if ('Notification' in window && Notification.permission === 'default') {
    try { Notification.requestPermission().catch(() => {}); } catch (e) {}
  }
  try {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) throw new Error('Audio is not supported');
    audio = audio || new Audio();
    await audio.resume();
    if (audio.state !== 'running') throw new Error('Audio is blocked');
    $('sound').textContent = 'Alerts enabled';
    beep();
  } catch (e) { $('info').textContent = 'Could not enable sound: ' + e.message; }
};

async function request(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 3000);
  try {
    const response = await fetch(path, {...options, cache:'no-store',
      headers:{'X-CS2AFK-Key':key, ...(options.headers || {})}, signal:controller.signal});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Request failed');
    return result;
  } finally { clearTimeout(timer); }
}

$('accept').onclick = async () => {
  if (posting || currentEvent === null) return;
  dismissedEvent = seenEvent;
  stopAlert();
  posting = true;
  $('accept').disabled = true;
  try {
    const result = await request('/api/accept', {method:'POST',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify({event_id:currentEvent})});
    hasAccepted = true;
    dryRunResult = result.dry_run;
    message = result.dry_run
      ? 'Dry run: no click sent.' : 'Click sent. CS2 acceptance is not confirmed.';
    $('info').textContent = message;
    notify('Accept match', message);
  } catch (e) { message = e.message; $('info').textContent = message; }
  finally { posting = false; }
};

async function refresh() {
  try {
    const s = await request('/api/status');
    $('pill').textContent = s.monitor === 'watching' ? 'MONITORING' : 'MONITOR ERROR';
    $('pill').className = 'pill ' + (s.monitor === 'watching' ? 'on' : 'off');
    const eventKey = s.monitor_id + ':' + s.event_id;
    if (s.can_accept && eventKey !== seenEvent) {
      seenEvent = eventKey;
      hasAccepted = false;
      message = '';
      stopAlert();
      notify('Possible match found!', 'Open CS2AFK and tap ACCEPT MATCH.');
      if (navigator.vibrate) navigator.vibrate([300, 150, 300]);
    }
    if (s.can_accept && eventKey !== dismissedEvent && alertTimer === null) {
      beep();
      alertTimer = setInterval(beep, 1000);
    } else if (!s.can_accept) stopAlert();
    currentEvent = s.can_accept ? s.event_id : null;
    $('accept').disabled = !s.can_accept || posting;
    $('alert').className = s.can_accept ? 'found' : '';
    $('alert').textContent = s.error ? 'Screen monitor unavailable' :
      s.can_accept ? 'Possible match found!' :
      (hasAccepted ? (dryRunResult ? 'Dry run complete' : 'Click sent — check CS2') :
      'Waiting for an Accept button');
    if (s.error) $('info').textContent = s.error;
    else if (!posting) $('info').textContent = message || (s.dry_run
      ? 'Dry run: no clicks will be sent.' : 'CS2 must be visible and in the foreground.');
  } catch (e) {
    stopAlert();
    currentEvent = null;
    $('accept').disabled = true;
    $('pill').textContent = 'DISCONNECTED';
    $('pill').className = 'pill off';
    $('alert').className = '';
    $('alert').textContent = 'Cannot monitor';
    $('info').textContent = e.message;
  }
  setTimeout(refresh, 1000);
}
refresh();
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    gate = None
    key = None
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        if self.path != "/api/status":
            sys.stderr.write("[http] %s\n" % (fmt % args))

    def _authorized(self):
        supplied = self.headers.get("X-CS2AFK-Key", "")
        try:
            return bool(self.key and secrets.compare_digest(supplied, self.key))
        except TypeError:
            return False

    def do_GET(self):
        if self.path == "/":
            self._send(200, PAGE.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            if not self._authorized():
                self._send(401, {"error": "Open the URL printed on the PC."})
                return
            self._send(200, {"ok": True, **self.gate.snapshot()})
        elif self.path == "/favicon.ico":
            self._send(204, b"")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        self.close_connection = True
        if self.path != "/api/accept":
            self._send(404, {"error": "not found"})
            return
        if not self._authorized():
            self._send(401, {"error": "Open the URL printed on the PC."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 128:
                raise ValueError("Invalid request length.")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict) or type(request.get("event_id")) is not int:
                raise ValueError("Invalid event ID.")
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, {"error": "Invalid request."})
            return
        try:
            dry_run = self.gate.accept(request["event_id"])
        except ValueError as exc:
            self._send(409, {"error": str(exc)})
            return
        except (OSError, RuntimeError) as exc:
            self._send(503, {"error": str(exc)})
            return
        self._send(200, {"ok": True, "dry_run": dry_run})


def lan_urls(port, key, host="0.0.0.0"):
    """Return reachable local links and a phone URL, if one is available."""
    address = ipaddress.ip_address(host)
    urls = []
    if address.is_unspecified or address.is_loopback:
        urls.append(f"https://localhost:{port}/#{key}")
    if address.is_unspecified:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(("192.0.2.1", 80))
                address = ipaddress.ip_address(sock.getsockname()[0])
        except OSError as exc:
            print(f"[!] Could not determine LAN address: {exc}", file=sys.stderr)
            return urls, None
    phone_url = None
    if not address.is_loopback and not address.is_unspecified:
        phone_url = f"https://{address}:{port}/#{key}"
        urls.append(phone_url)
    return urls, phone_url


def show_phone_qr(url, fingerprint, hide_console=False):
    """Display the QR code. Return True when the user quits from the tray."""
    import tkinter as tk

    import qrcode

    qr = qrcode.QRCode(border=4)
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    scale = 6
    try:
        root = tk.Tk()
        root.title("cs2afk - phone link")
        tray = None
        tray_ready = False
        tray_pending = False
        hide_pending = False
        quitting = False
        events = queue.Queue()
        tray_lock = threading.Lock()
        tray_setup_finished = False
        tray_shutting_down = False

        def close_window():
            nonlocal hide_pending
            if tray_ready:
                root.withdraw()
            elif tray_pending:
                hide_pending = True
            else:
                root.quit()

        def minimized(event):
            if event.widget is root and tray_ready:
                root.after_idle(lambda: root.withdraw() if root.state() == "iconic" else None)

        root.protocol("WM_DELETE_WINDOW", close_window)
        try:
            tk.Label(root, text="Scan with your phone on the same Wi-Fi").pack(padx=16, pady=10)
            canvas = tk.Canvas(root, width=len(matrix) * scale, height=len(matrix) * scale,
                               background="white", highlightthickness=0)
            canvas.pack(padx=16)
            for y, row in enumerate(matrix):
                for x, dark in enumerate(row):
                    if dark:
                        canvas.create_rectangle(x * scale, y * scale, (x + 1) * scale,
                                                (y + 1) * scale, fill="black", outline="")
            tk.Label(root, text=url, wraplength=420).pack(padx=16, pady=10)
            tk.Label(root, text="Certificate SHA-256 (verify on your phone):").pack(padx=16)
            tk.Label(root, text=fingerprint, wraplength=420).pack(padx=16, pady=(0, 10))
            if sys.platform == "win32":
                tk.Label(root, text="Minimize or close to keep running in the system tray.\n"
                         "Click the tray icon to show this window; right-click to quit.").pack(
                             padx=16, pady=(0, 10))
                try:
                    import pystray
                    from PIL import Image, ImageDraw

                    image = Image.new("RGB", (64, 64), "#10151c")
                    draw = ImageDraw.Draw(image)
                    draw.rectangle((8, 8, 55, 55), outline="#5ee08a", width=4)
                    draw.text((15, 23), "CS2", fill="#5ee08a")
                    tray = pystray.Icon(
                        "cs2afk", image, "cs2afk",
                        pystray.Menu(
                            pystray.MenuItem("Show", lambda: events.put("show"), default=True),
                            pystray.MenuItem("Quit", lambda: events.put("quit")),
                        ),
                    )

                    def setup(icon):
                        nonlocal tray_setup_finished
                        try:
                            icon.visible = True
                            events.put("ready")
                        except Exception as exc:
                            events.put(("error", str(exc)))
                        finally:
                            with tray_lock:
                                tray_setup_finished = True
                                stop_tray = tray_shutting_down
                            if stop_tray:
                                icon.stop()

                    tray.run_detached(setup)
                    tray_pending = True
                    root.bind("<Unmap>", minimized)
                except (ImportError, OSError, RuntimeError) as exc:
                    print(f"[!] System tray unavailable: {exc}. Use Ctrl+C to stop.",
                          file=sys.stderr)
            else:
                tk.Label(root, text="Close this window and return focus to CS2.").pack(
                    padx=16, pady=(0, 10))
            # Keep Python responsive to Ctrl+C while Tk's event loop is active.
            def tick():
                nonlocal tray_ready, tray_pending, quitting
                while True:
                    try:
                        event = events.get_nowait()
                    except queue.Empty:
                        break
                    if event == "ready":
                        tray_ready = True
                        tray_pending = False
                        if hide_pending:
                            root.withdraw()
                        if hide_console:
                            import ctypes
                            from ctypes import wintypes

                            ctypes.windll.kernel32.GetConsoleWindow.restype = wintypes.HWND
                            ctypes.windll.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
                            ctypes.windll.user32.ShowWindow(
                                ctypes.windll.kernel32.GetConsoleWindow(), 0)
                    elif event == "show":
                        root.deiconify()
                        root.lift()
                        root.focus_force()
                    elif event == "quit":
                        quitting = True
                        root.quit()
                        return
                    elif isinstance(event, tuple) and event[0] == "error":
                        tray_pending = False
                        print(f"[!] System tray unavailable: {event[1]}. Use Ctrl+C to stop.",
                              file=sys.stderr)
                root.after(200, tick)

            tick()
            root.mainloop()
            return quitting
        finally:
            if tray is not None:
                with tray_lock:
                    tray_shutting_down = True
                    stop_tray = tray_setup_finished
                if stop_tray:
                    tray.stop()
            root.destroy()
    except tk.TclError as exc:
        raise RuntimeError(str(exc)) from exc


def serve(gate, host, port, hide_console=False):
    Handler.gate = gate
    Handler.key = secrets.token_urlsafe(16)
    httpd = ThreadingHTTPServer((host, port), Handler)
    try:
        print(f"cs2afk v{VERSION} listening on port {httpd.server_port}")
        urls, phone_url = lan_urls(httpd.server_port, Handler.key, httpd.server_address[0])
        context, _, fingerprint = create_server_context(urls)
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        for url in urls:
            print(f"  -> {url}")
        print(f"Certificate SHA-256: {fingerprint}")
        print("Self-signed certificate: verify the fingerprint on your phone before connecting.")
        if not phone_url:
            print("[!] No phone-accessible address found; check the network and --host.", file=sys.stderr)
        print("Scan the QR code or open the full URL on your phone. Ctrl+C to stop.", flush=True)
        server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        server_thread.start()
        try:
            if phone_url:
                try:
                    if show_phone_qr(phone_url, fingerprint, hide_console):
                        return
                except (ImportError, RuntimeError) as exc:
                    print(f"[!] QR window unavailable: {exc}. Use the printed URL.", file=sys.stderr)
            server_thread.join()
        finally:
            httpd.shutdown()
            server_thread.join()
    finally:
        httpd.server_close()


def check_bundle():
    """Exercise the runtime components needed by the Windows executable."""
    import tkinter

    import pystray
    import qrcode
    from PIL import Image, ImageDraw

    tkinter.Tcl().eval("info patchlevel")
    qr = qrcode.QRCode()
    qr.add_data("cs2afk")
    qr.make(fit=True)
    if not qr.get_matrix() or not pystray.Icon:
        raise RuntimeError("Bundled QR code or tray support is unavailable.")
    image = Image.new("RGB", (4, 4))
    ImageDraw.Draw(image).rectangle((0, 0, 3, 3))
    create_server_context(["https://127.0.0.1/"])
    print("Bundled runtime check passed.")


def main():
    parser = argparse.ArgumentParser(description="CS2 local phone match-accept button")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--dry-run", action="store_true", help="detect without clicking")
    parser.add_argument("--hide-console", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--check-bundle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.check_bundle:
        check_bundle()
        return
    backend = WindowsCapture(args.dry_run) if sys.platform == "win32" else UnavailableCapture()
    try:
        serve(VisualGate(backend), args.host, args.port, args.hide_console)
    except KeyboardInterrupt:
        print("\nbye")
    except ImportError as exc:
        print(f"Missing dependency: {exc}. Run python -m pip install -r requirements.txt",
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
