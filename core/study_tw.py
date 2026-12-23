"""Version-bound guided notes. Accept content as data, never as shell commands."""
import json,re
from math import isfinite

def validate(guide,key,duration):
    if not isinstance(guide,dict) or guide.get("key")!=key or not key:raise ValueError("影片來源版本不同")
    def plain(t,limit):
        if not isinstance(t,str) or not t.strip() or len(t)>limit or any(ord(x)<32 for x in t):raise ValueError("筆記格式不正確")
        return t.strip()
    rows=guide.get("points")
    if not isinstance(rows,list) or not 1<=len(rows)<=8:raise ValueError("筆記數量不正確")
    previous=-1
    points=[]
    for s,t in rows:
        if type(s) not in (int,float) or not isfinite(s) or not previous<s<duration or s<0: raise ValueError("時間碼不正確")
        points.append({"s":int(s),"t":plain(t,400)})
        previous=s
    docs=guide.get("docs",[])
    if not isinstance(docs,list) or len(docs)>8 or not all(isinstance(d,str) and re.fullmatch(r"[0-9]{1,12}",d) for d in docs):raise ValueError("講義編號不正確")
    return {"focus":plain(guide.get("focus"),90),"points":points,"question":plain(guide.get("question"),300),"answer":plain(guide.get("answer"),500),"docs":docs}

def read(folder,info,duration,docs,warnings):
    path=folder/"guide.json"
    if not path.exists() and not path.is_symlink():
        path=folder/"auto_guide.json"
    if not path.exists():return None
    try:
        if path.is_symlink() or path.stat().st_size>65536:raise ValueError()
        g=validate(json.loads(path.read_text("utf8")),info.get("key"),duration)
        g["docs"]=[d["id"] for d in docs if any(d["url"].endswith("#/"+aid) for aid in g["docs"])]
        return g
    except (ValueError,OSError,TypeError,KeyError):
        warnings.append(folder.name+" 的整合筆記需重新核對，暫時只顯示自動對照。")
        return None
