"""Login-expiry alerts. Only the app holding Service.claim() may change delivery state."""
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html import escape
import smtplib
import time

import smart_tw
import campus_tw as campus
from service import store

SUBJECT = "課讀｜請重新登入 TronClass"
INTRO = "課讀已暫停讀取新教材。你的選課、更新時間和既有筆記都已保留。"
STEPS = (
    "在設定同步的電腦上開啟「課讀」，按下該校的登入按鈕。",
    "在課讀開啟的 Chrome 視窗完成校方驗證，等候「我的課程」載入。",
    "回到課讀確認選課，按「立即同步」補抓新教材，或等下次已排定的同步。"
)
SAFETY = "只在校方登入頁輸入帳號、密碼與驗證碼。請勿回信提供登入資料。"
MAX_ATTEMPTS = 3


def preview():
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(STEPS, 1))
    return dict(subject=SUBJECT.replace("TronClass", campus.label()), body=f"{INTRO}\n\n{steps}\n\n{SAFETY}")


def compose(sender, receiver):
    mail = EmailMessage()
    mail["Subject"] = preview()["subject"]
    mail["From"], mail["To"] = sender, receiver
    mail["Date"] = formatdate(localtime=True)
    mail["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    mail.set_content(preview()["body"])
    steps = "".join('<li style="padding:4px 0">' + escape(s) + "</li>" for s in STEPS)
    mail.add_alternative(
        '<!doctype html><html lang="zh-Hant"><body style="background:#f5f6f2;margin:0;padding:18px">'
        '<div style="max-width:520px;margin:auto;background:#fff;border:1px solid #dae6de;'
        'border-radius:16px;padding:24px;color:#163b31;font:16px/1.7 sans-serif">'
        '<strong style="color:#087354">課讀　同步提醒</strong>'
        '<h1 style="font-size:23px;margin:10px 0">請重新登入 ' + escape(campus.label()) + '</h1>'
        '<p>' + escape(INTRO) + '</p><ol style="padding-left:1.4em">' + steps + '</ol>'
        '<p style="border-top:1px solid #dae6de;padding-top:12px;font-size:13px;color:#526d62">'
        + escape(SAFETY) + '</p></div></body></html>', subtype="html")
    return mail


def expire(app):
    """Record a confirmed transition before sending. Never turn a logout into an alert."""
    prefs = app.prefs()
    if not prefs["logged_in"] or app.cancel.is_set():
        return ""
    prefs.update(logged_in=False, login_notice={"status":"pending", "attempts":0})
    store(app.config, prefs)
    return retry(app)


def retry(app):
    """Retry on an existing schedule only. Do not start a timer or open a browser."""
    prefs = app.prefs()
    state = prefs.get("login_notice") or {}
    if prefs["logged_in"] or not state:
        return ""
    phase = state.get("status")
    if phase == "sent":
        return " 已寄出登入提醒。"
    if phase in ("sending", "uncertain"):
        return " 無法確認登入提醒是否寄達，請檢查信箱，課讀不會自動重寄。"
    if phase == "failed":
        return " 登入提醒寄送失敗，請檢查 Email 設定。"
    now = int(time.time())
    tries = state.get("attempts", 0)
    if phase != "pending" or tries >= MAX_ATTEMPTS:
        return ""
    if now < state.get("retry_at", 0):
        return " 登入提醒尚未寄出，將在後續排程重試。"

    def mark(status, attempts, retry_at=0):
        prefs["login_notice"] = dict(status=status, attempts=attempts, retry_at=retry_at)
        store(app.config, prefs)

    try:
        from extras_tw import load
        cfg = load(app.root)
        if cfg.get("login_alert_enabled") is not True:
            prefs.pop("login_notice", None)
            store(app.config, prefs)
            return ""
        # Persist before SMTP. A crash after DATA must not create a second email.
        mark("sending", tries+1)
        try:
            smart_tw.send_mail(cfg, compose)
        except (smtplib.SMTPServerDisconnected, TimeoutError):
            mark("uncertain", tries+1)
            return " 無法確認登入提醒是否寄達，請檢查信箱，課讀不會自動重寄。"
    except Exception:
        tries += 1
        if tries < MAX_ATTEMPTS and prefs["enabled"]:
            mark("pending", tries, now+900*tries)
            return " 登入提醒尚未寄出，將在後續排程重試。"
        mark("failed", tries)
        return " 登入提醒寄送失敗，請檢查 Email 設定。"
    mark("sent", tries+1)
    return " 已寄出登入提醒。"
