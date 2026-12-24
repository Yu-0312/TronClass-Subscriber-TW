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
from unittest.mock import patch

import desktop, service, media_tw, windows_tw, portal, handout_tw, engine
import nacl.public, keyring, yt_dlp, olefile, imageio_ffmpeg, smart_tw, extras_tw, deploy_tw
from keyring.backends.Windows import WinVaultKeyring
from playwright.sync_api import sync_playwright


def check_schools(app,browser,page):
    """Use the installed UI and parsers. Intercept all traffic on the separate fixture page."""
    import campus_tw, lms_portal, login_alert_tw
    options=page.locator("#school")
    options.wait_for(state="visible",timeout=15000)
    platforms=set()
    schools=app.state()["schools"]
    assert len(schools)>=6
    fixtures={
        "canvas":'<div id="my_courses_table">',
        "moodle":'<div class="course-card">',
        "eeclass":'<div class="my-courses">',
    }
    fixture=browser.new_page(service_workers="block")
    # Playwright runs callbacks in a separate context; capture fixture
    # URLs while still inside campus_tw.use(), before issuing navigation.
    pages={}
    def local_only(route):
        html=pages.get(route.request.url)
        if html is None:
            route.abort()
            return
        route.fulfill(status=200,content_type="text/html",body=html)
    fixture.route("**/*",local_only)
    try:
        for school in schools:
            origin=school["origin"]
            options.select_option(value=origin,timeout=5000)
            assert page.input_value("#campus")==origin
            with campus_tw.use(origin):
                kind=campus_tw.platform()
                platforms.add(kind)
                assert school["platform"] in login_alert_tw.preview()["subject"]
                assert campus_tw.matches(campus_tw.courses_url())
                if kind in fixtures:
                    pages[campus_tw.courses_url()]=(
                        fixtures[kind]+
                        '<a class="coursename" href="'+campus_tw.course_url("101")+'">Course A</a>'+
                        '<a class="coursename" href="https://invalid.example/course/102">Other</a>'+
                        '<a hidden href="'+campus_tw.course_url("103")+'">Hidden</a></div>')
                    fixture.goto(campus_tw.courses_url(),timeout=6000)
                    assert lms_portal.discover(fixture,timeout=6)==[{"id":"101","name":"Course A"}]
    finally:
        fixture.close()
    assert {"moodle","canvas","eeclass","tronclass"} <= platforms
    options.select_option(value="")
    assert page.locator("#campus").is_editable()
    print("Bundled schools and offline LMS course discovery passed:",len(schools))


def smoke():
    import login_alert_tw, managed_ai_tw, model_install_tw, gmail_tw, checkup_tw
    import campus_tw, lms_portal
    assert "TronClass" in login_alert_tw.preview()["subject"] and not managed_ai_tw.available()
    rt=Path(sys.executable).parent
    assert sys.flags.isolated and Path(service.__file__).is_relative_to(rt)
    assert all(Path(mod.__file__).is_relative_to(rt) for mod in
               (managed_ai_tw,model_install_tw,gmail_tw,checkup_tw,campus_tw,lms_portal))
    assert model_install_tw.status()["supported"] and not model_install_tw.status()["ready"]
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
        # Exercise the packaged extension without school, SMTP, GitHub or credential access.
        assert WinVaultKeyring.__name__=="WinVaultKeyring"
        with patch.object(extras_tw,"_master",return_value=os.urandom(32)):
            # Keep a stable, temporary key across the round trip. Never touch the OS vault.
            sealed={"enabled":False,"smtp_password":"synthetic-only",
                    "google_account":{"email":"test@example.invalid","refresh_token":"dummy-offline-token"}}
            test_settings=tmp/"vault-test"
            extras_tw.save(test_settings,sealed)
            assert extras_tw.load(test_settings)==sealed
            assert b"synthetic-only" not in (test_settings/"private.enc").read_bytes()
            assert b"dummy-offline-token" not in (test_settings/"private.enc").read_bytes()
            public=extras_tw.public(sealed)
            assert "smtp_password" not in public and "google_account" not in public
            assert "dummy-offline-token" not in repr(public)
        templates=deploy_tw.code({"frequency":"weekly","weekdays":[3,7],"time":"09:30"})
        assert "core/digest_layout_tw.py" in templates and "core/login_alert_tw.py" not in templates
        assert "core/windows_tw.py" in templates and "core/extras_tw.py" not in templates
        for name in ("managed_ai_tw","model_install_tw","gmail_tw","checkup_tw"):
            assert "core/"+name+".py" not in templates
        assert "30 1 * * 3,0" in templates[".github/workflows/sync.yml"]
        print("Windows extension imports, encrypted settings and cloud templates passed")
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
                    page.locator("#campus:enabled").wait_for(state="visible",timeout=15000)
                    assert page.input_value("#campus")==""
                    check_schools(app,browser,page)
                    # Verify the beginner path using the bundled UI. The fake
                    # state never logs in, registers a task or starts a download.
                    courses=[dict(id="101",name="普通心理學"),dict(id="102",name="統計學")]
                    first={**app.state(),"campus":"https://learn.example.edu.tw","courses":courses,"logged_in":True,"can_start":True}
                    page.route(url+"state",lambda r:r.fulfill(json=first))
                    page.reload()
                    page.locator("#save:enabled").wait_for(state="visible",timeout=15000)
                    assert page.locator("#courses input:checked").count()==2
                    assert page.locator("#enabled").is_checked()
                    assert page.locator("#time").input_value()=="20:00"
                    assert not page.locator("#visits").is_checked()
                    assert not page.locator("#kPrefs").is_visible()
                    page.locator("#courses input").last.uncheck()
                    page.locator("#time").fill("19:30")
                    assert page.locator("#courses input:checked").count()==1
                    assert page.locator("#save").is_enabled()
                    assert page.locator("#firstInfo").is_visible()
                    assert "2.53 GB" in page.locator("#firstInfo").inner_text()
                    requests=[]
                    def capture(route):
                        requests.append(route.request.post_data_json)
                        route.fulfill(json={"ok":True})
                    page.route(url+"action",capture)
                    with page.expect_response(url+"action"):
                        page.locator("#save").click()
                    assert len(requests)==1
                    req=requests[0]
                    assert req["expected_campus"]==first["campus"]
                    assert req["action"]=="save" and req["quick_start"] is True
                    assert req["time"]=="19:30" and req["enabled"] is True
                    assert req["selected"]==["101"] and req["visits"] is False
                    page.unroute(url+"action")
                    page.unroute(url+"state")
                    page.reload()
                    page.locator("#login:enabled").wait_for(state="visible",timeout=15000)
                    page.locator("#kOpen").click()
                    page.locator("#kInstall:enabled").wait_for(state="visible",timeout=15000)
                    assert "Qwen3" in page.locator("#kModelDetails").inner_text()
                    page.locator("[data-tab=mail]").click()
                    page.locator("#kGoogleLink").wait_for(state="visible")
                    page.locator("#x-mode:enabled").wait_for(state="attached",timeout=15000)
                    assert page.locator("#kGoogleLink").is_enabled()==gmail_tw.available()
                    assert not page.locator("#kGoogleUnlink").is_visible()
                    page.locator("[data-tab=checks]").click()
                    page.locator("#kCheck").click()
                    whisper=page.locator("#kCheckRows li").filter(has=page.get_by_text("Whisper",exact=True))
                    whisper.wait_for(state="visible",timeout=180000)
                    assert whisper.locator("span.pass").count()==1,whisper.inner_text()
                    assert not page.locator("#kSendTest").is_checked()
                    page.locator("#kClose").click()
                    print("Windows quick start, optional model setup, mail UI and account-free checkup passed")
                    page.locator("#kOpen").click()
                    page.locator("#kPrefs").wait_for(state="visible",timeout=10000)
                    page.locator("#x-mode:enabled option[value=apple]:disabled").wait_for(state="attached",timeout=15000)
                    page.locator("#x-mode").select_option("remote")
                    page.locator("#x-gemini_key").wait_for(state="visible",timeout=10000)
                    page.locator("#kClose").click()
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
