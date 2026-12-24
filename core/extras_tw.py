"""Local opt-in settings and a deliberately separate private-cloud worker."""
from contextlib import ExitStack
from pathlib import Path
import os,base64,json,sys,subprocess,re,threading,time
from service import Problem,store,read
import deploy_tw as gh
import smart_tw

VAULT="tw.fju.kedu.private.v1"
READER_URL="https://yu-0312.github.io/TronClass-Subscriber-TW/"
MASK=("smtp_password","gemini_key","deepseek_key")
DEFAULT=dict(mail_mode="smtp",mode="extract",ollama_model="",smtp_host="smtp.gmail.com",smtp_port=465,
             smtp_user="",receiver="",email_enabled=False,login_alert_enabled=False,sources="",enabled=False)


def _master(new):
    if os.name=="nt":
        from keyring.backends.Windows import WinVaultKeyring
        vault=WinVaultKeyring()
    elif sys.platform=="darwin":
        from keyring.backends.macOS import Keyring
        vault=Keyring()
    else:raise Problem("進階設定需要支援系統安全儲存的電腦。")
    k=vault.get_password(VAULT,"encryption")
    if not k and new:
        k=base64.b64encode(os.urandom(32)).decode()
        vault.set_password(VAULT,"encryption",k)
    if not k:raise Problem("請先解鎖本機鑰匙圈，保留原有的加密設定。")
    return base64.b64decode(k,validate=True)


def load(root):
    f=root/"private.enc"
    if f.is_symlink():raise Problem("設定位置異常。")
    if not f.exists():return {}
    from nacl.secret import SecretBox
    try:return json.loads(SecretBox(_master(False)).decrypt(f.read_bytes()))
    except Exception:raise Problem("無法解鎖進階設定，請檢查本機鑰匙圈或認證管理員。") from None


def save(root,obj):
    from nacl.secret import SecretBox
    f=root/"private.enc"
    if f.is_symlink():raise Problem("設定位置異常。")
    try:store(f,bytes(SecretBox(_master(not f.exists())).encrypt(json.dumps(obj).encode())))
    except Exception:raise Problem("無法安全儲存設定。請允許課讀使用系統鑰匙圈或認證管理員。") from None


def campus_course(prefs):
    selected=prefs.get("selected",[])
    if prefs.get("logged_in") is not True or not isinstance(selected,list) or len(selected)!=1:
        return {}
    cid=selected[0]
    if not isinstance(cid,str) or not re.fullmatch("[0-9]{1,12}",cid):return {}
    for course in prefs.get("courses",[]):
        if course.get("id")==cid:return {"id":cid,"name":course.get("name") or cid}
    return {}


def _effective(cfg,prefs):
    # The first local sync requires no vault, API key, account or SMTP credentials.
    # Advanced saves always include "enabled", even when explicitly switched off.
    if prefs.get("quick_start") is True and "enabled" not in cfg:
        return {**cfg,"mode":"auto","enabled":True,"email_enabled":False,"login_alert_enabled":False}
    return cfg


def public(cfg,prefs=None):
    import managed_ai_tw, model_install_tw, gmail_tw
    cfg=_effective(cfg,prefs or {})
    values={k:cfg.get(k,v) for k,v in DEFAULT.items()}
    values.update(auto_available=(prefs or {}).get("quick_start") is True or cfg.get("mode")=="auto",
                  automatic=cfg.get("mode")=="auto" and cfg.get("enabled") is True)
    values.update(model=model_install_tw.status(),google_available=gmail_tw.available(),
                  google_email=cfg.get("google_account",{}).get("email",""))
    values.update(repo=cfg.get("cloud",{}).get("repo",""),stored=[k for k in MASK if cfg.get(k)],
                  local_library=bool(cfg.get("local_reader_key")),
                  cloud_library=bool(cfg.get("cloud",{}).get("reader_key")),
                  campus_library=bool(cfg.get("campus",{}).get("reader_key")),
                  campus_repo=cfg.get("campus",{}).get("repo",""),
                  campus_course=campus_course(prefs or {}),
                  managed=managed_ai_tw.available(),cli=bool(gh.cli_path()),apple=sys.platform=="darwin")
    return values


def validate(old,req,*,auto_available=False):
    cfg={**DEFAULT,**old}
    for key in (*DEFAULT,*MASK):
        if key not in req:continue
        v=req[key]
        if key in ("enabled","email_enabled","login_alert_enabled"):
            if type(v) is not bool:raise Problem("請確認啟用設定。")
        elif key=="smtp_port":
            if v not in (465,587):raise Problem("請選 SSL 465 或 STARTTLS 587。")
        else:
            if not isinstance(v,str) or len(v)>(20000 if key=="sources" else 500) or "\x00" in v:
                raise Problem("欄位長度或格式不正確。")
            if key in MASK and v=="":continue
            v=v.strip()
        cfg[key]=v
    if req.get("erase") is True:
        for k in MASK:cfg.pop(k,None)
        cfg.update(email_enabled=False,login_alert_enabled=False,mode="extract",enabled=False)
    if cfg["mode"]=="auto" and not (auto_available or old.get("mode")=="auto"):
        raise Problem("請先在主畫面確認啟用本機自動整理。")
    if cfg["mode"] not in ("auto","extract","local","managed","apple","ollama","remote"):
        raise Problem("請選擇 AI 來源。")
    if cfg["mode"]=="managed":
        import managed_ai_tw
        if not managed_ai_tw.available():raise Problem("請先確認本機模型與 llama.cpp 已就緒。")
    if cfg["mode"]=="remote" and not any(cfg.get(k) for k in MASK[1:]):
        raise Problem("請提供至少一個 Gemini 或 DeepSeek API 金鑰。")
    if cfg["mode"]=="ollama" and not re.fullmatch("[A-Za-z0-9_./:-]{1,90}",cfg["ollama_model"]):
        raise Problem("請填入 Ollama 中已安裝的模型名稱。")
    if old.get("smtp_password") and cfg["smtp_host"]!=old.get("smtp_host") and not req.get("smtp_password"):
        cfg.pop("smtp_password",None)
    if cfg["mail_mode"] not in ("smtp","gmail"):
        raise Problem("請選擇寄信方式。")
    if cfg["mail_mode"]=="gmail":
        email=cfg.get("google_account",{}).get("email","")
        if not email:
            raise Problem("請先連結 Google 帳號。")
        if req.get("receiver") and cfg.get("receiver")!=email:
            raise Problem("Google 寄信只會寄到已授權的本人信箱。")
        cfg["receiver"]=email
    elif cfg["email_enabled"] or cfg["login_alert_enabled"]:
        if not cfg.get("smtp_password") or not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[A-Za-z]{2,63}",cfg["smtp_host"]):
            raise Problem("請確認 SMTP 伺服器及應用程式密碼。")
        if not all(cfg[k].isascii() and smart_tw._EMAIL.fullmatch(cfg[k]) for k in ("smtp_user","receiver")):
            raise Problem("請確認寄件與收件信箱。")
        if old.get("smtp_password") and cfg["smtp_host"]!=old.get("smtp_host") and not req.get("smtp_password"):
            raise Problem("改變 SMTP 伺服器時請重新輸入應用程式密碼。")
    if (cfg["enabled"] or cfg["email_enabled"] or cfg["login_alert_enabled"] or cfg["mode"]=="remote") and req.get("consent") is not True and not req.get("erase"):
        raise Problem("請先確認會處理哪些課程與資料。")
    return cfg


def options(cfg,prefs):
    mode=cfg.get("mode","extract")
    if mode=="auto":mode="managed"
    d={**cfg,"ai_enabled":mode!="extract","apple_ai":mode=="apple","llama_cpp":mode in ("local","managed"),
       "course_names":{c["id"]:c["name"] for c in prefs.get("courses",[])}}
    if mode!="ollama":d.pop("ollama_model",None)
    if mode!="remote":
        for k in MASK[1:]:d.pop(k,None)
    for k in ("cloud","campus","sources","local_reader_key","login_alert_enabled"):d.pop(k,None)
    # Transmit neither local OAuth credentials nor unused SMTP credentials to workers.
    d.pop("google_account",None)
    if d.get("mail_mode")=="gmail":
        for k in ("smtp_host","smtp_port","smtp_user","smtp_password"):d.pop(k,None)
    if not d.get("email_enabled"):
        for k in ("smtp_host","smtp_port","smtp_user","smtp_password","receiver"):d.pop(k,None)
    return d


def _prepare_local(root,stack,progress,manual):
    """Only called for an uncached lesson. Never pass exception details to the UI."""
    import model_install_tw as installer, managed_ai_tw
    pending=root/"auto-ai-retry.json"
    ready=managed_ai_tw.available()
    if not ready and not installer.supported():
        return None,"這台電腦不支援本機 AI。"
    phase="start" if ready else "install"
    key=installer.TAG+"-"+installer.REV
    now=int(time.time())
    try:retry=read(pending)
    except Problem:return None,"無法讀取本機 AI 重試紀錄。"
    if (not isinstance(retry,dict) or type(retry.get("attempts",0)) is not int
            or retry.get("attempts",0)<0 or type(retry.get("after",0)) is not int):
        return None,"本機 AI 重試紀錄格式有誤。"
    attempts=0
    if not manual and retry.get("version")==key and retry.get("phase")==phase:
        attempts=retry.get("attempts",0)
        if attempts>=3:
            return None,"已暫停重試。可在進階設定按「立即整理已同步教材」再試。"
        if retry.get("after",0)>now:
            return None,"本機 AI 尚未就緒，稍後同步會再試。"

    def defer():
        # Bound even interrupted downloads. No lesson data, credentials or logs.
        store(pending,dict(version=key,phase=phase,attempts=attempts+1,
                           after=now+(3600,86400,86400)[attempts]))

    if phase=="install":
        defer()
        progress("首次使用，正在下載本機 AI（約 2.53 GB）…")
        try:
            installer.install(progress)
            if not installer.status()["ready"]:raise RuntimeError()
        except Exception:
            return None,"本機 AI 下載或驗證未完成，請確認網路與至少 3 GB 可用空間。"
        phase="start"
        attempts=0
    try:
        local=stack.enter_context(managed_ai_tw.session(progress))
    except Exception:
        defer()
        return None,"本機 AI 暫時無法啟動。"
    pending.unlink(missing_ok=True)
    return local,""


def digest(root,prefs,ids,progress,manual=False,preview=False):
    cfg=_effective(load(root),prefs)
    if not manual and not cfg.get("enabled"):return ""
    if not ids:raise Problem("請在主畫面儲存選課。")
    opts=options(cfg,prefs)
    if preview:opts.update(email_enabled=False,email_preview=True)
    if opts.get("email_enabled") and opts.get("mail_mode")=="gmail":
        opts["google_account"]=cfg.get("google_account",{})
    if manual:opts["retry_failed"]=True
    if cfg.get("mode")=="auto":
        with ExitStack() as stack:
            def prepare():
                try:return _prepare_local(root,stack,progress,manual)
                except OSError:return None,"無法存取本機 AI 檔案，請檢查磁碟與資料夾權限。"
            result=smart_tw.run(root,opts,progress,ids,prepare_local=prepare)
    elif cfg.get("mode")=="managed":
        import managed_ai_tw
        with managed_ai_tw.session(progress) as local:
            result=smart_tw.run(root,{**opts,**local},progress,ids)
    else:
        result=smart_tw.run(root,opts,progress,ids)
    return result["message"]+(" 已建立本機郵件預覽，沒有寄出。" if preview and (root/"smart-preview.eml").exists() else "")


def open_url(url):
    if os.name=="nt":os.startfile(str(url))
    else:subprocess.run(["/usr/bin/open",str(url)],check=True,timeout=10)


def reader_key(cfg,source):
    if source=="local":key=cfg.get("local_reader_key")
    elif source in ("cloud","campus"):key=cfg.get(source,{}).get("reader_key")
    else:raise Problem("請選擇本機或雲端筆記庫。")
    if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}=",key):
        raise Problem("尚無可用的閱讀金鑰。請先匯出本機筆記，或更新雲端部署。")
    return key


def library_file(root,source):
    if source not in ("local","cloud","campus"):raise Problem("請選擇筆記庫來源。")
    folder=root
    for name in ("reader",source):
        folder=folder/name
        if folder.is_symlink() or not folder.resolve().is_relative_to(root.resolve()):
            raise Problem("筆記庫位置異常。")
    f=folder/"library.kedu"
    if f.is_symlink():raise Problem("筆記庫檔案位置異常。")
    return f


def export_local(root,cfg):
    import library_tw
    f=library_file(root,"local")
    if not (root/"smart.json").is_file():
        raise Problem("請先在「AI 筆記」按「立即整理已同步教材」，完成後再匯出。")
    new="local_reader_key" not in cfg
    if new:cfg["local_reader_key"]=base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
    key=reader_key(cfg,"local")
    try:
        data=library_tw.make(root,key)
    except ValueError as e:
        if str(e)=="Reader file too large":
            raise Problem("筆記庫超過 32 MiB，請減少筆記內容後再試。") from None
        raise Problem("找不到可匯出的內容，請重新整理複習筆記。") from None
    # Commit the key first. A failed keychain write must leave old files readable.
    if new:save(root,cfg)
    store(f,data)
    return f


def download_library(root,cfg,source,client):
    import library_tw
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if source not in ("cloud","campus"):raise Problem("請選擇私人倉庫。")
    key=reader_key(cfg,source)
    path=gh.verify(client,cfg[source])
    data=client.api("GET",path+"/contents/library.kedu?ref=kedu-data",raw=True)
    # Authenticate before replacing a previously downloaded copy.
    if not 36<=len(data)<=library_tw.MAX_SIZE or not data.startswith(library_tw.MAGIC):
        raise Problem("雲端筆記庫的格式或大小不正確。")
    try:
        AESGCM(base64.urlsafe_b64decode(key)).decrypt(data[8:20],data[20:],data[:8])
    except InvalidTag:
        raise Problem("筆記庫無法通過驗證，已保留舊檔。") from None
    f=library_file(root,source)
    store(f,data)
    open_url(f.parent)
    return {"message":"已下載加密的 library.kedu。請使用對應倉庫的筆記庫金鑰。"}


def campus_once(app,req,cfg,prefs):
    import campus_tw
    if campus_tw.platform() != "tronclass":
        raise Problem("單次雲端章節僅適用於 TronClass。請用主畫面的「立即同步」整理這門課。")
    if req.get("campus_consent") is not True:raise Problem("請確認本次活動瀏覽、教材處理及 Actions 額度。")
    course=campus_course(prefs)
    if not course:raise Problem("請先在主畫面登入，只勾選一門課並儲存。")
    if req.get("course")!=course["id"]:raise Problem("已選課程有變更，請重新開啟設定確認。")
    lesson=req.get("lesson")
    if not isinstance(lesson,str) or not re.fullmatch("[0-9]{1,4}-[0-9]{1,4}",lesson):
        raise Problem("請輸入章節編號，例如 7-1。")
    import campus_bridge_tw
    import portal
    client=gh.Client(req.get("token",""))
    # Keep the desktop, AI, SMTP and scheduled worker secrets outside this job.
    scope={"campus":cfg.setdefault("campus",{})}
    def persist():
        cfg["campus"]=scope["campus"]
        save(app.root,cfg)
    app.cancel.clear()
    app.update(phase="sync",message="正在準備校園教材…",error="")
    msg="尚未確認校園任務送出，請查看「GitHub 雲端」的執行結果。"
    try:
        msg=campus_bridge_tw.sync(app,client,scope,prefs,lesson,persist)
        persist()
    except portal.LoginRequired:
        import login_alert_tw
        msg="校方需要本人驗證，請在主畫面重新登入 TronClass。"+login_alert_tw.expire(app)
        raise Problem(msg) from None
    except ValueError:
        raise Problem("無法確認指定章節的教材，請核對章節編號與活動權限。") from None
    finally:
        app.update(phase="idle",message=msg)
    return {"settings":public(cfg,prefs),"message":msg}


def setup(app,req):
    import model_install_tw, gmail_tw, checkup_tw
    action=req["action"]
    if (action!="extra.check" or req.get("send_test") is True) and req.get("confirm") is not True:
        raise Problem("請先確認這次操作。")
    with app.mutex,app.claim():
        cfg=load(app.root)
        prefs=app.prefs()
        def progress(msg):
            app.update(phase="sync",message=msg)
        app.cancel.clear()
        saved_status=read(app.status)
        try:
            if action=="extra.check":
                progress("正在檢查設定…")
                return checkup_tw.run(app,prefs,_effective(cfg,prefs),progress,send_test=req.get("send_test") is True)
            if action=="extra.install":
                progress("正在準備本機 AI…")
                try:model_install_tw.install(progress)
                except Exception:raise Problem("無法完成安裝。請確認網路與可用空間，或稍後重試。原有檔案已保留。") from None
                if not model_install_tw.status()["ready"]:
                    raise Problem("安裝未通過確認，請重試。")
                msg="本機 AI 已安裝。請選取本機 AI，確認整理選項並儲存。"
            elif action=="extra.gmail":
                if not gmail_tw.available():raise Problem("Google 授權目前尚未開放。")
                progress("請在瀏覽器完成 Google 授權。")
                try:account=gmail_tw.connect(progress)
                except gmail_tw.GmailError as e:raise Problem(str(e)) from None
                if not account.get("email") or not account.get("refresh_token"):
                    raise Problem("未取得完整授權，請重新連結。")
                # A connection alone never enables email or changes the destination of ongoing sends.
                cfg.update(mail_mode="gmail",receiver=account["email"],google_account=account,
                           email_enabled=False,login_alert_enabled=False)
                save(app.root,cfg)
                msg="已連結 Google。請勾選你要的通知並儲存，寄信功能才會啟用。"
            else:
                progress("正在解除 Google 授權…")
                account=cfg.pop("google_account",None)
                if cfg.get("mail_mode")=="gmail":
                    cfg.update(mail_mode="smtp",receiver="",email_enabled=False,login_alert_enabled=False)
                save(app.root,cfg)
                msg="已移除本機 Google 授權。"
                if account:
                    try:gmail_tw.disconnect(account)
                    except Exception:msg+=" 未能確認 Google 端撤銷，請在 Google 帳戶的第三方連結移除課讀。"
            return {"settings":public(cfg,prefs),"message":msg}
        finally:
            store(app.status,saved_status)


def execute(app,req):
    action=req.get("action")
    root=app.root
    if action=="extra.dismiss":
        if req.get("confirm") is not True:raise Problem("請確認關閉引導。")
        store(root/"guide-complete",b"1")
        return {"guide_dismissed":True}
    if action=="extra.alertpreview":
        import login_alert_tw
        return {"alert_preview":login_alert_tw.preview(),"message":"這是登入提醒預覽，沒有寄信。"}
    if action=="extra.get":
        return {"settings":public(load(root),app.prefs())}
    if action=="extra.reader":
        open_url(READER_URL)
        return {}
    if action=="extra.reveal":
        if req.get("confirm") is not True:raise Problem("請先確認顯示閱讀金鑰。")
        return {"key":reader_key(load(root),req.get("source"))}
    if action=="extra.notifications":
        open_url("https://github.com/settings/notifications")
        return {"message":"在 GitHub 的 System → Actions 選 Email 和 Only notify for failed workflows，再按 Save。"}
    if action=="extra.token":
        open_url("https://github.com/settings/tokens/new?scopes=repo,workflow&description=Kedu-private-sync")
        return {}
    if action in ("extra.smart","extra.previewfile","extra.cloudnotes"):
        f=root/("smart-preview.eml" if action=="extra.previewfile" else "smart.html")
        if action=="extra.cloudnotes":
            latest=read(root/"cloud/latest.json").get("folder","")
            if not re.fullmatch("tmp[a-zA-Z0-9_]{6,24}",latest):raise Problem("請先下載雲端筆記。")
            f=root/"cloud"/latest/"smart.html"
        if not f.is_file() or f.is_symlink() or not f.resolve().is_relative_to(root.resolve()):
            raise Problem("尚未產生內容，請先整理或下載。")
        open_url(f)
        return {}
    if action in ("extra.install","extra.gmail","extra.unlink","extra.check"):
        return setup(app,req)
    with app.mutex,app.claim():
        cfg=load(root)
        if action=="extra.export":
            f=export_local(root,cfg)
            open_url(f.parent)
            return {"local_library":True,"message":"已匯出 library.kedu。請在閱讀器中選取此檔，並輸入本機閱讀金鑰。"}
        prefs=app.prefs()
        if action=="extra.campus":
            return campus_once(app,req,cfg,prefs)
        if action=="extra.library":
            return download_library(root,cfg,req.get("source"),gh.Client(req.get("token","")))
        if action=="extra.campusremove":
            private=cfg.get("campus",{})
            if req.get("confirm") is not True or not private.get("repo") or req.get("repo")!=private["repo"]:
                raise Problem("請確認要移除設定密鑰的校園倉庫。")
            client=gh.Client(req.get("token",""))
            path=gh.verify(client,private)
            client.api("DELETE",path+"/actions/secrets/KEDU_CONFIG")
            return {"message":"已移除校園倉庫的 KEDU_CONFIG，既有筆記和本機金鑰仍保留。"}
        if action=="extra.campusstatus":
            msg=gh.remote(gh.Client(req.get("token","")),cfg.get("campus",{}),"status",root)
            return {"message":msg}
        if action=="extra.save":
            cfg=validate(_effective(cfg,prefs),req,auto_available=prefs.get("quick_start") is True)
            save(root,cfg)
            return {"settings":public(cfg,prefs),"message":"進階設定已安全儲存。雲端需另按部署才會更新。"}
        if action in ("extra.run","extra.preview"):
            if not prefs["logged_in"] or not prefs["selected"]:raise Problem("請登入並儲存選課後再整理。")
            if action=="extra.run" and cfg.get("email_enabled") and req.get("confirm") is not True:
                raise Problem("請確認收件人後再寄出。")
            try:
                app.update(phase="sync",message="正在整理複習筆記…")
                msg=digest(root,prefs,prefs["selected"],lambda m:app.update(message=m),True,action=="extra.preview")
                return {"message":msg}
            finally:app.update(phase="idle",message="複習筆記處理完畢。")
        if action in ("extra.deploy","extra.demo","extra.status","extra.disable","extra.download"):
            private=cfg.setdefault("cloud",{})
            client=gh.Client(req.get("token",""))
            if action in ("extra.deploy","extra.demo"):
                demo=action=="extra.demo"
                if req.get("confirm") is not True:raise Problem("請先確認雲端使用範圍。")
                if demo and private.get("repo"):raise Problem("已有私人倉庫，請查詢狀態或更新部署。")
                urls=[] if demo else gh.sources(cfg.get("sources",""))
                # A private GitHub worker cannot access a desktop model or local session.
                cloud_cfg=_effective(cfg,prefs)
                if cloud_cfg.get("mode")=="auto":cloud_cfg={**cloud_cfg,"mode":"extract"}
                opts=options(cloud_cfg,prefs)
                opts.update(time=prefs["time"],frequency=prefs["frequency"],weekdays=prefs["weekdays"])
                if not demo and opts.get("mode") not in ("remote","extract"):
                    raise Problem("雲端需要選擇線上 AI 或本機摘錄模式。")
                msg=gh.deploy(client,private,opts,urls,lambda _:save(root,cfg),demo)
                save(root,cfg)
            else:
                msg=gh.remote(client,private,action.split(".")[1],root)
            return {"settings":public(cfg,prefs),"message":msg}
        raise Problem("這個功能無法使用。")
