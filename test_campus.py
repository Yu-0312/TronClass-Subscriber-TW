"""Campus boundaries and migration. No browser, keychain, network or OS tasks."""
from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent/"core"))
import campus_tw as campus
import collector
import notes_tw
import service

A = "https://classes.alpha.edu.tw"
B = "https://courses.beta.edu.tw"


class Addresses(unittest.TestCase):
    def test_only_remember_origin(self):
        for value in [A, A[8:], " " + A.upper() + ":443/user/courses#/?pageIndex=1 ",
                      A + "/course/51/content?src=discard#details"]:
            self.assertEqual(campus.normalize(value), A)
        for value in [None, {}, "", "http://school.edu.tw", "javascript:confirm(1)",
                      "https://person@learn.edu.tw", "learn.edu.tw:8080",
                      "https://school.edu.tw:bad", "https://foo..edu.tw",
                      "127.0.0.1", "[::1]", "localhost", "sub.localhost", "10.0.0.1",
                      A+"/cas/login", A+"/callback?code=private", A+"/?ticket=secret",
                      A+"\\@another.edu.tw", "//test.edu.tw", A+"\n.invalid"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                campus.normalize(value)

    def test_links_and_attachments(self):
        item="/course/123/learning-activity#/42"
        with campus.use(A):
            self.assertTrue(campus.matches(A+item))
            self.assertEqual(campus.activity_match(A+item).groups(), ("123","42"))
            self.assertEqual(notes_tw._url(A+"/course/123/content?key=remove"),A+"/course/123/content")
            self.assertTrue(collector.explicit_download(A+"/x","下載"))
            self.assertTrue(collector.explicit_download("/x","下載"))
            for base in (B,campus.LEGACY,"https://mediaelearn2.fju.edu.tw",A+".elsewhere.tw",
                         A+":8443","https://user@"+A[8:],"http://"+A[8:]):
                self.assertFalse(campus.matches(base+item))
                self.assertIsNone(campus.activity_match(base+item))
                self.assertFalse(notes_tw._url(base+item))
                self.assertFalse(collector.explicit_download(base+"/x","下載",True))
            with campus.use(B):
                self.assertEqual(campus.courses_url(),B+"/user/courses#/?pageIndex=1")
            self.assertEqual(campus.origin(), A)
        self.assertEqual(campus.origin(), campus.LEGACY)
        self.assertTrue(campus.download_allowed("https://mediaelearn2.fju.edu.tw/x"))


class Profiles(unittest.TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.scheduler=Mock()
        self.seen=[]
        self.connect=Mock(side_effect=lambda root,_:nullcontext(root))
        def listing(root,*args):
            self.seen.append((root,campus.origin()))
            return [dict(id="51",name="Course at "+campus.origin())]
        self.enterContext(patch.object(service,"courses_page",side_effect=listing))
        self.scan=self.enterContext(patch("portal.scan",return_value=[["12","Unit","參考檔案","Slides"]]))
        self.process=self.enterContext(patch("engine.process",side_effect=lambda *a:
            dict(created=1,cached=0,pending=0,failed=0,errors=[])))
        self.app=self.reopen()

    def reopen(self):
        return service.Service(self.base,self.scheduler,self.connect)

    def login(self,site):
        self.app.execute(dict(action="login",campus=site,expected_campus=self.app.state()["campus"]))
        self.app.worker.join(8)
        self.assertFalse(self.app.worker.is_alive())
        state=self.app.state()
        self.assertTrue(state["logged_in"],state.get("error"))
        self.assertEqual(state["campus"],campus.normalize(site))
        self.assertEqual(state["courses"][0]["name"],"Course at "+state["campus"])
        self.assertFalse(state["error"])
        return self.app.root

    def test_invalid_or_missing_campus_does_not_start_browser(self):
        self.assertEqual(self.app.state()["campus"],"")
        for args in ({},{"campus":"http://school.edu.tw"},{"campus":A+"/sso/login"}):
            with self.assertRaises(service.Problem):
                self.app.execute(dict(action="login",**args))
        self.connect.assert_not_called()
        self.assertFalse(self.app.picker.exists())

    def test_restart_switch_and_same_id(self):
        root=self.login(A+"/user/courses?src=discard#/?pageIndex=1")
        self.assertEqual(service.read(self.app.picker),{"origin":A})
        self.assertNotEqual(root,self.base)
        (root/"index.html").write_text("private notes")
        (root/"profile").mkdir()
        settings=dict(action="save",selected=["51"],enabled=True,visits=False,
                      frequency="weekly",weekdays=[2,6],time="10:05")
        self.app.execute(settings)
        with self.assertRaises(service.Problem):
            self.app.execute(dict(action="login",campus=B))
        fresh=self.reopen()
        fresh.run("scheduled")
        self.assertEqual(self.seen,[(root,A),(root,A)])
        self.scan.assert_called_once_with(root,root,"51",allow_visits=False)
        self.assertEqual(self.process.call_args.args[0],root)
        self.app.execute(dict(action="pause"))
        other=self.login(B)
        self.assertNotEqual(root,other)
        self.assertFalse(self.app.state()["has_notes"])
        self.assertFalse((other/"profile").exists())
        self.assertEqual(self.app.prefs()["selected"],[])
        self.assertEqual(self.app.prefs()["time"],"20:00")
        with self.assertRaises(service.Problem):
            self.app.execute(dict(settings,expected_campus=A))
        with self.assertRaises(service.Problem):
            fresh.execute(settings)
        self.reopen().run("scheduled")
        self.assertEqual(len(self.seen),3)
        self.assertEqual(root,self.login(A))
        self.assertTrue(self.app.state()["has_notes"])
        self.assertEqual((root/"index.html").read_text(),"private notes")
        self.assertEqual(self.app.prefs()["selected"],["51"])
        self.assertFalse(self.app.prefs()["enabled"])
        self.assertEqual(self.app.prefs()["weekdays"],[2,6])
        self.assertEqual(self.seen[-2:],[(other,B),(root,A)])

    def test_legacy_profile_and_guarded_state(self):
        service.store(self.base/"preferences.json",dict(service.DEFAULT,logged_in=True,time="06:45"))
        self.app=self.reopen()
        self.assertEqual(self.app.state()["campus"],campus.LEGACY)
        self.assertEqual(self.app.root,self.base)
        self.login(A)
        self.assertEqual(self.login(campus.LEGACY),self.base)
        self.assertEqual(self.app.prefs()["time"],"06:45")
        service.store(self.app.picker,{"origin":"http://wrong.example"})
        with self.assertRaises(service.Problem):
            self.reopen()


if __name__=="__main__":
    unittest.main()
