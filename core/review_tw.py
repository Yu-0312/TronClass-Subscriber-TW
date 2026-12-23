"""Offline review queue. Links are opened only by the reader; no media is fetched."""
import html
import json
import re
import unicodedata
from pathlib import Path

from notes_tw import _write

OUTPUT = "待核對與預習.html"
_FJU = "https://elearn2.fju.edu.tw"
_YT = "https://www.youtube.com/watch?v="
_KEY = re.compile(r"([0-9]{1,12})/([0-9]{1,12}|file-[a-f0-9]{14})")
_ACTIVITY = re.compile(r"https://elearn2\.fju\.edu\.tw/course/([0-9]{1,12})/learning-activity(?:/full-screen)?#/([0-9]{1,12})")
_MOVIE = re.compile(r"https://(?:(?:www\.)?youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})(?:[?&][^\s#]*)?")
_PAGE = re.compile(r"(?:pp?\.\s*)?([0-9]{1,5}(?:\s*[-–—~～、,]\s*[0-9]{1,5})*)", re.I)


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", " ", value).split())


def _e(value):
    return html.escape(_text(value), quote=True)


def _read(path, warnings, name):
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError()
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except (OSError, ValueError, RecursionError):
        warnings.append(name + "未能讀取，請重新同步後再確認。")
        return {}


def _link(url, label):
    return ('<a target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" href="'
            + _e(url) + '">' + _e(label) + ' <span aria-hidden="true">↗</span></a>')


def _movies(row):
    options = row.get("candidates")
    if not isinstance(options, list) or not options:
        options = [row.get("url")]
    return list(dict.fromkeys(m[1] for value in options if (m := _MOVIE.fullmatch(_text(value)))))


def _context(row):
    """Unambiguous chapter first. A date or 第 N 週 is never a chapter."""
    mod = unicodedata.normalize("NFKC", _text(row.get("module"))).lower()
    title = unicodedata.normalize("NFKC", _text(row.get("title"))).lower().rsplit("|", 1)[-1]
    chapter = re.compile(r"(?:ch(?:apter)?\.?\s*([0-9]{1,3})(?![0-9])|第\s*([0-9]{1,3})\s*章)")
    def numbers(s):
        return {int(a or b) for a,b in chapter.findall(s)}
    stated = numbers(title)
    seq = re.match(r"^([0-9]{1,3})\s*[-.]\s*[0-9]{1,3}(?![0-9./-])", title)
    if seq:
        stated.add(int(seq[1]))
    listed = numbers(mod)
    if len(stated)>1 or (stated and listed and not stated <= listed) or (not stated and len(listed)>1):
        return None
    number = next(iter(stated or listed), None)
    date = re.match(r"^(?:([0-9]{1,2})[/.-]([0-9]{1,2})|([0-9]{2})([0-9]{2}))(?![0-9])", mod)
    week = re.match(r"^(?:第\s*([0-9]{1,2})\s*週|week\s*([0-9]{1,2})\b)", mod)
    when = None
    if date:
        month, day = (int(x) for x in date.groups() if x)
        if 1 <= month <= 12 and 1 <= day <= 31:
            when = ('date', month, day)
    elif week:
        when = ('week', int(week[1] or week[2]))
    return number, when


def _documents(root, cid, warnings):
    folder = root/"data"/cid/"handouts"
    if any(p.is_symlink() for p in (folder,folder.parent,folder.parent.parent)):
        warnings.append("講義目錄為符號連結，已略過。")
        return []
    docs = []
    for path in sorted(folder.glob("*.json")):
        doc = _read(path, warnings, "部分講義")
        title = _text(doc.get("title"))
        ctx = _context(doc)
        if not title or not ctx or re.search("聽校|逐字稿|字幕", title):
            continue
        url = _text(doc.get("url"))
        link = _ACTIVITY.fullmatch(url)
        if link and link[1] != cid:
            continue
        if not isinstance(doc.get("pages"), list):
            continue
        pages = []
        for row in doc["pages"]:
            if not isinstance(row, dict):
                continue
            pg = _PAGE.fullmatch(str(row.get("page","")).strip())
            text = _text(row.get("text"))
            if pg and text:
                pages.append((pg[1], text))
        if pages:
            docs.append((ctx, title, url if link else "", pages))
    return docs


def _preview(row, docs):
    ctx = _context(row)
    choices = []
    if ctx:
        number, date = ctx
        for (chapter, week), title, url, pages in docs:
            if number and chapter and number != chapter:
                continue
            same_week = bool(date and date == week)
            if not same_week and not (number and number == chapter):
                continue
            choices.append((same_week, title, url, pages))
    if not choices:
        return '<p class="quiet">目前沒有可核對的同週或同章講義。</p>', False

    # Prefer the week's own handouts. Use other weeks only as a chapter-level fallback.
    same_week = any(c[0] for c in choices)
    selected = [c for c in choices if c[0] == same_week][:2]
    scope = "同週" if same_week else "同章"
    out = [f'<details><summary>講義預習重點 · {scope}講義節錄</summary>',
           '<p class="quiet">以下只來自講義，未核對影片內容。</p>']
    terms = set(re.findall(r"(?=([一-鿿]{2}|[a-zA-Z]{4,}))", _text(row.get("title")).lower()))
    for _, title, url, pages in selected:
        out.append('<h3>' + (_link(url, title) if url else _e(title)) + '</h3><ul>')
        def score(pair):
            text = pair[1].lower()
            return sum(t in text for t in terms)
        for page, text in sorted(pages, key=score, reverse=True)[:3]:
            excerpt = text[:165] + ("…" if len(text)>165 else "")
            out.append(f'<li><b>第 {_e(page)} 頁</b>　{_e(excerpt)}</li>')
        out.append('</ul>')
    return "".join(out) + '</details>', True


def _card(cid, aid, row, docs):
    status = _text(row.get("status")) or "待核對來源"
    detail = _text(row.get("detail"))
    title = _text(row.get("title")) or "未命名活動"
    course = _text(row.get("course")) or "課程 " + cid
    module = _text(row.get("module"))
    candidates = _movies(row)
    verified = (row.get("source_verified") is True if "source_verified" in row
                else status.startswith("來源已核對"))
    conflict = any(k in status for k in ("變更", "保留原檔", "不完整", "不同"))
    direct = verified and len(candidates) == 1 and not conflict
    out = [f'<article id="a-{cid}-{aid}">',
           f'<div class="meta">{_e(course)}　·　活動 {aid}</div>',
           f'<h2>{_e(title)}</h2>']
    if module:
        out.append(f'<p class="module">{_e(module)}</p>')
    out.append(f'<p class="status">{_e(status)}</p>')
    if detail:
        out.append(f'<p>{_e(detail)}</p>')
    out.append('<div class="links">')
    if aid.isdigit():
        url = _text(row.get("course_url"))
        link = _ACTIVITY.fullmatch(url)
        if not link or link.groups() != (cid, aid):
            url = f"{_FJU}/course/{cid}/learning-activity#/{aid}"
        out.append(_link(url, "TronClass 活動"))
    for n, vid in enumerate(candidates, 1):
        label = "已核對來源" if direct else f"候選 {n}"
        out.append(_link(_YT + vid, f"{label} · {vid}"))
    out.append('</div><div class="next"><strong>下一步</strong>')
    if conflict:
        out.append('<p>保留現有資料，先核對活動名稱、來源和檔案版本。</p>')
    if candidates and not direct:
        out.append('<p>開啟課程活動，比對原始連結中的影片 ID。片名相同仍需核對。</p>')
        out.append('<p>若連結不一致，請向授課老師確認。請勿將課程的私人連結公開。</p>')
    elif verified and not conflict:
        out.append('<p>已核對來源，仍需取得可保存的字幕或影音。</p>')
        if aid.isdigit():
            out.append(f'<p>若已有授權檔案，可放入 <code>inbox/{cid}/</code>，例如 <code>{aid}.srt</code> 或 <code>{aid}.mp4</code>。</p>')
    elif not conflict:
        out.append(f'<p>請查閱活動 {aid} 的原始教材。若活動需登入，請在課讀重新登入後再同步。</p>')
    out.append('</div>')
    preview, matched = _preview(row,docs)
    out.append(preview + '<a class="return" href="#overview">回到清單 ↑</a></article>')
    return "".join(out), matched

_HEAD = """<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer"><meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>待核對與預習 · TronClass Subscriber TW</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f6ef;color:#193730;font:16px/1.68 system-ui,"PingFang TC",sans-serif;overflow-wrap:anywhere}
header{background:linear-gradient(115deg,#073d33,#0a614c);color:white;padding:30px 0}
main,.wrap{width:min(calc(100% - 36px),940px);margin:auto}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,4vw,37px);letter-spacing:.02em;margin:4px 0 8px}
header p{color:#d6eee5}header .brand{display:flex;align-items:center;gap:10px;color:#b8efd3;font-size:15px;font-weight:600}
.stats{margin:20px 0;font-size:17px}article,.message{background:#fffefa;border:1px solid #d4e1da;border-radius:17px;padding:clamp(16px,4vw,28px);margin:16px 0}
.meta,.module,.quiet{color:#4e6862;font-size:14px}.meta{font-weight:650;font-variant-numeric:tabular-nums}
h2{font-size:22px;margin:4px 0 0}h3{font-size:16px;margin:12px 0 4px}
.status{display:inline-block;color:#754012;background:#fff0d8;font-weight:650;border-radius:6px;font-size:14px;padding:4px 10px;margin:10px 0}
a,summary{color:#006355;font-weight:600;text-underline-offset:4px}a:focus-visible,summary:focus-visible{outline:3px solid #9e570a;outline-offset:3px}
.links{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.links:empty{display:none}
.links a{display:flex;justify-content:center;align-items:center;min-height:44px;padding:8px 14px;border-radius:11px;border:1px solid #bed8ce;font-size:15px;text-decoration:none}
.links a:hover{background:#ecf7f1}.next{background:#f1f7f5;padding:14px 16px;border-radius:10px}
code{font-size:14px}summary{cursor:pointer;padding:10px 0;min-height:44px}details[open] summary{margin-bottom:6px}
ul{margin:0;padding-left:20px}li+li{margin-top:8px}li b{color:#405a55;font-size:14px}main{padding-bottom:24px}
.queue{border-block:1px solid #c8d8cd;margin:0 0 20px}
.queue summary{font-size:16px;padding:13px 3px}
.queue nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:7px 14px;padding:4px 4px 16px;max-height:42vh;overflow:auto}
.queue a,.return{font-size:15px;display:flex;min-height:44px;align-items:center;text-decoration:none}
.queue a{gap:12px;background:#e3f1e7;border-radius:11px;padding:10px 13px}
.queue a small{display:block;color:#47665a;font-size:14px;font-weight:450}
.queue a b{font:italic 600 17px Georgia,serif}
.queue a:hover{background:#d0ead9}
.return{width:fit-content;margin:7px 0 -7px auto}
.return:hover{text-decoration:underline}
.entry,#overview{scroll-margin-top:16px}
.entry:target article{border-color:#389174;box-shadow:inset 4px 0 #12805f}
.next strong{color:#11553e}
.quiet{margin-top:14px}
.links a:first-child[href^="https://elearn2.fju.edu.tw/"]{color:white;background:#085642;border-color:#085642}
.links a:first-child[href^="https://elearn2.fju.edu.tw/"]:hover{background:#087357}
@media print{header{padding:0}header,header p,header .brand{color:inherit;background:none}.queue,.return{display:none}article{break-inside:avoid}}
@media(max-width:520px){.links a{width:100%;text-align:center}header{padding:24px 0}h2{font-size:20px}}
</style></head><body>
<header><div class="wrap"><p class="brand"><svg width="28" height="28" viewBox="0 0 42 42" aria-hidden="true"><path d="M6 15q8 0 14 6v14Q14 29 6 29Z" fill="#f2f6df"/><path d="M36 15q-8 0-14 6v14q6-6 14-6Z" fill="#7be6b4"/><path d="M21 18c-7-5-4-10 2-13 3 7 1 10-2 13" fill="#a5f0c1"/></svg>課讀　／　本機清單</p>
<h1>待核對與預習</h1>
<p>請先比對課程連結，再確認是否允許保存。預習內容取自講義，影片仍待核對。</p>
</div></header><main>"""


def build(root):
    """Write a deterministic, self-contained review page independent of the notes index."""
    root = Path(root)
    warnings, by_course, cards = [], {}, []
    path = root/"pending.json"
    absent = not (path.exists() or path.is_symlink())
    pending = {} if absent else _read(path, warnings, "待核對清單")
    matched = 0
    menu = []
    for key, row in pending.items():
        parts = _KEY.fullmatch(key)
        if not parts or not isinstance(row, dict):
            warnings.append("部分待核對項目格式有誤，已略過。")
            continue
        cid, aid = parts.groups()
        if cid not in by_course:
            by_course[cid] = _documents(root, cid, warnings)
        card, preview = _card(cid, aid, row, by_course[cid])
        number = len(cards) + 1
        course = _e(row.get("course")) or "課程 " + cid
        title = _e(row.get("title")) or "未命名活動"
        menu.append(f'<a href="#item-{number}"><b>{number:02d}</b><span><small>{course}</small>{title}</span></a>')
        cards.append(f'<div class="entry" id="item-{number}" tabindex="-1">{card}</div>')
        matched += int(preview)
    warnings = list(dict.fromkeys(warnings))
    body = [f'<p class="stats" id="overview" tabindex="-1"><strong>{len(cards)}</strong> 筆待核對　·　{matched} 筆可先讀講義</p>']
    body.extend('<p class="message">'+_e(w)+'</p>' for w in warnings)
    if len(menu) > 1:
        body.append('<details class="queue"><summary>依課程和活動名稱快速前往</summary>'
                    '<nav aria-label="待核對活動">' + "".join(menu) + '</nav></details>')
    if not cards and not warnings:
        empty = "尚未收到同步清單。同步後可在這裡查看待核對活動。" if absent else "目前沒有待核對的活動。下次同步後，新的待核對項目會列在這裡。"
        body.append('<p class="message">'+empty+'</p>')
    _write(root/OUTPUT, _HEAD+"".join(body+cards)+"</main></body></html>\n")
    return {"pending": len(cards), "with_preview": matched, "warnings": warnings}
