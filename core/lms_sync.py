"""Browser-only orchestration for the fixed Moodle, Canvas and eeclass sites."""
from __future__ import annotations

from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import re
import time

from playwright.sync_api import Error as BrowserError
import campus_tw as campus
import collector
import lms_portal
import portal
import subscriber as sub
from service import Cancelled, Problem

_LOGIN = re.compile(r"/(?:login|sign_in|signin|sso|auth|oauth2?|cas|mfa|verify|saml)(?:[./]|$)", re.I)
_GUEST = ('input[type=password]:visible, form.loginform:visible, .login-form:visible, '
          'a.btn-login:visible, .logininfo a[href*="/login/index.php"]:visible, '
          'body.notloggedin .logininfo:visible, body.guestuser:visible')


def _path(tab):
    if not campus.matches(tab.url):
        return None
    return urlsplit(tab.url).path.rstrip("/") or "/"


def _guest(tab, path):
    return not path or bool(_LOGIN.search(path)) or bool(tab.locator(_GUEST).count())


def courses_page(page, interactive, cancel, progress=None):
    """Never read the login form, submit a challenge, or scrape the SSO domain."""
    target = campus.courses_url()
    desired = urlsplit(target).path.rstrip("/")
    allowed = {desired, "/my/index.php"} if desired == "/my" else {desired}
    if campus.platform() == "eeclass":
        allowed.add("/dashboard/index")
    deadline = time.monotonic() + (600 if interactive else 65)
    last = None

    def notify(msg):
        nonlocal last
        if progress and msg != last:
            progress(msg)
        last = msg

    def visit(tab):
        response = tab.goto(target, wait_until="domcontentloaded", timeout=35000)
        if response and response.status == 401 and not interactive:
            raise portal.LoginRequired()
        if response and response.status >= 400 and response.status != 401:
            raise Problem("教學平台暫時無法開啟課程頁，請稍後再試。")

    try:
        visit(page)
    except BrowserError as error:
        if not interactive or "ERR_ABORTED" not in str(error):
            raise Problem("無法開啟學校的課程頁，請檢查網路和校方服務。") from None

    # The target may survive an SSO round trip, or the school may send the
    # student to a dashboard instead. Let them finish in any dedicated tab.
    next_try, redirects = 0, 0
    while time.monotonic() < deadline:
        if cancel.is_set():
            raise Cancelled()
        tabs = [t for t in page.context.pages if not t.is_closed()]
        if not tabs:
            raise Problem("登入視窗已關閉，請重新登入。")
        try:
            tabs[-1].wait_for_timeout(280)
            candidates = []
            for tab in reversed(tabs):
                path = _path(tab)
                if not _guest(tab, path):
                    candidates.append((tab, path))
            for tab, path in candidates:
                if path not in allowed:
                    continue
                notify("已開啟 "+campus.label()+"，正在讀取修課清單…")
                try:
                    return lms_portal.discover(tab, timeout=25)
                except portal.LoginRequired:
                    if not interactive:
                        raise
                except RuntimeError:
                    if _guest(tab, _path(tab)):
                        if not interactive:
                            raise portal.LoginRequired() from None
                        continue
                    raise Problem("未能確認完整的修課清單，請在「我的課程」顯示全部課程後重試。舊資料已保留。") from None
            if not interactive and not candidates:
                raise portal.LoginRequired()
            if time.monotonic() >= next_try and redirects < 3:
                for tab, path in candidates:
                    if path in allowed:
                        continue
                    if path in {"/", "/my", "/my/index.php", "/dashboard", "/dashboard/index",
                                "/index.php", "/home", "/profile"} or tab.locator(
                            'a[href*="/my/courses.php"]:visible, a[href="/courses"]:visible, '
                            'a[href="/dashboard"]:visible, a[href*="/login/logout.php"]:visible').count():
                        redirects += 1
                        next_try = time.monotonic() + 8
                        notify("登入後正在前往課程清單…")
                        visit(tab)
                        break
            elif not interactive and redirects:
                raise Problem("未到達修課清單，請確認校方網站與登入狀態。")
            if interactive:
                notify("請在課讀開啟的 Chrome 完成學校登入。若仍未出現課程，請在該視窗開啟修課清單。")
        except BrowserError:
            if not interactive:
                raise
    raise Problem("等待課程清單逾時，請重新登入。")


def _aid(cid, key):
    """Stable numeric key compatible with the existing offline note engine."""
    if not isinstance(key, str) or not 0 < len(key) <= 2048:
        raise ValueError("教材識別碼無效")
    digest = hashlib.sha256(f"{campus.origin()}\n{cid}\n{key}".encode()).digest()
    return str(100_000_000_000 + int.from_bytes(digest[:8], "big") % 900_000_000_000), digest.hex()


def _resource(href, cid):
    """Only normal course files. Never click URL activities, players or actions."""
    if not campus.matches(href) or len(href) > 2048:
        return False
    u = urlsplit(href)
    if u.fragment or '%' in u.path and re.search(r"%(?:2[fFeE]|5[cC]|00|25)",u.path):
        return False
    if any(segment in {".", ".."} for segment in u.path.split("/")):
        return False
    if campus.platform() == "moodle":
        if u.path == "/mod/resource/view.php":
            return bool(re.fullmatch(r"id=[0-9]{1,12}(?:&redirect=1)?", u.query))
        return bool(re.fullmatch(r"/pluginfile\.php/[0-9]+/mod_(?:resource|folder)/content(?:/[0-9]+)?/.+",
                                 u.path) and u.query in ("", "forcedownload=1"))
    if campus.platform() == "canvas":
        return bool(re.fullmatch(rf"/(?:courses/{cid}/files/[0-9]{{1,12}}(?:/download)?|files/[0-9]{{1,12}}/download)", u.path)
                    and u.query in ("", "download_frd=1", "download=1"))
    if campus.platform() == "eeclass":
        return bool(re.fullmatch(r"/(?:course/)?(?:file|media|attachment|document|material|resource|video)/(?:download/)?[0-9]{1,12}(?:/download)?/?", u.path)
                    and not u.query)
    return False


def _receive(page, cid, href, folder, aid, kind):
    if not _resource(href, cid):
        return None
    # Use a separate same-profile tab so a non-download response can never
    # replace the course list. No API tokens, stream URLs or cookie export.
    tab = page.context.new_page()
    try:
        downloads = []
        tab.on("download", lambda event: downloads.append(event))
        school = campus.origin()
        def policy(route):
            req = route.request
            if req.method == "GET" and req.is_navigation_request() and campus.matches(req.url, _origin=school):
                route.fallback()
            else:
                route.abort()
        tab.route("**/*", policy)
        def visit(target):
            try:
                res = tab.goto(target, wait_until="domcontentloaded", timeout=25000)
            except BrowserError as err:
                if "download" not in str(err).lower() and "ERR_ABORTED" not in str(err):
                    raise
                if not downloads:
                    with suppress(BrowserError):
                        tab.wait_for_event("download", timeout=2500)
                return
            if res and res.status == 401:
                raise portal.LoginRequired()
            if campus.matches(tab.url) and _LOGIN.search(urlsplit(tab.url).path):
                raise portal.LoginRequired()
        visit(href)
        if not downloads and campus.matches(tab.url) and campus.platform() == "moodle":
            # A Moodle resource wrapper may expose a dedicated download link.
            choices = tab.locator('main a[download][href]:visible, [role=main] a[href*="forcedownload=1"]:visible').all()
            links = {a.evaluate("el=>el.href") for a in choices}
            if len(links) == 1:
                target = links.pop()
                if target != href and _resource(target, cid):
                    visit(target)
        if len(downloads) != 1 or not campus.download_allowed(downloads[0].url):
            return None
        download = downloads[0]
        suffix = collector.file_kind(download.suggested_filename, kind)
        if collector.save_download(download, folder, aid, kind):
            return folder / (aid + suffix)
        return None
    finally:
        with suppress(BrowserError):
            tab.close()


def _source(cid, item):
    # Store navigable course locations only. Omit tracking, temporary signatures
    # and raw attachment links even when an attachment is downloaded successfully.
    source = campus.course_url(cid)
    key = item["key"]
    if campus.platform() == "moodle" and re.fullmatch(r"(?:resource|url|folder):[0-9]{1,12}", key):
        return source + "#module-" + key.split(":")[1]
    if campus.platform() == "canvas" and re.fullmatch(r"file:[0-9]{1,12}", key):
        return source + "/files/" + key.split(":")[1]
    return source


def scan(page, root, cid):
    if not re.fullmatch(r"[0-9]{1,12}", cid) or campus.platform() == "tronclass":
        raise ValueError("無效的課程")
    root = Path(root)
    folder = root/"inbox"/cid
    if any(f.is_symlink() for f in (root,root/"cache",folder.parent,folder)):
        raise ValueError("教材路徑異常")
    journal = root/"cache"/f"portal-{cid}.json"
    state = sub.load(journal, {})
    prior = sub.load(sub.catalog_file(root, cid), {}).get("items", {})
    try:
        items = lms_portal.materials(page,cid)
    except portal.LoginRequired:
        raise
    except RuntimeError:
        raise Problem("找不到可辨識的教材，請確認課程權限與教材頁面。已保留原有資料。") from None
    if not items or len(items) < len(prior) * .75:
        raise Problem("無法確認教材清單完整，保留原有資料。")
    keys = state.get("keys", {})
    sources, rows = {}, []
    for item in items:
        aid, fingerprint = _aid(cid, item["key"])
        if aid in sources or keys.setdefault(aid, fingerprint) != fingerprint:
            raise Problem("偵測到重複教材識別碼，已保留舊資料。")
        row = [aid, item["module"].strip(), item["kind"], item["title"].strip()]
        if item.get("video"):
            row.append(sub.video_id(item["video"]))
        sources[aid] = _source(cid,item)
        rows.append(row)
    sub.cleanrows(rows)
    folder.mkdir(exist_ok=True, parents=True, mode=0o700)
    missing = 0
    existing = {f.stem for f in folder.iterdir() if not f.is_symlink() and f.is_file()}
    for item, row in zip(items, rows):
        aid, module, kind, title = row[:4]
        href = item.get("download")
        if aid in existing or not href:
            continue
        try:
            f = _receive(page, cid, href, folder, aid, kind)
            if not f:
                missing += 1
                continue
            sub.save(root/"cache"/f"receipt-{cid}-{f.name}.json", dict(
                key=sub.source_key(f), title=title, module=module, video=item.get("video") or "",
                label=campus.label()+" 可下載附件", url=sources[aid]))
        except (BrowserError, OSError, ValueError):
            missing += 1
    issues = ([f"{missing} 份附件未取得可用的下載檔案，請至待核對清單確認。"] if missing else [])
    sub.save(journal, dict(checked=sub.now(), issues=issues, sources=sources, keys=keys))
    return rows
