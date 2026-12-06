"""Score regression tests use real DOCX artifacts, including destructive cases."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from docx import Document
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import score_against_v8 as scorer


class V8ScoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.reference=self.root/'reference.docx';self.candidate=self.root/'candidate.docx'
        self.picture=self.root/'evidence.png';Image.new('RGB',(32,40),'white').save(self.picture)
        doc=Document();doc.add_heading('1、投标函',1)
        doc.add_paragraph('投标人：甲有限公司（加盖公章）')
        doc.add_paragraph('法定代表人：张三。')
        doc.add_paragraph('日期：2026年11月3日')
        table=doc.add_table(rows=3,cols=12)
        headers=['序号','货物名称','型号','品牌','招标文件要求的设备参数','投标设备参数','偏离情况','单位','数量','单价','小计','证明材料页码范围']
        for i,h in enumerate(headers):table.cell(0,i).text=h
        for r,(req,offer,verdict) in enumerate([('★1 7 英寸，电源100-240V。','★1 7 英寸，电源100-240V。','无偏离'),('2 精度≤0.1mg。','2 精度≤0.05mg。','正偏离')],1):
            for c,s in enumerate(['1','仪器','ABC-1','甲牌',req,offer,verdict,'台','1','____','____','5—6']):table.cell(r,c).text=s
        doc.add_heading('2、商务文件',1);doc.add_paragraph('2小时响应，48小时到场，培训2次共8学时。')
        b=doc.add_table(rows=2,cols=2);b.cell(0,0).text='姓名';b.cell(0,1).text='张三';b.cell(1,0).text='注册地址';b.cell(1,1).text='甲路1号'
        doc.add_picture(str(self.picture));doc.add_paragraph('图1 设备证明','Caption')
        doc.save(self.reference);shutil.copyfile(self.reference,self.candidate)

    def tearDown(self):self.tmp.cleanup()

    def change(self,fn):
        doc=Document(self.candidate);fn(doc);doc.save(self.candidate)

    def test_accepted_positive_control_is_100_and_every_clause_located(self):
        report=scorer.score(self.reference,self.reference)
        self.assertEqual(report['score'],100)
        self.assertFalse(report['blocked_99'])
        self.assertEqual(report['coverage']['strictly_aligned_clauses'],2)
        self.assertEqual(report['deductions'],[])
        self.assertEqual(sum(c['max_points'] for c in report['categories']),100)
        self.assertTrue(any(i['verification_basis']=='accepted_reference_identity' for i in report['items']))

    def test_report_validates_against_published_schema(self):
        import jsonschema
        report=scorer.score(self.reference,self.reference)
        schema=json.loads((ROOT/'schema/v8-score.schema.json').read_text())
        jsonschema.Draft202012Validator(schema).validate(report)

    def test_reference_ordinal_never_removes_a_different_candidate_body_number(self):
        self.assertNotEqual(*scorer._canonical_pair('★1 7 英寸','★6 英寸'))
        self.assertNotEqual(*scorer._canonical_pair('★1 7 英寸','★1 英寸'))
        self.assertEqual(*scorer._canonical_pair('1 90 度夹具','90 度夹具'))

    def test_changed_response_is_not_credited_by_same_deviation_label(self):
        self.change(lambda d:setattr(d.tables[0].cell(2,5),'text','2 精度≤0.5mg。'))
        report=scorer.score(self.candidate,self.reference)
        response=next(i for i in report['items'] if i['id']=='response:table[0].row[2].column[5]')
        self.assertEqual(response['status'],'pending');self.assertEqual(response['earned_points'],0)
        self.assertEqual(next(i for i in report['items'] if i['id']=='verdict:table[0].row[2].column[6]')['status'],'match')
        self.assertTrue(report['blocked_99'])

    def test_lost_actual_first_number_is_unaligned_not_normalized_away(self):
        self.change(lambda d:setattr(d.tables[0].cell(1,4),'text','★英寸，电源100-240V。'))
        report=scorer.score(self.candidate,self.reference)
        self.assertEqual(report['coverage']['strictly_aligned_clauses'],1)
        self.assertTrue(any(i['status']=='unmatched' and i['group']=='response' for i in report['deductions']))
        self.assertTrue(any(b['code']=='star_substantive_issue' for b in report['blockers_99']))

    def test_star_loss_is_substantive_gate_even_with_identical_body(self):
        self.change(lambda d:setattr(d.tables[0].cell(1,4),'text','1 7 英寸，电源100-240V。'))
        report=scorer.score(self.candidate,self.reference)
        self.assertEqual(report['coverage']['strictly_aligned_clauses'],2)
        self.assertTrue(any(i['group']=='star' and i['status']=='mismatch' for i in report['deductions']))

    def test_deleted_clause_does_not_reduce_reference_denominator_or_shift_rows(self):
        self.change(lambda d:d.tables[0]._tbl.remove(d.tables[0].rows[1]._tr))
        report=scorer.score(self.candidate,self.reference)
        baseline=scorer.score(self.reference,self.reference)
        self.assertEqual(report['coverage']['reference_items'],baseline['coverage']['reference_items'])
        self.assertEqual(report['coverage']['strictly_aligned_clauses'],0)
        self.assertEqual(report['reference']['clauses'],2)

    def test_missing_source_and_na_or_stale_layout_do_not_earn_points(self):
        self.change(lambda d:d.add_paragraph('额外段落'))
        report=scorer.score(self.candidate,self.reference,layout_report={'summary':{'errors':1},'results':[{'id':'Q-SKW-001','status':'not_applicable','passed':None}]})
        self.assertTrue(all(i['earned_points']==0 for i in report['items'] if i['group'] in ('trace','pdf_layout','proof')))
        self.assertTrue(any(b['code']=='layout_provenance_invalid' for b in report['blockers_99']))
        self.assertTrue(any(b['code']=='check_execution_error' for b in report['blockers_99']))

    def test_review_requires_bound_hashes_reviewer_and_real_local_evidence(self):
        self.change(lambda d:setattr(d.tables[0].cell(2,5),'text','精度为0.05mg或更好。'))
        evidence=self.root/'source.txt';evidence.write_text('厂家确认：精度0.05mg')
        data={'schema_version':'1.0','candidate_sha256':scorer._sha(self.candidate),'reference_sha256':scorer._sha(self.reference),'reviews':[{'item_id':'response:table[0].row[2].column[5]','status':'human_verified','decision':'equivalent','reviewer':'测试复核人','reviewed_at':'2026-11-24','rationale':'完整参数相同，表述等价','evidence':[{'path':'source.txt','sha256':scorer._sha(evidence)}]}]}
        path=self.root/'score_reviews.json';path.write_text(json.dumps(data))
        report=scorer.score(self.candidate,self.reference,work_dir=self.root)
        self.assertEqual(next(i for i in report['items'] if i['id']==data['reviews'][0]['item_id'])['status'],'reviewed_match')
        evidence.write_text('已变化')
        with self.assertRaisesRegex(ValueError,'SHA'):scorer.score(self.candidate,self.reference,work_dir=self.root)

    def test_review_image_page_must_exist_in_actual_asset(self):
        self.change(lambda d:setattr(d.tables[0].cell(2,5),'text','精度0.05mg'))
        data={'schema_version':'1.0','candidate_sha256':scorer._sha(self.candidate),'reference_sha256':scorer._sha(self.reference),'reviews':[{'item_id':'response:table[0].row[2].column[5]','status':'human_verified','decision':'equivalent','reviewer':'复核人','reviewed_at':'2026-11-24','rationale':'核查真实页面','evidence':[{'path':'evidence.png','sha256':scorer._sha(self.picture),'page':2}]}]}
        (self.root/'score_reviews.json').write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'物理页数'):scorer.score(self.candidate,self.reference,work_dir=self.root)

    def test_human_review_cannot_override_original_requirement_or_star(self):
        self.change(lambda d:setattr(d.tables[0].cell(1,4),'text','★1 6 英寸，电源100-240V。'))
        data={'schema_version':'1.0','candidate_sha256':scorer._sha(self.candidate),'reference_sha256':scorer._sha(self.reference),'reviews':[{'item_id':'requirement:table[0].row[1].column[4]','status':'human_verified','decision':'equivalent','reviewer':'复核人','reviewed_at':'2026-11-24','rationale':'试图覆盖数字差异','evidence':[{'path':'evidence.png','sha256':scorer._sha(self.picture)}]}]}
        (self.root/'score_reviews.json').write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'不允许人工覆盖'):scorer.score(self.candidate,self.reference,work_dir=self.root)

    def test_split_mapping_must_reconstruct_complete_original_text(self):
        doc=Document(self.candidate);table=doc.tables[0]
        original=table.cell(1,4).text
        table.cell(1,4).text='★1 7 英寸，';table.cell(1,5).text='★1 7 英寸，'
        row=table.add_row()
        for c,s in enumerate(['1','仪器','ABC-1','甲牌','电源100-240V。','电源100-240V。','无偏离','台','1','____','____','5—6']):row.cells[c].text=s
        # Move the split continuation before the second original clause.
        table.rows[1]._tr.addnext(row._tr);doc.save(self.candidate)
        mapping={'schema_version':'1.0','candidate_sha256':scorer._sha(self.candidate),'reference_sha256':scorer._sha(self.reference),'groups':[{'device':1,'candidate_ordinals':[1,2],'reference_ordinals':[1]}]}
        path=self.root/'score_alignment.json';path.write_text(json.dumps(mapping))
        report=scorer.score(self.candidate,self.reference,work_dir=self.root)
        # The explicitly reversible group aligns, an unmapped shifted row does not.
        self.assertEqual(report['coverage']['strictly_aligned_clauses'],1)
        self.change(lambda d:setattr(d.tables[0].cell(2,4),'text','电源100V。'))
        mapping['candidate_sha256']=scorer._sha(self.candidate);path.write_text(json.dumps(mapping))
        with self.assertRaisesRegex(ValueError,'不可逆'):scorer.score(self.candidate,self.reference,work_dir=self.root)

    def test_missing_identity_and_brand_are_pending_and_block_99(self):
        def mutate(d):
            d.tables[0].cell(1,2).text='【待确认】';d.tables[0].cell(2,2).text='【待确认】';d.tables[1].cell(0,1).text='【待确认】'
        self.change(mutate);report=scorer.score(self.candidate,self.reference)
        self.assertTrue(any(b['code']=='key_identity_missing' for b in report['blockers_99']))
        self.assertLess(next(c for c in report['categories'] if c['id']=='business')['earned_points'],15)


if __name__=='__main__':unittest.main()
