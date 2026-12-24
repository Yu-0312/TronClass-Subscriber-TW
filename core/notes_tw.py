"""TronClass Subscriber TW · 逐字稿、投影片與講義的離線對照、檢索。
API: build(project_directory). Uses only standard-library modules. No network calls.
"""
import campus_tw as campus
import base64
from collections import Counter
from datetime import datetime
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from urllib.parse import parse_qs, quote, urlsplit

_IGNORE = set(("我們 你們 他們 不是 就是 然後 這個 那個 一個 可以 會有 的時 時候 這些 那些 "
               "怎麼 什麼 這樣 沒有 有一 其實 因為 好像 來看 這裡 大家 一些 老師 所以 還有 "
               "裡面 上面 去做 比較 的一 問題 今天 這邊 到底 所謂 可能 這種 你的 如果 講義 "
               "the and can about this for you with are have from how what not that into").split())


def _clean(value):
    return " ".join(str(value if value is not None else "").replace("\x00", "").split())


def _terms(text):
    text = unicodedata.normalize("NFKC", text).lower()
    words = set(re.findall("[a-z][a-z-]{2,}", text))
    for seq in re.findall("[一-鿿]+", text):
        words.update(seq[i:i+2] for i in range(len(seq) - 1))
        words.update(seq[i:i+3] for i in range(len(seq) - 2))
    return words - _IGNORE


def _clip(text, length=150):
    return text if len(text) <= length else text[:length].rstrip() + "…"


def _url(raw, seconds=None):
    """Allow only direct HTTPS viewing links. Drop trackers, signed secrets and credentials."""
    try:
        u = urlsplit(_clean(raw))
        if u.scheme != "https" or u.username is not None or u.password is not None or u.port:
            return ""
        host = u.hostname
        if host in ("youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com"):
            vid = (u.path.strip("/") if host == "youtu.be" else
                   u.path.split("/")[2] if u.path.startswith(("/shorts/", "/embed/")) else
                   parse_qs(u.query).get("v", [""])[0])
            if re.fullmatch("[A-Za-z0-9_-]{11}", vid):
                return "https://www.youtube.com/watch?v=" + vid + (
                    f"&t={int(seconds)}s" if seconds is not None else "")
        if campus.course_source(u.geturl()):
            return u.geturl()
        if host and campus.matches(u.geturl()) and campus.platform()=="tronclass":
            if re.fullmatch(r"[a-z0-9.-]+", host) and re.fullmatch(r"/[\w/.-]*", u.path):
                frag = "#" + u.fragment if re.fullmatch(r"/?[\w/.-]+", u.fragment) else ""
                return "https://" + host + u.path + frag
    except ValueError:
        pass
    return ""


def _stamp(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}" if m < 60 else f"{m//60}:{m%60:02d}:{s:02d}"


def _seconds(value):
    try:
        result = float(value)
        return round(result, 3) if math.isfinite(result) and 0 < result < 864000 else 0
    except (ValueError, TypeError):
        return 0


def _write(path, text):
    if path.is_symlink():
        raise ValueError("拒絕覆寫符號連結")
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8",
                                         prefix=".notes-", delete=False) as f:
            temp = Path(f.name)
            f.write(text)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _read(path, warnings, fallback=None):
    if path.is_symlink() or not path.is_file():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeError):
        warnings.append(f"無法讀取 {path.parent.name}/{path.name}，略過此檔。")
        return fallback


def _timed(rows):
    if not isinstance(rows, list):
        return []
    return sorted([{"s": _seconds(r.get("start")), "e": _seconds(r.get("end")), "t": _clean(r["text"])}
                   for r in rows if isinstance(r, dict) and _clean(r.get("text"))],
                  key=lambda r: r["s"])


def _label(page):
    p = _clean(page)
    return "p." + p if re.fullmatch(r"\d+([、,–\s~\-]+\d+)*", p) else p


def _lesson_scope(item):
    # Use the same chapter/week rules in the index and pending review.
    from review_tw import _context
    context = _context(item)
    return context[0] if context else None


def _week(module):
    from review_tw import _context
    context = _context({"module":module})
    return context[1] if context else None


_GENERIC = set("記得 因此 影響 提醒 時間 當中 測驗 過程 效果 概念 介紹 課程 第一 第二 chapter example important different information about".split())
_COMMON_CJK = set("下來的 當中的 的東西 一個人 的時候 的部分 的資訊 段時間 這個是 不同的 有可能 一樣的 的方式 相關的 相對於 不存在 不一定".split())


def _concepts(title, text, refs):
    """Only use whole phrases repeated in the lesson's own sources."""
    found = []
    for source in [title] + [r["text"] for r in refs]:
        for term in re.findall(r"[一-鿿]+|[a-zA-Z][a-zA-Z-]{2,}", source):
            if (2 <= len(term) <= 20 and term in text and term not in found
                    and term.lower() not in _IGNORE | _GENERIC and term not in _COMMON_CJK):
                found.append(term)
    for ref in refs:
        terms = {w for w in _defined(ref["text"]) if w in text}
        if len(terms)>=2:
            for term in sorted(terms,key=text.index):
                if term not in found:found.append(term)
    return found[:4]


def _evidence(overlap):
    """Ignore generic course vocabulary. Require meaningful bilingual anchors or shared phrases."""
    specific = set()
    for w in overlap - _GENERIC - _COMMON_CJK:
        if w.startswith("@") or re.fullmatch(r"[a-z-]{6,}", w):
            specific.add(w)
        elif len(w) >= 3 and not re.search("這|的|那|什|所以|可以|只有|還是|沒有|一個|會|很多|自己|很|也|了|有些|但是|我們|因為",w):
            specific.add(w)
    return specific


def _defined(text):
    """Short Chinese terms explicitly glossed in Latin script by the lecturer."""
    return {t for t in re.findall(r"([一-鿿]{2})(?=\s*[（(]\s*[a-zA-Z][a-zA-Z -]{2,40}[)）])",text)
            if t not in _GENERIC | _IGNORE and not re.search("[的和與為是或]",t)}


def _corroborated(text, excerpt):
    shared = _terms(text) & _terms(excerpt)
    return bool(_evidence(shared) or len(_defined(excerpt) & shared)>=2)


def _refs(text, video, docs, idf):
    """Rank evidence in the current course only. Chapter scope narrows, never forces, a match."""
    keys = _terms(text)
    scope = _lesson_scope(video)
    video_week = _week(video["module"])
    scored = []
    keys -= _GENERIC
    for doc in docs:
        ch = _lesson_scope(doc)
        if ch and scope and ch != scope:
            continue
        doc_week = _week(doc["module"])
        same = bool(doc["module"]) and (doc["module"] == video["module"]
                                         or bool(video_week and video_week == doc_week))
        cross = bool(video_week and doc_week and video_week != doc_week)
        if cross and not (ch and scope and ch == scope):
            continue
        supplement = re.match(r"^\d+-\d+", doc["title"])
        if supplement and not re.match(re.escape(supplement.group()) + r"(?!\d)", video["title"]):
            continue
        reviewed = doc["title"].startswith(video["title"] + "｜聽校")
        for row in doc["rows"]:
            overlap = keys & row["_terms"]
            anchors = _evidence(overlap)
            glosses = (_defined(row["t"]) & overlap) if same else set()
            if len(glosses)>=2:
                anchors.update(glosses)
            if same and not anchors:
                anchors = {t for t in _concepts(video["title"],text,[]) if t in row["t"] and t in overlap}
            if not anchors:
                continue
            if cross:
                # A shared chapter is insufficient. Require a distinctive anchor to cross weeks.
                if len(anchors) < 2:
                    continue
            def rank(sentence):
                matched = _terms(sentence) & anchors
                return sum(idf.get(w, 1)
                           for w in sorted(matched))
            sentences = [_clean(s) for s in re.split(r"(?<=[。！？；])", row["t"]) if _clean(s)]
            if len(glosses)>=2:
                # Keep both definitions in context, even across a sentence boundary.
                sentences += [a+b for a,b in zip(sentences,sentences[1:])
                              if len(_defined(a+b) & glosses)>=2 and len(a+b)<=160]
            excerpt = max(sentences, key=lambda s:(rank(s),len(_defined(s)&glosses)))
            best = rank(excerpt)
            if not best:
                continue
            if re.fullmatch(r"\d+:\d\d", row["p"]):
                # Reviewed time-coded notes retain both sides of the explanation.
                excerpt = row["t"]
            score = (best + 0.2*len(anchors)) * (1.45 if same else 1)
            scored.append(((reviewed, same, score), doc["id"], row, excerpt))
    out, used = [], set()
    for _, did, row, excerpt in sorted(scored, key=lambda t: t[0], reverse=True):
        if did not in used:
            out.append({"id": did, "p": row["p"], "text": _clip(excerpt, 160)})
            used.add(did)
            if len(out) == 2:
                break
    return out


def _slides(rows):
    """Use the informative samples in summaries. Preserve complete OCR separately."""
    picked = []
    for row in rows:
        text = row["t"]
        if not text or re.search(r"圖片來源|授權圖片|music\s*by|^keynote\b", text, re.I):
            continue
        words = _terms(text)
        if not words or (len(words) < 2 and not any(w.startswith("@") for w in words)):
            continue
        if any(len(words & prev)/max(1,len(words | prev)) > .65 for _, prev in picked):
            continue
        picked.append((row, words))
    return [r for r,_ in sorted(picked, key=lambda p: -sum(w.startswith("@") for w in p[1]))[:2]]


def _sections(video, docs, idf):
    """Group timeline samples, highlight a representative excerpt and show independent evidence."""
    rows = sorted(video["rows"] + video["slides"], key=lambda r: r["s"])
    groups = []
    for row in rows:
        if not groups or row["s"] - groups[-1][0]["s"] >= 52:
            groups.append([])
        groups[-1].append(row)
    ocr_ids = {id(x) for x in video["slides"]}
    out = []
    if len(groups) > 2 and groups[-1][-1]["s"] - groups[-1][0]["s"] < 15:
        tail = groups.pop()
        groups[-1].extend(tail)
    anchors_by_page = [d for doc in docs if doc["module"] and doc["module"]==video["module"]
                       for row in doc["rows"] if len(d:=_defined(row["t"]))>=2]
    for group in groups:
        spoken = [r for r in group if id(r) not in ocr_ids]
        slides = [r for r in group if id(r) in ocr_ids]
        slides = _slides(slides)
        if not spoken and not slides:
            continue
        text = " ".join(r["t"] for r in spoken + slides)
        anchors = _terms(video["title"] + " " + " ".join(r["t"] for r in slides))
        counts = Counter(w for r in spoken for w in _terms(r["t"]))
        def weight(chunk):
            terms = _terms(chunk)
            grounding = any(len(terms & d)>=2 for d in anchors_by_page)
            return (sum(counts[w] for w in terms) + 6 * len(terms & anchors) + 180*grounding) / (15 + len(chunk)) ** .6
        candidates = []
        for i, row in enumerate(spoken):
            chunk = row["t"]
            for extra in spoken[i+1:i+5]:
                if len(chunk) >= 75:
                    break
                chunk += " " + extra["t"]
            candidates.append((weight(chunk), row["s"], chunk))
        _, when, key = max(candidates, key=lambda t: t[0]) if candidates else (0, group[0]["s"], "")
        refs = _refs(text, video, docs, idf)
        theme = _concepts(video["title"], key, refs)
        out.append({"s": min(r["s"] for r in spoken + slides), "at": when, "key": _clip(key, 155), "theme": theme[:4],
                    "ocr": [{"s": r["s"], "t": _clip(r["t"], 175)} for r in slides[:2]],
                    "refs": refs,
                    "question": ("口述和對照資料哪一點相同？再舉一個老師沒用過的例子。"
                                 if docs else "這段的核心概念是什麼？用自己的例子說明。")})
        if len(theme) >= 2:
            out[-1]["question"] = "先解釋「" + theme[0] + "」和「" + theme[1] + "」，再用同一個情境說明兩者。"
        elif theme:
            out[-1]["question"] = "遮住筆記，試著解釋「" + theme[0] + "」，再舉一個這段以外的例子。"
        elif not out[-1]["refs"]:
            out[-1]["question"] = "請用一句話重述這段的重點，再舉一個例子。"
    return out


def _outline(video):
    """An at-a-glance reading list using cited course text rather than generated facts."""
    seen, cards, locations = set(), [], set()
    for sec in video["sections"]:
        ref = next((r for r in sec["refs"] if r["text"] not in seen and len(r["text"]) > 8
                    and not r["text"].startswith(("再問", "請問", "試問"))), None)
        if ref:
            seen.add(ref["text"])
            loc = (ref["id"], ref["p"])
            cards.append((loc not in locations, {"s": sec["at"], **ref}))
            locations.add(loc)
    top = sorted(cards, key=lambda c: not c[0])[:4]
    return sorted((card for _,card in top), key=lambda r:r["s"])


def _md(text):
    return re.sub(r"([\\\x60*_\[\]{}()|#~!$+=>])", r"\\\1", html.escape(_clean(text), quote=False))


def _handout_digest(doc):
    """Extract representative statements from the source only, retaining page provenance."""
    pages=doc["pages"]
    frequencies=Counter()
    statements=[]
    blanks=[]
    for page in pages:
        if not isinstance(page,dict):continue
        number=_label(page.get("page"))
        text=str(page.get("text") or "").strip()
        if not text:
            blanks.append(number)
            continue
        parts=[]
        for s in re.split(r"[\r\n•▪●◆]+|(?<=[。！？；])|(?<=[.!?])\s+(?=[A-Z])",text):
            s=_clean(s).lstrip("· 　")
            if len(s)>1 and not re.fullmatch(r"(?:p[.]?\s*)?\d{1,4}[/\d ]*",s,re.I):
                parts.append(s)
        if not parts:parts=[_clean(text)]
        parts=list(dict.fromkeys(parts))[:120]
        frequencies.update(parts)
        statements.append((number,parts))
    cards=[]
    used=set()
    definitions=re.compile(r"定義|是指|指的是|稱為|可分為|分成|取決於|代表|包括|包含|(?:是|為)(?!否)|[=:：]|[（(][A-Za-z]{3,}| means | is | are ",re.I)
    # A long example starting with a label can outscore the actual definition.
    # Prefer definitions and avoid asking the reader to define layout labels.
    label = re.compile(r"^(?:例(?:子|如|題|一|二|三)?|舉例|範例|案例|補充|注意(?:事項)?|說明|小結|重點|提示|答案|問題|examples?|e\.g\.)\s*[:：、，,]",re.I)
    definition = re.compile(r"^([一-鿿A-Za-z0-9 ·（）()_-]{2,30}?)(?:是指|指的是|指[「『]|定義為|[:：]|是(?=[^否]))")
    def importance(s):
        return (3*bool(definitions.search(s))+min(1,len(s)/25)+
                2*bool(re.search(r"是指|指的是|定義為|稱為",s))-4*bool(label.match(s))+
                1.5*(12<=len(s)<=125)+.7*bool(re.search(r"\d+\s*(?:%|秒|次|年)",s))
                -min(4,frequencies[s]-1)-2*(len(s)>240))
    for num,parts in statements:
        title=parts[0].strip()
        heading=title if len(parts)>1 and 2<=len(title)<=30 and not re.search(r"[。！？；]",title) else ""
        choices=[s for s in parts if s not in used and s!=heading]
        if not choices and title not in used:choices=[title]
        if not choices:continue
        best=max(choices,key=importance)
        used.add(best)
        if heading==best or frequencies[heading]>2:heading=""
        # Some files put the heading and the definition in one text run.
        # Clean only the study card, keeping the original page text intact.
        best=re.sub(r"^([一-鿿A-Za-z0-9_-]{2,20})\s+\1(?=是指|指的是|定義為|[:：])",r"\1",best)
        brief=_clip(best,190)
        q=""
        term=None if label.match(best) else definition.match(best)
        if term and len(best)>len(term[1])+5:
            q="請用自己的話解釋「"+term[1].strip()+"」。"
        elif heading:
            q="「"+heading+"」這一頁有哪些重點？"
        elif len(best)>16:
            q="試著補完這句話。「"+best[:min(16,len(best)//2)]+"……」"
        else:q="請列出 "+num+" 的重點，再舉一例。"
        cards.append({"p":num,"h":heading,"t":brief,"q":q,"weight":importance(best)})
    count=min(8,len(cards))
    picks=[]
    for i in range(count):
        span=cards[i*len(cards)//count:(i+1)*len(cards)//count]
        chosen=max(span,key=lambda row:row["weight"])
        picks.append({k:v for k,v in chosen.items() if k!="weight"})
    return {"points":picks,"empty":blanks,"total":len(pages),
            "format":str(doc.get("format","pdf")).upper()}


def _handout_markdown(item):
    g=item["digest"]
    lines=["# "+_md(item["title"]),_md(item["course"])+"　"+_md(item["module"]),
           g["format"]+" · 共 "+str(g["total"])+" 頁 · 依講義文字自動摘錄"]
    if item["url"]:lines.append("[開啟課程講義]("+item["url"]+")")
    if g["empty"]:lines.append("未取得文字，請回看原檔　"+_md("、".join(g["empty"])))
    lines+=["## 重點速讀"]
    for p in g["points"]:
        lines.append("- **"+_md(p["p"]+("　"+p["h"] if p["h"] else ""))+"**　"+_md(p["t"]))
    lines.append("## 自我檢查")
    for i,p in enumerate(g["points"][:5],1):
        lines.append(str(i)+". "+_md(p["q"])+"　（"+_md(p["p"]+"）"))
    lines.append("## 逐頁原文")
    for row in item["rows"]:
        lines+=["### "+_md(row["p"]),_md(row["t"])]
    return "\n\n".join(lines)+"\n"


def _markdown(video, docs):
    def at(n):
        href = _url(video["url"], n)
        return "[" + _stamp(n) + "](" + href + ")" if href else _stamp(n)

    captions = video.get("captions", False)
    source = "授權匯入字幕" if captions else "Whisper 逐字稿"
    lines = ["# " + _md(video["title"]), _md(video["course"]) + "　" + _md(video["module"]),
             "**來源**　" + _md(video["origin"]) + "　" + video["source_note"],
             f"**自動整理，未逐段聽校**　{source}、投影片 OCR 和講義詞彙配對都可能有誤。對照段落提供複習線索，請回到原片與講義核對。"]
    links = []
    if video["txt"]:
        links.append("[字幕文字](transcript.txt)" if captions else "[完整逐字稿](transcript.txt)")
    if video["srt"]:
        links.append("[授權匯入字幕](subtitles.srt)" if captions else "[繁中字幕](subtitles.srt)")
    if video["url"]:
        links.append("[影片來源](" + video["url"] + ")")
    lines.append(" · ".join(links))
    g=video.get("guide")
    if g:
        lines.append("## "+_md(g["focus"]))
        for item in g["points"]:
            lines.append("- "+at(item["s"])+"　"+_md(item["t"]))
        lines.append("**自測**　"+_md(g["question"]))
        lines.append("**參考解答**　"+_md(g["answer"]))
        for did in g["docs"]:
            doc=docs[did]
            lines.append("[對照 "+_md(doc["title"])+"]("+doc["url"]+")")
    if video["review"]:
        lines.append("## 疑似誤辨，原文已保留")
        for item in video["review"]:
            lines.append("- " + at(item["s"]) + "　" + item["text"])
    if video["review_doc"]:
        doc = docs[video["review_doc"]]
        lines.append("## " + _md(doc["title"]))
        for row in doc["rows"]:
            if re.fullmatch(r"\d+:\d\d",row["p"]):
                m,s = row["p"].split(":")
                lines.append("- " + at(60*int(m)+int(s)) + "　" + _md(row["t"]))
        if doc["url"]:
            lines.append("[開啟原始聽校頁面](" + doc["url"] + ")")
    elif video["outline"]:
        lines.append("## 講義速讀")
        for ref in video["outline"]:
            doc = docs[ref["id"]]
            label = _md(doc["title"] + "　" + ref["p"])
            if doc["url"]:
                label = "[" + label + "](" + doc["url"] + ")"
            lines.append("- " + at(ref["s"]) + "　" + _md(ref["text"]) + "　" + label)
    for sec in video["sections"]:
        lines.append("## " + at(sec["s"]) + "　複習段落")
        if sec["theme"]:
            lines.append("**交叉概念**　" + " · ".join(sec["theme"]))
        if sec["key"]:
            lines.append(("**字幕摘錄**　" if captions else "**口述摘錄**　") + at(sec["at"]) + "　" + _md(sec["key"]))
        for slide in sec["ocr"]:
            lines.append("**投影片 OCR**　" + at(slide["s"]) + "　" + _md(slide["t"]))
        for ref in sec["refs"]:
            doc = docs[ref["id"]]
            label = _md(doc["title"] + "　" + ref["p"])
            if doc["url"]:
                label = "[" + label + "](" + doc["url"] + ")"
            lines.append("**講義或補充對照**　" + label + "　" + _md(ref["text"]))
        lines.append("**自我檢查**　" + sec["question"])
    if not video["sections"]:
        lines.append("目前沒有可讀的口述或畫面文字。")
    return "\n\n".join(lines) + "\n"


def build(root, *, preserve_existing=False, update_ids=(), course_names=None, active_ids=None):
    """Build the complete local index. Optionally restrict existing Markdown writes
    to (course ID, activity ID) string pairs supplied by the caller.
    """
    allowed = set(update_ids) if preserve_existing else set()
    root = Path(root)
    data = root / "data"
    warnings, videos, docs = [], [], []
    status = _read(root / "status.json", warnings, [])
    status = [_clean(x) for x in status if isinstance(x, str)] if isinstance(status, list) else []
    if data.is_symlink():
        raise ValueError("資料目錄不可為符號連結")
    for base in sorted(data.glob("*")):
        if not base.is_dir() or base.is_symlink() or base.name.startswith("."):
            continue
        course = (course_names or {}).get(base.name, "課程 " + base.name)
        localdocs = []
        df = Counter()
        folder = base / "handouts"
        for path in (sorted(folder.glob("*.json")) if not folder.is_symlink() else []):
            doc = _read(path, warnings)
            if not isinstance(doc, dict) or not isinstance(doc.get("pages"), list):
                continue
            rows = []
            for p in doc["pages"]:
                if not isinstance(p, dict) or not _clean(p.get("text")):
                    continue
                text = _clean(p["text"])
                tokens = _terms(text)
                df.update(tokens)
                rows.append({"p": _label(p.get("page")) or "無頁碼", "t": text, "_terms": tokens})
            if rows:
                match = re.search(r"/course/([0-9]+)/", _clean(doc.get("url")))
                if (campus.platform()!="tronclass" and doc.get("url") and
                        not campus.course_source(doc.get("url"),base.name)):
                    continue
                if match and match[1] != base.name:
                    continue
                course = (course_names or {}).get(base.name) or _clean(doc.get("course")) or course
                item = {"id": f"h{len(docs)}", "cid": base.name, "course": course, "rows": rows,
                        "module": _clean(doc.get("module")), "title": _clean(doc.get("title")) or path.stem,
                        "url": _url(doc.get("url")), "kind": "doc"}
                if re.fullmatch(r"(?:slides|pdf)-[A-Za-z0-9_-]{1,100}\.json",path.name):
                    item["digest"]=_handout_digest(doc)
                    note=_handout_markdown(item)
                    # Use a content-specific path. Never overwrite an edited note.
                    key=hashlib.sha256(note.encode()).hexdigest()[:14]
                    md=folder/(path.stem+"-"+key+".md")
                    if not md.is_symlink() and not md.exists() and (active_ids is None or base.name in active_ids):
                        _write(md,note)
                    if md.is_file() and not md.is_symlink():
                        item["markdown"]="./"+quote(md.relative_to(root).as_posix(),safe="/")
                localdocs.append(item)
                docs.append(item)
        docmap = {d["id"]: d for d in localdocs}
        n = sum(len(d["rows"]) for d in localdocs)
        idf = {k: 1 + math.log((n + 1) / (v + 1)) for k, v in df.items()}
        for parent in sorted(base.glob("*")):
            if parent.name.startswith(".") or parent.name == "handouts" or parent.is_symlink() or not parent.is_dir():
                continue
            meta_path = parent / "info.json"
            info = _read(meta_path, warnings) if meta_path.exists() else {}
            if not isinstance(info, dict) or info.get("state") == "publishing":
                warnings.append(f"{base.name}/{parent.name} 的教材尚未發布完整，略過本次索引。")
                continue
            media = _read(parent / "media.json", warnings)
            if not isinstance(media, dict):
                continue
            course = (course_names or {}).get(base.name) or _clean(info.get("course")) or course
            segs, slides = _timed(media.get("segments")), _timed(media.get("slides"))
            prefix = "./" + quote(parent.relative_to(root).as_posix(), safe="/") + "/"
            v = {"id": f"v{len(videos)}", "course": course, "cid": base.name, "kind": "video",
                 "module": _clean(info.get("module")), "title": _clean(info.get("title")) or parent.name,
                 "url": _url(info.get("url")), "rows": segs, "slides": slides, "dir": prefix,
                 "duration": _stamp(_seconds(media.get("duration"))),
                 "txt": (parent / "transcript.txt").is_file() and not (parent / "transcript.txt").is_symlink(),
                 "srt": (parent / "subtitles.srt").is_file() and not (parent / "subtitles.srt").is_symlink()}
            v["captions"] = media.get("model") == "captions"
            v["origin"] = _clean(info.get("origin")) or "來源未標註"
            v["source_note"] = ("以教師頻道與活動名稱對照，尚未逐一確認校內連結的影片 ID。"
                                if "配對" in v["origin"] or "片名" in v["origin"] else "")
            v["review_doc"] = next((doc["id"] for doc in localdocs
                                    if doc["title"].startswith(v["title"]+"｜聽校")
                                    and any(re.fullmatch(r"\d+:\d\d",r["p"]) for r in doc["rows"])), "")
            v["review"] = []
            v["sections"] = _sections(v, localdocs, idf)
            v["outline"] = _outline(v)
            import study_tw
            v["guide"]=study_tw.read(parent,info,media.get("duration",0),localdocs,warnings)
            notes = parent / "notes.md"
            if (active_ids is None or base.name in active_ids) and (
                    not preserve_existing or (base.name, parent.name) in allowed or not notes.exists()):
                _write(notes, _markdown(v, docmap))
            videos.append(v)
        for doc in localdocs:
            doc["course"] = course
            for row in doc["rows"]:
                del row["_terms"]
    def lesson_order(v):
        match = re.match(r"^(\d+)\s*[-.]\s*(\d+)", v["title"])
        return (v["cid"], *(map(int, match.groups()) if match else (9999,9999)), v["title"])
    videos.sort(key=lesson_order)
    payload = {"items": videos + docs, "status": status + warnings,
               "updated": datetime.now().strftime("%Y/%m/%d %H:%M"), "aliases": {}}
    content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    for ch in "<>&\u2028\u2029":
        content = content.replace(ch, "\\u%04x" % ord(ch))
    digest = base64.b64encode(hashlib.sha256(_JS.encode()).digest()).decode()
    page = _PAGE.replace("@@HASH@@", digest).replace("@@JS@@", _JS).replace("@@DATA@@", content)
    _write(root / "index.html", page)
    return {"videos": len(videos), "handouts": len(docs), "pages": sum(len(d["rows"]) for d in docs),
            "warnings": warnings}


_PAGE = """<!doctype html>
<html lang="zh-Hant-TW"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@@HASH@@'; style-src 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'">
<title>課讀 · 教材與逐字稿</title>
<style>

*{box-sizing:border-box}
[hidden]{display:none!important}
:root{--ink:#153b32;--deep:#084c3d;--jade:#086f55;--mint:#e4f4e9;--paper:#f6f6ef;--line:#dce4d9;--dim:#546c63;--white:#fffefa;--bar:80px}
body{margin:0;color:var(--ink);background:var(--paper);overflow-wrap:anywhere;font:1rem/1.75 -apple-system,BlinkMacSystemFont,'PingFang TC','Microsoft JhengHei',sans-serif}
h1,h2,h3,p{margin:0}a{color:inherit;text-decoration:none}
button,input,select{font:inherit;color:inherit;min-height:44px;min-width:0;padding:8px 12px;border:1px solid var(--line);background:var(--white);border-radius:10px;line-height:1.5}
button,summary{cursor:pointer;font-weight:600}
button{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:44px}
button:hover,nav a:hover{background:#edf3ec}
button[aria-pressed=true],button[aria-expanded=true]{color:var(--white);background:var(--deep)}
:focus-visible{outline:3px solid var(--jade);outline-offset:2px}
.wrap,main{max-width:1270px;margin:auto;padding-inline:clamp(18px,4vw,56px)}
.top{position:sticky;top:0;z-index:5;background:var(--paper)}
.wrap,.brand,.tools,.sectionHead,.pager{display:flex;align-items:center;justify-content:space-between;gap:8px}
.wrap{padding-block:calc(10px + env(safe-area-inset-top)) 10px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.brand{padding:0;background:transparent;border:none;font-size:1.375rem;letter-spacing:.04em}
.brand svg{width:40px;height:40px}
h1{font-size:1rem;font-weight:550;line-height:1.5;color:var(--dim);margin-right:auto;border-left:1px solid var(--line);padding-left:14px;margin-left:6px}
.tools{margin-left:auto;flex-wrap:wrap;gap:6px}.tools button{font-size:.9375rem}
#catalogToggle{display:none}
.ic{width:18px;height:18px;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.8}
main{display:grid;grid-template-columns:clamp(260px,26%,320px) minmax(0,1fr);align-items:start;gap:clamp(16px,2vw,28px);padding-block:22px 48px}
main>*,nav a,.tools,.pager{min-width:0}
nav{border:1px solid var(--line);background:var(--white);border-radius:18px;padding:20px}
nav{position:sticky;top:var(--bar);max-height:calc(100vh - var(--bar) - 14px);max-height:calc(100dvh - var(--bar) - 14px);display:flex;flex-direction:column;gap:10px;overflow:auto;scrollbar-width:thin}
.sectionHead{flex-wrap:wrap}.sectionHead b{font-size:1.125rem}
#scope,#query{width:100%;flex:none;-webkit-appearance:none;appearance:none}
#scope{padding-right:34px;background-image:linear-gradient(45deg,transparent 50%,currentColor 50%),linear-gradient(135deg,currentColor 50%,transparent 50%);background-position:right 18px center,right 12px center;background-size:6px 6px;background-repeat:no-repeat;text-overflow:ellipsis;cursor:pointer}
@media(forced-colors:active){#scope{appearance:auto;background-image:none}}
html{color-scheme:light}
button{overflow-wrap:anywhere}
article,section,details,.focused,.hits,.item{scroll-margin-top:var(--bar)}
#list{min-height:70px;overflow:auto;scrollbar-width:thin;margin:0 -4px;padding:4px}
#count,#updated,.eyebrow,.meta,small,#status{font-size:.875rem;color:var(--dim)}
#count{font-size:.8125rem;line-height:1.55}
#updated{display:block;margin-top:6px;border-top:1px solid var(--line);padding-top:9px}
#list h3{font-size:.9375rem;margin:10px 8px 6px}
#list h3:not(:first-child){border-top:1px solid var(--line);padding-top:15px;margin-top:15px}
.item{display:block;width:100%;border:none;padding:10px 12px;font-weight:500;text-align:left;scroll-margin-top:6px}
.item[aria-current=true]{background:var(--mint);color:#075640;box-shadow:inset 3px 0 var(--jade);font-weight:650}
small{display:block;margin-top:6px;font-weight:400;line-height:1.65}
.item small{margin-top:3px}
.queryRow{position:relative;display:flex;gap:6px;align-items:center;flex:none}
#clear{font-size:.875rem;min-width:50px;padding:7px;color:var(--jade);background:var(--mint);border:none}
#clear:hover{background:#cdecd8}
#query{flex:1;width:0;min-width:0}
#query::placeholder{color:var(--dim);text-overflow:ellipsis}
#status{padding:0 6px;margin-bottom:10px}
#status summary{font-size:.875rem;padding-block:8px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;color:var(--dim)}
#status ul{max-height:180px;overflow:auto;padding-left:24px;margin:0}
#status[open] summary{white-space:normal}
article{background:var(--white);border:1px solid var(--line);padding:clamp(22px,3.3vw,44px);border-radius:20px}
article:focus{outline:none}
h2{font-size:clamp(1.5rem,3vw,2rem);line-height:1.42;letter-spacing:.015em;text-wrap:balance;margin:6px 0 8px}
h3{font-size:1.1875rem;line-height:1.5;margin:22px 0 6px}
article p,article section{font-size:1.0625rem;line-height:1.85;text-wrap:pretty}
article p{margin:9px 0}
.row{display:flex;align-items:center;gap:2px 17px;flex-wrap:wrap;font-size:.9375rem;margin:4px 0 12px}
article a,.box button,.back{color:var(--jade);font-weight:600;text-decoration:underline;text-underline-offset:4px}
.row a{display:inline-flex;align-items:center;min-height:38px}
article a:hover,.back:hover,.box button:hover{color:var(--deep)}
section{margin-top:20px;padding-top:18px;border-top:1px solid var(--line)}
.label,.eyebrow{color:var(--jade);font-weight:600}
.label{display:inline-block;margin-right:8px;font-size:.9375rem}
.tag{display:inline-block;color:var(--deep);background:var(--mint);border-radius:6px;padding:3px 9px;margin-right:8px}
.warning,.guide details{color:#673a11;background:#fff4e2;padding:5px 14px;border-radius:10px;border:0;margin:14px 0}
p.warning{padding:12px 14px;font-size:.9375rem}
.time{font:600 .9375rem ui-monospace,monospace;color:var(--jade);margin-right:12px}
.box{background:#f2f7f1;padding:12px 16px;border-radius:12px;margin:12px 0}
.box p{margin:4px 0}
.box button,.back{background:transparent;font-size:.9375rem;text-align:left;padding:6px 0;border:none}
.box button:hover,.back:hover{background:transparent}
.prompt{color:#824626}
article details{margin-top:14px;border-top:1px solid var(--line);padding-top:8px}
summary{color:var(--jade);min-height:44px;padding:9px 0;line-height:1.65}
summary:hover{text-decoration:underline;text-underline-offset:4px}
.warning summary,.guide summary{color:inherit}
.focused,mark{background:#fff0b6;color:inherit;border-radius:8px;padding:12px}
.hits{display:block;border:0;border-top:1px solid var(--line);text-align:left;font-weight:400;border-radius:0;line-height:1.75;width:100%;padding:14px 6px}
.hits strong{display:block;font-size:1.0625rem;margin:3px 0;color:var(--jade)}
.hits:hover strong{text-decoration:underline}
@media screen{
 .largeText article :is(p,section,summary,.hits,.prompt){font-size:1.25rem;line-height:1.95}
 .largeText article h3{font-size:1.375rem}
}
@media(max-width:1000px){nav{padding:15px}.wrap,main{padding-inline:18px}article{padding:22px}}
@media(max-width:760px){
 .wrap,main{padding-inline:max(14px,env(safe-area-inset-left)) max(14px,env(safe-area-inset-right))}
 .wrap{gap:5px;padding-block:calc(9px + env(safe-area-inset-top)) 9px}
 .brand svg{width:36px;height:36px}.brand{font-size:1.25rem}
 .tools{gap:4px}.tools button{font-size:.875rem;padding:8px 10px}
 #catalogToggle{display:inline-flex}#print span{display:none}
 main{display:block;padding-block:12px 30px}
 nav{position:static;margin-bottom:12px;max-height:none}
 body:not(.browsing) nav{display:none}
 #list{max-height:clamp(140px,36vh,340px);max-height:clamp(140px,36dvh,340px)}
 article{padding:18px;border-radius:16px}
 article p,article section{font-size:1rem}
 .row{gap:0 12px;font-size:.875rem;margin-bottom:8px}.row a{min-height:44px}
 #status{margin-bottom:5px}
 #status summary{padding-top:6px;min-height:38px}
 .box{padding:10px 14px}
}
@media(max-width:520px){h1{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}}
@media(max-width:370px){.brand b{display:none}.wrap,main{padding-inline:10px}article{padding:15px}}
@media screen and (max-height:470px){.top,nav{position:static}nav{max-height:none}#list{max-height:50vh}}
@media print{
 header,nav,#status,.back,#more{display:none}
 main{display:block;padding:0}
 body,article,article p,section{color:black;background:white;font-size:11pt}
 article{padding:0;border:none}
 section,.box{break-inside:avoid}h2,h3{break-after:avoid}
 article a{color:inherit}
}
</style></head>
<body><header class="top"><div class="wrap">
<button id="home" class="brand" aria-label="課讀，回到頁首"><svg viewBox="0 0 42 42" aria-hidden="true"><rect width="42" height="42" rx="13" fill="#084a3b"/><path d="M6 15q8 0 14 6v14Q14 29 6 29Z" fill="#f2f6df"/><path d="M36 15q-8 0-14 6v14q6-6 14-6Z" fill="#7be6b4"/><path d="M21 18c-7-5-4-10 2-13 3 7 1 10-2 13" fill="#a5f0c1"/></svg><b>課讀</b></button>
<h1>教材與逐字稿</h1>
<div class="tools">
<button id="catalogToggle" aria-controls="catalog" aria-expanded="false" aria-label="目錄與搜尋"><svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg>目錄</button>
<button id="fontSize" aria-pressed="false" aria-label="放大內文">大字</button>
<button id="print" aria-label="列印或另存 PDF"><svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="M6 8V3h12v5M6 18H3V8h18v10h-3M6 14h12v7H6zM16 11h2"/></svg><span>列印 / PDF</span></button>
</div></div></header>
<main><nav id="catalog" aria-label="課程目錄">
<div class="sectionHead"><b>課程目錄</b><span id="count"></span></div>
<select id="scope" aria-label="選取課程"><option value="">所有課程</option></select>
<div class="queryRow"><input id="query" type="search" aria-label="搜尋逐字稿、畫面文字和講義" placeholder="搜尋逐字稿、講義" aria-keyshortcuts="/" title="搜尋章節、逐字稿與講義（按 / 聚焦搜尋）" enterkeyhint="search" autocomplete="off" spellcheck="false">
<button id="clear" type="button">清除</button></div>
<div id="list"></div><span id="updated"></span></nav>
<div><details id="status" hidden><summary id="summary"></summary><ul id="history"></ul></details>
<article id="reader" aria-label="筆記與搜尋結果" tabindex="-1"></article></div>
<noscript>請在允許執行 JavaScript 的瀏覽器開啟，或直接閱讀各影片的 notes.md。</noscript></main>
<script id="records" type="application/json">@@DATA@@</script><script>@@JS@@</script></body></html>"""


_JS = r"""
'use strict';
const norm = s => String(s||'').normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();
function terms(query, aliases){
  const q = norm(query).replace(/請問|幫我|告訴我|老師|有沒有|如何|什麼|怎麼樣?|為什麼|哪些|可以|介紹|問題|提到|關於|說明|請|的|是|嗎|呢|與|和|及|在|了|會/g,' ');
  const keys = new Set();
  for(const run of q.match(/[一-鿿]+|[a-z0-9][a-z0-9.-]*/g)||[]){
    if(/^[一-鿿]/.test(run)){
      if(run.length===1) keys.add(run);
      else for(let i=0;i+1<run.length;i++) keys.add(run.slice(i,i+2));
    }else keys.add(run);
  }
  if(keys.size>1) for(const k of keys) if(k.length===1&&/^[一-鿿]$/.test(k))keys.delete(k);
  const groups = [...keys].slice(0,24).map(k=>[k]);
  for(const [en,zh] of Object.entries(aliases)){
    const group=[en,...zh.toLowerCase().split('|')];
    if(group.some(k=>q.includes(k))) groups.push(group);
  }
  return groups;
}
function hits(items, query, aliases){
  const phrase=norm(query), groups=terms(query,aliases);
  const rank = text => {
    const line=norm(text);
    if(line.includes(phrase))return 100+groups.length;
    let score=0;
    for(const g of groups)if(g.some(k=>line.includes(k)))score++;
    return score>=Math.max(1,Math.ceil(groups.length*.27))?score:0;
  };
  const results=[];
  for(const item of items){
    const meta=rank([item.title,item.course,item.module].join(' ')), rows=[];
    for(const [kind,data] of [['guide',item.guide?.points||[]],['text',item.rows],['ocr',item.slides||[]]]){
      for(const row of data){
        const score=rank(row.t+' '+(row.p||''));
        if(score)rows.push({item,row,kind,score:score+(meta ? .12 : 0)+(kind==='guide' ? .6 : item.kind==='doc' ? .35 : kind==='ocr' ? 0 : .1) - (item.review||[]).some(r=>r.s===row.s)*.5});
      }
    }
    if(meta&&rows.length===0)results.push({item,row:null,kind:'title',score:meta*.85});
    results.push(...rows);
  }
  return results.sort((a,b)=>b.score-a.score);
}
function clock(t){
  const p=n=>String(n).padStart(2,'0'), m=Math.floor(t/60), s=Math.floor(t%60);
  return (m>=60?Math.floor(m/60)+':':'')+p(m%60)+':'+p(s);
}
const by=id=>document.getElementById(id);
const data=JSON.parse(by('records').textContent);
const items=data.items, courses=new Map(items.map(i=>[i.cid,i.course]));
const labels=Array.from(courses.values());
for (const [cid,name] of courses) if(labels.indexOf(name)!==labels.lastIndexOf(name)) courses.set(cid,name+' · '+cid);
const reader=by('reader'), list=by('list'), scope=by('scope'), query=by('query');
const sourceName=(item,kind)=>kind==='guide'?'整合筆記':kind==='ocr'?'畫面 OCR':kind==='title'?'標題或章節':item.kind==='video'?(item.captions?'授權匯入字幕':'逐字稿'):'講義與補充';
const pos=row=>row.p||clock(row.s);
function el(parent,tag,text,cls){
  const node=document.createElement(tag);
  if(cls)node.className=cls;
  if(text!==undefined)node.textContent=text;
  parent.append(node);return node;
}
function button(parent,text,cb,cls){
  const b=el(parent,'button',text,cls);b.type='button';b.addEventListener('click',cb);return b;
}
function link(parent,txt,url,cls){
  if(!url)return el(parent,'span',txt,cls);
  const a=el(parent,'a',txt,cls);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;
}
function time(parent,item,t){
  const url=item.url.startsWith('https://www.youtube.com/watch?v=') ? item.url+'&t='+Math.floor(t)+'s' : '';
  return link(parent,clock(t),url,'time');
}
function scopeItems(){
  return items.filter(item=>!scope.value||item.cid===scope.value);
}
const small=matchMedia('(max-width:760px)'),toggle=by('catalogToggle'),topbar=document.querySelector('.top');
let readingY=0;
function measure(){
 const offset=getComputedStyle(topbar).position==='sticky'?Math.ceil(topbar.getBoundingClientRect().height)+14:12;
 document.documentElement.style.setProperty('--bar',offset+'px');
}
function browse(open){
 open=small.matches&&open;
 document.body.classList.toggle('browsing',open);
 toggle.setAttribute('aria-expanded',String(open));
}
function returnToReading(){
 browse(false);window.scrollTo(0,readingY);toggle.focus({preventScroll:true});
}
toggle.onclick=()=>{
 if(document.body.classList.contains('browsing')){returnToReading();return}
 readingY=scrollY;browse(true);window.scrollTo(0,0);
 const current=list.querySelector('[aria-current=true]');
 if(current)list.scrollTop=Math.max(0,current.getBoundingClientRect().top-list.getBoundingClientRect().top+list.scrollTop-4);
 scope.focus({preventScroll:true});
};
by('home').onclick=()=>{browse(false);window.scrollTo(0,0)};
by('fontSize').onclick=()=>{
 const large=document.body.classList.toggle('largeText');
 by('fontSize').setAttribute('aria-pressed',String(large));
};
by('print').onclick=()=>window.print();
document.addEventListener('keydown',e=>{
 if(e.defaultPrevented||e.isComposing||e.keyCode===229||e.ctrlKey||e.altKey||e.metaKey)return;
 if(e.key==='/'&&!e.target.matches('input,select,textarea')&&!e.target.isContentEditable){
  e.preventDefault();
  if(small.matches&&!document.body.classList.contains('browsing'))toggle.click();
  query.focus();return;
 }
 if(e.key==='Escape'&&document.body.classList.contains('browsing')&&!(e.target===query&&query.value)){
  e.preventDefault();returnToReading();
 }
});
scope.addEventListener('change',()=>{list.scrollTop=0;readingY=0});
query.addEventListener('input',()=>{readingY=0});
small.addEventListener('change',()=>browse(false));
window.addEventListener('resize',measure);
if('ResizeObserver' in window)new ResizeObserver(measure).observe(topbar);
measure();
function focusReader(node){
  browse(false);
  reader.focus({preventScroll:true});(node||reader).scrollIntoView({block:'start'});
}
function show(item,selected,go=true){
  reader.replaceChildren();
  for(const b of list.querySelectorAll('.item'))b.setAttribute('aria-current',String(b.dataset.id===item.id));
  if(query.value.trim())button(reader,'← 回到搜尋結果',()=>{search();focusReader()},'back');
  let target=null;
  const isVideo=item.kind==='video';
  el(reader,'div',[item.course,item.module,isVideo?item.duration:''].filter(Boolean).join('　·　'),'eyebrow');
  el(reader,'h2',item.title);
  const bar=el(reader,'div',undefined,'row');
  if(item.url)link(bar,'開啟來源 ↗',item.url);
  if(!isVideo&&item.digest){
    const g=item.digest;
    if(item.markdown)link(bar,'Markdown 筆記', item.markdown);
    const src=el(reader,'div',undefined,'meta');
    el(src,'span',g.format+' 講義','tag');
    el(src,'span','共 '+g.total+' 頁 · 依講義文字自動摘錄');
    if(g.empty.length) el(reader,'p','以下頁面未讀到文字，請核對原檔。'+g.empty.join('、'),'warning');
    el(reader,'h3','重點速讀');
    for(const card of g.points){
      const block=el(reader,'div',undefined,'box');
      button(block,card.p+'　'+(card.h||'對照原文')+' ↘',()=>{
        const row=item.rows.find(r=>r.p===card.p);if(row)show(item,row);
      },'back');
      el(block,'p',card.t);
    }
    if(g.points.length){
      el(reader,'h3','自我檢查');
      const quiz=el(reader,'div',undefined,'guide');
      for(const card of g.points.slice(0,5)){
        const practice=el(quiz,'details');
        el(practice,'summary',card.q);
        el(practice,'p',card.p+'　'+card.t);
      }
    }
    el(reader,'h3','逐頁原文');
  }
  if(isVideo){
    link(bar,'Markdown 筆記',item.dir+'notes.md');
    if(item.txt)link(bar,item.captions?'字幕文字 TXT':'逐字稿 TXT',item.dir+'transcript.txt');
    if(item.srt)link(bar,item.captions?'授權匯入字幕 SRT':'字幕 SRT',item.dir+'subtitles.srt');
    const src=el(reader,'div',undefined,'meta');
    el(src,'span',item.origin,'tag');el(src,'span',item.source_note);
    el(reader,'small','自動整理，未逐段聽校。'+(item.captions?'授權匯入字幕':'Whisper 逐字稿')+'、畫面 OCR 和講義配對可能有誤，請回到來源核對。');
    if(item.guide){
      const g=item.guide;
      el(reader,'h3',g.focus);
      const pane=el(reader,'div',undefined,'guide');
      for(const r of g.points){
        const p=el(pane,'p');time(p,item,r.s);el(p,'span',r.t);
        if(r===selected){p.className='focused';target=p}
      }
      const sources=el(pane,'div',undefined,'row');
      for(const id of g.docs){
        const doc=items.find(d=>d.id===id);
        if(doc)button(sources,doc.title+' ↗',()=>show(doc),'back');
      }
      const practice=el(pane,'details');
      el(practice,'summary','自測　'+g.question);
      el(practice,'p',g.answer);
    }
    if(item.review.length){
      const review=el(reader,'details',undefined,'warning');
      el(review,'summary','疑似誤辨 '+item.review.length+' 處 · 展開回聽');
      for(const flag of item.review){
        const p=el(review,'p');time(p,item,flag.s);el(p,'span',flag.text);
      }
    }
    const edited=items.find(doc=>doc.id===item.review_doc);
    if(edited){
      const review=el(reader,'details');review.open=true;
      el(review,'summary',edited.title);
      for(const row of edited.rows){
        if(!/^\d+:\d\d$/.test(row.p))continue;
        const pair=row.p.split(':').map(Number);
        const p=el(review,'p');time(p,item,pair[0]*60+pair[1]);el(p,'span',row.t);
      }
      if(edited.url)link(review,'開啟原始聽校頁面 ↗',edited.url);
      el(reader,'h3','自動對照段落');
    }else if(item.outline.length){
      const outline=el(reader,'details');
      el(outline,'summary','講義速讀 · '+item.outline.length+' 則對照');
      for(const ref of item.outline){
        const doc=items.find(x=>x.id===ref.id);
        const card=el(outline,'div',undefined,'box');
        time(card,item,ref.s);
        button(card,doc.title+'　'+ref.p+' ↗',()=>show(doc,doc.rows.find(r=>r.p===ref.p)));
        el(card,'p',ref.text);
      }
    }
    if(!item.sections.length)el(reader,'p','目前沒有可讀的口述或畫面文字。');
    for(const part of item.sections){
      const sec=el(reader,'section');
      if(part.theme.length)el(sec,'div',part.theme.join(' · '),'eyebrow');
      if(part.key){
        const excerpt=el(sec,'p');time(excerpt,item,part.at);
        el(excerpt,'span',item.captions?'字幕摘錄':'口述摘錄','label');el(excerpt,'span',part.key);
      }
      for(const slide of part.ocr){
        const p=el(sec,'p');time(p,item,slide.s);el(p,'span','投影片 OCR','label');el(p,'span',slide.t);
      }
      for(const ref of part.refs){
        const doc=items.find(x=>x.id===ref.id);
        if(!doc)continue;
        const box=el(sec,'div',undefined,'box');
        button(box,doc.title+'　'+ref.p+' ↗',()=>show(doc,doc.rows.find(r=>r.p===ref.p)));
        el(box,'p',ref.text);
      }
      el(sec,'div','自測　'+part.question,'prompt');
    }
  }
  for(const [rows,label] of [[item.rows,item.captions?'授權匯入字幕':'完整逐字稿'],[item.slides||[],'投影片辨識文字']]){
    if(!rows.length)continue;
    const body=isVideo?el(reader,'details'):reader;
    if(isVideo){
      el(body,'summary',label+'　'+rows.length+' 段');
      if(rows.includes(selected))body.open=true;
    }
    for(const row of rows){
      const node=el(body, isVideo?'p':'section');
      if(isVideo)time(node,item,row.s);
      else el(node,'div',row.p,'label');
      el(node,'span',row.t);
      if(row===selected){node.className='focused';target=node;}
    }
  }
  if(go)focusReader(target);
}
function catalog(){
  list.replaceChildren();
  for(const [cid,name] of courses){
    if(scope.value&&scope.value!==cid)continue;
    for(const [kind,label] of [['video','影片'],['doc','講義與補充']]){
      const subset=items.filter(i=>i.cid===cid&&i.kind===kind);
      if(!subset.length)continue;
      el(list,'h3',name+' · '+label);
      for(const item of subset){
        const b=button(list,item.title,()=>{query.value='';show(item)},'item');
        b.dataset.id=item.id;
        el(b,'small',[item.module,kind==='video'?item.duration:item.digest?item.digest.format+' · '+item.digest.total+' 頁':item.rows.length+' 段'].filter(Boolean).join(' · '));
      }
    }
  }
}
function search(){
  const q=query.value.trim().slice(0,120), subset=scopeItems();
  if(!q&&subset.length){show(subset[0],null,false);return}
  reader.replaceChildren();
  for(const b of list.querySelectorAll('.item'))b.removeAttribute('aria-current');
  if(!subset.length){
    el(reader,'h2','等候課程資料');
    el(reader,'p','完成第一次同步後，這裡會列出可供檢索的課程與講義。');return;
  }
  const rows=hits(subset,q,data.aliases);
  const direct=rows.find(r=>r.row);
  el(reader,'div',rows.length+' 筆符合項目','eyebrow');el(reader,'h2',q);
  if(!rows.length){
    el(reader,'p','找不到相符資料。試著縮短為一個概念，或改選所有課程。');return;
  }
  if(direct){
    const answer=el(reader,'div',undefined,'box');
    el(answer,'strong',direct.kind==='guide'?'整合筆記摘錄':direct.item.kind==='doc'?'相關講義與補充摘錄':
      direct.kind==='text'&&direct.item.captions?'授權匯入字幕摘錄，請對照原片':'相關自動辨識摘錄，請回聽核對');
    el(answer,'p',direct.row.t);
    if(direct.item.kind==='video')el(answer,'small',direct.item.origin);
    button(answer,[direct.item.course,direct.item.title,sourceName(direct.item,direct.kind),pos(direct.row)].join(' · '),
      ()=>show(direct.item,direct.row));
  }
  el(reader,'small','依詞彙關聯度排列。請使用原文核對語意，考試資訊以最新課程公告為準。');
  let limit=0;
  function more(){
    const prev=by('more');if(prev)prev.remove();
    for(const {item,row,kind} of rows.slice(limit,limit+30)){
      const b=button(reader,undefined,()=>show(item,row),'hits');
      el(b,'small',[item.course,sourceName(item,kind),row?pos(row):item.module].join('　·　'));
      el(b,'strong',item.title);
      if(row){
        const where=norm(row.t).indexOf(norm(q)),start=Math.max(0,where-65);
        el(b,'span',(start?'…':'')+row.t.slice(start,start+260)+(row.t.length>start+260?'…':''));
      }
    }
    limit+=30;
    if(limit<rows.length)button(reader,'顯示更多結果',more,'back').id='more';
  }
  more();
}
const nv=items.filter(i=>i.kind==='video').length;
by('updated').textContent='更新於 '+data.updated+' · 本機版';
by('count').textContent=courses.size+' 門課程　'+nv+' 支影片　'+(items.length-nv)+' 份講義與補充';
if(data.status.length){
  by('status').hidden=false;
  by('summary').textContent='同步紀錄　'+data.status[0].slice(0,100);
  for(const line of data.status)el(by('history'),'li',line);
}
for(const [cid,name] of courses)el(scope,'option',name).value=cid;
let timer;
query.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(search,140)});
query.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing){clearTimeout(timer);search();focusReader()}});
scope.addEventListener('change',()=>{catalog();search()});
by('clear').addEventListener('click',()=>{clearTimeout(timer);query.value='';search();query.focus()});
catalog();search();
"""
