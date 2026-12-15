#!/usr/bin/env python3
"""Screen matcher, click-gate and HTTP tests; no real screen capture."""

import http.client
import hashlib
import json
import ssl
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from cs2afk import Handler, MAX_SAMPLE_AGE, VisualGate, check_bundle, lan_urls, serve, show_phone_qr
from local_tls import create_server_context
from windows_capture import Target, WindowsCapture, find_button


class FakeCapture:
    dry_run = False

    def __init__(self):
        self.target = None
        self.clicks = []
        self.probes = 0
        self.error = None

    def probe(self):
        self.probes += 1
        if self.error:
            raise RuntimeError(self.error)
        return self.target

    def click(self, target):
        self.clicks.append(target)


def sample(gate):
    gate.last_sample = None
    return gate.snapshot()


def image(width, height, rectangles):
    pixels = bytearray(width * height * 4)
    for left, top, rect_width, rect_height, color in rectangles:
        row = bytes(color) * rect_width
        for y in range(top, top + rect_height):
            start = (y * width + left) * 4
            pixels[start:start + len(row)] = row
    return pixels


class MatcherTests(unittest.TestCase):
    def test_detects_centered_green_button(self):
        pixels = image(600, 500, [(210, 180, 180, 48, (81, 182, 53, 255))])
        x, y = find_button(pixels, 600, 500, 4)
        self.assertAlmostEqual(x, 300, delta=4)
        self.assertAlmostEqual(y, 204, delta=4)

    def test_detects_button_with_dark_text_gaps(self):
        pixels = image(600, 500, [
            (210, 180, 180, 48, (81, 182, 53, 255)),
            (240, 190, 25, 28, (8, 59, 18, 255)),
            (280, 190, 25, 28, (8, 59, 18, 255)),
            (320, 190, 25, 28, (8, 59, 18, 255)),
        ])
        self.assertIsNotNone(find_button(pixels, 600, 500, 4))

    def test_rejects_non_green_off_center_or_non_button_regions(self):
        cases = [
            [(210, 180, 180, 48, (81, 100, 53, 255))],
            [(0, 180, 100, 40, (81, 182, 53, 255))],
            [(250, 150, 100, 100, (81, 182, 53, 255))],
            [],
        ]
        for rectangles in cases:
            with self.subTest(rectangles=rectangles):
                self.assertIsNone(find_button(image(600, 500, rectangles), 600, 500, 4))


class GateTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeCapture()
        self.gate = VisualGate(self.backend)
        self.target = Target(123, 960, 450)

    def ready(self):
        self.backend.target = self.target
        self.assertFalse(sample(self.gate)["can_accept"])
        state = sample(self.gate)
        self.assertTrue(state["can_accept"])
        return state["event_id"]

    def test_requires_two_stable_observations_and_only_one_click(self):
        event = self.ready()
        self.assertFalse(self.gate.accept(event))
        self.assertEqual(self.backend.clicks, [self.target])
        self.assertFalse(sample(self.gate)["can_accept"])
        with self.assertRaises(ValueError):
            self.gate.accept(event)
        self.assertEqual(self.backend.clicks, [self.target])

    def test_click_rechecks_target_and_foreground(self):
        event = self.ready()
        self.backend.target = None
        with self.assertRaises(ValueError):
            self.gate.accept(event)
        self.assertEqual(self.backend.clicks, [])

    def test_moved_target_expired_event_and_stale_sample_rejected(self):
        event = self.ready()
        with self.assertRaises(ValueError):
            self.gate.accept(event + 1)
        self.gate.last_sample -= MAX_SAMPLE_AGE + 1
        with self.assertRaises(ValueError):
            self.gate.accept(event)
        self.gate.last_sample = None
        sample(self.gate)
        self.backend.target = Target(123, 1040, 450)
        with self.assertRaises(ValueError):
            self.gate.accept(event)
        self.assertEqual(self.backend.clicks, [])

    def test_disappearance_rearms_for_a_new_button(self):
        event = self.ready()
        self.gate.accept(event)
        self.backend.target = None
        sample(self.gate)
        sample(self.gate)
        self.backend.target = self.target
        self.assertFalse(sample(self.gate)["can_accept"])
        state = sample(self.gate)
        self.assertTrue(state["can_accept"])
        self.assertGreater(state["event_id"], event)

    def test_capture_error_is_reported_and_blocks_click(self):
        event = self.ready()
        self.backend.error = "capture failed"
        state = sample(self.gate)
        self.assertEqual(state["error"], "capture failed")
        self.assertFalse(state["can_accept"])
        with self.assertRaises(ValueError):
            self.gate.accept(event)


class WindowsInputTests(unittest.TestCase):
    class FakeUser:
        def __init__(self):
            self.foreground = 123
            self.point_window = 123
            self.sent = []

        def GetForegroundWindow(self):
            return self.foreground

        def WindowFromPoint(self, point):
            return self.point_window

        def GetAncestor(self, window, kind):
            return window

        def SetCursorPos(self, x, y):
            return 1

        def SendInput(self, count, inputs, size):
            self.sent.append(count)
            return count

    def setUp(self):
        self.capture = WindowsCapture.__new__(WindowsCapture)
        self.capture.user = self.FakeUser()
        self.capture.dry_run = False
        self.target = Target(123, 960, 450)

    def test_sends_click_only_on_foreground_game(self):
        self.capture.click(self.target)
        self.assertEqual(self.capture.user.sent, [2])

    def test_rejects_lost_focus_or_covering_window(self):
        self.capture.user.foreground = 456
        with self.assertRaises(RuntimeError):
            self.capture.click(self.target)
        self.capture.user.foreground = 123
        self.capture.user.point_window = 456
        with self.assertRaises(RuntimeError):
            self.capture.click(self.target)
        self.assertEqual(self.capture.user.sent, [])

    def test_dry_run_never_sends_input(self):
        self.capture.dry_run = True
        self.capture.click(self.target)
        self.assertEqual(self.capture.user.sent, [])


class PhoneLinkTests(unittest.TestCase):
    def test_wildcard_uses_detected_lan_address_and_full_key(self):
        with patch("cs2afk.socket.socket") as socket_factory:
            sock = socket_factory.return_value.__enter__.return_value
            sock.getsockname.return_value = ("192.168.1.23", 12345)
            urls, phone_url = lan_urls(8777, "key-123")
        self.assertEqual(phone_url, "https://192.168.1.23:8777/#key-123")
        self.assertEqual(urls, ["https://localhost:8777/#key-123", phone_url])

    def test_explicit_and_loopback_bind_addresses(self):
        urls, phone_url = lan_urls(8777, "key", "192.168.1.24")
        self.assertEqual(urls, ["https://192.168.1.24:8777/#key"])
        self.assertEqual(phone_url, urls[0])
        urls, phone_url = lan_urls(8777, "key", "127.0.0.1")
        self.assertEqual(urls, ["https://localhost:8777/#key"])
        self.assertIsNone(phone_url)

    def test_no_lan_route_keeps_local_link(self):
        with patch("cs2afk.socket.socket", side_effect=OSError("no route")):
            urls, phone_url = lan_urls(8777, "key")
        self.assertEqual(urls, ["https://localhost:8777/#key"])
        self.assertIsNone(phone_url)

    def test_qr_window_encodes_complete_url(self):
        url = "https://192.168.1.23:8777/#key-123"
        pystray = MagicMock()
        tray = pystray.Icon.return_value
        tray.run_detached.side_effect = lambda setup: setup(tray)
        with patch("qrcode.QRCode") as qr_class, patch("tkinter.Tk") as root_class, \
             patch("tkinter.Canvas") as canvas_class, patch("tkinter.Label"), \
             patch.dict(sys.modules, {"pystray": pystray, "PIL": MagicMock()}), \
             patch("cs2afk.sys.platform", "win32"):
            qr = qr_class.return_value
            qr.get_matrix.return_value = [[True, False], [False, True]]
            show_phone_qr(url, "fingerprint")
        qr.add_data.assert_called_once_with(url)
        qr.make.assert_called_once_with(fit=True)
        self.assertEqual(canvas_class.return_value.create_rectangle.call_count, 2)
        root_class.return_value.destroy.assert_called_once()
        tray.stop.assert_called_once()

    def test_windows_tray_hides_restores_and_quits(self):
        items = {}
        tray = MagicMock()
        pystray = MagicMock()
        pystray.Icon.return_value = tray
        pystray.MenuItem.side_effect = lambda name, callback, **kwargs: items.setdefault(
            name, (callback, kwargs))
        tray.run_detached.side_effect = lambda setup: setup(tray)
        pil = MagicMock()
        user32 = MagicMock()
        kernel32 = MagicMock()

        with patch.dict(sys.modules, {"pystray": pystray, "PIL": pil}), \
             patch("cs2afk.sys.platform", "win32"), \
             patch("ctypes.windll", SimpleNamespace(user32=user32, kernel32=kernel32), create=True), \
             patch("tkinter.Tk") as root_class, patch("tkinter.Canvas"), patch("tkinter.Label"):
            root = root_class.return_value
            root.after_idle.side_effect = lambda callback: callback()

            def mainloop():
                root.protocol.call_args[0][1]()
                root.withdraw.assert_called_once()
                items["Show"][0]()
                root.after.call_args[0][1]()
                root.deiconify.assert_called_once()
                root.state.return_value = "iconic"
                root.bind.call_args[0][1](SimpleNamespace(widget=root))
                self.assertEqual(root.withdraw.call_count, 2)
                items["Quit"][0]()
                root.after.call_args[0][1]()

            root.mainloop.side_effect = mainloop
            self.assertTrue(show_phone_qr("https://example/#key", "fingerprint", True))

        self.assertTrue(items["Show"][1]["default"])
        user32.ShowWindow.assert_called_once_with(kernel32.GetConsoleWindow.return_value, 0)
        root.quit.assert_called_once()
        tray.stop.assert_called_once()
        root.destroy.assert_called_once()

    def test_tray_failure_keeps_console_and_close_falls_back(self):
        pystray = MagicMock()
        tray = pystray.Icon.return_value
        tray.run_detached.side_effect = lambda setup: setup(tray)
        type(tray).visible = property(lambda self: False, lambda self, value: (
            _ for _ in ()).throw(RuntimeError("tray failed")))
        with patch.dict(sys.modules, {"pystray": pystray, "PIL": MagicMock()}), \
             patch("cs2afk.sys.platform", "win32"), patch("tkinter.Tk") as root_class, \
             patch("tkinter.Canvas"), patch("tkinter.Label"):
            root = root_class.return_value
            root.mainloop.side_effect = lambda: root.protocol.call_args[0][1]()
            self.assertFalse(show_phone_qr("https://example/#key", "fingerprint", True))
        root.quit.assert_called_once()
        tray.stop.assert_called_once()

    def test_tray_is_stopped_when_setup_finishes_after_window_closes(self):
        for fail_setup in (False, True):
            with self.subTest(fail_setup=fail_setup):
                pystray = MagicMock()
                tray = pystray.Icon.return_value
                if fail_setup:
                    type(tray).visible = property(lambda self: False, lambda self, value: (
                        _ for _ in ()).throw(RuntimeError("tray failed")))
                with patch.dict(sys.modules, {"pystray": pystray, "PIL": MagicMock()}), \
                     patch("cs2afk.sys.platform", "win32"), patch("tkinter.Tk") as root_class, \
                     patch("tkinter.Canvas"), patch("tkinter.Label"):
                    self.assertFalse(show_phone_qr("https://example/#key", "fingerprint", True))
                    root_class.return_value.destroy.assert_called_once()
                    tray.stop.assert_not_called()
                    tray.run_detached.call_args[0][0](tray)
                tray.stop.assert_called_once()

    def test_tray_quit_stops_server(self):
        with patch("cs2afk.ThreadingHTTPServer") as server_class, \
             patch("cs2afk.threading.Thread") as thread_class, \
             patch("cs2afk.lan_urls", return_value=(["https://example"], "https://example")), \
             patch("cs2afk.create_server_context", return_value=(MagicMock(), None, "fingerprint")), \
             patch("cs2afk.show_phone_qr", return_value=True):
            server = server_class.return_value
            server.server_address = ("0.0.0.0", 8777)
            serve(VisualGate(FakeCapture()), "0.0.0.0", 8777)
        server.shutdown.assert_called_once()
        server.server_close.assert_called_once()
        thread_class.return_value.join.assert_called_once()


class BundleTests(unittest.TestCase):
    def test_bundle_check_exercises_components_and_propagates_failures(self):
        pystray = MagicMock()
        pil = MagicMock()
        with patch.dict(sys.modules, {"pystray": pystray, "PIL": pil}), \
             patch("cs2afk.create_server_context") as create_context:
            check_bundle()
            create_context.assert_called_once_with(["https://127.0.0.1/"])
            pil.Image.new.assert_called_once_with("RGB", (4, 4))
            create_context.side_effect = RuntimeError("TLS unavailable")
            with self.assertRaisesRegex(RuntimeError, "TLS unavailable"):
                check_bundle()


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeCapture()
        self.gate = VisualGate(self.backend)
        Handler.gate = self.gate
        Handler.key = "test-key"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, method, path, key=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers = {"X-CS2AFK-Key": key} if key else {}
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_unauthorized_requests_cannot_probe_or_click(self):
        self.assertEqual(self.request("GET", "/api/status")[0], 401)
        self.assertEqual(self.request("POST", "/api/accept", body='{"event_id":1}')[0], 401)
        self.assertEqual(self.backend.probes, 0)
        self.assertEqual(self.backend.clicks, [])

    def test_page_and_authorized_click(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"ACCEPT MATCH", page)
        self.backend.target = Target(123, 960, 450)
        self.assertFalse(sample(self.gate)["can_accept"])
        event = sample(self.gate)["event_id"]
        status, body = self.request("POST", "/api/accept", "test-key",
                                    json.dumps({"event_id": event}))
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(self.backend.clicks, [self.backend.target])
        self.assertEqual(self.request("POST", "/api/accept", "test-key",
                                      json.dumps({"event_id": event}))[0], 409)

    def test_click_without_ready_state_and_invalid_body_are_rejected(self):
        self.assertEqual(self.request("POST", "/api/accept", "test-key", "{}")[0], 400)
        self.assertEqual(self.request("POST", "/api/accept", "test-key",
                                      '{"event_id":1}')[0], 409)
        self.assertEqual(self.backend.clicks, [])


class TLSTests(unittest.TestCase):
    def setUp(self):
        Handler.gate = VisualGate(FakeCapture())
        Handler.key = "test-key"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context, certificate, self.fingerprint = create_server_context(
            ["https://localhost:8777/#test-key", "https://127.0.0.1:8777/#test-key"]
        )
        self.certificate = certificate
        self.client_context = ssl.create_default_context(cadata=certificate.decode())
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def test_https_requires_key_and_accepts_authenticated_request(self):
        for key, expected in ((None, 401), ("test-key", 200)):
            with self.subTest(key=key):
                conn = http.client.HTTPSConnection(
                    "127.0.0.1", self.server.server_port, context=self.client_context, timeout=3
                )
                try:
                    headers = {"X-CS2AFK-Key": key} if key else {}
                    conn.request("GET", "/api/status", headers=headers)
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected)
                    response.read()
                finally:
                    conn.close()
        digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(self.certificate.decode())).hexdigest()
        self.assertEqual(self.fingerprint.replace(":", "").lower(), digest)

    def test_https_accept_remains_guarded_by_pairing_key(self):
        conn = http.client.HTTPSConnection(
            "127.0.0.1", self.server.server_port, context=self.client_context, timeout=3
        )
        try:
            conn.request("POST", "/api/accept", '{"event_id":1}')
            response = conn.getresponse()
            self.assertEqual(response.status, 401)
            response.read()
        finally:
            conn.close()
        conn = http.client.HTTPSConnection(
            "127.0.0.1", self.server.server_port, context=self.client_context, timeout=3
        )
        try:
            conn.request("POST", "/api/accept", '{"event_id":1}',
                         headers={"X-CS2AFK-Key": "test-key"})
            response = conn.getresponse()
            self.assertEqual(response.status, 409)
            response.read()
        finally:
            conn.close()

    def test_new_context_uses_a_new_certificate(self):
        _, certificate, fingerprint = create_server_context(["https://127.0.0.1:8777/"])
        self.assertNotEqual(certificate, self.certificate)
        self.assertNotEqual(fingerprint, self.fingerprint)

    def test_default_trust_rejects_self_signed_certificate(self):
        conn = http.client.HTTPSConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            with self.assertRaises(ssl.SSLCertVerificationError):
                conn.request("GET", "/")
        finally:
            conn.close()

    def test_plain_http_is_not_accepted(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            with self.assertRaises((ConnectionError, OSError, http.client.RemoteDisconnected)):
                conn.request("GET", "/")
                conn.getresponse()
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
