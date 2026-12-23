"""Private, short-lived llama.cpp process for verified Windows and Mac models."""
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

import model_install_tw as installer

SERVER = Path("/opt/homebrew/bin/llama-server")
MODEL = Path.home()/"Library"/"Application Support"/"課讀"/"AI"/"qwen2.5-3b-instruct-q4_k_m.gguf"
SIZE = 2104932768
DIGEST = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"
HOST = "127.0.0.1"
_ENV = {"PATH":"/usr/bin:/bin:/usr/sbin:/sbin", "LANG":"en_US.UTF-8",
        "HF_HUB_OFFLINE":"1", "HF_HUB_DISABLE_TELEMETRY":"1"}


def available():
    """Fast UI check. A full file check is always required before execution."""
    if installer.status()["ready"]:return True
    try:
        return (sys.platform=="darwin" and platform.machine()=="arm64"
                and SERVER.is_file() and os.access(SERVER, os.X_OK)
                and not MODEL.parent.is_symlink() and not MODEL.is_symlink()
                and MODEL.is_file() and MODEL.stat().st_size==SIZE)
    except OSError:
        return False


def _verify():
    if installer.location().exists() or installer.location().is_symlink():
        return installer.verify()
    if not available():
        raise RuntimeError("請先在本機安裝 AI 模型及推論程式。")
    with os.fdopen(os.open(MODEL, os.O_RDONLY | os.O_NOFOLLOW), "rb") as file:
        before=os.fstat(file.fileno())
        if (before.st_size!=SIZE or hashlib.file_digest(file,"sha256").hexdigest()!=DIGEST
                or not os.path.samestat(before, MODEL.lstat())
                or MODEL.stat().st_mtime_ns!=before.st_mtime_ns):
            raise RuntimeError("模型檔未通過驗證，已停止載入。")
    return MODEL,SERVER


def _port():
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
        sock.bind((HOST,0))
        return sock.getsockname()[1]


def _windows_owns(pid,port):
    """Check the listening endpoint with the Windows IP Helper API."""
    import ctypes as c
    import struct
    query=c.WinDLL("iphlpapi").GetExtendedTcpTable
    count=c.c_ulong()
    family=socket.AF_INET
    # TCP_TABLE_OWNER_PID_LISTENER. The first call returns ERROR_INSUFFICIENT_BUFFER.
    if query(None,c.byref(count),False,family,3,0)!=122 or not 4<=count.value<=16*1024**2:
        return False
    data=c.create_string_buffer(count.value)
    if query(data,c.byref(count),False,family,3,0)!=0:
        return False
    entries=struct.unpack_from("<I",data)[0]
    if 4+entries*24>len(data):return False
    sockets=[]
    for index in range(entries):
        # MIB_TCPROW_OWNER_PID contains six DWORDs. Address and port use network order.
        _,addr,local,_,_,owner=struct.unpack_from("<I4s4sIII",data,4+24*index)
        if owner==pid:sockets.append((socket.inet_ntoa(addr),int.from_bytes(local[:2],"big")))
    return sockets==[(HOST,port)]


def _spawn_windows(command,key,work):
    """One local named pipe. Send the ephemeral key only to this process's child."""
    import ctypes as c
    import ctypes.wintypes as w
    dll=c.WinDLL("kernel32",use_last_error=True)
    create=dll.CreateNamedPipeW
    create.argtypes=[w.LPCWSTR]+[w.DWORD]*6+[w.LPVOID]
    create.restype=w.HANDLE
    pipe=r"\\.\pipe\KeduAI-"+secrets.token_hex(20)
    # Outbound, first instance, non-blocking connect, reject network clients.
    handle=w.HANDLE(create(pipe,0x80002,0x09,1,4096,0,0,None))
    if handle.value==c.c_void_p(-1).value:
        raise RuntimeError("無法建立本機 AI 的私密連線。")
    proc=None
    try:
        root=os.environ.get("SystemRoot",r"C:\Windows")
        env={"SystemRoot":root,"WINDIR":root,"PATH":str(Path(root)/"System32"),
             "TEMP":work,"TMP":work,"USERPROFILE":work,"HOME":work,
             "HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1"}
        proc=subprocess.Popen([*command,pipe],cwd=work,env=env,
                              creationflags=subprocess.CREATE_NO_WINDOW,
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        until=time.monotonic()+20
        while proc.poll() is None and time.monotonic()<until:
            # A nonblocking pipe can report initial availability before a peer
            # connects. Verify the actual client PID before handing out the key.
            connected=dll.ConnectNamedPipe(handle,None)
            if not connected and c.get_last_error() not in (535,536):break
            peer=w.ULONG()
            if dll.GetNamedPipeClientProcessId(handle,c.byref(peer)) and peer.value:
                if peer.value!=proc.pid:break
                raw=key.encode("ascii")+b"\n"
                size=w.DWORD()
                if dll.WriteFile(handle,raw,len(raw),c.byref(size),None) and size.value==len(raw):
                    return proc
                break
            time.sleep(.025)
        raise RuntimeError("本機 AI 無法安全啟動，請檢查 Windows 執行環境。")
    except BaseException:
        if proc is not None:_stop(proc)
        raise
    finally:
        dll.CloseHandle(handle)


def _spawn(command,key,work):
    if os.name=="nt":return _spawn_windows(command,key,work)
    read_fd,write_fd=os.pipe()
    try:
        with os.fdopen(write_fd,"wb") as sink:
            sink.write(key.encode("ascii")+b"\n")
        return subprocess.Popen([*command,f"/dev/fd/{read_fd}"],pass_fds=(read_fd,),cwd=work,
            env={**_ENV,"HOME":work,"TMPDIR":work},
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    finally:
        os.close(read_fd)


def _owns(pid,port):
    if os.name=="nt":return _windows_owns(pid,port)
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
    model,server=_verify()
    port=_port()
    key=secrets.token_urlsafe(32)
    headers={"Authorization":"Bearer "+key}
    progress("正在啟動本機 AI…")
    with tempfile.TemporaryDirectory(prefix="kedu-ai-") as work:
        command=[str(server),"--host",HOST,"--port",str(port),"-c","8192","-np","1",
                 "-a","kedu","-m",str(model),"--offline","--no-webui","--no-slots",
                 "--no-agent","--no-ui-mcp-proxy","--cors-origins","localhost",
                 "--no-cors-credentials","--log-disable"]
        if model!=MODEL:
            command.extend(["--reasoning","off","--chat-template-kwargs",'{"enable_thinking":false}'])
        proc=_spawn([*command,"--api-key-file"],key,work)
        try:
            _ready(proc,port,headers)
            yield {"local_url":f"http://{HOST}:{port}/v1/chat/completions",
                   "local_headers":headers}
        finally:
            headers.clear()
            _stop(proc)
