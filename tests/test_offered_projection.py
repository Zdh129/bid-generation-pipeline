"""已复核投标列投影的来源、页、坐标与正文边界，禁止裸角色标志。"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import fitz

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import judge_deviations as judge
from technical_response import candidate_clauses,is_verified_offered_column


class OfferedProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.pdf=self.root/'技术偏离表.pdf'
        with fitz.open() as pdf:
            page=pdf.new_page(width=600,height=800)
            page.insert_text((305,70),'投标设备（技术）参数',fontname='china-s',fontsize=10)
            page.insert_text((30,120),'流量：≥100ml/min',fontname='china-s',fontsize=10)
            page.insert_text((305,120),'流量：80ml/min',fontname='china-s',fontsize=10)
            pdf.save(self.pdf)
        self.original_bytes=self.pdf.read_bytes();self.sha=hashlib.sha256(self.original_bytes).hexdigest()
        self.body='流量：80ml/min'
        self.projection={'text':self.body,'text_sha256':hashlib.sha256(self.body.encode()).hexdigest(),
            'source_sha256':self.sha,'page':1,'body_bbox':[300,101,500,550],
            'header_bbox':[300,40,500,100],'header_text':'投标设备（技术）参数',
            'verification_status':'auto_passed','needs_review':False}
        self.page={'page':1,'width':600,'height':800,'source':'recognition_import',
            'source_sha256':self.sha,'verification_status':'auto_passed','needs_review':False,
            'text':'品牌：甲方\n招标要求：流量：≥100ml/min\n'+self.body,
            'verified_offered_projection':copy.deepcopy(self.projection)}
        self.document={'seq':91,'file':self.pdf.name,'path':str(self.pdf),'source_file':self.pdf.name,
            'source_sha256':self.sha,'kind':'confirm','page_texts':[self.page]}

    def load(self,document=None):
        (self.root/'eq91_confirm.json').write_text(json.dumps(document or self.document,ensure_ascii=False))
        return judge.load_corpus(self.root)[91]

    def test_validated_column_only_is_judged_and_receipt_is_preserved(self):
        pages=self.load()
        self.assertEqual(len(pages),2)
        self.assertFalse(is_verified_offered_column(pages[0]))
        self.assertTrue(is_verified_offered_column(pages[1]))
        candidates=candidate_clauses('流量：≥100ml/min',pages)
        self.assertTrue(candidates)
        self.assertTrue(all(c['text']==self.body for c in candidates))
        result=judge.judge_one({'id':'new-clause','device_seq':91,'device':'仪器','param_n':1,
                               'star':False,'text':'流量：≥100ml/min'},pages,judge.parse_explicit_deviations(pages))
        self.assertEqual(result['verdict'],'负偏离')
        self.assertEqual(result['offered_source_text'],self.body)
        evidence=result['evidence'][0]
        self.assertEqual(evidence['source_column'],'offered')
        self.assertEqual(evidence['source_bbox'],[300.0,101.0,500.0,550.0])
        self.assertEqual(evidence['source_header_bbox'],[300.0,40.0,500.0,100.0])
        proof=evidence['verified_offered_projection']
        self.assertEqual(proof['source_sha256'],self.sha)
        self.assertEqual(proof['text_sha256'],self.projection['text_sha256'])
        self.assertEqual(proof['bbox_unit'],'pt')
        json.dumps(result,ensure_ascii=False)
        self.assertEqual(self.pdf.read_bytes(),self.original_bytes)

    def test_bare_flag_or_serialized_receipt_does_not_prove_a_column(self):
        projected=self.load()[1]
        for page in ({'file':self.pdf.name,'text':'流量：≥100ml/min','offered_column':True},
                     {**projected,'_verified_offered_column_receipt':str(projected['_verified_offered_column_receipt'])},
                     {**projected,'file':'普通确认函.pdf','offered_column':False,'source_column':None,'text':'流量：≥100ml/min'},
                     {**projected,'text':'流量：≥100ml/min'}):
            with self.subTest(page=page.get('text')):
                self.assertEqual(candidate_clauses('流量：≥100ml/min',[page]),[])

    def test_text_hash_and_original_contiguous_page_segment_are_required(self):
        for change in ({'text_sha256':'0'*64},
                       {'text':'流量：90ml/min','text_sha256':hashlib.sha256('流量：90ml/min'.encode()).hexdigest()},
                       {'text':'流量：80\nml/min','text_sha256':hashlib.sha256('流量：80\nml/min'.encode()).hexdigest()}):
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,'verified_offered_projection'):
                document=copy.deepcopy(self.document);document['page_texts'][0]['verified_offered_projection'].update(change)
                self.load(document)

    def test_source_sha_is_recomputed_and_cannot_be_rebound(self):
        for target in ('document','projection','page'):
            with self.subTest(target=target),self.assertRaisesRegex(ValueError,'source_sha256'):
                document=copy.deepcopy(self.document)
                owner=document if target=='document' else document['page_texts'][0] if target=='page' else document['page_texts'][0]['verified_offered_projection']
                owner['source_sha256']='0'*64
                self.load(document)
        self.pdf.write_bytes(self.original_bytes+b'\n% changed source\n')
        with self.assertRaisesRegex(ValueError,'source_sha256'):
            self.load()

    def test_page_number_and_actual_pdf_dimensions_are_checked(self):
        for target,key,value in [('projection','page',2),('projection','page',True),('page','page',2),
                                 ('page','width',1200),('page','height',1600),('page','width',True)]:
            with self.subTest(target=target,key=key,value=value),self.assertRaises(ValueError):
                document=copy.deepcopy(self.document);page=document['page_texts'][0]
                (page['verified_offered_projection'] if target=='projection' else page)[key]=value
                self.load(document)

    def test_column_geometry_rejects_left_column_overlap_pixels_and_invalid_numbers(self):
        for key,value in [('header_text','招标文件要求的设备（技术）参数'),
                          ('body_bbox',[30,101,230,550]),('body_bbox',[300,80,500,550]),
                          ('body_bbox',[300,101,900,550]),('body_bbox',[300,101,300,550]),
                          ('header_bbox',[300,40,500]),('body_bbox',[300,101,float('nan'),550]),
                          ('header_bbox',[True,40,500,100]),('body_bbox',['300',101,500,550])]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                document=copy.deepcopy(self.document);document['page_texts'][0]['verified_offered_projection'][key]=value
                self.load(document)

    def test_review_states_are_explicit_and_invalid_projection_never_falls_back(self):
        for target,key,value in [('projection','verification_status','unverified'),('projection','needs_review',True),
                                 ('projection','needs_review',None),('page','verification_status','needs_review'),
                                 ('page','needs_review',True)]:
            with self.subTest(target=target,key=key,value=value),self.assertRaises(ValueError):
                document=copy.deepcopy(self.document);page=document['page_texts'][0]
                (page['verified_offered_projection'] if target=='projection' else page)[key]=value
                self.load(document)
        document=copy.deepcopy(self.document);document['page_texts'][0]['verified_offered_projection']=None
        with self.assertRaises(ValueError):self.load(document)

    def test_without_projection_legacy_deviation_page_stays_guarded(self):
        document=copy.deepcopy(self.document);del document['page_texts'][0]['verified_offered_projection']
        pages=self.load(document)
        self.assertEqual(len(pages),1)
        self.assertEqual(candidate_clauses('流量：≥100ml/min',pages),[])
        document['file']='普通确认函.pdf';document['page_texts'][0]['offered_column']=True
        pages=self.load(document)
        self.assertEqual(candidate_clauses('流量：≥100ml/min',pages),[])


if __name__=='__main__':unittest.main()
