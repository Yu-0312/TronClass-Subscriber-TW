"""Windows 10+ shell, Task Scheduler, and portable CPU media workers."""
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import wave
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
MODEL = "Systran/faster-whisper-base"
REV = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
DAYS = ("Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday")


def local_data():
    return Path(os.environ.get("LOCALAPPDATA", Path.home()/"AppData"/"Local"))/"Kedu"


def find_chrome():
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(key):
            exe=Path(os.environ[key])/"Google"/"Chrome"/"Application"/"chrome.exe"
            if exe.is_file():
                return exe
    return None


class fcntl:
    """Exclusive, non-blocking one-byte lock, released on close by Windows."""
    LOCK_EX,LOCK_NB=2,4
    @staticmethod
    def flock(handle, flags):
        import msvcrt
        if flags != fcntl.LOCK_EX | fcntl.LOCK_NB:
            raise ValueError("Unsupported lock mode")
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise BlockingIOError("Busy") from exc


def media_lock():
    folder=local_data()
    folder.mkdir(parents=True,exist_ok=True)
    return (folder/"media.lock").open("a+b")


def task_xml(cfg, sid, exe, start):
    """No shell or stored password. Run only in this user's interactive session."""
    from service import cadence
    if not re.fullmatch(r"S-1-[\d-]+",sid) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",cfg["time"]):
        raise ValueError("Invalid time or user")
    mode,days = cadence(cfg)
    task=ET.Element("Task",version="1.2",xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task")
    child=ET.SubElement
    trigger=child(child(task,"Triggers"),"CalendarTrigger")
    child(trigger,"StartBoundary").text=start.isoformat()+"T"+cfg["time"]+":00"
    child(trigger,"Enabled").text="true"
    if mode=="daily":
        child(child(trigger,"ScheduleByDay"),"DaysInterval").text="1"
    else:
        weeks=child(trigger,"ScheduleByWeek")
        slot=child(weeks,"DaysOfWeek")
        for d in days:
            child(slot,DAYS[d-1])
        child(weeks,"WeeksInterval").text="1"
    principal=child(child(task,"Principals"),"Principal",id="Kedu")
    child(principal,"UserId").text=sid
    child(principal,"LogonType").text="InteractiveToken"
    child(principal,"RunLevel").text="LeastPrivilege"
    settings=child(task,"Settings")
    for name,text in (("MultipleInstancesPolicy","IgnoreNew"),("DisallowStartIfOnBatteries","false"),
                      ("StopIfGoingOnBatteries","false"),("StartWhenAvailable","true"),
                      ("ExecutionTimeLimit","PT8H")):
        child(settings,name).text=text
    run=child(child(task,"Actions",Context="Kedu"),"Exec")
    child(run,"Command").text=str(exe)
    child(run,"Arguments").text="-X utf8 -B -m desktop scheduled"
    child(run,"WorkingDirectory").text=str(exe.parent)
    return ET.tostring(task,encoding="utf-16",xml_declaration=True)


class WinSchedule:
    def __init__(self,root):
        self.root=Path(root)
        self.label="Kedu-"+hashlib.sha256(str(self.root).lower().encode()).hexdigest()[:16]
        self.file=self.root/"schedule.xml"

    def call(self,*args):
        exe=Path(os.environ["SystemRoot"])/"System32"/"schtasks.exe"
        return subprocess.run([exe,*args],capture_output=True,timeout=20,
                               creationflags=subprocess.CREATE_NO_WINDOW).returncode==0

    def loaded(self):
        return self.call("/Query","/TN",self.label)

    def payload(self,cfg):
        exe=Path(os.environ["SystemRoot"])/"System32"/"whoami.exe"
        user=subprocess.check_output([exe,"/user","/fo","csv","/nh"],timeout=10,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
        sid=re.search(rb"S-1-\d+(?:-\d+)+",user).group().decode("ascii")
        return task_xml(cfg,sid,Path(sys.executable).with_name("pythonw.exe"),datetime.date.today())

    def apply(self,cfg):
        from service import Problem,store
        if self.file.is_symlink():
            raise Problem("排程檔路徑異常。")
        if not cfg["enabled"]:
            if self.loaded() and not self.call("/Delete","/TN",self.label,"/F"):
                raise Problem("Windows 無法移除排程，請檢查工作排程器。")
            self.file.unlink(missing_ok=True)
            return
        data=self.payload(cfg)
        old=self.file.read_bytes() if self.file.is_file() else None
        if data==old and self.loaded():
            return
        store(self.file,data)
        try:
            if not self.call("/Create","/TN",self.label,"/XML",str(self.file),"/F"):
                raise Problem("Windows 無法建立排程，請確認工作排程器已啟用。")
        except Exception:
            if old:
                store(self.file,old)
            else:
                self.file.unlink(missing_ok=True)
            raise


def model_path():
    path=HERE/"models"/"whisper-base-cpu"
    if all((path/f).is_file() for f in MODEL_FILES):
        return path
    if os.name=="nt":
        raise RuntimeError("未找到 Whisper 模型，請重新完整解壓縮。")
    from huggingface_hub import snapshot_download
    return Path(snapshot_download(repo_id=MODEL,revision=REV,allow_patterns=list(MODEL_FILES),
                                  token=False))


def asr_worker():
    from faster_whisper import WhisperModel
    from opencc import OpenCC
    model=WhisperModel(str(model_path()), device="cpu", compute_type="int8",
                       cpu_threads=min(4,os.cpu_count() or 1), local_files_only=True)
    convert=OpenCC("s2t").convert
    segments=[]
    offset=0.
    for audio in sorted(Path.cwd().glob("audio-*.wav")):
        with wave.open(str(audio)) as sound:
            length=sound.getnframes()/sound.getframerate()
        speech,_=model.transcribe(str(audio),language="zh",beam_size=3,
                                  condition_on_previous_text=False,temperature=0.0)
        for seg in speech:
            text=convert(seg.text.strip())
            start,end=max(0.,float(seg.start)),min(float(seg.end),length)
            if text and start<end:
                segments.append({"start":round(start+offset,3),"end":round(end+offset,3),"text":text})
        offset+=length
    print(json.dumps(segments,ensure_ascii=True),flush=True)


def pdf_worker(path):
    import pypdfium2 as pdfium
    rows=[]
    total=0
    with contextlib.closing(pdfium.PdfDocument(path)) as doc:
        if not 1<=len(doc)<=600:
            raise ValueError("講義頁數無效")
        for index in range(len(doc)):
            with contextlib.closing(doc[index]) as page, contextlib.closing(page.get_textpage()) as tp:
                if tp.count_chars()>150000:
                    raise ValueError("講義單頁文字過多")
                text=tp.get_text_bounded()
                total+=len(text)
                if total>5000000:
                    raise ValueError("講義文字過多")
                rows.append({"page":str(index+1),"text":text})
    print(json.dumps(rows,ensure_ascii=True),flush=True)


def run_panel():
    import webbrowser
    from desktop import panel_context
    from service import Service
    app=Service()
    with panel_context(app) as (server,url):
        server.timeout=1
        server.last=time.monotonic()
        finish=server.finish_request
        def handle(*args):
            server.last=time.monotonic()
            return finish(*args)
        server.finish_request=handle
        if not webbrowser.open(url):
            raise RuntimeError("無法開啟預設瀏覽器。")
        while time.monotonic()-server.last<300 or (app.worker and app.worker.is_alive()):
            server.handle_request()


def main():
    if sys.argv[1:]==["--check"]:
        from desktop import make_server
        import service, portal, engine, media_tw
        assert service.HOME==local_data() and model_path().is_dir()
    elif sys.argv[1:]==["--panel"]:
        try:
            run_panel()
        except Exception as exc:
            import ctypes
            msg="無法開啟課讀。請完整解壓縮並檢查防毒軟體與預設瀏覽器。\n"+type(exc).__name__
            ctypes.windll.user32.MessageBoxW(0,msg,"課讀",16)
            raise
    elif len(sys.argv)==3 and sys.argv[1]=="--pdf":
        pdf_worker(Path(sys.argv[2]))
    else:
        raise SystemExit(2)


if __name__=="__main__":
    main()
