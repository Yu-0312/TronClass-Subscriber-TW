"""No connections to real accounts. Exercise desktop ↔ private deployment boundary."""
import base64,json,os,sys,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import service,extras_tw as x, deploy_tw as d
from nacl.public import SealedBox,PrivateKey


class Config(unittest.TestCase):
    def test_notifications_do_not_send_or_use_secrets(self):
        with tempfile.TemporaryDirectory() as base, patch.object(x,"open_url") as op, patch.object(x,"load") as vault:
            app=service.Service(Path(base))
            x.execute(app,dict(action="extra.notifications",url="https://example.org"))
            op.assert_called_once_with("https://github.com/settings/notifications")
            vault.assert_not_called()
            for scheduled in (True,False):
                spec=d.code(dict(time="20:00",frequency="daily"),scheduled,not scheduled)[".github/workflows/sync.yml"]
                self.assertIn("if: failure()",spec)
                self.assertIn("GITHUB_STEP_SUMMARY",spec)
                self.assertNotIn("SMTP_PASSWORD",spec)

    def test_modes_and_passwords(self):
        cfg=x.validate({},dict(mode="remote",gemini_key="synthetic",enabled=True,consent=True))
        self.assertNotIn("synthetic",json.dumps(x.public(cfg)))
        with tempfile.TemporaryDirectory() as td,patch.object(x,"_master",return_value=os.urandom(32)):
            root=Path(td)
            x.save(root,cfg)
            self.assertNotIn(b"synthetic",(root/"private.enc").read_bytes())
            self.assertEqual(x.load(root),cfg)
        cfg=x.validate(cfg,dict(mode="local",consent=True))
        self.assertNotIn("gemini_key",x.options(cfg,{}))
        self.assertNotIn("gemini_key",x.validate(cfg,dict(erase=True)))
        with self.assertRaises(service.Problem):x.validate({},dict(mode="remote",deepseek_key="test"))
        with self.assertRaises(service.Problem):x.validate({},dict(email_enabled=True,consent=True))
    def test_schedule(self):
        self.assertEqual(d.utc_cron(dict(time="20:00")),"0 12 * * *")
        self.assertEqual(d.utc_cron(dict(time="01:45",frequency="weekly",weekdays=[1,7])),"45 17 * * 0,6")
        self.assertIn("30 1 * * 3,0",d.code(dict(time="09:30",frequency="weekly",weekdays=[3,7]))[".github/workflows/sync.yml"])
        self.assertNotIn("schedule:",d.code({},False)[".github/workflows/sync.yml"])
        with self.assertRaises(service.Problem):d.sources("https://example.org/course#password")
    def test_encrypted_secret_and_demo_scope(self):
        key=PrivateKey.generate()
        class API:
            def api(self,method,path,body=None):
                if path=="/user":return {"login":"Test"}
                if path=="/user/repos":
                    self.repo="Test/"+body["name"]
                    assert body["private"]
                    return {"private":True,"full_name":self.repo,"id":23}
                if path=="/repos/"+self.repo:
                    return {"private":True,"id":23,"full_name":self.repo,"owner":{"login":"Test"},"default_branch":"main"}
                if path.endswith("/git/ref/heads/main"):return {"object":{"sha":"abc"}}
                if path.endswith("/git/trees"):
                    self.tree=body
                    return {"sha":"t"}
                if path.endswith("/git/commits"):return {"sha":"commit"}
                if path.endswith("public-key"):return {"key_id":"kid","key":base64.b64encode(bytes(key.public_key)).decode()}
                if path.endswith("KEDU_CONFIG"):
                    self.decrypted=json.loads(SealedBox(key).decrypt(base64.b64decode(body["encrypted_value"])))
                if path.endswith("dispatches"):self.sent=body
                return {}
        gh=API()
        private={}
        cfg={"time":"20:00","email_enabled":True,"smtp_password":"never-on-branch"}
        d.deploy(gh,private,cfg,[],lambda cfg:None,True)
        self.assertTrue(gh.decrypted["demo"])
        self.assertNotIn("smtp_password",gh.decrypted)
        self.assertNotIn("never-on-branch",json.dumps(gh.tree))
        self.assertNotIn(private["archive_key"],json.dumps(gh.tree))
        self.assertEqual(gh.sent,{"ref":"main"})
        self.assertEqual(gh.decrypted["archive_key"],private["archive_key"])
    def test_never_publish_to_public_repo(self):
        from unittest.mock import Mock
        cli=Mock()
        cli.api.return_value={"private":False}
        with self.assertRaises(service.Problem):
            d.verify(cli,dict(repo="person/Kedu-Sync-abc123"))
        self.assertEqual(cli.api.call_count,1)
    def test_manual_selection_limits_and_preview_does_not_deliver(self):
        with tempfile.TemporaryDirectory() as td,patch.object(x,"load",return_value=dict(enabled=True,email_enabled=True)),patch.object(x.smart_tw,"run",return_value={"message":"ok"}) as run:
            path=Path(td)
            self.assertEqual(x.digest(path,{},["1"],print,True,True),"ok")
            self.assertFalse(run.call_args.args[1]["email_enabled"])
            self.assertEqual(run.call_args.args[3],["1"])
            with self.assertRaises(service.Problem):x.digest(path,{},[],print,True,False)
