"""Single-lesson input. No profile, transcript, note, local path or session copy."""
from pathlib import Path
import base64
import io
import json
import os
import re
import zipfile
import campus_tw as campus

LIMIT=24*1024**2
MAGIC=b"KEDUCLASS1"


def _check(ok):
    if not ok:
        raise ValueError("無法核對課次封包，或加密後超過 24 MiB。")


def _key(value):
    from nacl.secret import SecretBox
    return SecretBox(base64.b64decode(value,altchars=b"-_",validate=True))


def _names(snap):
    cid=snap["course_id"]
    _check(re.fullmatch(r"[0-9]{1,12}",cid) and re.fullmatch(r"[0-9]{1,4}-[0-9]{1,4}",snap["lesson"]))
    _check(set(snap)-{"origin"}=={"course_id","course_name","lesson","items","attachments","activities","visits","started"})
    # Older packets came exclusively from the original campus. Do not permit
    # a path, authentication parameter or alias in the encrypted origin field.
    site=snap.get("origin",campus.LEGACY)
    _check(campus.normalize(site)==site)
    names={"campus.json"}
    videos=0
    for aid,item in snap["items"].items():
        _check(re.fullmatch(r"[0-9]{1,12}",aid))
        base=f"inbox/{cid}/{aid}"
        if item.get("video"):
            _check(re.fullmatch(r"[a-zA-Z0-9_-]{11}",item["video"]))
            names.update([base+".wav",base+".json"])
            videos+=1
        else:
            _check(item["type"]=="參考檔案")
    for file in snap["attachments"]:
        _check(re.fullmatch(r"[0-9]{1,12}\.(?:pdf|pptx?)",file))
        _check(snap["items"][file.split(".")[0]]["type"]=="參考檔案")
        names.add(f"inbox/{cid}/{file}")
    _check(videos==1 and len(names)<=64)
    return names


def seal(root):
    root=Path(root)
    names=_names(json.loads((root/"campus.json").read_bytes()))
    buf=io.BytesIO()
    total=0
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for name in sorted(names):
            p=root/name
            _check(not p.is_symlink() and p.resolve()==root.resolve()/name and p.is_file())
            total+=p.stat().st_size
            _check(total<=4*LIMIT)
            z.writestr(name,p.read_bytes())
    key=base64.urlsafe_b64encode(os.urandom(32)).decode()
    data=MAGIC+bytes(_key(key).encrypt(buf.getvalue()))
    _check(len(data)<=LIMIT)
    return data,key


def open_packet(data,key,root):
    _check(data.startswith(MAGIC) and len(data)<=LIMIT)
    raw=_key(key).decrypt(data[len(MAGIC):])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows=z.infolist()
        _check(0<len(rows)<=64 and sum(r.file_size for r in rows)<=4*LIMIT)
        _check(all(r.filename==r.orig_filename and r.compress_type==zipfile.ZIP_DEFLATED for r in rows))
        _check(z.getinfo("campus.json").file_size<1024**2)
        snap=json.loads(z.read("campus.json"))
        _check(sorted(z.namelist())==sorted(_names(snap)))
        for row in rows:
            p=Path(root)/row.filename
            _check(p.resolve()==Path(root).resolve()/row.filename)
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open("xb") as out:
                out.write(z.read(row))
    return snap
