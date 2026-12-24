"""Local, text-only PowerPoint import. Never launch Office or follow external links."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import tempfile
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

MAX_PAGES = 600
MAX_BYTES = 256 * 1024**2
MAX_XML = 8 * 1024**2
MAX_TOTAL_XML = 64 * 1024**2
MAX_PARTS = 12000
EXTENSIONS = {".pptx", ".ppt"}
PROTECTED = "這份簡報受保護或已加密。請向老師索取可讀取的版本。"
MACROS = "不支援含巨集的簡報。請改用不含巨集的 .pptx 或 PDF。"
INVALID = "簡報結構無效或檔案不完整，請重新下載 .pptx 或改用 PDF。"
TOO_BIG = "簡報超出安全讀取上限，請分割檔案或改用 PDF。"
NS = (
    ("http://schemas.openxmlformats.org/presentationml/2006/main",
     "http://schemas.openxmlformats.org/drawingml/2006/main",
     "http://schemas.openxmlformats.org/officeDocument/2006/relationships"),
    ("http://purl.oclc.org/ooxml/presentationml/main",
     "http://purl.oclc.org/ooxml/drawingml/main",
     "http://purl.oclc.org/ooxml/officeDocument/relationships"),
)
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"


class _Tree(ET.TreeBuilder):
    def __init__(self):
        super().__init__()
        self.count = self.depth = 0

    def doctype(self, *args):
        raise ValueError(INVALID)

    def start(self, tag, attrs):
        self.count += 1
        self.depth += 1
        if self.count > 100000 or self.depth > 128:
            raise ValueError(TOO_BIG)
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def _validate_archive(z):
    files = z.infolist()
    if not files or len(files) > MAX_PARTS or sum(i.file_size for i in files) > 1024**3:
        raise ValueError(TOO_BIG)
    seen = set()
    for entry in files:
        name = unquote(entry.filename).casefold()
        if entry.flag_bits & 1 or name in {"encryptedpackage", "encryptioninfo"}:
            raise ValueError(PROTECTED)
        if ("vbaproject" in name or "vbadata" in name or name.startswith("ppt/activex/")):
            raise ValueError(MACROS)
        if (entry.orig_filename != entry.filename or name in seen or "\\" in name
                or any(x in {"", ".", ".."} for x in name.rstrip("/").split("/"))
                or stat.S_ISLNK(entry.external_attr >> 16)
                or entry.compress_type not in {ZIP_DEFLATED, ZIP_STORED}):
            raise ValueError(INVALID)
        seen.add(name)


def _slide_text(root, p, a):
    if root.tag != p + "sld":
        raise ValueError(INVALID)
    if root.get("show") in {"0", "false"}:
        return ""
    tree = root.find(p + "cSld/" + p + "spTree")
    if tree is None:
        return ""
    result = []
    # Traverse text shapes and table cells only. Exclude annotations, masters,
    # embedded objects, hidden shapes and automatically generated slide numbers.
    def visit(node):
        meta = node.find("./*/" + p + "cNvPr")
        if meta is not None and meta.get("hidden") in {"1", "true"}:
            return
        placeholder = node.find("./*/" + p + "nvPr/" + p + "ph")
        if placeholder is not None and placeholder.get("type") in {"sldNum","dt","hdr","ftr"}:
            return
        if node.tag == p + "sp":
            bodies = node.findall(p + "txBody")
        elif node.tag == p + "graphicFrame":
            bodies = node.findall(".//" + a + "tc/" + a + "txBody")
        elif node.tag in {p + "grpSp", p + "spTree"}:
            for child in node:
                visit(child)
            return
        else:
            return
        for body in bodies:
            for paragraph in body.findall(a + "p"):
                pieces = []
                for el in paragraph.iter():
                    if el.tag == a + "t" and el.text:
                        pieces.append(el.text)
                    elif el.tag == a + "br":
                        pieces.append(" ")
                text = " ".join("".join(pieces).split())
                if text:
                    result.append(text)
    visit(tree)
    return "\n".join(result)


def _pages(z):
    _validate_archive(z)
    remaining = MAX_TOTAL_XML

    def xml(name):
        nonlocal remaining
        item = z.getinfo(name)
        if (item.file_size > min(MAX_XML, remaining)
                or item.file_size > 250 * max(1, item.compress_size)):
            raise ValueError(TOO_BIG)
        remaining -= item.file_size
        return ET.fromstring(z.read(item), parser=ET.XMLParser(target=_Tree()))

    types = xml("[Content_Types].xml")
    if any(re.search("macroenabled|vbaProject|activeX", t.get("ContentType", ""), re.I)
           for t in types):
        raise ValueError(MACROS)
    presentation = xml("ppt/presentation.xml")
    for pns, ans, rns in NS:
        p, a, r = "{" + pns + "}", "{" + ans + "}", "{" + rns + "}"
        if presentation.tag == p + "presentation":
            break
    else:
        raise ValueError(INVALID)
    order = presentation.findall(p + "sldIdLst/" + p + "sldId")
    if not 0 < len(order) <= MAX_PAGES:
        raise ValueError("簡報沒有投影片或超過 600 頁。")
    links = {}
    for rel in xml("ppt/_rels/presentation.xml.rels").findall(REL):
        rid = rel.get("Id")
        if not rid or rid in links:
            raise ValueError(INVALID)
        links[rid] = rel
    pages = []
    used = set()
    for i, slide in enumerate(order, 1):
        rel = links[slide.attrib[r + "id"]]
        if rel.get("Type") != rns + "/slide" or rel.get("TargetMode", "Internal") != "Internal":
            raise ValueError(INVALID)
        target = rel.attrib["Target"]
        name = target[1:] if target.startswith("/") else "ppt/" + target.removeprefix("./")
        if name in used or not re.fullmatch(r"ppt/slides/[A-Za-z0-9_-]+\.xml", name):
            raise ValueError(INVALID)
        used.add(name)
        pages.append({"page": str(i), "text": _slide_text(xml(name), p, a)})
    return pages


def ingest(root: Path, course: str, ppt: Path, aid: str, title: str, module: str, url: str) -> int:
    """Atomically publish a slide index. Preserve previous output on any failure."""
    course, aid = str(course), str(aid)
    if not re.fullmatch(r"[0-9]{1,20}", course) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", aid):
        raise ValueError("課程或活動編號格式錯誤")
    if url:
        import campus_tw as campus
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or (parts.query and not campus.course_source(url,course)):
            raise ValueError("請使用不含帳密與查詢參數的 HTTPS 課程連結或留空")
    path = Path(ppt).expanduser()
    fmt = path.suffix.lower()
    if path.is_symlink() or fmt not in EXTENSIONS or not path.is_file():
        raise ValueError("請選擇本機 .pptx 或 .ppt 簡報。")
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError(TOO_BIG)
    if fmt == ".ppt":
        from legacy_ppt import pages as legacy_pages
        pages = legacy_pages(path)
    else:
        with os.fdopen(os.open(path, os.O_RDONLY | getattr(os,"O_NOFOLLOW",0)), "rb") as src:
            st = os.fstat(src.fileno())
            if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_BYTES:
                raise ValueError(TOO_BIG)
            header = src.read(8)
            if header == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                raise ValueError(PROTECTED)
            if not header.startswith(b"PK\x03\x04"):
                raise ValueError(INVALID)
            try:
                with ZipFile(src) as z:
                    pages = _pages(z)
            except (BadZipFile, KeyError, ET.ParseError, LookupError, zlib.error,
                    UnicodeError, NotImplementedError, EOFError) as exc:
                raise ValueError(INVALID) from exc
    if (not isinstance(pages, list) or not 0 < len(pages) <= MAX_PAGES
            or any(not isinstance(row, dict) or row.get("page") != str(i)
                   or not isinstance(row.get("text"), str) for i, row in enumerate(pages, 1))):
        raise ValueError(INVALID)
    if not any(row["text"].strip() for row in pages):
        raise ValueError("簡報無可擷取的投影片文字。若簡報是圖片，請改用 PDF。")
    pages = [{"page": row["page"], "text": row["text"]} for row in pages]
    folder = Path(root)
    if folder.is_symlink():
        raise ValueError("簡報目錄不可為符號連結")
    for name in ("data", course, "handouts"):
        folder /= name
        if folder.is_symlink():
            raise ValueError("簡報目錄不可為符號連結")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / f"slides-{aid}.json"
    if target.is_symlink():
        raise ValueError("簡報索引不可為符號連結")
    doc = {"title": title.strip() or path.stem, "module": module, "url": url,
           "format": fmt[1:], "pages": pages}
    with tempfile.TemporaryDirectory(dir=folder, prefix=".slides-") as tmp:
        output = Path(tmp) / "index.json"
        with output.open("x", encoding="utf-8") as stream:
            if hasattr(os,'fchmod'): os.fchmod(stream.fileno(), 0o600)
            json.dump(doc, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(output, target)
    return len(pages)

