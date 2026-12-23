"""Real Playwright download events against synthetic course cards and synthetic slides."""
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
import io,sys,os,tempfile,unittest,json
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import engine,portal,subscriber,media_tw,youtube_daily_tw
from test_powerpoint import write_pptx
from test_portal import card
from contextlib import ExitStack

COURSE={"id":"123456","name":"心理學示範課"}
DECK=["記憶的三個階段\n編碼、儲存與提取是三個不同的歷程。",
      "編碼\n編碼是指將感官接收的訊息轉換成可儲存的形式。", "",
      "儲存\n儲存是指讓資訊在一段時間內得以保留。",
      "提取\n提取是指從記憶裡找回所需的資訊。"]
class DeckFlow(unittest.TestCase):
    def setUp(self):
        context=ExitStack()
        self.addCleanup(context.close)
        self.root=Path(context.enter_context(tempfile.TemporaryDirectory()))
        self.no_audio=context.enter_context(patch.object(media_tw,"process",side_effect=AssertionError("unexpected ASR")))
        self.no_yt=context.enter_context(patch.object(youtube_daily_tw,"fresh_source",side_effect=AssertionError("unexpected video")))
    def tearDown(self):
        self.no_audio.assert_not_called()
        self.no_yt.assert_not_called()
    def run_notes(self,rows):
        return engine.process(self.root,[COURSE],{COURSE["id"]:rows},lambda m:None,True)
    def test_definition_beats_examples_and_headings_are_not_duplicated(self):
        from notes_tw import _handout_digest
        points=_handout_digest({"pages":[
            {"page":"1","text":"提取\n提取是指從記憶中找回資訊。\n例子：隔天看到同學的臉，想起她的名字是小梅。"},
            {"page":"2","text":"編碼 編碼是指把收到的資訊轉換成能儲存的形式。"},
        ]})["points"]
        self.assertEqual(points[0]["t"],"提取是指從記憶中找回資訊。")
        self.assertEqual(points[0]["q"],"請用自己的話解釋「提取」。")
        self.assertEqual(points[1]["q"],"請用自己的話解釋「編碼」。")
        self.assertNotIn("編碼 編碼",points[1]["t"])
    def test_example_only_is_not_treated_as_a_term(self):
        from notes_tw import _handout_digest
        point=_handout_digest({"pages":[{"page":"1","text":"提取線索\n例子：氣味喚起一段回憶。"}]})["points"][0]
        self.assertIn("提取線索",point["q"])
        self.assertNotIn("「例子」",point["q"])
    def test_download_notes_without_video(self):
        src=self.root/"deck.pptx"
        write_pptx(src,DECK)
        downloads=[]
        def respond(q):
            u=urlsplit(q.request.url)
            if u.hostname!="elearn2.fju.edu.tw":return q.abort()
            if u.path=="/course/123456/content":
                link='<div class="attachment-operations"><a href="/lecture.pptx">下載檔案</a></div>'
                h='<div id="module-5"><h2>第七章</h2>'+card("51","記憶的三個階段","參考檔案",extra=link)+'</div>'
                return q.fulfill(content_type="text/html; charset=utf-8",body=h)
            if u.path=="/lecture.pptx":
                downloads.append(u.path)
                return q.fulfill(headers={"Content-Disposition":"attachment; filename=lecture.pptx",
                     "Content-Type":"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
                     body=src.read_bytes())
            return q.abort()
        with sync_playwright() as pw:
            b=pw.chromium.launch(headless=True)
            ctx=b.new_context(offline=True,service_workers='block',accept_downloads=True)
            ctx.route("**/*",respond)
            page=ctx.new_page()
            result=self.run_notes(portal.scan(page,self.root,"123456",False))
            self.assertEqual((result["created"],result["pending"],result["failed"]),(1,0,0),result)
            folder=self.root/"data/123456/handouts"
            notes,=folder.glob("slides-51-*.md")
            text=notes.read_text()
            self.assertIn("重點速讀",text)
            self.assertIn("請用自己的話解釋「編碼」。",text)
            self.assertNotIn("「編碼 編碼」",text)
            self.assertIn("自我檢查",text)
            self.assertIn("p.5",text)
            self.assertIn("提取是指",text)
            self.assertNotIn("逐字稿",text)
            self.assertFalse(list(self.root.rglob("transcript.txt")))
            viewer=b.new_page(viewport={"width":1080,"height":865})
            errors=[]
            viewer.on("pageerror",lambda e:errors.append(str(e)))
            viewer.goto((self.root/'index.html').as_uri())
            self.assertIn("0 支影片",viewer.locator("#count").inner_text())
            self.assertIn("重點速讀",viewer.locator("#reader").inner_text())
            self.assertIn("p.3",viewer.locator("#reader .warning").inner_text())
            self.assertTrue(viewer.locator('#reader a[href$=".md"]').count())
            viewer.locator("#reader .guide details summary").first.click()
            self.assertTrue(viewer.locator("#reader .guide details p").first.is_visible())
            viewer.locator("#reader .box button").last.click()
            self.assertIn("提取",viewer.locator("#reader .focused").inner_text())
            viewer.locator("#query").fill("提取")
            viewer.locator("#reader .hits").first.wait_for(timeout=3000)
            self.assertFalse(errors)
            notes.write_text("手動補充")
            again=self.run_notes(portal.scan(page,self.root,"123456",False))
            self.assertEqual((again["created"],again["cached"],again["failed"]),(0,1,0))
            self.assertEqual(notes.read_text(),"手動補充")
            self.assertEqual(len(downloads),1)
            b.close()
    def test_empty_and_inaccessible_do_not_claim_success(self):
        inbox=self.root/"inbox"/"123456";inbox.mkdir(parents=True)
        write_pptx(inbox/"42.pptx",["",""])
        result=self.run_notes([["42","單元","參考檔案","圖像簡報"],["43","單元","參考檔案","預覽用 PPT"]])
        self.assertEqual((result["failed"],result["created"],result["pending"]),(1,0,2),result)
        self.assertIn("待提供可下載的簡報",(self.root/"待核對與預習.html").read_text())
        self.assertFalse(list(self.root.rglob("*.md")))
    def test_local_deck_and_html_safety(self):
        inbox=self.root/"inbox"/"123456";inbox.mkdir(parents=True)
        write_pptx(inbox/"42.pptx",["安全測試\n<img src=x onerror=alert(1)>", "文字內容"])
        r=self.run_notes([["42","第一章","參考檔案","PPTX"]])
        self.assertEqual((r["created"],r["failed"]),(1,0),r)
        self.assertNotIn('<img src=x',(self.root/'index.html').read_text())
        self.assertNotIn('<img src=x',next(self.root.rglob('*.md')).read_text())
if __name__=="__main__":unittest.main()
