"""Public infrastructure tests. No account access, no personal study material."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import deploy_tw as deploy
import extras_tw
import campus_packet_tw as packet


class LibraryBoundary(unittest.TestCase):
    def test_manual_only(self):
        files=deploy.code({},scheduled=False,campus=True)
        workflow=files[".github/workflows/sync.yml"]
        self.assertNotIn("schedule:",workflow)
        self.assertIn("workflow_dispatch:",workflow)
        self.assertIn("github.event.repository.private == true",workflow)
        self.assertIn("campus_access_tw.py",workflow)
        self.assertIn("tesseract-ocr-chi-tra",workflow)
        self.assertIn("core/scan_sources.js",files)
        self.assertIn("core/library_tw.py",files)
        self.assertNotIn("core/extras_tw.py",files)
        with self.assertRaises(deploy.Problem):
            deploy.code({},scheduled=True,campus=True)

    def test_settings_separation(self):
        private={"repo":"private","archive_key":"do-not-display","reader_key":"do-not-display"}
        settings={"campus":private,"cloud":private,"local_reader_key":"do-not-display"}
        self.assertNotIn("do-not-display",str(extras_tw.public(settings)))
        self.assertNotIn("do-not-display",str(extras_tw.options(settings,{})))
        self.assertNotIn("campus",deploy.sync_config(settings,private,[],False))
        with self.assertRaises(deploy.Problem):
            deploy.deploy(None,{},{"email_enabled":True},[],None,campus=True)

    def test_no_mixed_inputs(self):
        with self.assertRaises(Exception):
            packet.open_packet(b"KEDUCLASS1"+b"x"*80,"A"*43+"=",Path.cwd())
        with self.assertRaises(ValueError):
            packet._names(dict(course_id="../escape",lesson="1-1"))
        with self.assertRaises(ValueError):
            packet._names(dict(course_id="1",lesson="1-1",credentials="invalid"))

if __name__=="__main__":
    unittest.main()
