"""Entirely offline digest, provider, rendering and delivery checks."""
from email.parser import BytesParser
from email.policy import default
import json
from pathlib import Path
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import smart_tw as smart


def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf-8")


def source(root):
    folder=root/"data"/"101"
    save(folder/"7"/"info.json",{"title":"3-1 記憶","course":"心理學","module":"第三章",
                                    "url":"https://invalid.example/private?auth=dont-send"})
    save(folder/"7"/"media.json",{"duration":90,
        "segments":[{"start":15,"end":44,"text":"記憶提取是指從記憶中取回資訊。"},
                    {"start":63,"end":85,"text":"作業請於 12/23 前繳交。"}],
        "slides":[{"start":17,"text":"長期記憶的歷程"}]})
    save(folder/"handouts"/"slides-2.json",{"title":"3-1 記憶講義","module":"第三章",
          "pages":[{"page":"1","text":"記憶提取的例子包括背誦。"},{"page":"2","text":"<script>alert(42)</script>"}]})
    save(folder/"handouts"/"plain-private.json",{"title":"勿匯出","pages":[{"page":4,"text":"未公開補充"}]})
    save(root/"data"/"111"/"handouts"/"pdf-3.json",{"title":"其他課程","pages":[{"page":1,"text":"其他內容"}]})


def sample():
    return {"points":[{"text":"記憶提取是找回內容。","refs":[1]}],
            "quiz":[{"question":"舉一個例子。","answer":"背誦 <img src=x>","refs":[1,30000]}]}


def smtp_config(port=465):
    return {"email_enabled":True,"smtp_user":"sender@example.invalid","smtp_password":"test-value-only",
            "smtp_host":"smtp.example.invalid","smtp_port":port,"receiver":"student@example.invalid"}


class DigestTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        source(self.root)
        self.http=self.enterContext(patch.object(smart,"_post"))
        self.mail=self.enterContext(patch.object(smart.smtplib,"SMTP_SSL"))
        self.tls=self.enterContext(patch.object(smart.smtplib,"SMTP"))
        self.mail.return_value.send_message.return_value={}
        self.tls.return_value.send_message.return_value={}
        self.enterContext(patch.object(smart.time,"sleep"))

    def call(self,cfg=None,selected=("101",)):
        return smart.run(self.root,cfg or {},course_ids=selected)

    def state(self):
        return json.loads((self.root/"smart.json").read_text("utf-8"))["items"]

    def test_offline_preview_only_no_side_effects(self):
        result=self.call({**smtp_config(),"email_preview":True})
        self.assertEqual(result["created"],2,result)
        self.assertEqual(result["failed"],0)
        self.assertEqual(self.call()["created"],0)
        text=(self.root/"smart.html").read_text("utf-8")
        for term in ["口述 00:15","作業請於 12/23","本機摘錄","列印","自我檢查"]:
            self.assertIn(term,text)
        for term in ("<script>alert(42)","其他內容","未公開補充","dont-send","test-value-only"):
            self.assertNotIn(term,text)
        msg=BytesParser(policy=default).parsebytes((self.root/"smart-preview.eml").read_bytes())
        self.assertIn("2 份",msg["Subject"])
        self.assertEqual(msg["To"],"student@example.invalid")
        self.assertIn("12/23",msg.get_body(("html",)).get_content())
        self.http.assert_not_called()
        self.mail.assert_not_called()
        self.tls.assert_not_called()

    def test_retry_failover_and_matching_slides(self):
        config={"ai_enabled":True,"gemini_key":"fake-gemini","deepseek_key":"fake-deepseek"}
        requests=[]
        def answer(url,body,headers):
            requests.append(json.dumps(body,ensure_ascii=False))
            if "googleapis" in url:
                raise RuntimeError("never print fake-gemini")
            return {"choices":[{"message":{"content":json.dumps(sample())}}]}
        self.http.side_effect=answer
        messages=[]
        result=smart.run(self.root,config,messages.append,[101])
        self.assertEqual((result["failed"],result["created"]),(0,2),result)
        self.assertEqual(self.http.call_count,4)
        self.assertIn("口述 00:15",requests[0])
        self.assertIn("畫面 00:17",requests[0])
        self.assertIn("記憶講義 p.1",requests[0])
        self.assertNotIn("dont-send","".join(requests))
        self.assertNotIn("其他內容","".join(requests))
        self.assertNotIn("fake-gemini",str(messages))
        self.assertNotIn("fake-deepseek",str(self.state()))
        self.assertEqual(self.state()["101/7"]["provider"],"DeepSeek")
        self.assertNotIn("<img src=x>",(self.root/"smart.html").read_text("utf-8"))
        self.assertEqual(len(self.state()["101/7"]["quiz"][0]["refs"]),1)
        self.assertEqual(self.call(config)["created"],0)
        self.assertEqual(self.http.call_count,4)

    def test_ai_error_backoff_and_recovery(self):
        cfg={"ai_enabled":True,"gemini_key":"fake-gemini"}
        invalid=sample()
        invalid["points"][0]["refs"]=[0,-2,True,"1",2000]
        def gem(reply):
            return {"candidates":[{"content":{"parts":[{"text":json.dumps(reply)}]}}]}
        self.http.return_value=gem(invalid)
        self.assertEqual(self.call(cfg)["failed"],2)
        self.assertEqual(self.http.call_count,2)
        self.http.return_value=gem(sample())
        self.assertEqual(self.call(cfg)["created"],0)
        self.assertEqual(self.http.call_count,2)
        self.assertEqual(self.call(dict(cfg,retry_failed=True))["created"],2)
        self.assertEqual(self.state()["101/7"]["provider"],"Gemini")

    def test_local_has_no_cloud_fallback(self):
        cfg={"ai_enabled":True,"ollama_model":"study","deepseek_key":"fake-other"}
        self.http.side_effect=RuntimeError("offline")
        self.call(cfg)
        self.assertTrue(self.http.called)
        for call in self.http.call_args_list:
            self.assertEqual(call.args[0],"http://127.0.0.1:11434/api/chat")
            self.assertEqual(call.args[2],{})
        self.http.side_effect=None
        self.http.return_value={"choices":[{"message":{"content":json.dumps(sample())}}]}
        self.call(dict(cfg,llama_cpp=True,retry_failed=True))
        self.assertEqual(self.http.call_args.args[0],"http://127.0.0.1:18081/v1/chat/completions")
        self.assertEqual(self.state()["101/7"]["provider"],"llama.cpp")

    def test_delivery_deduplication_and_starttls(self):
        cfg=smtp_config(587)
        self.assertEqual(self.call(cfg)["sent"],1)
        self.assertEqual(self.call(cfg)["sent"],0)
        self.mail.assert_not_called()
        smtp=self.tls.return_value
        smtp.starttls.assert_called_once()
        self.assertEqual(smtp.starttls.call_args.kwargs["context"].verify_mode,ssl.CERT_REQUIRED)
        self.assertEqual([r[0] for r in smtp.method_calls],["starttls","login","send_message","quit"])
        save(self.root/"data"/"101"/"handouts"/"slides-2.json",{"title":"3-1 記憶講義","module":"第三章",
            "pages":[{"page":"1","text":"記憶提取的例子包括背誦。"},{"page":"2","text":"小考 1/2"}]})
        self.assertEqual(self.call(cfg)["sent"],1)
        self.assertIn("1 份",smtp.send_message.call_args.args[0]["Subject"])
        for key in ("smtp_user","smtp_password","receiver"):
            self.assertNotIn(cfg[key],str(self.state()))

    def test_ssl_failures_are_generic_backed_off_and_retried(self):
        cfg=smtp_config()
        self.mail.return_value.send_message.side_effect=RuntimeError("test-value-only")
        self.assertEqual(self.call(cfg)["failed"],1)
        self.assertNotIn("test-value-only",str(self.state()))
        self.assertEqual(self.call(cfg)["sent"],0)
        self.assertEqual(self.mail.call_count,1)
        self.mail.return_value.send_message.side_effect=None
        result=self.call(dict(cfg,retry_failed=True))
        self.assertEqual(result["sent"],1,result)
        self.assertEqual(self.mail.call_args.kwargs["context"].verify_mode,ssl.CERT_REQUIRED)
        self.assertEqual(self.call(cfg)["sent"],0)

    def test_invalid_address_or_port_never_logs_in(self):
        for bad in (dict(receiver="a@example.invalid\r\nBcc: a@example.invalid"),dict(smtp_port=25)):
            cfg=dict(smtp_config(),**bad,retry_failed=True)
            self.assertEqual(self.call(cfg)["failed"],1)
        self.mail.assert_not_called()
        self.tls.assert_not_called()

    def test_partial_cannot_displace_full(self):
        self.call()
        path=self.root/"data"/"101"/"7"/"media.json"
        meta=json.loads(path.read_text("utf-8"))
        old=self.state()["101/7"]
        meta["segments"].pop()
        save(path,meta)
        self.assertEqual(self.call()["created"],0)
        self.assertEqual(self.state()["101/7"],old)
        (self.root/"smart.json").unlink()
        self.call()
        self.assertTrue(self.state()["101/7"]["partial"])
        source(self.root)
        self.assertEqual(self.call()["created"],1)
        self.assertFalse(self.state()["101/7"]["partial"])

    def test_local_schema_citations_and_same_lesson_boundaries(self):
        obj=smart._local_schema(12)
        for section in ("points","quiz"):
            item=obj["properties"][section]["items"]
            self.assertIn("refs",item["required"])
            self.assertEqual(item["properties"]["refs"]["items"]["maximum"],12)
        pages=[["p.1","2-1 光學"],["p.2","Refraction"],["p.3","2-2 重力"]]
        self.assertEqual(smart._section_pages("2-1 光學原理",pages),pages[:2])
        self.assertEqual(smart._section_pages("2-3 輻射",pages),[])
        self.assertIsNone(smart._section_pages("第二章",pages))
        rows=[["p.1","緒論"],["p.2","古典制約的實例"]]
        self.assertEqual(smart._ground("古典制約的例子",[1],[smart.notes._terms(r[1]) for r in rows]),[2])

    def test_long_lecture_anchors_slides_near_corresponding_turn(self):
        rows = [["口述 00:15","記憶提取是指取回資訊。"]]
        rows.extend([["口述 01:00","神經生物學。"*100]]*25)
        rows.append(["口述 22:00","古典制約的例子。"])
        aligned = smart._anchor_pages(rows,[["講義 p.2","記憶提取的例子"],["講義 p.3","古典制約"],
                                             ["講義 p.4","線性代數"]])
        windows = list(smart._chunks(aligned))
        self.assertGreater(len(windows),1)
        self.assertIn("講義 p.2",str(windows[0]))
        self.assertIn("講義 p.3",str(windows[-1]))
        self.assertNotIn("講義 p.4",str(windows))

    def test_paused_empty_selection_and_broken_ledger(self):
        self.assertEqual(self.call(smtp_config(),[])["created"],0)
        paused=self.root/"PAUSED"
        paused.touch()
        self.assertEqual(self.call(smtp_config())["sent"],0)
        paused.unlink()
        save(self.root/"smart.json",{"bad":"ledger"})
        self.assertEqual(self.call(smtp_config())["failed"],1)
        self.mail.assert_not_called()
        self.http.assert_not_called()


if __name__=="__main__":
    unittest.main()

