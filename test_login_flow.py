"""Reproduce real Chrome timing, without school requests, credentials or profile access."""
from pathlib import Path
from urllib.parse import urlsplit
import sys,threading,time,unittest,contextlib
from unittest.mock import patch
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import service,portal

HOST=portal.HOST
LIST=portal.COURSES_URL
FORM=HOST+"/cas/login"
ROW='<div class="user-courses"><div class="courses"><div class="course"><div class="course-name"><a href="/course/12345/content">測試課程</a></div></div></div></div>'
class LoginFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.browser=cls.pw.chromium.launch(headless=True,channel="chrome",chromium_sandbox=True)
    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
    def setUp(self):
        self.ctx=self.browser.new_context()
        self.addCleanup(self.ctx.close)
        self.page=self.ctx.new_page()
        self.cancel=threading.Event()
        self.calls=[]
        self.login_js="location.href="+repr(LIST)
        self.ctx.route("**/*",self.route)
    def route(self,route):
        url=urlsplit(route.request.url)
        if url.hostname!='elearn2.fju.edu.tw':return route.abort()
        self.calls.append(url.path)
        if url.path=='/user/courses':
            content=ROW
        if url.path=="/user/courses" and self.calls.count(url.path)==1:
            content='<form class="login-form"><input type=password></form><script>history.replaceState({}, "", "/cas/login");setTimeout(()=>{'+self.login_js+'},300)</script>'
        elif url.path!="/user/courses":
            content='<a href="/user/courses">我的課程</a>'
        route.fulfill(content_type="text/html; charset=utf-8",body=content)
    def run_flow(self):
        timer=threading.Timer(5,self.cancel.set)
        timer.start()
        try: result=service.courses_page(self.page,True,self.cancel)
        finally:timer.cancel()
        self.assertEqual(result,[{"id":"12345","name":"測試課程"}])
        self.assertEqual(self.calls.count("/user/courses"),2)
    def test_delayed_same_tab(self):
        self.run_flow()
    def test_returns_in_new_tab(self):
        self.login_js="window.open("+repr(LIST)+")"
        self.run_flow()
    def test_redirect_to_user_dashboard(self):
        self.login_js="location.href='/user/dashboard/'"
        self.run_flow()
    def test_waits_on_login_form(self):
        self.login_js="void 0"
        timer=threading.Timer(.95,self.cancel.set)
        timer.start()
        try:
            with self.assertRaises(service.Cancelled):
                service.courses_page(self.page,True,self.cancel)
        finally:timer.cancel()
        self.assertEqual(self.calls.count('/user/courses'),1)
if __name__=="__main__":unittest.main()
