"""Offline legacy presentation fixtures, generated from scratch with no Office runtime."""
from pathlib import Path
from struct import pack, pack_into
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parent
sys.path[:0] = [str(BASE / "core"), str(BASE / "build/extra")]
import legacy_ppt as ppt


def record(kind, data=b"", instance=0):
    return pack("<HHI", instance << 4, kind, len(data)) + data


def slide(text=None, ref=None):
    box = b""
    if text is not None:
        box += record(3999, pack("<I", 1)) + record(4000, text.encode("utf-16-le"))
    if ref is not None:
        box += record(3998, pack("<I", ref))
    drawing = record(0xf002, record(0xf003, record(0xf004, record(0xf00d, box))))
    return record(1006, record(1036, drawing))


def streams(order=(4, 3, 2), ref=0, encrypted=False):
    def entry(pid):
        return record(1011, pack("<5I", pid, 0, 0, pid + 256, 0))
    slides = b""
    for pid in order:
        slides += entry(pid)
        if pid == 4:
            slides += record(3999, pack("<I", 0)) + record(4008, b"First page")
    doc = record(1000, record(4080, entry(5), 1) + record(4080, slides)
                 + record(4080, entry(5), 2))
    parts = [doc, slide("最後一頁"), slide(), slide(ref=ref), slide("Not in slide list")]
    offsets, data = [], b""
    for part in parts:
        offsets.append(len(data))
        data += part
    directory = len(data)
    data += record(6002, pack("<6I", (5 << 20) | 1, *offsets))
    edit = len(data)
    data += record(4085, pack("<7I", 0, 0, 0, directory, 1, 6, 0))
    current = record(4086, pack("<5I", 20, 0xF3D1C4DF if encrypted else 0xE391C05F, edit, 0, 0))
    return data, current


def compound(data, current):
    # CFB v3: one FAT sector, one directory sector and two 4 KiB streams.
    free, end, fat = 0xffffffff, 0xfffffffe, 0xfffffffd
    header = bytearray(512)
    header[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    pack_into("<5H", header, 24, 0x3e, 3, 0xfffe, 9, 6)
    pack_into("<9I", header, 40, 0, 1, 1, 0, 4096, end, 0, end, 0)
    pack_into("<109I", header, 76, 0, *([free] * 108))
    allocation = pack("<128I", fat, end, *range(3, 10), end, *range(11, 18), end, *([free] * 110))

    def entry(name, kind, start, size, right=free, child=free):
        encoded = (name + "\0").encode("utf-16-le")
        buf = bytearray(128)
        buf[:len(encoded)] = encoded
        pack_into("<HBBIII", buf, 64, len(encoded), kind, 1, free, right, child)
        pack_into("<IQ", buf, 116, start, size)
        return bytes(buf)

    directory = (entry("Root Entry", 5, end, 0, child=1) +
                 entry("Current User", 2, 2, 4096, right=2) +
                 entry("PowerPoint Document", 2, 10, 4096) + bytes(128))
    return bytes(header) + allocation + directory + current.ljust(4096, b"\0") + data.ljust(4096, b"\0")


class LegacyPresentationTests(unittest.TestCase):
    def test_real_ole_reader_uses_slide_order_and_keeps_blank_page(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "lesson.ppt"
            original = compound(*streams())
            path.write_bytes(original)
            self.assertEqual(ppt.pages(path), [
                {"page": "1", "text": "First page"}, {"page": "2", "text": ""},
                {"page": "3", "text": "最後一頁"}])
            self.assertEqual(path.read_bytes(), original)

    def test_encrypted_ambiguous_incomplete_or_blank_decks_are_rejected(self):
        for options in ({"encrypted": True}, {"order": (2, 2)}, {"order": (7,)},
                        {"order": (3,)}, {"ref": 1}, {"order": ()}):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "pptx"):
                ppt._parse(*streams(**options))

    def test_short_stream_and_incorrect_file_type(self):
        data, current = streams()
        with self.assertRaisesRegex(ValueError, "pptx"):
            ppt._parse(data[:-1], current)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.ppt"
            path.write_bytes(b"<html>not a presentation</html>")
            with self.assertRaisesRegex(ValueError, "pptx"):
                ppt.pages(path)
