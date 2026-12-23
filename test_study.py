"""Exercise the study digest with invented course material, without any services."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_smart import source, sample, smart
import extras_tw


class Study(unittest.TestCase):
    def test_fragments(self):
        rows=[["口述 00:01","甲"],["口述 00:06","乙"],["口述 00:50","丙"],
              ["講義 p.1","丁"],["字幕 01:34","戊"]]
        self.assertEqual(list(smart._blocks(rows)),[["口述 00:01–00:06","甲 乙"],*rows[2:]])

    def test_optional_fields(self):
        txt="冰川是流動的冰體。"
        d=smart._annotation(dict(heading="冰川",emphasis="流動",example="冰川長 121 公里"),txt,[txt])
        self.assertEqual(d,dict(heading="冰川",emphasis="流動",example=""))
        self.assertFalse(smart._annotation(dict(heading="<script>",emphasis="火山"),txt,[txt])["emphasis"])

    def test_unanswered_prompt(self):
        evidence="這樣收集有沒有困難，值得探討。"
        self.assertFalse(smart._reliable("收集麻煩會導致其他問題。",evidence))
        self.assertFalse(smart._reliable("老師認為資料有 30 筆。",evidence))
        self.assertTrue(smart._reliable("收集有什麼困難？",evidence))

    def test_unsupported_comparison_and_example(self):
        evidence="蘋果和橘子都是水果。"
        self.assertFalse(smart._supported_sentence("蘋果的營養更為豐富。",evidence))
        self.assertFalse(smart._supported_sentence("例如，人們吃葡萄可以補充水分。",evidence))
        self.assertTrue(smart._supported_sentence("蘋果與橘子都屬於水果。",evidence))

    def test_prevent_attribute_leak(self):
        sources=["甲地區的水庫容量相當有限。","乙地區在季節交替時降雨豐沛。"]
        self.assertTrue(smart._crosses_slides("甲地區的水庫降雨豐沛。",sources))
        self.assertFalse(smart._crosses_slides("甲地區的水庫容量相當有限。",sources))

    def test_preserve_open_question(self):
        result=dict(points=[dict(text="候鳥會隨季節遷徙。")])
        rows=[["口述 02:40","這樣記錄有沒有什麼困難？這是值得探討的。"]]
        smart._coverage(result,rows)
        self.assertEqual(result["points"][-1]["text"],rows[0][1])
        self.assertIn("提問",result["points"][-1]["heading"])

    def test_ocr_ticks_are_not_findings(self):
        refs=["第一張圖〔OCR 待核對〕圖表 100% 80% 60%"]
        self.assertFalse(smart._numbers_supported("成功率為 80％。",refs))
        self.assertTrue(smart._numbers_supported("成功率為 80%。",refs+["成功率為 80%。"]))
        obj=dict(points=[dict(text="水涵蓋許多區域。",refs=[1]),
                         dict(text="成功率 80%。",refs=[2])],
                 quiz=[dict(question="何者涵蓋許多區域？",answer="水。",refs=[1]),
                       dict(question="成功率多少？",answer="80%。",refs=[2])])
        parsed=smart._parse(obj,[["p.1","水涵蓋許多區域。"],["p.2",refs[0]]])
        self.assertEqual([len(parsed[s]) for s in ("points","quiz")],[1,1])

    def test_no_unsupported_inability_or_causal_answer(self):
        evidence="設備可以記錄資料，接下來讓我們思考會發生什麼問題。"
        self.assertFalse(smart._supported_sentence("設備可能無法完成搜尋。",evidence))
        self.assertTrue(smart._supported_sentence("設備無法搜尋。","設備無法搜尋。"))
        obj=dict(points=[dict(text="設備可以記錄資料。",refs=[1])],
                 quiz=[dict(question="設備為何可以記錄資料？",answer="可以記錄。",refs=[1])])
        parsed=smart._parse(obj,[["口述 03:00",evidence]],True)
        self.assertNotIn("為何",parsed["quiz"][0]["question"])

    def test_administrative(self):
        rows=[["說明","分組實驗與考試焦慮。作業系統。"],
              ["第 2 頁","名詞解釋〔OCR 待核對〕下週考試"],
              ["口述 00:01","下週要繳交報告。"]]
        self.assertEqual(smart._notices(rows),rows[2:])

    def test_managed_mode_stays_offline(self):
        cfg=extras_tw.options(dict(extras_tw.DEFAULT,mode="managed",gemini_key="dummy"),{})
        self.assertEqual(smart._providers(cfg),["llama.cpp"])
        self.assertNotIn("gemini_key",cfg)
        with self.assertRaises(ValueError):
            smart._ask("llama.cpp",dict(local_url="https://example.invalid/"),"[]")

    def test_failed_refresh_keeps_good_content(self):
        with TemporaryDirectory() as td,patch.object(smart.time,"sleep"),patch.object(smart,"_ask") as ask:
            root=Path(td)
            source(root)
            cfg=dict(ai_enabled=True,gemini_key="dummy")
            ask.return_value=sample()
            result=smart.run(root,cfg,course_ids=["101"])
            self.assertGreater(result["created"],0)
            before=json.loads((root/"smart.json").read_bytes())["items"]
            ask.side_effect=RuntimeError("temporary")
            result=smart.run(root,dict(cfg,refresh_ai=True),course_ids=["101"])
            self.assertGreater(result["failed"],0)
            self.assertEqual(before,json.loads((root/"smart.json").read_bytes())["items"])
