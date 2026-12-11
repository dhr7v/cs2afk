#!/usr/bin/env python3
"""Tests for log monitoring and the fail-closed HTTP API."""

import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from cs2afk import ALERT_SECONDS, Handler, LogWatcher


def wait_for(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("timed out waiting for monitor")


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "console.log"
        self.log.write_bytes(b"[Client] CheckServerReservation: 1 @ =[A:1:OLD:1]\n")
        self.watcher = LogWatcher(self.log, poll_interval=0.01)
        self.watcher.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.watcher.stop)
        wait_for(lambda: self.watcher.snapshot()["monitor"] == "watching")

    def append(self, data):
        with self.log.open("ab") as stream:
            stream.write(data)

    def test_only_new_complete_events_are_reported_and_deduplicated(self):
        self.assertEqual(self.watcher.snapshot()["event_id"], 0)
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:NEW")
        time.sleep(0.05)
        self.assertEqual(self.watcher.snapshot()["event_id"], 0)
        self.append(b":1]\n[Client] CheckServerReservation: 2 @ =[A:1:NEW:1]\n")
        wait_for(lambda: self.watcher.snapshot()["event_id"] == 1)
        self.assertTrue(self.watcher.snapshot()["alert_active"])
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:NEW:1]\n")
        time.sleep(0.05)
        self.assertEqual(self.watcher.snapshot()["event_id"], 1)
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:OTHER:1]\n")
        wait_for(lambda: self.watcher.snapshot()["event_id"] == 2)

    def test_alert_expires_without_claiming_dialog_state(self):
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:NEW:1]\n")
        wait_for(lambda: self.watcher.snapshot()["alert_active"])
        with self.watcher.lock:
            self.watcher.event_at = time.monotonic() - ALERT_SECONDS
        self.assertFalse(self.watcher.snapshot()["alert_active"])

    def test_missing_and_replaced_log_clears_alert_and_ignores_old_contents(self):
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:NEW:1]\n")
        wait_for(lambda: self.watcher.snapshot()["alert_active"])
        self.log.unlink()
        wait_for(lambda: self.watcher.snapshot()["monitor"] == "missing")
        self.assertFalse(self.watcher.snapshot()["alert_active"])
        self.log.write_bytes(b"[Client] CheckServerReservation: 1 @ =[A:1:STALE:1]\n")
        wait_for(lambda: self.watcher.snapshot()["monitor"] == "watching")
        self.assertEqual(self.watcher.snapshot()["event_id"], 1)
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:AFTER:1]\n")
        wait_for(lambda: self.watcher.snapshot()["event_id"] == 2)

    def test_truncation_clears_current_alert(self):
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:NEW:1]\n")
        wait_for(lambda: self.watcher.snapshot()["alert_active"])
        self.log.write_bytes(b"")
        wait_for(lambda: not self.watcher.snapshot()["alert_active"])
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:AGAIN:1]\n")
        wait_for(lambda: self.watcher.snapshot()["event_id"] == 2)


class HTTPTests(MonitorTests):
    def setUp(self):
        super().setUp()
        Handler.watcher = self.watcher
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, method, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request(method, path)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_page_and_status(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Remote clicking is disabled", page)
        status, body = self.request("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["monitor"], "watching")
        self.assertFalse(json.loads(body)["can_accept"])
        self.assertEqual(json.loads(body)["monitor_id"], self.watcher.monitor_id)

    def test_monitor_identity_changes_on_restart(self):
        other = LogWatcher(self.log)
        self.assertNotEqual(self.watcher.snapshot()["monitor_id"], other.snapshot()["monitor_id"])

    def test_accept_is_rejected_even_after_a_match_event(self):
        self.append(b"[Client] CheckServerReservation: 1 @ =[A:1:NEW:1]\n")
        wait_for(lambda: self.watcher.snapshot()["alert_active"])
        status, body = self.request("POST", "/api/accept")
        self.assertEqual(status, 409)
        self.assertFalse(json.loads(body)["ok"])
        self.assertFalse(json.loads(self.request("GET", "/api/status")[1])["can_accept"])


if __name__ == "__main__":
    unittest.main()
