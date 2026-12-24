"""Import a local, readable lecture PDF. No network and no modification of the source."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
import warnings

from media_tw import BIN, MediaError, _ocr, _run

MAX_PAGES = 600
MAX_BYTES = 256 * 1024**2
OCR_BATCH = 12


def _text(value: str) -> str:
    # Join characters in Chinese PDFs that insert spacing between all glyphs.
    value = re.sub(r"(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff])", "", value)
    return " ".join(value.replace("\x00", "").split())


def _pages(pdf: Path, tmp: Path) -> list[dict]:
    if sys.platform=="darwin":
        args=[BIN+"pdfread",pdf]
    else:
        from media_tw import BASE_PYTHON
        args=[BASE_PYTHON,"-X","utf8","-B",Path(__file__).with_name("windows_tw.py"),"--pdf",pdf]
    pages=json.loads(_run(args,tmp,600).strip().splitlines()[-1])
    if not 0 < len(pages) <= MAX_PAGES:
        raise ValueError("講義頁數無效")
    for page in pages:
        page["text"] = _text(page["text"])
    if not any(p["text"] for p in pages):
        raise ValueError("講義沒有可辨識的文字")
    return pages


def ingest(root: Path, course: str, pdf: Path, aid: str, title: str, module: str, url: str) -> int:
    """Return the verified page count after atomically saving an independent PDF index."""
    course, aid = str(course), str(aid)
    if not re.fullmatch(r"[0-9]{1,20}", course) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", aid):
        raise ValueError("課程或活動編號格式錯誤")
    if url:
        import campus_tw as campus
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or (parts.query and not campus.course_source(url,course)):
            raise ValueError("請使用不含帳密與查詢參數的 HTTPS 課程連結或留空")
    path = Path(pdf).expanduser()
    if path.is_symlink() or path.suffix.lower() != ".pdf":
        raise ValueError("請選擇本機 PDF 正本")
    path = path.resolve(strict=True)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("講義不是一般檔案、內容為空或超過 256 MiB")
    with path.open("rb") as src:
        if b"%PDF-" not in src.read(1024):
            raise ValueError("講義檔頭不是 PDF")
    folder = Path(root).resolve()
    for name in ("data", course, "handouts"):
        folder = folder / name
        if folder.is_symlink():
            raise ValueError("講義資料夾不可為符號連結")
        folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / f"pdf-{aid}.json"
    if target.is_symlink():
        raise ValueError("講義索引不可為符號連結")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".pdf-") as work:
        scratch = Path(work)
        result = _pages(path, scratch)
        document = {"title": title.strip() or path.stem, "module": module, "url": url,
                    "pages": result}
        draft = scratch / "index.json"
        with draft.open("x", encoding="utf-8") as dst:
            if hasattr(os,"fchmod"): os.fchmod(dst.fileno(), 0o600)
            json.dump(document, dst, ensure_ascii=False, indent=2)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(draft, target)
    return len(result)
