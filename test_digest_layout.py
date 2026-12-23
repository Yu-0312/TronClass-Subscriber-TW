"""Private review layouts must work with old ledgers and untrusted course text."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent/'core'))
import digest_layout_tw as view


def note(name="A"):
    return dict(course=name,title='章節"<input>',provider="本機摘錄",partial=True,kind="影片",
                notices=[["00:03","作業週五交。"]],points=[dict(heading="儲存",emphasis="保留",
                text="將資訊保留下來。",example="長期記憶",refs=[["講義 p.3","資料"]])],
                quiz=[dict(question="如何回想？",text="提取",refs=[["口述 00:20","原始內容"]])])


class DigestLayout(unittest.TestCase):
    def test_security_and_old_notes(self):
        card=note('"><img src=x>')
        card["points"].append(dict(text="舊筆記",refs=[["口述 01:00","</script>"]]))
        page=view.html([card])
        for s in ('<mark>保留</mark>',"長期記憶","舊筆記","口述 01:00","核對來源","sha256-"):
            self.assertIn(s,page)
        self.assertNotIn("<img",page)
        self.assertEqual(page.count("</script>"),1)
        self.assertEqual(page.count("資訊<mark>保留"),1)
        self.assertLess(page.index("作業週五交。"),page.index("儲存"))

    def test_alternatives(self):
        msg=view.message([note(),note("B")],"sender@example.invalid","receiver@example.invalid")
        self.assertIn("2 份",msg["Subject"])
        self.assertIn("提醒",msg["Subject"])
        plain=msg.get_body(("plain",)).get_content()
        rich=msg.get_body(("html",)).get_content()
        for part in [plain,rich]:
            self.assertLess(part.index("作業週五交。"),part.index("儲存"))
            for s in ("長期記憶","提取","如何回想","口述 00:20","講義 p.3","逐字稿可能"):
                self.assertIn(s,part)
        for s in ("<script","<img","<input","<details","href=","src="):
            self.assertNotIn(s,rich)
