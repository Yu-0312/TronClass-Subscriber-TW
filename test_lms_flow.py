"""Offline full-stack tests using new Chrome profiles, six synthetic school portals,
a browser attachment event and real PowerPoint ingestion. No student account or network.
"""
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import campus_tw as campus
import lms_sync
import service
import smart_tw
import subscriber
import portal
import notes_tw
import login_alert_tw
from test_deck_flow import DECK
from test_powerpoint import write_pptx

SCHOOLS = [s for s in campus.schools() if s["kind"] != "tronclass"]


def site_fixture(site):
    with campus.use(site["origin"]):
        index = urlsplit(campus.courses_url()).path
        course = urlsplit(campus.course_url("42")).path
    kind = site["kind"]
    if kind == "moodle":
        listing = '<div class="block_myoverview"><div class="course-card"><a class="coursename" href="/course/view.php?id=42">記憶心理學</a></div></div>'
        content = '<ul class="course-content"><li class="activity modtype_resource"><div class="activityname"><a href="/mod/resource/view.php?id=7"><span class="instancename">編碼與提取.pptx</span></a></div></li></ul>'
        download = "/mod/resource/view.php"
    elif kind == "canvas":
        listing = '<table id="my_courses_table"><tr><td><a href="/courses/42">記憶心理學</a></td></tr></table>'
        course += "/modules"
        content = '<div id="context_modules"><div class="context_module"><div class="context_module_item attachment"><a class="ig-title" href="/courses/42/files/7/download?download_frd=1">編碼與提取.pptx</a></div></div></div>'
        download = "/courses/42/files/7/download"
    else:
        listing = '<div class="course-list"><a href="/course/42">記憶心理學</a></div>'
        content = '<table class="material-list"><tr><td><a href="/file/download/7" download>編碼與提取.pptx</a></td></tr></table>'
        download = "/file/download/7"
    return index, course, listing, content, download


class Delivery:
    def __init__(self, root, site):
        self.origin = site["origin"]
        self.index, self.course, self.listing, self.content, self.download = site_fixture(site)
        self.visits = []
        self.expire = False
        self.guest = False
        self.slides = root/"lecture.pptx"
        write_pptx(self.slides, DECK)

    def route(self, r):
        u = urlsplit(r.request.url)
        self.visits.append((u.hostname, u.path))
        if u.scheme+"://"+u.netloc != self.origin:
            return r.abort()
        if u.path == self.index:
            if self.expire:
                html = '<a class="btn-login" href="/login/index.php">登入</a>'+self.listing
            elif self.guest:
                self.guest = False
                html = '<form class="loginform"><input type=password></form><script>setTimeout(()=>location.reload(),500)</script>'
            else:
                html = self.listing
        elif u.path == self.course:
            html = self.content
        elif u.path == self.download:
            return r.fulfill(headers={"Content-Disposition":"attachment; filename=lecture.pptx",
                  "Content-Type":"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
                  body=self.slides.read_bytes())
        else:
            return r.abort()
        r.fulfill(content_type="text/html; charset=utf-8", body=html)

    @contextmanager
    def connect(self,root,interactive):
        with service.browser(root, False) as page:
            page.context.set_offline(True)
            page.context.route("**/*", self.route)
            yield page


class Schools(unittest.TestCase):
    def test_six_paths(self):
        self.assertEqual(len(SCHOOLS), 6)
        for site in SCHOOLS:
            with self.subTest(site=site["origin"]),tempfile.TemporaryDirectory() as path:
                base = Path(path)
                fixture = Delivery(base,site)
                fixture.guest = True
                sch = Mock()
                app = service.Service(base, sch, fixture.connect)
                app.execute(dict(action="login", campus=site["origin"]))
                app.worker.join(30)
                if app.worker.is_alive():
                    app.cancel.set()
                    app.worker.join(5)
                    self.fail("course discovery timeout")
                self.assertFalse(app.state()["error"],app.state()["error"])
                self.assertEqual(app.state()["courses"],[dict(id="42",name="記憶心理學")])
                self.assertFalse(app.state()["selected"])
                app.execute(dict(action="save",selected=["42"],visits=False,enabled=True,
                                 time="19:30",weekdays=[1,3,5],frequency="weekly"))
                for repeat in (False,True):
                    worker=service.Service(base, sch, fixture.connect)
                    worker.run("scheduled")
                    state = worker.state()
                    self.assertFalse(state["error"],(state["error"],fixture.visits))
                    self.assertEqual(state["cached" if repeat else "created"],1,fixture.visits)
                    self.assertEqual(state["campus"],site["origin"])
                    self.assertEqual(state["weekdays"],[1,3,5])
                    self.assertTrue(state["has_notes"])
                self.assertEqual(sum(path==fixture.download for _,path in fixture.visits),1)
                folder=worker.root/"data/42/handouts"
                note,=folder.glob("slides-*.md")
                text=note.read_text(encoding="utf-8")
                self.assertIn("提取是指",text)
                self.assertNotIn("/learning-activity",text)
                with campus.use(site["origin"]):
                    self.assertIn(campus.course_url("42"),text)
                    self.assertEqual(len(list(smart_tw._sources(worker.root,["42"],{}))),1)
                    self.assertIn(site["platform"], login_alert_tw.preview()["subject"])
                self.assertFalse((worker.root/"private.enc").exists())
                fixture.expire=True
                worker.run("scheduled")
                self.assertFalse(worker.prefs()["logged_in"])
                self.assertEqual(worker.prefs()["selected"],["42"])
                self.assertEqual(note.read_text(encoding="utf-8"),text)

    def test_source_and_action_boundaries(self):
        for site in SCHOOLS:
            with self.subTest(site=site["origin"]),campus.use(site["origin"]):
                url = campus.course_url("42")
                self.assertTrue(campus.course_source(url,"42"))
                self.assertFalse(campus.course_source(url,"41"))
                for bad in (url+"?access_token=sensitive", url+"&token=abc",
                            campus.origin()+"/mod/quiz/view.php?id=123",
                            campus.origin()+"/mod/resource/view.php?id=7&sesskey=test",
                            "https://other.example.com/files/4/download", campus.origin()+"/courses/40/files/12/download",
                            campus.origin()+"/file/download/1?access=secret"):
                    self.assertFalse(lms_sync._resource(bad, "42"))
                    self.assertFalse(notes_tw._url(bad))
                self.assertFalse(campus.matches("https://wrong.example.org"))
                self.assertEqual(lms_sync._aid("42","file:2"),lms_sync._aid("42","file:2"))
                self.assertNotEqual(lms_sync._aid("42","file:2"),lms_sync._aid("42","media:2"))

    def test_incomplete_course_keeps_catalog(self):
        with tempfile.TemporaryDirectory() as path, campus.use(SCHOOLS[0]["origin"]):
            root = Path(path)
            subscriber.sync(root, "42", [["1","Week","參考檔案","Chapter"]], full=True)
            original = subscriber.catalog_file(root,"42").read_bytes()
            with patch.object(lms_sync.lms_portal,"materials",return_value=[]):
                with self.assertRaises(service.Problem):
                    portal.scan(None,root,"42")
            with patch.object(lms_sync.lms_portal, "materials", side_effect=RuntimeError("unavailable")):
                with self.assertRaisesRegex(service.Problem, "教材"):
                    portal.scan(None,root,"42")
            with patch.object(lms_sync.lms_portal, "materials", side_effect=portal.LoginRequired()):
                with self.assertRaises(portal.LoginRequired):
                    portal.scan(None,root,"42")
            self.assertEqual(original,subscriber.catalog_file(root,"42").read_bytes())


if __name__=="__main__":
    unittest.main()
