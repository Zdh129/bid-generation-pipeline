"""Integration fixtures prove the actual source/cache/document/page chain."""
import hashlib
import json
import shutil
from pathlib import Path
import sys
import tempfile
import unittest

from docx import Document
from docx.shared import Inches
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import evidence_chain as chain


class EvidenceChainTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.cache=self.root/'att_cache_r10';self.cache.mkdir()
        self.source=self.root/'source.png';Image.new('RGB',(80,50),(220,30,40)).save(self.source)
        self.raw=self.cache/'raw.png'
        with Image.open(self.source) as im:im.convert('RGB').save(self.raw)
        self.embed=self.cache/'embed.jpg'
        with Image.open(self.raw) as im:im.convert('RGB').save(self.embed,'JPEG',quality=62,optimize=True)
        self.raw.with_suffix('.deskew.json').write_text(json.dumps({'applied':False,'recognition':'external_pending','src':self.source.name,'src_page':1}))
        self.docx=self.root/'bid_from_template.docx';self.pdf=self.root/'bid_from_template.pdf'
        self.caption='图 1 6.1.1-设备证明-1'
        doc=Document();doc.add_paragraph('投标函正文：真实声明。');table=doc.add_table(rows=2,cols=12)
        headers=['序号','货物名称','型号','品牌','招标参数','投标参数','偏离情况','单位','数量','单价','小计','证明材料页码范围']
        for i,text in enumerate(headers):table.cell(0,i).text=text
        for i,text in enumerate(['1','仪器','A','甲','1 要求','1 响应','无偏离','台','1','____','____','第1页']):table.cell(1,i).text=text
        index=doc.add_table(rows=2,cols=4)
        for i,text in enumerate(['序号','货物名称','投标型号','证明材料页码范围']):index.cell(0,i).text=text
        for i,text in enumerate(['1','仪器','A','第1页']):index.cell(1,i).text=text
        doc.add_picture(str(self.embed),width=Inches(1));doc.add_paragraph(self.caption);doc.save(self.docx)
        self.make_pdf()
        self.meta={'embed':{'dpi':0,'jpeg_q':62},'recognition_gate':{'recognition':{'documents':[{'source_file':'attachments/source.png','path':str(self.source),'source_sha256':chain._sha(self.source),'page_count':1,'role':'device_attachment','seq':1}]}}}
        self.update_meta()
        (self.root/'caption_audit.json').write_text(json.dumps({'rows':[{'n':1,'caption':self.caption,'section':'6.1.1','src':'source.png','src_page':1}]}))
        (self.root/'picture_fit.json').write_text(json.dumps([{'caption':self.caption,'img':'raw.png','embed_img':'embed.jpg','final_w_cm':2.54}]))

    def tearDown(self):self.temp.cleanup()

    def make_pdf(self,caption_page=1):
        c=canvas.Canvas(str(self.pdf));c.drawImage(str(self.embed),72,600,width=72,height=45)
        if caption_page==2:c.showPage()
        pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'));c.setFont('STSong-Light',12)
        c.drawString(72,580,self.caption);c.save()

    def update_meta(self):
        self.meta['artifacts']={p.name:{'sha256':chain._sha(p)} for p in (self.docx,self.pdf)}
        (self.root/'build_meta.json').write_text(json.dumps(self.meta))

    def check(self):return chain.validate_evidence_chain(self.docx,cache_dir=self.cache)

    def test_complete_real_chain_closes_without_using_log_success_flags(self):
        result=self.check();self.assertTrue(result['trace_complete']);self.assertTrue(result['proof_complete'])
        self.assertEqual(result['images'][0]['source_sha256'],chain._sha(self.source))
        self.assertEqual(result['devices'][0]['actual_pdf_pages'],[1])

    def test_wrong_original_sha_is_invalid_even_with_all_logs_present(self):
        self.meta['recognition_gate']['recognition']['documents'][0]['source_sha256']='0'*64;self.update_meta()
        r=self.check();self.assertFalse(r['trace_complete']);self.assertIn('原件SHA',' '.join(r['images'][0]['errors']))

    def test_swapped_docx_embedding_is_not_accepted_by_equal_pixel_dimensions(self):
        other=self.root/'other.jpg';Image.new('RGB',(80,50),'blue').save(other)
        d=Document(self.docx);rid=d.element.body.findall('.//'+chain.qn('a:blip'))[0].get(chain.qn('r:embed'));d.part.rels[rid].target_part._blob=other.read_bytes();d.save(self.docx);self.update_meta()
        r=self.check();self.assertFalse(r['trace_complete']);self.assertIn('DOCX实际嵌图',' '.join(r['images'][0]['errors']))

    def test_changed_raw_cache_and_embed_cannot_forge_source_identity(self):
        Image.new('RGB',(80,50),'green').save(self.raw)
        with Image.open(self.raw) as im:im.save(self.embed,'JPEG',quality=62,optimize=True)
        r=self.check();self.assertFalse(r['trace_complete']);self.assertIn('独立复现',' '.join(r['images'][0]['errors']))

    def test_legacy_smaller_embed_must_still_be_exactly_reproducible_from_original(self):
        with Image.open(self.raw) as im:im.resize((40,25),Image.LANCZOS).save(self.embed,'JPEG',quality=62,optimize=True)
        d=Document(self.docx);rid=d.element.body.findall('.//'+chain.qn('a:blip'))[0].get(chain.qn('r:embed'));d.part.rels[rid].target_part._blob=self.embed.read_bytes();d.save(self.docx)
        self.make_pdf();self.update_meta();self.assertTrue(self.check()['trace_complete'])

    def test_wrong_quote_or_index_page_range_fails_actual_page_binding(self):
        d=Document(self.docx);d.tables[1].cell(1,3).text='第2页';d.save(self.docx);self.update_meta()
        r=self.check();self.assertTrue(r['trace_complete']);self.assertFalse(r['proof_complete'])

    def test_caption_moved_to_next_pdf_page_fails(self):
        self.make_pdf(caption_page=2);self.update_meta();r=self.check()
        self.assertFalse(r['trace_complete']);self.assertIn('跨页',' '.join(r['images'][0]['errors']))

    def test_source_image_page_out_of_bounds_fails(self):
        p=self.root/'caption_audit.json';data=json.loads(p.read_text());data['rows'][0]['src_page']=2;p.write_text(json.dumps(data))
        side=self.raw.with_suffix('.deskew.json');data=json.loads(side.read_text());data['src_page']=2;side.write_text(json.dumps(data))
        r=self.check();self.assertFalse(r['trace_complete']);self.assertIn('第1页',' '.join(r['images'][0]['errors']))

    def test_legacy_artifacts_without_hash_receipt_keep_pdf_proof_pending(self):
        self.meta.pop('artifacts');(self.root/'build_meta.json').write_text(json.dumps(self.meta))
        r=self.check();self.assertTrue(r['trace_complete']);self.assertFalse(r['proof_complete']);self.assertFalse(r['artifact_binding_verified'])

    def test_score_credits_closed_machine_provenance_and_proof_separately_from_v8_image_match(self):
        from score_against_v8 import score
        reference=self.root/'reference.docx';shutil.copyfile(self.docx,reference)
        d=Document(self.docx);d.add_paragraph('补充说明');d.save(self.docx);self.update_meta()
        result=score(self.docx,reference,work_dir=self.root)
        self.assertAlmostEqual(sum(i['earned_points'] for i in result['items'] if i['group']=='trace'),4)
        self.assertAlmostEqual(sum(i['earned_points'] for i in result['items'] if i['group']=='proof'),4)
        self.meta['recognition_gate']['recognition']['documents'][0]['source_sha256']='0'*64;self.update_meta()
        result=score(self.docx,reference,work_dir=self.root)
        self.assertEqual(sum(i['earned_points'] for i in result['items'] if i['group'] in ('trace','proof')),0)
        self.assertAlmostEqual(sum(i['earned_points'] for i in result['items'] if i['group']=='image'),12)

    def test_native_docx_independent_conversion_rejects_changed_source_and_wrong_page_cache(self):
        import pymupdf
        source=self.root/'native.docx';native=Document();native.add_paragraph('Instrument parameter: voltage 100 V.');native.save(source)
        original=source.read_bytes()
        raw=self.cache/'native_d185_p001.jpg'
        with chain._independent_native_pdf(source) as converted:
            pdf=pymupdf.open(converted)
            try:
                pix=pdf[0].get_pixmap(matrix=pymupdf.Matrix(185/72,185/72),alpha=False)
                image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
                image.save(raw,'JPEG',quality=82,optimize=True)
            finally:pdf.close()
        raw.with_suffix('.deskew.json').write_text(json.dumps({'applied':False,'recognition':'external_pending','src':'native.pdf','src_page':1}))
        with Image.open(raw) as image:image.resize((298,round(image.height*298/image.width)),Image.LANCZOS).save(self.embed,'JPEG',quality=62,optimize=True)
        d=Document(self.docx);rid=d.element.body.findall('.//'+chain.qn('a:blip'))[0].get(chain.qn('r:embed'));d.part.rels[rid].target_part._blob=self.embed.read_bytes();d.save(self.docx);self.make_pdf()
        self.meta['recognition_gate']['recognition']['documents'][0].update(source_file='attachments/native.docx',path=str(source),source_sha256=chain._sha(source),page_count=None)
        self.update_meta()
        p=self.root/'caption_audit.json';data=json.loads(p.read_text());data['rows'][0]['src']='native.docx';p.write_text(json.dumps(data))
        p=self.root/'picture_fit.json';data=json.loads(p.read_text());data[0]['img']=raw.name;p.write_text(json.dumps(data))
        result=self.check();self.assertTrue(result['trace_complete'])
        self.assertEqual(result['images'][0]['page_basis'],'independent_native_docx_pdf_conversion')
        self.assertIsNone(result['images'][0]['inventory_page_count'])
        self.assertEqual(result['images'][0]['source_page_count'],1)
        native=Document(source);native.paragraphs[0].text='Instrument parameter: voltage 200 V.';native.save(source)
        self.meta['recognition_gate']['recognition']['documents'][0]['source_sha256']=chain._sha(source);self.update_meta()
        self.assertFalse(self.check()['trace_complete'])
        source.write_bytes(original);self.meta['recognition_gate']['recognition']['documents'][0]['source_sha256']=chain._sha(source);self.update_meta()
        Image.new('RGB',image.size,'blue').save(raw,'JPEG',quality=82,optimize=True)
        self.assertFalse(self.check()['trace_complete'])


if __name__=='__main__':unittest.main()
