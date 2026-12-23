"""Synthetic fixtures for the offline slide importer. No school or network access."""
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import powerpoint_tw as ppt

P, A, R = ppt.NS[0]
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'

def shape(t):
    return '<p:sp><p:txBody><a:p><a:r><a:t>' + escape(t) + '</a:t></a:r></a:p></p:txBody></p:sp>'


def write_pptx(path, texts, *, raw=False, modify=None, strict=False):
    """Order slides by presentation relationships, deliberately reverse filenames."""
    p, a, r = ppt.NS[int(strict)]
    entries, ids, refs, overrides = {}, [], [], []
    for i, t in enumerate(texts, 1):
        name=f'slides/slide{len(texts)-i+1}.xml'
        content=t if raw else shape(t)
        entries["ppt/"+name]=f'<p:sld xmlns:p="{p}" xmlns:a="{a}"><p:cSld><p:spTree>{content}</p:spTree></p:cSld></p:sld>'
        ids.append(f'<p:sldId id="{255+i}" r:id="rId{i}"/>')
        target=('/ppt/'+name) if i%2==0 else name
        refs.append(f'<Relationship Id="rId{i}" Type="{r}/slide" Target="{target}"/>')
        overrides.append(f'<Override PartName="/ppt/{name}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')
    entries['[Content_Types].xml']=(f'<Types xmlns="{CT}"><Override PartName="/ppt/presentation.xml" '
                 'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                 +''.join(overrides)+'</Types>')
    entries['_rels/.rels']=f'<Relationships xmlns="{REL}"><Relationship Type="{r}/officeDocument" Id="rId1" Target="ppt/presentation.xml"/></Relationships>'
    entries['ppt/presentation.xml']=f'<p:presentation xmlns:p="{p}" xmlns:r="{r}"><p:sldIdLst>'+''.join(ids)+'</p:sldIdLst></p:presentation>'
    entries['ppt/_rels/presentation.xml.rels']=f'<Relationships xmlns="{REL}">'+''.join(refs)+'</Relationships>'
    if modify:
        modify(entries)
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name,data)


class PowerPointTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.path=self.root/"測試.PPTX"
        self.output=self.root/"data/12/handouts/slides-79.json"
    def parse(self,path=None):
        return ppt.ingest(self.root,'12',path or self.path,'79','簡報','模組','')

    def test_slide_order_and_blanks(self):
        for strict in (False, True):
            texts=["開頭 & 第一章", "", "圖 < 量表", "結尾"]
            write_pptx(self.path,texts,strict=strict)
            before=self.path.read_bytes()
            self.assertEqual(self.parse(),4)
            doc=json.loads(self.output.read_bytes())
            self.assertEqual(doc['pages'],[{"page":str(i),"text":t} for i,t in enumerate(texts,1)])
            self.assertEqual(doc['format'],"pptx")
            self.assertEqual(self.output.stat().st_mode & 0o777,0o600)
            self.assertEqual(before,self.path.read_bytes())

    def test_groups_tables_runs_and_ignored_text(self):
        body=('<p:grpSp>'+shape("記憶")+shape("分段").replace("分段","分</a:t></a:r><a:r><a:t>段")+'</p:grpSp>'
              '<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tr><a:tc>'
              '<a:txBody><a:p><a:r><a:t>表格</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl>'
              '</a:graphicData></a:graphic></p:graphicFrame>'
              '<p:pic><a:t>圖片替代文字</a:t></p:pic>'
              +shape("隱藏").replace('<p:sp>','<p:sp><p:nvSpPr><p:cNvPr hidden="1"/></p:nvSpPr>'))
        write_pptx(self.path,[body],raw=True)
        self.parse()
        self.assertEqual(json.loads(self.output.read_bytes())["pages"][0]["text"].split(),["記憶","分段","表格"])

    def test_bad_input_preserves_previous_output(self):
        write_pptx(self.path,["原始"])
        self.parse()
        before=self.output.read_bytes()
        for change in (
            lambda d:d.update({"ppt/vbaProject.bin":b"x"}),
            lambda d:d.update({"ppt/../danger":"bad"}),
            lambda d:d.pop("ppt/slides/slide1.xml"),
            lambda d:d.update({"ppt/slides/slide1.xml":'<!DOCTYPE s [<!ENTITY a "x">]><s/>'}),
            lambda d:d.update({"ppt/slides/slide1.xml":"x"*200000}),
            lambda d:d.update({"ppt/_rels/presentation.xml.rels":d['ppt/_rels/presentation.xml.rels'].replace('slides/slide1.xml','https://invalid.example/test')}),
            lambda d:d.update({"[Content_Types].xml":d["[Content_Types].xml"].replace("presentation.main","macroEnabled.main")}),
        ):
            write_pptx(self.path,["new"],modify=change)
            with self.assertRaises(ValueError):self.parse()
            self.assertEqual(before,self.output.read_bytes())
        for raw in [b"not a pptx",b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1x"]:
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):self.parse()
            self.assertEqual(before,self.output.read_bytes())
        write_pptx(self.path,["",""])
        with self.assertRaisesRegex(ValueError,"PDF"):self.parse()
        self.assertEqual(before,self.output.read_bytes())

    def test_path_and_symlink(self):
        write_pptx(self.path,["test"])
        link=self.root/"fake.pptx"
        link.symlink_to(self.path)
        with self.assertRaises(ValueError):self.parse(link)
        with self.assertRaises(ValueError):ppt.ingest(self.root,'../1',self.path,'79','A','B','')
        with self.assertRaises(ValueError):ppt.ingest(self.root,'12',self.path,'79','A','B','https://invalid.example/t?k=t')
        self.output.parent.mkdir(parents=True)
        self.output.symlink_to(self.path)
        with self.assertRaises(ValueError):self.parse()

    def test_legacy_reader_contract(self):
        old=self.root/"old.ppt"
        old.write_bytes(b"fixture")
        module=types.SimpleNamespace(pages=lambda p:[{"page":"1","text":"舊檔"}])
        with patch.dict(sys.modules,{"legacy_ppt":module}):
            self.assertEqual(self.parse(old),1)
            self.assertEqual(json.loads(self.output.read_bytes())['format'],'ppt')
            module.pages=lambda p:[{"page":"3","text":"bad"}]
            with self.assertRaises(ValueError):self.parse(old)


if __name__=="__main__":unittest.main()

