"""Fresh dedicated Chrome, synthetic login trip + saved course chooser + second launch.
No connection to a school or use of the normal profile."""
import os,sys,tempfile,unittest,threading,contextlib
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import service,portal
from test_portal import listing
from desktop import make_server
from playwright.sync_api import sync_playwright

class CourseRoundtrip(unittest.TestCase):
    def test_login_in_browser_then_find_all_pages_and_reload(self):
        with tempfile.TemporaryDirectory() as d:
            count=[]
            root=Path(d)
            def fixture(r):
                u=urlsplit(r.request.url)
                if u.hostname!="elearn2.fju.edu.tw" or u.path!="/user/courses":return r.abort()
                count.append(1)
                if len(count)==1:
                    content='<form class="login-form"><input type="password"></form><script>history.replaceState({},"","/cas/login");setTimeout(()=>location.href="/user/courses#/?pageIndex=1",350)</script>'
                else: content=listing()
                r.fulfill(content_type="text/html; charset=utf-8",body=content)
            @contextlib.contextmanager
            def fresh(root,interactive):
                with service.browser(root,False) as page:
                    page.context.route('**/*',fixture)
                    yield page
            app=service.Service(root,connect=fresh)
            with self.serve(app) as url:
                with sync_playwright() as pw:
                    b=pw.chromium.launch(headless=True)
                    p=b.new_page(viewport={"width":1000,"height":800})
                    p.set_default_timeout(25000)
                    p.goto(url)
                    p.locator('#campus').fill(portal.COURSES_URL)
                    p.locator('#login').click()
                    p.locator('#library').wait_for()
                    self.assertEqual(p.locator('#courses input').count(),14)
                    self.assertTrue(p.locator('#enabled').is_checked())
                    self.assertEqual(p.locator('#courses input:checked').count(),14)
                    self.assertEqual(p.input_value('#time'),'20:00')
                    self.assertFalse(app.prefs()['enabled'])
                    self.assertEqual(app.prefs()['selected'],[])
                    self.assertNotIn('quick_start',app.prefs())
                    self.assertFalse(p.locator('#visits').is_checked())
                    self.assertFalse(app.busy())
                    self.assertTrue(app.prefs()["logged_in"])
                    self.assertEqual(len(app.prefs()["courses"]),14)
                    self.assertTrue((root/'resume-blank').exists())
                    p.reload()
                    p.locator('#courses input').last.wait_for(state="attached")
                    self.assertEqual(p.locator('#courses input').count(),14)
                    p.locator('#refresh').click()
                    p.locator('#refresh:enabled').wait_for()
                    self.assertEqual(p.locator('#courses input').count(),14)
                    self.assertEqual(len(count),3)
                    self.assertFalse(app.state()['error'])
                    b.close()
    @contextlib.contextmanager
    def serve(self,app):
        server,url=make_server(app)
        t=threading.Thread(target=server.serve_forever,daemon=True)
        with server:
            t.start()
            try: yield url
            finally:server.shutdown();t.join(1)
if __name__=="__main__":unittest.main()
