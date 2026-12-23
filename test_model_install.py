"""Offline tests by default. Call live() explicitly on a clean release runner."""
from pathlib import Path
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import tarfile
import zipfile

packaged=Path(sys.executable).parent/"core"
sys.path.insert(0,str(packaged if (packaged/"model_install_tw.py").is_file() else Path(__file__).resolve().parent/"core"))
import model_install_tw as m
import managed_ai_tw as ai


def live(root=None):
    """Exercise the real public downloads and a private, schema-constrained chat."""
    import smart_tw as s
    if root is None:
        with tempfile.TemporaryDirectory() as folder:
            return live(Path(folder)/"AI")
    def progress(text):
        if not text.endswith("%") or text.endswith("0%"):print(text,flush=True)
    with patch.object(m,"BASE",Path(root)):
        status=m.install(progress)
        assert status["ready"] and ai.available()
        with patch.object(m,"_download",side_effect=AssertionError("unexpected second download")):
            assert m.install(progress)["ready"]
        with ai.session(progress) as cfg:
            original=s._post
            def local_only(url,payload,headers):
                assert url==cfg["local_url"] and headers==cfg["local_headers"]
                response=original(url,payload,headers)
                message=response["choices"][0]["message"]
                assert not message.get("reasoning_content") and "<think>" not in message["content"]
                return response
            source=[["p.1","短期記憶的容量有限，需要把資訊分組。分組可以幫助記憶。"]]
            with patch.object(s,"_post",side_effect=local_only):
                data=s._ask("llama.cpp",cfg,json.dumps([[1,*source[0]]],ensure_ascii=False))
            assert data["points"] and data["quiz"]
            assert all(item["refs"]==[1] or set(item["refs"])=={1} for item in data["points"]+data["quiz"])
            print("Verified model, local authentication, JSON references and disabled reasoning.",flush=True)
        assert not cfg["local_headers"]


class Stream(io.BytesIO):
    def __init__(self,data,status=200,content_range=None):
        super().__init__(data)
        self.status=status
        self.headers={"Content-Range":content_range}
    def geturl(self):return m.MODEL_URL


class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(m,"BASE",self.tmp/"AI"))
        self.client=self.enterContext(patch.object(m.request,"build_opener")).return_value
        self.enterContext(patch.object(m.time,"sleep"))
        self.saved=self.tmp/"package"

    def fetch(self):
        m._download(m.MODEL_URL,self.saved,4,hashlib.sha256(b"good").hexdigest(),lambda text:None,"測試")

    def test_redirect_origin(self):
        for url in ("http://github.com/","https://github.com.evil.invalid",
                    "https://user:pass@huggingface.co/file","https://localhost/"):
            with self.assertRaises(RuntimeError):
                m._Redirect().redirect_request(None,None,302,"",None,url)
        self.assertTrue(m._url("https://us.aws.cdn.hf.co/blob"))

    def test_resume_and_hash(self):
        self.client.open.side_effect=[Stream(b"go"),Stream(b"od",206,"bytes 2-3/4")]
        self.fetch()
        self.assertEqual(self.saved.read_bytes(),b"good")
        self.assertEqual(self.client.open.call_args.args[0].get_header("Range"),"bytes=2-")

    def test_restart_if_range_ignored(self):
        self.client.open.side_effect=[Stream(b"go"),Stream(b"good")]
        self.fetch()
        self.assertEqual(self.saved.read_bytes(),b"good")

    def test_reject_bad_stream(self):
        for replies in [[Stream(b"good!")],[Stream(b"bad!")],[Stream(b"go"),Stream(b"od",206,"bytes 1-2/4")]]:
            self.client.open.side_effect=replies
            with self.assertRaises(RuntimeError):self.fetch()
            self.saved.unlink(missing_ok=True)

    def test_unsafe_members(self):
        for system in ("win32","darwin"):
            if system=="win32":
                with zipfile.ZipFile(self.saved,"w") as z:z.writestr("../llama-server.exe",b"bad")
            else:
                with tarfile.open(self.saved,"w:gz") as tar:
                    info=tarfile.TarInfo("llama-"+m.TAG+"/libllama.dylib")
                    info.type=tarfile.SYMTYPE
                    info.linkname="../../outside"
                    tar.addfile(info)
            with self.assertRaises(RuntimeError):m._unpack(self.saved,self.tmp/system,system)
            self.assertFalse((self.tmp/"llama-server.exe").exists())

    def test_unsupported_and_low_disk(self):
        with patch.object(m,"supported",return_value=False):
            self.assertFalse(m.status()["supported"])
            with self.assertRaises(RuntimeError):m.install()
        with patch.object(m,"supported",return_value=True),patch.object(m.shutil,"disk_usage") as disk:
            disk.return_value.free=42
            with self.assertRaisesRegex(RuntimeError,"3 GB"):m.install()
        self.client.open.assert_not_called()

    def test_existing_install_reuse_and_tamper(self):
        folder=m.location()
        model,exe=m.paths(folder)
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"engine")
        exe.chmod(0o700)
        model.write_bytes(b"model")
        hashfile=hashlib.sha256(exe.name.encode()+b"\0"+hashlib.sha256(b"engine").digest()).hexdigest()
        with patch.object(m,"supported",return_value=True),patch.object(m,"SIZE",5),\
             patch.object(m,"DIGEST",hashlib.sha256(b"model").hexdigest()),\
             patch.dict(m.PACKAGES,{sys.platform:("dummy",6,"digest",hashfile)}):
            self.assertTrue(m.install()["ready"])
            self.client.open.assert_not_called()
            untrusted=exe.parent/"extra.dll"
            untrusted.write_bytes(b"unknown")
            with self.assertRaises(RuntimeError):m.verify()
            untrusted.unlink()
            exe.write_bytes(b"eng1ne")
            with self.assertRaises(RuntimeError):m.verify()
            exe.write_bytes(b"engine")
            model.write_bytes(b"modEl")
            with self.assertRaises(RuntimeError):m.verify()
            with patch.object(m,"_download",side_effect=OSError("private URL")):
                with self.assertRaisesRegex(RuntimeError,"安裝未完成"):m.install()
            self.assertEqual(model.read_bytes(),b"modEl")

    @unittest.skipIf(os.name=="nt","Windows uses reparse point checks")
    def test_symlink_base(self):
        m.BASE.symlink_to(self.tmp,target_is_directory=True)
        with patch.object(m,"supported",return_value=True),self.assertRaises(RuntimeError):
            m.install()
        self.client.open.assert_not_called()


if __name__=="__main__":unittest.main()
