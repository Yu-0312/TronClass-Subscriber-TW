"""Offline extractive fallback. Only call after a new activity directory is published."""
import json
import math
import os
from pathlib import Path
import re
from collections import Counter

import notes_tw as notes
import study_tw


def _read(path):
    if not path.is_file() or path.is_symlink():
        return {}
    obj = notes._read(path, [])
    return obj if isinstance(obj, dict) else {}


def _clean(text):
    if not isinstance(text, str):
        return ""
    return notes._clean(re.sub(r"[\x00-\x1f\ud800-\udfff]", " ", text))


def _handouts(folder, video):
    """Only page-numbered course handouts. No listening notes or transcript files."""
    docs, counts = [], Counter()
    if folder.is_symlink() or not folder.is_dir():
        return [], {}
    scope = notes._lesson_scope(video)
    week = notes._week(video["module"])
    total = 0
    for path in sorted(folder.glob("*.json")):
        source = _read(path)
        title = _clean(source.get("title"))
        module = _clean(source.get("module"))
        url = _clean(source.get("url"))
        if not title or re.search(r"聽校|逐字稿|字幕|口述筆記|補充筆記", title):
            continue
        activity = re.fullmatch(r"https://elearn2\.fju\.edu\.tw/course/" + video["cid"] +
                                r"/learning-activity(?:/full-screen)?#/([0-9]{1,12})", url)
        if url and not activity:
            continue
        doc = dict(id=len(docs), title=title, module=module, rows=[],
                   aid=activity[1] if activity else "")
        chapter = notes._lesson_scope(doc)
        if chapter and scope and chapter != scope:
            continue
        if not ((scope and chapter == scope) or (module and module == video["module"])
                or (week and week == notes._week(module))):
            continue
        if not isinstance(source.get("pages"), list):
            continue
        for page in source["pages"]:
            if not isinstance(page, dict):
                continue
            label = notes._label(page.get("page"))
            text = _clean(page.get("text"))
            if not text or not re.fullmatch(r"p\.[0-9][0-9,、–\s~-]{0,24}", label):
                continue
            terms = notes._terms(text)
            counts.update(terms)
            doc["rows"].append({"p": label, "t": text, "_terms": terms})
            total += 1
        if doc["rows"]:
            docs.append(doc)
    return docs, {t:1+math.log((total+1)/(count+1)) for t,count in counts.items()}


def _guide(info, media, folder):
    duration = media.get("duration")
    if (type(duration) not in (int,float) or not math.isfinite(duration) or duration <= 0
            or not isinstance(media.get("segments"), list)):
        return None
    rows = []
    for seg in media["segments"]:
        if not isinstance(seg,dict):
            continue
        s, text = seg.get("start"), _clean(seg.get("text"))
        if type(s) in (int,float) and 0 <= s < duration and text:
            rows.append({"s":s, "t":text})
    if not rows:
        return None
    # No external lecture summaries or OCR contribute to the extracted statements.
    video = dict(cid=folder.parent.name, title=_clean(info.get("title")), module=_clean(info.get("module")),
                 rows=sorted(rows,key=lambda r:r["s"]), slides=[])
    docs, idf = _handouts(folder,video)
    candidates, seen = [], set()
    for sec in notes._sections(video, docs, idf):
        quote = sec["key"]
        if not quote or quote in seen:
            continue
        seen.add(quote)
        # Verify the actual excerpt, not merely neighboring lines in the same window.
        refs = notes._refs(quote,video,docs,idf)
        ref = next((r for r in refs if notes._corroborated(quote,r["text"])), None)
        terms = notes._concepts(video["title"],quote,refs)
        concept = max(terms,key=len,default="")
        score = (bool(ref), bool(concept), min(len(quote),90))
        candidates.append((score,int(sec["at"]),quote,ref,concept))
    if not candidates:
        return None
    # A representative point per interval, up to six, in timeline order.
    count = len(candidates)
    bins = min(count,6)
    chosen = [max(candidates[i*count//bins:(i+1)*count//bins],key=lambda c:c[0])
              for i in range(bins)]
    points, aids = [], []
    label = "匯入字幕" if media.get("model") == "captions" else "逐字稿"
    for _, second, quote, ref, _ in chosen:
        line = f"{label}摘錄「{quote}」"
        if ref:
            doc = docs[ref["id"]]
            line += f"　講義對照《{notes._clip(doc['title'],38)}》{ref['p']}　{notes._clip(ref['text'],130)}"
            if doc["aid"] and doc["aid"] not in aids:
                aids.append(doc["aid"])
        points.append([second, line])
    _, second, quote, _, concept = max(chosen,key=lambda c:(bool(c[4]),c[0]))
    stamp = notes._stamp(second)
    if concept and len(quote)>len(concept)+4:
        question = f"回想 {stamp} 的內容，填入被遮住的詞語。「{quote.replace(concept,'＿＿')}」"
        answer = f"{concept}。回看 {stamp} 的{label}「{quote}」"
    else:
        question = f"遮住筆記，試著用自己的話重述 {stamp} 這段的重點。"
        answer = f"可對照 {stamp} 的{label}「{quote}」"
    return dict(key=info["key"], focus="本機自動摘錄｜"+notes._clip(video["title"] or "課程重點",72),
                points=points, docs=aids, question=question, answer=answer)


def build(root, cid, aid):
    """Return True only when a new, validated auto_guide.json is written."""
    cid, aid = str(cid), str(aid)
    if not re.fullmatch(r"[0-9]{1,12}",cid) or not re.fullmatch(r"[0-9]{1,12}|file-[0-9a-f]{14}",aid):
        return False
    data = Path(root)/"data"
    folder = data/cid/aid
    guide, auto = folder/"guide.json", folder/"auto_guide.json"
    if any(p.is_symlink() for p in (data, folder.parent, folder, guide, auto)):
        return False
    if guide.exists() or auto.exists():
        return False
    try:
        info = _read(folder/"info.json")
        if info.get("state")=="publishing" or not isinstance(info.get("key"),str) or not info["key"]:
            return False
        media = _read(folder/"media.json")
        obj = _guide(info,media,folder.parent/"handouts")
        if not obj:
            return False
        study_tw.validate(obj,info["key"],media["duration"])
        payload = (json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
        if len(payload)>65536 or guide.exists() or guide.is_symlink():
            return False
        fd = os.open(auto,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,"wb") as stream:
                stream.write(payload)
        except OSError:
            auto.unlink(missing_ok=True)
            raise
        return True
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
        return False
