"""Validate explicit download buttons and save eligible attachments."""
from pathlib import Path
from urllib.parse import urlsplit
import json, os, re, tempfile, time
from media_tw import EXTENSIONS, youtube_url, MediaError

URL="https://elearn2.fju.edu.tw/"
def file_kind(name,kind):
    suffix=Path(name).suffix.lower()
    if suffix in ('.srt','.vtt','.webvtt'):return suffix
    if kind=='參考檔案' and suffix in ('.pdf','.pptx','.ppt'):return suffix
    if kind in ('線上連結','影音教材','錄播教材','錄播','互動教材','影音','線上影片') and suffix in EXTENSIONS:return suffix
    raise ValueError("不支援此附件格式")

def save_download(d,folder,aid,kind):
    """Use a normal browser download event only, never a player stream URL."""
    if not re.fullmatch(r"\d{1,12}",aid): raise ValueError("活動編號不正確")
    suffix=file_kind(d.suggested_filename,kind)
    if folder.is_symlink():raise ValueError("禁止符號連結")
    folder.mkdir(exist_ok=True,parents=True)
    dest=folder/(aid+suffix)
    if dest.exists():return False
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        tmp=Path(scratch)/("copy"+suffix)
        d.save_as(str(tmp))
        if not 0<tmp.stat().st_size<=800*1024**2:raise ValueError("下載大小不符")
        with tmp.open("rb") as f:
            header=f.read(96).strip().lower()
            if header.startswith((b"<",b"{",b"#extm3u",b"ffconcat",b"[playlist]")) or (suffix==".pdf" and not header.startswith(b"%pdf-")):
                raise ValueError("下載內容不是教材")
            if suffix==".pptx" and not header.startswith(b"pk\x03\x04"):
                raise ValueError("不是標準的 PowerPoint 簡報或需解密。")
            if suffix==".ppt" and not header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
                raise ValueError("不是標準的 PowerPoint 二進位簡報。")
        tmp.chmod(0o600)
        os.link(tmp,dest)
    return True

def explicit_download(href,label,has_download=False):
    """Only a normal, explicit download action on the school's own attachment."""
    from urllib.parse import urljoin
    try:
        dest=urlsplit(urljoin(URL,href))
        on_site=(href and dest.scheme=="https" and dest.hostname in
                 {"elearn2.fju.edu.tw","mediaelearn2.fju.edu.tw"}
                 and not dest.username and not dest.password and dest.port in (None,443))
        return bool(on_site and (has_download or re.fullmatch(
            r"下載(?:檔案|附件|字幕|影片)?|Download(?: file| attachment| captions| video)?",label.strip(),re.I)))
    except ValueError:return False

