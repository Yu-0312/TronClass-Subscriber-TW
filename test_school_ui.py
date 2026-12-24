"""Exercise the multi-platform chooser without a campus connection or real profile."""
import os
from pathlib import Path
import sys
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core"))
import campus_tw

URL = "http://localhost.test/chooser/"
SCHOOLS = campus_tw.schools()
PANEL = (ROOT / "core/panel.html").read_text(encoding="utf-8").replace(
    "</body>", (ROOT / "core/extras.html").read_text(encoding="utf-8") + "</body>")


class SchoolChooser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.state = dict(campus="", schools=SCHOOLS, selected=[], enabled=False, visits=False,
                          courses=[], logged_in=False, time="20:00", busy=False)
        self.calls, self.errors = [], []
        ctx = self.browser.new_context(locale="zh-TW", viewport=dict(width=1160, height=840))
        self.addCleanup(ctx.close)
        ctx.route("**/*", self.route)
        self.p = ctx.new_page()
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        self.p.set_default_timeout(5000)
        self.p.goto(URL)
        expect(self.p.locator("#school")).to_be_visible()

    def route(self, request):
        url = request.request.url
        if url == URL:
            return request.fulfill(content_type="text/html; charset=utf-8", body=PANEL)
        if url == URL + "state":
            return request.fulfill(json=self.state)
        if url == URL + "action":
            payload = request.request.post_data_json
            self.calls.append(payload)
            if payload.get("expected_campus") != self.state["campus"]:
                self.errors.append("unexpected campus")
            if payload["action"] == "pause":
                self.state["enabled"] = False
            if payload["action"] == "save":
                self.state.update(payload, can_start=False)
            return request.fulfill(json={"ok": True})
        self.errors.append(url)
        request.abort()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def capture(self, name):
        folder = os.getenv("KEDU_UI_CAPTURE")
        if folder:
            Path(folder).mkdir(exist_ok=True, parents=True)
            self.p.screenshot(path=str(Path(folder) / (name + ".png")),
                              full_page=True, animations="disabled")

    def fit(self, width):
        self.p.set_viewport_size(dict(width=width, height=840))
        self.assertTrue(self.p.evaluate("document.documentElement.scrollWidth<=innerWidth"), width)

    def profile(self, site, first=True):
        self.state.update(campus=site["origin"], logged_in=True, can_start=first, enabled=not first,
                          selected=[] if first else ["101"], courses=[
                              dict(id="101", name="普通心理學"), dict(id="102", name="心理與教育統計學"),
                              dict(id="103", name="經濟學原理"), dict(id="104", name="數位學習與教學設計")])
        self.p.reload()
        expect(self.p.locator("#library")).to_be_visible()

    def test_initial_picker_and_custom_url(self):
        p = self.p
        self.capture("school-initial")
        self.assertEqual(p.input_value("#campus"), "")
        self.assertEqual(len([s for s in SCHOOLS if "清華" in s["name"]]), 2)
        for site in SCHOOLS:
            with self.subTest(origin=site["origin"]):
                p.select_option("#school", site["origin"])
                p.evaluate("poll(true)")
                self.assertEqual(p.input_value("#campus"), site["origin"])
                self.assertTrue(p.locator("#campus").evaluate("el=>el.readOnly"))
                self.assertIn(site["platform"], p.inner_text("#login"))
                with p.expect_response(URL + "action"):
                    p.click("#login")
                self.assertEqual(self.calls[-1], dict(action="login", expected_campus="",
                                                     campus=site["origin"]))
                expect(p.locator("#school")).to_be_enabled()
        p.select_option("#school", "https://cool.ntu.edu.tw")
        for width in (320, 390, 595, 680, 780, 1024, 1160):
            self.fit(width)
            if width in (390, 1160):
                self.capture("school-" + str(width))
        p.select_option("#school", "")
        self.assertEqual(p.input_value("#campus"), "")
        p.fill("#campus", "https://learn.example.edu.tw/user/courses")
        p.evaluate("poll(true)")
        with p.expect_response(URL + "action"):
            p.press("#campus", "Enter")
        self.assertEqual(self.calls[-1]["campus"], "https://learn.example.edu.tw/user/courses")

    def test_picker_selective_sync_and_notice(self):
        p = self.p
        for site in SCHOOLS:
            with self.subTest(origin=site["origin"]):
                self.profile(site)
                tron = site["kind"] == "tronclass"
                self.assertEqual(p.locator("#courses input:checked").count(), 4 if tron else 0)
                self.assertIn(site["name"], p.inner_text("#identity"))
                self.assertIn(site["platform"], p.inner_text("#identity"))
                self.assertEqual(p.is_visible("#schoolNotice"), not tron)
                self.assertEqual(p.is_disabled("#save"), not tron)
                self.assertTrue(p.is_hidden("#activityOptions"))
                self.fit(320)
                library = p.locator("#library").bounding_box()
                settings = p.locator("#scheduleSettings").bounding_box()
                self.assertEqual(library["y"] < settings["y"], not tron)
                self.fit(1160)
                self.assertTrue(p.locator("#identity").evaluate("el=>el.scrollWidth<=el.clientWidth"))
        self.profile(next(s for s in SCHOOLS if s["kind"] == "canvas"))
        p.locator("#courses input").first.check()
        self.fit(390)
        p.click("#backSchedule")
        expect(p.locator("#settingsTitle")).to_be_focused()
        self.fit(1160)
        p.click("#weekly")
        p.click("#day3")
        p.click("#day5")
        p.fill("#time", "19:30")
        p.evaluate("poll(true)")
        p.locator("#time").blur()
        p.evaluate("window.scrollTo(0,0)")
        self.capture("school-courses")
        self.fit(390)
        self.capture("school-courses-390")
        with p.expect_response(URL + "action"):
            p.click("#save")
        data = self.calls[-1]
        self.assertEqual(data["selected"], ["101"])
        self.assertEqual(data["weekdays"], [1, 3, 5])
        self.assertEqual(data["time"], "19:30")
        self.assertTrue(data["quick_start"])
        self.assertFalse(data["visits"])
        expect(p.locator("#sync")).to_be_visible()
        expect(p.locator("#activityOptions")).to_be_hidden()

    def test_change_platform_after_pausing(self):
        p = self.p
        first, second = [s for s in SCHOOLS if "清華" in s["name"]]
        self.profile(first, False)
        self.fit(320)
        p.click("#switchCampus")
        expect(p.locator("#nextSchool")).to_be_hidden()
        p.click("#pauseCampus")
        expect(p.locator("#nextSchool")).to_be_enabled()
        p.select_option("#nextSchool", second["origin"])
        self.assertEqual(p.input_value("#nextCampus"), second["origin"])
        self.assertTrue(p.evaluate("document.querySelector('#campusDialog').scrollWidth<=innerWidth"))
        with p.expect_response(URL + "action"):
            p.click("#confirmCampus")
        self.assertEqual(self.calls, [
            dict(action="pause", expected_campus=first["origin"]),
            dict(action="login", expected_campus=first["origin"], campus=second["origin"])
        ])


if __name__ == "__main__":
    unittest.main()
