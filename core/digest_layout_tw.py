"""Reading view and multipart digest. Only fixed markup, no external resources."""
import base64
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import hashlib
from html import escape

_FONT="-apple-system,BlinkMacSystemFont,'PingFang TC','Microsoft JhengHei',sans-serif"
_CSS="""
*{box-sizing:border-box}body{margin:0;color:#203a36;background:#fffefa;overflow-wrap:anywhere;font:16px/1.75 FONT}
h1,h2,h3,p{margin:0}a{color:inherit;text-decoration:none}a:hover{text-decoration:underline}
.top{background:#123f39;color:white}.wrap,main{max-width:1130px;margin:auto;padding:0 36px}
.wrap{display:flex;align-items:center;gap:22px;padding-block:20px}
.wrap h1{font-size:19px;letter-spacing:.06em;white-space:nowrap}
.tools{display:flex;flex:1;gap:8px;flex-wrap:wrap;min-width:0;margin-left:3vw}
input,select,button{padding:9px 12px;border:1px solid transparent;color:#16473e;background:#fff;border-radius:7px;min-width:0;max-width:100%;font:15px/1.4 FONT}
select{max-width:32%}input{flex:1 1 140px}button{cursor:pointer;background:#d9f2c7;font-weight:600}
main{display:grid;grid-template-columns:23% minmax(0,1fr);gap:6%;padding-bottom:80px}
nav{align-self:start;position:sticky;top:15px;max-height:95vh;overflow:auto;padding-top:36px}
#total,.group,.eyebrow,small,.refs{font-size:14px;color:#526b63}
.group{margin-top:20px;font-weight:700;color:#14574a;border-top:1px solid #dce5dc;padding-top:12px}
nav a{display:block;padding:6px 0;font-size:15px;line-height:1.5}
nav span{color:#557568;font-size:13px;display:block}
article{padding:36px 0 50px}article+article{border-top:2px solid #286455}
h2{font:700 clamp(26px,3vw,36px)/1.45 Georgia,'Songti TC','PMingLiU',serif;padding:4px 0 15px;color:#143e35}
h3{font-size:19px;line-height:1.5;margin-bottom:6px}
.topic{border-top:1px solid #dce5dc;padding:22px 0}.topic p{font-size:17px}
.topic span{font-size:14px;font-weight:700;letter-spacing:.05em;color:#267361;margin-right:12px}
.first p{font-size:20px;font-weight:500}.topic p.example{font-size:16px;padding:5px 15px;border-left:3px solid #e6b263;margin-top:10px}
mark{background:#f8e8ae;color:inherit;font-weight:600}
small{display:block;margin-top:8px}summary{cursor:pointer;color:#16634f;font-size:14px;font-weight:500;padding:6px 0}
.refs{padding-left:15px;border-left:2px solid #c9dacd}
aside,.warn{background:#fff2d8;padding:16px 22px;border-left:4px solid #d89632;color:#673a11;margin:22px 0}
aside>div{padding:6px 0}aside small{color:#744920}
.quiz{padding:8px 0;border-top:1px solid #d8e1d8}.quiz summary{font-size:16px;font-weight:600}
.quiz .refs{margin:8px 0}.prep{margin-bottom:10px}.foot{margin:28px 0 0;color:#576c62;font-size:14px}
[hidden]{display:none!important}#empty{padding-top:44px}
@media(max-width:750px){
.wrap,main{display:block;padding-inline:20px}.wrap{padding-block:14px}.tools{margin:10px 0 0}
select{max-width:40%}input{flex:1 1 50%}button{font-size:14px;padding:6px 10px}
nav{position:static;max-height:225px;padding:15px 0;border-bottom:1px solid #d8e1d8}
.group{margin:4px 0 0;border:0;padding:0}nav a{padding:3px 0}nav span{display:inline;margin-right:8px}
article{padding:24px 0 36px}.first p{font-size:18px}.topic p{font-size:16px}.topic{padding:16px 0}
}
@media print{
nav,header,#empty,.top{display:none}main{display:block;padding:0}body,.topic p,.first p{background:white;color:black;font-size:11pt}
article{padding:0}article+article{break-before:page;border:0}.topic,details,aside>div{break-inside:avoid}h2,h3{break-after:avoid}
}
""".replace("FONT",_FONT)
_JS="""
const by=id=>document.getElementById(id);
const rows=Array.from(document.querySelectorAll('article'));
const groups=[...document.querySelectorAll('nav .cluster')];
const norm=s=>s.normalize('NFKC').toLowerCase().trim();
const names=rows.map(r=>r.dataset.course);
const texts=rows.map((r,i)=>norm(r.textContent+' '+(by('notice'+i)?.textContent||'')));
for(const name of new Set(names))by('scope').add(new Option(name,name));
function filter(){
 const course=by('scope').value,q=norm(by('query').value);
 let count=0;
 rows.forEach((r,i)=>{
   r.hidden=!!((course&&course!==names[i])||!texts[i].includes(q));
   by('jump'+i).hidden=r.hidden;
   if(by('notice'+i))by('notice'+i).hidden=r.hidden;
   if(!r.hidden)count++;
 });
 for(const g of groups)g.hidden=!g.querySelector('a:not([hidden])');
 by('alerts').hidden=!by('alerts').querySelector('div:not([hidden])');
 by('total').textContent='目錄　'+count+' 份筆記';
 by('empty').hidden=count!==0;
}
by('scope').addEventListener('change',filter);by('query').addEventListener('input',filter);filter();
let closed=[];
window.addEventListener('beforeprint',()=>{closed=[...document.querySelectorAll('details:not([open])')];for(const d of closed)d.open=true});
window.addEventListener('afterprint',()=>{for(const d of closed)d.open=false;closed=[]});
by('print').onclick=()=>window.print();
"""
_ADVICE="AI 與語音辨識可能有誤，請對照原始教材。"
_WARNING="逐字稿可能未涵蓋完整錄影。"


def _labels(card):
    return " · ".join(card[k] for k in ("course","kind","provider"))


def _marked(point):
    text=point["text"]
    phrase=point.get("emphasis")
    if not isinstance(phrase,str) or not phrase or phrase not in text:
        return escape(text)
    prefix,_,tail=text.partition(phrase)
    return escape(prefix)+"<mark>"+escape(phrase)+"</mark>"+escape(tail)


def _citation(point,mail):
    pairs=point.get("refs",[])
    labels="　·　".join(escape(label) for label,_ in pairs)
    if not labels:return ""
    if mail:return '<div style="color:#526b63;font-size:13px;margin:5px 0 15px">'+labels+'</div>'
    quotes="".join("<p><b>"+escape(k)+"</b>　"+escape(v)+"</p>" for k,v in pairs)
    return ("<details class='source'><summary>核對來源　"+labels+
            "</summary><div class='refs'>"+quotes+"</div></details>")


def _contents(grouped,mail=False):
    lines=[]
    for course,items in grouped.items():
        lines.append('<div class="cluster"><p class="group" style="font-weight:700;color:#175649">'+escape(course)+'</p>')
        for i,x in items:
            label='<span>'+escape(x["kind"])+'</span>'
            ref=escape(x["title"])
            if mail:
                lines.append('<div style="margin:4px 0 8px">'+label+'　'+ref+'</div>')
            else:
                lines.append(f'<a id="jump{i}" href="#lesson{i}">'+label+ref+'</a>')
        lines.append('</div>')
    return "".join(lines)


def _alerts(cards,mail=False):
    entries=[]
    for i,c in enumerate(cards):
        if not c["notices"]:continue
        rows="".join('<p style="margin:4px 0">'+escape(text)+' <b>〔'+escape(label)+'〕</b></p>'
                     for label,text in c["notices"])
        entries.append(f'<div id="notice{i}"><b>'+escape(c["course"])+' · '+escape(c["title"])+'</b>'+rows+'</div>')
    if not entries and mail:return ""
    tag="div" if mail else "aside"
    attr=' style="padding:16px;background:#fff2d8;color:#69390f;border-left:4px solid #db9833;margin-bottom:18px"' if mail else ("" if entries else " hidden")
    return (f'<{tag} id="alerts"{attr}><h3 style="margin:0 0 8px">課程事項提醒</h3>'+
            "".join(entries)+'<small>以上為原文摘錄，作業與考試請以校方公告為準。</small></'+tag+'>')


def _article(i,c,mail=False):
    tag="section" if not mail else "div"
    out=[f'<article id="lesson{i}" data-course="{escape(c["course"])}">' if not mail else
         '<div style="margin:32px 0 20px;border-top:2px solid #286455;padding-top:18px">',
         '<div class="eyebrow" style="font-size:14px;color:#526b63">'+escape(_labels(c))+'</div>',
         '<h2 style="margin:4px 0 12px;color:#153e35;line-height:1.45">'+escape(c["title"])+'</h2>']
    if c["partial"]:out.append('<p class="warn" style="color:#904510">'+_WARNING+'</p>')
    for k,point in enumerate(c["points"],1):
        head=point.get("heading") or ""
        lead="核心概念" if k==1 else ""
        hint=escape(head) if head and head!=point["text"] else lead
        attr=(' style="padding-top:12px;border-top:1px solid #d8e1d8"' if mail
              else ' class="topic'+(' first' if k==1 else '')+'"')
        out.append(f'<{tag}{attr}>')
        if hint:
            number=f"<span>{k:02} </span>" if head and head!=point["text"] else ""
            out.append(f'<h3 style="margin:0 0 6px;font-size:18px;color:#154d41">{number}{hint}</h3>')
        out.append('<p style="margin:0">'+_marked(point)+'</p>')
        example=point.get("example")
        if example and example not in point["text"]:
            out.append('<p class="example" style="color:#704314;margin:8px 0"><b>例子　</b>'+escape(example)+'</p>')
        out.append(_citation(point,mail)+f'</{tag}>')
    if c["quiz"]:
        out.append('<h3 class="prep" style="color:#215a4e">自我檢查</h3>')
        for question in c["quiz"]:
            q=escape(question["question"])
            answer='<p style="margin:4px 0">'+escape(question["text"])+'</p>'+_citation(question,mail)
            out.append(('<p style="margin:12px 0 0"><b>'+q+'</b></p>'+answer) if mail else
                       ('<details class="quiz"><summary>'+q+'</summary>'+answer+'</details>'))
    out.append('</div>' if mail else '</article>')
    return "".join(out)


def _group(cards):
    grouped={}
    for i,item in enumerate(cards):
        grouped.setdefault(item["course"],[]).append((i,item))
    return grouped


def html(cards):
    cards=list(cards)
    digest=base64.b64encode(hashlib.sha256(_JS.encode()).digest()).decode()
    return ("""<!doctype html><html lang="zh-Hant-TW"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; script-src 'sha256-"""
            +digest+"""'"><title>課讀 · 複習筆記</title><style>"""+_CSS+"""</style></head>
<body><header class="top"><div class="wrap"><h1>課讀　複習筆記</h1><div class="tools">
<select id="scope" aria-label="選擇課程"><option value="">所有課程</option></select>
<input id="query" aria-label="搜尋筆記" placeholder="搜尋概念、章節、題目或日期" type="search">
<button id="print">列印／另存 PDF</button></div></div></header>
<main><nav aria-label="課程目錄"><p id="total" aria-live="polite"></p>"""
            +_contents(_group(cards))+'</nav><div>'+_alerts(cards)+
            '<p id="empty" hidden>沒有符合的筆記，請調整搜尋條件或同步課程。</p>'+
            "".join(_article(i,c) for i,c in enumerate(cards))+
            '<p class="foot">'+_ADVICE+' 列印時會展開來源與答案。</p></div></main><script>'+_JS+'</script></body></html>')


def _plain(cards):
    lines=[]
    for c in cards:
        if c["notices"]:
            lines.extend(["課程事項提醒 · "+c["course"]+" · "+c["title"],
                          *[label+"　"+quote for label,quote in c["notices"]],
                          "作業與考試以校方公告為準。",""])
    for c in cards:
        lines.extend([_labels(c),c["title"]])
        if c["partial"]:lines.append(_WARNING)
        for i,p in enumerate(c["points"],1):
            head=p.get("heading") or ""
            lines.append(f"{i:02} "+(head+"\n" if head and head!=p["text"] else "")+p["text"])
            if p.get("example") and p["example"] not in p["text"]:lines.append("例子　"+p["example"])
            lines.append("　·　".join(k for k,_ in p["refs"]))
        if c["quiz"]:lines.append("自我檢查")
        for p in c["quiz"]:
            lines.extend([p["question"],p["text"],"　·　".join(k for k,_ in p["refs"])])
        lines.append("")
    return "\n".join(lines+[_ADVICE])


def message(cards,sender,receiver):
    cards=list(cards)
    grouped=_group(cards)
    msg=EmailMessage()
    msg["From"],msg["To"]=sender,receiver
    msg["Date"]=formatdate(localtime=True)
    msg["Message-ID"]=make_msgid(domain=sender.rsplit("@",1)[-1])
    msg["Subject"]=f"課讀｜{len(cards)} 份複習筆記已更新"+(" · 含課程提醒" if any(x["notices"] for x in cards) else "")
    msg.set_content(_plain(cards))
    body=('<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>'
          '<body style="background:#f3f5ef;margin:0"><div style="margin:auto;max-width:680px;background:#fffefa;'
          'color:#203a36;overflow-wrap:anywhere;word-break:break-word;font:16px/1.75 '+_FONT+'">'
          '<div style="background:#123f39;color:#fff;padding:22px">'
          '<b style="font-size:22px">課讀　複習筆記</b>'
          f'<div style="color:#d3eadb">{len(grouped)} 門課　·　{len(cards)} 份筆記</div></div>'
          '<div style="padding:22px">'+_alerts(cards,True)+
          (_contents(grouped,True) if len(cards)>1 else '')+
          "".join(_article(i,c,True) for i,c in enumerate(cards))+
          '<small style="color:#506b64">'+_ADVICE+'</small></div></div></body></html>')
    msg.add_alternative(body,subtype="html")
    return msg
