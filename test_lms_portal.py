"""In-memory campus simulations, using isolated browser contexts with no network."""
import sys
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import campus_tw as campus
import lms_portal as lms
import portal

MOODLE = "https://elearn.nthu.edu.tw"
CANVAS = "https://cool.ntu.edu.tw"
EECLASS = "https://eeclass.nthu.edu.tw"


class LMSBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.ctx = self.browser.new_context(offline=True,service_workers="block")
        self.addCleanup(self.ctx.close)
        self.pages = {}
        self.school = None
        self.visits = []
        self.ctx.route("**/*", self.serve)
        self.page = self.ctx.new_page()

    def serve(self, route):
        request = route.request
        if request.method != "GET" or not campus.matches(request.url, _origin=self.school):
            self.visits.append("unexpected")
            return route.abort()
        key = request.url.removeprefix(self.school)
        self.visits.append(key)
        entry = self.pages.get(key,(404,""))
        code, text = entry if isinstance(entry,tuple) else (200,entry)
        return route.fulfill(status=code,content_type="text/html; charset=utf-8",body=text)

    def listing(self, path, html):
        self.school = campus.origin()
        self.pages[path] = html
        self.page.goto(campus.origin()+path)
        return lms.discover(self.page, timeout=4)

    def test_moodle4_paginated_course_cards(self):
        with campus.use(MOODLE):
            records = self.listing("/my/courses.php","""
                <section class=block_myoverview><div class=course-card>
                <a class=coursename id=title href="/course/view.php?id=42&sesskey=test">微積分</a>
                <a class=coursename hidden href="/course/view.php?id=92">不可見</a>
                <a class=coursename href="https://not-this-campus.example/course/view.php?id=43">外站</a>
                <a class=coursename href="/course/view.php?id=11&id=10">不明</a>
                <p class=summary><a href="/course/view.php?id=9">其他課</a></p></div>
                <button data-control=next onclick="this.disabled=true;
                setTimeout(()=>{document.querySelector('#title').href='/course/view.php?id=48';
                document.querySelector('#title').innerText='經濟學'},700)">下一頁</button></section>""")
            self.assertEqual(records,[dict(id="42",name="微積分"),dict(id="48",name="經濟學")])
            self.assertEqual(self.visits,["/my/courses.php"])

    def test_moodle3_legacy_course_list(self):
        with campus.use("https://moodle.ncku.edu.tw"):
            self.assertEqual(self.listing("/my/", """
                <section class=block_course_overview><div class=coursebox>
                <h2><a href="/course/view.php?id=42">英文</a></h2></div></section>"""),
                [dict(id="42", name="英文")])

    def test_moodle_materials_no_quizzes_or_cross_site(self):
        with campus.use("https://e3p.nycu.edu.tw"):
            self.school = campus.origin()
            self.pages["/course/view.php?id=42"] = """
                <div class=course-content><section class="section main">
                  <h3 class=sectionname>第七週</h3>
                  <li class="activity modtype_resource"><div class=activityname>
                  <a href="/mod/resource/view.php?id=7"><span class=instancename>第七章.pdf</span></a></div></li>
                  <li class="activity modtype_url"><a href="/mod/url/view.php?id=9&access_token=private">影片連結</a></li>
                  <li class="activity modtype_url"><a href="https://youtu.be/Ab01_-Cd234?t=20">授課影片</a></li>
                  <li class="activity modtype_quiz"><a href="/mod/quiz/view.php?id=90">考試</a></li>
                  <li class="activity modtype_assign"><a href="/mod/resource/view.php?id=22">附件</a></li>
                  <li class=activity><a href="/mod/resource/view.php?id=99&token=private">第一章</a></li>
                  <li class=activity><a href="/mod/resource/view.php?id=33&id=9">錯誤</a></li>
                  <li class=activity><a href="/mod/resource/view.php?id=34" hidden>未開放</a></li>
                  <li class=activity><a href="https://off-campus.example/mod/resource/view.php?id=43">外站</a></li>
                  <li class=activity><div class=comment><a href="https://youtu.be/99999999999">討論</a></div></li>
                </section></div>"""
            data = lms.materials(self.page, "42")
            self.assertEqual(len(data),4)
            self.assertEqual(data[0],dict(key="resource:7",module="第七週",kind="參考檔案",title="第七章.pdf",
                             url=campus.origin()+"/mod/resource/view.php?id=7",
                             download=campus.origin()+"/mod/resource/view.php?id=7"))
            self.assertEqual(data[1]["kind"],"線上連結")
            self.assertEqual(data[2]["video"],"Ab01_-Cd234")
            self.assertNotIn("download",data[3])
            self.assertNotIn("private",str(data))
            self.assertEqual(self.visits,["/course/view.php?id=42"])

    def test_canvas_active_courses_and_files(self):
        with campus.use(CANVAS):
            self.assertEqual(self.listing("/courses","""
              <table id=my_courses_table><tr><td><a href="/courses/42">微積分</a></td></tr></table>
              <table class=course-list-table id=past_enrollments_table><tr><td><a href="/courses/43">舊課</a></td></tr></table>
              <aside><a href="/courses/52">推薦</a></aside>"""), [dict(id="42",name="微積分")])
            self.school = campus.origin()
            self.pages["/courses/42/modules"] = """
                <a class=files href="/courses/42/files">檔案</a>
                <div id=context_modules><div class=context_module>
                <div class=ig-header-title>微積分導論</div>
                <div class="context_module_item Attachment"><a class=ig-title
                  href="/courses/42/files/7/download?download_frd=1">第一章.pdf</a></div>
                <div class="context_module_item Assignment"><a href="/courses/42/modules/items/70">繳交</a></div>
                <div class="context_module_item Quiz"><a href="/courses/42/modules/items/71">第二章</a></div>
                <div class=context_module_item><a href="/courses/42/modules/items/78">補充教材</a></div>
                <div class=context_module_item><a href="/courses/44/files/22/download">跨課程</a></div>
                </div></div>"""
            self.pages["/courses/42/files"] = """
                <div class=ef-item-row><a href="?preview=7">複本</a></div>
                <div class=ef-item-row><a href="/courses/42/files/8/download">第二章.pptx</a></div>
                <div class=ef-item-row><a href="/courses/42/files/9/download?verifier=private">第三章.pdf</a></div>"""
            data = lms.materials(self.page, "42")
            self.assertEqual([i["key"] for i in data],["file:7","module:78","file:8","file:9"])
            self.assertEqual(data[0]["download"],CANVAS+"/courses/42/files/7/download?download_frd=1")
            self.assertEqual(data[0]["module"],"微積分導論")
            self.assertNotIn("download",data[3])
            self.assertNotIn("private",str(data))
            self.assertEqual(self.visits,["/courses","/courses/42/modules","/courses/42/files"])

    def test_canvas_files_only(self):
        with campus.use(CANVAS):
            self.school = campus.origin()
            self.pages["/courses/42/modules"] = (403,"")
            self.pages["/courses/42/files"] = '<div class="ef-item-row"><a href="/courses/42/files/13/download">筆記.pdf</a></div>'
            self.assertEqual(lms.materials(self.page,"42")[0]["key"],"file:13")

    def test_eeclass_personal_dashboard_and_course(self):
        with campus.use(EECLASS):
            self.assertEqual(self.listing("/dashboard","""
              <div class=course-list><a href="/course/42">統計</a>
              <a href="/course/info/43">公開課程</a>
              <a href="/course/42/quiz">考試</a></div>"""), [dict(id="42",name="統計")])
            self.pages["/course/42"] = """
              <table class=material-list>
              <tr><td><a href="/media/7">章節錄影</a></td></tr>
              <tr><td><a href="/file/download/8" download="推論.pptx">下載</a></td></tr>
              <tr><td><a href="/media/21">線上作業</a></td></tr>
              <tr><td><a href="/exam/43">期末</a></td></tr>
              <tr><td><a href="/file/download/9?token=secret">課綱.pdf</a></td></tr>
              <tr><td><a href="/dashboard/logout" download>登出</a></td></tr>
              </table>"""
            data = lms.materials(self.page,"42")
            self.assertEqual([r["key"] for r in data],["media:7","file:8","file:9"])
            self.assertEqual(data[0]["kind"],"影音教材")
            self.assertNotIn("download",data[0])
            self.assertEqual(data[1]["download"],EECLASS+"/file/download/8")
            self.assertEqual(data[1]["title"],"推論.pptx")
            self.assertNotIn("download",data[2])
            self.assertNotIn("token",str(data))
            self.assertEqual(self.visits,["/dashboard","/course/42"])

    def test_invalid_page_or_login_expired(self):
        with campus.use("https://moodle45.nccu.edu.tw"):
            with self.assertRaises(lms.LoginRequired):
                self.listing("/my/courses.php",'<form><input type=password></form>')
            with self.assertRaises(RuntimeError):
                self.listing("/course/index.php",'<div class=coursebox><h2><a href="/course/view.php?id=3">公開課程</a></h2></div>')
            self.school = campus.origin()
            self.pages["/course/view.php?id=42"] = '<a class=btn-login href="/login/">登入</a>'
            with self.assertRaises(lms.LoginRequired):
                lms.materials(self.page,"42")
            with self.assertRaises(ValueError):
                lms.materials(self.page,"42?token=X")
            self.assertEqual(len(self.visits),3)

    def test_guard_does_not_click_external_pagination(self):
        with campus.use(MOODLE):
            with self.assertRaises(RuntimeError):
                self.listing("/my/courses.php", """
                <div class=block_myoverview>
                <div class=course-card><a href="/course/view.php?id=42">課程</a></div>
                <a data-control=next href="https://not-this-campus.example/">下一頁</a></div>""")
            self.assertEqual(self.visits,["/my/courses.php"])

    def test_moodle_full_accessible_name(self):
        with campus.use(MOODLE):
            records = self.listing("/my/courses.php","""
                <div class=block_myoverview><div class="card course-card">
                <a tabindex=-1 href="/course/view.php?id=42">課程縮圖</a>
                <a class="aalink coursename" href="/course/view.php?id=42">
                  <span class=sr-only>課程名稱</span>
                  <span class=multiline title="微積分與演習"><span class=sr-only>微積分與演習</span>
                  <span aria-hidden=true>微積分…</span></span>
                </a></div></div>""")
            self.assertEqual(records, [dict(id="42",name="微積分與演習")])

    def test_incomplete_page_rejected(self):
        with campus.use(MOODLE):
            with self.assertRaisesRegex(RuntimeError,"第一頁"):
                self.listing("/my/courses.php","""
                  <div class=block_myoverview><div class=course-card>
                  <a class=coursename href="/course/view.php?id=42">統計</a></div>
                  <ul data-region="paging-bar"><li class="page-item active">2</li></ul></div>""")

    def test_dynamic_canvas_rows(self):
        with campus.use(CANVAS):
            self.school = campus.origin()
            self.pages["/courses/42/modules"] = """
              <div id=context_modules><a href="#settings">設定</a></div>
              <script>setTimeout(()=>{
                document.querySelector('#context_modules').innerHTML +=
                '<div class="context_module_item attachment"><a class="ig-title" href="/courses/42/files/7/download">第一章.pdf</a></div>';
              },900)</script>"""
            self.assertEqual(lms.materials(self.page, "42")[0]["key"],"file:7")
            self.assertEqual(self.visits,["/courses/42/modules"])

    def test_no_lookalike_endpoints(self):
        with campus.use(MOODLE):
            for path in ["/mod/resource/viewXphp?id=3","/mod/quiz/view.php?id=4",
                         "/mod/resource/view.php?id=42&id=50","/mod/resource/delete.php?id=42"]:
                raw = [campus.origin()+path,"投影片","課程","modtype_resource",True]
                self.assertIsNone(lms._entry("moodle","42",raw))
            direct = [campus.origin()+"/mod/resource/view.php?id=3&redirect=1","教材","章節","",False]
            self.assertEqual(lms._entry("moodle","42",direct)["download"],direct[0])


if __name__=="__main__":
    unittest.main()
