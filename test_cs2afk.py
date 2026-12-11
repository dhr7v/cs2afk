#!/usr/bin/env python3
"""Tests for cs2afk: endpoint behavior and resolution-scaling math.

Run:  python test_cs2afk.py
Works on any OS - uses the DryRunMouse backend, no real clicks.
"""

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from cs2afk import AppState, DryRunMouse, Handler


class ServerFixture(unittest.TestCase):
    """Spin up a real HTTP server on an ephemeral port with a fake mouse."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cfg = Path(cls.tmp.name) / "config.json"
        # Fake 2560x1440 screen; accept at the default 0.5 / 0.61.
        cls.mouse = DryRunMouse(2560, 1440)
        cls.state = AppState(cls.mouse, config_path=cfg, dry_run=True)
        cls.state.config["port"] = 0
        Handler.state = cls.state
        from http.server import ThreadingHTTPServer
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.thread.join()
        cls.tmp.cleanup()

    def request(self, method, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, body

    def get_json(self, path, method="GET"):
        status, body = self.request(method, path)
        return status, json.loads(body)

    def setUp(self):
        self.state.set_enabled(True)
        self.state.config["accept"] = {"x": 0.5, "y": 0.61}
        self.mouse.clicks.clear()
        self.mouse._res = (2560, 1440)


class TestEndpoints(ServerFixture):

    def test_page_served(self):
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"ACCEPT MATCH", body)

    def test_status_reports_resolution_and_target(self):
        status, s = self.get_json("/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(s["enabled"])
        self.assertEqual(s["resolution"], [2560, 1440])
        # 0.5*2560 = 1280, 0.61*1440 = 878.4 -> 878
        self.assertEqual(s["accept_pixels"], [1280, 878])
        self.assertEqual(s["accept_normalized"], {"x": 0.5, "y": 0.61})

    def test_accept_clicks_at_scaled_pixels(self):
        status, r = self.get_json("/api/accept", "POST")
        self.assertEqual(status, 200)
        self.assertTrue(r["ok"])
        self.assertEqual(r["pixel"], [1280, 878])
        self.assertEqual(self.mouse.clicks, [(1280, 878)])

    def test_accept_scales_to_current_resolution(self):
        # Simulate the user switching to a 1920x1080 display.
        self.mouse._res = (1920, 1080)
        try:
            status, r = self.get_json("/api/accept", "POST")
            self.assertEqual(status, 200)
            self.assertEqual(r["pixel"], [960, 659])  # 0.5*1920, 0.61*1080=658.8->659
            self.assertEqual(self.mouse.clicks, [(960, 659)])
        finally:
            self.mouse._res = (2560, 1440)

    def test_accept_blocked_when_disarmed(self):
        self.state.set_enabled(False)
        status, r = self.get_json("/api/accept", "POST")
        self.assertEqual(status, 409)
        self.assertFalse(r["ok"])
        self.assertEqual(self.mouse.clicks, [])

    def test_toggle_flips_and_persists(self):
        status, r = self.get_json("/api/toggle", "POST")
        self.assertEqual(status, 200)
        self.assertFalse(r["enabled"])
        # persisted to config.json
        on_disk = json.loads(self.state.config_path.read_text())
        self.assertFalse(on_disk["enabled"])
        status, r = self.get_json("/api/toggle", "POST")
        self.assertTrue(r["enabled"])

    def test_calibrate_stores_normalized_coords(self):
        self.mouse.set_position(640, 720)  # on a 2560x1440 fake screen
        status, r = self.get_json("/api/calibrate", "POST")
        self.assertEqual(status, 200)
        self.assertEqual(r["normalized"], {"x": 0.25, "y": 0.5})
        self.assertEqual(r["cursor"], [640, 720])
        # subsequent accept uses the calibrated point
        self.get_json("/api/accept", "POST")
        self.assertEqual(self.mouse.clicks, [(640, 720)])

    def test_pos_endpoint(self):
        self.mouse.set_position(100, 200)
        status, r = self.get_json("/api/pos")
        self.assertEqual(status, 200)
        self.assertEqual(r["cursor"], [100, 200])
        self.assertEqual(r["normalized"], [round(100 / 2560, 4), round(200 / 1440, 4)])

    def test_unknown_route_404(self):
        status, _ = self.get_json("/nope")
        self.assertEqual(status, 404)


class TestConfigLoad(unittest.TestCase):
    def test_default_config_created_on_first_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            state = AppState(DryRunMouse(), config_path=cfg, dry_run=True)
            self.assertTrue(cfg.exists())
            self.assertEqual(state.config["accept"], {"x": 0.5, "y": 0.61})

    def test_existing_config_is_respected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            cfg.write_text(json.dumps({"accept": {"x": 0.42, "y": 0.77}, "enabled": False}))
            state = AppState(DryRunMouse(1000, 1000), config_path=cfg, dry_run=True)
            self.assertEqual(state.accept_pixels(), (420, 770))
            self.assertFalse(state.enabled)


if __name__ == "__main__":
    unittest.main(verbosity=2)
