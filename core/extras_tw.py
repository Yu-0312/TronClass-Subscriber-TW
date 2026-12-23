"""Local opt-in settings and a deliberately separate private-cloud worker."""
from pathlib import Path
import os,base64,json,sys,subprocess,re,threading
from service import Problem,store,read
import deploy_tw as gh
import smart_tw

VAULT="tw.fju.kedu.private.v1"
MASK=("smtp_password","gemini_key","deepseek_key")
DEFAULT=dict(mode="extract",ollama_model="",smtp_host="smtp.gmail.com",smtp_port=465,
             smtp_user="",receiver="",email_enabled=False,sources="",enabled=False)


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


def public(cfg):
    values={k:cfg.get(k,v) for k,v in DEFAULT.items()}
    values.update(repo=cfg.get("cloud",{}).get("repo",""),stored=[k for k in MASK if cfg.get(k)],
                  cli=bool(gh.cli_path()),apple=sys.platform=="darwin")
    return values


def validate(old,req):
    cfg={**DEFAULT,**old}
    for key in (*DEFAULT,*MASK):
        if key not in req:continue
        v=req[key]
        if key in ("enabled","email_enabled"):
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
        cfg.update(email_enabled=False,mode="extract",enabled=False)
    if cfg["mode"] not in ("extract","local","apple","ollama","remote"):
        raise Problem("請選擇 AI 來源。")
    if cfg["mode"]=="remote" and not any(cfg.get(k) for k in MASK[1:]):
        raise Problem("請提供至少一個 Gemini 或 DeepSeek API 金鑰。")
    if cfg["mode"]=="ollama" and not re.fullmatch("[A-Za-z0-9_./:-]{1,90}",cfg["ollama_model"]):
        raise Problem("請填入 Ollama 中已安裝的模型名稱。")
    if old.get("smtp_password") and cfg["smtp_host"]!=old.get("smtp_host") and not req.get("smtp_password"):
        cfg.pop("smtp_password",None)
    if cfg["email_enabled"]:
        if not cfg.get("smtp_password") or not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[A-Za-z]{2,63}",cfg["smtp_host"]):
            raise Problem("請確認 SMTP 伺服器及應用程式密碼。")
        if not all(cfg[k].isascii() and smart_tw._EMAIL.fullmatch(cfg[k]) for k in ("smtp_user","receiver")):
            raise Problem("請確認寄件與收件信箱。")
        if old.get("smtp_password") and cfg["smtp_host"]!=old.get("smtp_host") and not req.get("smtp_password"):
            raise Problem("改變 SMTP 伺服器時請重新輸入應用程式密碼。")
    if (cfg["enabled"] or cfg["email_enabled"] or cfg["mode"]=="remote") and req.get("consent") is not True and not req.get("erase"):
        raise Problem("請先確認會處理哪些課程與資料。")
    return cfg


def options(cfg,prefs):
    mode=cfg.get("mode","extract")
    d={**cfg,"ai_enabled":mode!="extract","apple_ai":mode=="apple","llama_cpp":mode=="local",
       "course_names":{c["id"]:c["name"] for c in prefs.get("courses",[])}}
    if mode!="ollama":d.pop("ollama_model",None)
    if mode!="remote":
        for k in MASK[1:]:d.pop(k,None)
    for k in ("cloud","sources"):d.pop(k,None)
    return d


def digest(root,prefs,ids,progress,manual=False,preview=False):
    cfg=load(root)
    if not manual and not cfg.get("enabled"):return ""
    if not ids:raise Problem("請在主畫面儲存選課。")
    opts=options(cfg,prefs)
    if preview:opts.update(email_enabled=False,email_preview=True)
    if manual:opts["retry_failed"]=True
    result=smart_tw.run(root,opts,progress,ids)
    return result["message"]+(" 已建立本機郵件預覽，沒有寄出。" if preview and (root/"smart-preview.eml").exists() else "")


def open_url(url):
    if os.name=="nt":os.startfile(str(url))
    else:subprocess.run(["/usr/bin/open",str(url)],check=True,timeout=10)


def execute(app,req):
    action=req.get("action")
    root=app.root
    if action=="extra.get":
        return {"settings":public(load(root))}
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
    with app.mutex,app.claim():
        cfg=load(root)
        prefs=app.prefs()
        if action=="extra.save":
            cfg=validate(cfg,req)
            save(root,cfg)
            return {"settings":public(cfg),"message":"進階設定已安全儲存。雲端需另按部署才會更新。"}
        if action in ("extra.run","extra.preview"):
            if not prefs["logged_in"] or not prefs["selected"]:raise Problem("請登入並儲存選課後再整理。")
            if action=="extra.run" and cfg.get("email_enabled") and not req.get("confirm"):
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
                opts=options(cfg,prefs)
                opts.update(time=prefs["time"],frequency=prefs["frequency"],weekdays=prefs["weekdays"])
                if not demo and opts.get("mode") not in ("remote","extract"):
                    raise Problem("雲端需要選擇線上 AI 或本機摘錄模式。")
                msg=gh.deploy(client,private,opts,urls,lambda _:save(root,cfg),demo)
                save(root,cfg)
            else:
                msg=gh.remote(client,private,action.split(".")[1],root)
            return {"settings":public(cfg),"message":msg}
        raise Problem("這個功能無法使用。")
