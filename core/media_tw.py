"""Local, authorized media files only. No remote media or browser state.

process(url_or_local_path, out) returns and atomically publishes media.json last.
Source media, samples and MLX working files live only in per-call scratch space.
"""
from __future__ import annotations
import contextlib
try:
    import fcntl
except ImportError:
    from windows_tw import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

BASE_PYTHON = str(Path(sys.executable).with_name("python.exe")) if os.name=="nt" else sys.executable
MAC = sys.platform=="darwin"
if MAC:
    MODEL_NAME="mlx-community/whisper-base-mlx"
else:
    import windows_tw
    MODEL_NAME=windows_tw.MODEL
BIN = str(Path(__file__).resolve().parents[1] / "bin") + "/"
MAX_SECONDS = 10800
MIN_DISK = 6 * 1024**3
MAX_FRAMES = 180
WAVE_CHUNK = 480
EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".mp3", ".wav", ".m4a",
              ".mpg", ".mpeg", ".flac", ".ogg", ".opus", ".aac", ".ts", ".avi"}
ENV = {**os.environ, "HF_HUB_OFFLINE": "1", "OMP_NUM_THREADS": "1",
       "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
       "PATH": BIN + ":/usr/bin:/bin:/usr/sbin:/sbin",
       "PYTHONNOUSERSITE":"1", "PYTHONDONTWRITEBYTECODE":"1"}


class MediaError(RuntimeError):
    """Retryable failure. Never publish an incomplete transcript as finished."""


class IncompleteMedia(MediaError):
    """Published and decoded lengths disagree. Retry in a fresh scratch folder."""


def _disk(folder):
    if shutil.disk_usage(folder).free < MIN_DISK:
        raise MediaError("可用空間不足 6 GiB，暫停影音處理")


def native_command(args):
    if MAC:
        return ["/usr/bin/nice","-n","12",*map(str,args)]
    command=[str(a) for a in args]
    if command[0]==BIN+"ffmpeg":
        import imageio_ffmpeg
        command[0]=imageio_ffmpeg.get_ffmpeg_exe()
    elif command[0]==BIN+"yt-dlp":
        command[:1]=[BASE_PYTHON,"-X","utf8","-B","-m","yt_dlp"]
    return command


def portable_env():
    # Avoid propagating AI, SMTP or CI keys to decoders or ASR workers.
    safe={"PATH","HOME","USERPROFILE","SYSTEMROOT","WINDIR","APPDATA","LOCALAPPDATA",
          "PROGRAMFILES","PROGRAMFILES(X86)","TEMP","TMP","TMPDIR","SYSTEMDRIVE",
          "LANG","LC_ALL","SSL_CERT_FILE","REQUESTS_CA_BUNDLE","HF_HOME","HF_HUB_CACHE"}
    out={k:v for k,v in os.environ.items() if k.upper() in safe}
    out.update(PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1",
               HF_HUB_DISABLE_TELEMETRY="1",HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
               HF_HUB_DISABLE_XET="1",OMP_NUM_THREADS="1",MKL_NUM_THREADS="1")
    if os.name=="nt":
        out["HF_HUB_OFFLINE"]="1"
    return out


def _run(args, cwd, timeout):
    _disk(cwd)
    # Kill native subprocesses and their ffmpeg children together on timeout.
    opts={"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {"start_new_session":True}
    with subprocess.Popen(native_command(args), cwd=cwd, **opts,
                          env=ENV if MAC else portable_env(), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    stdout, stderr = p.communicate(timeout=min(3, max(.01, deadline - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    _disk(cwd)
                    if time.monotonic() >= deadline:
                        raise MediaError(f"{Path(args[0]).name} 處理逾時")
        finally:
            if p.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    if os.name=="nt": p.kill()
                    else: os.killpg(p.pid, signal.SIGKILL)
                p.wait()
        if p.returncode:
            tail = (stderr.decode("utf-8", "replace").strip().splitlines() or [""])[-1]
            tail = re.sub(r"https?://\S+", "[URL]", tail)
            raise MediaError(f"{Path(args[0]).name} ({p.returncode}) {tail[:220]}")
    return stdout.decode("utf-8", "replace")


def youtube_url(source):
    """Canonicalize an activity link for display only. Never fetch the video."""
    u = urlsplit(str(source))
    if not u.scheme and not u.netloc:
        return None
    if u.scheme != "https" or u.username or u.password or u.port:
        raise MediaError("只接受 HTTPS YouTube 或本機檔案")
    parts = u.path.strip("/").split("/")
    vid = ""
    if u.hostname == "youtu.be" and len(parts) == 1:
        vid = parts[0]
    elif u.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com",
                        "www.youtube-nocookie.com", "youtube-nocookie.com"}:
        if u.path == "/watch":
            vid = parse_qs(u.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in {"embed", "shorts", "live"}:
            vid = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        raise MediaError("不支援這個影音連結，請提供正式 YouTube 影片或授權本機檔案")
    return "https://www.youtube.com/watch?v=" + vid


def _acquire(source, tmp):
    """An activity ID or a public URL is never permission to copy media."""
    raw = str(source)
    drive=os.name=="nt" and re.fullmatch(r"[a-zA-Z]:[\\/][^:]*",raw)
    if not drive and (urlsplit(raw).scheme or raw.startswith(("//","\\\\"))):
        raise MediaError("僅處理平台開放下載或已取得授權的本機影音檔")
    path = Path(raw).expanduser()
    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in EXTENSIONS:
        raise MediaError("不支援這個本機影音檔")
    with path.open("rb") as stream:
        header = stream.read(256).lstrip(b"\xef\xbb\xbf \t\n\r").lower()
    if not header or header.startswith((b"#extm3u", b"ffconcat", b"<", b"{", b"[playlist]")):
        raise MediaError("請提供影音原檔，不能使用播放清單或網頁")
    return path.resolve(strict=True), None


def _probe(path, tmp):
    import av
    with av.open(str(path),options={"protocol_whitelist":"file,pipe","format_whitelist":
            "wav,mp3,ogg,flac,aac,mov,mp4,m4a,3gp,3g2,mj2,mpeg,mpegts,avi,matroska,webm"}) as ctx:
        if not ctx.streams.audio:
            raise IncompleteMedia("音軌不存在")
        st=ctx.streams.audio[0]
        dur=float(st.duration*st.time_base) if st.duration else float(ctx.duration or 0)/av.time_base
        if not 0 < dur <= MAX_SECONDS+1:
            raise MediaError("無效的影音長度或超出三小時")
        return dur, bool(ctx.streams.video)


def model_path():
    local = Path(__file__).resolve().parent / "models" / "whisper-base-mlx"
    if ((local / "weights.npz").stat().st_size == 143724204
            and (local / "config.json").stat().st_size == 262):
        return local


def _asr_worker():
    # The parent independently enforces process timeout and available storage.
    if not MAC:return windows_tw.asr_worker()
    import mlx.core as mx
    mx.set_cache_limit(64 * 1024**2)
    mx.set_memory_limit(900 * 1024**2)
    import mlx_whisper
    from opencc import OpenCC
    convert = OpenCC("s2t").convert
    model = model_path()
    if model is None:
        raise MediaError("請先準備本機 MLX Whisper Base 模型")
    import wave
    segments = []
    offset = 0.
    for audio in sorted(Path.cwd().glob("audio-*.wav")):
        with wave.open(str(audio)) as w:
            length = w.getnframes() / w.getframerate()
        result = mlx_whisper.transcribe(str(audio), path_or_hf_repo=str(model), language="zh",
                    temperature=0.0, word_timestamps=True, verbose=None,
                    condition_on_previous_text=False)
        for seg in result["segments"]:
            text = convert(seg["text"].strip())
            start, end = max(0, float(seg["start"])), min(length, float(seg["end"]))
            if not text or not start < end:
                continue
            segments.append({"start": round(start+offset, 3), "end": round(end+offset, 3),
                             "text": text})
        offset += length
        mx.clear_cache()
    print(json.dumps(segments, ensure_ascii=False), flush=True)


def _check_length(actual, expected, stage):
    if expected and (actual is None or not expected*.97 - .5 <= actual <= expected*1.03 + .5):
        raise IncompleteMedia(f"{stage}長度不符（{actual}s，預期 {expected:.2f}s）")


def _asr(path, duration, tmp, expected=None):
    _run([BIN+"ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-protocol_whitelist",
          "file,pipe", "-threads", "1", "-i", path, "-map", "0:a:0", "-vn", "-ar", "16000",
          "-ac", "1", "-c:a", "pcm_s16le", "-f", "segment", "-segment_time", str(WAVE_CHUNK),
          "-reset_timestamps", "1", "-n", "audio-%04d.wav"], tmp, 300)
    import wave
    length = 0.
    for part in sorted(tmp.glob("audio-*.wav")):
        with wave.open(str(part)) as wf:
            length += wf.getnframes() / wf.getframerate()
    _check_length(length, duration, "解碼音訊與音軌")
    _check_length(length, expected, "解碼音訊與原影片")
    output = _run([BASE_PYTHON, "-B", Path(__file__).resolve(), "--asr"], tmp,
                  min(3600, 480 + duration*.65))
    segments = json.loads(output.strip().splitlines()[-1])
    return _normalize(segments, length), length


def _normalize(segments, length):
    clean = []
    last = 0
    for seg in segments:
        start = max(last, int(round(seg["start"]*1000)))
        end = min(round(seg["end"]*1000), math.floor(length*1000))
        text = " ".join(seg["text"].split()).replace("-->", "→")
        if start < end and text:
            clean.append({"start":start/1000, "end":end/1000, "text":text})
            last = end
    if not clean:
        raise MediaError("Whisper 沒有辨識出可用語音")
    return clean


def _ocr(frames, tmp):
    if not MAC:return [""]*len(frames),"無影格文字辨識，使用講義文字"
    result = _run([BIN+"recognize", *frames], tmp, 100+3*len(frames))
    rows = ["\n".join(json.loads(line)) for line in result.splitlines()]
    if len(rows)!=len(frames):
        raise MediaError("辨識的影格數不符")
    return rows,"Vision"


def _compact(slides):
    """Remove adjacent repeated slides but keep incremental concepts."""
    clean, previous = [], set()
    for slide in slides:
        content = "\n".join(" ".join(line.split()) for line in slide["text"].splitlines()
                            if line.strip())[:3500]
        norm = "".join(re.findall(r"\w", content.lower()))
        if len(norm) < 5:
            continue
        grams = {norm[i:i+3] for i in range(len(norm)-2)}
        if previous and len(previous & grams) / len(previous | grams) > .77:
            continue
        previous = grams
        clean.append({"start": slide["start"], "text": content})
    return clean


def _slides(path, duration, tmp):
    # Time-base 1:2 means filename numbers are half-second PTS, not frame ordinals.
    # Keep a periodic fallback in case the slide transition is too faint to detect.
    stride = max(2, math.ceil(duration/900))
    sample = f"fps=1/{stride},scale=1000:-2,select='gt(scene,0.020)+not(mod(n,15))'"
    _run([BIN+"ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file,pipe",
          "-threads", "1", "-filter_threads", "1", "-i", path, "-an", "-vf", sample,
          "-fps_mode", "vfr", "-frame_pts", "1", "-enc_time_base", "1:2", "-q:v", "4",
          "-frames:v", str(MAX_FRAMES), "-threads", "1", "-n", "slide-%06d.jpg"], tmp, 420)
    frames = sorted(tmp.glob("slide-*.jpg"))
    if not frames:
        return [], "無可辨識影格"
    texts, engine = _ocr(frames, tmp)
    found = _compact([{"start":int(p.stem.split("-")[-1])/2, "text":t}
                      for p,t in zip(frames, texts)])
    if len(frames) >= MAX_FRAMES:
        engine += " (抽樣影格已達上限)"
    if not found:
        engine += " (未讀到文字)"
    return found, engine


def _stamp(t):
    seconds, ms = divmod(round(t*1000), 1000)
    minutes, sec = divmod(seconds, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02}:{minute:02}:{sec:02},{ms:03}"


def _save(out, result):
    segments = result["segments"]
    transcript = "".join(f'[{_stamp(s["start"])[:8]}] {s["text"]}\n' for s in segments)
    srt = "".join(f'{i}\n{_stamp(s["start"])} --> {_stamp(s["end"])}\n{s["text"]}\n\n'
                  for i, s in enumerate(segments, 1))
    items = {"transcript.txt": transcript, "subtitles.srt": srt,
             "media.json": json.dumps(result, ensure_ascii=False, indent=2)+"\n"}
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out, prefix=".publish-") as name:
        scratch = Path(name)
        for filename, content in items.items():
            path = scratch/filename
            with path.open("x", encoding="utf-8") as handle:
                handle.write(content)
            path.chmod(0o600)
        for filename in items:
            os.replace(scratch/filename, out/filename)


def process(source: str, out: Path) -> dict:
    """Process one authorized local media file.

    Callers track novelty. On failure no media.json from a partial job is written.
    Slide OCR is best effort and its engine/limitation is exposed under 'ocr'.
    """
    with (windows_tw.media_lock() if os.name=="nt" else Path(__file__).open("rb")) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise MediaError("另一個影音工作正在執行，請稍後重試") from None
        with tempfile.TemporaryDirectory(prefix="tctw-") as folder:
            tmp = Path(folder)
            _disk(tmp)
            path,expected = _acquire(source,tmp)
            duration,has_video = _probe(path,tmp)
            _check_length(duration,expected,"本機音軌")
            segments,actual = _asr(path,duration,tmp,expected)
            slides, ocr = [], "無影像軌"
            if has_video and not MAC:ocr="未執行影格 OCR，使用講義文字"
            if has_video and MAC:
                try:
                    slides, ocr = _slides(path, duration, tmp)
                except (OSError, MediaError, ValueError) as exc:
                    ocr = f"OCR 失敗（{type(exc).__name__}）"
            result = {"duration": round(actual, 3), "segments": segments, "slides": slides,
                      "ocr": ocr, "model": MODEL_NAME, "language": "zh"}
            _save(Path(out), result)
            return result


if __name__ == "__main__" and sys.argv[1:] == ["--asr"]:
    _asr_worker()


