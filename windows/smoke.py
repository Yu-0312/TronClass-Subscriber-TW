"""Run only on the isolated Windows CI runner; no account, email or real class."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import subprocess
import sys
import urllib.request
import wave
import threading

import desktop, service, media_tw, windows_tw, portal, handout_tw, engine
import nacl.public, keyring, yt_dlp, olefile, imageio_ffmpeg, smart_tw
from playwright.sync_api import sync_playwright


def smoke():
    rt=Path(sys.executable).parent
    assert sys.flags.isolated and Path(service.__file__).is_relative_to(rt)
    assert (rt/".github/workflows/sync.yml").is_file()
    assert windows_tw.find_chrome(), "Chrome missing on runner"
    with TemporaryDirectory() as td:
        tmp=Path(td)/"測試 & Kedu"
        tmp.mkdir()
        app=service.Service(tmp)
        assert isinstance(app.scheduler,windows_tw.WinSchedule)
        with app.claim():
            assert app.busy()
        assert not app.busy()
        # Validate the task through Windows' own XML parser, without registering.
        xml=app.scheduler.payload(dict(time="09:30",frequency="weekly",weekdays=[3,7]))
        task=tmp/"weekly.xml"
        task.write_bytes(xml)
        script=("$ErrorActionPreference='Stop'; $svc=New-Object -ComObject Schedule.Service;"
                "$svc.Connect();$task=$svc.NewTask(0);$task.XmlText=[IO.File]::ReadAllText($env:KEDU_TASK);"
                "if($task.Triggers.Item(1).DaysOfWeek -ne 9){throw 'weekday mismatch'}")
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                       env={**os.environ,"KEDU_TASK":str(task)},check=True,timeout=40)
        with desktop.panel_context(app) as (server,url):
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(url+"state",timeout=10) as result:
                    assert json.load(result)["courses"]==[]
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=str(windows_tw.find_chrome()),headless=True)
                    page=browser.new_page()
                    page.goto(url)
                    page.locator("#login").first.wait_for(state="visible",timeout=15000)
                    browser.close()
            finally:
                server.shutdown()
                thread.join(5)
        # Run the actual native libraries and bundled CPU model on a 1 s WAV.
        with wave.open(str(tmp/"audio-0000.wav"),"wb") as f:
            f.setparams((1,2,16000,16000,"NONE","not compressed"))
            f.writeframes(bytes(32000))
        assert media_tw._probe(tmp/"audio-0000.wav",tmp)[0]==1.
        assert "ffmpeg version" in media_tw._run([media_tw.BIN+"ffmpeg","-version"],tmp,25)
        assert media_tw._run([media_tw.BIN+"yt-dlp","--version"],tmp,60).strip()
        out=media_tw._run([media_tw.BASE_PYTHON,"-B",media_tw.__file__,"--asr"],tmp,120)
        assert isinstance(json.loads(out.strip().splitlines()[-1]),list)
        # A synthetic one-page text PDF to exercise the separate PDFium process.
        objs=[b"<</Type/Catalog/Pages 2 0 R>>",b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
              b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Resources<</Font<</F 4 0 R>>>>/Contents 5 0 R>>",
              b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        stream=b"BT /F 12 Tf 20 200 Td (Test) Tj ET\n"
        objs.append(b"<< /Length %d >>\nstream\n"%len(stream)+stream+b"endstream")
        data=b"%PDF-1.4\n"
        offsets=[]
        for n,obj in enumerate(objs,1):
            offsets.append(len(data))
            data+=b"%d 0 obj\n"%n+obj+b"\nendobj\n"
        start=len(data)
        data+=b"xref\n0 6\n0000000000 65535 f \n"+b"".join(b"%010d 00000 n \n"%off for off in offsets)
        data+=b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"%start
        pdf=tmp/"test.pdf"
        pdf.write_bytes(data)
        assert handout_tw._pages(pdf,tmp)==[{"page":"1","text":"Test"}]
        print("Windows task XML, local browser, WAV, ffmpeg, yt-dlp, CPU Whisper and PDF passed")


if __name__=="__main__":
    smoke()
