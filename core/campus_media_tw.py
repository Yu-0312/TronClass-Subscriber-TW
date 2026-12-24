"""Collect scoped classroom evidence locally or on a runner, never browser state.

Use a dedicated private job root. Only pass its contents between machines in an
authenticated encrypted envelope. Staged attachments are consumed once.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import sys
import os
from pathlib import Path
import re
import tempfile

import campus_tw as campus
import handout_tw
import media_tw
import portal
import powerpoint_tw
import subscriber as s
import youtube_daily_tw as yt


def _check(ok):
    if not ok:
        raise ValueError("課程或來源資料無法核對")


def _digest(path):
    _check(not path.is_symlink() and path.is_file())
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _lecture(row):
    _, mod, kind, title = row[:4]
    return (kind != "參考檔案" and portal.links.lecture(mod, title)
            and not re.search(r"下載|檔案|\.pdf\b|\.docx?\b|\.xlsx?\b|解答|作答|繳交|填表|評量|考卷|問答|測試|test\b|homework",
                              title, re.I))


def _select(rows, lesson):
    s.cleanrows(rows)
    if not lesson:
        return rows
    _check(re.fullmatch(r"[0-9]{1,4}-[0-9]{1,4}", lesson))
    prefix = re.compile(r"^\s*" + lesson.replace("-", r"\s*[-－–.．]\s*") + r"(?![0-9])")
    targets = [r for r in rows if _lecture(r) and prefix.match(r[3])]
    if len(targets) != 1:
        raise ValueError("指定節次無法唯一對應課堂影片")
    target = targets[0]
    return [target] + [r for r in rows if target[1] and r[1] == target[1]
                       and r[2] == "參考檔案" and
                       re.search(r"pdf|pptx?|powerpoint|slides?|講義|投影片|簡報|教材", r[3], re.I)]


def _handout(data, aid):
    return next((data/"handouts"/f"{prefix}-{aid}.json" for prefix in ("pdf", "slides")
                 if (data/"handouts"/f"{prefix}-{aid}.json").exists()), None)


def capture(page, root, course_id, lesson="", *, allow_visits, course_name=None):
    """Use only the signed-in page. No audio, cookies or login data are captured."""
    root, cid = Path(root), str(course_id)
    s.catalog_file(root, cid)
    _check(lesson == "" or re.fullmatch(r"[0-9]{1,4}-[0-9]{1,4}", lesson))
    data, inbox = root/"data"/cid, root/"inbox"/cid
    journal = root/"cache"/f"campus-{cid}-{lesson or 'all'}.json"
    _check(not any(p.is_symlink() for p in
                   (root, data.parent, data, inbox.parent, inbox, journal.parent, data/"handouts")))
    _check(not (root/"campus.json").exists() and not s.occupied(inbox))
    inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = s.load(journal, {"seen": [], "visits": {}, "items": {}})
    state.update(attachments={}, issues=[])
    prior = state["items"]
    rows = portal._content(page, cid, max(1, len(prior) * .75))
    selected = _select(rows, lesson)
    path = f"/course/{cid}/content"
    seen = set(state["seen"]) | set(prior)
    started = s.now()
    visit_count = 0
    for row in selected:
        aid, mod, kind, title = row[:4]
        if (allow_visits is not True or (not prior and not lesson) or len(row) != 4
                or aid in seen or aid in state["visits"] or kind != "線上連結"
                or not _lecture(row) or (data/aid).exists()):
            continue
        portal._school(page, path)
        target = page.locator(f"#learning-activity-{aid} .activity-title .title:visible")
        if target.count() != 1 or not target.evaluate(portal._SAFE_TITLE, [cid, aid, title]):
            continue
        state["visits"][aid] = s.now()
        visit_count += 1
        s.save(journal, state)
        try:
            video = portal._open_once(page, target, cid, aid)
        except portal.BrowserError:
            video = None
        if video:
            row.append(s.video_id(video))
        if page.url.rstrip("/") != campus.origin() + path:
            restored = portal._content(page, cid, max(1, len(rows) * .75))
            _check([r[:4] for r in restored] == [r[:4] for r in rows])
    portal._school(page, path)
    items = s.cleanrows(selected)
    # An attachment must be a visible school download in this module.
    hashes = {}
    for row in selected:
        aid, _, kind, _ = row[:4]
        if kind != "參考檔案" or _handout(data, aid):
            continue
        try:
            portal._attachments(page, root, cid, row, prior, state, journal)
        except (portal.BrowserError, ValueError, OSError):
            state["issues"].append(aid)
        portal._school(page, path)
        for file in inbox.glob(aid + ".*"):
            receipt = root/"cache"/f"receipt-{cid}-{file.name}.json"
            if file.suffix in {".pdf", ".pptx", ".ppt"} and receipt.exists():
                _check(s.load(receipt)["key"] == s.source_key(file))
                hashes[file.name] = _digest(file)
            else:
                file.unlink()
            receipt.unlink(missing_ok=True)
    state.update(seen=sorted(seen | set(items)), items=items, checked=s.now())
    s.save(journal, state)
    snap = dict(origin=campus.origin(), course_id=cid, course_name=course_name or "課程 " + cid,
                lesson=lesson, items=items, started=started, attachments=hashes,
                activities=len(rows), visits=visit_count)
    s.save(root/"campus.json", snap)
    return snap


def _bridge_audio(audio, source, video, row, course_name, dest, started):
    """Accept only newly acquired, whole, verified public audio with its receipt."""
    import datetime as dt
    import wave

    yt.verify(source, video)
    _check(source["url"] == s.YOUTUBE + video
           and dt.datetime.fromisoformat(source["received"]) >= dt.datetime.fromisoformat(started)
           and _digest(audio) == source["pcm_sha256"])
    with wave.open(str(audio), "rb") as src:
        _check((src.getframerate(), src.getnchannels(), src.getsampwidth()) == (16000, 1, 2)
               and src.getnframes() == source["samples"]
               and src.getnframes()/16000 == source["audio_seconds"]
               and abs(source["duration"] - source["audio_seconds"]) < 1.5)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)/"publish"
        stage.mkdir(mode=0o700)
        result = media_tw.process(str(audio), stage)
        _check(s.valid(stage) and result["model"] == media_tw.MODEL_NAME
               and abs(result["duration"] - source["audio_seconds"]) < 1)
        s.save(stage/"source.json", dict(source, finished=s.now(), segments=len(result["segments"])))
        s.save(stage/"info.json", dict(row, course=course_name, url=s.YOUTUBE+video,
                                      origin="課程影片連結 · 雲端 Whisper", key=video))
        _check(not s.occupied(dest))
        stage.rename(dest)


def _ingest(root, cid, aid, row, path):
    args = (root, cid, path, aid, row["title"], row["module"],
            f"{campus.origin()}/course/{cid}/learning-activity#/{aid}")
    if path.suffix != ".pdf":
        return powerpoint_tw.ingest(*args)
    if sys.platform != "linux":
        return handout_tw.ingest(*args)
    _check(0 < path.stat().st_size <= handout_tw.MAX_BYTES)
    worker = Path(__file__).resolve().with_name("campus_pdf_tw.py")
    with tempfile.TemporaryDirectory() as work:
        pages = json.loads(media_tw._run(
            [sys.executable, "-I", "-B", worker, path.resolve()], work, 600))
    _check(0 < len(pages) <= handout_tw.MAX_PAGES)
    target = root/"data"/cid/"handouts"/f"pdf-{aid}.json"
    _check(not target.is_symlink() and not target.exists())
    s.save(target, dict(title=row["title"], module=row["module"], url=args[-1], pages=pages))
    return len(pages)


def consume(root, *, allow_public_media):
    """Consume a verified job from capture(). Raw staged inputs never enter notes."""
    root = Path(root)
    snap = s.load(root/"campus.json")
    _check(snap.get("origin", campus.LEGACY) == campus.origin())
    _check(yt.fresh_snapshot({"checked": snap["started"]}))
    cid, course = snap["course_id"], snap["course_name"]
    s.catalog_file(root, cid)
    data, inbox = root/"data"/cid, root/"inbox"/cid
    _check(not any(p.is_symlink() for p in
                   (root, data.parent, data, inbox.parent, inbox, root/"cache", data/"handouts")))
    rows = [[aid, r["module"], r["type"], r["title"]] + ([r["video"]] if "video" in r else [])
            for aid, r in snap["items"].items()]
    items = s.cleanrows(_select(rows, snap["lesson"]))
    _check(items == snap["items"])
    count = dict(created=0, cached=0, failed=0, pending=0, videos=0, handouts=0, pages=0,
                 segments=0, activities=snap["activities"], course_name=course,
                 links=0, status="ok", visits=snap["visits"])
    (root/"cache").mkdir(parents=True, exist_ok=True, mode=0o700)
    for aid, row in items.items():
        dest = data/aid
        audio, receipt = inbox/(aid+".wav"), inbox/(aid+".json")
        files = [inbox/(aid+ext) for ext in (".pdf", ".pptx", ".ppt")]
        try:
            if row["type"] == "參考檔案":
                doc = _handout(data, aid)
                if doc:
                    previous = s.load(doc)
                    if any(row[k] != previous[k] for k in ("title", "module")):
                        count["pending"] += 1
                        continue
                    pages = len(previous["pages"])
                    count["cached"] += 1
                else:
                    candidates = [f for f in files if f.name in snap["attachments"]]
                    if len(candidates) != 1:
                        count["pending"] += 1
                        continue
                    file = candidates[0]
                    _check(_digest(file) == snap["attachments"][file.name])
                    pages = _ingest(root, cid, aid, row, file)
                    count["created"] += 1
                count["handouts"] += 1
                count["pages"] += pages
                continue
            video = row.get("video")
            count["links"] += int(bool(video))
            if s.occupied(dest):
                _check(not dest.is_symlink())
                info = s.load(dest/"info.json", {})
                if (not s.valid(dest) or (video and info.get("key") != video)
                        or any(info.get(k) != row[k] for k in ("module", "title", "type"))):
                    count["pending"] += 1
                    continue
                count["cached"] += 1
            elif (not video or allow_public_media is not True
                  or (data/"handouts"/f"plain-{aid}.json").exists()):
                count["pending"] += 1
                continue
            else:
                with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    if audio.exists() or receipt.exists():
                        _bridge_audio(audio, s.load(receipt), video, row, course, dest, snap["started"])
                    else:
                        yt.publish(root, cid, {"name": course}, aid, row, video)
                        info = s.load(dest/"info.json")
                        info["origin"] = "課程影片連結 · 雲端 Whisper"
                        s.save(dest/"info.json", info)
                count["created"] += 1
            count["segments"] += len(s.load(dest/"media.json")["segments"])
            count["videos"] += 1
        except Exception:
            count["failed"] += 1
            count["status"] = "handout_failed" if row["type"] == "參考檔案" else "media_failed"
        finally:
            for file in files + [audio, receipt]:
                file.unlink(missing_ok=True)
    if not count["failed"] and count["pending"]:
        count["status"] = "pending"
    (root/"campus.json").unlink()
    return count


def process(page, root, course_id, lesson="", *, allow_visits, allow_public_media, course_name=None):
    capture(page, root, course_id, lesson, allow_visits=allow_visits, course_name=course_name)
    return consume(root, allow_public_media=allow_public_media)
