"""Google Desktop OAuth (PKCE) and Gmail send-only delivery for the local app.

The caller encrypts the returned account using extras_tw.save. No credentials,
message content or API response bodies are returned to the control panel.
Never include credentials, OAuth tokens or the local JSON file in a release.
"""
import base64
from contextlib import suppress
from email import policy
from email.message import EmailMessage
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit


# Public identifier of the publisher's installed-app client, when provisioned.
# Never put a client_secret here. Google desktop applications are public clients.
DESKTOP_CLIENT_ID = ""
_SCOPE = "https://www.googleapis.com/auth/gmail.send"
_EMAIL = "https://www.googleapis.com/auth/userinfo.email"
_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN = ("oauth2.googleapis.com", "/token")
_REVOKE = ("oauth2.googleapis.com", "/revoke")
_PROFILE = ("www.googleapis.com", "/oauth2/v2/userinfo")
_SEND = ("gmail.googleapis.com", "/gmail/v1/users/me/messages/send")
_LIMIT = 256 * 1024
_WAIT = 240
_UNCERTAIN = "無法確認 Gmail 是否已收下信件，請先查看寄件備份。"


class GmailError(RuntimeError):
    """Safe, localized messages only."""


class ReconnectRequired(GmailError):
    """Google authorization is missing, expired, revoked or mismatched."""


class DeliveryUncertain(TimeoutError):
    """A single Gmail POST may have succeeded. Do not retry automatically."""


def _client_path():
    import service
    return service.HOME / "gmail-desktop.json"


def _client():
    # No remote configuration or endpoints from the JSON file.
    client = {"client_id": DESKTOP_CLIENT_ID}
    path = _client_path()
    try:
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError
        if path.exists():
            if not path.is_file() or path.stat().st_size > 65536:
                raise ValueError
            client = json.loads(path.read_bytes())["installed"]
        cid = client["client_id"]
        secret = client.get("client_secret", "")
        if not re.fullmatch(r"\d{1,30}(?:-[A-Za-z0-9_-]{1,180})?\.apps\.googleusercontent\.com", cid):
            raise ValueError
        if not re.fullmatch(r"[A-Za-z0-9_.~-]{0,512}", secret):
            raise ValueError
    except (KeyError, AttributeError, ValueError, TypeError, RecursionError, OSError):
        raise GmailError("此版本沒有可用的 Google 桌面授權設定。") from None
    return {"client_id": cid, **({"client_secret": secret} if secret else {})}


def available():
    try:
        _client()
        return True
    except GmailError:
        return False


def _address(value):
    if (not isinstance(value, str) or not value.isascii() or len(value) > 254
            or not re.fullmatch(r"[\w.+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,63}", value)
            or value.startswith(".") or ".." in value or ".@" in value):
        raise GmailError("請確認 Gmail 寄件與收件地址。")
    return value


def _token_string(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\x21-\x7e]{1,8192}", value):
        raise ReconnectRequired("未取得有效的 Google 授權，請重新連結。")
    return value


def _request(endpoint, *, fields=None, access=None, payload=None):
    """Only fixed HTTPS origins. No redirects, cookies, proxies or retry loops."""
    if endpoint not in (_TOKEN, _REVOKE, _PROFILE, _SEND):
        raise GmailError("Google API 位址不正確。")
    host, path = endpoint
    headers = {"Accept": "application/json"}
    if access:
        headers["Authorization"] = "Bearer " + _token_string(access)
    if fields is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        payload = urlencode(fields).encode("ascii")
    elif payload is not None:
        headers["Content-Type"] = "application/json"
    connection = None
    submitted = False
    try:
        connection = http.client.HTTPSConnection(host, timeout=30, context=ssl.create_default_context())
        connection.connect()
        submitted = endpoint == _SEND
        connection.request("GET" if payload is None else "POST", path, payload, headers)
        response = connection.getresponse()
        status = response.status
        if submitted and (status >= 500 or status == 408):
            raise DeliveryUncertain(_UNCERTAIN)
        if status == 401:
            raise ReconnectRequired("Google 授權已失效，請重新連結 Gmail。")
        if status == 403:
            raise GmailError("Google 拒絕此操作，請確認 Gmail API、寄信權限或帳號限制。")
        if status == 429:
            raise GmailError("Google 暫時限制請求，請稍後再試。")
        if status != 200 and not (status == 400 and endpoint in (_TOKEN, _REVOKE)):
            raise GmailError("Google 無法處理請求，請檢查授權與寄信設定。")
        raw = response.read(_LIMIT + 1)
        if len(raw) > _LIMIT:
            raise ValueError
        if endpoint == _REVOKE and status == 200:
            return {}
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError
        if status == 400:
            error = result.get("error")
            if endpoint == _TOKEN and "client_secret" in str(result.get("error_description","")).lower():
                raise GmailError("Google 要求額外的桌面用戶端設定。請聯絡課讀發布者。")
            if error == "invalid_token" and endpoint == _REVOKE:
                return {}
            if error == "invalid_grant":
                raise ReconnectRequired("Google 授權已過期或撤銷，請重新連結 Gmail。")
            if error in ("invalid_client", "unauthorized_client"):
                raise GmailError("Google 未接受這個桌面用戶端，請向課讀發布者確認設定。")
            raise GmailError("Google 未接受授權要求，請重新連結。")
        if submitted and not (isinstance(result.get("id"), str) and result["id"]):
            raise DeliveryUncertain(_UNCERTAIN)
        return result
    except (GmailError, DeliveryUncertain):
        raise
    except (OSError, http.client.HTTPException, ValueError, TypeError, RecursionError):
        if submitted:
            raise DeliveryUncertain(_UNCERTAIN) from None
        raise GmailError("無法連線至 Google，請確認網路和系統時間。") from None
    finally:
        if connection is not None:
            with suppress(OSError):
                connection.close()


def _open_browser(url):
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", url], check=True, timeout=15,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif os.name == "nt":
        os.startfile(url)
    else:
        import webbrowser
        if not webbrowser.open(url):
            raise OSError


class _Loopback(HTTPServer):
    allow_reuse_address = False

    def get_request(self):
        sock, remote = super().get_request()
        sock.settimeout(2)
        return sock, remote

    def handle_error(self, request, client_address):
        pass  # A malformed local request must never log a callback URL.


class _Callback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _page(self, status, text):
        body = ("<!doctype html><html lang='zh-Hant'><meta charset='utf-8'>"
                "<title>課讀</title><h1>課讀</h1><p>" + text + "</p></html>").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        server = self.server
        try:
            url = urlsplit(self.path)
            values = parse_qs(url.query, keep_blank_values=True, max_num_fields=24)
            if (self.headers.get_all("Host") != [server.host] or url.path != "/"
                    or url.scheme or url.netloc or url.fragment
                    or len(values.get("state", [])) != 1
                    or not hmac.compare_digest(values["state"][0], server.state)
                    or values.get("iss", ["https://accounts.google.com"]) != ["https://accounts.google.com"]):
                raise ValueError
            if "error" in values:
                server.answer = False
                return self._page(400, "授權未完成，請回課讀確認。")
            code, = values["code"]
            if not re.fullmatch(r"[\x21-\x7e]{1,4096}", code):
                raise ValueError
        except (TypeError, KeyError, ValueError):
            return self._page(400, "無效的回應，請從課讀開啟 Google 授權。")
        server.answer = code
        self._page(200, "已收到 Google 回應，請關閉這個分頁並回課讀確認連結結果。")


def _authorize(client_id, verifier, progress):
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
    with _Loopback(("127.0.0.1", 0), _Callback) as server:
        server.state, server.answer = state, None
        server.host = "127.0.0.1:" + str(server.server_port)
        redirect = "http://" + server.host + "/"
        url = _AUTH + "?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
            "scope": _SCOPE + " " + _EMAIL, "access_type": "offline",
            "prompt": "select_account consent", "state": state,
            "code_challenge": challenge.decode("ascii").rstrip("="), "code_challenge_method": "S256",
        })
        progress("請在系統瀏覽器選擇 Google 帳號，允許授權後回到課讀。")
        _open_browser(url)
        deadline = time.monotonic() + _WAIT
        while server.answer is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise GmailError("Google 授權已逾時，請重新連結。")
            server.timeout = min(remaining, 1)
            server.handle_request()
        if not server.answer:
            raise GmailError("未完成 Google 授權。原有寄信設定不變。")
        return redirect, server.answer


def _identity(tokens, *, first=False):
    access = _token_string(tokens.get("access_token"))
    if str(tokens.get("token_type", "")).casefold() != "bearer":
        raise ReconnectRequired("Google 未傳回有效的授權，請重新連結。")
    if first or "scope" in tokens:
        scopes = tokens.get("scope", "")
        granted = set(scopes.split()) if isinstance(scopes, str) else set()
        if _SCOPE not in granted or not granted.intersection({_EMAIL, "email"}):
            raise ReconnectRequired("請重新連結並允許確認電子郵件地址和傳送郵件。")
    profile = _request(_PROFILE, access=access)
    if profile.get("verified_email") is not True:
        raise ReconnectRequired("無法確認 Google 電子郵件地址，請重新連結。")
    return _address(profile.get("email")), access


def connect(progress=lambda message: None):
    """Interactive only. The caller must persist the returned account encrypted."""
    client = _client()
    verifier = secrets.token_urlsafe(64)
    try:
        redirect, code = _authorize(client["client_id"], verifier, progress)
    except (OSError, subprocess.SubprocessError):
        raise GmailError("無法開啟系統瀏覽器或本機授權接收端，請重試。") from None
    tokens = _request(_TOKEN, fields={
        **client, "code": code, "grant_type": "authorization_code",
        "code_verifier": verifier, "redirect_uri": redirect})
    refresh = _token_string(tokens.get("refresh_token"))
    email, _ = _identity(tokens, first=True)
    return {"client_id": client["client_id"], "email": email, "refresh_token": refresh}


def _refresh(account):
    client = _client()
    if not isinstance(account, dict) or account.get("client_id") != client["client_id"]:
        raise ReconnectRequired("課讀的 Google 用戶端已更改，請重新連結 Gmail。")
    refresh = _token_string(account.get("refresh_token"))
    identity, access = _identity(_request(_TOKEN, fields={
        **client, "grant_type": "refresh_token", "refresh_token": refresh}))
    if identity != account.get("email"):
        raise ReconnectRequired("Google 回覆的帳號不一致，已停止寄信。請重新連結。")
    return identity, access


def check(account):
    """Exercise refresh and verified identity, without sending a test message."""
    return _refresh(account)[0]


def send(account, receiver, compose):
    """Only the local owner may authorise a recipient. Never retry the POST."""
    recipient = _address(receiver)
    sender, access = _refresh(account)
    message = compose(sender, recipient)
    if (not isinstance(message, EmailMessage) or message.get_all("From") != [sender]
            or message.get_all("To") != [recipient] or "Cc" in message or "Bcc" in message
            or any(name.lower().startswith("resent-") for name in message.keys())):
        raise GmailError("郵件標頭與授權帳號或收件人不一致，已停止寄信。")
    raw = message.as_bytes(policy=policy.SMTP)
    if len(raw) > 24 * 1024 * 1024:
        raise GmailError("郵件超過大小限制，請減少一次整理的課程數量。")
    payload = json.dumps({"raw": base64.urlsafe_b64encode(raw).decode("ascii")}).encode("ascii")
    _request(_SEND, access=access, payload=payload)


def disconnect(account):
    """Revoke remotely. The caller manages deletion of its encrypted account."""
    if not isinstance(account, dict):
        raise ReconnectRequired("尚未連結 Gmail。")
    _request(_REVOKE, fields={"token": _token_string(account.get("refresh_token"))})
