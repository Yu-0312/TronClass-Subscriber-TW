"""Offline note orchestration for a set of fresh, user-selected course snapshots."""
from pathlib import Path
try:
    import fcntl
except ImportError:
    from windows_tw import fcntl
import os
import re
import subscriber as s
import campus_tw as campus


def process(root: Path, courses: list[dict], snapshots: dict, progress=print, count_handouts=False) -> dict:
    root = Path(root).expanduser().absolute()
    result = dict(created=0, cached=0, pending=0, failed=0, errors=[])
    errors = result["errors"]

    def report(message):
        try:
            progress(message)
        except Exception:
            pass

    try:
        if root.is_symlink():
            raise ValueError()
        for name in ("cache", "inbox", "data"):
            folder = root / name
            if folder.is_symlink():
                raise ValueError()
            folder.mkdir(exist_ok=True, parents=True, mode=0o700)
        if (root/"cache"/"engine.lock").is_symlink():raise ValueError()
        lock = os.open(root/"cache"/"engine.lock", os.O_WRONLY | os.O_CREAT | getattr(os,"O_NOFOLLOW",0), 0o600)
        with os.fdopen(lock, "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if (root/"PAUSED").exists():
                return result
            active, names = {}, {}
            for course in courses:
                cid = str(course.get("id","")) if isinstance(course,dict) else ""
                name = course.get("name") if isinstance(course,dict) else ""
                if not re.fullmatch("[0-9]{1,12}",cid) or not isinstance(name,str) or not name.strip():
                    errors.append("課程編號或名稱無效，已略過。")
                    continue
                if cid in names:
                    continue
                names[cid] = name = " ".join(name.split())[:240]
                if cid not in snapshots:
                    continue  # The browser reports this error. Never reuse a stale cache.
                try:
                    if any(p.is_symlink() for p in (root/"data"/cid, root/"data"/cid/"handouts",
                                                   root/"inbox"/cid)):
                        raise ValueError()
                    s.sync(root,cid,snapshots[cid],full=True)
                    active[cid] = {"name":name,"youtube_whisper":campus.platform()=="tronclass"}
                    report(name+" · 已同步 "+str(len(snapshots[cid]))+" 筆教材")
                except Exception:
                    errors.append(name[:50]+" · 課程清單或路徑無效，已略過。")
            settings = dict(courses=active,names=names,batch_size=3000*max(1,len(active)),
                            max_seconds=24*3600,progress=report)
            run = s.run(root,settings,refresh=True)
            result.update(created=len(run["created"]),cached=run["cached"],
                          pending=run["pending"]+run["deferred"])
            # Existing video-only integrations retain their original counting convention.
            if count_handouts:
                result["created"]+=run["docs_created"]
                result["cached"]+=run["docs_cached"]
            errors.extend(run["errors"])
            for key in run["failed"]:
                cid, aid = key.split("/")
                errors.append(names[cid][:50]+" · 活動 "+aid+" 未完成，待重試。")
    except BlockingIOError:
        errors.append("另一個整理工作正在執行，本次略過。")
    except Exception as exc:
        errors.append("無法完成本機整理，請檢查資料夾和檔案（"+type(exc).__name__+"）。")
    result["failed"] = len(errors)
    result["errors"] = [x[:120] for x in errors[:25]]
    return result
