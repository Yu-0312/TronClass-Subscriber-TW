"""Read bounded PDF pages, supplementing sparse text via offline Tesseract."""
import contextlib
import json
import re
import shutil
import subprocess
import sys


def _scan(page, binary):
    width, height = page.get_size()
    if not (0 < width <= 20000 and 0 < height <= 20000):
        return ""
    with contextlib.closing(page.render(scale=min(3, 1900/max(width, height)),
                                        grayscale=True)) as bitmap:
        if bitmap.n_channels != 1:
            return ""
        data = bytes(bitmap.buffer)
        pixels = b"".join(data[start:start+bitmap.width] for start in
                          range(0, bitmap.stride*bitmap.height, bitmap.stride))
        pgm = b"P5\n%d %d\n255\n" % (bitmap.width, bitmap.height) + pixels
    try:
        proc = subprocess.run([binary, "stdin", "stdout", "-l", "chi_tra+eng", "--psm", "6"],
                              input=pgm, capture_output=True, timeout=25, check=True)
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.decode("utf-8", "replace").strip()


def _text(value):
    value = re.sub(r"(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff])", "", value)
    return " ".join(value.replace("\x00", "").split())


def extract(path):
    import pypdfium2 as pdfium

    pages, total, remaining = [], 0, 80
    ocr = shutil.which("tesseract")
    with contextlib.closing(pdfium.PdfDocument(path)) as doc:
        if not 1 <= len(doc) <= 600:
            raise ValueError("講義頁數無效")
        for i in range(len(doc)):
            with contextlib.closing(doc[i]) as page, contextlib.closing(page.get_textpage()) as tp:
                if tp.count_chars() > 150000:
                    raise ValueError("講義單頁文字過多")
                text = _text(tp.get_text_bounded())
                entry = {"page": str(i+1), "text": text}
                if len(text) < 64 and remaining and ocr:
                    remaining -= 1
                    extra = _text(_scan(page, ocr))
                    if len(extra) > len(text) + 8:
                        entry.update(ocr="Tesseract", text=(text+" 〔OCR 待核對〕 "+extra).strip())
                total += len(entry["text"])
                if total > 5000000:
                    raise ValueError("講義文字過多")
                pages.append(entry)
    if not total:
        raise ValueError("講義沒有可辨識的文字")
    return pages


if __name__ == "__main__":
    print(json.dumps(extract(sys.argv[1]), ensure_ascii=True))
