"""Install a pinned, user-local Qwen + llama.cpp pair without a package manager."""
import hashlib
import http.client
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import time
from urllib import request
from urllib.parse import urlsplit
import zipfile

BASE = ((Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/"Kedu")
        if os.name=="nt" else Path.home()/"Library"/"Application Support"/"課讀")/"AI"
TAG = "b13648"
REV = "bc640142c66e1fdd12af0bd68f40445458f3869b"
MODEL = "Qwen3-4B-Q4_K_M.gguf"
MODEL_URL = "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/"+REV+"/"+MODEL
SIZE = 2497280256
DIGEST = "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"
# Suffix, compressed byte count, SHA-256 of official release, SHA-256 of installed file set.
PACKAGES = {
    "darwin": ("macos-arm64.tar.gz",17904637,
               "b018aafe003acfcca9726da6322c3f16ca87c0e4416f6f271eefef20d838d94f",
               "febba3eb307c43270ebac04465dda7478a8a1c39bed8c73fc27a2a9af79b3861"),
    "win32": ("win-cpu-x64.zip",27765097,
              "7edfeb5d798100fd4ef02e4f739df2473acb46821c09a72fcd8cc6e798ba2884",
              "c20f71790e86cf3c55a2c0eaf23eb5939775b678d4171b412b5859e444c42482"),
}
CHUNK=1024*1024


def supported():
    arch=platform.machine().lower()
    return (sys.platform=="darwin" and arch=="arm64" or
            sys.platform=="win32" and arch in {"amd64","x86_64"} and sys.maxsize>2**32)


def _link(p):
    return p.is_symlink() or getattr(p,"is_junction",lambda:False)()


def _ordinary(p):
    return not _link(p) and p.is_file() and p.stat().st_nlink==1


def location():
    return BASE/("qwen3-4b-"+TAG)


def paths(folder=None):
    folder=folder or location()
    exe="llama-server.exe" if sys.platform=="win32" else "llama-server"
    return folder/MODEL,folder/"bin"/exe


def _quick(folder):
    model,exe=paths(folder)
    return (supported() and not any(_link(p) for p in (BASE.parent,BASE,folder,exe.parent))
            and _ordinary(model) and model.stat().st_size==SIZE
            and _ordinary(exe) and os.access(exe,os.X_OK))


def status():
    ok=supported()
    try:
        ready=ok and _quick(location())
    except OSError:
        ready=False
    message=("本機 AI 已安裝。啟動前會再次核對完整性。" if ready else
             "安裝時從 Hugging Face 與 GitHub 下載。請保留至少 3 GB 空間，之後可離線使用。" if ok else
             "自動安裝支援 Apple 晶片 Mac 與 Windows x64。可改用本機摘錄。")
    return dict(supported=ok,ready=ready,size="約 2.53 GB",label="Qwen3 4B",message=message)


def _check(value):
    if not value:raise RuntimeError("本機 AI 檔案未通過完整性檢查，請重新安裝。")


def _hash(p):
    _check(_ordinary(p))
    with os.fdopen(os.open(p,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0)),"rb") as f:
        before=os.fstat(f.fileno())
        result=hashlib.file_digest(f,"sha256").digest()
        after=p.lstat()
        _check(os.path.samestat(before,after) and before.st_mtime_ns==after.st_mtime_ns
               and before.st_size==after.st_size and not _link(p))
        return result


def _verify_runtime(folder,system):
    _check(folder.is_dir() and not _link(folder))
    digest=hashlib.sha256()
    for file in sorted(folder.iterdir(),key=lambda f:f.name):
        _check(file.name.isascii())
        digest.update(file.name.encode("ascii")+b"\0"+_hash(file))
    _check(digest.hexdigest()==PACKAGES[system][3])


def verify(folder=None):
    """Verify both code and data on every startup, including reused installations."""
    folder=folder or location()
    _check(_quick(folder))
    model,exe=paths(folder)
    _verify_runtime(exe.parent,sys.platform)
    _check(_hash(model).hex()==DIGEST)
    return model,exe


def _url(url):
    u=urlsplit(url)
    name=u.hostname or ""
    return (u.scheme=="https" and u.port in (None,443) and u.username is None
            and (name in {"huggingface.co","github.com","release-assets.githubusercontent.com",
                          "objects.githubusercontent.com"} or name.endswith((".hf.co",".huggingface.co"))))


class _Redirect(request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        _check(_url(newurl))
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def _download(url,path,size,digest,progress,label):
    _check(_url(url))
    client=request.build_opener(request.ProxyHandler({}),_Redirect())
    received=0
    last=-1
    with path.open("xb") as sink:
        for attempt in range(4):
            if received==size:break
            try:
                headers={"User-Agent":"Kedu/0.8","Accept-Encoding":"identity"}
                if received:headers["Range"]=f"bytes={received}-"
                with client.open(request.Request(url,headers=headers),timeout=50) as stream:
                    _check(_url(stream.geturl()))
                    if stream.status==206:
                        _check(stream.headers.get("Content-Range")==f"bytes {received}-{size-1}/{size}")
                    else:
                        _check(stream.status==200)
                        received=0
                        sink.seek(0)
                        sink.truncate()
                    length=stream.headers.get("Content-Length")
                    _check(length is None or int(length)==size-received)
                    while received<size:
                        data=stream.read(min(CHUNK,size-received))
                        if not data:break
                        sink.write(data)
                        received+=len(data)
                        percent=received*100//size
                        if percent!=last:
                            progress(f"正在下載{label} · {percent}%")
                            last=percent
                    if received==size:_check(not stream.read(1))
            except (OSError,http.client.HTTPException):
                pass
            if received!=size and attempt<3:
                progress("網路中斷，正在重試下載…")
                time.sleep(2**attempt)
        if received!=size:raise RuntimeError("無法下載本機 AI，請檢查網路後重試。")
    _check(_hash(path).hex()==digest)


def _safe_name(name):
    return re.fullmatch(r"[A-Za-z0-9][-A-Za-z0-9._]*",name) and not name.endswith(".")


def _copy(stream,folder,name,size):
    _check(_safe_name(name) and 0<size<100*CHUNK)
    target=folder/name
    with target.open("xb") as out:
        shutil.copyfileobj(stream,out,CHUNK)
    _check(target.stat().st_size==size)


def _unpack(archive,folder,system):
    """Never use extractall. Write only allowlisted flat files, no links or tools."""
    folder.mkdir(mode=0o700)
    if system=="win32":
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                name=member.filename
                _check(_safe_name(name) and not stat.S_ISLNK(member.external_attr >> 16))
                if re.fullmatch(r"(?:ggml[-a-z0-9]*|libomp|mtmd|llama|llama-common|llama-server-impl)\.dll|llama-server\.exe|LICENSE-LLVM-OpenMP",name):
                    with z.open(member) as stream:
                        _copy(stream,folder,name,member.file_size)
    else:
        prefix="llama-"+TAG
        with tarfile.open(archive,"r:gz") as z:
            for member in z:
                if member.isdir() and member.name==prefix:continue
                parent,_,name=member.name.partition("/")
                _check(parent==prefix and _safe_name(name))
                if member.issym():
                    _check(_safe_name(member.linkname))
                    continue
                _check(member.isfile())
                if re.fullmatch(r"lib[-a-z]+\.1\.[23]\.0\.dylib|libllama-server-impl\.dylib|LICENSE|llama-server",name):
                    # Materialize each real library at its install-name, no symlinks.
                    name=re.sub(r"\.1\.[23]\.0\.dylib$",".1.dylib",name)
                    with z.extractfile(member) as stream:
                        _copy(stream,folder,name,member.size)
    _verify_runtime(folder,system)
    if system=="darwin":(folder/"llama-server").chmod(0o700)


def _install(progress):
    if not supported():raise RuntimeError(status()["message"])
    dest=location()
    _check(not any(_link(p) for p in (BASE.parent,BASE,dest)))
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    if dest.exists():
        _check(dest.is_dir())
        progress("正在核對已安裝的模型與程式…")
        try:
            verify()
            return status()
        except (RuntimeError,OSError):
            progress("檔案不完整，將保留舊檔並重新安裝。")
    if shutil.disk_usage(BASE).free<3_000_000_000:
        raise RuntimeError("可用空間不足，請先保留至少 3 GB。")
    suffix,n,digest,_=PACKAGES[sys.platform]
    url=f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/llama-{TAG}-bin-{suffix}"
    with tempfile.TemporaryDirectory(prefix=".kedu-",dir=BASE) as work:
        tmp=Path(work)
        stage=tmp/"new"
        stage.mkdir(mode=0o700)
        _download(url,tmp/"package",n,digest,progress,"推論程式")
        _unpack(tmp/"package",stage/"bin",sys.platform)
        _download(MODEL_URL,stage/MODEL,SIZE,DIGEST,progress,"Qwen3 4B")
        progress("核對模型及推論程式…")
        verify(stage)
        _check(not _link(dest))
        backup=None
        if dest.exists():
            backup=BASE/("previous-"+tmp.name)
            dest.rename(backup)
        try:
            stage.rename(dest)
        except OSError:
            if backup:backup.rename(dest)
            raise
    progress("本機 AI 安裝完成。")
    return status()


def install(progress=lambda message:None):
    """Run under the desktop app's exclusive claim. No course data is read here."""
    try:
        return _install(progress)
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError("本機 AI 安裝未完成，請檢查網路、磁碟與資料夾權限。") from None
