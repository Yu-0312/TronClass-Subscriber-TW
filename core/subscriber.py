"""v0.5 local worker. Only engine.process supplies current subscriptions and snapshots."""
import datetime as dt, hashlib, json, os, re, shutil, tempfile, time
from pathlib import Path
import media_tw, notes_tw, captions_tw

ROOT = Path(__file__).resolve().parent
TW = dt.timezone(dt.timedelta(hours=8))
import campus_tw as campus
YOUTUBE = "https://www.youtube.com/watch?v="
KINDS = {"線上連結","影音教材","錄播教材","錄播","互動教材","參考檔案","影音","線上影片"}
def now():
    return dt.datetime.now(TW).isoformat(timespec="seconds")
def load(path, default=None):
    if not path.exists(): return default
    if path.is_symlink(): raise ValueError("禁止符號連結")
    return json.loads(path.read_text("utf-8"))
def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile("w",encoding="utf8",dir=path.parent,delete=False) as file:
        json.dump(value,file,ensure_ascii=False,indent=2)
        file.write("\n")
    os.replace(file.name,path)
def video_id(s):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}",s): raise ValueError("無效的影片編號")
    return s
def catalog_file(root,cid):
    if not re.fullmatch(r"[0-9]{1,12}",cid): raise ValueError("無效的課號")
    return root/"cache"/(cid+".json")
def cleanrows(rows):
    if not isinstance(rows,list) or len(rows)>3000: raise ValueError("課程清單為空或不完整")
    items={}
    for line in rows:
        if not isinstance(line,(list,tuple)) or len(line) not in (4,5): raise ValueError("清單欄位錯誤")
        if not all(isinstance(x,str) and len(x)<=480 for x in line): raise ValueError("清單格式錯誤")
        aid,mod,kind,title = [v.strip() for v in line[:4]]
        if not re.fullmatch(r"[0-9]{1,12}",aid) or aid in items or not title or kind not in KINDS:
            raise ValueError("活動編號或名稱無效")
        items[aid]={"module":mod,"type":kind,"title":title}
        if len(line)==5 and line[4]:
            video=line[4]
            if video.startswith("https://"):
                from urllib.parse import urlsplit, parse_qs
                vid=media_tw.youtube_url(video).split("?v=")[1]
                ids=parse_qs(urlsplit(video).query,keep_blank_values=True).get("v",[])
                if ids and ids!=[vid]:raise ValueError("影片編號不明確")
                video=vid
            items[aid]["video"]=video_id(video)
    return items
def sync(root,cid,rows,full=False):
    file=catalog_file(root,cid)
    old=load(file,{}).get("items",{})
    delta=cleanrows(rows)
    if full and campus.platform() != "tronclass":
        sources=load(root/"cache"/f"portal-{cid}.json",{}).get("sources",{})
        for aid, entry in delta.items():
            source=sources.get(aid)
            if campus.course_source(source, cid):
                entry["source"]=source
    # Preserve provenance separately from cached IDs used for comparison/display.
    observed={k:r["video"] for k,r in delta.items() if r.get("video")} if full else {}
    items={} if full else old.copy()
    for aid,row in delta.items():
        items[aid]=row
    change={"added":[k for k in items if k not in old],
            "changed":[k for k in old if k in items and old[k]!=items[k]],
            "removed":[k for k in old if k not in items]}
    save(file,{"checked":now(),"items":items,"last_change":change,"observed_youtube":observed})
    return change


def resolve(aid,row,course,titles):
    if row["type"]!="參考檔案" and row.get("video"):
        return video_id(row["video"]),"課程直接連結"
    return None

def source_key(f):
    st=f.stat()
    return f"{f.name}::{st.st_size}::{st.st_mtime_ns}"

def occupied(out):
    return out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir())))

def inbox(root,cid,course,items,issues,changes=None):
    """Files deliberately placed here are consumed read-only, never moved or deleted."""
    if changes is None:changes={}
    folder=root/"inbox"/cid
    folder.mkdir(exist_ok=True,parents=True)
    if folder.is_symlink() or folder.parent.is_symlink(): raise ValueError("禁止符號連結")
    dest=root/"data"/cid
    out=[]
    for f in sorted(folder.iterdir(),key=lambda p:(p.suffix.lower() not in captions_tw.EXTENSIONS,p.name)):
        if f.name.startswith(".") or f.is_symlink() or not f.is_file():continue
        ext=f.suffix.lower()
        if ext not in media_tw.EXTENSIONS|captions_tw.EXTENSIONS|{".pdf",".pptx",".ppt"}:continue
        stat=f.stat()
        receipt=load(root/"cache"/("receipt-"+cid+"-"+f.name+".json"),{}) if re.fullmatch(r"[0-9]{1,12}\.[a-zA-Z0-9]{2,8}",f.name) else {}
        if time.time()-stat.st_mtime<10 and not receipt and ext in media_tw.EXTENSIONS:continue
        ident=f.stem.split("--")[0].strip()
        aid=ident if ident in items else "file-"+hashlib.sha256(f.name.encode()).hexdigest()[:14]
        row=items.get(aid,{"title":f.stem.split("--")[-1],"module":"本機教材","type":"本機檔案"})
        key=source_key(f)
        display=campus.activity_url(cid,aid,row) if aid.isdigit() else ""
        direct=resolve(aid,row,course,{})
        if receipt:
            if (receipt.get("key")!=key or receipt.get("title")!=row["title"] or
                receipt.get("module")!=row["module"] or receipt.get("video")!=(direct[0] if direct else "") or ident!=aid
                or receipt.get("url") not in ("",display)):
                changes.setdefault("conflicts",set()).add((cid,ident))
                issues.append("教材來源或版本已改變，暫緩處理 "+ident)
                continue
            display=receipt["url"]
        if ext in {".pdf",".ppt",".pptx"}:
            is_pdf=ext==".pdf"
            prefix="pdf" if is_pdf else "slides"
            doc_id=aid if ext!=".ppt" else aid+"-ppt"
            tag=root/"cache"/(cid+"-"+aid+"-"+ext[1:]+".json")
            target=dest/"handouts"/(prefix+"-"+doc_id+".json")
            try:
                if target.is_symlink():raise ValueError("講義路徑不安全")
                if load(tag)==key and target.is_file():
                    changes["docs_cached"]=changes.get("docs_cached",0)+1
                else:
                    if is_pdf:from handout_tw import ingest
                    else:from powerpoint_tw import ingest
                    count=ingest(root,cid,f,doc_id,row["title"],row["module"],display)
                    if not count or source_key(f)!=key:raise ValueError("教材內容發生變化")
                    save(tag,key)
                    changes["handouts"]=True
                    changes["docs_created"]=changes.get("docs_created",0)+1
                changes.setdefault("available_docs",set()).add((cid,aid))
            except Exception as exc:
                detail=("請確認 PDF 可複製或辨識。" if is_pdf else
                        "請確認簡報有可讀文字與下載權限，或改用含文字的 PPTX 或 PDF。")
                changes.setdefault("errors",[]).append(course["name"]+" · "+row["title"][:40]+" 讀取失敗，"+detail)
                changes.setdefault("doc_errors",{})[(cid,aid)]=detail
                issues.append("講義讀取失敗 "+f.name+" · "+type(exc).__name__)
            continue
        if any(j[1]==aid for j in out):continue
        origin="本機授權字幕" if ext in captions_tw.EXTENSIONS else "本機授權影音"
        info=dict(row,course=course["name"],url=display,origin=receipt.get("label",origin),key=key)
        if receipt and direct:info["video"]=direct[0]
        out.append((cid,aid,info,str(f)))
    return out

def queue(root,settings,refresh=False,changes=None):
    issues=[]; jobs=[]; pending={}
    if changes is None:changes={}
    changes.update(cached=0,handouts=False,conflicts=set())

    for cid,cfg in settings["courses"].items():
        current=load(catalog_file(root,cid),{})
        items=current.get("items",{})
        try:
            local={j[1]:j for j in inbox(root,cid,cfg,items,issues,changes)}
        except (ValueError,TypeError,KeyError,OSError):
            changes.setdefault("errors",[]).append(cfg["name"]+" · 無法讀取收件匣")
            continue
        titles={}
        for aid in dict.fromkeys([*reversed(items),*local]):
            job=local.get(aid)
            row=items.get(aid) or job[2]
            if not job and row["type"]=="參考檔案":
                reason=changes.get("doc_errors",{}).get((cid,aid))
                mismatch=(cid,aid) in changes["conflicts"]
                if not reason and not mismatch and ((cid,aid) in changes.get("available_docs",set()) or
                        (campus.platform()=="tronclass" and not re.search(r"pptx?|powerpoint|簡報|投影片",row["title"],re.I))):
                    continue
                pending[cid+"/"+aid]=dict(course=cfg["name"],title=row["title"],type=row["type"],
                    module=row["module"],source_verified=False,candidates=[],url="",
                    course_url=campus.activity_url(cid,aid,row),
                    status="講義版本變更，請核對" if mismatch else "講義讀取失敗" if reason else "待提供可下載的簡報" if campus.platform()=="tronclass" else "待提供可下載的講義",
                    detail=reason or "請確認教師是否開放附件下載，原有資料會保留。")
                continue
            if not job and (
                    (cfg.get("presentations",{}).get(aid)==row["title"] and not row.get("video"))):continue
            out=root/"data"/cid/aid
            # Only deliberate inbox files and normal platform attachments are runnable.
            if job and not occupied(out) and (cid,aid) not in changes["conflicts"]:
                jobs.append(job)
                continue
            direct=resolve(aid,row,cfg,titles)
            hints=[]
            ids=[direct[0]] if direct else hints
            label="來源已核對，待授權字幕或影音" if direct else "僅片名相符，待核對來源" if ids else "待核對來源"
            previous=""
            plain=load(root/"data"/cid/"handouts"/("plain-"+aid+".json"),{})
            if plain and not occupied(out):
                if (row["title"]==plain.get("activity_title") and row["module"]==plain.get("module") and
                    (plain.get("source_video","")==(direct[0] if direct else ""))):
                    continue
                label="來源變更，保留既有無時間碼逐字稿"
            if (cid,aid) in changes["conflicts"]:label="附件與活動版本不符，待核對"
            if occupied(out):
                try:old=load(out/"info.json",{}) if out.is_dir() and not out.is_symlink() else {}
                except (OSError,ValueError):old={}
                if not isinstance(old,dict):old={}
                previous=str(old.get("key",""))
                complete=valid(out) if not out.is_symlink() and out.is_dir() else False
                if complete:changes["cached"]+=1
                oldvid=previous if re.fullmatch(r"[a-zA-Z0-9_-]{11}",previous) else old.get("video")
                if oldvid and direct and direct[0]!=oldvid:
                    label="影片 ID 變更，待核對來源及授權"
                elif job and previous!=job[2]["key"]:
                    label="本機檔案變更，待核對"
                elif not complete or not previous:
                    label="已有資料但不完整，待核對"
                elif old.get("title") and row["title"]!=old["title"]:
                    label="活動標題變更，待核對"
                elif oldvid and any(v!=oldvid for v in hints):
                    ids=[v for v in hints if v!=oldvid]
                    label="同名候選 ID 不同，待核對來源"
                else:
                    continue
                label+="，保留原檔"
            links=[YOUTUBE+vid for vid in ids]
            pending[cid+"/"+aid]=dict(course=cfg["name"],title=row["title"],type=row["type"],module=row["module"],
                source_verified=bool(direct and ids==[direct[0]] and not previous),detail="",
                status=label,course_url=campus.activity_url(cid,aid,row) if aid.isdigit() else "",
                candidates=links,url=links[0] if len(links)==1 else "")
    changes["pending"]=len(pending)
    # Retrying a permanently unavailable item should not starve new material.
    previous=load(root/"last_run.json",{})
    failed=set(previous.get("failed",[]))
    jobs.sort(key=lambda job: job[0]+"/"+job[1] in failed)
    save(root/"pending.json",pending)
    if pending:issues.append("請查 pending.json · "+"、".join(r["title"]+"（"+r["status"]+"）" for r in list(pending.values())[:15]))
    return jobs,issues

def valid(out):
    try:
        meta=load(out/"media.json",{})
        return bool(meta.get("segments") and meta.get("duration",0)>0 and
                    (out/"transcript.txt").stat().st_size and (out/"subtitles.srt").stat().st_size)
    except (ValueError,OSError,TypeError,AttributeError):return False

def dispatch(root,jobs,issues,limit,budget,processor=None):
    start=time.monotonic()
    results={"discovered":len(jobs),"created":[],"cached":0,"failed":[],"deferred":0}
    for cid,aid,info,source in jobs:
        if not re.fullmatch(r"[0-9]{1,12}",cid) or not re.fullmatch(r"[0-9]{1,12}|file-[0-9a-f]{14}",aid):raise ValueError("無效的活動編號")
        out=root/"data"/cid/aid
        if (root/"data").is_symlink() or (root/"data"/cid).is_symlink() or out.is_symlink(): raise ValueError("輸出目錄無效")
        if occupied(out):
            if valid(out) and load(out/"info.json",{}).get("key")==info["key"]:
                results["cached"]+=1
            else:
                results["deferred"]+=1
                issues.append(info["title"]+" · 已有檔案，保留待核對")
            continue
        if (root/"PAUSED").exists() or len(results["created"])+len(results["failed"])>=limit or time.monotonic()-start>budget:
            results["deferred"]+=1
            continue
        try:
            f=Path(source)
            if (f.parent!=root/"inbox"/cid or f.parent.is_symlink() or f.is_symlink() or
                    f.resolve().parent!=root.resolve()/"inbox"/cid or not f.is_file() or
                    f.suffix.lower() not in media_tw.EXTENSIONS|captions_tw.EXTENSIONS or
                    source_key(f)!=info["key"]):
                raise ValueError("非授權收件匣檔案或來源已改變")
            run_file=processor or (captions_tw.process if f.suffix.lower() in captions_tw.EXTENSIONS else media_tw.process)
            if f.suffix.lower() not in captions_tw.EXTENSIONS and shutil.disk_usage(root).free<8*2**30: raise RuntimeError("可用空間小於 8 GiB")
            print(now(),"處理",cid,aid,info["title"],flush=True)
            with tempfile.TemporaryDirectory(prefix=".stage-",dir=root/"cache") as tmp:
                tmp=Path(tmp)
                run_file(source,tmp)
                if not valid(tmp) or source_key(f)!=info["key"]:raise ValueError("逐字稿不完整或來源已改變")
                save(tmp/"info.json",info)
                out.parent.mkdir(exist_ok=True,parents=True)
                if occupied(out):raise ValueError("已有檔案，請核對後再處理")
                # Atomic directory publish. An existing nonempty folder cannot be replaced.
                tmp.rename(out)
            results["created"].append(cid+"/"+aid)
            print(now(),"完成",aid,flush=True)
        except Exception as exc:
            msg=re.sub(r"https?://\S+","[URL]",str(exc)).splitlines()
            brief=msg[0][:130] if msg else type(exc).__name__
            results["failed"].append(cid+"/"+aid)
            issues.append(info["title"]+" · 稍後重試 · "+brief)
            print(now(),"未完成",aid,brief,flush=True)
    return results

def run(root,settings,refresh=False,limit=None,force_build=False):
    changes={}
    deadline=time.monotonic()+settings["max_seconds"]
    jobs,issues=queue(root,settings,refresh,changes)
    limit=settings["batch_size"] if limit is None else limit
    result=dispatch(root,jobs,issues,limit,settings["max_seconds"])
    result["cached"]+=changes["cached"]
    result["discovered"]+=changes["cached"]
    result["pending"]=changes["pending"]
    result["docs_created"]=changes.get("docs_created",0)
    result["docs_cached"]=changes.get("docs_cached",0)
    result["errors"]=changes.get("errors",[])
    if refresh:
        import youtube_daily_tw
        youtube_daily_tw.process_pending(root,settings,result,issues,limit,deadline)
    import auto_guide_tw, review_tw
    # Retry missing auto excerpts after interruptions, restricted to current courses.
    for cid, cfg in settings["courses"].items():
        for path in (root/"data"/cid).glob("*/info.json"):
            folder=path.parent
            if (folder.is_symlink() or path.is_symlink() or
                    not re.fullmatch(r"[0-9]{1,12}|file-[0-9a-f]{14}",folder.name) or
                    (folder/"guide.json").exists() or (folder/"auto_guide.json").exists()):
                continue
            if valid(folder) and not auto_guide_tw.build(root,cid,folder.name):
                result["errors"].append(cfg["name"]+" · 本機重點待補 "+folder.name)
    issues[:0]=[f"v1.0 · {now()} · 新增影片 {len(result['created'])} · 新增講義 {result['docs_created']} · 已有 {result['cached']+result['docs_cached']} · 待核對 {result['pending']} · 失敗 {len(result['failed'])+len(result['errors'])}",
                "已匯入的字幕優先。授權影片在本機轉錄。詳見「待核對與預習.html」。",
                *result["errors"]]
    save(root/"status.json",issues)
    result["index"]=notes_tw.build(root,preserve_existing=True,
                                 course_names=settings.get("names"),active_ids=settings["courses"])
    result["review"]=review_tw.build(root)
    result["time"]=now()
    save(root/"last_run.json",result)
    return result
