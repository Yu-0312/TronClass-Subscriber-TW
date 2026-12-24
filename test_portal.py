"""Offline TronClass UI fixtures. No user profile, credentials, external traffic or media."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import campus_tw as campus
import portal
import subscriber as s

CID = "234567"
SECTION = "單元 ch7 範例"
VIDEO = "Ab01_-Cd234"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}&tracking=ignored"
CONTENT = f"/course/{CID}/content"


def card(aid, title="7-1 生物多樣性", kind="線上連結", attrs="", extra=""):
    return f"""<div class="learning-activity" id="learning-activity-{aid}">
        <div class="clickable-area"><div class="activity-icon"><i title="{kind}">+</i></div>
        <div class="activity-summary"><div class="activity-header">
        <div class="activity-title"><a class="title" {attrs}>{title}</a></div>
        </div></div></div>{extra}</div>"""


def listing():
    def item(i):
        return (f'<div class="course"><div class="course-title"><div class="course-name">'
                f'<a href="/course/{i}/content">課程 {i}</a></div></div>其他欄位</div>')
    first = "".join(item(i) for i in range(1, 11))
    second = "".join(item(i) for i in range(11, 15))
    return f"""
    <div class="user-courses card"><div class="courses" id="items">{first}</div>
      <div class="course" hidden><div class="course-title"><div class="course-name">
        <a href="/course/77/content">不可見</a></div></div></div>
      <div class="course-title"><div class="course-name">
        <a href="https://invalid.example/course/88/content">外部</a></div></div></div>
    <div class="list-pager"><a id="p1" class="pager-button active">1</a>
        <a id="p2" class="pager-button" onclick="flip()">2</a>
        <a class="pager-button" id="next">下一頁 &gt;</a></div>
    <script>function flip() {{
       p1.classList.remove('active'); p2.classList.add('active'); next.remove();
       setTimeout(()=>{{items.innerHTML={json.dumps(second)}}}, 600);
    }}</script>"""


class PortalFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ctx = self.browser.new_context(offline=True, service_workers="block",
                                            accept_downloads=True)
        self.addCleanup(self.ctx.close)
        self.ctx.route("**/*", self.serve)
        self.page = self.ctx.new_page()
        self.calls, self.cards = [], ""
        self.expired = False
        self.school = "elearn2.fju.edu.tw"
        self.course_page = listing()

    def serve(self, route):
        u = urlsplit(route.request.url)
        self.calls.append((u.netloc, u.path))
        if u.netloc == self.school:
            if self.expired:
                html = '<form class="login-form">登入</form>'
            elif u.path == "/user/courses":
                html = self.course_page
            elif u.path == CONTENT:
                html = f'<div id="module-1"><h2>{SECTION}</h2>{self.cards}</div>'
            elif u.path == f"/course/{CID}/learning-activity/full-screen":
                html = f'<div class="activity-content-bd web-link-box"><div class="operations"><a class="open-link-button" href="{WATCH}">開啟</a></div></div>'
            elif u.path == f"/course/{CID}/learning-activity":
                html = (f'<div class="web-link"><a href="{WATCH}">開啟教材</a></div>'
                        '<div class="comment"><a class="web-link" '
                        'href="https://youtu.be/99999999999">留言</a></div>')
            elif u.path in ("/intro.pdf", "/captions.srt"):
                pdf = u.path.endswith(".pdf")
                return route.fulfill(status=200, headers={
                    "Content-Disposition": "attachment; filename=" + u.path[1:],
                    "Content-Type": "application/pdf" if pdf else "application/octet-stream"
                }, body=b"%PDF-1.5\n%%EOF" if pdf else b"1\n00:00:00,000 --> 00:00:01,000\nSample\n")
            else:
                return route.abort()
        elif u.netloc == "www.youtube.com" and u.path == "/watch":
            html = "<p>fixture only</p>"
        else:
            return route.abort()
        route.fulfill(content_type="text/html; charset=utf-8", body=html)

    def scan(self, visits=False):
        return portal.scan(self.page, self.root, CID, allow_visits=visits)

    def baseline(self):
        self.cards = card("1", attrs=f"""onclick="window.open('{WATCH}') " """)
        rows = self.scan(True)
        self.assertEqual(rows, [["1", SECTION, "線上連結", "7-1 生物多樣性"]])
        self.assertNotIn(("www.youtube.com", "/watch"), self.calls)
        s.sync(self.root, CID, rows, full=True)

    def test_fju_pager_waits_for_cards(self):
        self.page.goto(portal.COURSES_URL)
        self.assertEqual(portal.discover(self.page, timeout=6),
                         [{"id": str(i), "name": f"課程 {i}"} for i in range(1, 15)])
        self.assertEqual(self.calls, [("elearn2.fju.edu.tw", "/user/courses")])

    def test_login_required_and_invalid_course(self):
        self.expired = True
        self.page.goto(portal.COURSES_URL)
        with self.assertRaises(portal.LoginRequired):
            portal.discover(self.page, timeout=2)
        with self.assertRaises(portal.LoginRequired):
            self.scan()
        with self.assertRaises(ValueError):
            portal.scan(self.page, self.root, "../42")
        self.assertFalse((self.root / "cache" / f"{CID}.json").exists())

    def test_no_visits_or_conflicting_sources(self):
        self.baseline()
        self.cards += card("2", attrs=f'href="{WATCH}"')
        self.cards += card("3", extra=(f'<a class="web-link" href="{WATCH}">授課</a>'
                                        '<a class="web-link" href="https://youtu.be/99999999999">乙</a>'))
        self.cards += card("4", attrs=f"""onclick="window.open('{WATCH}')" """)
        rows = self.scan()
        self.assertEqual([len(r) for r in rows], [4, 5, 4, 4])
        self.assertEqual(rows[1][-1], VIDEO)
        self.assertEqual(self.scan(True), rows)
        self.assertNotIn(("www.youtube.com", "/watch"), self.calls)

    def test_new_lectures_once_even_if_commit_interrupted(self):
        self.baseline()
        popup = f"""onclick="window.open('{WATCH}')" """
        self.cards += card("2", attrs=popup)
        self.cards += card("3", "7-3 本週小測驗", attrs=popup)
        self.cards += card("4", "7-4 PPT", attrs=popup)
        self.cards += card("5", "7-5 教學影片", attrs=f"""onclick="location.href='{WATCH}'" """)
        self.cards += card("6", "7-6 課堂錄影", attrs=f"""onclick="location.href='/course/{CID}/learning-activity#/6'" """)
        self.cards += card("7", "調查表", attrs=popup)
        self.cards += card("8", "7-8 教學影片", attrs='href="https://invalid.example/"')
        self.cards += card("9", "7-9 課程影片", kind="測驗", attrs=popup)
        rows = self.scan(True)
        self.assertEqual([r[0] for r in rows if len(r) == 5], ["2", "5", "6"])
        self.assertTrue(all(r[4] == VIDEO for r in rows if len(r) == 5))
        self.assertEqual(self.scan(True), rows)
        self.assertEqual(self.calls.count(("www.youtube.com", "/watch")), 2)
        self.assertEqual(len(self.ctx.pages), 1)
        state = (self.root / "cache" / f"portal-{CID}.json").read_text()
        self.assertNotIn("tracking", state)
        self.assertNotIn("invalid.example", state)
        self.assertEqual(set(json.loads(state)["visits"]), {"2", "5", "6"})

    def test_full_screen_with_blank_tab_and_icon_download(self):
        self.baseline()
        self.cards+=card("66","7-2 課堂錄影",attrs=f"""onclick="window.open('about:blank');location.href='/course/{CID}/learning-activity/full-screen#/66'" """)
        self.cards+=card("77","Ch7 PDF","參考檔案",extra='<div class="attachment-operations"><a href="/intro.pdf" tipsy-literal="下載"><span>↓</span></a></div>')
        rows=self.scan(True)
        self.assertEqual(rows[1][-1],VIDEO)
        self.assertTrue((self.root/"inbox"/CID/"77.pdf").is_file())
        self.assertEqual(len(self.ctx.pages),1)

    def test_only_explicit_downloads(self):
        def attach(href, label="下載"):
            return f'<div class="attachment-operations"><a href="{href}">{label}</a></div>'
        self.cards = card("1", "Ch7 PDF", "參考檔案", extra=attach("/intro.pdf"))
        self.cards += card("2", "字幕", "參考檔案", extra=attach("/captions.srt"))
        self.cards += card("3", "Ch2 PDF", "參考檔案", extra=attach("/intro.pdf", "預覽"))
        self.cards += card("4", "Ch4 PDF", "參考檔案", extra=attach("https://invalid.example/intro.pdf"))
        self.cards += card("5", "Ch5 PDF", "參考檔案", extra=(
            '<div class="completeness" title="未完成，完成指標：訪問"></div>' + attach("/intro.pdf")))
        self.scan()
        self.scan()
        inbox = self.root / "inbox" / CID
        self.assertEqual(sorted(i.name for i in inbox.iterdir()), ["1.pdf", "2.srt"])
        self.assertEqual((inbox / "1.pdf").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.calls.count(("elearn2.fju.edu.tw", "/intro.pdf")), 1)
        self.assertNotIn(("invalid.example", "/intro.pdf"), self.calls)
        receipt = s.load(self.root / "cache" / f"receipt-{CID}-2.srt.json")
        self.assertEqual(receipt["key"], s.source_key(inbox / "2.srt"))


    def test_table_layout_uses_only_visible_titles_from_selected_school(self):
        self.school = "courses.example.edu.tw"
        self.course_page = f"""
        <main class="user-courses">
          <table class="course-list"><tbody id="items"><tr>
            <td><a class="course-title" href="/course/42">  Course A  </a></td>
            <td><a href="/course/12/content">Teacher</a></td>
          </tr></tbody></table>
          <div class="course-card"><a class="course-name" href="/course/43/content/">Course B</a></div>
          <div class="course-card" hidden><a class="course-name" href="/course/45">hidden</a></div>
          <div class="sidebar"><div class="course-card"><a class="course-name" href="/course/99">other</a></div></div>
          <div class="course-card"><a class="course-name" href="{campus.LEGACY}/course/7/content">other school</a></div>
          <div class="course-card"><a class="course-name" href="https://user@{self.school}/course/8">credential</a></div>
          <ul class="pagination">
            <li class="active"><span id="active">1</span></li>
            <li><button onclick="advance(this)">Next ›</button></li>
          </ul>
        </main>
        <script>
          function advance(button) {{
            button.disabled = true;
            document.querySelector('#active').textContent = '2';
            document.querySelector('#items').innerHTML =
              '<tr><td class="course-name"><a href="/course/44/content">Course C</a></td></tr>';
          }}
        </script>"""
        with campus.use(self.school):
            self.page.goto(portal.COURSES_URL)
            self.assertEqual(portal.discover(self.page, timeout=6), [
                {"id": "42", "name": "Course A"}, {"id": "43", "name": "Course B"},
                {"id": "44", "name": "Course C"}])
        with self.assertRaises(RuntimeError):
            portal.discover(self.page, timeout=2)
        self.assertEqual(self.calls, [(self.school, "/user/courses")])

    def test_foreign_pager_is_rejected_before_navigation(self):
        self.school = "courses.example.edu.tw"
        self.course_page = listing().replace('id="p2"', f'id="p2" href="{campus.LEGACY}/user/courses"')
        with campus.use(self.school):
            self.page.goto(portal.COURSES_URL)
            with self.assertRaisesRegex(RuntimeError, "分頁"):
                portal.discover(self.page, timeout=3)
        self.assertEqual(self.calls, [(self.school, "/user/courses")])

    def test_selected_school_cannot_download_legacy_attachments(self):
        self.school = "courses.example.edu.tw"
        def attachment(aid, url):
            control = f'<div class="attachment-operations"><a href="{url}">Download file</a></div>'
            return card(aid, "Lecture PDF", "參考檔案", extra=control)
        self.cards = attachment("1", "/intro.pdf")
        self.cards += attachment("2", campus.LEGACY + "/intro.pdf")
        self.cards += attachment("3", "https://mediaelearn2.fju.edu.tw/intro.pdf")
        self.cards += attachment("4", f"https://{self.school}.elsewhere.example/intro.pdf")
        with campus.use(self.school):
            self.scan()
            receipt = s.load(self.root / "cache" / f"receipt-{CID}-1.pdf.json")
            self.assertEqual(receipt["url"], f"{campus.origin()}/course/{CID}/learning-activity#/1")
        self.assertEqual(self.calls, [(self.school, CONTENT), (self.school, "/intro.pdf")])
        self.assertEqual([p.name for p in (self.root / "inbox" / CID).iterdir()], ["1.pdf"])


if __name__ == "__main__":
    unittest.main()

