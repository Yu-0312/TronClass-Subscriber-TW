"""Scheduled audio for unambiguous course URLs. No channel-title fallback."""
import datetime as dt, hashlib, json, os, re, shutil, tempfile, time, wave
from pathlib import Path
import media_tw as media, subscriber as sub

YT = [media.BIN+"yt-dlp", "--ignore-config", "--no-cache-dir",
      "--no-playlist", "--no-progress", "--socket-timeout", "12", "--retries", "1",
      "--no-write-subs", "--no-write-auto-subs", "--no-write-thumbnail",
      "--no-write-info-json", "--no-update"]
FIELDS = ["id","title","uploader_id","availability","duration","live_status"]
META = "["+",".join("%("+k+")j" for k in FIELDS)+"]"

def require(value,msg):
    if not value:
        raise RuntimeError(msg)


def verify(meta,video):
    require(meta.get("id")==video and bool(meta.get("title")) and bool(meta.get("uploader_id")),
            "來源或影片 ID 不符")
    require(meta.get("availability")=="public" and meta.get("live_status")=="not_live",
            "僅處理可直接取得的公開非直播影片")
    require(type(meta.get("duration")) in (float,int) and 0 < meta["duration"] <= media.MAX_SECONDS,
            "片長無效或超過三小時")

def fresh_source(tmp,video):
    sub.video_id(video)
    url=sub.YOUTUBE+video
    check = media._run(YT+["--simulate","--skip-download","--print",META,"--",url],tmp,70)
    info = dict(zip(FIELDS,json.loads(check.strip()),strict=True))
    verify(info,video)
    print("公開影片核對完成",video,info["duration"],flush=True)
    # Keep the selection bounded to one public, non-live item.
    # No alternate clients, access workarounds or fallback to older materials.
    record = media._run(YT+["--abort-on-unavailable-fragments","--no-simulate",
        "--no-overwrites","--no-continue","--max-filesize","512M",
        "--match-filters","id = "+video+" & availability = public & !is_live",
        "--print","before_dl:"+META,"--print","before_dl:%(format_id)s",
        "-f","worstaudio/worst[acodec!=none][vcodec!=none]",
        "-o","source.%(ext)s","--",url],tmp,min(1800,210+int(info["duration"]*.35)))
    lines=record.strip().splitlines()
    require(len(lines)==2,"找不到指定的公開音軌或驗證資料。")
    actual=dict(zip(FIELDS,json.loads(lines[0]),strict=True))
    verify(actual,video)
    require(actual==info,"讀取期間來源有變，停止。")
    files=list(tmp.glob("source.*"))
    require(len(files)==1 and not files[0].is_symlink() and files[0].is_file() and
            0 < files[0].stat().st_size < 513*1024**2, "未取得完整影音。")
    original,_=media._acquire(files[0],tmp)
    container_seconds,has_video=media._probe(original,tmp)
    print("來源格式",lines[1],"容器標示",container_seconds,"秒",flush=True)
    wav=tmp/"input.wav"
    media._run([media.BIN+"ffmpeg","-nostdin","-loglevel","error","-xerror","-protocol_whitelist",
                "file,pipe","-threads","1","-i",original,"-map","0:a:0","-vn","-ar","16000","-ac","1",
                "-c:a","pcm_s16le","-n",wav],tmp,300)
    with wave.open(str(wav),"rb") as inp:
        require((inp.getframerate(),inp.getnchannels(),inp.getsampwidth())==(16000,1,2),"音訊格式錯誤。")
        frames=inp.getnframes()
        seconds=frames/16000
    print("解碼結果",seconds,"秒",flush=True)
    require(abs(seconds-float(info["duration"]))<1.5, "音訊取樣數與原始片長不符。")
    with wav.open("rb") as f:
        info.update(pcm_sha256=hashlib.file_digest(f,"sha256").hexdigest(),samples=frames,container_seconds=container_seconds)
    with original.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    info.update(url=url,format=lines[1],source_bytes=original.stat().st_size,sha256=digest,
                audio_seconds=seconds,has_video=has_video,received=sub.now())
    print("已取得新音軌",seconds,"秒",info["source_bytes"],"bytes",flush=True)
    return wav,info


def fresh_snapshot(catalog):
    try:
        age=dt.datetime.now(sub.TW)-dt.datetime.fromisoformat(catalog["checked"])
        return -60 <= age.total_seconds() <= 36*3600
    except (KeyError,TypeError,ValueError):
        return False

def eligible(root,cid,catalog,aid,pending):
    # Only accept the fifth column observed on this full scan. Never use a
    # carried-over ID, a title match, a suggested URL or a replaced activity.
    row=catalog["items"].get(aid,{})
    video=catalog.get("observed_youtube",{}).get(aid)
    if not (video and video==row.get("video") and row.get("type")!="參考檔案"
            and re.fullmatch(r"[0-9]{1,12}",aid)
            and pending.get("source_verified") is True and pending.get("title")==row["title"]
            and pending.get("status")=="來源已核對，待授權字幕或影音"
            and pending.get("url")==sub.YOUTUBE+video):
        return None
    data=root/"data"/cid
    target=data/aid
    if (data.is_symlink() or data.parent.is_symlink() or sub.occupied(target)
            or (data/"handouts"/("plain-"+aid+".json")).exists()):
        return None
    sub.video_id(video)
    return video

def publish(root,cid,cfg,aid,row,video):
    dest=root/"data"/cid/aid
    cache=root/"cache"
    require(not cache.is_symlink() and not sub.occupied(dest),"已有資料")
    require(shutil.disk_usage(root).free>=9*1024**3,"磁碟空間不足 9 GiB")
    with tempfile.TemporaryDirectory(prefix="yt-work-",dir=cache) as work:
        folder=Path(work)
        wav,source=fresh_source(folder,video)
        require(not (root/"PAUSED").exists(),"已暫停")
        stage=folder/"publish"
        stage.mkdir(mode=0o700)
        started=time.monotonic()
        result=media.process(str(wav),stage)
        require(sub.valid(stage) and result["model"]==media.MODEL_NAME and
                abs(result["duration"]-source["audio_seconds"])<1,"未完成全長轉錄")
        source["asr_seconds"]=round(time.monotonic()-started,2)
        source["finished"]=sub.now()
        source["segments"]=len(result["segments"])
        info=dict(row,course=cfg["name"],url=sub.YOUTUBE+video,origin="課程影片連結 · 本機 Whisper",key=video)
        sub.save(stage/"info.json",info)
        sub.save(stage/"source.json",source)
        dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        require(not sub.occupied(dest) and not (root/"PAUSED").exists(),"已有資料或已暫停")
        stage.rename(dest)
    return source

def process_pending(root,settings,result,issues,limit,deadline):
    file=root/"pending.json"
    pending=sub.load(file,{})
    failed=set(sub.load(root/"last_run.json",{}).get("failed",[]))
    for cid,cfg in settings.get("courses",{}).items():
        if cfg.get("youtube_whisper") is not True or (root/"PAUSED").exists():
            continue
        catalog=sub.load(sub.catalog_file(root,cid),{})
        if not fresh_snapshot(catalog):
            continue
        seen=set()
        attempted=set()
        for path in (root/"data"/cid).glob("*/info.json"):
            if path.parent.is_symlink() or path.is_symlink():
                continue
            try:
                old=sub.load(path)
                if isinstance(old,dict) and sub.valid(path.parent):
                    seen.add(old.get("video") or old.get("key"))
            except (OSError,ValueError,TypeError):
                continue
        for key,p in sorted(list(pending.items()),key=lambda pair:pair[0] in failed):
            course,aid=key.split("/")
            if cid!=course or (root/"PAUSED").exists():
                continue
            video=eligible(root,cid,catalog,aid,p)
            if not video:
                continue
            if video in seen:
                del pending[key]
                result["cached"]+=1
                continue
            if video in attempted:
                p["detail"]="同片尚待處理，避免重複轉錄。"
                continue
            attempted.add(video)
            result["discovered"]+=1
            if len(result["created"])+len(result["failed"])>=limit or time.monotonic()>deadline:
                p["detail"]="已排入下一批"
                continue
            try:
                settings.get("progress",print)(cfg["name"]+" · 準備在本機轉錄「"+p["title"]+"」")
                source=publish(root,cid,cfg,aid,catalog["items"][aid],video)
                seen.add(video)
                result["created"].append(key)
                result.setdefault("youtube",[]).append({"cid":cid,"aid":aid,"segments":source["segments"],
                                                       "seconds":source["audio_seconds"]})
                del pending[key]
            except Exception as exc:
                result["failed"].append(key)
                p["detail"]="無法完成公開影片轉錄，保留待核對。"
                issues.append(cfg["name"]+" · "+p["title"]+" · 轉錄失敗（"+type(exc).__name__+"）")
    result["pending"]=len(pending)
    sub.save(file,pending)
    issues[:]=[x for x in issues if not x.startswith("請查 pending.json")]
    if pending:issues.append("請查 pending.json · "+str(len(pending))+" 筆")
