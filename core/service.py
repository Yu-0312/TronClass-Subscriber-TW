"""課讀. Local-only state, dedicated Chrome profile and per-user macOS scheduler."""
import campus_tw as campus
import contextlib, datetime, hashlib, json, os, plistlib, re, shutil, subprocess, sys
import tempfile, threading, time
from pathlib import Path
from urllib.parse import urlsplit

try:
    import fcntl
except ImportError:
    from windows_tw import fcntl
if os.name=="nt":
    import windows_tw

HERE = Path(__file__).resolve().parent
HOME = windows_tw.local_data() if os.name=="nt" else Path.home()/"Library"/"Application Support"/"課讀"
LABEL = "tw.fju.kedu.subscriber"
DEFAULT = dict(courses=[], selected=[], logged_in=False, enabled=False, visits=False, time="20:00",
               frequency="daily", weekdays=[1])
OUTPUTS = {"notes":"index.html","review":"待核對與預習.html"}
BASE_ENV = {"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","LANG":"zh_TW.UTF-8",
            "PYTHONDONTWRITEBYTECODE":"1","PYTHONNOUSERSITE":"1","HF_HUB_OFFLINE":"1"}
class Problem(Exception): pass
class Cancelled(Exception): pass

def store(path, obj):
    raw = obj if isinstance(obj, bytes) else json.dumps(obj,ensure_ascii=False,indent=2).encode()
    path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)

def read(path):
    if path.is_symlink(): raise Problem("設定檔位置異常。")
    try: return json.loads(path.read_bytes())
    except FileNotFoundError: return {}
    except (ValueError, OSError): raise Problem("無法讀取設定，請檢查本機磁碟。")

def stamp():
    return datetime.datetime.now().strftime("%m/%d %H:%M")

def cadence(settings):
    """Store ISO weekdays, in calendar order. Only launchd uses Sunday zero."""
    frequency=settings.get("frequency","daily")
    days=settings.get("weekdays",[1])
    if frequency not in ("daily","weekly"):
        raise Problem("請選擇每天或每週同步。")
    if (not isinstance(days,list) or not 1<=len(days)<=7
            or any(type(day) is not int or day<1 or day>7 for day in days)
            or len(set(days))!=len(days)):
        raise Problem("請選擇至少一個有效且不重複的星期。")
    return frequency,sorted(days)

def cadence_text(cfg):
    mode,days=cadence(cfg)
    if mode=="daily" or len(days)==7:return "每天"
    if days==[1,2,3,4,5]:return "週一至週五"
    if days==[6,7]:return "週六、週日"
    return "每週"+"、".join("一二三四五六日"[d-1] for d in days)

class Schedule:
    def __init__(self,root,label=LABEL,folder=None,command=None):
        self.root=root
        self.label=label
        self.file=(folder or Path.home()/"Library"/"LaunchAgents")/(label+".plist")
        self.target="gui/"+str(os.getuid())
        self.command=command or [sys.executable,"-E","-s","-B",str(HERE/"desktop.py"),"scheduled"]
    def spec(self,hour,frequency="daily",weekdays=None):
        h,m=map(int,hour.split(":"))
        mode,days=cadence({"frequency":frequency,"weekdays":[1] if weekdays is None else weekdays})
        interval={"Hour":h,"Minute":m}
        if mode=="weekly":
            interval=[{**interval,"Weekday":day%7} for day in days]
        return {"Label":self.label,"ProgramArguments":self.command,
            "WorkingDirectory":str(self.root),"EnvironmentVariables":BASE_ENV,
            "StartCalendarInterval":interval,"ProcessType":"Standard",
            "Nice":4,"Umask":63,
            "StandardOutPath":str(self.root/"background.log"),
            "StandardErrorPath":str(self.root/"background.log")}
    def call(self,*args):
        return subprocess.run(["/bin/launchctl",*args],stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,timeout=20).returncode==0
    def loaded(self):
        return self.call("print",self.target+"/"+self.label)
    def unload(self):
        if self.loaded() and not self.call("bootout",self.target+"/"+self.label):
            raise Problem("macOS 無法停止原時程，請檢查「登入項目與延伸功能」。")
        for _ in range(50):
            if not self.loaded(): return
            time.sleep(.08)
        raise Problem("原時程尚未結束，請稍後重試。")
    def register(self):
        for _ in range(5):
            if self.call("bootstrap",self.target,str(self.file)) and self.loaded(): return
            time.sleep(.25)
        raise Problem("macOS 未啟用背景更新。請在「系統設定 → 一般 → 登入項目與延伸功能」允許背景執行。")
    def apply(self,cfg):
        if self.file.is_symlink(): raise Problem("排程檔路徑異常。")
        previous=self.file.read_bytes() if self.file.exists() else None
        desired=plistlib.dumps(self.spec(cfg["time"],*cadence(cfg))) if cfg["enabled"] else None
        active=self.loaded()
        if previous==desired and active==bool(desired): return
        if active: self.unload()
        try:
            if desired:
                store(self.file,desired)
                self.register()
            else: self.file.unlink(missing_ok=True)
        except Exception:
            if self.loaded(): self.unload()
            if previous:
                store(self.file,previous)
                if active:self.register()
            else:self.file.unlink(missing_ok=True)
            raise

@contextlib.contextmanager
def browser(root,interactive):
    from playwright.sync_api import sync_playwright
    chrome=next((d/"Google Chrome.app"/"Contents"/"MacOS"/"Google Chrome" for d in
          [Path("/Applications"),Path.home()/"Applications"]
          if (d/"Google Chrome.app"/"Contents"/"MacOS"/"Google Chrome").is_file()),None)
    if os.name=="nt":chrome=windows_tw.find_chrome()
    if not chrome: raise Problem("請先安裝 Google Chrome，再按登入。")
    profile=root/"profile"
    if profile.is_symlink(): raise Problem("登入資料夾異常。")
    # Ask Chrome to resume its own session only after a clean shutdown on a blank
    # tab. Never reopen an activity, export credentials, or copy the user's profile.
    marker=root/"resume-blank"
    resume=marker.is_file() and not marker.is_symlink()
    marker.unlink(missing_ok=True)
    with sync_playwright() as pw:
        ctx=pw.chromium.launch_persistent_context(str(profile),executable_path=str(chrome),
              headless=not interactive,accept_downloads=True,locale="zh-TW",no_viewport=True,
              chromium_sandbox=True,ignore_default_args=["--use-mock-keychain","--password-store=basic"],
              args=["--autoplay-policy=user-gesture-required","--disable-sync","--disable-notifications",
                    "--no-default-browser-check","--window-size=1120,820"]+
                   (["--restore-last-session"] if resume else []))
        try:
            page=ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(12000)
            yield page
        finally:
            blank=False
            with contextlib.suppress(Exception):
                tabs=ctx.pages
                if tabs:
                    tabs[0].goto("about:blank",wait_until="load",timeout=3000)
                    for tab in tabs[1:]:tab.close()
                    blank=len(ctx.pages)==1 and tabs[0].url=="about:blank"
            with contextlib.suppress(Exception):
                ctx.close()
                if blank:store(marker,b"1")

def courses_page(page,interactive,cancel,progress=None):
    """Use the dedicated browser's event loop while waiting for the user to finish SSO."""
    import portal
    from playwright.sync_api import Error
    if campus.platform() != "tronclass":
        from lms_sync import courses_page as school_courses
        return school_courses(page, interactive, cancel, progress)
    ctx=page.context
    def pages():
        # Each Chrome profile belongs to this app instance. Never attach to other browsers.
        opened=ctx.pages
        return [p for p in (opened if isinstance(opened,list) else [page]) if not p.is_closed()]
    def school_path(tab):
        u=urlsplit(tab.url)
        if campus.matches(tab.url):
            return u.path.rstrip("/") or "/"
        return None
    def notify(text):
        if progress:progress(text)
    try:
        response=page.goto(campus.courses_url(),wait_until="domcontentloaded",timeout=45000)
        if not interactive and response and isinstance(response.status, int) and response.status>=400:
            if response.status==401 and school_path(page)=="/user/courses":
                raise portal.LoginRequired("校方需要重新驗證。")
            raise RuntimeError("課程清單暫時無法使用。")
    except Error as exc:
        if not interactive:raise
        if "net::ERR_" in str(exc) and "ERR_ABORTED" not in str(exc):
            raise Problem("開啟失敗，請確認學校的 TronClass 網址、網路和安全憑證。") from None
    if not interactive:return portal.discover(page,timeout=50)
    deadline=time.monotonic()+600
    next_try=0
    attempts=0
    last_hint=None
    while time.monotonic()<deadline:
        if cancel.is_set():raise Cancelled()
        opened=pages()
        if not opened:raise Problem("登入視窗已關閉，請再按一次登入。")
        try:
            # page.url and is_closed() are cached in the synchronous API. A normal
            # thread sleep here starves the callbacks for redirects and new tabs.
            opened[-1].wait_for_timeout(220)
            if cancel.is_set():raise Cancelled()
            tabs=[(p,school_path(p)) for p in reversed(pages())]
            for tab,path in tabs:
                if path!="/user/courses":continue
                if last_hint!="courses":
                    notify("已到達「我的課程」，正在讀取各頁課程…")
                    last_hint="courses"
                try:
                    return portal.discover(tab,timeout=25)
                except portal.LoginRequired:
                    continue
                except RuntimeError as exc:
                    if school_path(tab)!="/user/courses": continue
                    raise Problem("課程頁已開啟，但清單未讀取完整。"+str(exc)[:100]+" 請按「登入 TronClass」重試。") from None
            for tab,path in tabs:
                if (not path or path=="/user/courses" or
                        re.search(r"/(?:cas|login|signin|sign_in|auth|sso|oauth|verify|mfa)(?:/|$)",path,re.I)):
                    continue
                if time.monotonic()<next_try or attempts>=3:continue
                if tab.locator('input[type=password]:visible, .login-form:visible, .login-page:visible').count():continue
                known=path in {"/","/user","/user/dashboard","/dashboard","/user/index","/user/home","/home","/user/notifications","/user/todos","/user/todo"}
                if not known and not tab.locator('a[href^="/user/courses"]:visible').count():continue
                next_try=time.monotonic()+12
                attempts+=1
                notify("校方已跳轉，正在開啟「我的課程」…")
                last_hint="landing"
                tab.goto(campus.courses_url(),wait_until="domcontentloaded",timeout=35000)
                break
            else:
                if last_hint!="waiting":
                    notify("請在課讀開啟的 Google Chrome 完成登入。若已登入，請在同一個視窗打開「我的課程」。")
                    last_hint="waiting"
        except Error:
            if not pages():raise Problem("登入視窗已關閉，請再按一次登入。")
    raise Problem("登入等待逾時。請再按「登入 TronClass」，並在專用 Chrome 視窗開啟「我的課程」。")


class Service:
    def __init__(self,root=HOME,schedule=None,connect=browser):
        # The OS task and the worker lock keep one stable path across upgrades.
        self.base=Path(root)
        self.base.mkdir(parents=True,exist_ok=True,mode=0o700)
        if self.base.is_symlink():raise Problem("資料夾路徑異常。")
        self.picker=self.base/"school.json"
        self._view=threading.RLock()
        self.campus=self._saved_campus()
        self.root=self._directory(self.campus)
        self.scheduler=schedule or (windows_tw.WinSchedule(self.base) if os.name=="nt" else Schedule(self.base))
        self.connect=connect
        self.cancel=threading.Event()
        self.mutex=threading.RLock()
        self.worker=None

    @property
    def config(self):
        return self.root/"preferences.json"

    @property
    def status(self):
        return self.root/"sync.json"

    def _saved_campus(self):
        saved=read(self.picker)
        if not saved and not self.picker.exists():
            # Old versions placed all files at the root. Do not move any of them.
            return campus.LEGACY if any((self.base/p).exists() for p in
                ("preferences.json","profile","data","index.html")) else ""
        try:
            if campus.normalize(saved["origin"])==saved["origin"]:
                return saved["origin"]
        except (ValueError,TypeError,KeyError):
            pass
        raise Problem("學校網址設定異常，已停止讀取課程。")

    def _directory(self,site):
        if not site or site==campus.LEGACY:
            return self.base
        parent=self.base/"schools"
        target=parent/hashlib.sha256(site.encode("ascii")).hexdigest()
        for folder in (parent,target):
            if folder.is_symlink():raise Problem("學校資料夾路徑異常。")
            folder.mkdir(mode=0o700,exist_ok=True)
        return target

    def check_campus(self,payload):
        if "expected_campus" in payload and payload["expected_campus"]!=self.campus:
            raise Problem("學校已變更，請重新整理畫面後再操作。")
        if (self.campus or self.picker.exists()) and self._saved_campus()!=self.campus:
            raise Problem("另一個視窗已切換學校，請重新開啟課讀。")

    def _select(self,value):
        try:site=campus.normalize(value)
        except ValueError as exc:raise Problem(str(exc)) from None
        with self._view:
            if site==self.campus:return
            if self.prefs()["enabled"]:
                raise Problem("請先暫停原學校的自動同步，再切換學校。")
            root=self._directory(site)
            if read(root/"preferences.json").get("enabled"):
                raise Problem("目標學校仍有排程，請先確認排程設定。")
            store(self.picker,{"origin":site})
            self.root,self.campus=root,site

    def prefs(self):return {**DEFAULT,**read(self.config)}
    @contextlib.contextmanager
    def claim(self):
        if (self.base/"worker.lock").is_symlink():raise Problem("工作鎖路徑異常。")
        handle=os.fdopen(os.open(self.base/"worker.lock",os.O_RDWR|getattr(os,"O_NOFOLLOW",0)|os.O_CREAT,0o600),"r+")
        with handle:
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise Problem("正在處理另一項工作，請稍後再試。")
            self.check_campus({})
            # Each worker, including advanced settings, gets its own task-local origin.
            with campus.use(self.campus or campus.LEGACY):
                yield
    def busy(self):
        try:
            with self.claim():return False
        except Problem:return True
    def update(self,**values):
        store(self.status,{**read(self.status),**values})
    def can_start(self,cfg):
        # A draft is just a suggestion. Login alone never schedules a job or
        # opts existing users into a different summary provider.
        private=self.root/"private.enc"
        return bool(cfg.get("logged_in") and cfg.get("courses") and not cfg.get("selected")
                    and not cfg.get("enabled") and not cfg.get("visits")
                    and "schedule_version" not in cfg and not cfg.get("quick_start")
                    and not private.exists() and not private.is_symlink())

    def state(self):
        with self._view:
            return self._state()

    def _state(self):
        cfg=self.prefs()
        data=dict(phase="idle",message="",error="",last_run="",created=0,cached=0,pending=0,failed=0)
        data.update(read(self.status))
        data["busy"]=self.busy()
        if not data["busy"] and data["phase"]!="idle":
            data.update(phase="idle",message="",error="上一次工作已中斷，請重試。")
        data["guide_dismissed"]=(self.root/"guide-complete").is_file()
        data["can_start"]=self.can_start(cfg)
        data["upgrade_schedule"]=bool(cfg["enabled"] and cfg.get("schedule_version")!="1.0.0")
        data["has_smart"]=(self.root/"smart.html").is_file() and not (self.root/"smart.html").is_symlink()
        data["has_notes"]=(self.root/OUTPUTS["notes"]).is_file()
        data["has_review"]=(self.root/OUTPUTS["review"]).is_file()
        return {**cfg,**data,"campus":self.campus,"schools":campus.schools()}
    def settings(self,cfg,payload):
        ids=payload.get("selected")
        hour=payload.get("time")
        if not cfg["logged_in"]: raise Problem("請先登入學校的教學平台。")
        if (not isinstance(ids,list) or any(not isinstance(i,str) or not re.fullmatch("[0-9]{1,12}",i)
             for i in ids) or not set(ids)<={c["id"] for c in cfg["courses"]}):
            raise Problem("課程已更新，請重新勾選。")
        if any(type(payload.get(k)) is not bool for k in ("enabled","visits")):
            raise Problem("請確認排程與連結選項。")
        if payload["visits"] and campus.platform() != "tronclass":
            raise Problem("只有 TronClass 可選擇開啟新活動。")
        if not ids and payload["enabled"]: raise Problem("請先勾選至少一門課。")
        if not isinstance(hour,str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",hour):
            raise Problem("請選擇有效的時間。")
        if "quick_start" in payload:
            if (payload["quick_start"] is not True or not self.can_start(cfg)
                    or not ids or payload["visits"]):
                raise Problem("請重新確認課程和整理時間。")
            cfg={**cfg,"quick_start":True}
        # Old clients omitted both fields. Preserve a weekly choice on other edits.
        if payload.get("frequency")=="weekly" and "weekdays" not in payload:
            raise Problem("每週同步需要選擇星期。")
        frequency,weekdays=cadence({**cfg,**payload})
        return {**cfg,"frequency":frequency,"weekdays":weekdays,"schedule_version":"1.0.0",
                "selected":list(dict.fromkeys(ids)),"time":hour,
                "enabled":payload["enabled"],"visits":payload["visits"]}
    def commit(self,cfg,old):
        self.scheduler.apply(cfg)
        try:store(self.config,cfg)
        except Exception:
            self.scheduler.apply(old)
            raise
    def execute(self,payload):
        with self.mutex:
            self.check_campus(payload)
            return self._execute(payload)

    def _execute(self,payload):
        action=payload.get("action")
        if action in OUTPUTS:
            dest=self.root/OUTPUTS[action]
            if not dest.is_file() or dest.is_symlink():raise Problem("還沒有可開啟的筆記。")
            if os.name=="nt":os.startfile(str(dest))
            else:subprocess.run(["/usr/bin/open",str(dest)],check=True,timeout=10)
            return
        if action=="cancel":
            if self.worker and self.worker.is_alive() and read(self.status).get("phase")=="login":
                self.cancel.set()
            else:raise Problem("目前沒有可取消的登入。")
            return
        if action in ("save","logout","pause"):
            with self.claim():
                old=self.prefs()
                if action=="pause":
                    cfg={**old,"enabled":False}
                    msg="已停止自動同步，保留選課設定。"
                elif action=="save":
                    cfg=self.settings(old,payload)
                    msg=("已儲存，"+cadence_text(cfg)+" "+cfg["time"]+" 自動更新。" if cfg["enabled"] else "已儲存，背景排程已關閉。")
                else:
                    cfg={**DEFAULT,"time":old["time"]}
                    msg="已清除課讀的登入資料並關閉排程，筆記仍在這台電腦。"
                first=action=="save" and payload.get("quick_start") is True
                if first and self.worker and self.worker.is_alive():raise Problem("請等目前的工作完成。")
                self.commit(cfg,old)
                if action=="logout" and (self.root/"profile").exists():shutil.rmtree(self.root/"profile")
                self.update(phase="idle",message=msg,error="")
            if not first:return
            # The schedule and consent have been persisted. Use the normal
            # worker for the first pass. Never start one for an ordinary edit.
            action="sync"
        if action not in {"login","sync","refresh"}: raise Problem("無效的操作。")
        if self.worker and self.worker.is_alive():raise Problem("請等目前的工作完成。")
        with self.claim():
            if action=="login":
                self._select(payload.get("campus",self.campus))
            cfg=self.prefs()
            if action!="login" and not cfg["logged_in"]:raise Problem("請先登入學校的教學平台。")
            if action=="sync" and not cfg["selected"]:raise Problem("請先儲存想同步的課程。")
            self.cancel.clear()
            self.update(phase=action,error="",message="正在啟動…")
        started=threading.Event()
        self.worker=threading.Thread(target=self.run,args=(action,started),daemon=False)
        self.worker.start()
        started.wait(2)
    def run(self,action,started=None):
        import portal
        try:
            with self.claim():
                if started:started.set()
                cfg=self.prefs()
                if action=="scheduled":
                    if not cfg["enabled"] or not cfg["selected"]:return
                    if not cfg["logged_in"]:
                        import login_alert_tw
                        note=login_alert_tw.retry(self)
                        self.update(phase="idle",message="",error="登入過期，請開啟課讀重新登入。"+note)
                        return
                    action="sync"
                try:
                    self.update(phase=action,error="",message="請在 Google Chrome 完成學校登入，回到「我的課程」。" if action=="login" else "正在核對目前的課程…")
                    self.collect(action,cfg,portal)
                except Cancelled:self.update(message="已取消登入。",error="")
                except portal.LoginRequired:
                    import login_alert_tw
                    note=login_alert_tw.expire(self) if action!="login" else ""
                    self.update(message="",error="請重新登入 "+campus.label()+"，原有筆記與設定都已保留。"+note)
                except Problem as e:self.update(message="",error=str(e))
                except Exception as exc:
                    self.update(message="",error="未能完成。請確認 Chrome、網路與校方登入後重試（"+type(exc).__name__+"）。")
                finally:self.update(phase="idle")
        except Problem:
            if started:started.set()
    def collect(self,action,cfg,portal):
        from engine import process
        snapshots={}
        errors=[]
        def progress(message): self.update(message=message)
        with self.connect(self.root,action=="login") as page:
            courses=courses_page(page,action=="login",self.cancel,progress)
            if self.cancel.is_set():raise Cancelled()
            if not courses:raise Problem("未能讀取課程清單，請回到「我的課程」重試。")
            visible={r["id"] for r in courses}
            chosen=[r for r in courses if r["id"] in cfg["selected"]]
            missing=set(cfg["selected"])-visible
            if missing:
                errors.append(str(len(missing))+" 門已選課程未出現在清單，請確認帳號或重新選課。")
            cfg.pop("login_notice",None)
            store(self.config,{**cfg,"courses":courses,"logged_in":True})
            if action!="sync":
                self.update(message=f"已取得 {len(courses)} 門課程。",error=" ".join(errors))
                return
            for row in chosen:
                progress("檢查教材 · "+row["name"])
                cid=row["id"]
                try:
                    snapshots[cid]=portal.scan(page,self.root,cid,allow_visits=cfg["visits"])
                    issues=read(self.root/"cache"/("portal-"+cid+".json")).get("issues",[])
                    if issues:errors.append(row["name"]+" · "+issues[0])
                except portal.LoginRequired: raise
                except Problem as exc: errors.append(row["name"]+" · "+str(exc))
                except Exception as exc: errors.append(row["name"]+" · 教材讀取失敗（"+type(exc).__name__+"）")
        result=dict(created=0,cached=0,pending=0,failed=0,errors=[])
        if snapshots:
            progress("正在整理影片與講義筆記…")
            result=process(self.root,chosen,snapshots,progress,True)
        errors+=result.pop("errors")
        extra=""
        if snapshots and (cfg.get("quick_start") or (self.root/"private.enc").is_file()):
            try:
                from extras_tw import digest
                extra=digest(self.root,cfg,list(snapshots),progress)
            except Exception:errors.append("無法完成複習筆記或寄送，請檢查進階設定。")
        result["failed"]=len(errors)
        self.update(**result,last_run=stamp(),message="本次已檢查 "+str(len(snapshots))+" 門課程。"+extra,
                    error="　".join(errors[:3]))
