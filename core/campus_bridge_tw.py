"""Desktop handoff of one freshly collected, explicitly selected class."""
from pathlib import Path
import base64
import contextlib
import os
import re
import shutil
import tempfile

import campus_tw as campus
import campus_media_tw as media
import campus_packet_tw as packet
import deploy_tw as gh
import service
import subscriber
import youtube_daily_tw as yt

Problem=service.Problem


def capture(app,prefs,lesson,root,progress):
    ids=prefs.get("selected",[])
    if not prefs.get("logged_in") or len(ids)!=1 or not re.fullmatch(r"[0-9]{1,12}",str(ids[0])):
        raise Problem("請先登入並只勾選一門課，儲存後再試。")
    cid=str(ids[0])
    if not re.fullmatch(r"[0-9]{1,4}-[0-9]{1,4}",lesson):
        raise Problem("請填入章節編號，例如 7-1。")
    progress("正在核對課程並開啟指定活動…")
    with app.connect(app.root,False) as page:
        courses=service.courses_page(page,False,app.cancel,progress)
        matching=[r for r in courses if r["id"]==cid]
        if len(matching)!=1:raise Problem("登入的課程清單與選課不符，請重新登入。")
        snap=media.capture(page,root,cid,lesson,allow_visits=True,course_name=matching[0]["name"])
    selected=[(aid,row["video"]) for aid,row in snap["items"].items() if row.get("video")]
    if len(selected)!=1:raise Problem("無法在指定活動確認唯一的影片連結，已停止。")
    aid,video=selected[0]
    if app.cancel.is_set():raise Problem("已停止。")
    progress("正在取得剛核對的公開音訊，準備加密教材…")
    with tempfile.TemporaryDirectory() as tmp, open(os.devnull,"w") as sink, contextlib.redirect_stdout(sink):
        wav,source=yt.fresh_source(Path(tmp),video)
        folder=root/"inbox"/cid
        shutil.move(wav,folder/(aid+".wav"))
        subscriber.save(folder/(aid+".json"),source)
    return snap


def put_input(client,path,data,key):
    blob=client.api("POST",path+"/git/blobs",dict(encoding="base64",content=base64.b64encode(data).decode()))
    tree=client.api("POST",path+"/git/trees",dict(tree=[
        dict(path="source.enc",mode="100644",type="blob",sha=blob["sha"])]))
    sha=client.api("POST",path+"/git/commits",dict(message="One encrypted input",tree=tree["sha"],parents=[]))["sha"]
    if not re.fullmatch("[a-f0-9]{40}",sha):raise Problem("無法確認教材版本。")
    client.api("POST",path+"/git/refs",dict(ref="refs/heads/kedu-input-"+sha[:12],sha=sha))
    return dict(sha=sha,key=key)


def dispatch(client,private,save,data,key):
    if private.get("repo"):
        path=gh.verify(client,private)
        runs=client.api("GET",path+"/actions/runs?per_page=10")["workflow_runs"]
        if any(r["status"]!="completed" for r in runs):
            raise Problem("已有課次正在雲端處理。請等它結束再試。")
    return gh.deploy(client,private,{},[],lambda p:save(),campus=lambda path:put_input(client,path,data,key))


def sync(app,client,cfg,prefs,lesson,save_callback):
    private=cfg.setdefault("campus",{})
    if ((private.get("repo") or private.get("course_id"))
            and private.get("origin",campus.LEGACY)!=campus.origin()):
        raise Problem("這個校園倉庫屬於其他學校，請切回原本的學校。")
    if private.get("course_id") and prefs.get("selected")!=[private["course_id"]]:
        raise Problem("校園倉庫已綁定原本的課程，請切回該課程後再試。")
    def progress(text):
        app.update(message=text)
    with tempfile.TemporaryDirectory() as tmp:
        snap=capture(app,prefs,lesson,Path(tmp),progress)
        try:data,key=packet.seal(tmp)
        except ValueError as e:raise Problem(str(e)) from None
    if app.cancel.is_set():raise Problem("已停止。")
    progress("正在將加密教材送到私有倉庫，請等候確認…")
    private.update(course_id=snap["course_id"],origin=snap["origin"])
    dispatch(client,private,save_callback,data,key)
    return f"已交給 GitHub Actions，現在可以關機。影片 1 支，講義 {len(snap['attachments'])} 份。完成後可取回加密筆記庫。"
