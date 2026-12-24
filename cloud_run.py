"""課讀 private GitHub Actions runner.

Explicitly authorised HTTPS files and feeds, or a manually dispatched encrypted
campus handoff. No campus account, cookies or public artifacts. Raw inputs are
excluded from the saved archive. The desktop client only needs open_archive() and PyNaCl.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, urlsplit, unquote
import zipfile

BASE = Path(__file__).resolve().parent
MIB = 1024**2
MAX_ARCHIVE = 24 * MIB
MAX_FILES = 6000
MAX_SOURCE = 64
FEED_TYPES = {'.json','.rss','.atom','.xml'}
LIMITS = {'.pdf': 60*MIB, '.pptx': 60*MIB, '.ppt': 60*MIB,
          **{x: 512*1024 for x in FEED_TYPES}, '.srt': 4*MIB, '.vtt': 4*MIB,
          **{x: 256*MIB for x in ('.wav','.mp3','.m4a','.mp4','.webm')}}
MAGIC = b'KEDU-1\n'
COURSE = "1"
NAME = "雲端教材"


def check(condition):
    if not condition:
        raise ValueError('invalid cloud input')


def valid_name(name):
    # A closed set of filename shapes. Safe for Windows and POSIX clients.
    return (isinstance(name, str) and len(name) <= 220
            and re.fullmatch(r'(?:[a-zA-Z0-9_-]+/){0,5}[a-zA-Z0-9_-]+\.(?:json|html|txt|md|srt)', name)
            and not re.search(r'(?i)(?:^|/)(?:con|prn|aux|nul|com\d|lpt\d)(?:/|\.)', name))


def _box(key):
    from nacl.secret import SecretBox
    check(isinstance(key, str) and len(key) == 44)
    raw = base64.b64decode(key, altchars=b'-_', validate=True)
    check(len(raw) == SecretBox.KEY_SIZE)
    return SecretBox(raw)


def seal_archive(files, key):
    buf = io.BytesIO()
    check(0 < len(files) <= MAX_FILES)
    check(sum(map(len,files.values())) <= 4*MAX_ARCHIVE)
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            check(valid_name(name))
            z.writestr(name, data)
    blob = MAGIC + bytes(_box(key).encrypt(buf.getvalue()))
    check(len(blob) <= MAX_ARCHIVE)
    return blob


def open_archive(data: bytes, key: str) -> dict[str, bytes]:
    """Authenticate before interpreting the ZIP. Return plain bytes, never extract paths."""
    check(data.startswith(MAGIC) and len(data) <= MAX_ARCHIVE)
    raw = _box(key).decrypt(data[len(MAGIC):])
    result = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        check(0 < len(z.filelist) <= MAX_FILES)
        check(sum(x.file_size for x in z.filelist) <= 4*MAX_ARCHIVE)
        used = set()
        for row in z.filelist:
            name = row.filename
            check(valid_name(name) and name.casefold() not in used and name == row.orig_filename)
            check(row.compress_type == zipfile.ZIP_DEFLATED)
            used.add(name.casefold())
            result[name] = z.read(row)
    return result


def source(url, feed_ok=True):
    """Validate the entire URL, including percent escapes, before any DNS lookup."""
    check(isinstance(url, str) and 1 <= len(url) <= 2000)
    check(not re.search(r'[\s\x00-\x1f\x7f\\?#]', url))
    parsed = urlsplit(url)
    host = parsed.hostname or ''
    check(parsed.scheme == 'https' and parsed.netloc.lower() == host)
    check(len(host) <= 253 and re.fullmatch(
        r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host))
    check(not host.endswith(('.local','.localhost','.internal','.home','.test','.invalid')))
    path = unquote(parsed.path, errors='strict')
    check(path.startswith('/') and not re.search(r'[\x00-\x1f\x7f\\%?#;]', path))
    check(all(x not in ('.','..','') for x in path[1:].split('/')))
    ext = Path(path).suffix.lower()
    check(ext in LIMITS and (feed_ok or ext not in FEED_TYPES))
    return host, quote(path, safe='/._-'), ext


def addresses(host):
    entries = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    check(entries)
    for af, kind, proto, _, addr in entries:
        ip = ipaddress.ip_address(addr[0])
        check(ip.is_global and not ip.is_multicast and not ip.is_reserved)
        if ip.version == 6:
            check(not ip.ipv4_mapped and not ip.sixtofour and not ip.teredo
                  and ip not in ipaddress.ip_network('64:ff9b::/96'))
    return entries


class PinnedHTTPS(http.client.HTTPSConnection):
    """Connect to one validated sockaddr, still verify TLS against the original name."""
    def connect(self):
        for af, kind, proto, _, addr in addresses(self.host):
            raw = socket.socket(af,kind,proto)
            raw.settimeout(self.timeout)
            try:
                raw.connect(addr)
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError:
                raw.close()
        raise ConnectionError('connection failed')


def fetch(url, previous, budget):
    host, path, ext = source(url)
    client = PinnedHTTPS(host, timeout=25, context=ssl.create_default_context())
    headers = {'Accept-Encoding':'identity','User-Agent':'Kedu/0.6'}
    for field in ['ETag','Last-Modified']:
        if previous.get(field):
            headers['If-None-Match' if field=='ETag' else 'If-Modified-Since'] = previous[field]
    try:
        client.request('GET', path, headers=headers)
        response = client.getresponse()
        if response.status == 304 and previous.get('sha'):
            return None, previous
        check(response.status == 200 and response.getheader('Content-Encoding','identity')=='identity')
        cap = min(LIMITS[ext], budget[0])
        declared = response.getheader('Content-Length')
        check(declared is None or 0 < int(declared) <= cap)
        data = bytearray()
        deadline = time.monotonic() + 150
        while True:
            check(time.monotonic() < deadline)
            chunk = response.read1(min(128*1024, cap-len(data)+1))
            budget[0] -= len(chunk)
            if not chunk:
                break
            data.extend(chunk)
            check(len(data) <= cap)
        check(data and (declared is None or len(data) == int(declared)))
        meta = {'sha': hashlib.sha256(data).hexdigest()}
        for field in ['ETag','Last-Modified']:
            value = response.getheader(field)
            if value and re.fullmatch(r'[\x20-\x7e]{1,200}',value):
                meta[field]=value
        return data, meta
    finally:
        client.close()


def feed_links(url, data):
    host, _, ext = source(url)
    if ext == '.json':
        rows = json.loads(data)
    else:
        # Only explicit file enclosures. Ignore links in descriptions, HTML,
        # alternate pages and external entities. Require absolute same-host URLs.
        import xml.etree.ElementTree as ET
        raw = data if isinstance(data,str) else data.decode('utf-8-sig')
        check(len(raw) <= LIMITS[ext] and '\x00' not in raw)
        check(not re.search(r'<!\s*(DOCTYPE|ENTITY)',raw,re.I))
        doc = ET.fromstring(raw)
        atom = '{http://www.w3.org/2005/Atom}'
        if doc.tag == 'rss':
            rows = [el.get('url') for el in doc.findall('./channel/item/enclosure')]
        elif doc.tag == atom+'feed':
            rows = [el.get('href') for el in doc.findall('./'+atom+'entry/'+atom+'link')
                    if el.get('rel')=='enclosure']
        else:
            raise ValueError('unsupported feed format')
    check(isinstance(rows,list) and len(rows) <= MAX_SOURCE)
    for child in rows:
        check(source(child,False)[0] == host)
    return list(dict.fromkeys(rows))


def _ingest_worker():
    # Called in an isolated Python subprocess with no deployment credentials.
    sys.path.insert(0,str(BASE/'core'))
    src, base, aid, title, key = json.load(sys.stdin)
    src, base = Path(src), Path(base)
    suffix = src.suffix.lower()
    if suffix in ('.ppt','.pptx','.pdf'):
        if suffix == '.pdf':
            import handout_tw as reader
        else:
            import powerpoint_tw as reader
        check(reader.ingest(base,COURSE,src,aid,title,NAME,'') > 0)
    else:
        if suffix in ('.vtt','.srt'):
            import captions_tw as processor
        else:
            import media_tw as processor
        out = base/'data'/COURSE/aid
        result = processor.process(str(src),out)
        check(result.get('segments') and result.get('duration'))
        info = dict(key=key,course=NAME,title=title,module=NAME,origin='授權雲端來源',url='')
        (out/'info.json').write_text(json.dumps(info,ensure_ascii=False),encoding='utf-8')


def ingest(root, url, payload, key):
    _,path,ext=source(url,False)
    label = Path(unquote(path)).stem[:150]
    aid = str(int(hashlib.sha256((url+key).encode()).hexdigest()[:14],16) % 10**12)
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)
        src=tmp/('source'+ext)
        src.write_bytes(payload)
        stage = tmp/'output'
        stage.mkdir()
        opts = {k:os.environ[k] for k in ('HOME','PATH','LANG','TMPDIR','LC_ALL') if k in os.environ}
        subprocess.run([sys.executable,'-I','-B',str(Path(__file__).resolve()),'worker'],
                       input=json.dumps([str(src),str(stage),aid,label,key]).encode(),
                       env=opts, cwd=tmp, timeout=1800,check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        bundle=files_at(stage)
        check(bundle)
        for name,data in bundle.items():
            target=root/name
            if target.exists():
                check(target.read_bytes()==data)
        restore(root,bundle)


def restore(root,files):
    for name,data in files.items():
        check(valid_name(name))
        target=root/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)


def files_at(root):
    files={}
    total=0
    for path in root.rglob('*'):
        check(not path.is_symlink())
        if path.is_file():
            name=path.relative_to(root).as_posix()
            check(valid_name(name))
            total+=path.stat().st_size
            check(total <= MAX_ARCHIVE*4)
            files[name]=path.read_bytes()
    return files


def _demo():
    line = ('1\n00:00:00,000 --> 00:00:04,000\n這是課讀自製的離線示範字幕。\n\n'
            '2\n00:00:04,000 --> 00:00:12,000\n提取是指從記憶中找回資訊。例如看到同學的臉，想起她的名字。\n')
    return line.encode()


def sync_materials(root, config):
    demo = config.get('demo',False)
    sources = config.get('sources',[])
    check(isinstance(sources,list) and len(sources) <= MAX_SOURCE and type(demo) is bool)
    if demo:
        check(not sources and not config.get('ai_enabled') and not config.get('email_enabled'))
        sources = ['https://example.org/kedu-demo.srt']
    check(sources)
    state_path = root/'cloud.json'
    state = json.loads(state_path.read_bytes()) if state_path.exists() else {}
    budget = [512*MIB]
    links = []
    count = dict(created=0,cached=0,failed=0)
    for url in sources:
        try:
            ext = source(url)[2]
            incoming = feed_links(url,fetch(url,{},budget)[0]) if ext in FEED_TYPES else [url]
            check(len(links)+len(incoming) <= MAX_SOURCE)
            links.extend(incoming)
        except Exception:
            count['failed'] += 1
    for url in dict.fromkeys(links):
        tag = hashlib.sha256(url.encode()).hexdigest()
        previous = state.get(tag,{})
        try:
            if demo:
                data=_demo()
                new={'sha':hashlib.sha256(data).hexdigest()}
            else:
                data,new = fetch(url,previous,budget)
            if new['sha']==previous.get('sha'):
                count['cached']+=1
            else:
                check(data)
                ingest(root,url,data,new['sha'])
                count['created']+=1
            state[tag] = new
        except Exception:
            count['failed'] += 1
    state_path.write_text(json.dumps(state,sort_keys=True),encoding='utf-8')
    return count


def process(root, config):
    import notes_tw
    import smart_tw
    result=sync_materials(root, config)
    if not (root/'data').is_dir():
        raise RuntimeError('no usable materials')
    notes_tw.build(root,course_names={COURSE:NAME})
    fields=('ai_enabled','email_enabled','gemini_key','deepseek_key',
            'smtp_host','smtp_port','smtp_user','smtp_password','receiver')
    options={k:config[k] for k in fields if k in config}
    if options.get('email_enabled'):
        # Restrict the configured SMTP host to public DNS, with standard TLS ports.
        host=options.get('smtp_host','')
        check(source('https://'+host+'/check.srt')[0] == host.lower())
        check(int(options.get('smtp_port',465)) in (465,587))
        addresses(host)
    smart=smart_tw.run(root, options, progress=lambda _:None, course_ids=[COURSE])
    result['sent']=int(smart.get('sent',0))
    if result['failed']:
        result['stage']='source'
    elif smart.get('failed'):
        result['stage']='digest'
    result['failed']+=int(smart.get('failed',0))
    return result


class Store:
    """A private, separate Git ref. Encrypted snapshots, no force updates."""
    def __init__(self, repo, token):
        check(re.fullmatch(r'[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+',repo) and token)
        self.path='/repos/'+repo
        self.token=token
        self.tip=None

    def _call(self, path, body=None, raw=False, absent=False, delete=False):
        client=http.client.HTTPSConnection('api.github.com',timeout=90)
        headers={'Authorization':'Bearer '+self.token, 'User-Agent':'Kedu/0.6',
                 'Accept':'application/vnd.github.raw+json' if raw else 'application/vnd.github+json',
                 'X-GitHub-Api-Version':'2022-11-28'}
        req=None if body is None else json.dumps(body).encode()
        if req:
            headers['Content-Type']='application/json'
        method='GET' if body is None else ('PATCH' if path.startswith('/git/refs/') else 'POST')
        if delete:
            check(body is None and re.fullmatch('/git/refs/heads/kedu-input-[0-9a-f]{12}', path))
            method='DELETE'
        try:
            client.request(method,self.path+path,req,headers)
            response=client.getresponse()
            if response.status==404 and absent:
                return None
            if delete:
                check(response.status==204)
                return None
            check(response.status in (200,201))
            limit=100*MIB if raw and path.startswith('/contents/source.enc?ref=') else MAX_ARCHIVE
            data=response.read(limit+1)
            check(0<len(data)<=limit)
            return data if raw else json.loads(data)
        finally:
            client.close()

    def read(self,key):
        info=self._call('')
        check(info.get('private') is True and not info.get('archived'))
        branch=self._call('/git/ref/heads/kedu-data',absent=True)
        if branch is None:
            return {}
        self.tip=branch['object']['sha']
        check(re.fullmatch('[a-f0-9]{40}',self.tip))
        return open_archive(self._call('/contents/notes.enc?ref='+self.tip,raw=True),key)

    def has_reader(self):
        return bool(self.tip and self._call('/contents/library.kedu?ref='+self.tip,absent=True))

    def save(self,archive,reader=None):
        entries=[]
        for name,content in [('notes.enc',archive),('library.kedu',reader)]:
            if content is None:
                continue
            blob=self._call('/git/blobs',{'encoding':'base64',
                'content':base64.b64encode(content).decode('ascii')})
            entries.append({'path':name,'mode':'100644','type':'blob','sha':blob['sha']})
        tree=self._call('/git/trees',{'tree':entries})
        commit=self._call('/git/commits',{'message':'Update encrypted course notes',
                         'tree':tree['sha'],'parents':[self.tip] if self.tip else []})
        if self.tip:
            self._call('/git/refs/heads/kedu-data',{'sha':commit['sha'],'force':False})
        else:
            self._call('/git/refs',{'ref':'refs/heads/kedu-data','sha':commit['sha']})
        self.tip=commit['sha']


# Only these fixed stage names and counters may reach the workflow log.
_stage='configuration'


def campus_job(db,root,original,packet):
    global _stage
    import campus_packet_tw
    import campus_tw

    sha=packet['sha']
    branch='heads/kedu-input-'+sha[:12]
    _stage='input_download'
    data=db._call('/contents/source.enc?ref='+sha,raw=True)
    _stage='input_verification'
    snap=campus_packet_tw.open_packet(data,packet['key'],root)
    del data
    # Both markers are authenticated inside their respective encrypted archives.
    # An unmarked v0.9.1 archive is tied to the legacy campus, never to the new one.
    site=snap.get('origin',campus_tw.LEGACY)
    cid=snap['course_id']
    check(re.fullmatch('[0-9]{1,12}',cid))
    if original:
        check(original.get('campus-origin.txt',campus_tw.LEGACY.encode())==site.encode())
        check('cloud.json' not in original and
              {name.split('/')[1] for name in original if name.startswith('data/')}=={cid})
        # Preserve older lessons. A packet cannot supply any prior transcript.
        restore(root,{n:v for n,v in original.items() if not (root/n).exists()})
    _stage='input_cleanup'
    ref=db._call('/git/ref/'+branch)
    check(ref['object']['sha']==sha)
    db._call('/git/refs/'+branch,delete=True)
    (root/'campus-origin.txt').write_bytes(site.encode())
    with campus_tw.use(site):
        return _campus_notes(root,snap,cid)


def _campus_notes(root,snap,cid):
    global _stage
    import campus_media_tw
    import notes_tw
    import smart_tw

    _stage='media'
    counts=campus_media_tw.consume(root,allow_public_media=True)
    result={k:int(counts[k]) for k in ('created','cached','failed','activities','visits',
                                       'links','videos','segments','pages','handouts','pending')}
    result.update(sent=0,audio=int(counts['videos']))
    if counts['failed'] or (snap.get('lesson') and not counts['videos']):
        reason={'handout_failed':'pdf','media_failed':'audio'}.get(counts.get('status'),'source')
        result.update(failed=max(result['failed'],1),stage=reason)
        return result
    _stage='summarization'
    names={cid:counts['course_name']}
    notes_tw.build(root,course_names=names)
    local=smart_tw.run(root,{'course_names':names,'ai_enabled':False,'email_enabled':False},
                       progress=lambda _:None,course_ids=[cid])
    check(not local.get('sent'))
    if local['failed']:
        result.update(failed=int(local['failed']),stage=_stage)
    return result


def run():
    global _stage
    _stage='configuration'
    check(os.environ.get('GITHUB_ACTIONS')=='true')
    event=os.environ.get('GITHUB_EVENT_NAME')
    check(event in ('schedule','workflow_dispatch'))
    config=json.loads(os.environ.pop('KEDU_CONFIG'))
    token=os.environ.pop('KEDU_TOKEN')
    repo=os.environ['GITHUB_REPOSITORY']
    key=config['archive_key']
    _box(key)
    reader=config.get('reader_key')
    if 'reader_key' in config:
        _box(reader)
    campus='campus' in config
    if campus:
        packet=config['campus']
        check(event=='workflow_dispatch' and reader and config.get('demo',False) is False
              and not any(config.get(k) for k in ('sources','ai_enabled','email_enabled','email_preview'))
              and isinstance(packet,dict) and re.fullmatch('[0-9a-f]{40}',packet['sha'])
              and isinstance(packet['key'],str) and packet['key'])
    os.umask(0o077)
    sys.path.insert(0,str(BASE/'core'))
    _stage='archive_read'
    db=Store(repo,token)
    original=db.read(key)
    if original and 'cloud.json' in original:
        demo_tag=hashlib.sha256(b'https://example.org/kedu-demo.srt').hexdigest()
        saved=json.loads(original['cloud.json'])
        if config.get('demo'):
            check(set(saved)=={demo_tag})
        elif set(saved)=={demo_tag}:
            original={}
        else:
            check(not campus)
    elif original:
        check(campus)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        if campus:
            _stage='campus_import'
            result=campus_job(db,root,original,packet)
            if result['failed']:
                return result
        else:
            _stage='cloud_sync'
            restore(root,original)
            result=process(root,config)
        _stage='archive_validation'
        current=files_at(root)
        # Regenerating the HTML headers alone should not grow the encrypted history.
        def state(files):
            return {k:v for k,v in files.items() if not k.endswith('.html')}
        changed=not original or state(original)!=state(current) or set(current)!=set(original)
        if changed or (reader and not db.has_reader()):
            archive=seal_archive(current,key)
            if reader:
                _stage='reader_export'
                import library_tw
                library=library_tw.make(root,reader)
                _stage='storage'
                db.save(archive,library)
            else:
                _stage='storage'
                db.save(archive)
        return result


def report_failure(display, stage):
    # Only fixed messages may become workflow commands. No raw errors or inputs.
    tips={
        'configuration':'請從課讀重新部署私人同步，或重新送出單次教材。',
        'source':'有部分教材無法使用，請在本機確認連結與下載權限。',
        'cloud_sync':'請確認教材可以直接讀取，並檢查整理與寄信設定。',
        'digest':'摘要或寄信未完成。請先核對信箱與服務設定，避免重寄。',
        'archive_read':'請檢查私人倉庫及本機閱讀金鑰，保留舊筆記。',
        'storage':'儲存失敗。請檢查私人倉庫寫入權限和可用空間。',
        'reader_export':'線上閱讀檔產生失敗。請檢查筆記大小和閱讀金鑰。',
        'audio':'影片處理失敗。請重新核對可用音訊或字幕。',
        'pdf':'講義處理失敗。請核對講義是否可下載及閱讀。',
    }
    tip=tips.get(stage,'請到課讀查看任務狀態並在本機核對教材。')
    os.write(display,('::error title=課讀同步未完成::'+tip+'\n').encode('utf-8'))


if __name__=='__main__':
    if sys.argv[1:]==['worker']:
        _ingest_worker()
    else:
        # Suppress third-party diagnostics and potential workflow command injection.
        display=os.dup(1)
        with open(os.devnull,'wb') as null:
            os.dup2(null.fileno(),1)
            os.dup2(null.fileno(),2)
        try:
            counts=run()
            line='Kedu: new={created:d}, unchanged={cached:d}, sent={sent:d}, failed={failed:d}\n'
            if 'activities' in counts:
                line+=('Campus: activities={activities:d}, visits={visits:d}, links={links:d}, '
                       'audio={audio:d}, segments={segments:d}, handouts={handouts:d}, '
                       'pages={pages:d}, pending={pending:d}\n')
                if counts.get('stage'):
                    line+='Failure stage: '+counts['stage']+'\n'
            os.write(display,line.format(**counts).encode('ascii'))
            code=1 if counts['failed'] else 0
            if code:report_failure(display,counts.get('stage','cloud_sync'))
        except Exception:
            report_failure(display,_stage)
            os.write(display,('Kedu: failed. Failure stage: '+_stage+'. No sensitive details logged.\n').encode('ascii'))
            code=1
        finally:
            os.close(display)
        sys.exit(code)
