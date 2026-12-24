"""Read the student's rendered LMS pages, without credentials or private APIs.

The school registry selects the parser. Only the course index, course content,
and (when available) Canvas's Files list are visited here. Activity links and
download candidates remain data for the separate, consent-aware collector.
"""
from __future__ import annotations

import re
import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Error as BrowserError

import activity_link_tw as links
import campus_tw as campus
from portal import LoginRequired

_IDS = re.compile(r"[0-9]{1,12}")
_LOGIN = "請在課讀開啟的瀏覽器重新登入學校平台。"
_PARTIAL = "無法確認課程清單完整，請開啟「我的課程」後再試。"
_UNSAFE = re.compile(
    r"作業|點名|簽到|測驗|問卷|繳交|作答|互評|出席|投票|討論區|評量|"
    r"\b(?:quiz(?:zes)?|assignment|attendance|survey|homework|submission|exam)\b", re.I)
_VIDEO = re.compile(r"影片|影音|錄播|錄影|字幕|video|recording|[.](?:mp[34]|m4[av]|mov|webm|wav|srt|vtt)\b", re.I)
_DOC = re.compile(r"講義|簡報|投影片|\b(?:pdf|pptx?|powerpoint|slides?)\b", re.I)
_INDEX = {
    "moodle": {"/my", "/my/courses.php", "/my/index.php"},
    "canvas": {"/courses", "/dashboard", "/"},
    "eeclass": {"/dashboard", "/dashboard/index", "/user/course", "/user/courses", "/", "/index"},
}
_DOM = r"""({platform,mode}) => {
  const visible = e => {
    if (!e || !e.getClientRects().length || !e.getBoundingClientRect().height) return false;
    for(let p=e;p;p=p.parentElement){
      const s=getComputedStyle(p);
      if(p.hidden || p.getAttribute("aria-hidden")==="true" || s.opacity==="0" ||
         s.display==="none" || s.visibility!=="visible" || s.contentVisibility==="hidden") return false;
    }
    return true;
  };
  const text = x => (x || '').replace(/\s+/g,' ').trim();
  const excluded = [
    'aside','footer','.sidebar','.comment','.discussion','.description','.announcement',
    '.course-description','.modal','.recommend','.recommended','.related','.discussion-topic',
    '.widget-news','.course-news','.block_timeline','.block_calendar_month',
    '.future_enrollments','.past_enrollments','#past_enrollments_table','#future_enrollments_table',
    '[contenteditable=true]','.dimmed','.dimmed_text','.restricted','.availabilityinfo',
    '.disabled','[aria-disabled=true]','.muted-link','.modtype_label','.contentafterlink','.hiddenfromstudents','.locked','.locked_for_user','.unpublished',
    '.accesshide','.hidden','.quiz','.assignment','.survey','.forum','.attendance',
    '.modtype_forum','.modtype_assign','.modtype_quiz','.modtype_feedback','.modtype_choice'
  ].join(',');
  const safe = e => visible(e) && !e.closest(excluded);
  const named = (p, sel) => [...p?.querySelectorAll(sel)||[]].find(safe);
  if ([...document.querySelectorAll('input[type=password],.login-form,a.btn-login,body.guestuser,body.notloggedin .logininfo,form[action*="/login/"],.ic-Login')].some(visible))
    return {login:true};
  const rows=[];
  if(mode==='courses'){
    const selectors={
      moodle:'.block_course_overview, .block_myoverview, .block_course_list, [data-key="mycourses"], .block_navigation .mycourses, [data-region="myoverview"], [data-region="courses-view"], .course-card, .course-listitem, .course-summaryitem, #mycourses, .block_myprofile, .mycourses, .my-courses, .coursebox, .courses-view',
      canvas:'#my_courses_table, .ic-DashboardCard, .course-list-table, .DashboardCard, .ic-DashboardCard__box',
      eeclass:'.my-courses, .my-course, .myCourse, #myCourse, #my-course, #myCourses, .course-card, .course-list, .course-item, .courseList, .course-block, .course-title, .course-name, .course-box, .course-table, .course, .courseListView, .my-course-list, [data-role="my-courses"]'
    };
    for(const a of document.querySelectorAll('a[href]')){
      if(a.getAttribute('tabindex')==='-1' && a.closest('.course-card')?.querySelector('.coursename')) continue;
      if(!safe(a) || a.closest('.summary, .course-info-container .teachers, .teachers, .course-catalog, .course-search, .coursecategory, .recent-courses, .public-courses')) continue;
      const box=a.closest(selectors[platform]);
      if(!box && !(platform==='eeclass' && /^\/dashboard(\/|$)/.test(location.pathname) &&
                   a.closest('main,#main,#content,.dashboard,.panel-body,.box-body,.portlet-body,.courseListWrapper,.box-content'))) continue;
      if(platform==='moodle' && !a.matches('.coursename,.course-link,.aalink,[data-action="course-link"]') &&
         !a.closest('h2,h3,h4,h5,.coursename,.course-card,.course-listitem,.course-summaryitem,.course-title,.block_course_list,.block_course_overview,[data-key="mycourses"],.block_navigation .mycourses')) continue;
      if(platform==='canvas' && a.closest('thead,.course-list-table-row-invitation,.course-list-unpublished')) continue;
      const heading=named(a,'.ic-DashboardCard__header-title,.name,.course-name,.course-title,.coursename');
      const name=text(named(a,'.multiline[title]')?.title || heading?.innerText || a.innerText || a.title || a.getAttribute('aria-label') || a.querySelector('img')?.alt);
      if(name && name.length<=480 && !name.includes('{{')) rows.push([a.href,name]);
    }
    // Only consider the personal course block's next-page button.
    const pager=document.querySelectorAll('.block_myoverview [data-control="next"],[data-region="myoverview"] [data-control="next"],.block_myoverview .page-item.next,.course-list .pagination .next,#my_courses_table .pagination .next,.my-courses .pagination .next');
    const next=[...pager].find(e=>safe(e) && !e.closest('[disabled],.disabled,[aria-disabled=true]') &&
       !e.querySelector('[disabled],.disabled,[aria-disabled=true]'));
    const active=named(document,'.block_myoverview [data-region="paging-bar"] .page-item.active, .course-list .pagination .active');
    const number=Number(active?.innerText?.trim());
    return {rows,next:!!next,number:Number.isInteger(number) && number>0 ? number : null};
  }
  const cardSelectors={
    moodle:'li.activity,.activity-item,[data-for="cmitem"],.activityinstance,.activityname,.modtype_resource,.modtype_url',
    canvas:'.context_module_item,.ig-row,.ef-item-row,[role="row"],.files-table tr,.file-item,.file-row,.ef-directory .item',
    eeclass:'.material-item,.material-list tr,.media-list tr,.activity-item,.course-activity,.course-item,.course-material tr,.material-list li,.activity-list li,.media-item,.course-section li,.course-unit li,.module-item,.learning-activity,.resource-item,tr,li'
  };
  const sources={
    moodle:'.course-content,.course-content-list,[data-for="course_sectionlist"],#region-main,.activityinstance,.activityname',
    canvas:'#context_modules,.context_module,#modules,.context_module_item,.ef-directory,.ef-main,.ef-item-row,#files_view,.files-table,.file-item,.file-row,.files,[data-testid="files-table"],[role="grid"]',
    eeclass:'.material-list,.media-list,.course-material,.course-materials,.activity-list,.material-item,.activity-item,.course-activity,.course-item,.course-section,.course-unit,.learning-activity,.media-item,.course-content,.section-list,.activity-table,.resource-item,.course-chapter,.course-activities,.course-learning,#course-content,#courseMaterial,.course-schedule,main,#content,#main,.panel-body,.box-body'
  };
  const sectionSel='.section.course-section,.section.main,.course-section,[data-for="section"],.context_module,.chapter,.course-unit,.course-chapter,.section,.module,.panel';
  const titleSel='.sectionname,.section-title,.section-header h3,.section-title-text,.ig-header-title,.module-name,.header .name,.chapter-title,.panel-heading,.unit-title,h2,h3';
  const fileTabs=[];
  for(const a of document.querySelectorAll('a[href]')){
    if(!safe(a)) continue;
    if(platform==='canvas' && a.matches('a.files,a[href$="/files"],a[href$="/files/"]')) fileTabs.push(a.href);
    if(!a.closest(sources[platform]) || a.closest('nav,.actions-menu,.menu-actions,.activity-completion,.activity-description,.description-inner,.availability-block,.submission,.comment-list,.user-content,.forum-post,.answers,.course-announcement')) continue;
    const card=a.closest(cardSelectors[platform]) || a;
    if(platform==='moodle' && card===a && !a.matches('.aalink,.courselink,.activity-link,[download]')) continue;
    if(platform==='eeclass' && card===a && a.closest('main,#main,#content') &&
       !a.closest('.course-material,.media-list,.material-list,.activity-list,.course-content,.course-section,.course-activities')) continue;
    if (card.closest('[data-modname="assign"],[data-modname="quiz"],[data-modname="forum"],.Assignment,.Quiz,.DiscussionTopic,.ExternalTool,.moderated-grading')) continue;
    const types=[card.className,card.closest("[data-modname]")?.getAttribute("data-modname"),card.getAttribute('data-type'),card.getAttribute('data-module-type'),card.closest('.context_module_item,li.activity')?.className].join(' ');
    const indicator=text(a.getAttribute('aria-label')||a.title||a.innerText);
    const explicit=a.hasAttribute('download') || /^(?:下載(?:檔案|附件|教材|影片|字幕)?|download(?: file| attachment| video| captions)?)$/i.test(indicator);
    const sibling=explicit && card!==a ? named(card,'.ig-title,.name,.title,.ef-name-col a,.media-title,.activityname a,a[href]:not([download])') : null;
    const title=text(named(a,'.instancename,.title,.name,.media-title')?.innerText || sibling?.innerText ||
        a.getAttribute('download') || a.innerText || a.title || indicator);
    if(!title || title.length>480) continue;
    const section=a.closest(sectionSel);
    const mod=text(named(section,titleSel)?.innerText).slice(0,480);
    rows.push([a.href,title,mod,types,explicit]);
  }
  return {rows,fileTabs};
}"""


def _check_page(page, paths, cid=None):
    raw = page.url
    if not campus.matches(raw):
        raise LoginRequired(_LOGIN)
    u = urlsplit(raw)
    path = u.path.rstrip("/") or "/"
    if re.search(r"/(?:login|signin|sign_in|sso|auth|cas)(?:/|[.]php|$)", path, re.I):
        raise LoginRequired(_LOGIN)
    if path not in paths:
        raise RuntimeError("平台頁面已變更，請確認登入與課程權限。")
    if path == "/course/view.php" and cid is not None:
        query = parse_qs(u.query, keep_blank_values=True)
        if query.get("id") != [cid] or "section" in query:
            raise RuntimeError("不是所選的完整課程頁。")
    return path


def _render(page, paths, mode, deadline, cid=None, previous=None, allow_empty=False):
    """Do not commit a transient DOM while the LMS is replacing list entries."""
    last, since = None, time.monotonic()
    while time.monotonic() < deadline:
        _check_page(page, paths, cid)
        try:
            state = page.evaluate(_DOM, {"platform": campus.platform(), "mode": mode})
        except BrowserError as exc:
            if "context was destroyed" not in str(exc).lower():
                raise
            last = None
            continue
        if state.get("login"):
            raise LoginRequired(_LOGIN)
        # Ignore navigation and action links while cards or files are still loading.
        platform = campus.platform()
        if mode == "courses":
            state["rows"] = [row for row in state["rows"] if _course_id(row[0],platform)]
        else:
            state["rows"] = [row for row in state["rows"] if _entry(platform,cid,row)]
        if state != last:
            last, since = state, time.monotonic()
        elif state["rows"] and state["rows"] != previous and time.monotonic()-since >= .45:
            _check_page(page, paths, cid)
            return state
        elif allow_empty and not state["rows"] and time.monotonic()-since > 2.5:
            _check_page(page, paths, cid)
            return state
        page.wait_for_timeout(120)
    _check_page(page, paths, cid)
    raise RuntimeError(_PARTIAL if mode == "courses" else "教材頁尚未完整載入，已保留原資料。")


def _label(raw):
    # Never persist query strings copied into anchor text by a renderer.
    return re.sub(r"(?:https?://|www[.])\S+", lambda m: re.split(r"[?#]", m[0])[0], raw).strip()


def _course_id(href, platform):
    if not campus.matches(href):
        return None
    u = urlsplit(href)
    if platform == "moodle":
        ids = parse_qs(u.query, keep_blank_values=True).get("id", [])
        if u.path == "/course/view.php" and len(ids)==1 and _IDS.fullmatch(ids[0]):
            return ids[0]
        return None
    pattern = (r"/courses/([0-9]{1,12})/?" if platform == "canvas" else
               r"/course/(?:(?:index|home|view)/)?([0-9]{1,12})/?")
    found = re.fullmatch(pattern, u.path)
    return found[1] if found else None


def _next(page):
    # The element must be a real course pagination control, not an arbitrary link.
    selector = ('.block_myoverview [data-control="next"],[data-region="myoverview"] [data-control="next"],'
                '.block_myoverview .page-item.next,.course-list .pagination .next,'
                '#my_courses_table .pagination .next,.my-courses .pagination .next')
    for control in page.locator(selector).all():
        if not control.is_visible() or control.evaluate(
            "e => !!e.closest('[disabled],.disabled,[aria-disabled=true]') || !!e.querySelector('[disabled],.disabled,[aria-disabled=true]')"
        ):
            continue
        button = control if control.evaluate("e=>e.matches('button,a')") else control.locator("a,button")
        if button.count()!=1 or not button.is_visible():
            raise RuntimeError(_PARTIAL)
        href = button.get_attribute("href") or ""
        if not href.startswith("#") and href:
            href = button.evaluate("a=>a.href")
            if not campus.matches(href) or urlsplit(href).path != urlsplit(page.url).path:
                raise RuntimeError(_PARTIAL)
            if set(parse_qs(urlsplit(href).query, keep_blank_values=True)) - {"page","perpage","offset"}:
                raise RuntimeError(_PARTIAL)
        if button.evaluate("e=>!!e.closest('form,[contenteditable=true],.description,.comment,.discussion')"):
            raise RuntimeError(_PARTIAL)
        button.click(timeout=3000)
        return
    raise RuntimeError(_PARTIAL)


def discover(page, timeout=30):
    platform = campus.platform()
    paths = _INDEX[platform]
    deadline = time.monotonic()+timeout
    result, pages, previous = {}, set(), None
    for index in range(1,101):
        state = _render(page, paths, "courses", deadline, previous=previous)
        if state.get("number") not in (None,index):
            raise RuntimeError("請從第一頁開始讀取課程，已保留原資料。")
        batch = {}
        for href, text in state["rows"]:
            course = _course_id(href, platform)
            name = _label(text)
            if course and name:
                batch.setdefault(course, {"id": course, "name": name})
        signature = frozenset(batch)
        if not batch or signature in pages:
            raise RuntimeError(_PARTIAL)
        pages.add(signature)
        result.update(batch)
        if not state["next"]:
            return list(result.values())
        _check_page(page, paths)
        _next(page)
        previous = state["rows"]
    raise RuntimeError(_PARTIAL)


def _entry(platform, cid, raw):
    href, title, module, style, explicit = raw
    title, module = _label(title), _label(module)
    if not title or _UNSAFE.search(title) or len(href)>2048:
        return None
    if not campus.matches(href):
        # A normal, visible link only. No iframes, embedded player URLs,
        # redirects, or external lookup by title.
        try:
            video = links.youtube(href)
        except ValueError:
            return None
        return dict(key="youtube:"+video, module=module, kind="線上連結", title=title,
                    video=video, url=campus.course_url(cid))
    u = urlsplit(href)
    path = u.path.rstrip("/")
    query = parse_qs(u.query, keep_blank_values=True)
    origin = campus.origin()
    doc = "影音教材" if _VIDEO.search(title) else "參考檔案"
    style = style.lower()
    if "quiz" in style or "assignment" in style or "discussion" in style:
        return None

    def entry(key, url, kind, download=None):
        row = dict(key=key, module=module, kind=kind, title=title, url=origin+url)
        if download:
            row["download"] = origin+download
        return row

    def identifier(param):
        ids = query.get(param, [])
        return ids[0] if len(ids)==1 and _IDS.fullmatch(ids[0]) else None

    if platform=="moodle":
        resource = re.fullmatch(r"/mod/(resource|folder|url|page|book)/view\.php",path)
        if resource and (num := identifier("id")):
            slug = resource[1]
            canonical = path+"?id="+num
            kind = ("參考檔案" if slug=="folder" else
                    doc if slug=="resource" else "線上連結")
            # Moodle can return the file directly, or render a viewer. Let the
            # browser decide, without adding forcedownload or any query actions.
            download = None
            if (slug=="resource" and set(query)<={"id","forcedownload","redirect"} and
                    not re.search(r"modtype_(?:page|url|folder|book|label)",style)):
                download = canonical + ("&redirect=1" if query.get("redirect")==["1"] else "")
            return entry(slug+":"+num, canonical, kind, download)
        direct = re.fullmatch(r"/pluginfile[.]php/[0-9]{1,12}/mod_(?:resource|folder)/content/"
                              r"[0-9]{1,12}/[^/]+[.](?:pdf|pptx?|vtt|srt|webvtt|mp4|mp3|m4a|wav|webm)",path,re.I)
        if direct and not re.search(r"%(?:2e|2f|5c|00)",path,re.I) and set(query)<={"forcedownload"}:
            forced = query.get("forcedownload")==["1"]
            download = path+"?forcedownload=1" if forced else path if explicit else None
            return entry("file:"+path, path, doc, download)
        return None
    if platform=="canvas":
        base = f"/courses/{cid}"
        direct = re.fullmatch(base+r"/files/([0-9]{1,12})(/download)?", path)
        preview = identifier("preview") if path==base+"/files" or path.startswith(base+"/files/folder/") else None
        if direct or preview:
            num = direct[1] if direct else preview
            url = base+"/files/"+num
            download = None
            if direct and set(query)<={"download_frd","download","module_item_id","wrap"}:
                if direct[2]:
                    download = url+"/download"+("?download_frd=1" if query.get("download_frd")==["1"] else "")
                elif explicit or query.get("download")==["1"]:
                    download = url+("?download=1" if query.get("download")==["1"] else "")
            return entry("file:"+num,url,doc,download)
        # Canvas also renders links to /files/N/download in a course's file list.
        shared = re.fullmatch(r"/files/([0-9]{1,12})/download",path)
        if shared and set(query)<={"download_frd"}:
            return entry("file:"+shared[1],path,doc,path+("?download_frd=1" if query.get("download_frd")==["1"] else ""))
        item = re.fullmatch(base+r"/modules/items/([0-9]{1,12})",path)
        if item:
            kind = (doc if _DOC.search(title) or _VIDEO.search(title) or "attachment" in style else "線上連結")
            return entry("module:"+item[1],path,kind)
        return None
    if platform=="eeclass":
        event = re.fullmatch(r"/((?:course/)?(?:media|material|file|attachment|resource|document|video|link))(?:/(view|show|download))?/([0-9]{1,12})(/download)?",path)
        if event:
            family, action, num, tail = event.groups()
            action_download = action=="download" or tail is not None
            download = path if (explicit or action_download) and not query else None
            kind = "影音教材" if family.endswith("video") else "線上連結" if family.endswith("link") else doc
            return entry(family+":"+num,path,kind,download)
    return None


def _load(page, url, paths, cid, *, optional=False):
    response = page.goto(url,wait_until="domcontentloaded",timeout=35000)
    if not campus.matches(page.url) or (response and response.status==401):
        raise LoginRequired(_LOGIN)
    if optional and response and response.status in (403,404):
        return {"rows":[],"fileTabs":[]}
    _check_page(page, paths, cid)
    if response and response.status>=400:
        raise RuntimeError("課程教材暫時無法使用，已保留原資料。")
    return _render(page, paths, "materials", time.monotonic()+15, cid, allow_empty=True)


def materials(page, cid):
    """Return approved reference metadata only. Do not open any activities."""
    cid = str(cid)
    if not _IDS.fullmatch(cid):
        raise ValueError("無效的課程編號。")
    platform = campus.platform()
    course = campus.course_url(cid)
    base = urlsplit(course).path
    if platform=="canvas":
        paths = {base,base+"/modules",base+"/files"}
        state = _load(page,course+"/modules", paths,cid,optional=True)
    elif platform=="eeclass":
        paths = {base, f"/course/home/{cid}",f"/course/index/{cid}",f"/course/view/{cid}"}
        state = _load(page,course,paths,cid)
    elif platform=="moodle":
        state = _load(page,course,{base},cid)
    else:
        raise ValueError("此平台需使用原本的課程讀取方式。")

    result = {}
    def merge(entries):
        for raw in entries:
            item = _entry(platform,cid,raw)
            if item is None:
                continue
            previous = result.setdefault(item["key"],item)
            if item.get("download") and not previous.get("download"):
                previous["download"] = item["download"]
            if not previous.get("module") and item["module"]:
                previous["module"] = item["module"]
    merge(state["rows"])
    if platform=="canvas" and urlsplit(page.url).path.rstrip("/") != base+"/files":
        files = course+"/files"
        if not result or any(t.rstrip("/")==files for t in state["fileTabs"]):
            listing = _load(page,files,paths,cid,optional=True)
            merge(listing["rows"])
    if not result:
        raise RuntimeError("目前沒有可辨識的教材，請確認課程權限與教材頁面。")
    if len(result)>3000:
        raise RuntimeError("教材數量超出上限，已保留原資料。")
    return list(result.values())
