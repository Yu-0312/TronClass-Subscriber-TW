"""Read the signed-in TronClass student UI with synchronous Playwright.

The caller owns the dedicated profile, login and catalog commit. Only a newly
listed lecture may be opened, with explicit opt-in and a durable pre-click claim.
"""
from __future__ import annotations

from contextlib import suppress
try:
    import fcntl
except ImportError:
    from windows_tw import fcntl
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError, Page

import activity_link_tw as links
import campus_tw as campus
import collector
import subscriber as s

_PAGER = ".list-pager .pager-button, .user-courses .pagination :is(a,button,li.active > span)"
_SCANNER = Path(__file__).with_name("scan_sources.js")
_LOGIN = "請在課讀登入學校的 TronClass 後重試。"


def __getattr__(name):
    """Compatibility for callers using portal.HOST or portal.COURSES_URL."""
    if name == "HOST":
        return campus.origin()
    if name == "COURSES_URL":
        return campus.courses_url()
    raise AttributeError(name)


class LoginRequired(RuntimeError):
    """The app should return to its interactive sign-in flow."""


# Card and table views. Extract course title links only, never the entire row.
_COURSES = r"""({origin, pager}) => {
  function visible(e) {
    const b = e.getBoundingClientRect();
    if (!b.width || !b.height) return false;
    for (let p=e; p; p=p.parentElement) {
      const s=getComputedStyle(p);
      if (p.hidden || p.getAttribute('aria-hidden')==='true' ||
          s.opacity==='0' || s.visibility!=='visible' || s.display==='none') return false;
    }
    return true;
  }
  const rows = [], numbers = [];
  const titles = [
    '.user-courses :is(.courses .course,.course-title,.course-card,.course-list tr,.course-list .course-item) :is(.course-name a[href],a.course-name[href])',
    '.user-courses :is(.course-card,.courses .course,.course-list tr,.course-list .course-item) a.course-title[href]'
  ];
  for (const a of document.querySelectorAll(titles.join(','))) {
    if (!visible(a) || a.closest('.recommend,.recommendations,.related,.description,.sidebar,.comment,.discussion,[contenteditable=true]')) continue;
    let u;
    try { u = new URL(a.href); } catch { continue; }
    const m=u.pathname.match(/^\/course\/([0-9]{1,12})(?:\/content)?\/?$/);
    const name=a.innerText.trim().replace(/\s+/g, ' ');
    if (m && u.origin===origin && !u.username && !u.password &&
        name && name.length<=480 && !name.includes('{{')) rows.push({id:m[1],name});
  }
  let active=1, next=false;
  for (const e of document.querySelectorAll(pager)) {
    if (!visible(e)) continue;
    const t=e.innerText.trim();
    if (e.closest('.active,[aria-current=page]') && /^\d+$/.test(t)) active=Number(t);
    if (e.closest('.disabled,[disabled],[aria-disabled=true]')) continue;
    if (/^\d+$/.test(t)) numbers.push(Number(t));
    if (/^(?:下一[頁页]|Next)\s*[>›»]?$/i.test(t)) next=true;
  }
  return {rows,active,numbers,next};
}"""


def _school(page: Page, path: str) -> None:
    u = urlsplit(page.url)
    if not campus.matches(page.url):
        raise RuntimeError("頁面已離開指定的 TronClass 站台，無法確認登入狀態。")
    if (re.search(r"/(?:login|signin|sign_in)(?:/|$)", u.path, re.I) or
            page.locator('form[action*="login"]:visible, input[type=password]:visible, '
                         '.login-form:visible, .login-page:visible').count()):
        raise LoginRequired(_LOGIN)
    if u.path.rstrip("/") != path:
        raise RuntimeError("未停留在指定的 TronClass 頁面，請確認權限。")


def _stable(page, path, expression, deadline, ready, arg=None):
    """Wait for rendered data, ignoring old Angular rows during page switches."""
    previous, since = None, 0
    while time.monotonic() < deadline:
        try:
            _school(page, path)
            value = page.evaluate(expression, arg)
        except BrowserError as exc:
            if "context was destroyed" not in str(exc).lower():
                raise
            previous = None
            continue
        if value != previous:
            previous, since = value, time.monotonic()
        elif ready(value) and time.monotonic() - since >= 0.4:
            _school(page, path)
            return value
        page.wait_for_timeout(120)
    _school(page, path)
    raise RuntimeError("等待 TronClass 清單載入逾時，已保留原資料。")


def discover(page: Page, timeout=30) -> list[dict]:
    """Read every visible course page, starting on the signed-in course list."""
    deadline = time.monotonic() + timeout
    desired, old = None, None
    result, visited = {}, set()
    for _ in range(100):
        state = _stable(page, "/user/courses", _COURSES, deadline,
                        lambda v: v["rows"] and (desired is None or v["active"] == desired)
                        and v["rows"] != old, {"origin": campus.origin(), "pager": _PAGER})
        n = state["active"]
        # A restored app window can be on page 2 even after a successful login.
        if desired is None and n != 1:
            if 1 not in state["numbers"]:
                raise RuntimeError("請從課程列表第一頁重新同步。")
            desired = 1
        else:
            if n in visited:
                raise RuntimeError("課程分頁重複，請重新同步。")
            visited.add(n)
            for row in state["rows"]:
                result.setdefault(row["id"], row)
            desired = n + 1
            if desired not in state["numbers"] and not state["next"]:
                return list(result.values())
        old = state["rows"]
        label = (re.compile(rf"^\s*{desired}\s*$") if desired in state["numbers"]
                 else re.compile(r"^\s*(?:下一[頁页]|Next)\s*[>›»]?\s*$", re.I))
        control = page.locator(f":is({_PAGER}):visible").filter(has_text=label)
        if control.count() != 1 or not control.evaluate(r"""e => {
          if (e.closest('.disabled,[disabled],[aria-disabled=true]')) return false;
          const a = e.closest('a[href]') || e.querySelector('a[href]');
          if (!a || /^javascript:void\(0\);?$/.test(a.getAttribute('href'))) return true;
          const u = new URL(a.href);
          return !u.username && !u.password && u.origin === location.origin &&
                 /^\/user\/courses\/?$/.test(u.pathname);
        }"""):
            raise RuntimeError("無法確認課程分頁位置。")
        control.click(timeout=4000)
    raise RuntimeError("課程分頁數超出上限。")


def _content(page, cid, minimum=1):
    path = f"/course/{cid}/content"
    response = page.goto(campus.origin() + path, wait_until="domcontentloaded", timeout=45000)
    if response and response.status == 401 and campus.matches(page.url):
        raise LoginRequired(_LOGIN)
    if response and response.status >= 400:
        raise RuntimeError(f"課程清單目前無法使用（HTTP {response.status}）。")
    rows = _stable(page, path, _SCANNER.read_text("utf-8"), time.monotonic() + 30,
                   lambda value: len(value) >= minimum)
    s.cleanrows(rows)
    return rows


# A direct conflict in a card must not be resolved by clicking it. Only an
# ordinary TronClass title without a visible external destination is a visit candidate.
_SAFE_TITLE = r"""(a, args) => {
  const [cid, aid, title] = args;
  const card = a.closest('.learning-activity');
  if (!card || card.id !== 'learning-activity-'+aid ||
      a.innerText.trim() !== title ||
      card.querySelector('.activity-icon i')?.title !== '線上連結') return false;
  if (a.closest('.comment,.discussion,.description,.related,[aria-hidden=true]')) return false;
  const href = (a.getAttribute('href') || '').trim();
  if (href && href !== '#' && !/^javascript:void\(0\);?$/.test(href)) {
    const u = new URL(href, location.href);
    if (u.origin !== location.origin || u.username || u.password ||
        u.pathname !== '/course/'+cid+'/learning-activity' || u.hash !== '#/'+aid) return false;
  }
  return !Array.from(card.querySelectorAll('iframe[src], a[href], .activity-source, .web-link, .activity-link, .external-link, .material-link, .courseware-link, .video-link'))
    .some(x => x!==a && x.getBoundingClientRect().height>0 &&
          !x.closest('.attachment-operations'));
}"""


def _destination(tab, cid, aid):
    """Read only the direct browser destination or a scoped TronClass resource."""
    raw = tab.url
    u = urlsplit(raw)
    if not campus.matches(raw):
        try:
            return links.youtube(raw)
        except ValueError:
            return None
    if u.path.rstrip("/") == f"/course/{cid}/content":
        matches = [r for r in tab.evaluate(_SCANNER.read_text("utf-8"))
                   if r[0] == aid and len(r) == 5]
        return matches[0][4] if len(matches) == 1 else None
    base = f"/course/{cid}/learning-activity"
    if u.path.rstrip("/") not in (base,base+"/full-screen") or u.fragment != "/" + aid:
        return None
    _school(tab,u.path.rstrip("/"))
    candidates = tab.locator(
        ".activity-source a[href]:visible, a.activity-link[href]:visible, "
        ".web-link a[href]:visible, a.web-link[href]:visible, "
        ".activity-player iframe[src]:visible, .video-player iframe[src]:visible, "
        ".web-link iframe[src]:visible, "
        ".activity-content-bd.web-link-box .operations a.open-link-button[href]:visible"
    ).evaluate_all("""els => els.filter(e => !e.closest(
       '.discussion,.comment,.recommend,.related,.description,.sidebar,[hidden],[aria-hidden=true],.learning-activity'
       ) && getComputedStyle(e).opacity !== '0').map(e => [e.tagName,
       e.getAttribute(e.tagName==='IFRAME'?'src':'href')])""")
    ids = set()
    for tag, url in candidates:
        try:
            vid = links.youtube(url)
        except ValueError:
            return None
        if tag == "IFRAME" and urlsplit(url).path.rstrip("/") != "/embed/" + vid:
            return None
        ids.add(vid)
    return ids.pop() if len(ids) == 1 else None


def _open_once(page, title, cid, aid):
    """Only tabs created by this click can provide evidence. No title search."""
    popups = []
    def record(tab):
        popups.append(tab)
    page.on("popup", record)
    try:
        title.click(timeout=4000, no_wait_after=True)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            page.wait_for_timeout(180)
            if len(popups) > 1:
                return None
            try:
                # Full-screen activities can leave a blank popup while the source
                # opens in the original tab. A second nonblank source must agree.
                target=popups[0] if popups and not popups[0].is_closed() and popups[0].url not in ("","about:blank") else page
                if target.is_closed():
                    return None
                vid = _destination(target, cid, aid)
                if target != page and not page.is_closed() and page.url.rstrip("/") != campus.origin()+f"/course/{cid}/content":
                    if _destination(page,cid,aid)!=vid:return None
                if vid:
                    return vid
            except BrowserError:
                if page.is_closed():
                    raise
        return None
    finally:
        page.remove_listener("popup", record)
        for tab in popups:
            with suppress(BrowserError):
                tab.close()


def _attachments(page, root, cid, row, previous, state, journal):
    aid, mod, kind, title = row[:4]
    if kind == "參考檔案" and not re.search(r"pdf|ppt[x]?|powerpoint|slides?|講義|投影片|簡報|教材|字幕|srt|vtt", title, re.I):
        # Course titles can be just a chapter. Do not expand arbitrary activities.
        links=page.locator("#learning-activity-"+aid+" .attachment-operations a[href]:visible")
        eligible=links.evaluate_all("""els=>els.some(a=>/[.](?:pptx?|pdf)(?:[?#]|$)/i.test(a.getAttribute('download')||'') ||
                 /[.](?:pptx?|pdf)(?:[?#]|$)/i.test(a.getAttribute('href')||''))""")
        if not eligible:return
    if re.search(r"測驗|作業|點名|簽到|考試|問卷|評量|繳交|quiz|attendance|assignment", title, re.I):
        return
    folder = root / "inbox" / cid
    if folder.parent.is_symlink() or folder.is_symlink():
        raise ValueError("附件目錄不允許符號連結。")
    if state["attachments"].get(aid) == [mod, title] and any(folder.glob(aid + ".*")):
        return
    card = page.locator("#learning-activity-" + aid)
    if card.count() != 1:
        return
    badge = card.locator(".completeness").first
    if badge.count():
        desc = badge.get_attribute("title") or ""
        if ("完成指標" in desc and "已完成" not in desc) or "未完成" in desc:
            return
    controls = card.locator(".attachment-operations a[href]:visible")
    if not controls.count():
        expand = card.get_by_text("查看檔案", exact=True)
        if expand.count() != 1 or not expand.is_visible() or expand.evaluate(
                """e=>!!e.closest('.comment,.discussion,.description,a[href],.title') ||
                (!!e.closest('.activity-title') && !e.matches('.activity-title > .expand-collapse-attachments'))"""):
            return
        expand.click(timeout=3500)
        controls.first.wait_for(state="visible", timeout=4000)
    for button in controls.all():
        meta = button.evaluate("""(a,aid) => {
          if (a.closest('.learning-activity')?.id !== 'learning-activity-'+aid ||
              a.closest('.comment,.discussion,.description,[aria-hidden=true]')) return null;
          return [a.href, a.getAttribute('aria-label')||a.title||a.getAttribute('tipsy-literal')||a.getAttribute('original-title')||a.innerText,
                  a.hasAttribute('download')];
        }""", aid)
        if not meta or not collector.explicit_download(*meta):
            continue
        if urlsplit(meta[0]).path.rstrip("/") == f"/course/{cid}/content":
            continue
        with page.expect_download(timeout=20000) as event:
            button.click(timeout=5000)
        download = event.value
        if not collector.explicit_download(download.url, "下載", True):
            continue
        suffix = collector.file_kind(download.suggested_filename, kind)
        if not collector.save_download(download, folder, aid, kind):
            continue
        file = folder / (aid + suffix)
        prior = previous.get(aid, {})
        video = row[4] if len(row) == 5 else ""
        if not video and (prior.get("module"), prior.get("title"), prior.get("type")) == (mod, title, kind):
            video = prior.get("video", "")
        s.save(root / "cache" / f"receipt-{cid}-{file.name}.json", {
            "key": s.source_key(file), "title": title, "module": mod, "video": video,
            "label": "TronClass 可下載附件", "url": f"{campus.origin()}/course/{cid}/learning-activity#/{aid}"
        })
        state["attachments"][aid] = [mod, title]
        s.save(journal, state)


def _scan(page, root, cid, allow_visits):
    prior = s.load(s.catalog_file(root, cid), {}).get("items", {})
    rows = _content(page, cid, max(1, len(prior) * 0.75))
    path = f"/course/{cid}/content"
    journal = root / "cache" / f"portal-{cid}.json"
    state = s.load(journal, {"seen": [], "visits": {}, "attachments": {}})
    state["issues"] = []
    seen = set(state["seen"]) | set(prior)
    claims = state["visits"]
    for row in rows:
        aid, mod, kind, title = row[:4]
        claim = claims.get(aid, {})
        if len(row) == 4 and claim.get("row") == row and claim.get("video"):
            row.append(s.video_id(claim["video"]))
        # Never revisit an old, disappeared or pending activity. Persist before
        # the actual gesture so a crash or a network error cannot repeat it.
        if (allow_visits is not True or not prior or len(row) != 4 or aid in seen or
                aid in claims or kind != "線上連結" or not links.lecture(mod, title) or
                re.search(r"下載|檔案|\.pdf\b|\.docx?\b|\.xlsx?\b|解答|作答|繳交|填表|評量|考卷|問答|測試|test\b|homework", title, re.I) or
                (root / "data" / cid / aid).exists()):
            continue
        _school(page, path)
        target = page.locator(f"#learning-activity-{aid} .activity-title .title:visible")
        if target.count() != 1 or not target.evaluate(_SAFE_TITLE, [cid, aid, title]):
            continue
        claim = claims[aid] = {"row": row.copy(), "time": s.now()}
        s.save(journal, state)
        try:
            vid = _open_once(page, target, cid, aid)
        except BrowserError:
            vid = None
        if vid:
            claim["video"] = vid
            row.append(vid)
        else:
            state["issues"].append(f"{aid} 已開啟一次，無法確認影片來源。")
        s.save(journal, state)
        if page.url.rstrip("/") != campus.origin() + path:
            restored = _content(page, cid, max(1, len(rows) * 0.75))
            if [r[:4] for r in restored] != [r[:4] for r in rows]:
                raise RuntimeError("章節在掃描中變更，請重新同步。")
    state["seen"] = sorted(seen.union(r[0] for r in rows))
    state["checked"] = s.now()
    s.save(journal, state)
    _school(page, path)
    for row in rows:
        try:
            _attachments(page, root, cid, row, prior, state, journal)
        except (BrowserError, ValueError, OSError):
            state["issues"].append(f"{row[0]} 附件未儲存，請確認下載權限或檔案格式。")
            _school(page, path)
    _school(page, path)
    s.save(journal, state)
    return rows


def scan(page: Page, root: Path, cid: str, allow_visits=False) -> list[list[str]]:
    """Return four catalog fields plus a verified YouTube ID when available.

    The caller commits the returned snapshot with subscriber.sync(..., full=True).
    """
    root, cid = Path(root), str(cid)
    if not re.fullmatch(r"[0-9]{1,12}", cid):
        raise ValueError("無效的課程編號。")
    if campus.platform() != "tronclass":
        from lms_sync import scan as school_scan
        return school_scan(page, root, cid)
    cache = root / "cache"
    if cache.is_symlink():
        raise ValueError("快取目錄不允許符號連結。")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (cache / f"portal-{cid}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _scan(page, root, cid, allow_visits)

