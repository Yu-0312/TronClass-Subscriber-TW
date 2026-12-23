"""Offline login alerts. Block all sockets and replace both SMTP transports."""
import json
import smtplib
import unittest
from unittest.mock import patch

from test_service import OfflineCase, service, portal
import extras_tw as extras
import login_alert_tw as alert
import smart_tw


class LoginAlerts(OfflineCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.app.execute(self.payload())
        self.cfg=extras.validate({},dict(
            login_alert_enabled=True, smtp_host="smtp.example.org", smtp_user="from@example.org",
            smtp_password="test-only-password", receiver="to@example.org", consent=True))
        self.enterContext(patch.object(extras,"load",return_value=self.cfg))
        self.enterContext(patch("socket.create_connection",side_effect=AssertionError("no network")))
        self.tls=self.enterContext(patch.object(smtplib,"SMTP_SSL")).return_value
        self.start=self.enterContext(patch.object(smtplib,"SMTP")).return_value
        self.start.send_message.return_value={}
        self.tls.send_message.return_value={}
        self.clock=self.enterContext(patch.object(alert.time,"time",return_value=100000))

    def test_independent_opt_in_and_local_only(self):
        self.assertFalse(extras.public({})["login_alert_enabled"])
        self.assertFalse(self.cfg["email_enabled"])
        self.assertFalse(self.cfg["enabled"])
        for changes in (dict(login_alert_enabled=1),dict(login_alert_enabled=True),
                        dict(self.cfg,consent=False),dict(self.cfg,receiver="",consent=True)):
            with self.assertRaises(service.Problem):
                extras.validate({},changes)
        erased=extras.validate(self.cfg,dict(erase=True))
        self.assertFalse(erased["login_alert_enabled"])
        self.assertNotIn("smtp_password",erased)
        opts=extras.options(self.cfg,self.app.prefs())
        for field in ("login_alert_enabled","smtp_password","smtp_user","receiver","smtp_host"):
            self.assertNotIn(field,opts)
        self.assertNotIn("test-only-password",json.dumps(extras.public(self.cfg)))

    def test_preview_no_network_no_private_values(self):
        preview=extras.execute(self.app,{"action":"extra.alertpreview"})["alert_preview"]
        msg=alert.compose("from@example.org","to@example.org")
        self.assertEqual(preview["subject"],str(msg["Subject"]))
        self.assertEqual(preview["body"],msg.get_body("plain").get_content().strip())
        self.assertIn("立即同步",preview["body"])
        self.assertIn("Chrome",msg.get_body("html").get_content())
        for part in ("test-only-password","甲課","乙課","http","example.org"):
            self.assertNotIn(part,preview["body"])
        self.tls.send_message.assert_not_called()
        self.start.send_message.assert_not_called()

    def test_only_once_survives_restart_and_rearms_after_login(self):
        self.discover.side_effect=portal.LoginRequired("private server diagnostic")
        self.app.run("scheduled")
        self.tls.send_message.assert_called_once()
        self.assertFalse(self.app.prefs()["logged_in"])
        self.assertIn("已寄出登入提醒",self.app.state()["error"])
        self.assertEqual(self.app.prefs()["selected"],["101"])
        self.assertEqual(self.tls.send_message.call_args.kwargs["to_addrs"],["to@example.org"])
        self.assertEqual(self.app.prefs()["login_notice"]["status"],"sent")
        saved=(self.app.config.read_text()+self.app.status.read_text())
        for part in ("test-only-password","example.org","private server diagnostic"):
            self.assertNotIn(part,saved)
        fresh=service.Service(self.root,self.schedule,self.connect)
        fresh.run("scheduled")
        self.tls.send_message.assert_called_once()
        self.connect.assert_called_once()
        self.discover.side_effect=None
        with patch.object(service,"courses_page",return_value=self.courses):
            fresh.run("login")
        self.assertTrue(fresh.prefs()["logged_in"])
        self.assertNotIn("login_notice",fresh.prefs())
        self.scan.side_effect=portal.LoginRequired("expired again")
        fresh.run("sync")
        self.assertEqual(self.tls.send_message.call_count,2)

    def test_401_starttls_and_no_alert_on_other_failures(self):
        self.cfg["smtp_port"]=587
        for code in (403,404,503):
            self.page.goto.return_value.status=code
            self.app.run("scheduled")
            self.assertTrue(self.app.prefs()["logged_in"])
        self.page.goto.side_effect=RuntimeError("offline")
        self.app.run("scheduled")
        self.assertTrue(self.app.prefs()["logged_in"])
        self.start.send_message.assert_not_called()
        self.page.goto.side_effect=None
        self.page.goto.return_value.status=401
        self.app.run("scheduled")
        self.assertEqual([c[0] for c in self.start.method_calls],
                         ["starttls","login","send_message","quit"])
        self.tls.send_message.assert_not_called()

    def test_no_alert_on_unknown_origin_or_generic_redirect(self):
        self.page.locator.return_value.count.return_value=0
        for destination in ("https://example.org/login",portal.HOST+"/",portal.HOST+"/auth"):
            self.page.url=destination
            with self.assertRaises(RuntimeError) as error:
                portal._school(self.page,"/user/courses")
            self.assertNotIsInstance(error.exception,portal.LoginRequired)
        self.page.url=portal.HOST+"/cas/login"
        with self.assertRaises(portal.LoginRequired):
            portal._school(self.page,"/user/courses")

    def test_no_reminder_without_consent_or_after_logout_and_cancel(self):
        self.cfg["login_alert_enabled"]=False
        self.discover.side_effect=portal.LoginRequired("expired")
        self.app.run("sync")
        self.cfg["login_alert_enabled"]=True
        self.app.run("scheduled")
        self.login()
        self.app.cancel.set()
        self.app.run("sync")
        self.app.cancel.clear()
        self.app.execute({"action":"logout"})
        self.app.run("scheduled")
        self.tls.send_message.assert_not_called()

    def test_temporary_failure_retries_on_existing_schedule(self):
        self.scan.side_effect=portal.LoginRequired("expired")
        self.tls.send_message.side_effect=[ConnectionRefusedError("test-only-password"),{}]
        self.app.run("scheduled")
        self.app.run("scheduled")
        self.tls.send_message.assert_called_once()
        self.assertNotIn("test-only-password",self.app.state()["error"])
        self.clock.return_value+=901
        self.app.run("scheduled")
        self.app.run("scheduled")
        self.assertEqual(self.tls.send_message.call_count,2)
        self.assertEqual(self.app.prefs()["login_notice"]["status"],"sent")
        self.connect.assert_called_once()

    def test_failed_delivery_is_bounded(self):
        self.scan.side_effect=portal.LoginRequired("expired")
        self.tls.send_message.side_effect=ConnectionRefusedError()
        for _ in range(6):
            self.app.run("scheduled")
            self.clock.return_value+=86400
        self.assertEqual(self.tls.send_message.call_count,3)
        self.assertEqual(self.app.prefs()["login_notice"]["status"],"failed")

    def test_ambiguous_delivery_is_not_retried(self):
        self.scan.side_effect=portal.LoginRequired("expired")
        self.tls.send_message.side_effect=smtplib.SMTPServerDisconnected()
        self.app.run("scheduled")
        self.clock.return_value+=86400
        self.app.run("scheduled")
        self.tls.send_message.assert_called_once()
        self.assertEqual(self.app.prefs()["login_notice"]["status"],"uncertain")

    def test_manual_campus_expiry_notifies_without_dispatch(self):
        with patch.object(extras.gh,"Client"),patch("campus_bridge_tw.sync",side_effect=portal.LoginRequired()):
            with self.assertRaisesRegex(service.Problem,"已寄出登入提醒"):
                extras.execute(self.app,dict(action="extra.campus",campus_consent=True,course="101",lesson="1-1"))
        self.app.run("scheduled")
        self.tls.send_message.assert_called_once()
        self.assertFalse(self.app.prefs()["logged_in"])


if __name__=="__main__":
    unittest.main()
