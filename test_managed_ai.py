"""Offline tests for the private model lifecycle. No actual model needed."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parent/"core"))
import managed_ai_tw as ai


class ManagedAI(unittest.TestCase):
    def test_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            model=Path(tmp)/"test.gguf"
            model.write_bytes(b"test")
            with patch.object(os,"O_NOFOLLOW",getattr(os,"O_NOFOLLOW",0),create=True), \
                    patch.multiple(ai,MODEL=model,SIZE=4,DIGEST=hashlib.sha256(b"test").hexdigest(),
                                SERVER=Path(sys.executable)),patch.object(ai.sys,"platform","darwin"), \
                    patch.object(ai.platform,"machine",return_value="arm64"),patch.object(ai.subprocess,"Popen") as start:
                self.assertTrue(ai.available())
                ai._verify()
                model.write_bytes(b"fail")
                with self.assertRaises(RuntimeError),ai.session():
                    self.fail("Invalid file accepted")
                model.write_bytes(b"short")
                self.assertFalse(ai.available())
                with patch.object(ai.platform,"machine",return_value="x86_64"):
                    self.assertFalse(ai.available())
                start.assert_not_called()

    def test_lifecycle(self):
        fake=Mock()
        fake.poll.return_value=None
        with patch.object(ai,"_verify"),patch.object(ai,"_ready"), \
                patch.object(ai.subprocess,"Popen",return_value=fake) as start, \
                patch.dict(os.environ,{"SECRET_TEST":"private"}):
            keys=[]
            for _ in range(2):
                with self.assertRaises(KeyError),ai.session() as cfg:
                    cmd=start.call_args.args[0]
                    env=start.call_args.kwargs["env"]
                    self.assertEqual(cmd[cmd.index("--host")+1],"127.0.0.1")
                    self.assertIn("--offline",cmd)
                    self.assertIn("--no-webui",cmd)
                    self.assertNotIn("SECRET_TEST",env)
                    key=cfg["local_headers"]["Authorization"].split()[-1]
                    self.assertNotIn(key,str(cmd)+str(env))
                    self.assertNotIn(key, cfg["local_url"])
                    keys.append(key)
                    raise KeyError("processor failed")
                self.assertFalse(cfg["local_headers"])
            self.assertNotEqual(keys[0],keys[1])
            self.assertEqual(fake.terminate.call_count,2)
            self.assertEqual(fake.wait.call_count,2)

    def test_preempted_port(self):
        fake=Mock()
        fake.poll.return_value=None
        with patch.object(ai,"_fetch",return_value=(200,b"{}")) as fetch, \
                patch.object(ai,"_owns",return_value=False),self.assertRaises(RuntimeError):
            ai._ready(fake,50012,{"Authorization":"must not leave"})
        fetch.assert_called_once_with(50012,"/health")

    def test_unprotected_endpoint(self):
        fake=Mock()
        fake.poll.return_value=None
        with patch.object(ai,"_fetch",return_value=(200,b"{}")) as fetch, \
                patch.object(ai,"_owns",return_value=True),self.assertRaises(RuntimeError):
            ai._ready(fake,50012,{"Authorization":"not allowed"})
        self.assertNotIn("not allowed",str(fetch.call_args_list))

    def test_timeout_and_exited(self):
        proc=Mock()
        proc.poll.return_value=None
        proc.wait.side_effect=[subprocess.TimeoutExpired("worker",6),-9]
        ai._stop(proc)
        proc.kill.assert_called_once()
        proc.poll.return_value=1
        ai._stop(proc)
        proc.terminate.assert_called_once()
