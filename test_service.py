"""Offline regression tests for the Mac service. No Chrome or launchd access."""
from contextlib import nullcontext
from http.client import HTTPConnection
import json
from pathlib import Path
import plistlib
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import desktop
import engine
import portal
import service


class OfflineCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "app"
        self.jobs = self.base / "jobs"
        self.schedule = service.Schedule(self.root, "test.local.offline", self.jobs,
                                         ["never-run", "scheduled"])
        # A regression must fail rather than open a document or touch launchd.
        self.blocked = self.enterContext(patch.object(
            service.subprocess, "run", side_effect=AssertionError("unexpected external process")))
        self.active = None
        self.operations = []
        self.reject = set()
        self.enterContext(patch.object(self.schedule, "call", side_effect=self.launcher))
        self.page = Mock(url=portal.COURSES_URL)
        self.page.is_closed.return_value = False
        self.connect = Mock(side_effect=lambda *_: nullcontext(self.page))
        self.app = service.Service(self.root, self.schedule, self.connect)
        self.addCleanup(self.stop_worker)
        self.courses = [{"id": "101", "name": "甲課"}, {"id": "202", "name": "乙課"}]
        self.discover = self.enterContext(patch.object(portal, "discover", return_value=self.courses))
        self.scan = self.enterContext(patch.object(portal, "scan", return_value=[
            ["42", "第一章", "線上連結", "第一節"]]))
        self.process = self.enterContext(patch.object(engine, "process", side_effect=lambda *_: dict(
            created=1, cached=2, pending=3, failed=0, errors=[])))

    def stop_worker(self):
        self.app.cancel.set()
        if self.app.worker:
            self.app.worker.join(3)
            self.assertFalse(self.app.worker.is_alive())
        self.blocked.assert_not_called()

    def launcher(self, verb, *args):
        """Model launchctl's registered job independently of the plist on disk."""
        if verb == "print":
            return self.active is not None
        self.operations.append(verb)
        if verb == "bootout":
            if "bootout" in self.reject:
                return False
            self.active = None
            return True
        self.assertEqual(verb, "bootstrap")
        self.assertEqual(args, (self.schedule.target, str(self.schedule.file)))
        self.assertEqual(self.schedule.file.parent, self.jobs)
        job = plistlib.loads(self.schedule.file.read_bytes())
        if job["StartCalendarInterval"]["Hour"] in self.reject:
            return False
        self.active = job
        return True

    def login(self):
        service.store(self.app.config, {**service.DEFAULT, "logged_in": True, "courses": self.courses})

    @staticmethod
    def payload(**changes):
        return dict({"action": "save", "time": "08:04", "selected": ["101"],
                     "enabled": True, "visits": False}, **changes)

    def wait_worker(self):
        self.app.worker.join(3)
        self.assertFalse(self.app.worker.is_alive(), "worker did not finish")
        self.assertFalse(self.app.state()["busy"])
        self.assertEqual(self.app.state()["phase"], "idle")


class SettingsTests(OfflineCase):
    def test_invalid_selections_times_flags_and_disabled_run(self):
        for request in [self.payload(), {"action": "sync"}, {"action": "refresh"}]:
            with self.assertRaises(service.Problem):
                self.app.execute(request)
        self.login()
        with self.assertRaises(service.Problem):
            self.app.execute({"action": "sync"})
        before = self.app.config.read_bytes()
        for changes in ({"selected": []}, {"selected": "101"}, {"selected": [101]},
                        {"selected": ["999"]}, {"selected": ["101", "../"]},
                        {"selected": ["１０１"]}, {"enabled": 1}, {"visits": "yes"},
                        {"time": "9:07"}, {"time": "24:00"}, {"time": "23:60"},
                        {"time": None}):
            with self.subTest(changes=changes), self.assertRaises(service.Problem):
                self.app.execute(self.payload(**changes))
        self.assertEqual(before, self.app.config.read_bytes())
        self.app.run("scheduled")
        self.connect.assert_not_called()
        self.assertFalse(self.operations)

    def test_enable_change_idempotent_disable_logout(self):
        self.login()
        self.app.execute(self.payload(selected=["101", "101", "202"]))
        self.assertEqual(self.app.prefs()["selected"], ["101", "202"])
        self.assertEqual(self.active["StartCalendarInterval"], {"Hour": 8, "Minute": 4})
        self.assertEqual(self.active["WorkingDirectory"], str(self.root))
        self.assertEqual(self.active["ProgramArguments"], ["never-run", "scheduled"])
        self.assertEqual(self.active["Umask"], 0o077)
        self.assertEqual(self.schedule.file.stat().st_mode & 0o777, 0o600)
        self.app.execute(self.payload(time="23:59"))
        self.app.execute(self.payload(time="23:59", visits=True))
        self.assertTrue(self.app.prefs()["visits"])
        self.assertEqual(self.active["StartCalendarInterval"], {"Hour": 23, "Minute": 59})
        self.assertEqual(self.operations, ["bootstrap", "bootout", "bootstrap"])
        self.app.execute(self.payload(enabled=False, time="00:00"))
        self.assertFalse(self.schedule.file.exists())
        self.assertIsNone(self.active)
        self.app.run("scheduled")
        self.connect.assert_not_called()
        self.app.execute(self.payload())
        (self.root / "profile").mkdir()
        note = self.root / "index.html"
        note.write_text("既有筆記")
        self.app.execute({"action": "logout"})
        self.assertFalse(self.app.prefs()["logged_in"])
        self.assertFalse(self.app.prefs()["selected"])
        self.assertFalse((self.root / "profile").exists())
        self.assertEqual(note.read_text(), "既有筆記")
        self.assertIsNone(self.active)

    def test_register_failure_restores_previous_plist_and_loaded_job(self):
        self.login()
        self.reject.add(19)
        with patch.object(service.time, "sleep"):
            with self.assertRaises(service.Problem):
                self.app.execute(self.payload(time="19:25"))
            self.assertFalse(self.schedule.file.exists())
            self.assertFalse(self.app.prefs()["enabled"])
            self.app.execute(self.payload())
            old = self.schedule.file.read_bytes()
            before = self.app.config.read_bytes()
            with self.assertRaises(service.Problem):
                self.app.execute(self.payload(time="19:25"))
            self.assertEqual(self.app.config.read_bytes(), before)
            self.assertEqual(self.schedule.file.read_bytes(), old)
            self.assertEqual(self.active, plistlib.loads(old))
            self.reject.add("bootout")
            with self.assertRaises(service.Problem):
                self.app.execute(self.payload(enabled=False))
            self.assertEqual(self.active, plistlib.loads(old))
            self.assertTrue(self.app.prefs()["enabled"])

    def test_preference_write_failure_rolls_back_scheduler(self):
        self.login()
        self.app.execute(self.payload())
        old, settings = self.schedule.file.read_bytes(), self.app.config.read_bytes()
        real_store = service.store

        def disk_full(path, obj):
            if path == self.app.config:
                raise OSError("simulated disk full")
            return real_store(path, obj)

        with patch.object(service, "store", side_effect=disk_full), self.assertRaises(OSError):
            self.app.execute(self.payload(time="13:30"))
        self.assertEqual(self.active, plistlib.loads(old))
        self.assertEqual(self.schedule.file.read_bytes(), old)
        self.assertEqual(self.app.config.read_bytes(), settings)


class WorkerTests(OfflineCase):
    def test_login_then_selected_course_only_and_missing_course(self):
        self.app.execute({"action": "login", "campus": portal.HOST})
        self.wait_worker()
        self.assertTrue(self.app.prefs()["logged_in"])
        self.scan.assert_not_called()
        self.app.execute(self.payload(visits=True))
        self.app.run("scheduled")
        self.scan.assert_called_once_with(self.page, self.root, "101", allow_visits=True)
        self.assertEqual(self.process.call_args.args[1], self.courses[:1])
        self.assertEqual(set(self.process.call_args.args[2]), {"101"})
        self.assertEqual(self.app.state()["created"], 1)
        self.discover.return_value = self.courses[1:]
        self.app.run("scheduled")
        self.assertEqual(self.scan.call_count, 1)
        self.assertEqual(self.process.call_count, 1)
        self.assertIn("未出現", self.app.state()["error"])
        self.assertEqual(self.app.state()["created"], 0)

    def test_expired_session_preserves_notes_and_stops_repeated_attempts(self):
        self.login()
        self.app.execute(self.payload())
        note = self.root / "index.html"
        note.write_text("保留")
        self.scan.side_effect = portal.LoginRequired("test expiry")
        self.app.run("scheduled")
        state = self.app.state()
        self.assertFalse(state["logged_in"])
        self.assertIn("登入", state["error"])
        self.assertEqual(state["selected"], ["101"])
        self.assertEqual(note.read_text(), "保留")
        self.app.run("scheduled")
        self.assertEqual(self.connect.call_count, 1)
        self.process.assert_not_called()
        self.assertFalse(self.app.busy())

    def test_pause_after_expiry_leaves_preferences_profile_and_notes_intact(self):
        self.login()
        self.app.execute(self.payload(time="12:25", visits=True))
        (self.root / "profile").mkdir()
        note = self.root / "index.html"
        note.write_text("既有筆記")
        self.discover.side_effect = portal.LoginRequired("session expired")
        self.app.run("scheduled")
        old = self.app.prefs()
        self.assertFalse(old["logged_in"])
        self.assertTrue(old["enabled"])
        self.assertIsNotNone(self.active)
        self.app.execute({"action": "pause", "selected": [], "time": "00:00", "visits": False})
        self.assertEqual(self.app.prefs(), {**old, "enabled": False})
        self.assertIsNone(self.active)
        self.assertFalse(self.schedule.file.exists())
        self.assertTrue((self.root / "profile").is_dir())
        self.assertEqual(note.read_text(), "既有筆記")
        self.app.execute({"action": "pause"})
        self.app.run("scheduled")
        self.assertEqual(self.operations, ["bootstrap", "bootout"])
        self.assertEqual(self.connect.call_count, 1)
        self.scan.assert_not_called()
        self.process.assert_not_called()

    def test_bad_snapshot_does_not_replace_healthy_course_or_expose_exception(self):
        self.login()
        self.app.execute(self.payload(selected=["101", "202"]))
        self.scan.side_effect = [RuntimeError("private diagnostic"), self.scan.return_value]
        self.app.execute({"action": "sync"})
        self.wait_worker()
        self.assertEqual(set(self.process.call_args.args[2]), {"202"})
        self.assertIn("甲課", self.app.state()["error"])
        self.assertNotIn("private diagnostic", self.app.state()["error"])
        self.assertEqual(self.app.state()["failed"], 1)

    def test_stale_phase_and_overlap_with_other_process(self):
        self.login()
        self.app.execute(self.payload())
        other = service.Service(self.root, self.schedule, self.connect)
        self.app.update(phase="sync", message="執行中")
        self.assertIn("中斷", self.app.state()["error"])
        with self.app.claim():
            self.assertTrue(other.state()["busy"])
            self.assertEqual(other.state()["phase"], "sync")
            other.run("scheduled")
            for action in (self.payload(), {"action": "login", "campus": portal.HOST}, {"action": "logout"}):
                with self.assertRaises(service.Problem):
                    other.execute(action)
        self.connect.assert_not_called()
        self.assertFalse(other.busy())
        other.run("scheduled")
        self.assertEqual(self.connect.call_count, 1)

    def test_cancel_login_and_reject_overlapping_worker(self):
        self.page.url = "https://example.invalid/signin"
        self.app.execute({"action": "login", "campus": portal.HOST})
        self.assertTrue(self.app.busy())
        with self.assertRaises(service.Problem):
            self.app.execute({"action": "login", "campus": portal.HOST})
        self.app.execute({"action": "cancel"})
        self.wait_worker()
        self.assertIn("取消", self.app.state()["message"])
        self.assertFalse(self.app.prefs()["logged_in"])
        self.discover.assert_not_called()
        with self.assertRaises(service.Problem):
            self.app.execute({"action": "cancel"})


class PanelTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.login()
        server, url = desktop.make_server(self.app)
        self.addCleanup(server.server_close)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.port = server.server_port
        self.path = urlsplit(url).path
        self.host = "127.0.0.1:" + str(self.port)
        self.headers = {"Host": self.host, "Origin": "http://" + self.host,
                        "X-Panel": "1", "Content-Type": "application/json"}
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def request(self, method, path, headers=None, body=None):
        client = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            client.request(method, path, headers=headers or {}, body=body)
            result = client.getresponse()
            return result.status, result.headers, result.read()
        finally:
            client.close()

    def test_state_private_headers_and_same_origin_actions(self):
        status, headers, data = self.request("GET", self.path + "state")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["courses"], self.courses)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
        status, _, data = self.request("POST", self.path + "action", self.headers, json.dumps(self.payload()))
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])
        self.assertTrue(self.app.prefs()["enabled"])

    def test_cross_origin_wrong_host_and_malformed_requests_never_commit(self):
        for path, headers in [("/state", {}), (self.path + "state", {"Host": "example.invalid"})]:
            self.assertEqual(self.request("GET", path, headers)[0], 404)
        valid = json.dumps(self.payload())
        for changes in [{"Origin": "https://example.invalid"}, {"Origin": "null"},
                        {"Origin": None}, {"X-Panel": None}, {"X-Panel": "0"},
                        {"Host": "example.invalid"}, {"Content-Type": "text/plain"}]:
            headers = {k: v for k, v in {**self.headers, **changes}.items() if v is not None}
            with self.subTest(headers=changes):
                self.assertEqual(self.request("POST", self.path + "action", headers, valid)[0], 403)
        self.assertEqual(self.request("POST", "/action", self.headers, valid)[0], 403)
        for body in ["", "[1]", "{", '{"action":"unknown"}', json.dumps(self.payload(selected=["999"]))]:
            self.assertEqual(self.request("POST", self.path + "action", self.headers, body)[0], 400)
        self.assertFalse(self.app.prefs()["enabled"])
        self.assertFalse(self.operations)
        self.connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()

