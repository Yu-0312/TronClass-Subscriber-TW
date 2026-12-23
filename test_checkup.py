"""End-to-end onboarding boundaries, with synthetic accounts and no external I/O."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import checkup_tw as checkup
import deploy_tw as cloud
import extras_tw as extras
import gmail_tw as gmail
import login_alert_tw as alert
import managed_ai_tw as managed
import media_tw as media
import model_install_tw as models
import portal
import service
import smart_tw as smart


ME = "student@example.invalid"
OTHER = "another@example.invalid"
ACCOUNT = dict(email=ME, refresh_token="test-local-refresh-only", client_id="test-client")
SMTP_SECRET = "private-smtp-test-value"


class Checkup(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.schedule = Mock()
        self.schedule.loaded.return_value = True
        self.chrome = Mock(side_effect=lambda *_: nullcontext(object()))
        self.app = service.Service(root, self.schedule, self.chrome)
        self.root = root
        self.courses = [{"id": "101", "name": "僅供合成測試的課名"}]
        self.prefs = dict(service.DEFAULT, logged_in=True, courses=self.courses,
                          selected=["101"], enabled=True, time="09:30")
        service.store(self.app.config, self.prefs)
        self.app.update(phase="idle", message="保留原狀", last_run="01/01 12:00")
        self.previous = service.read(self.app.status)
        self.blocked = [self.enterContext(patch(name, side_effect=AssertionError(name)))
                        for name in ("socket.create_connection", "subprocess.run", "subprocess.Popen",
                                     "smtplib.SMTP", "smtplib.SMTP_SSL")]
        self.mock(extras, "_master", return_value=os.urandom(32))
        self.mock(cloud, "cli_path", return_value="")
        self.mock(checkup.shutil, "disk_usage", return_value=Mock(free=15 * 2**30))
        self.catalog = self.mock(service, "courses_page", return_value=self.courses)
        self.mock(models, "status", return_value=dict(ready=True, supported=True, size="2 GiB",
                                                       label="測試模型", message="測試"))
        self.install = self.mock(models, "install")
        self.mock(managed, "available", return_value=True)
        self.session = self.mock(managed, "session", side_effect=lambda _: nullcontext({}))
        self.ask = self.mock(smart, "_ask", return_value={
            "points": [{"text": "水受熱後蒸發變成水蒸氣。", "refs": [1]}],
            "quiz": [{"question": "水受熱後會怎樣？", "answer": "水受熱後蒸發。", "refs": [1]}]})
        self.audio = self.mock(media, "_run", side_effect=self.process_audio)
        self.available = self.mock(gmail, "available", return_value=True)
        self.link = self.mock(gmail, "connect", return_value=ACCOUNT.copy())
        self.check = self.mock(gmail, "check", return_value=ME)
        self.send = self.mock(gmail, "send")
        self.unlink = self.mock(gmail, "disconnect")

    def mock(self, module, name, **kwargs):
        return self.enterContext(patch.object(module, name, **kwargs))

    def tearDown(self):
        for blocked in self.blocked:
            blocked.assert_not_called()
        self.schedule.apply.assert_not_called()

    def process_audio(self, args, root, timeout):
        if args[-1] == "--asr":
            with wave.open(str(root / "audio-0000.wav"), "rb") as signal:
                self.assertEqual((signal.getframerate(), signal.getnframes()), (16000, 16000))
                self.assertEqual(signal.readframes(16000), bytes(32000))
            return "[]"
        self.assertEqual(args[-1], "-version")
        return "ffmpeg"

    def run_extra(self, action, **fields):
        response = extras.execute(self.app, dict(action="extra." + action, **fields))
        exposed = json.dumps([response, self.app.state()], ensure_ascii=False)
        for value in (ACCOUNT["refresh_token"], ACCOUNT["client_id"], SMTP_SECRET):
            self.assertNotIn(value, exposed)
        return response

    def enable(self):
        self.run_extra("gmail", confirm=True)
        self.run_extra("save", mail_mode="gmail", receiver=ME, enabled=True, email_enabled=True,
                       login_alert_enabled=True, consent=True)

    def lesson(self, number):
        dest = self.root / "data" / "101" / str(number)
        service.store(dest/"info.json", {"course": "示範課", "title": f"教材編號-{number}"})
        service.store(dest/"media.json", {"duration": 10, "segments": [
            {"start": 0, "end": 10, "text": f"這是課堂專用內容-{number}。"}]})

    def statuses(self, **fields):
        reply = self.run_extra("check", **fields)
        self.assertEqual(service.read(self.app.status), self.previous)
        self.assertEqual(service.read(self.app.config), self.prefs)
        return {row["label"]: row["status"] for row in reply["checks"]}

    def test_guide_permissions_and_install(self):
        self.assertFalse(self.app.state()["guide_dismissed"])
        for op in ("dismiss", "install", "gmail", "unlink", "check"):
            with self.subTest(op=op), self.assertRaises(service.Problem):
                self.run_extra(op, confirm="false", send_test=True)
        self.install.assert_not_called()
        self.link.assert_not_called()
        self.send.assert_not_called()
        self.unlink.assert_not_called()
        self.run_extra("dismiss", confirm=True)
        self.assertTrue(service.Service(self.root, self.schedule, self.chrome).state()["guide_dismissed"])
        result = self.run_extra("install", confirm=True)
        self.assertTrue(result["settings"]["model"]["ready"])
        self.install.assert_called_once()
        self.assertFalse((self.root/"private.enc").exists())
        self.install.side_effect = RuntimeError("private test exception")
        with self.assertRaises(service.Problem) as error:
            self.run_extra("install", confirm=True)
        self.assertNotIn("private test exception", str(error.exception))
        self.assertEqual(service.read(self.app.status), self.previous)

    def test_gmail_connection_is_encrypted_and_opt_in(self):
        extras.save(self.root, dict(extras.DEFAULT, smtp_user=ME, smtp_password=SMTP_SECRET,
                                    receiver=OTHER, email_enabled=True, login_alert_enabled=True))
        public = self.run_extra("gmail", confirm=True)["settings"]
        self.assertEqual(public["google_email"], ME)
        self.assertEqual(public["receiver"], ME)
        self.assertNotIn("google_account", public)
        self.assertFalse(public["email_enabled"] or public["login_alert_enabled"])
        self.assertEqual(extras.load(self.root)["google_account"], ACCOUNT)
        for secret in (ME, SMTP_SECRET, ACCOUNT["refresh_token"]):
            self.assertNotIn(secret.encode(), (self.root/"private.enc").read_bytes())
        self.send.assert_not_called()
        with self.assertRaises(service.Problem):
            self.run_extra("save", mail_mode="gmail", receiver=OTHER, consent=True)
        with self.assertRaises(service.Problem):
            self.run_extra("save", mail_mode="gmail", email_enabled=True)
        self.run_extra("save", mail_mode="gmail", receiver=ME, consent=True, email_enabled=True,
                       google_account={"email": OTHER, "refresh_token": "spoof"})
        self.assertEqual(extras.load(self.root)["google_account"], ACCOUNT)
        self.assertEqual(self.run_extra("get")["settings"]["mail_mode"], "gmail")

    def test_gmail_setup_failure_preserves_settings(self):
        extras.save(self.root, dict(extras.DEFAULT))
        before = (self.root/"private.enc").read_bytes()
        self.available.return_value = False
        with self.assertRaises(service.Problem):
            self.run_extra("gmail", confirm=True)
        self.link.assert_not_called()
        self.available.return_value = True
        self.link.return_value = {"email": ME}
        with self.assertRaises(service.Problem):
            self.run_extra("gmail", confirm=True)
        self.link.side_effect = gmail.GmailError("使用者拒絕授權")
        with self.assertRaises(service.Problem):
            self.run_extra("gmail", confirm=True)
        self.assertEqual(before, (self.root/"private.enc").read_bytes())
        self.assertEqual(service.read(self.app.status), self.previous)

    def test_google_identity_never_goes_to_cloud(self):
        self.enable()
        cfg = dict(extras.load(self.root), smtp_user=ME, smtp_password=SMTP_SECRET)
        opts = extras.options(cfg, self.prefs)
        for key in ("google_account", "smtp_password", "smtp_user"):
            self.assertNotIn(key, opts)
        keys = {"archive_key": "dummy-archive"}
        with self.assertRaises(service.Problem):
            cloud.sync_config(opts, keys, [], False)
        for demo in (True, False):
            material = cloud.sync_config(dict(opts, email_enabled=False), keys, [], demo)
            self.assertEqual(set(material), {"sources", "archive_key", "demo"})
        for campus in (True, False):
            files = cloud.code(self.prefs, scheduled=not campus, campus=campus)
            for module in ("gmail_tw", "checkup_tw", "managed_ai_tw", "model_install_tw"):
                self.assertNotIn("core/" + module + ".py", files)
        api = Mock()
        with self.assertRaises(service.Problem):
            cloud.deploy(api, {}, opts, [], lambda _: self.fail("unexpected settings change"))
        api.api.assert_not_called()

    def test_preflight_runs_local_example_without_sending(self):
        self.lesson(8)
        self.enable()
        self.run_extra("save", mode="managed", enabled=True, consent=True)
        statuses = self.statuses()
        for label in ("本機儲存", "TronClass", "同步排程", "Whisper", "本機 AI", "Google 授權"):
            self.assertEqual(statuses[label], "pass")
        self.assertEqual(self.audio.call_count, 2)
        self.check.assert_called_once_with(ACCOUNT)
        self.session.assert_called_once()
        self.ask.assert_called_once()
        self.assertIn("水蒸氣", self.ask.call_args.args[2])
        self.assertNotIn("課堂專用內容", self.ask.call_args.args[2])
        self.assertNotIn("google_account", self.ask.call_args.args[1])
        self.assertFalse((self.root/"smart.json").exists())
        self.send.assert_not_called()

    def test_preflight_remote_or_expired_never_sends(self):
        self.enable()
        self.catalog.side_effect = portal.LoginRequired("expired")
        self.run_extra("save", mode="remote", gemini_key="offline-only", enabled=True, consent=True)
        self.check.side_effect = gmail.ReconnectRequired("expired")
        statuses = self.statuses()
        self.assertEqual(statuses["TronClass"], "fail")
        self.assertEqual(statuses["寄信"], "fail")
        self.assertEqual(statuses["筆記整理"], "warn")
        self.ask.assert_not_called()
        self.send.assert_not_called()

    def test_preflight_explicitly_sends_once_to_self(self):
        self.run_extra("gmail", confirm=True)
        self.lesson(17)
        with self.assertRaises(service.Problem):
            self.run_extra("check", send_test=True)
        self.send.assert_not_called()
        self.assertEqual(self.statuses(send_test=True, confirm=True)["寄信"], "pass")
        self.send.assert_called_once()
        account, recipient, compose = self.send.call_args.args
        self.assertEqual((account, recipient), (ACCOUNT, ME))
        msg = compose(ME, recipient)
        self.assertEqual(msg["To"], ME)
        self.assertIn("測試", msg["Subject"])
        self.assertNotIn("課堂專用內容", msg.get_content())
        self.assertFalse(extras.load(self.root)["email_enabled"])

    def test_smtp_preflight_never_targets_saved_third_party(self):
        self.run_extra("save", consent=True, smtp_user=ME, receiver=OTHER, mail_mode="smtp",
                       smtp_password=SMTP_SECRET, email_enabled=True, smtp_host="smtp.example.invalid")
        with patch.object(smart, "send_mail") as deliver:
            self.statuses()
            deliver.assert_not_called()
            self.statuses(send_test=True, confirm=True)
            deliver.assert_called_once()
            test_cfg, compose = deliver.call_args.args
            self.assertEqual(test_cfg["receiver"], ME)
            self.assertEqual(compose(ME, ME)["To"], ME)
        self.assertEqual(extras.load(self.root)["receiver"], OTHER)
        self.send.assert_not_called()

    def test_interrupted_send_does_not_bypass_the_delivery_ledger(self):
        self.enable()
        self.lesson(9)
        self.send.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_extra("run", confirm=True)
        self.send.side_effect = None
        self.app = service.Service(self.root, self.schedule, self.chrome)
        retry = self.run_extra("run", confirm=True)
        self.assertIn("無法確認", retry["message"])
        self.send.assert_called_once()

    def test_unconfirmed_digest_held_after_restart_with_new_material(self):
        self.enable()
        self.lesson(7)
        self.run_extra("preview")
        self.send.assert_not_called()
        with self.assertRaises(service.Problem):
            self.run_extra("run", confirm="false")
        self.send.side_effect = gmail.DeliveryUncertain()
        first = self.run_extra("run", confirm=True)
        self.assertIn("無法確認", first["message"])
        self.send.assert_called_once()
        self.app = service.Service(self.root, self.schedule, self.chrome)
        self.send.side_effect = None
        self.run_extra("run", confirm=True)
        self.send.assert_called_once()
        self.lesson(8)
        self.run_extra("run", confirm=True)
        self.assertEqual(self.send.call_count, 2)
        account, recipient, compose = self.send.call_args.args
        self.assertEqual((account, recipient), (ACCOUNT, ME))
        msg = compose(ME, recipient).get_body(preferencelist=("plain",)).get_content()
        self.assertIn("教材編號-8", msg)
        self.assertNotIn("教材編號-7", msg)
        self.assertNotIn(ACCOUNT["refresh_token"], (self.root/"smart.json").read_text())
        self.run_extra("run", confirm=True)
        self.assertEqual(self.send.call_count, 2)

    def test_login_expiry_alert_and_rearm(self):
        self.enable()
        alert.expire(self.app)
        self.send.assert_called_once_with(ACCOUNT, ME, alert.compose)
        self.assertEqual(self.app.prefs()["login_notice"]["status"], "sent")
        alert.retry(self.app)
        self.send.assert_called_once()
        service.store(self.app.config, self.prefs)
        self.send.side_effect = gmail.DeliveryUncertain()
        alert.expire(self.app)
        self.assertEqual(self.app.prefs()["login_notice"]["status"], "uncertain")
        alert.retry(self.app)
        self.assertEqual(self.send.call_count, 2)

    def test_unlink_always_removes_google_credentials(self):
        self.enable()
        self.unlink.side_effect = RuntimeError("No network")
        result = self.run_extra("unlink", confirm=True)
        self.unlink.assert_called_once_with(ACCOUNT)
        self.assertIn("Google", result["message"])
        self.assertNotIn("google_account", extras.load(self.root))
        settings = self.run_extra("get")["settings"]
        self.assertFalse(settings["email_enabled"] or settings["login_alert_enabled"])
        self.assertEqual(settings["google_email"], "")
        self.assertEqual(settings["receiver"], "")
        self.assertEqual(settings["mail_mode"], "smtp")
        alert.expire(self.app)
        self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
