"""Private, short-lived llama.cpp process for previously installed Mac models."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import secrets
import socket
import subprocess
import sys
import tempfile
import time

SERVER = Path("/opt/homebrew/bin/llama-server")
MODEL = Path.home()/"Library"/"Application Support"/"課讀"/"AI"/"qwen2.5-3b-instruct-q4_k_m.gguf"
SIZE = 2104932768
DIGEST = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"
HOST = "127.0.0.1"
_ENV = {"PATH":"/usr/bin:/bin:/usr/sbin:/sbin", "LANG":"en_US.UTF-8",
        "HF_HUB_OFFLINE":"1", "HF_HUB_DISABLE_TELEMETRY":"1"}


def available():
    """Fast UI check. A full file check is always required before execution."""
    try:
        return (sys.platform=="darwin" and platform.machine()=="arm64"
                and SERVER.is_file() and os.access(SERVER, os.X_OK)
                and not MODEL.parent.is_symlink() and not MODEL.is_symlink()
                and MODEL.is_file() and MODEL.stat().st_size==SIZE)
    except OSError:
        return False


def _verify():
    if not available():
        raise RuntimeError("本機 AI 需要 Apple 晶片 Mac、llama-server 與完整的指定模型。")
    with os.fdopen(os.open(MODEL, os.O_RDONLY | os.O_NOFOLLOW), "rb") as file:
        before=os.fstat(file.fileno())
        if (before.st_size!=SIZE or hashlib.file_digest(file,"sha256").hexdigest()!=DIGEST
                or not os.path.samestat(before, MODEL.lstat())
                or MODEL.stat().st_mtime_ns!=before.st_mtime_ns):
            raise RuntimeError("模型檔未通過驗證，已停止載入。")


def _port():
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
        sock.bind((HOST,0))
        return sock.getsockname()[1]


def _owns(pid,port):
    # A process racing the ephemeral port must never receive notes or the key.
    info=subprocess.run(["/usr/sbin/lsof","-nP","-a","-p",str(pid),"-iTCP",
                         "-sTCP:LISTEN","-Fn"],env=_ENV,timeout=4,
                        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    return (info.returncode==0 and [v for v in info.stdout.splitlines() if v.startswith(b"n")]
            ==[f"n{HOST}:{port}".encode("ascii")])


def _fetch(port,path,method="GET",headers=None):
    connection=http.client.HTTPConnection(HOST,port,timeout=1.5)
    try:
        connection.request(method,path,b"{}" if method=="POST" else None,headers or {})
        resp=connection.getresponse()
        return resp.status,resp.read(65536)
    finally:
        connection.close()


def _ready(proc,port,headers):
    deadline=time.monotonic()+95
    while time.monotonic()<deadline:
        if proc.poll() is not None:
            break
        try:
            status,_=_fetch(port,"/health")
            if status==200:
                if not _owns(proc.pid,port) or proc.poll() is not None:
                    break
                if _fetch(port,"/v1/chat/completions","POST")[0] not in (401,403):
                    break
                status,data=_fetch(port,"/v1/models",headers=headers)
                if status==200 and any(item.get("id")=="kedu" for item in json.loads(data)["data"]):
                    return
                break
        except (OSError,http.client.HTTPException):
            pass
        time.sleep(.25)
    raise RuntimeError("本機 AI 未正常啟動，請確認模型與 llama-server 版本。")


def _stop(proc):
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=6)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


@contextmanager
def session(progress=lambda text:None):
    """Never export the API key via a process argument, log, environment or disk."""
    progress("正在核對本機 AI 模型…")
    _verify()
    port=_port()
    key=secrets.token_urlsafe(32)
    headers={"Authorization":"Bearer "+key}
    progress("正在啟動本機 AI…")
    with tempfile.TemporaryDirectory(prefix="kedu-ai-") as work:
        # An inherited pipe carries one ephemeral line. No persistent key file.
        read_fd,write_fd=os.pipe()
        try:
            with os.fdopen(write_fd,"wb") as sink:
                sink.write(key.encode("ascii")+b"\n")
            proc=subprocess.Popen([
                str(SERVER),"--host",HOST,"--port",str(port),"-c","8192","-np","1",
                "-a","kedu","-m",str(MODEL),"--offline","--no-webui","--no-slots",
                "--no-agent","--no-ui-mcp-proxy","--cors-origins","localhost",
                "--no-cors-credentials","--log-disable","--api-key-file",f"/dev/fd/{read_fd}"],
                pass_fds=(read_fd,),cwd=work,env={**_ENV,"HOME":work,"TMPDIR":work},
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        finally:
            os.close(read_fd)
        try:
            _ready(proc,port,headers)
            yield {"local_url":f"http://{HOST}:{port}/v1/chat/completions",
                   "local_headers":headers}
        finally:
            headers.clear()
            _stop(proc)
