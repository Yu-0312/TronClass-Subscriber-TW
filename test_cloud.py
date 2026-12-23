"""Offline GitHub Actions checks. No campus, remote provider or SMTP credentials."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import cloud_run as runner

sys.path.insert(0,str(Path(__file__).resolve().parent/'core'))
import smart_tw

LINK = 'https://example.org/1.srt'
FEED = 'https://example.org/list.json'


class FailureNotices(unittest.TestCase):
    def test_redacted_annotations(self):
        import subprocess
        env=dict(GITHUB_ACTIONS="true",GITHUB_EVENT_NAME="workflow_dispatch",
                 KEDU_CONFIG="private detail",KEDU_TOKEN="never log me")
        safe={k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","PATH","TEMP","TMP") if k in os.environ}
        result=subprocess.run([sys.executable,"-I","-B","cloud_run.py"],cwd=runner.BASE,
                              capture_output=True,env={**safe,**env},timeout=20)
        self.assertEqual(result.returncode,1)
        self.assertIn("::error title=課讀同步未完成::",result.stdout.decode())
        self.assertNotIn(b"private detail",result.stdout+result.stderr)
        self.assertNotIn(b"never log me",result.stdout+result.stderr)
        with patch.object(os,"write") as out:
            runner.report_failure(1,"untrusted\n::warning::malicious")
            data=out.call_args.args[1]
            self.assertNotIn(b"untrusted",data)
            self.assertEqual(data.count(b"\n"),1)

class Cloud(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.key=base64.urlsafe_b64encode(os.urandom(32)).decode()
        block=patch('socket.getaddrinfo',side_effect=AssertionError('unexpected network'))
        self.dns=block.start()
        self.addCleanup(block.stop)

    def test_demo_and_private_restore(self):
        first=runner.process(self.root,dict(demo=True))
        self.assertEqual(first,dict(created=1,cached=0,failed=0,sent=0))
        expected=runner.files_at(self.root)
        self.assertIn('smart.html', expected)
        self.assertIn('index.html', expected)
        self.assertIn('自製',next(p for n,p in expected.items() if n.endswith('/transcript.txt')).decode())
        self.assertEqual(len(json.loads(expected['smart.json'])['items']),1)
        cipher=runner.seal_archive(expected,self.key)
        self.assertNotIn(b'smart.json',cipher)
        self.assertNotIn('自製'.encode(),cipher)
        self.assertEqual(runner.open_archive(cipher,self.key),expected)
        with tempfile.TemporaryDirectory() as d:
            restored=Path(d)
            runner.restore(restored,runner.open_archive(cipher,self.key))
            with patch.object(runner,'ingest',side_effect=AssertionError('duplicate')):
                again=runner.process(restored,dict(demo=True))
                self.assertEqual(again,dict(created=0,cached=1,failed=0,sent=0))

    def test_demo_never_sends(self):
        for item in [dict(ai_enabled=True),dict(email_enabled=True),dict(sources=[LINK])]:
            with self.assertRaises(ValueError):
                runner.sync_materials(self.root, dict(demo=True,**item))

    def test_archive_rejects_corruption_and_bad_paths(self):
        data=runner.seal_archive({'index.html':b'text'},self.key)
        wrong=base64.urlsafe_b64encode(os.urandom(32)).decode()
        for cipher,key in [(data[:-2],self.key),(data,wrong)]:
            with self.assertRaises(Exception):
                runner.open_archive(cipher,key)
        for name in ['../../../file.txt','C:/path.html','/absolute.md',r'..\x.txt','name.sh','nul.txt','bad/con/hey.txt']:
            with self.assertRaises(ValueError):
                runner.seal_archive({name:b'bad'},self.key)
        tmp=io.BytesIO()
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('../travel.json',b'{}')
        with self.assertRaises(ValueError):
            runner.open_archive(runner.MAGIC+runner._box(self.key).encrypt(tmp.getvalue()),self.key)

    def test_no_private_hosts_redirects_or_secrets(self):
        for u in ['http://example.org/f.srt','file:///tmp/x.srt','https://user@host.example/f.srt',
                  'https://127.0.0.1/f.srt','https://[::1]/f.srt','https://localhost/f.srt',
                  'https://file.example:443/f.srt', LINK+'?secret=foo', LINK+'#x',
                  'https://foo.example/%2e%2e/file.srt','https://foo.example/f%0A.srt',
                  'https://foo.example/%252e%252e/f.srt','https://foo.example/bad.exe']:
            with self.subTest(url=u),self.assertRaises(ValueError):
                runner.source(u)
        self.assertEqual(runner.source('https://example.org/講義.PPTX')[2],'.pptx')
        self.assertEqual(runner.feed_links(FEED,json.dumps([LINK,LINK])),[LINK])
        for bad in [[FEED],['https://other.example/f.srt'],[LINK]*65,{}]:
            with self.assertRaises(ValueError):
                runner.feed_links(FEED,json.dumps(bad))
        for addr in ['127.0.0.1','192.168.0.21','169.254.169.254','::1','ff02::1','fe80::1','64:ff9b::7f00:1']:
            self.dns.side_effect=None
            self.dns.return_value=[(socket.AF_INET,1,0,None,(ip,443)) for ip in ['8.8.8.8',addr]]
            with self.assertRaises(ValueError):
                runner.addresses('example.org')
        with patch.object(runner,'PinnedHTTPS') as https:
            rsp=https.return_value.getresponse.return_value
            for status in (301,302,307,401,403,206,504):
                rsp.status=status
                with self.assertRaises(ValueError):
                    runner.fetch(LINK,{},[9999])
            rsp.read1.assert_not_called()

    def test_conditional_fetch_and_limits(self):
        with patch.object(runner,'PinnedHTTPS') as https:
            req=https.return_value
            rsp=req.getresponse.return_value
            rsp.status=200
            rsp.getheader.side_effect=lambda key, default=None: {'ETag':'"abc"'}.get(key,default)
            rsp.read1.side_effect=[b'data',b'']
            budget=[100]
            data, meta=runner.fetch(LINK,{},budget)
            self.assertEqual(data,b'data')
            self.assertEqual(budget,[96])
            rsp.status=304
            self.assertEqual(runner.fetch(LINK,meta,budget),(None,meta))
            self.assertEqual(req.request.call_args.kwargs['headers']['If-None-Match'],'"abc"')
            rsp.status=200
            rsp.read1.side_effect=[b'too many bytes']
            with self.assertRaises(ValueError):
                runner.fetch(LINK,{},[4])

    def test_feed_new_only_and_mail_receipt(self):
        links=[LINK]
        def fetch(url,previous,budget):
            if url==FEED:
                return json.dumps(links).encode(),{}
            data=runner._demo()
            return data,{'sha':hashlib.sha256(data).hexdigest()}
        opts=dict(sources=[FEED],email_enabled=True,receiver='student@example.invalid',
                  smtp_host='mail.example.org',smtp_port=465,smtp_password='redacted-fixture')
        with patch.object(runner,'fetch',side_effect=fetch),patch.object(runner,'addresses'),\
             patch.object(smart_tw,'_deliver') as send:
            self.assertEqual(runner.process(self.root,opts)['sent'],1)
            self.assertEqual(runner.process(self.root,opts)['sent'],0)
            links.append('https://example.org/2.srt')
            self.assertEqual(runner.process(self.root,opts),dict(created=1,cached=1,failed=0,sent=1))
            self.assertEqual(send.call_count,2)
            self.assertEqual(len(send.call_args.args[0]),1)
            self.assertNotIn(b'redacted-fixture',b''.join(runner.files_at(self.root).values()))

    def test_failed_material_retried_not_cached(self):
        with patch.object(runner,'ingest',side_effect=ValueError('malformed')):
            self.assertEqual(runner.sync_materials(self.root,dict(demo=True))['failed'],1)
        self.assertEqual(runner.sync_materials(self.root,dict(demo=True))['created'],1)

    def test_store_private_only_and_concurrent_write(self):
        store=runner.Store('student/class','test-token')
        with patch.object(store,'_call',return_value={'private':False}) as gh:
            with self.assertRaises(ValueError):
                store.read(self.key)
            gh.assert_called_once_with('')
        cipher=runner.seal_archive({'index.html':b'hello'},self.key)
        tip='1'*40
        with patch.object(store,'_call',side_effect=[{'private':True},{'object':{'sha':tip}},cipher,
                                                      {'sha':'a'},{'sha':'b'},{'sha':'c'},{}]) as gh:
            self.assertEqual(store.read(self.key),{'index.html':b'hello'})
            store.save(cipher)
            self.assertEqual(gh.call_args.args,('/git/refs/heads/kedu-data',{'force':False,'sha':'c'}))
            self.assertEqual(gh.call_args_list[-2].args[1]['parents'],[tip])
        store=runner.Store('student/class','test-token')
        with patch.object(store,'_call',side_effect=[{'private':True},None,
                                                      {'sha':'a'},{'sha':'b'},{'sha':'c'},{}]) as gh:
            self.assertEqual(store.read(self.key),{})
            store.save(cipher)
            self.assertEqual(gh.call_args.args,('/git/refs',{'ref':'refs/heads/kedu-data','sha':'c'}))

    def test_cloud_main_with_fake_github_and_synthetic_caption(self):
        key=self.key
        cfg=json.dumps(dict(demo=True,archive_key=key))
        env=dict(GITHUB_ACTIONS='true',GITHUB_EVENT_NAME='schedule',KEDU_CONFIG=cfg,
                 KEDU_TOKEN='test-token',GITHUB_REPOSITORY='student/class')
        state={}
        def save(blob):
            state.update(runner.open_archive(blob,key))
        with patch.object(runner,'Store') as store:
            db=store.return_value
            db.read.side_effect=lambda key:dict(state)
            db.save.side_effect=save
            for i in range(2):
                with patch.dict(os.environ,env):
                    result=runner.run()
                    self.assertEqual(result['created'],1-i)
                    self.assertEqual(result['cached'],i)
                    self.assertNotIn('KEDU_TOKEN',os.environ)
            self.assertEqual(db.save.call_count,1)
            self.assertIn('smart.html',state)
            self.assertNotIn(key.encode(),b''.join(state.values()))

    def test_isolated_entrypoint_with_local_github_transport(self):
        # Run the actual __main__ in another isolated interpreter. Only the GitHub
        # HTTP transport is replaced. No external call, runner or account is used.
        code = r"""
import base64, io, json, os, pathlib, runpy, socket, sys
import http.client
def no_network(*args, **kwargs):
    raise AssertionError('offline only')
socket.getaddrinfo=no_network
archive=pathlib.Path(sys.argv[1])
sha='b'*40
class GitHub:
    def __init__(self, host, timeout):
        assert host=='api.github.com'
    def request(self,method,path,body,headers):
        assert headers['Authorization']=='Bearer mock-token'
        assert path.startswith('/repos/student/private')
        route=path.removeprefix('/repos/student/private')
        self.status=200
        self.data={}
        if route=='':
            self.data={'private':True}
        elif route=='/git/ref/heads/kedu-data':
            if archive.exists():
                self.data={'object':{'sha':sha}}
            else:
                self.status=404
        elif route=='/contents/notes.enc?ref='+sha:
            assert headers['Accept']=='application/vnd.github.raw+json'
            self.data=archive.read_bytes()
        elif route=='/git/blobs':
            assert method=='POST'
            with archive.open('xb') as f:
                f.write(base64.b64decode(json.loads(body)['content']))
            self.data={'sha':sha}
        elif route in ('/git/trees','/git/commits','/git/refs'):
            assert method=='POST'
            self.data={'sha':sha}
        else:
            raise AssertionError('unexpected API')
    def getresponse(self):
        return self
    def read(self,n):
        return self.data if isinstance(self.data,bytes) else json.dumps(self.data).encode()
    def close(self):
        pass
http.client.HTTPSConnection=GitHub
sys.argv=['cloud_run.py']
runpy.run_path('cloud_run.py',run_name='__main__')
"""
        import subprocess
        env={k:os.environ[k] for k in ('PATH','HOME','TEMP','TMP','TMPDIR','SYSTEMROOT') if k in os.environ}
        env.update(GITHUB_ACTIONS='true',GITHUB_EVENT_NAME='workflow_dispatch',KEDU_TOKEN='mock-token',
                   GITHUB_REPOSITORY='student/private',
                   KEDU_CONFIG=json.dumps(dict(demo=True,archive_key=self.key)))
        archive=self.root/'save.enc'
        for i in range(2):
            proc=subprocess.run([sys.executable,'-I','-B','-c',code,str(archive)],env=env,
                                cwd=runner.BASE,capture_output=True,timeout=35)
            self.assertEqual(proc.returncode,0,proc.stdout)
            self.assertEqual(proc.stderr,b'')
            self.assertEqual(proc.stdout.decode().strip(),
                             f'Kedu: new={1-i}, unchanged={i}, sent=0, failed=0')
            self.assertIn('smart.html',runner.open_archive(archive.read_bytes(),self.key))

    def test_new_presentation_on_same_origin_feed(self):
        from test_powerpoint import write_pptx
        path=self.root/'sample.pptx'
        write_pptx(path,['課堂複習','記憶的歷程包括編碼、儲存與提取。','提取是指從記憶中找回資訊。'])
        destination=self.root/'sample'
        destination.mkdir()
        def download(url,previous,budget):
            if url==FEED:
                return json.dumps(['https://example.org/記憶.pptx']).encode(),{}
            data=path.read_bytes()
            return data,{'sha':hashlib.sha256(data).hexdigest()}
        with patch.object(runner,'fetch',side_effect=download):
            opts=dict(sources=[FEED])
            result=runner.process(destination,opts)
            self.assertEqual(result,dict(created=1,cached=0,sent=0,failed=0))
            self.assertEqual(runner.process(destination,opts)['cached'],1)
        files=runner.files_at(destination)
        self.assertTrue(any('slides-' in name and name.endswith('.md') for name in files))
        self.assertFalse(any(name.endswith('.pptx') for name in files))
        self.assertEqual(len(json.loads(files['smart.json'])['items']),1)

    def test_rss_atom_explicit_enclosures_only(self):
        rss=('<rss version="2.0"><channel><item>'
             '<description>https://example.org/skip.mp3</description>'
             '<enclosure url="'+LINK+'"/></item></channel></rss>')
        atom=('<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
              '<link href="https://other.example.org/blog"/>'
              '<link rel="enclosure" href="'+LINK+'"/></entry></feed>')
        for ext,body in [('.rss',rss),('.atom',atom),('.xml',rss)]:
            endpoint='https://example.org/class'+ext
            self.assertEqual(runner.feed_links(endpoint,body.encode()),[LINK])
            for invalid in ['https://elsewhere.example.com/lesson.srt','https://example.org/recursive.xml',
                            'http://example.org/file.srt','https://localhost/secret.srt']:
                with self.assertRaises(ValueError):
                    runner.feed_links(endpoint,body.replace(LINK,invalid).encode())
            with self.assertRaises(ValueError):
                runner.feed_links(endpoint,('<!DOCTYPE rss [<!ENTITY x "denied">]>'+body).encode())

    def test_demo_does_not_process_existing_student_archive(self):
        cfg=json.dumps(dict(demo=True,archive_key=self.key))
        with patch.dict(os.environ,dict(GITHUB_ACTIONS='true',GITHUB_EVENT_NAME='workflow_dispatch',
                        KEDU_CONFIG=cfg,KEDU_TOKEN='test-token',GITHUB_REPOSITORY='student/class')),\
             patch.object(runner,'Store') as db, patch.object(runner,'process') as processor:
            db.return_value.read.return_value={'cloud.json':b'{"existing-lesson":{}}'}
            with self.assertRaises(ValueError):
                runner.run()
            processor.assert_not_called()

    def test_private_workflow_syntax(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('YAML linter unavailable')
        workflow=yaml.load((runner.BASE/'.github/workflows/sync.yml').read_text('utf-8'),Loader=yaml.BaseLoader)
        self.assertEqual(set(workflow['on']),{'schedule','workflow_dispatch'})
        job=workflow['jobs']['sync']
        self.assertIn('github.event.repository.private == true',job['if'])
        self.assertIn('--only-binary=:all:',job['steps'][-3]['run'])
        self.assertEqual(job['steps'][-2]['run'],'python -I -B cloud_run.py')
        self.assertEqual(job['steps'][-1]['if'],'failure()')
        self.assertNotIn('env',job['steps'][-1])
        self.assertNotIn('secrets.',job['steps'][-1]['run'])

if __name__=='__main__':
    unittest.main()
