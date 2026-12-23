"""Read text from a limited subset of binary PowerPoint 97–2003 files.

Resolve the live slide list through MS-PPT persist references. Never scan the
entire stream for strings: it may contain old revisions, notes and masters.
Only the two presentation streams are read. No Office runtime is used.
"""
from pathlib import Path
from struct import unpack_from

_ERROR = "無法可靠讀取這份舊版簡報的文字或頁序，請轉成 .pptx 或 PDF。"
_LIMIT = 64 * 1024 * 1024


def _require(ok):
    if not ok:
        raise ValueError(_ERROR)


def _uint(data, offset=0):
    _require(0 <= offset <= len(data) - 4)
    return unpack_from("<I", data, offset)[0]


def _record(data, offset, expected=None):
    _require(0 <= offset <= len(data) - 8)
    flags, kind, length = unpack_from("<HHI", data, offset)
    first = offset + 8
    _require(length <= len(data) - first and (expected is None or kind == expected))
    return kind, flags >> 4, data[first:first + length]


def _records(data):
    offset = 0
    count = 0
    while offset < len(data):
        count += 1
        _require(count <= 100000)
        kind, instance, body = _record(data, offset)
        yield kind, instance, body
        offset += 8 + len(body)


def _directory(doc, current):
    _, _, user = _record(current, 0, 4086)  # CurrentUserAtom
    _require(_uint(user, 4) == 0xE391C05F)  # non-encrypted document
    offset = _uint(user, 8)
    mapping = {}
    root = None
    edits = entries = 0
    while offset:
        edits += 1
        _require(edits <= 256)
        _, _, edit = _record(doc, offset, 4085)
        _require(len(edit) == 28 or (len(edit) == 32 and _uint(edit, 28) == 0))
        previous, table = _uint(edit, 8), _uint(edit, 12)
        _require(previous < table < offset)
        if root is None:
            root = _uint(edit, 16)
        _, _, directory = _record(doc, table, 6002)
        i, seen = 0, set()
        while i < len(directory):
            field = _uint(directory, i)
            start, count = field & 0xfffff, field >> 20
            entries += count
            _require(start and count and start + count <= 0x100000 and entries <= 131072)
            i += 4
            for pid in range(start, start + count):
                pos = _uint(directory, i)
                _require(pos < table and pid not in seen)
                seen.add(pid)
                mapping.setdefault(pid, pos)  # most recent revision wins
                i += 4
        offset = previous
    _require(root in mapping)
    return mapping[root], mapping


def _decode(kind, value):
    _require(len(value) <= 2_000_000)
    # TextBytesAtom is compressed Unicode: the high byte of each unit is zero.
    text = value.tobytes().decode("utf-16-le" if kind == 4000 else "latin-1")
    return "\n".join(part.strip() for part in text.replace("\0", "").splitlines() if part.strip())


def _slides(document):
    lists = [body for kind, inst, body in _records(document) if kind == 4080 and inst == 0]
    _require(len(lists) == 1)
    ids, refs, groups = set(), set(), []
    for kind, _, body in _records(lists[0]):
        if kind == 1011:  # SlidePersistAtom
            pid, slide_id = _uint(body), _uint(body, 12)
            _require(pid and pid not in refs and slide_id not in ids and len(groups) < 600)
            refs.add(pid)
            ids.add(slide_id)
            groups.append((pid, []))
        elif kind == 3999:  # TextHeaderAtom
            _require(groups and len(groups[-1][1]) < 10000)
            groups[-1][1].append(None)
        elif kind in (4000, 4008):
            _require(groups and groups[-1][1] and groups[-1][1][-1] is None)
            groups[-1][1][-1] = _decode(kind, body)
    _require(groups)
    return groups


def _textboxes(drawing, depth=0):
    _require(depth <= 32)
    for kind, _, body in _records(drawing):
        if kind in (0xf002, 0xf003, 0xf004):  # drawing, group, shape
            yield from _textboxes(body, depth + 1)
        elif kind == 0xf00d:  # OfficeArtClientTextbox
            yield body


def _slide_text(slide, outline):
    chunks, used = [], set()
    size = drawings = 0
    for kind, _, drawing in _records(slide):
        if kind != 1036:  # PPDrawing
            continue
        drawings += 1
        for box in _textboxes(drawing):
            for atom, _, value in _records(box):
                if atom == 3998:  # OutlineTextRefAtom
                    idx = _uint(value)
                    _require(idx < len(outline) and idx not in used)
                    used.add(idx)
                    text = outline[idx]
                elif atom in (4000, 4008):
                    text = _decode(atom, value)
                else:
                    continue
                if text:
                    size += len(text)
                    _require(size <= 1_000_000)
                    chunks.append(text)
    _require(drawings == 1 and all(not t or n in used for n, t in enumerate(outline)))
    return "\n".join(chunks)


def _parse(raw, current):
    doc = memoryview(raw)
    position, mapping = _directory(doc, memoryview(current))
    _, _, document = _record(doc, position, 1000)
    result, offsets = [], set()
    total = 0
    for number, (pid, outline) in enumerate(_slides(document), 1):
        _require(pid in mapping and mapping[pid] not in offsets)
        offsets.add(mapping[pid])
        _, _, slide = _record(doc, mapping[pid], 1006)
        text = _slide_text(slide, outline)
        total += len(text)
        _require(total <= 10_000_000)
        result.append({"page": str(number), "text": text})
    _require(total)
    return result


def pages(path: Path) -> list[dict]:
    """Return page-numbered text in presentation order or raise ValueError."""
    try:
        import olefile
        path = Path(path)
        _require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= 256 * 1024**2)
        with olefile.OleFileIO(str(path), write_mode=False, raise_defects=olefile.DEFECT_INCORRECT) as ole:
            def read(name, limit):
                size = ole.get_size(name)
                _require(0 < size <= limit)
                data = ole.openstream(name).read(limit + 1)
                _require(len(data) == size)
                return data
            current = read("Current User", 65536)
            raw = read("PowerPoint Document", _LIMIT)
        return _parse(raw, current)
    except Exception as exc:
        raise ValueError(_ERROR) from exc
