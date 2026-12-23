"""Reading view and multipart digest. Only fixed markup, no external resources."""
import base64
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import hashlib
from html import escape

_FONT="-apple-system,BlinkMacSystemFont,'PingFang TC','Microsoft JhengHei',sans-serif"
_CSS="""
*{box-sizing:border-box}
[hidden]{display:none!important}
:root{--ink:#153b32;--deep:#084c3d;--jade:#086f55;--mint:#e4f4e9;--paper:#f6f6ef;--line:#dce4d9;--dim:#546c63;--white:#fffefa;--bar:80px}
body{margin:0;color:var(--ink);background:var(--paper);overflow-wrap:anywhere;font:1rem/1.75 FONT}
h1,h2,h3,p{margin:0}a{color:inherit;text-decoration:none}
button,input,select{font:inherit;color:inherit;min-height:44px;min-width:0;padding:8px 12px;border:1px solid var(--line);background:var(--white);border-radius:10px;line-height:1.5}
button,summary{cursor:pointer;font-weight:600}
button{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:44px}
button:hover,nav a:hover{background:#edf3ec}
button[aria-pressed=true],button[aria-expanded=true]{color:var(--white);background:var(--deep)}
:focus-visible{outline:3px solid var(--jade);outline-offset:2px}
.wrap,main{max-width:1270px;margin:auto;padding-inline:clamp(18px,4vw,56px)}
.top{position:sticky;top:0;z-index:5;background:var(--paper)}
.wrap,.brand,.tools,.sectionHead,.pager{display:flex;align-items:center;justify-content:space-between;gap:8px}
.wrap{padding-block:calc(10px + env(safe-area-inset-top)) 10px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.brand{padding:0;background:transparent;border:none;font-size:1.375rem;letter-spacing:.04em}
.brand svg{width:40px;height:40px}
h1{font-size:1rem;font-weight:550;line-height:1.5;color:var(--dim);margin-right:auto;border-left:1px solid var(--line);padding-left:14px;margin-left:6px}
.tools{margin-left:auto;flex-wrap:wrap;gap:6px}.tools button{font-size:.9375rem}
#catalogToggle{display:none}
.ic{width:18px;height:18px;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.8}
main{display:grid;grid-template-columns:clamp(260px,26%,320px) minmax(0,1fr);align-items:start;gap:clamp(16px,2vw,28px);padding-block:22px 48px}
main>*,nav a,.tools,.pager{min-width:0}
nav,article,#empty{border:1px solid var(--line);background:var(--white);border-radius:18px;padding:20px}
nav{position:sticky;top:var(--bar);max-height:calc(100vh - var(--bar) - 14px);max-height:calc(100dvh - var(--bar) - 14px);display:flex;flex-direction:column;gap:10px;overflow:auto;scrollbar-width:thin}
.sectionHead{flex-wrap:wrap}.sectionHead b{font-size:1.125rem}
#scope,#query{width:100%;flex:none;-webkit-appearance:none;appearance:none}
#scope{padding-right:34px;background-image:linear-gradient(45deg,transparent 50%,currentColor 50%),linear-gradient(135deg,currentColor 50%,transparent 50%);background-position:right 18px center,right 12px center;background-size:6px 6px;background-repeat:no-repeat;text-overflow:ellipsis;cursor:pointer}
@media(forced-colors:active){#scope{appearance:auto;background-image:none}}
#query::placeholder{color:var(--dim)}
#lessons{min-height:70px;overflow:auto;scrollbar-width:thin;margin:0 -4px;padding:4px}
#total,.eyebrow,small,.foot{font-size:.875rem;color:var(--dim)}
.group{font-size:.9375rem;margin:8px 0}
.cluster+.cluster{border-top:1px solid var(--line);margin-top:10px;padding-top:6px}
nav a{display:block;min-height:44px;border-radius:10px;padding:10px 12px;line-height:1.5}
nav a[aria-current=true]{background:var(--mint);color:#075640;box-shadow:inset 3px 0 var(--jade)}
nav span{color:var(--dim);font-size:.875rem;display:block}
article,aside,summary,#empty{scroll-margin-top:var(--bar)}
article{padding:clamp(22px,3.3vw,44px);border-radius:20px}
article+article{margin-top:22px}
article:focus{outline:none}
h2{font-size:clamp(1.5rem,3vw,2rem);letter-spacing:.015em;text-wrap:balance}
h3{font-size:1.1875rem;line-height:1.5;margin-bottom:6px}
.topic{border-top:1px solid var(--line);padding:22px 0}
.topic p{font-size:1.0625rem;line-height:1.85;text-wrap:pretty}
.topic h3 span{font-size:.9375rem;letter-spacing:.05em;color:var(--jade);margin-right:12px}
.first>p{font-size:1.125rem;font-weight:500}
.topic p.example{font-size:1rem;padding:8px 14px;border-radius:0 10px 10px 0;border-left:3px solid #d99c4b;background:#fff8eb}
mark{background:#fff0b6;color:inherit;font-weight:600}
small{display:block;margin-top:8px}
summary{min-height:44px;color:var(--jade);font-size:1rem;padding:9px 0;line-height:1.65}
summary:hover{text-decoration:underline;text-underline-offset:4px}
.refs{color:var(--dim);padding:10px 14px;background:#f2f7f1;border-radius:10px}
.refs p{font-size:1rem;white-space:break-spaces}
.refs b{color:var(--deep)}.refs p+p{margin-top:8px}
aside,.warn{background:#fff1dd;padding:16px 20px;border-left:4px solid #b86a2d;border-radius:0 12px 12px 0;color:#673a11;margin-bottom:18px}
aside>div{padding:6px 0}aside small{color:#744920}
.quiz{padding:4px 0;border-top:1px solid var(--line)}
.quiz .refs{margin:8px 0}.prep{margin-bottom:10px}.foot{margin-top:24px}
.pager{margin-top:22px;padding-top:14px;border-top:1px solid var(--line);gap:4px;flex-wrap:wrap}
.pager button{background:var(--mint);border:0;color:#09513e}
.pager .backTop{background:transparent;margin:auto;color:var(--jade)}
.pager button:hover{background:#cfebdc}
@media screen{
 .largeText :is(.topic p,.quiz,.refs p,aside p,.warn){font-size:1.25rem;line-height:1.95}
 .largeText summary{font-size:1.125rem}
 .largeText article h3{font-size:1.375rem!important}
}
@media(max-width:1000px){nav{padding:15px}.wrap,main{padding-inline:18px}article{padding:22px}}
@media(max-width:760px){
 .wrap,main{padding-inline:max(14px,env(safe-area-inset-left)) max(14px,env(safe-area-inset-right))}
 .wrap{gap:5px;padding-block:calc(9px + env(safe-area-inset-top)) 9px}
 .brand svg{width:36px;height:36px}.brand{font-size:1.25rem}
 .tools{gap:4px}.tools button{font-size:.875rem;padding:8px 10px}
 .enhanced #catalogToggle{display:inline-flex}
 #print span{display:none}
 main{display:block;padding-block:12px 30px}
 nav{position:static;margin-bottom:12px;max-height:none}
 .enhanced:not(.browsing) nav{display:none}
 #lessons{max-height:clamp(140px,39vh,340px);max-height:clamp(140px,39dvh,340px)}
 article{padding:18px;border-radius:16px}article+article{margin-top:14px}
 .topic{padding:14px 0 10px}.topic p{font-size:1rem}
 .pager button{font-size:.875rem;padding:9px 7px}
 .refs b{display:block}aside,.warn{padding:14px 16px}
}
@media(max-width:520px){h1{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}}
@media(max-width:370px){.brand b{display:none}.wrap,main{padding-inline:10px}article{padding:15px}}
@media screen and (max-height:470px){.top,nav{position:static}nav{max-height:none}#lessons{max-height:50vh}}
@media print{
 nav,header,#empty,.top,.pager{display:none!important}
 main{display:block;max-width:none;padding:0}
 body,article,.topic p,.first p,.refs,.quiz,.quiz summary{background:white;color:black;font-size:11pt}
 article{padding:0;border:0}article+article{break-before:page;margin:0}
 .topic,details,aside>div{break-inside:avoid}h2,h3{break-after:avoid}
}
""".replace("FONT",_FONT)
_JS="""
const by=id=>document.getElementById(id);
const rows=Array.from(document.querySelectorAll('article'));
const groups=[...document.querySelectorAll('nav .cluster')];
const norm=s=>s.normalize('NFKC').toLowerCase().trim();
const names=rows.map(r=>r.dataset.course);
const texts=rows.map((r,i)=>norm(r.textContent+' '+(by('notice'+i)?.textContent||'')));
const links=rows.map((r,i)=>by('jump'+i));
const small=matchMedia('(max-width:760px)'),toggle=by('catalogToggle'),topbar=document.querySelector('.top');
let visible=[],current=-1,frame=0,offset=80,readingY=0;
function measure(){
 offset=getComputedStyle(topbar).position==='sticky'?Math.ceil(topbar.getBoundingClientRect().height)+14:12;
 document.documentElement.style.setProperty('--bar',offset+'px');
}
function catalog(open){
 open=small.matches&&open;
 document.body.classList.toggle('browsing',open);
 toggle.setAttribute('aria-expanded',String(open));
}
function active(i){
 if(current===i)return;
 if(current>=0)links[current].removeAttribute('aria-current');
 current=i;
 if(i<0)return;
 const a=links[i],list=by('lessons');
 a.setAttribute('aria-current','true');
 if(!small.matches&&!list.matches(':hover')&&!list.contains(document.activeElement)){
  const item=a.getBoundingClientRect(),box=list.getBoundingClientRect();
  if(item.top<box.top)list.scrollTop+=item.top-box.top;
  else if(item.bottom>box.bottom)list.scrollTop+=item.bottom-box.bottom;
 }
}
function track(){
 frame=0;
 if(!visible.length||document.body.classList.contains('browsing'))return;
 if(scrollY>0&&Math.ceil(scrollY+innerHeight)>=document.documentElement.scrollHeight-1){active(visible[visible.length-1]);return}
 let lo=0,hi=visible.length;
 while(lo<hi){
  const mid=(lo+hi)>>1;
  if(rows[visible[mid]].getBoundingClientRect().top<=offset+40)lo=mid+1;else hi=mid;
 }
 active(visible[Math.max(0,lo-1)]);
}
function choose(i){
 if(!rows[i]||rows[i].hidden)return;
 catalog(false);
 rows[i].tabIndex=-1;
 rows[i].focus({preventScroll:true});
 rows[i].scrollIntoView({block:'start'});
 active(i);
}
function home(){
 catalog(false);window.scrollTo(0,0);by('home').focus({preventScroll:true});
}
function button(text,fn,cls){
 const b=document.createElement('button');b.textContent=text;b.type='button';b.className=cls;b.onclick=fn;return b;
}
for(const name of new Set(names))by('scope').add(new Option(name,name));
rows.forEach((r,i)=>{
 links[i].onclick=e=>{e.preventDefault();choose(i)};
 const pager=document.createElement('div');
 pager.className='pager';
 pager.append(button('← 上一篇',()=>choose(visible[visible.indexOf(i)-1]),'prev'),
              button('回頁首 ↑',home,'backTop'),
              button('下一篇 →',()=>choose(visible[visible.indexOf(i)+1]),'next'));
 r.append(pager);
});
function filter(){
 const course=by('scope').value,q=norm(by('query').value);
 visible=[];
 rows.forEach((r,i)=>{
   r.hidden=!!((course&&course!==names[i])||!texts[i].includes(q));
   links[i].hidden=r.hidden;
   if(by('notice'+i))by('notice'+i).hidden=r.hidden;
   if(!r.hidden)visible.push(i);
 });
 visible.forEach((i,n)=>{
  rows[i].querySelector('.prev').hidden=n===0;
  rows[i].querySelector('.next').hidden=n===visible.length-1;
 });
 for(const g of groups)g.hidden=!g.querySelector('a:not([hidden])');
 by('alerts').hidden=!by('alerts').querySelector('div:not([hidden])');
 by('total').textContent=visible.length+' 份筆記';
 by('empty').hidden=visible.length!==0;
 by('lessons').scrollTop=0;
 readingY=0;window.scrollTo(0,0);active(visible[0]??-1);
}
function browse(){
 const open=!document.body.classList.contains('browsing');
 if(open)readingY=scrollY;
 catalog(open);window.scrollTo(0,open?0:readingY);
 if(open&&current>=0)links[current].scrollIntoView({block:'nearest'});
}
document.body.classList.add('enhanced');
by('home').onclick=home;
toggle.onclick=browse;
by('fontSize').onclick=()=>{
 const anchor=scrollY>0&&!document.body.classList.contains('browsing')&&rows[current];
 const position=anchor&&anchor.getBoundingClientRect().top;
 const large=document.body.classList.toggle('largeText');
 if(anchor)window.scrollBy(0,anchor.getBoundingClientRect().top-position);
 by('fontSize').setAttribute('aria-pressed',String(large));
};
by('scope').addEventListener('change',filter);by('query').addEventListener('input',filter);
by('query').addEventListener('keydown',e=>{
 if(e.key==='Enter'&&!e.isComposing&&visible.length){e.preventDefault();choose(visible[0])}
});
document.addEventListener('keydown',e=>{
 if(e.isComposing||e.altKey||e.ctrlKey||e.metaKey)return;
 if(e.key==='/'&&!e.target.matches('input,select')){
  e.preventDefault();if(small.matches&&!document.body.classList.contains('browsing'))browse();by('query').focus();
 }
 if(e.key==='Escape'&&document.body.classList.contains('browsing')&&!by('query').value){browse();toggle.focus({preventScroll:true})}
});
window.addEventListener('scroll',()=>{if(!frame)frame=requestAnimationFrame(track)},{passive:true});
window.addEventListener('resize',()=>{if(!small.matches)catalog(false);measure()});
if(window.ResizeObserver)new ResizeObserver(measure).observe(topbar);
measure();filter();
let closed=null;
window.addEventListener('beforeprint',()=>{
 if(closed)return;
 closed=[...document.querySelectorAll('details:not([open])')];for(const d of closed)d.open=true;
});
window.addEventListener('afterprint',()=>{for(const d of closed||[])d.open=false;closed=null});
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
<body><header class="top"><div class="wrap">
<button id="home" class="brand" aria-label="課讀，回到頁首"><svg viewBox="0 0 42 42" aria-hidden="true"><rect width="42" height="42" rx="13" fill="#084a3b"/><path d="M6 15q8 0 14 6v14Q14 29 6 29Z" fill="#f2f6df"/><path d="M36 15q-8 0-14 6v14q6-6 14-6Z" fill="#7be6b4"/><path d="M21 18c-7-5-4-10 2-13 3 7 1 10-2 13" fill="#a5f0c1"/></svg><b>課讀</b></button>
<h1>複習筆記</h1>
<div class="tools">
<button id="catalogToggle" aria-controls="catalog" aria-expanded="false" aria-label="目錄與搜尋"><svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg>目錄</button>
<button id="fontSize" aria-pressed="false" aria-label="放大內文">大字</button>
<button id="print" aria-label="列印或另存 PDF"><svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="M6 8V3h12v5M6 18H3V8h18v10h-3M6 14h12v7H6zM16 11h2"/></svg><span>列印 / PDF</span></button>
</div></div></header>
<main><nav id="catalog" aria-label="課程目錄">
<div class="sectionHead"><b>課程目錄</b><p id="total" aria-live="polite"></p></div>
<select id="scope" aria-label="選擇課程"><option value="">所有課程</option></select>
<input id="query" aria-label="搜尋筆記" placeholder="搜尋概念、章節、題目或日期" type="search" autocomplete="off" spellcheck="false">
<div id="lessons">"""
            +_contents(_group(cards))+'</div></nav><div>'+_alerts(cards)+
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
