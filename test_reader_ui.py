"""Desktop and phone layout checks using only local pages and disposable lessons."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core"))
import digest_layout_tw
import library_tw
import review_tw


def lessons():
    return [dict(course="示範課程", kind="講義", provider="測試", title="筆記 " + str(i),
                 partial=False, notices=[],
                 points=[dict(heading="小節", text="來源檢查", refs=[["p.1", "示例"]])],
                 quiz=[dict(question="題目", text="測試答案", refs=[])])
            for i in range(2)]


class ReaderUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manager = sync_playwright().start()
        cls.addClassCleanup(manager.stop)
        cls.browser = manager.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.ctx = self.browser.new_context(offline=True, locale="zh-TW")
        self.addCleanup(self.ctx.close)
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(3500)
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.on("request", lambda req: self.errors.append(req.url)
                     if req.url.startswith(("https:", "http:")) else None)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def fit(self):
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_start_and_preview(self):
        p = self.page
        for width in (320, 760, 761, 1280):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=720))
                p.goto((ROOT / "docs/kedu.html").as_uri())
                self.fit()
                p.locator('a[href="index.html#demo"]:visible').click()
                expect(p.locator(".demoLabel")).to_be_visible()
                self.fit()
                self.assertEqual(p.locator("#catalog").is_visible(), width > 760)
                p.click("#fontSize")
                expect(p.locator("#fontSize")).to_have_attribute("aria-pressed", "true")
                p.locator(".quiz > summary").first.click()
                expect(p.locator(".quiz > p").first).to_be_visible()
                p.click("#lock")
                expect(p.locator("#demo")).to_be_focused()
                expect(p.locator("#article")).to_be_empty()
                self.fit()

    def test_phone_export_and_lock(self):
        p = self.page
        p.set_viewport_size(dict(width=320, height=568))
        p.goto((ROOT / "docs/index.html").as_uri())
        button = p.locator("#unlock").bounding_box()
        self.assertLessEqual(button["y"] + button["height"], 568)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            items = {f"1/{n}": card for n, card in enumerate(lessons(), 1)}
            (root / "smart.json").write_text(json.dumps(dict(version=1, items=items)))
            key = base64.urlsafe_b64encode(os.urandom(32)).decode()
            data = library_tw.make(root, key)
        p.set_input_files("#file", dict(name="library.kedu",
                                        mimeType="application/octet-stream", buffer=data))
        p.fill("#key", key)
        p.press("#key", "Enter")
        expect(p.locator("article h1")).to_have_text("筆記 0")
        expect(p.locator("#key")).to_have_value("")
        p.click("#catalogToggle")
        self.assertGreaterEqual(p.locator("#course").bounding_box()["height"], 44)
        p.locator("#lessons button").nth(1).click()
        expect(p.locator("#catalog")).to_be_hidden()
        expect(p.locator("article h1")).to_have_text("筆記 1")
        p.keyboard.press("/")
        p.fill("#query", "來源檢查")
        p.press("#query", "Enter")
        self.assertNotIn("?", p.url)
        self.assertNotIn("#", p.url)
        self.fit()
        p.click("#lock")
        expect(p.locator("#drop")).to_be_focused()
        for target in ("#article", "#lessons", "#course"):
            expect(p.locator(target)).to_be_empty()
        expect(p.locator("#query")).to_have_value("")

    def test_review_menu(self):
        p = self.page
        p.set_viewport_size(dict(width=320, height=568))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            items = {"1/1": {"title": "投影片"}, "1/2": {"title": "<img src=x>" + "A" * 160}}
            (root / "pending.json").write_text(json.dumps(items))
            self.assertEqual(review_tw.build(root)["pending"], 2)
            p.goto((root / review_tw.OUTPUT).as_uri())
            p.click(".queue summary")
            expect(p.locator("nav a")).to_have_count(2)
            p.locator("nav a").last.click()
            self.assertTrue(p.url.endswith("#item-2"))
            expect(p.locator("img,script")).to_have_count(0)
            self.fit()
            p.locator("#item-2 .return").click()
            self.assertTrue(p.url.endswith("#overview"))

    def test_desktop_export_resizes(self):
        p = self.page
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "notes.html"
            file.write_text(digest_layout_tw.html(lessons()), encoding="utf-8")
            p.goto(file.as_uri())
            expect(p.locator("#catalog")).to_be_visible()
            p.keyboard.press("/")
            expect(p.locator("#query")).to_be_focused()
            p.set_viewport_size(dict(width=390, height=844))
            expect(p.locator("#catalog")).to_be_hidden()
            p.click("#catalogToggle")
            p.locator("#lessons a").nth(1).click()
            expect(p.locator("#catalog")).to_be_hidden()
            expect(p.locator("article").nth(1)).to_be_focused()
            self.fit()


if __name__ == "__main__":
    unittest.main()
