"""Windows platform contracts checked offline, including on non-Windows machines."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import datetime
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
from windows_tw import WinSchedule, task_xml
from service import Problem
from media_tw import portable_env


class WindowsTests(TestCase):
    def trigger(self,frequency,days):
        xml=task_xml(dict(frequency=frequency,weekdays=days,time="09:30"),"S-1-5-21-123",
                     Path("Team & User/pythonw.exe"),datetime.date(2026,1,1))
        tree=ET.fromstring(xml)
        self.assertEqual(tree.findtext(".//{*}LogonType"),"InteractiveToken")
        self.assertEqual(tree.findtext(".//{*}RunLevel"),"LeastPrivilege")
        self.assertEqual(tree.findtext(".//{*}StartBoundary"),"2026-01-01T09:30:00")
        self.assertIn("Team & User",tree.findtext(".//{*}Command"))
        self.assertEqual(tree.findtext(".//{*}Arguments"),"-X utf8 -B -m desktop scheduled")
        return tree

    def test_weekly(self):
        tree=self.trigger("weekly",[7,3])
        slot=tree.find(".//{*}DaysOfWeek")
        self.assertEqual([n.tag.split("}")[-1] for n in slot],["Wednesday","Sunday"])
        with self.assertRaises(Problem): self.trigger("weekly",[])
        with self.assertRaises(Problem): self.trigger("weekly",[0])

    def test_daily(self):
        tree=self.trigger("daily",[1])
        self.assertEqual(tree.findtext(".//{*}DaysInterval"),"1")
        self.assertIsNone(tree.find(".//{*}DaysOfWeek"))

    def test_registration_error_preserves_old(self):
        with TemporaryDirectory() as td:
            job=WinSchedule(td)
            job.file.write_bytes(b"old")
            with patch.object(job,"call",return_value=False),patch.object(job,"payload",return_value=b"new"):
                with self.assertRaises(Problem):job.apply({"enabled":True})
            self.assertEqual(job.file.read_bytes(),b"old")
            with patch.object(job,"call",return_value=True):
                job.apply({"enabled":False})
            self.assertFalse(job.file.exists())

    def test_sensitive_environment_not_shared(self):
        with patch.dict("os.environ",{"SMTP_PASSWORD":"mock","GITHUB_TOKEN":"mock","AI_KEY":"mock"}):
            for key in ("SMTP_PASSWORD","GITHUB_TOKEN","AI_KEY"):
                self.assertNotIn(key,portable_env())

    def test_drive_paths_do_not_admit_remote_or_alternate_streams(self):
        from captions_tw import nonlocal_path
        with patch("captions_tw.os.name","nt"):
            for name in (r"D:\課讀\講義.srt","C:/Kedu/測試/", "7.vtt"):
                self.assertFalse(nonlocal_path(name))
            for name in ("https://example.org/t.vtt","//host/share/x",r"\\host\share\x",
                         r"C:relative.srt",r"D:\test\7.srt:alt"):
                self.assertTrue(nonlocal_path(name))
