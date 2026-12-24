"""Offline SSO, discovery and scheduled slides using a disposable Chrome profile."""
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import service
from test_deck_flow import DECK
from test_portal import card, listing
from test_powerpoint import write_pptx


class CampusRoundTrip(unittest.TestCase):
    def test_sso_then_scheduled_deck_after_restart(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        slides = base / "lesson.pptx"
        write_pptx(slides, DECK)
        calls = []
        school = "https://teaching.example.edu.tw"
        sso = "https://sso.example.edu.tw"
        scheduler = Mock()

        def route(request):
            u = urlsplit(request.request.url)
            origin = u.scheme + "://" + u.netloc
            calls.append((origin, u.path))
            if origin == sso and u.path == "/user/courses":
                # A lookalike course list on the sign-in domain must not be imported.
                html = listing().replace("課程", "SSO decoy")
                html += f'<script>setTimeout(()=>location.replace("{school}/user/dashboard"),800)</script>'
            elif origin != school:
                return request.abort()
            elif u.path == "/user/dashboard":
                html = '<a href="/user/courses">我的課程</a>'
            elif u.path == "/user/courses":
                if calls.count((origin, u.path)) == 1:
                    html = ('<form class="login-form"><input type="password"></form>'
                            f'<script>setTimeout(()=>location.replace("{sso}/user/courses"),200)</script>')
                else:
                    html = listing()
            elif u.path == "/course/1/content":
                links = '<div class="attachment-operations"><a href="/lesson.pptx">下載檔案</a></div>'
                lesson = card("51", "記憶的三個階段", "參考檔案", extra=links)
                html = f'<div id="module-5"><h2>第七章</h2>{lesson}</div>'
            elif u.path == "/lesson.pptx":
                return request.fulfill(headers={
                    "Content-Disposition": "attachment; filename=lesson.pptx",
                    "Content-Type": "application/vnd.openxmlformats-officedocument.presentationml.presentation"
                }, body=slides.read_bytes())
            else:
                return request.abort()
            request.fulfill(content_type="text/html; charset=utf-8", body=html)

        @contextmanager
        def fresh(root, interactive):
            with service.browser(root, False) as page:
                page.context.set_offline(True)
                page.context.route("**/*", route)
                yield page

        app = service.Service(base, scheduler, fresh)
        app.execute(dict(action="login", campus=school + "/user/courses#/?pageIndex=2"))
        app.worker.join(35)
        if app.worker.is_alive():
            app.cancel.set()
            app.worker.join(10)
            self.fail("SSO login timed out")
        state = app.state()
        self.assertFalse(state["error"], state["error"])
        self.assertEqual(state["campus"], school)
        self.assertEqual(state["courses"], [{"id": str(i), "name": f"課程 {i}"} for i in range(1, 15)])
        self.assertFalse(state["enabled"])
        self.assertEqual(state["selected"], [])
        self.assertIn((sso, "/user/courses"), calls)
        self.assertIn((school, "/user/dashboard"), calls)
        scheduler.apply.assert_not_called()
        app.execute(dict(action="save", selected=["1"], visits=False, time="19:30",
                         enabled=True, frequency="weekly", weekdays=[2]))
        scheduler.apply.assert_called_once()
        for repeat in (False, True):
            worker = service.Service(base, scheduler, fresh)
            worker.run("scheduled")
            state = worker.state()
            self.assertFalse(state["error"], state["error"])
            self.assertEqual(state["campus"], school)
            self.assertEqual(worker.root, app.root)
            self.assertEqual(state["weekdays"], [2])
            self.assertEqual(state["cached" if repeat else "created"], 1)
            self.assertTrue(state["has_notes"])
            self.assertEqual(calls.count((school, "/lesson.pptx")), 1)
            folder = worker.root / "data/1/handouts"
            note, = folder.glob("slides-51-*.md")
            self.assertIn("提取是指", note.read_text(encoding="utf-8"))
            doc = service.read(folder / "slides-51.json")
            source = school + "/course/1/learning-activity#/51"
            self.assertEqual(doc["url"], source)
            self.assertIn(f"[開啟課程講義]({source})", note.read_text(encoding="utf-8"))
            self.assertIn(source, (worker.root / "index.html").read_text(encoding="utf-8"))
        self.assertEqual({origin for origin, path in calls}, {school, sso})
        self.assertEqual([p for _, p in calls if p.startswith("/course/")], ["/course/1/content"] * 2)


if __name__ == "__main__":
    unittest.main()
