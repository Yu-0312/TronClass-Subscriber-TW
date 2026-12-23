"""Synthetic, offline end-to-end checks for engine.process."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent/"core"))
import engine
import handout_tw
import media_tw
import subscriber as s
import youtube_daily_tw as yt

A = {"id":"101", "name":"生態學"}
B = {"id":"202", "name":"經濟學"}
V = ["7","第3章","線上連結","3-1 生物多樣性"]
D = ["8","第3章","參考檔案","第3章 講義"]
KEY = "demo0000001"

class EngineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fetch = self.enterContext(patch.object(yt, "fresh_source",
            side_effect=lambda p,vid:(p/"demo.wav",dict(audio_seconds=5))))
        self.asr = self.enterContext(patch.object(media_tw, "process", side_effect=self.transcribe))
        self.enterContext(patch.object(media_tw, "_run", side_effect=AssertionError("offline test")))
        self.enterContext(patch.object(yt.shutil, "disk_usage")).return_value.free = 20*1024**3

    @staticmethod
    def transcribe(source,out):
        r = dict(segments=[dict(start=0,end=5,text="生物多樣性有不同尺度。")],
                 duration=5,slides=[],model="mlx-community/whisper-base-mlx",language="zh")
        media_tw._save(out,r)
        return r

    def process(self,courses,snapshots):
        r=engine.process(self.root,courses,snapshots,lambda _: None)
        self.assertEqual(set(json.loads(json.dumps(r))),{"created","cached","failed","pending","errors"})
        return r

    def test_isolation_receipts_pdf_and_preservation(self):
        rows={}
        for course,concept in ((A,"生物多樣性"),(B,"需求彈性")):
            cid=course["id"]
            row=V[:3]+["3-1 "+concept,KEY]
            rows[cid]=[row,D]
            inbox=self.root/"inbox"/cid
            inbox.mkdir(parents=True)
            cap=inbox/"7.srt"
            cap.write_text("1\n00:00:00,000 --> 00:00:04,000\n今天解說"+concept+"以及具體例子。\n")
            s.save(self.root/"cache"/("receipt-"+cid+"-7.srt.json"),
                  dict(title=row[3],module=row[1],video=KEY,key=s.source_key(cap),url=""))
            (inbox/"8.pdf").write_bytes(b"%PDF-1.4")
        def pages(pdf, _):
            term="生物多樣性" if pdf.parent.name=="101" else "需求彈性"
            return [{"page":4,"text":term+"的定義與應用。"}]
        with patch.object(handout_tw,"_pages",side_effect=pages) as pdf:
            r=self.process([A,B,A],rows)
            self.assertEqual((r["created"],r["pending"],r["failed"]),(2,0,0),r)
            for cid,term,other in (("101","生物多樣性","需求彈性"),("202","需求彈性","生物多樣性")):
                folder=self.root/"data"/cid/"7"
                text=(folder/"notes.md").read_text()
                self.assertIn(term+"的定義",text)
                self.assertNotIn(other,text)
                self.assertIn("p.4",text)
                self.assertEqual(s.load(folder/"auto_guide.json")["docs"],["8"])
            notes=self.root/"data/101/7/notes.md"
            notes.write_text("手動筆記")
            self.assertEqual(self.process([A,B],rows)["cached"],2)
            self.assertEqual(pdf.call_count,2)
            self.assertEqual(notes.read_text(),"手動筆記")
            self.assertNotIn("普通心理學",(self.root/"index.html").read_text())
            self.fetch.assert_not_called()
            self.asr.assert_not_called()

    def test_whisper_and_deduplication(self):
        rows={"101":[V+[KEY],["9",*V[1:],"https://youtu.be/"+KEY]],"202":[V+[KEY]]}
        r=self.process([A,B],rows)
        self.assertEqual((r["created"],r["cached"],r["pending"]),(2,1,0),r)
        self.assertEqual(self.process([A,B],rows)["cached"],3)
        self.assertEqual(self.fetch.call_count,2)
        self.assertEqual(self.asr.call_count,2)
        self.assertEqual(len(list(self.root.glob("data/*/*/auto_guide.json"))),2)
        self.assertEqual(yt.YT[0],media_tw.BIN+"yt-dlp")

    def test_subscription_snapshot_and_bad_rows(self):
        s.sync(self.root,"101",[V+[KEY]],full=True)
        self.process([A],{"202":[V+[KEY]]})
        r=self.process([A],{"101":[V]})
        self.assertEqual(r["pending"],1)
        self.assertIn("生態學",(self.root/"待核對與預習.html").read_text())
        self.process([],{"101":[V+[KEY]]})
        self.assertEqual(s.load(self.root/"pending.json"),{})
        self.fetch.assert_not_called()
        r=self.process([A,B],{"101":[V+["not-a-video-url"]],"202":[V+[KEY]]})
        self.assertEqual((r["failed"],r["created"]),(1,1),r)
        self.assertFalse((self.root/"data/101/7").exists())
        self.assertTrue((self.root/"data/202/7").exists())

    def test_retry_and_changed_video(self):
        rows={"101":[V+[KEY]]}
        with patch.object(yt,"fresh_source",side_effect=ValueError("demo")):
            self.assertEqual(self.process([A],rows)["failed"],1)
        self.assertEqual(self.process([A],rows)["created"],1)
        r=self.process([A],{"101":[V+["demo0000002"]]})
        self.assertEqual(r["pending"],1)
        self.assertEqual(s.load(self.root/"data/101/7/info.json")["video"],KEY)
        self.fetch.assert_called_once()

    def test_mixed_chapters_in_old_catalog(self):
        import notes_tw
        self.assertIsNone(notes_tw._week("第3章 與 第4章"))
        self.assertEqual(notes_tw._lesson_scope({"module":"第3章 與 第4章","title":"4-2 海流"}),4)
        row=dict(module="第3章 與 第4章",title="4-2 海流",cid="101")
        docs=[dict(module=row["module"],title="4-2 海流補充",id="h1",
                   rows=[dict(p="p.1",t="海流方向",_terms=notes_tw._terms("海流方向"))])]
        self.assertEqual(notes_tw._refs("海流和氣候",row,docs,{})[0]["p"],"p.1")

    def test_short_bilingual_anchors_must_cooccur(self):
        import notes_tw as notes
        src="儲存與提取。兩個步驟是儲存（storage），以及提取（retrieval）。"
        video={"module":"第4章 資料管理","title":"4-1 資料處理"}
        doc=dict(title="資料管理",module=video["module"],id="h0",
                 rows=[{"p":"p.6","t":src,"_terms":notes._terms(src)}])
        actual="先把訊息儲存，需要時再提取。"
        self.assertTrue(notes._corroborated(actual,notes._refs(actual,video,[doc],{})[0]["text"]))
        self.assertEqual(notes._refs(actual,video,[doc],{})[0]["p"],"p.6")
        self.assertFalse(notes._refs("只談儲存",video,[doc],{}))
        doc["module"]="第5章"
        self.assertFalse(notes._refs(actual,video,[doc],{}))

    def test_symlink_and_invalid_course_rejected(self):
        (self.root/"data").mkdir()
        (self.root/"data/101").symlink_to(self.root)
        r=self.process([A,dict(id="../other",name="測試")],{"101":[V+[KEY]]})
        self.assertEqual(r["failed"],2)
        self.fetch.assert_not_called()

if __name__=="__main__":
    unittest.main()
