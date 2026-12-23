"""Deploy a private, isolated sync worker from the bundled source. No browser profile."""
import base64
import datetime as dt
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from service import Problem, HERE, cadence, store
from importlib.util import spec_from_file_location, module_from_spec


def runner():
    spec=spec_from_file_location("cloud_run",HERE.parent/"cloud_run.py")
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def utc_cron(cfg):
    freq,days=cadence(cfg)
    t=dt.datetime.strptime(cfg["time"],"%H:%M")
    hour=t.hour-8
    weekdays="*" if freq=="daily" else ",".join(str((d-int(hour<0))%7) for d in days)
    return f"{t.minute} {hour%24} * * {weekdays}"


def cli_path():
    for path in (r"C:\Program Files\GitHub CLI\gh.exe",) if os.name=="nt" else ("/opt/homebrew/bin/gh","/usr/local/bin/gh"):
        if Path(path).is_file():
            return path
    return None


class Client:
    def __init__(self,token):
        self.token=token.strip()
        if self.token and not re.fullmatch(r"[a-zA-Z0-9_]{20,300}",self.token):
            raise Problem("請確認 GitHub 授權碼格式。")
        if not self.token and not cli_path():
            raise Problem("請先取得 GitHub 授權碼，或登入 GitHub CLI。")

    def api(self,method,path,body=None,raw=False):
        data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
        accept="application/vnd.github.raw+json" if raw else "application/vnd.github+json"
        limit=(48 if "/git/blobs/" in path else 36)*1024**2
        if not self.token and raw:
            # gh may translate the raw byte stream according to the terminal locale.
            # Request JSON/base64 instead. Above 1 MiB use the Git blob endpoint.
            meta=self.api("GET",path)
            cap=(32 if "/contents/library.kedu?" in path else 24)*1024**2
            if not 0<meta["size"]<=cap:raise Problem("超出雲端筆記讀取限制。")
            if meta.get("encoding")!="base64":
                sha=meta["sha"]
                if not re.fullmatch("[0-9a-f]{40}",sha):raise Problem("無法確認加密檔案。")
                meta=self.api("GET",path.split("/contents/")[0]+"/git/blobs/"+sha)
            data=base64.b64decode("".join(meta["content"].split()),validate=True)
            if len(data)!=meta["size"]:raise Problem("下載不完整，請稍後重試。")
            return data
        if self.token:
            c=http.client.HTTPSConnection("api.github.com",timeout=60)
            try:
                c.request(method,path,data,{"User-Agent":"Kedu/0.8","Accept":accept,
                    "Content-Type":"application/json","Authorization":"Bearer "+self.token})
                resp=c.getresponse()
                if not 200<=resp.status<300:
                    raise Problem(f"GitHub 回應 {resp.status}。請確認授權、私有倉庫與執行狀態。")
                b=resp.read(limit+1)
            finally:
                c.close()
        else:
            args=[cli_path(),"api",path,"--hostname","github.com","-X",method,"-H","Accept: "+accept]
            if data is not None:args+=["--input","-"]
            res=subprocess.run(args,input=data,capture_output=True,timeout=90,
               creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if res.returncode:
                raise Problem("GitHub CLI 無法完成操作。請確認已登入且具備 repo、workflow 權限，或改用一次性輸入的授權碼。")
            b=res.stdout
        if len(b)>limit:raise Problem("雲端資料過大，請分批處理。")
        return b if raw else json.loads(b or b"{}")


def sources(text):
    urls=list(dict.fromkeys(s.strip() for s in text.splitlines() if s.strip()))
    if not 1<=len(urls)<=48: raise Problem("請設定 1 到 48 個已授權來源，每行一個。")
    try:
        cloud=runner()
        for u in urls:cloud.source(u)
    except Exception:raise Problem("請輸入不含參數的 HTTPS 直連教材或 JSON 清單。登入頁與 YouTube 連結要用本機模式。") from None
    return urls


def code(cfg,scheduled=True,campus=False):
    name=".github/workflows/sync.yml"
    files={x:(HERE.parent/x).read_text(encoding="utf-8") for x in
        ("cloud_run.py","requirements-cloud.txt",name)}
    for f in HERE.glob("*.py"):
        if f.name in ("extras_tw.py","deploy_tw.py","service.py","desktop.py","campus_bridge_tw.py","cloud_run.py","login_alert_tw.py","managed_ai_tw.py","model_install_tw.py","gmail_tw.py","checkup_tw.py"):
            continue
        files["core/"+f.name]=f.read_text(encoding="utf-8")
    files["core/scan_sources.js"]=(HERE/"scan_sources.js").read_text(encoding="utf-8")
    if campus:
        if scheduled:raise Problem("單次課次不可排程。")
        marker="      - name: Read authorised materials"
        if files[name].count(marker)!=1:raise Problem("無法確認單次工作流程。")
        steps="""      - name: Observe the official sign-in screen without credentials
        run: python -I -B core/campus_access_tw.py
        continue-on-error: true
      - name: Install Traditional Chinese handout recognition
        run: |
          sudo apt-get -qq update
          sudo apt-get -qq install -y tesseract-ocr tesseract-ocr-chi-tra tesseract-ocr-eng
"""
        files[name]=files[name].replace(marker,steps+marker)
    if scheduled:
        files[name]=files[name].replace("36 11 * * *",utc_cron(cfg))
    else:
        files[name]=re.sub(r"  schedule:\s+- cron: [^\n]+\n","",files[name])
    return files


def sync_config(cfg,private,urls,demo):
    values={"sources":urls,"archive_key":private["archive_key"],"demo":demo}
    if private.get("reader_key"):values["reader_key"]=private["reader_key"]
    if not demo:
        if cfg.get("ai_enabled") and (cfg.get("llama_cpp") or cfg.get("apple_ai") or cfg.get("ollama_model")):
            raise Problem("雲端不能存取電腦上的模型。請改用線上 AI 或本機摘錄模式後再部署。")
        if cfg.get("mail_mode")=="gmail" and cfg.get("email_enabled"):
            raise Problem("Google 寄信授權僅限本機使用，請先關閉摘要推送再部署。")
        for kind,fields in {"ai_enabled":("gemini_key","deepseek_key"),
            "email_enabled":("smtp_host","smtp_port","smtp_user","smtp_password","receiver")}.items():
            if cfg.get(kind):
                values[kind]=True
                values.update({k:cfg[k] for k in fields if cfg.get(k)})
    return values


def deploy(client,private,cfg,urls,save,demo=False,*,campus=None):
    if not demo and cfg.get("mail_mode")=="gmail" and cfg.get("email_enabled"):
        raise Problem("Google 寄信授權只供本機使用。請先關閉摘要推送或改用 SMTP。")
    if campus and (demo or cfg or urls):raise Problem("單次傳送不可混用其他資料來源。")
    from nacl.public import PublicKey,SealedBox
    owner=client.api("GET","/user")["login"]
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}",owner):raise Problem("無法確認 GitHub 個人帳號。")
    if not private.get("repo"):
        name="Kedu-Sync-"+os.urandom(3).hex()
        created=client.api("POST","/user/repos",dict(name=name,private=True,auto_init=True,
            description="Kedu private study worker",has_issues=False,has_projects=False,has_wiki=False))
        if created.get("private") is not True or created.get("full_name")!=owner+"/"+name:
            raise Problem("倉庫未確認為私人，已停止部署。")
        private.update(repo=created["full_name"],repo_id=created["id"],
             archive_key=base64.urlsafe_b64encode(os.urandom(32)).decode())
        save(private)
    path=verify(client,private,owner)
    branch=private["branch"]
    for _ in range(6):
        try:
            head=client.api("GET",path+"/git/ref/heads/"+branch)["object"]["sha"]
            break
        except Problem:time.sleep(2)
    else:raise Problem("GitHub 還在初始化，稍後再按部署即可。")
    if private.get("head") and private["head"]!=head:
        raise Problem("雲端程式曾被修改。為保護金鑰，已停止更新。")
    if not private.get("reader_key"):
        private["reader_key"]=base64.urlsafe_b64encode(os.urandom(32)).decode()
        save(private)
    content=code(cfg,not demo and not campus,bool(campus))
    tree=client.api("POST",path+"/git/trees",dict(tree=[
        dict(path=p,mode="100644",type="blob",content=v) for p,v in content.items()]))
    commit=client.api("POST",path+"/git/commits",dict(message="Configure Kedu worker",tree=tree["sha"],parents=[head]))
    client.api("PATCH",path+"/git/refs/heads/"+branch,dict(sha=commit["sha"],force=False))
    private.update(head=commit["sha"])
    save(private)
    material=sync_config(cfg,private,urls,demo)
    if campus:material["campus"]=campus(path)
    pub=client.api("GET",path+"/actions/secrets/public-key")
    key=PublicKey(base64.b64decode(pub["key"]))
    env=SealedBox(key).encrypt(json.dumps(material).encode())
    client.api("PUT",path+"/actions/secrets/KEDU_CONFIG",dict(key_id=pub["key_id"],encrypted_value=base64.b64encode(env).decode()))
    for i in range(6):
        try:
            status=client.api("GET",path+"/actions/workflows/sync.yml")
            if status.get("state")=="disabled_manually":
                client.api("PUT",path+"/actions/workflows/sync.yml/enable")
            break
        except Problem:time.sleep(2)
    else:raise Problem("尚未啟用 GitHub Actions。請檢查權限後再按部署。")
    client.api("POST",path+"/actions/workflows/sync.yml/dispatches",dict(ref=branch))
    return "已部署並要求試跑。"+("示範只執行一次。" if demo else "之後依台灣時間排程執行。")


def verify(client,private,owner=None):
    repo=private.get("repo","")
    if not re.fullmatch(r"[A-Za-z0-9-]+/Kedu-Sync-[a-f0-9]{6}",repo):raise Problem("請先部署私人雲端。")
    path="/repos/"+repo
    meta=client.api("GET",path)
    if not (meta.get("private") is True and meta.get("id")==private["repo_id"] and
            meta.get("full_name")==repo and (not owner or meta["owner"]["login"]==owner) and
            re.fullmatch("[a-zA-Z0-9_.-]+",meta["default_branch"])):
        raise Problem("無法驗證原有私人倉庫，已停止。")
    private.update(branch=meta["default_branch"])
    return path


def remote(client,private,action,root):
    path=verify(client,private)
    if action=="disable":
        client.api("PUT",path+"/actions/workflows/sync.yml/disable")
        client.api("DELETE",path+"/actions/secrets/KEDU_CONFIG")
        return "已停用雲端同步並移除設定密鑰。既有筆記仍保留，已開始的工作可在 GitHub 取消。"
    if action=="status":
        runs=client.api("GET",path+"/actions/workflows/sync.yml/runs?per_page=1")["workflow_runs"]
        return "尚無執行紀錄。" if not runs else "上次雲端執行　"+str(runs[0].get("conclusion") or runs[0]["status"])
    if action!="download":raise Problem("請確認雲端操作。")
    data=client.api("GET",path+"/contents/notes.enc?ref=kedu-data",raw=True)
    files=runner().open_archive(data,private["archive_key"])
    if "smart.html" not in files:raise Problem("雲端筆記還沒完成。")
    target=Path(root)/"cloud"
    if target.is_symlink():raise Problem("雲端筆記位置異常。")
    target.mkdir(exist_ok=True)
    # Keep previously downloaded snapshots isolated, without untrusted filesystem paths.
    dest=Path(tempfile.mkdtemp(dir=target))
    for name,b in files.items():
        store(dest/name,b)
    store(target/"latest.json",{"folder":dest.name})
    return "已下載並解密。按「雲端筆記」即可閱讀。"
