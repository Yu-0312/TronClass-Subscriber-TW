"""Validate observed course video URLs and safe lesson titles."""
from urllib.parse import urlsplit,parse_qs
import re
import subscriber as s
EXPLICIT=re.compile(r"YouTube|課程影片|授課影片|上課影片|教學影片|課堂錄影|錄播教材",re.I)
NUMBER=re.compile(r"^第?\s*(\d{1,2})\s*[-－–.．]\s*\d{1,2}(?![\d./-])\s*([^\d\s][^\n]+)")
CHAPTER=re.compile(r"(?:(?:\bch(?:apter)?\.?\s*|第\s*)(\d{1,2})(?!\d))",re.I)
UNRELATED=re.compile(r"測驗|考試|作業|繳交|課程評量|回饋表|問卷|簽到|點名|出席|互評|表單|填寫|作答|報名|練習題|討論區|PPT|Google\s*Form|報告|博覽會|展覽|閱讀|補充資料|網站|統計表|意見|活動報名|說明會|回覆|投票|預約|簡報|評分|考核|填答|調查|清單|連署|調課|公告|休假|停課|學習單|繳交|survey|slides|forms|quiz|exam|attendance|assignment",re.I)

def check(ok,msg):
    if not ok: raise ValueError(msg)

def youtube(raw):
    check(isinstance(raw,str) and len(raw)<2048 and re.fullmatch(r"https://[A-Za-z0-9.-]+/[^\s\\]+",raw)
          and not re.search(r"[\x00-\x1f]|\.\./|%2e",raw,re.I),"必須來自本次瀏覽器顯示的 HTTPS 影片網址")
    u=urlsplit(raw)
    host=u.hostname or ""
    path=u.path.rstrip("/")
    q=parse_qs(u.query,keep_blank_values=True)
    ids=q.get("v",[])
    if host=="youtu.be":
        vid=path[1:]
    elif host in {"youtube.com","www.youtube.com","m.youtube.com","youtube-nocookie.com","www.youtube-nocookie.com"}:
        if path=="/watch" and len(ids)==1:
            vid=ids[0]
        else:
            m=re.fullmatch(r"/(?:embed|shorts|live)/([a-zA-Z0-9_-]{11})",path)
            check(m,"只接受單支 YouTube 影片")
            vid=m[1]
    else:raise ValueError("本次實際目的地不是 YouTube")
    check(len(ids)<=1 and all(x==vid for x in ids),"多個互相矛盾的影片")
    return s.video_id(vid)

def lecture(mod,title):
    if UNRELATED.search(title):return False
    if EXPLICIT.search(title):return True
    section=NUMBER.search(title)
    chapter=CHAPTER.search(mod)
    return bool(section and chapter and int(section[1])==int(chapter[1]) and not
                re.search(r"^\s*(週|日|月|星期|禮拜|時|上午|下午|晚上)",section[2]))

