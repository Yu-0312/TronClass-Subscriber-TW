"""Local preflight. No user lesson, authentication data, or remote AI prompt is exported."""
from contextlib import nullcontext
from email.message import EmailMessage
from pathlib import Path
import json
import shutil
import tempfile
import wave
import service
import smart_tw
import campus_tw as campus


def whisper():
    import media_tw as media
    with tempfile.TemporaryDirectory() as base:
        root=Path(base)
        with wave.open(str(root/"audio-0000.wav"),"wb") as w:
            w.setparams((1,2,16000,0,"NONE","not compressed"))
            w.writeframes(bytes(32000))
        # The same worker loads Whisper and processes a second of local silence.
        media._run([media.BIN+"ffmpeg","-version"],root,20)
        raw=media._run([media.BASE_PYTHON,"-B",Path(media.__file__).resolve(),"--asr"],root,120)
        if not isinstance(json.loads(raw.strip().splitlines()[-1]),list):
            raise ValueError("invalid worker output")


def sample(cfg,progress):
    import extras_tw
    import managed_ai_tw
    opts=extras_tw.options(cfg,{})
    providers=smart_tw._providers(opts)
    if not providers or providers[0] not in {"llama.cpp","Ollama","Apple"}:
        raise ValueError("only a configured local provider may run this test")
    source=[["口述 00:01","今天談水的循環。水受熱後蒸發變成水蒸氣，水蒸氣遇冷凝結成小水滴。"],
            ["口述 00:50","水滴聚集形成雲。雨水落到地表後，又能流入河川與海洋。"]]
    ctx=managed_ai_tw.session(progress) if cfg.get("mode") in ("managed","auto") else nullcontext({})
    with ctx as local:
        result=smart_tw._ask(providers[0],{**opts,**local},
                             smart_tw._encode([[n,*v] for n,v in enumerate(source,1)]))
        summary=smart_tw._parse(result,source,True)
        if not summary["points"] or not summary["quiz"]:raise ValueError("empty summary")


def test_message(sender,receiver):
    msg=EmailMessage()
    msg["From"],msg["To"]=sender,receiver
    msg["Subject"]="課讀｜寄信測試"
    msg.set_content("這是你在課讀按下「一鍵測試」後收到的測試信。沒有附上教材或帳號資料，也不需要重新登入。")
    return msg


def run(app,prefs,cfg,progress,send_test=False):
    import portal
    import gmail_tw
    rows=[]
    def check(label,status,detail):
        rows.append(dict(label=label,status=status,detail=detail))
    progress("正在確認可用空間與本機儲存…")
    try:
        with tempfile.TemporaryFile(dir=app.root) as file:file.write(b"local check")
        free=shutil.disk_usage(app.root).free/2**30
        check("本機儲存","pass" if free>=9 else "warn",f"可用 {free:.1f} GiB。建議保留至少 9 GiB。")
    except OSError:check("本機儲存","fail","請檢查磁碟空間及資料夾寫入權限。")
    progress("正在檢查課程清單…")
    if not prefs.get("logged_in"):
        check(campus.label(),"warn","請按登入按鈕，在 Chrome 完成學校驗證。")
    else:
        try:
            with app.connect(app.root,False) as page:
                courses=service.courses_page(page,False,app.cancel)
            selected=set(prefs.get("selected",[]))
            seen={c["id"] for c in courses}
            missing=selected-seen
            if missing:
                check(campus.label(),"warn",f"有 {len(missing)} 門已選課程未出現，請重新確認選課。")
            elif not selected:check(campus.label(),"warn","登入有效。請勾選課程並儲存設定。")
            else:check(campus.label(),"pass",f"已讀到 {len(seen)} 門課程，已選 {len(selected)} 門。")
        except portal.LoginRequired:check(campus.label(),"fail","學校需要重新驗證，請重新登入。")
        except Exception:check(campus.label(),"fail","無法讀取課程，請檢查網路、Chrome 和校方服務。")
    if not prefs.get("enabled"):
        check("同步排程","warn","目前為手動同步。要定時執行，請在主畫面開啟自動同步並儲存。")
    else:
        try:loaded=app.scheduler.loaded()
        except Exception:loaded=False
        check("同步排程","pass" if loaded else "fail",
              "已向系統註冊，執行時間 "+prefs["time"]+"。" if loaded else "系統未偵測到排程，請重新儲存。")
    progress("正在用本機測試音訊載入 Whisper…")
    try:
        whisper()
        check("Whisper","pass","已載入模型並處理一秒測試音訊。")
    except Exception:check("Whisper","fail","無法載入音訊工具，請完整解壓縮相符的安裝包再試。")
    mode=cfg.get("mode","extract")
    import managed_ai_tw, model_install_tw
    if mode=="auto" and not managed_ai_tw.available():
        # A preflight must never initiate a multi-gigabyte model download.
        check("本機 AI","warn","這次不下載模型。有新教材時，課讀會自動準備本機 AI，尚未就緒時先摘錄原文。"
              if model_install_tw.supported() else "這台電腦不支援本機 AI，會使用原文摘錄。")
    elif mode=="extract":
        check("筆記整理","warn","目前使用原文摘錄。如要自動產生 AI 重點，請選本機模型並儲存。")
    elif mode=="remote":
        check("筆記整理","warn","線上 AI 未呼叫，這次測試不會傳送教材或產生 API 費用。")
    else:
        progress("正在用兩句示範教材測試本機 AI…")
        try:
            sample(cfg,progress)
            check("本機 AI","pass","已從示範教材產生重點與自測題。")
        except Exception:check("本機 AI","fail","無法產生示範筆記，請確認模型安裝與可用記憶體。")
    if not cfg.get("enabled"):
        check("自動整理","warn","「每次本機同步後整理複習筆記」尚未開啟。")
    progress("正在檢查寄信方式…")
    google=cfg.get("mail_mode")=="gmail"
    account=cfg.get("google_account") or {}
    sender=account.get("email") if google else cfg.get("smtp_user")
    ready=bool(sender and (account.get("refresh_token") if google else cfg.get("smtp_password")))
    if not ready:
        check("寄信","fail" if send_test or cfg.get("email_enabled") or cfg.get("login_alert_enabled") else "warn",
              "尚未設定寄信。可略過此步，在本機閱讀筆記。")
    else:
        try:
            if send_test:
                smart_tw.send_mail({**cfg,"receiver":sender},test_message)
                check("寄信","pass","伺服器已接受本人測試信，請至收件匣確認。")
            elif google:
                if gmail_tw.check(account)!=sender:raise ValueError()
                check("Google 授權","pass","已確認連結的信箱，沒有寄信。")
            else:check("寄信","warn","已保存 SMTP 設定。勾選寄測試信才會連線。")
        except TimeoutError:check("寄信","warn","無法確認寄送結果，請先查看信箱。課讀不會主動重寄測試信。")
        except Exception:check("寄信","fail","請重新連結 Google 或確認 SMTP 設定。")
        if not cfg.get("email_enabled"):
            check("摘要通知","warn","摘要推送尚未勾選。")
    failed=sum(x["status"]=="fail" for x in rows)
    warnings=sum(x["status"]=="warn" for x in rows)
    message=f"檢查完成。{len(rows)-failed-warnings} 項通過，{warnings} 項提醒，{failed} 項未通過。"
    return dict(message=message,checks=rows)
