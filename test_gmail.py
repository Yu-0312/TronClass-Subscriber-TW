"""Offline Gmail integration. Only the one-time loopback callback uses a socket."""
import base64
import contextlib
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import gmail_tw as gmail


CLIENT_ID = "123456789-testclient.apps.googleusercontent.com"
USER = "student@example.invalid"
TARGET = "inbox@example.invalid"
CODE = "fake/callback-code"
REFRESH = "synthetic-refresh"
BEARER = "synthetic-bearer"


def message(sender, receiver):
    mail = EmailMessage()
    mail["From"], mail["To"] = sender, receiver
    mail["Subject"] = "課讀測試"
    mail.set_content("這是一封測試信。")
    mail.add_alternative("<p>這是一封測試信。</p>", subtype="html")
    return mail


def query(value):
    return {k: v[0] for k, v in parse_qs(value, strict_parsing=True).items()}


class Gmail(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.client = root / "gmail-desktop.json"
        self.enterContext(patch.object(gmail, "_client_path", return_value=self.client))
        self.enterContext(patch.object(gmail, "DESKTOP_CLIENT_ID", CLIENT_ID))
        # All remote HTTPS requests return in-process synthetic responses.
        self.stub = self.enterContext(patch.object(http.client, "HTTPSConnection"))
        self.stub.side_effect = self.fake
        self.browser = self.enterContext(patch.object(gmail, "_open_browser"))
        self.enterContext(patch.object(gmail, "_WAIT", 4))
        self.calls = []
        self.replies = {
            gmail._TOKEN: [200, {"access_token": BEARER, "refresh_token": REFRESH,
                                 "scope": gmail._EMAIL + " " + gmail._SCOPE, "token_type": "Bearer"}],
            gmail._PROFILE: [200, {"email": USER, "verified_email": True}],
            gmail._SEND: [200, {"id": "message-id"}],
            gmail._REVOKE: [200, {}],
        }
        self.account = {"email": USER, "client_id": CLIENT_ID, "refresh_token": REFRESH}
        self.responses = []
        self.errors = []

    def fake(self, host, *, timeout, context):
        self.assertIn(host, [e[0] for e in self.replies])
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreater(timeout, 0)
        suite = self

        class Connection:
            def connect(self):
                pass

            def request(self, verb, path, payload, headers):
                endpoint = (host, path)
                suite.assertIn(endpoint, suite.replies)
                suite.assertEqual(verb, "GET" if endpoint == gmail._PROFILE else "POST")
                suite.assertNotIn("Cookie", headers)
                if endpoint in (gmail._PROFILE, gmail._SEND):
                    suite.assertEqual(headers.get("Authorization"), "Bearer " + BEARER)
                else:
                    suite.assertNotIn("Authorization", headers)
                suite.calls.append((endpoint, payload))
                self.status, self.value = suite.replies[endpoint]

            def getresponse(self):
                if isinstance(self.value, BaseException):
                    raise self.value
                return self

            def read(self, limit):
                raw = self.value if isinstance(self.value, bytes) else json.dumps(self.value).encode()
                return raw[:limit]

            def close(self):
                pass

        return Connection()

    def launch(self, *, deny=False):
        def visit(url):
            address = urlsplit(url)
            self.assertEqual((address.scheme, address.netloc, address.path),
                             ("https", "accounts.google.com", "/o/oauth2/v2/auth"))
            self.auth = args = query(address.query)
            self.assertEqual(args["client_id"], CLIENT_ID)
            self.assertEqual(args["response_type"], "code")
            self.assertEqual(args["access_type"], "offline")
            self.assertEqual(args["code_challenge_method"], "S256")
            self.assertEqual(set(args["scope"].split()), {gmail._EMAIL, gmail._SCOPE})
            self.assertNotIn("client_secret", args)
            self.assertNotIn("code_verifier", args)
            redirect = urlsplit(args["redirect_uri"])
            self.assertEqual((redirect.scheme, redirect.hostname, redirect.path),
                             ("http", "127.0.0.1", "/"))
            self.assertGreater(redirect.port, 0)

            def call(search, headers=None):
                with contextlib.closing(http.client.HTTPConnection(
                        "127.0.0.1", redirect.port, timeout=3)) as conn:
                    conn.request("GET", "/?" + search, headers=headers or {})
                    response = conn.getresponse()
                    body = response.read().decode()
                    for sensitive in (args["state"], CODE):
                        self.assertNotIn(sensitive, body)
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
                    self.responses.append(response.status)

            def worker():
                try:
                    valid = urlencode({"state": args["state"], "code": CODE})
                    call("state=bogus&code=wrong")
                    call(valid + "&state=bad")
                    call(valid + "&code=dup")
                    call(valid + "&iss=https://example.invalid")
                    call(valid, {"Host": "example.invalid"})
                    call(urlencode({"state": args["state"], "error": "access_denied"}) if deny else valid)
                except Exception as exc:
                    self.errors.append(exc)
            self.worker = threading.Thread(target=worker, daemon=True)
            self.worker.start()
        self.browser.side_effect = visit

    def callback_done(self):
        self.worker.join(6)
        self.assertFalse(self.worker.is_alive())
        self.assertFalse(self.errors, self.errors)
        self.assertEqual(self.responses[:5], [400] * 5)
        redirect = urlsplit(self.auth["redirect_uri"])
        with self.assertRaises(OSError):
            with socket.create_connection(("127.0.0.1", redirect.port), timeout=.5):
                self.fail("listener still active")

    def test_end_to_end(self):
        self.launch()
        output = []
        account = gmail.connect(output.append)
        self.callback_done()
        self.assertEqual(self.responses[-1], 200)
        self.assertEqual(account, self.account)
        self.assertEqual([e for e, _ in self.calls], [gmail._TOKEN, gmail._PROFILE])
        fields = query(self.calls[0][1].decode())
        self.assertEqual(fields["grant_type"], "authorization_code")
        self.assertEqual(fields["redirect_uri"], self.auth["redirect_uri"])
        self.assertEqual(fields["code"], CODE)
        self.assertNotIn("client_secret", fields)
        verifier = fields["code_verifier"]
        self.assertTrue(43 <= len(verifier) <= 128)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(challenge, self.auth["code_challenge"])
        self.replies[gmail._TOKEN][1].pop("scope")
        self.replies[gmail._TOKEN][1].pop("refresh_token")
        self.assertEqual(gmail.check(account), USER)
        self.assertEqual(query(self.calls[2][1].decode())["refresh_token"], REFRESH)
        gmail.send(account, TARGET, message)
        self.assertEqual([e for e, _ in self.calls[-3:]], [gmail._TOKEN, gmail._PROFILE, gmail._SEND])
        raw = base64.urlsafe_b64decode(json.loads(self.calls[-1][1])["raw"])
        parsed = BytesParser(policy=policy.default).parsebytes(raw)
        self.assertEqual(parsed["From"], USER)
        self.assertEqual(parsed["To"], TARGET)
        self.assertEqual(parsed["Subject"], "課讀測試")
        self.assertIn("測試信", parsed.get_body(preferencelist=("html",)).get_content())
        for secret in (BEARER, REFRESH, CODE, self.auth["state"], verifier):
            self.assertNotIn(secret, str(output))
            self.assertNotIn(secret.encode(), raw)
        gmail.disconnect(account)
        self.assertEqual(self.calls[-1][0], gmail._REVOKE)
        self.assertEqual(query(self.calls[-1][1].decode()), {"token": REFRESH})

    def test_denial_and_timeout_do_not_exchange_code(self):
        self.launch(deny=True)
        with self.assertRaises(gmail.GmailError):
            gmail.connect()
        self.callback_done()
        self.assertEqual(self.responses[-1], 400)
        self.browser.side_effect = None
        with patch.object(gmail, "_WAIT", .01), self.assertRaisesRegex(gmail.GmailError, "逾時"):
            gmail.connect()
        self.assertFalse(self.calls)

    def test_client_configuration(self):
        with patch.object(gmail, "DESKTOP_CLIENT_ID", ""):
            self.assertFalse(gmail.available())
            with self.assertRaises(gmail.GmailError):
                gmail.connect()
            self.browser.assert_not_called()
        for config in ({"web": {"client_id": CLIENT_ID}},
                       {"installed": {"client_id": "not-google.invalid"}},
                       {"installed": {"client_id": CLIENT_ID, "client_secret": "\r\n"}}):
            self.client.write_text(json.dumps(config))
            self.assertFalse(gmail.available())
        self.client.write_text(json.dumps({"installed": {
            "client_id": CLIENT_ID, "client_secret": "local-test-only",
            "token_uri": "https://example.invalid", "auth_uri": "https://example.invalid"}}))
        self.assertTrue(gmail.available())
        self.assertEqual(gmail.check(self.account), USER)
        self.assertEqual(query(self.calls[0][1].decode())["client_secret"], "local-test-only")
        self.assertEqual(self.calls[0][0], gmail._TOKEN)

    def test_partial_consent_and_expired_token(self):
        self.replies[gmail._TOKEN][1]["scope"] = gmail._EMAIL
        with self.assertRaises(gmail.ReconnectRequired):
            gmail.send(self.account, TARGET, message)
        self.assertEqual([e for e, _ in self.calls], [gmail._TOKEN])
        self.replies[gmail._TOKEN] = [400, {"error": "invalid_grant", "debug": REFRESH}]
        with self.assertRaises(gmail.ReconnectRequired) as error:
            gmail.check(self.account)
        self.assertNotIn(REFRESH, str(error.exception))
        self.assertFalse(self.browser.called)

    def test_wrong_or_unverified_account_stops_before_mail(self):
        for email, verified in (("someone@example.invalid", True), (USER, False)):
            self.replies[gmail._PROFILE] = [200, {"email": email, "verified_email": verified}]
            with self.assertRaises(gmail.ReconnectRequired):
                gmail.send(self.account, TARGET, message)
        with self.assertRaises(gmail.ReconnectRequired):
            gmail.check(dict(self.account, client_id="other"))
        self.assertNotIn(gmail._SEND, [e for e, _ in self.calls])

    def test_single_recipient(self):
        with self.assertRaises(gmail.GmailError):
            gmail.send(self.account, TARGET + "\nBcc: copy@example.invalid", message)
        self.assertFalse(self.calls)
        for header in ("Bcc", "Cc", "Resent-To"):
            def altered(sender, recipient):
                mail = message(sender, recipient)
                mail[header] = "copy@example.invalid"
                return mail
            with self.assertRaises(gmail.GmailError):
                gmail.send(self.account, TARGET, altered)
        self.assertNotIn(gmail._SEND, [e for e, _ in self.calls])

    def test_uncertain_delivery_does_not_retry(self):
        for status, reply in ((500, {}), (408, {}), (200, {}), (200, b"not-json"),
                              (200, TimeoutError(REFRESH)), (200, http.client.RemoteDisconnected())):
            self.calls.clear()
            self.replies[gmail._SEND] = [status, reply]
            with self.assertRaises(gmail.DeliveryUncertain) as error:
                gmail.send(self.account, TARGET, message)
            self.assertIsInstance(error.exception, TimeoutError)
            self.assertNotIn(REFRESH, str(error.exception))
            self.assertEqual(sum(e == gmail._SEND for e, _ in self.calls), 1)

    def test_no_redirect_or_error_leaks(self):
        for code in (301, 307, 400, 403, 429):
            self.calls.clear()
            self.replies[gmail._TOKEN] = [code, {"debug": REFRESH}]
            with self.assertRaises(gmail.GmailError) as error:
                gmail.check(self.account)
            self.assertNotIn(REFRESH, str(error.exception))
            self.assertEqual([e for e, _ in self.calls], [gmail._TOKEN])
        with self.assertRaises(gmail.GmailError):
            gmail._request(("example.invalid", "/"), access=BEARER)


if __name__ == "__main__":
    unittest.main()
