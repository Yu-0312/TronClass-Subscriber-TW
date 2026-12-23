"""Offline first-use tests. Never access a real keychain, model, service or mailbox."""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import checkup_tw
import extras_tw as app
import gmail_tw
import managed_ai_tw as ai
import model_install_tw as installer
import service
import smart_tw as smart


class AutoDigest(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.worker=service.Service(self.root,Mock())
        self.prefs=dict(service.DEFAULT,quick_start=True,selected=["101"],logged_in=True,
                        courses=[dict(id="101",name="合成範例")])
        service.store(self.worker.config,self.prefs)
        self.events=[]
        self.blocks=[self.enterContext(patch(name,side_effect=AssertionError(name))) for name in
                     ("socket.create_connection","subprocess.Popen","smtplib.SMTP","smtplib.SMTP_SSL",
                      "smart_tw.send_mail","gmail_tw.send","extras_tw._master")]
        self.mock(app.gh,"cli_path",return_value="")
        self.mock(gmail_tw,"available",return_value=False)
        self.mock(smart.time,"sleep")
        self.supported=self.mock(installer,"supported",return_value=True)
        self.available=self.mock(ai,"available",return_value=False)
        self.mock(installer,"status",side_effect=lambda:dict(supported=True,ready=self.available.return_value))
        self.install=self.mock(installer,"install",side_effect=self.install_ok)
        self.session=self.mock(ai,"session",side_effect=self.server)
        self.http=self.mock(smart,"_post",return_value={"choices":[{"message":{"content":json.dumps({
            "points":[{"text":"提取是找回已經記住的內容。","refs":[1]}],
            "quiz":[{"question":"什麼是提取？","answer":"找回記得的內容。","refs":[1]}]})}}]})
        self.page()

    def mock(self,mod,name,**kwargs):
        return self.enterContext(patch.object(mod,name,**kwargs))

    def tearDown(self):
        for blocker in self.blocks:blocker.assert_not_called()
        self.worker.scheduler.apply.assert_not_called()
        self.assertFalse((self.root/"private.enc").exists())
        for call in self.http.call_args_list:
            self.assertEqual(call.args[0],"http://127.0.0.1:3456/v1/chat/completions")
            self.assertEqual(call.args[2],{"Authorization":"Bearer local-test"})

    def page(self,n=1,text="提取是找回已經記住的內容。",course="101"):
        service.store(self.root/"data"/course/"handouts"/f"slides-{n}.json",
                      dict(title=f"記憶 {n}",pages=[dict(page=1,text=text)]))

    def install_ok(self,progress):
        self.available.return_value=True
        return installer.status()

    @contextmanager
    def server(self,progress):
        self.events.append("started")
        try:
            yield dict(local_url="http://127.0.0.1:3456/v1/chat/completions",
                       local_headers={"Authorization":"Bearer local-test"})
        finally:self.events.append("closed")

    def digest(self,**kwargs):
        return app.digest(self.root,self.prefs,["101"],self.events.append,**kwargs)

    def item(self,n=1):
        return service.read(self.root/"smart.json")["items"]["101/slides-"+str(n)]

    def test_single_install_lifecycle_and_cache(self):
        self.page(2)
        self.page(3,"不在選取範圍","102")
        self.assertIn("2 份複習筆記",self.digest())
        self.install.assert_called_once()
        self.session.assert_called_once()
        self.assertEqual(self.http.call_count,2)
        self.assertEqual(self.events[-1],"closed")
        self.assertEqual(self.item()["provider"],"llama.cpp")
        self.assertNotIn("不在選取範圍",(self.root/"smart.html").read_text(encoding="utf-8"))
        self.assertNotIn("local-test",(self.root/"smart.json").read_text(encoding="utf-8"))
        self.digest()
        self.session.assert_called_once()
        self.page(4)
        self.digest()
        self.install.assert_called_once()
        self.assertEqual(self.session.call_count,2)

    def test_opt_in_and_explicit_off(self):
        for v in (False,None,1,"yes"):
            self.assertEqual(app.digest(self.root,{"quick_start":v},["101"],print),"")
        with patch.object(app,"load",return_value=dict(enabled=False,mode="managed")):
            self.assertEqual(self.digest(),"")
        with patch.object(app,"load",return_value=dict(enabled=True,mode="extract")):
            self.assertIn("本機摘錄",self.digest())
        self.install.assert_not_called()
        self.session.assert_not_called()

    def test_empty_course_avoids_model_and_network(self):
        app.digest(self.root,self.prefs,["404"],self.events.append)
        self.install.assert_not_called()
        self.session.assert_not_called()
        self.http.assert_not_called()

    def test_preinstalled_and_fresh_mode_cannot_inherit_secrets(self):
        self.available.return_value=True
        with patch.object(app,"load",return_value=dict(gemini_key="test-key",mode="remote",
                email_enabled=True,google_account=dict(email="fake@example.invalid"))):
            self.digest()
        self.install.assert_not_called()
        self.assertEqual(self.item()["provider"],"llama.cpp")
        self.http.assert_called_once()

    def test_interrupted_download_falls_back_retries_are_bounded_and_recovery_upgrades(self):
        self.install.side_effect=OSError("never-show")
        self.page(2)
        with patch.object(app.time,"time",return_value=1000) as clock:
            msg=self.digest()
            self.assertIn("本機原文摘錄",msg)
            self.assertNotIn("never-show",str(self.events)+msg)
            self.assertEqual(self.item()["provider"],"本機摘錄")
            self.digest()
            self.install.assert_called_once()
            for step in range(1,7):
                clock.return_value=1000+step*86401
                self.digest()
            self.assertEqual(self.install.call_count,3)
            self.http.assert_not_called()
            self.install.side_effect=self.install_ok
            self.digest(manual=True)
            self.assertEqual(self.item()["provider"],"llama.cpp")
            self.assertFalse((self.root/"auto-ai-retry.json").exists())

    def test_failed_launch_preserves_existing_notes_then_recovers(self):
        self.digest()
        saved=self.item()
        self.page(1,"提取是找回已經記住的內容。這是更新後的教材。")
        self.page(2)
        self.session.side_effect=RuntimeError("never-show")
        msg=self.digest()
        self.assertIn("保留上次",msg)
        self.assertNotIn("never-show",msg)
        self.assertEqual(self.item(),saved)
        self.assertEqual(self.item(2)["provider"],"本機摘錄")
        self.digest()
        self.assertEqual(self.session.call_count,2)
        self.session.side_effect=self.server
        with patch.object(app.time,"time",return_value=app.time.time()+7200):
            self.digest()
        self.assertNotEqual(self.item()["fingerprint"],saved["fingerprint"])
        self.assertEqual(self.item(2)["provider"],"llama.cpp")
        self.install.assert_called_once()

    def test_preflight_never_downloads_and_can_use_existing_legacy_model(self):
        self.mock(checkup_tw,"whisper")
        service.store(self.worker.config,dict(self.prefs,logged_in=False))
        def inspect():
            checks=app.execute(self.worker,dict(action="extra.check"))["checks"]
            return next(r for r in checks if r["label"]=="本機 AI")
        self.assertIn("自動準備",inspect()["detail"])
        self.session.assert_not_called()
        self.available.return_value=True  # Qwen 2.5 is usable, without the new Qwen 3 bundle.
        with patch.object(installer,"status",return_value=dict(ready=False,supported=True)), \
                patch.object(smart,"_ask",return_value={
                    "points":[{"text":"水受熱後蒸發變成水蒸氣。","refs":[1]}],
                    "quiz":[{"question":"水受熱後會怎樣？","answer":"水受熱後蒸發。","refs":[1]}]}):
            public=app.public({},self.prefs)
            self.assertTrue(public["managed"] and not public["model"]["ready"])
            self.assertEqual(inspect()["status"],"pass")
            self.session.assert_called_once()
        self.install.assert_not_called()

    def test_invalid_retry_file_does_not_erase_notes_or_download(self):
        service.store(self.root/"auto-ai-retry.json",dict(attempts="invalid"))
        self.assertIn("本機原文摘錄",self.digest())
        self.install.assert_not_called()
        self.session.assert_not_called()

    def test_unsupported_uses_extract_without_download(self):
        self.supported.return_value=False
        self.assertIn("不支援",self.digest())
        self.assertEqual(self.item()["provider"],"本機摘錄")
        self.install.assert_not_called()
        self.session.assert_not_called()

    def test_no_automatic_download_without_first_use_consent(self):
        with self.assertRaises(service.Problem):
            app.validate({},dict(mode="auto",enabled=True,consent=True))
        with self.assertRaises(service.Problem):
            app.validate({},dict(mode="auto",enabled=True),auto_available=True)
        first=app.execute(self.worker,dict(action="extra.get"))["settings"]
        self.assertTrue(first["automatic"] and first["auto_available"] and first["enabled"])
        self.assertEqual(first["mode"],"auto")
        self.assertFalse(first["model"]["ready"])
        with patch.object(app,"save") as saved:
            resp=app.execute(self.worker,dict(action="extra.save",mode="auto",enabled=True,
                                              consent=True,sources="https://example.org/lecture.pdf"))
            self.assertTrue(resp["settings"]["automatic"])
            data=saved.call_args.args[1]
        with patch.object(app,"load",return_value=data),patch.object(app,"save"),patch.object(app.gh,"Client"), \
                patch.object(app.gh,"deploy",return_value="demo") as deploy:
            app.execute(self.worker,dict(action="extra.deploy",token="",confirm=True))
            opts=deploy.call_args.args[2]
            self.assertEqual(opts["mode"],"extract")
            self.assertFalse(opts["ai_enabled"] or opts["llama_cpp"])
        self.install.assert_not_called()
        self.session.assert_not_called()


if __name__=="__main__":
    unittest.main()
