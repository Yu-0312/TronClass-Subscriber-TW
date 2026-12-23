"""Private, authenticated export for the public, static Kedu reader.

The export contains data only. Do not export the raw archive, UI HTML, account,
API keys, URLs, profile, calendar, or delivery ledger to a reader.
"""
from __future__ import annotations

import base64
import json
import math
import os
from pathlib import Path
import re

MAGIC=b"KEDULIB1"
MAX_SIZE=32*1024*1024


def _str(v,limit=18000):
    return v[:limit] if isinstance(v,str) else ""


def _pairs(v):
    return [[_str(r[0],260),_str(r[1])] for r in v if isinstance(r,list) and len(r)==2]


def _point(p):
    item={"question":_str(p.get("question")),"text":_str(p.get("text")),
          "refs":_pairs(p.get("refs",[]))}
    for field,limit in (("heading",180),("example",1800),("emphasis",220)):
        value=_str(p.get(field),limit).strip()
        if value and (field!="emphasis" or value in item["text"]):
            item[field]=value
    return item


def _clock(t):
    s=int(t)
    h,s=divmod(s,3600)
    m,s=divmod(s,60)
    return (f"{h:02}:" if h else "")+f"{m:02}:{s:02}"


def _transcript(root,identifier):
    if not re.fullmatch(r"[0-9]{1,12}/(?:[0-9]{1,12}|file-[a-f0-9]{14})",identifier):
        return []
    p=root/"data"/identifier/"media.json"
    if not p.is_file() or not p.resolve().is_relative_to(root.resolve()) or p.is_symlink():
        return []
    rows=[]
    for r in json.loads(p.read_bytes()).get("segments",[]):
        if not isinstance(r,dict):continue
        text=_str(r.get("text"))
        t=r.get("start")
        if text and type(t) in (float,int) and math.isfinite(t) and 0<=t<=86400:
            rows.append({"t":_clock(t),"text":text})
    return rows


def project(root:Path):
    p=Path(root)/"smart.json"
    if p.is_symlink():raise ValueError("Unexpected note location")
    db=json.loads(p.read_bytes())
    if db.get("version")!=1:raise ValueError("Unsupported note format")
    cards=[]
    for identifier,src in db["items"].items():
        card={k:_str(src.get(k),400) for k in ("course","title","kind","provider")}
        for k in ("points","quiz"):
            card[k]=[_point(p) for p in src.get(k,[]) if isinstance(p,dict)]
        card["notices"]=_pairs(src.get("notices",[]))
        card["partial"]=src.get("partial") is True
        card["transcript"]=_transcript(Path(root),identifier)
        if card["title"] and (card["points"] or card["transcript"]):
            cards.append(card)
    if not cards:raise ValueError("No notes to export")
    return {"version":1,"cards":cards}


def make(root:Path,key:str)->bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw=base64.b64decode(key,altchars=b"-_",validate=True)
    if len(raw)!=32:raise ValueError("Invalid viewer key")
    payload=json.dumps(project(root),ensure_ascii=False,separators=(",",":")).encode()
    if len(payload)+36>MAX_SIZE:raise ValueError("Reader file too large")
    nonce=os.urandom(12)
    return MAGIC+nonce+AESGCM(raw).encrypt(nonce,payload,MAGIC)
