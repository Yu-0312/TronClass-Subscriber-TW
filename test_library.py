"""Public infrastructure tests. No account access, no personal study material."""
import sys
import unittest
import tempfile
import json
from unittest.mock import Mock, patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import campus_tw as campus
import cloud_run
import deploy_tw as deploy
import extras_tw
import campus_packet_tw as packet


class LibraryBoundary(unittest.TestCase):
    def test_manual_only(self):
        files=deploy.code({},scheduled=False,campus=True)
        workflow=files[".github/workflows/sync.yml"]
        self.assertNotIn("schedule:",workflow)
        self.assertIn("workflow_dispatch:",workflow)
        self.assertIn("github.event.repository.private == true",workflow)
        self.assertNotIn("campus_access_tw.py",workflow)
        self.assertNotIn("core/campus_access_tw.py",files)
        self.assertIn("core/campus_tw.py",files)
        self.assertIn("tesseract-ocr-chi-tra",workflow)
        self.assertIn("core/scan_sources.js",files)
        self.assertIn("core/library_tw.py",files)
        self.assertNotIn("core/extras_tw.py",files)
        with self.assertRaises(deploy.Problem):
            deploy.code({},scheduled=True,campus=True)

    def test_settings_separation(self):
        private={"repo":"private","archive_key":"do-not-display","reader_key":"do-not-display"}
        settings={"campus":private,"cloud":private,"local_reader_key":"do-not-display"}
        self.assertNotIn("do-not-display",str(extras_tw.public(settings)))
        self.assertNotIn("do-not-display",str(extras_tw.options(settings,{})))
        self.assertNotIn("campus",deploy.sync_config(settings,private,[],False))
        with self.assertRaises(deploy.Problem):
            deploy.deploy(None,{},{"email_enabled":True},[],None,campus=True)

    def test_no_mixed_inputs(self):
        with self.assertRaises(Exception):
            packet.open_packet(b"KEDUCLASS1"+b"x"*80,"A"*43+"=",Path.cwd())
        with self.assertRaises(ValueError):
            packet._names(dict(course_id="../escape",lesson="1-1"))
        with self.assertRaises(ValueError):
            packet._names(dict(course_id="1",lesson="1-1",credentials="invalid"))


class SchoolHandoff(unittest.TestCase):
    school="https://teaching.example.edu.tw"
    other="https://exam.example.edu.tw"
    sha="a"*40

    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("socket.getaddrinfo",side_effect=AssertionError("unexpected network")))

    def seal(self,site):
        source=Path(self.enterContext(tempfile.TemporaryDirectory()))
        row=dict(course_id="5",course_name="Test",lesson="1-1",items={"7":{"video":"aBc9_123456"}},
                 attachments={},activities=1,visits=0,started="test")
        if site is not None:
            row["origin"]=site
        (source/"campus.json").write_text(json.dumps(row))
        items=source/"inbox/5"
        items.mkdir(parents=True)
        (items/"7.wav").write_bytes(b"test input, never sent to an audio decoder")
        (items/"7.json").write_bytes(b"{}")
        data,key=packet.seal(source)
        self.assertNotIn(b"example.edu.tw",data)
        db=Mock()
        db._call.side_effect=[data,{"object":{"sha":self.sha}},None]
        return db,dict(sha=self.sha,key=key)

    def test_no_login_or_alias_in_packet(self):
        for origin in (self.school+"/user/courses",self.school+"?ticket=value",
                       self.school.upper(),"http://example.edu.tw",1234):
            with self.subTest(origin=origin),self.assertRaises(ValueError):
                self.seal(origin)

    def test_same_id_different_school_never_merges_or_consumes(self):
        for site,stored in ((self.school,None),(self.school,self.other),(None,self.other)):
            with self.subTest(site=site,stored=stored),tempfile.TemporaryDirectory() as tmp:
                db,job=self.seal(site)
                archive={"data/5/7/info.json":b"{}"}
                if stored:
                    archive["campus-origin.txt"]=stored.encode()
                with self.assertRaises(ValueError):
                    cloud_run.campus_job(db,Path(tmp),archive,job)
                self.assertEqual(db._call.call_count,1)
                self.assertFalse((Path(tmp)/"data").exists())

    def test_legacy_and_new_origin_bound_for_all_renderers(self):
        import campus_media_tw, notes_tw, smart_tw
        for site in (self.school,None):
            with self.subTest(site=site),tempfile.TemporaryDirectory() as tmp:
                db,job=self.seal(site)
                expected=site or campus.LEGACY
                root=Path(tmp)
                archive={"data/5/9/info.json":b"{}"}
                if site:
                    archive["campus-origin.txt"]=site.encode()
                seen=[]
                def record(*args,**kwargs):
                    seen.append(campus.origin())
                def consume(*args,**kwargs):
                    record()
                    return dict(created=1,cached=0,failed=0,activities=1,visits=0,links=1,videos=1,
                                segments=1,pages=0,handouts=0,pending=0,course_name="test")
                def smart(*args,**kwargs):
                    record()
                    return {"failed":0}
                with patch.object(campus_media_tw,"consume",side_effect=consume), \
                     patch.object(notes_tw,"build",side_effect=record), \
                     patch.object(smart_tw,"run",side_effect=smart):
                    result=cloud_run.campus_job(db,root,archive,job)
                self.assertEqual(result["failed"],0)
                self.assertEqual(seen,[expected]*3)
                self.assertEqual(campus.origin(),campus.LEGACY)
                self.assertEqual((root/"campus-origin.txt").read_text(),expected)
                self.assertTrue((root/"data/5/9/info.json").is_file())

    def test_desktop_refuses_other_school_before_capture(self):
        import campus_bridge_tw
        for saved in ({},{"origin":self.other}):
            cfg={"campus":dict(saved,course_id="5",repo="previous")}
            with campus.use(self.school),patch.object(campus_bridge_tw,"capture") as capture:
                with self.assertRaises(deploy.Problem):
                    campus_bridge_tw.sync(None,None,cfg,{"selected":["5"]},"1-1",None)
                capture.assert_not_called()

if __name__=="__main__":
    unittest.main()
