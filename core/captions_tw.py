"""Purely offline UTF-8 SRT and WebVTT imports. No URL, ASR, or media fetch."""
from html import unescape
import os
from pathlib import Path
import re
import stat
from media_tw import MAX_SECONDS, MediaError, _normalize, _save

LIMIT = 4 * 1024 * 1024
EXTENSIONS = {".srt", ".vtt", ".webvtt"}


def nonlocal_path(path):
    drive=os.name=="nt" and re.fullmatch(r"[a-zA-Z]:[\\/][^:]*",str(path))
    return not drive and re.match(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|\\\\)", str(path))


def _read(source):
    if nonlocal_path(source):
        raise MediaError("字幕只接受本機檔案")
    path = Path(source).expanduser()
    ext = path.suffix.lower()
    if ext not in EXTENSIONS or ".." in path.parts or path.is_symlink():
        raise MediaError("請提供本機 SRT 或 WebVTT 一般檔案")
    try:
        if not path.is_file():
            raise MediaError("找不到本機字幕檔")
        fd = os.open(path, os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_NONBLOCK",0))
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= LIMIT:
                raise MediaError("字幕須為非空的一般檔案，最大 4 MiB")
            data = stream.read(LIMIT+1)
        if len(data)>LIMIT or b"\0" in data:
            raise MediaError("字幕大小或格式錯誤")
        text = data.decode("utf-8-sig").replace("\r\n","\n").replace("\r","\n")
    except (OSError, UnicodeError) as exc:
        raise MediaError("字幕讀取錯誤，請提供 UTF-8 編碼") from exc
    return text.strip(), ext != ".srt"


def _time(value, vtt):
    pattern = (r"(?:([0-9]{2,4}):)?" if vtt else r"([0-9]{2}):")
    pattern += r"([0-5][0-9]):([0-5][0-9])" + (r"\." if vtt else r"[,.]") + r"([0-9]{3})"
    match = re.fullmatch(pattern,value)
    if not match:
        raise MediaError("字幕時間碼格式錯誤")
    h,m,s,ms = map(int,match.groups("0"))
    return ((h*60+m)*60+s)*1000+ms


def _parse(text,vtt):
    blocks = re.split(r"\n(?:[ \t]*\n)+",text)
    if vtt:
        header = blocks.pop(0)
        if not re.match(r"^WEBVTT(?:[ \t\n]|$)",header) or "-->" in header:
            raise MediaError("WebVTT 標頭格式錯誤")
    items = []
    prev = -1
    for block in blocks:
        lines = block.splitlines()
        if vtt and re.match(r"^(?:NOTE|STYLE|REGION)(?:\s|$)",lines[0]):
            continue
        if "-->" not in lines[0]:
            if not vtt and not lines[0].strip().isdigit():
                raise MediaError("SRT 段號格式錯誤")
            lines.pop(0)
        if len(lines)<2:
            raise MediaError("字幕缺文字或時間碼")
        row = lines.pop(0).split()
        if len(row)<3 or row[1]!="-->" or (not vtt and len(row)!=3):
            raise MediaError("字幕時間列格式錯誤")
        start,end = (_time(row[i],vtt) for i in (0,2))
        if not prev<=start<end<=MAX_SECONDS*1000:
            raise MediaError("字幕時間順序不符、起迄顛倒或超過三小時")
        prev = start
        body = " ".join(lines)
        if "-->" in body or len(body)>16384:
            raise MediaError("字幕分段或長度不符")
        body = unescape(re.sub(r"<[^>\n]{1,512}>","",body)).strip()
        if not body:
            raise MediaError("字幕缺少可辨識文字")
        # Keep overlapping text together when it cannot fit a distinct cue.
        if items and end <= items[-1]["end_ms"]:
            items[-1]["text"] += " "+body
        else:
            items.append({"start":start/1000,"end":end/1000,"end_ms":end,"text":body})
        if len(items)>30000:
            raise MediaError("字幕段數過多")
    if not items:
        raise MediaError("沒有字幕內容")
    duration = items[-1]["end"]
    return _normalize(items,duration+1e-7),duration


def process(source, out):
    """Import local captions. Duration is the last cue end, not a video probe."""
    dest = Path(out).expanduser()
    if dest.is_symlink() or nonlocal_path(out) or ".." in dest.parts:
        raise MediaError("字幕輸出位置必須是本機資料夾")
    if (dest/"subtitles.srt").resolve() == Path(source).expanduser().resolve():
        raise MediaError("字幕輸入與輸出路徑相同")
    segments,duration = _parse(*_read(source))
    text = "".join(s["text"] for s in segments)
    lang = "zh" if re.search(r"[\u3400-\u9fff]",text) else "und"
    result = {"segments":segments,"duration":duration,"slides":[],"ocr":"本機字幕，無影像軌",
              "model":"captions","language":lang}
    _save(dest,result)
    return result

